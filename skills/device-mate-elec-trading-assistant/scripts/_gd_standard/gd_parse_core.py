#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""广东电价原始披露包 → GD TASK_INGEST 报文的核心解析逻辑。

- 数据日按北京时间 00:00–23:45 取原始值，不插值、不求均值。
- da_clear_volume、rt_volume、user_loads、declaration_ratio 只报 24 个整点的原始值。
  日前和实时电价按「全省」页的 96 个原始值上报。
- 检修容量、必开和必停容量、阻塞行数等日值在当天 96 个时刻取同一值。
- gen_rt_power 源表为空时使用同文件中的 grid_operation_system_load。
- user_loads 为累积历史表，从包日期前 4 天开始再回溯 3 天定位数据行。
  支持「售电公司分时电量」前缀和「分时电量.xlsx」短名，按列识别两种表头布局。

Python 3.9+，仅标准库。
"""
import re
import zipfile
from xml.etree import ElementTree
from datetime import date, datetime, timedelta, timezone
import gd_disclosure_format as disclosure
import gd_workbook_layout as layout

DAY_TIMES = ["%02d:%02d" % (i // 4, i % 4 * 15) for i in range(96)]  # 00:00..23:45
HOUR_TIMES = DAY_TIMES[::4]  # 00:00..23:00
# 小时数据只在整点落值，其余时刻为 null。未列出的类型按 96 点处理。
REPORT_SLOTS = {"da_clear_volume": HOUR_TIMES, "rt_volume": HOUR_TIMES,
                "user_loads": HOUR_TIMES, "declaration_ratio": HOUR_TIMES}
# 日值字段在当天 96 个时刻都须出现且取值相同。
DAILY_SCALAR_TYPES = frozenset((
    "maintenance_capacity",
    "must_run_unit_capacity_forecast_mw",
    "must_stop_unit_capacity_forecast_mw",
    "congestion_forecast_record_count",
))
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

# 「售电公司分时电量列表」累积历史表的定位参数。
USER_LOADS_LAG_DAYS = 4
USER_LOADS_CATCHUP_DAYS = 3

# 广东披露数据允许的 DATA_TYPE。未知类型直接判数据错误。
CONTRACT_TYPES = frozenset("""
da_uniform_price da_system_load_forecast da_system_load_actual
system_wind_forecast system_wind_actual system_solar_forecast system_solar_actual
tie_line_da maintenance_capacity reserve_positive reserve_negative
reserve_primary_frequency da_a_class_power_forecast da_b_class_power_forecast
da_local_generation_forecast da_clear_volume rt_uniform_price rt_volume rt_tie_line
rt_reserve_positive rt_reserve_negative gen_rt_power grid_operation_system_load
grid_operation_a_class_power grid_operation_b_class_power
grid_operation_local_generation grid_operation_west_east_power
grid_operation_gd_hk_tie_line user_loads declaration_ratio
spot_market_renewable_total_power_forecast_mw
provincial_dispatch_solar_power_forecast_mw
must_run_unit_capacity_forecast_mw must_stop_unit_capacity_forecast_mw
congestion_forecast_record_count renewable_total_power_actual_mw
""".split())

# 用「信息披露查询预测信息」中这些列的数据日推导 targetDate。
FORECAST_TYPES = frozenset((
    "da_system_load_forecast", "system_wind_forecast", "system_solar_forecast",
    "tie_line_da", "maintenance_capacity", "reserve_positive", "reserve_negative",
    "reserve_primary_frequency", "da_a_class_power_forecast",
    "da_b_class_power_forecast", "da_local_generation_forecast",
    "spot_market_renewable_total_power_forecast_mw",
    "provincial_dispatch_solar_power_forecast_mw",
    "must_run_unit_capacity_forecast_mw",
    "must_stop_unit_capacity_forecast_mw",
    "congestion_forecast_record_count",
))

BJ_TZ = timezone(timedelta(hours=8))


def bj_today():
    return datetime.now(BJ_TZ).date()


# ---------------------------------------------------------------- 时间/数值工具

def hourly_series(hour_values):
    """24 个小时值 -> {HH:00: value}，h 时值只记在 h:00。"""
    return {"%02d:00" % h: (hour_values[h] if h < len(hour_values) else None)
            for h in range(24)}


def scalar_series(value):
    """单值（如机组检修总容量）-> 全天 96 点同一个值，与历史归档对齐。"""
    return {label: value for label in DAY_TIMES}


def has_values(series):
    """序列里是否至少有一个可用值（整表发空时解析器仍返回 96 键、值全 None）。"""
    return bool(series) and not all(v is None or (isinstance(v, str) and not v.strip())
                                    for v in series.values())


def norm_date(cell):
    """日期单元格 -> YYYY-MM-DD；支持 20261014 / 20261014.0 / 2026-10-14 / Excel 序列号。"""
    if cell is None:
        return None
    if isinstance(cell, float):
        if 20000 <= cell <= 80000:
            return (date(1899, 12, 30) + timedelta(days=int(cell))).isoformat()
        cell = int(cell)
    s = str(cell).strip()
    m = re.match(r"^(\d{4})(\d{2})(\d{2})", s)
    if m:
        return "%s-%s-%s" % (m.group(1), m.group(2), m.group(3))
    m = DATE_RE.search(s)
    if m:
        return m.group(1)
    return None


# ---------------------------------------------------------------- 披露工作表布局

CHANNEL_SHEETS = tuple(disclosure.FORMAT["load_table"]["compatible_sheet_prefixes"])


def normalize_channel_rows(rows):
    """整理为已同步读取器接受的通道宽表，保留原始刻点对应的单元格。"""
    (channel,), times, body = disclosure.load_header(rows)
    normalized = [["类型", "通道名称", *(title for _, title in times)]]
    for row in body:
        name = disclosure.label(disclosure.cell(row, channel))
        if name:
            normalized.append([None, name, *(disclosure.cell(row, col) for col, _ in times)])
    return normalized


# ---------------------------------------------------------------- 新增文件解析器

def parse_node_price(path, bw):
    """用表内全省电价行识别价格曲线。"""
    with bw.Workbook(str(path)) as wb:
        role = disclosure.file_role(path.name) or layout.identity(path.name, wb)[0]
        return disclosure.find_curve(wb, role).values


def parse_user_loads(path, bw):
    """售电公司分时电量按日期和时刻定位，不依赖工作表或列位置。"""
    with bw.Workbook(str(path)) as wb:
        candidate = layout.user_table(wb)
    if candidate is None:
        raise disclosure.DisclosureFormatError("没有可识别的分时电量日期列和小时列")
    date_col, hour_cols, rows = candidate
    table = {}
    for row in rows:
        day = norm_date(disclosure.cell(row, date_col))
        if not day:
            continue
        values = dict.fromkeys(HOUR_TIMES)
        values.update({HOUR_TIMES[hour]: disclosure.numeric(disclosure.cell(row, col))
                       for hour, col in hour_cols})
        table[day] = None if day in table and table[day] != values else values
    if not table:
        raise disclosure.DisclosureFormatError("分时电量表没有可用日期")
    return table


def user_loads_days(table, pkg_date, notes, name, catchup=USER_LOADS_CATCHUP_DAYS):
    """该报哪几天的 user_loads：按包日期定位目标数据日并回溯补漏，不取「表内最后一行」。"""
    latest = max(table)
    if not pkg_date:
        notes.append("用户负荷(%s)：包日期无法确定，退回只上报表内最晚一天 %s" % (name, latest))
        return [latest]
    target = (date.fromisoformat(pkg_date)
              - timedelta(days=USER_LOADS_LAG_DAYS)).isoformat()
    floor = (date.fromisoformat(target) - timedelta(days=catchup)).isoformat()
    picked = sorted(d for d in table if d >= floor)
    if not picked:
        notes.append("用户负荷(%s)：表内最晚一天 %s 早于回溯下限 %s，退回只上报 %s"
                     % (name, latest, floor, latest))
        return [latest]
    if latest < target:
        notes.append("用户负荷(%s)：表内最晚一天 %s 早于目标数据日 %s，按表内实际日期上报"
                     % (name, latest, target))
    return picked


# ---------------------------------------------------------------- 采集：文件 -> 数据集

def collect(folder, bw, pkg_date=None):
    """扫描目录内客户 xlsx，返回 datasets / notes（文本类型不入库表，跳过）。

    datasets: [{date, data_type, series, source}]；series = {HH:MM: value}
    notes:    [str] 处理提示（缺文件、缺字段、跳过等）
    """
    datasets, notes = [], []
    files = sorted(p for p in folder.iterdir()
                   if p.is_file() and p.suffix.lower() in (".xlsx", ".xlsm")
                   and not p.name.startswith("~$"))
    if not files:
        raise ValueError("目录内没有 xlsx 文件: %s" % folder)

    seen = set()

    def add_series(fdate, data_type, series, source):
        if not fdate:
            notes.append("跳过 %s：无法从文件名解析数据日期" % data_type)
            return
        if not series or all(v is None for v in series.values()):
            notes.append("跳过 %s(%s)：源无有效值" % (data_type, fdate))
            return
        if (fdate, data_type) in seen:
            notes.append("忽略重复 %s(%s)" % (data_type, fdate))
            return
        seen.add((fdate, data_type))
        datasets.append({"date": fdate, "data_type": data_type,
                         "series": series, "source": source})

    for path in files:
        name = path.name
        try:
            role, fdate = bw.resolve_input(path)
            if role == "forecast":
                series, structured = bw.load_forecast_file(str(path))
                for dt, s in series.items():
                    ser = scalar_series(s) if dt in DAILY_SCALAR_TYPES else s
                    add_series(fdate, dt, ser, name)
                if structured:
                    notes.append("跳过预测信息文件中的 %d 类结构化文本（不入库表）"
                                 % len(structured))
            elif role == "actual":
                series = bw.load_actual_file(str(path))
                # 「机组出力情况」表发空时用同值的统调负荷兜底（判据与 add_series 一致）。
                if not has_values(series.get("gen_rt_power")) \
                   and has_values(series.get("grid_operation_system_load")):
                    series["gen_rt_power"] = series["grid_operation_system_load"]
                    notes.append("gen_rt_power(%s)：源表为空，改用同值的 grid_operation_system_load"
                                 % fdate)
                for dt, s in series.items():
                    add_series(fdate, dt, s, name)
                texts = bw.load_actual_text_file(str(path))
                if texts:
                    notes.append("跳过实际信息文件中的 %d 类结构化文本（不入库表）" % len(texts))
            elif role in disclosure.PRICE_ROLES:
                dt = disclosure.FORMAT["file_roles"][role]["field"]
                if not fdate:
                    raise disclosure.DisclosureFormatError("文件名中缺少电价数据日期")
                if (fdate, dt) in seen:
                    raise disclosure.DisclosureFormatError("同一数据日存在多份同类电价表")
                try:
                    series = parse_node_price(path, bw)
                except disclosure.DisclosureFormatError:
                    raise
                except (OSError, ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as error:
                    raise disclosure.DisclosureFormatError(f"无法读取电价工作簿，{error}") from error
                add_series(fdate, dt, series, name)
            elif role == "clear_volume":
                matched = False
                for kw, dt in (("日前", "da_clear_volume"), ("实时", "rt_volume")):
                    vals = bw.load_clear_file(str(path), kw)
                    if vals:
                        add_series(fdate, dt, hourly_series(vals), name)
                        matched = True
                if not matched:
                    notes.append("跳过出清电量文件（无日前/实时全部页）: %s" % name)
            elif role == "user_load":
                table = parse_user_loads(path, bw)
                if not table:
                    notes.append("跳过用户负荷文件（无法解析日期或表内无数据行）: %s" % name)
                else:
                    for d in user_loads_days(table, pkg_date, notes, name):
                        if table[d] is None:
                            raise disclosure.DisclosureFormatError(f"本批次分时电量的日期 {d} 有重复且不同值")
                        add_series(d, "user_loads", table[d], name)
            else:
                notes.append("未识别文件（跳过）: %s" % name)
        except disclosure.DisclosureFormatError as error:
            raise disclosure.DisclosureFormatError(f"{name}，{error}") from error
        except (OSError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as error:
            if disclosure.file_role(name):
                raise disclosure.DisclosureFormatError(f"{name}，无法读取工作簿") from error
            notes.append("解析失败 %s: %s" % (name, error))
        except Exception as error:  # 单个文件失败不影响其余
            notes.append("解析失败 %s: %s" % (name, error))
    return datasets, notes


# ---------------------------------------------------------------- 组装：数据集 -> 报文

def resolve_target_date(datasets):
    """预测目标日 = 携带 FORECAST_TYPES 的最大数据日（预测信息文件的数据日即目标日）；
    包内无预测类数据时回落 max(dataDate)+1。"""
    forecast_dates = [d["date"] for d in datasets if d["data_type"] in FORECAST_TYPES]
    if forecast_dates:
        return max(forecast_dates)
    return (date.fromisoformat(max(d["date"] for d in datasets))
            + timedelta(days=1)).isoformat()


def assemble(datasets):
    """datasets -> (envelopes, data_types)。

    envelopes: [{dataDate, targetDate, doc}]——doc 为 GD TASK_INGEST 报文信封
    （unit/province/dataDate/targetDate + data.points 单数组 96 点，点内字段键即
    DATA_TYPE 码；小时类非整点槽位与缺值槽位为 null）。
    """
    target_date = resolve_target_date(datasets)
    by_date = {}
    for item in datasets:
        by_date.setdefault(item["date"], {})[item["data_type"]] = item["series"]
    envelopes = []
    for data_date in sorted(by_date):
        types = sorted(by_date[data_date])
        unknown = [t for t in types if t not in CONTRACT_TYPES]
        if unknown:
            raise ValueError("数据日 %s 出现契约外 DATA_TYPE: %s（36 列封闭集，见 references/data-mapping.md）"
                             % (data_date, unknown))
        points = []
        for label in DAY_TIMES:
            point = {"ts": "%s %s:00" % (data_date, label)}
            for t in types:
                value = by_date[data_date][t].get(label)
                # 小时数据只保留整点原始值，非整点不填充。
                if t in REPORT_SLOTS and label not in REPORT_SLOTS[t]:
                    value = None
                point[t] = value
            points.append(point)
        doc = {"unit": "gd-province", "province": "广东",
               "dataDate": data_date, "targetDate": target_date,
               "data": {"points": points}}
        envelopes.append({"dataDate": data_date, "targetDate": target_date, "doc": doc})
    data_types = sorted({d["data_type"] for d in datasets})
    return envelopes, data_types
