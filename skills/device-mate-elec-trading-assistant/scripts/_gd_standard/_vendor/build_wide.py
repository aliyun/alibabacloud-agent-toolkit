#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建「日前现货信息」「实时现货信息」两个合并宽表（纯标准库）。

独立运行时的输入目录和文件格式

    信息披露/{YYYY.MM}/信息披露查询预测信息(YYYY-MM-DD).xlsx   日前预测（96 点披露表）
    信息披露/{YYYY.MM}/信息披露查询实际信息(YYYY-MM-DD).xlsx   实际值（96 点披露表）
    日前电价/20260101-YYYYMMDD.xlsx                            用户侧日前统一出清电价（24 点）
    实时电价/20260101-YYYYMMDD.xlsx                            用户侧实时统一出清电价（24 点）
    用户负荷/20260101-YYYYMMDD.xlsx                            用户侧负荷总加 user_loads（24 点）
    日前现货出清/现货分时分类型出清电量{YYYY-MM-DD}.xlsx         日前出清电量（24 点）
    实际现货出清/现货分时分类型出清电量{YYYY-MM-DD} (1).xlsx     实时出清电量（24 点）
    申报记录/申报记录 (1).xlsx                                 人工申报调整系数（24 点，单独成表）

时间轴规则：
- 宽表 time 主键为 00:15–24:00 共 96 行；
- 96 点披露表列名为 00:00–23:45，取同名列为 00:15–23:45，第 96 点（24:00）取**次日文件**的 00:00 列；
- 24 点表（电价 / 用户负荷 / 出清电量 / 申报系数）：0–22 时按小时广播到 4 个 15 分钟点
  （`h` 时 -> h:15/h:30/h:45/(h+1):00），23 时只覆盖 23:15/23:30/23:45，
  **24:00 属于次日**，取次日文件的 0 时值（与 96 点表的 24:00 取次日 00:00 一致）；
- 单值通道（检修总容量）广播到 96 点；
- 缺失值一律留空，不插值、不填充。

输出：
    data/wide/日前现货信息.csv              # 含 user_loads 列
    data/wide/实时现货信息.csv
    data/wide/日前现货信息_structured.json
    data/wide/申报记录.csv                  # date,time,declaration_ratio（单独成表）

用法：
    python3 scripts/build_wide.py                                    # 全量
    python3 scripts/build_wide.py --start 2026-01-01 --end 2026-01-31
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from xlsx_lite import Workbook, as_date_str, as_float, excel_serial_to_date  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
INFO_ROOT = ROOT / "信息披露"
DA_PRICE_DIR = ROOT / "日前电价"
RT_PRICE_DIR = ROOT / "实时电价"
USER_LOAD_DIR = ROOT / "用户负荷"
DECL_DIR = ROOT / "申报记录"
DA_CLEAR_DIR = ROOT / "日前现货出清"
RT_CLEAR_DIR = ROOT / "实际现货出清"
OUT_DIR = ROOT / "data" / "wide"

SRC_TIMES = ["%02d:%02d" % (h, m) for h in range(24) for m in (0, 15, 30, 45)]  # 00:00..23:45
WIDE_TIMES = SRC_TIMES[1:] + ["24:00"]  # 00:15..24:00
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
DEFAULT_YEAR = 2026

# 实时宽表里的「电网运行数据」通道（取自实际信息披露的「负荷实际信息」表）
# 元组第 1 项 = 宽表列后缀（全英文 data_type），第 2 项 = 披露表通道名（源数据口径，保持中文）
GRID_CHANNELS = [
    ("system_load", "统调负荷(MW)"),
    ("a_class_power", "省内A类电源(MW)"),
    ("b_class_power", "省内B类电源(MW)"),
    ("local_generation", "地方电源出力(MW)"),
    ("west_east_power", "西电东送电力(MW)"),
    ("gd_hk_tie_line", "粤港联络线(MW)"),
]

# 披露字段与工作表、数据项及时间粒度的对应关系。
DISCLOSURE_FIELDS = ({'name': 'spot_market_renewable_total_power_forecast_mw',
  'alias': 'f_nre',
  'label': '现货新能源总出力预测',
  'unit': 'MW',
  'source': 'forecast',
  'sheet': '现货新能源总出力',
  'reader': 'item',
  'selector': 'D日(MW)',
  'granularity': 'quarter_hour'},
 {'name': 'provincial_dispatch_solar_power_forecast_mw',
  'alias': 'f_pv',
  'label': '统调光伏出力预测',
  'unit': 'MW',
  'source': 'forecast',
  'sheet': '统调新能源出力信息',
  'reader': 'item',
  'selector': '光伏出力预测(MW)',
  'granularity': 'quarter_hour'},
 {'name': 'must_run_unit_capacity_forecast_mw',
  'alias': 'f_must_on_cap',
  'label': '必开机组容量预测',
  'unit': 'MW',
  'source': 'forecast',
  'sheet': '必开必停容量预测信息',
  'reader': 'column',
  'selector': '必开机组容量(MW)',
  'granularity': 'daily_scalar'},
 {'name': 'must_stop_unit_capacity_forecast_mw',
  'alias': 'f_must_off_cap',
  'label': '必停机组容量预测',
  'unit': 'MW',
  'source': 'forecast',
  'sheet': '必开必停容量预测信息',
  'reader': 'column',
  'selector': '必停机组容量(MW)',
  'granularity': 'daily_scalar'},
 {'name': 'congestion_forecast_record_count',
  'alias': 'f_n_congestion',
  'label': '阻塞预测非空记录数',
  'unit': '条',
  'source': 'forecast',
  'sheet': '阻塞预测信息',
  'reader': 'row_count',
  'granularity': 'daily_scalar'},
 {'name': 'renewable_total_power_actual_mw',
  'alias': 'a_nre',
  'label': '新能源总出力实际值',
  'unit': 'MW',
  'source': 'actual',
  'sheet': '机组出力情况',
  'reader': 'item',
  'selector': '新能源总出力(MW)',
  'granularity': 'quarter_hour'})

# 宽表列顺序，列名与 data_type 一致。
DA_COLUMNS = [
    "da_uniform_price",
    "da_system_load_forecast",
    "system_wind_forecast",
    "system_solar_forecast",
    "tie_line_da",
    "maintenance_capacity",
    "reserve_positive",
    "reserve_negative",
    "reserve_primary_frequency",
    "da_a_class_power_forecast",
    "da_b_class_power_forecast",
    "da_local_generation_forecast",
    "da_system_load_actual",
    "system_wind_actual",
    "system_solar_actual",
    "da_clear_volume",
    "user_loads",
] + [field["name"] for field in DISCLOSURE_FIELDS if field["source"] == "forecast"]
RT_COLUMNS = [
    "rt_uniform_price",
    "rt_volume",
    "rt_tie_line",
    "rt_reserve_positive",
    "rt_reserve_negative",
    "gen_rt_power",
] + [field["name"] for field in DISCLOSURE_FIELDS if field["source"] == "actual"] + [
    "grid_operation_" + short for short, _ in GRID_CHANNELS
]
DECL_COLUMNS = ["declaration_ratio"]


def broadcast_hours(hour_values):
    """24 点（小时）-> 前 95 点：0–22 时各 4 个 15 分钟点，23 时 3 个（23:15/23:30/23:45）。

    24:00 属于次日，由调用方用次日 0 时补（见 hours_column）。
    """
    out = []
    for h, v in enumerate(hour_values):
        out.extend([v] * (4 if h < 23 else 3))
    return out


def broadcast_scalar(value):
    """单值 -> 96 点。"""
    return [value] * 96 if value is not None else [None] * 96


def _s(value):
    return "" if value is None else str(value).strip()


def _find_sheet(wb, prefix):
    """按前缀找 sheet（sheet 名带日期后缀，部分文件存在命名变体）。"""
    for name in wb.sheet_names():
        if name.startswith(prefix):
            return wb.rows(name)
    return None


def _header(rows):
    return [str(n).strip() if n is not None else "" for n in rows[0]]


def _time_cols(header):
    return [j for j, name in enumerate(header) if re.match(r"^\d{2}:\d{2}$", name)]


def channel_series(rows, channel):
    """「类型 / 通道名称 / 时间列」表 -> {时间列名: float}。"""
    header = _header(rows)
    cols = _time_cols(header)
    for r in rows[1:]:
        if len(r) > 1 and _s(r[1]) == channel:
            return {header[j]: as_float(r[j]) for j in cols}
    return None


def item_series(rows, item):
    """「数据项 / 时间列」表 -> {时间列名: float}。"""
    header = _header(rows)
    cols = _time_cols(header)
    for r in rows[1:]:
        if _s(r[0]) == item:
            return {header[j]: as_float(r[j]) for j in cols}
    return None


def scalar_by_column(rows, column):
    """单值表（机组检修容量）-> 标量（第一条有值数据行的指定列）。"""
    header = _header(rows)
    if column not in header:
        return None
    j = header.index(column)
    for r in rows[1:]:
        v = as_float(r[j]) if j < len(r) else None
        if v is not None:
            return v
    return None


def summed_series(rows):
    """多通道表 -> 逐时点求和（用于实时联络线各通道总加）。"""
    header = _header(rows)
    out = {}
    for j in _time_cols(header):
        total = None
        for r in rows[1:]:
            v = as_float(r[j]) if j < len(r) else None
            if v is not None:
                total = (total or 0.0) + v
        out[header[j]] = total
    return out


def label_rows(rows, column_index):
    """「若干标识列 + 96 时间列」表 -> [(行, 去重取值)]。"""
    header = _header(rows)
    cols = _time_cols(header)
    out = []
    for r in rows[1:]:
        if not any(_s(r[j]) for j in range(column_index) if j < len(r)):
            continue
        values = []
        for j in cols:
            v = _s(r[j]) if j < len(r) else ""
            if v and v not in values:
                values.append(v)
        out.append((r, values))
    return out


def must_run_stop(rows):
    """必开必停机组信息 -> [{plant, unit, kind, values}]。"""
    out = []
    for r, values in label_rows(rows, 3):
        out.append({
            "plant": _s(r[0]) if len(r) > 0 else "",
            "unit": _s(r[1]) if len(r) > 1 else "",
            "kind": _s(r[2]) if len(r) > 2 else "",
            "values": values,
        })
    return out


def units_under_min_uptime(rows):
    """开停机不满足最小约束时间机组信息 -> [{unit, values}]。

    方案 2.2.1 第 11 项「开机不满 72 小时机组」(units_under_72h) 的口径即此表：
    机组在 96 点上的状态取值 `开` / `停` / `自由优化`。
    """
    out = []
    for r, values in label_rows(rows, 1):
        out.append({"unit": _s(r[0]), "values": values})
    return out


def maintenance_plan(rows):
    """输变电检修预测信息 -> [{element, voltage_kv}]。"""
    header = _header(rows)
    if "元件名称" not in header:
        return []
    i_el = header.index("元件名称")
    i_kv = header.index("电压等级(Kv)") if "电压等级(Kv)" in header else None
    out = []
    for r in rows[1:]:
        el = _s(r[i_el]) if i_el < len(r) else ""
        if not el:
            continue
        out.append({
            "element": el,
            "voltage_kv": _s(r[i_kv]) if (i_kv is not None and i_kv < len(r)) else "",
        })
    return out


def read_disclosure_fields(workbook, source):
    """按字段声明读取披露数据；缺表/缺值省略，已披露的 0 保留。"""
    result = {}
    for field in DISCLOSURE_FIELDS:
        if field["source"] != source:
            continue
        rows = _find_sheet(workbook, field["sheet"])
        if not rows:
            continue
        reader = field["reader"]
        if reader == "row_count":
            value = sum(1 for row in rows[1:] if any(_s(cell) for cell in row))
        elif reader == "column":
            value = scalar_by_column(rows, field["selector"])
        elif reader == "item":
            value = item_series(rows, field["selector"])
        elif reader == "channel":
            value = channel_series(rows, field["selector"])
        else:
            raise ValueError("未知披露读取方式: %s" % reader)
        if value is not None:
            result[field["name"]] = value
    return result


def load_forecast_file(path):
    """信息披露查询预测信息 -> (96 点序列字典, 结构化字典)。"""
    series, structured = {}, {}
    wb = Workbook(path)
    try:
        series.update(read_disclosure_fields(wb, "forecast"))
        rows = _find_sheet(wb, "负荷预测信息")
        if rows:
            for channel, key in (("统调负荷(MW)", "da_system_load_forecast"),
                                 ("省内A类电源(MW)", "da_a_class_power_forecast"),
                                 ("省内B类电源(MW)", "da_b_class_power_forecast"),
                                 ("地方电源出力(MW)", "da_local_generation_forecast"),
                                 ("粤港联络线(MW)", "tie_line_da")):
                s = channel_series(rows, channel)
                if s:
                    series[key] = s
        rows = _find_sheet(wb, "地方电预测信息")
        if rows:
            for channel, key in (("风电(MW)", "system_wind_forecast"),
                                 ("光伏(MW)", "system_solar_forecast")):
                s = channel_series(rows, channel)
                if s:
                    series[key] = s
        rows = _find_sheet(wb, "机组检修容量预测信息")
        if rows:
            v = scalar_by_column(rows, "总容量（MW）")
            if v is not None:
                series["maintenance_capacity"] = v
        rows = _find_sheet(wb, "备用预测信息")
        if rows:
            for item, key in (("正备用(MW)", "reserve_positive"),
                              ("负备用(MW)", "reserve_negative"),
                              ("一次调频备用(MW)", "reserve_primary_frequency")):
                s = item_series(rows, item)
                if s:
                    series[key] = s
        rows = _find_sheet(wb, "必开必停机组信息预测信息")
        if rows:
            structured["must_run_stop_info"] = must_run_stop(rows)
        rows = _find_sheet(wb, "输变电检修预测信息")
        if rows:
            structured["transmission_maintenance"] = maintenance_plan(rows)
        rows = _find_sheet(wb, "开停机不满足最小约束时间机组信息")
        if rows:
            structured["units_under_72h"] = units_under_min_uptime(rows)
    finally:
        wb.close()
    return series, structured


def load_actual_file(path):
    """信息披露查询实际信息 -> 96 点序列字典。"""
    series = {}
    wb = Workbook(path)
    try:
        series.update(read_disclosure_fields(wb, "actual"))
        rows = _find_sheet(wb, "负荷实际信息")
        if rows:
            s = channel_series(rows, "统调负荷(MW)")
            if s:
                series["da_system_load_actual"] = s
            # 该表其余通道即「电网运行数据」，逐通道成列（grid_operation_*）
            for short, channel in GRID_CHANNELS:
                s = channel_series(rows, channel)
                if s:
                    series["grid_operation_" + short] = s
        rows = _find_sheet(wb, "地方电实际信息")
        if rows:
            for channel, key in (("风电(MW)", "system_wind_actual"),
                                 ("光伏(MW)", "system_solar_actual")):
                s = channel_series(rows, channel)
                if s:
                    series[key] = s
        rows = _find_sheet(wb, "机组出力情况")
        if rows:
            s = item_series(rows, "发电总出力(MW)")
            if s:
                series["gen_rt_power"] = s
        rows = _find_sheet(wb, "西电东送各通道实际信息")
        if rows:
            series["rt_tie_line"] = summed_series(rows)
        rows = _find_sheet(wb, "备用实际信息")
        if rows:
            for item, key in (("正备用(MW)", "rt_reserve_positive"),
                              ("负备用(MW)", "rt_reserve_negative")):
                s = item_series(rows, item)
                if s:
                    series[key] = s
    finally:
        wb.close()
    return series


def load_actual_text_file(path):
    """实际披露的线路停运情况，按2.2.4保留原始长文本，不生成数值列。"""
    with Workbook(path) as wb:
        rows = _find_sheet(wb, "线路停运情况")
        if not rows:
            return {}
        header = _header(rows)
        if "内容" not in header:
            raise ValueError("%s: 线路停运情况缺少内容列" % path.name)
        index = header.index("内容")
        values = [str(row[index]) for row in rows[1:]
                  if index < len(row) and row[index] is not None and str(row[index]).strip()]
        return {"line_outage_info": "\n".join(values)} if values else {}


def find_interval_file(directory):
    """目录 -> 覆盖区间最晚的 20260101-*.xlsx（电价 / 用户负荷，文件名即日期区间）。"""
    if not directory.is_dir():
        return None
    cands = sorted(p for p in directory.iterdir()
                   if p.is_file() and p.name.endswith(".xlsx") and p.name.startswith("20260101-"))
    return cands[-1] if cands else None


def find_declaration_file(directory):
    """申报记录目录 -> 最新的 xlsx。"""
    if not directory.is_dir():
        return None
    cands = sorted(p for p in directory.iterdir() if p.is_file() and p.name.endswith(".xlsx"))
    return cands[-1] if cands else None


def load_hour_file(path):
    """「日期 + 0时..23时」单 sheet 文件（电价 / 用户负荷）-> {date: [v0..v23]}。"""
    out = {}
    wb = Workbook(path)
    try:
        rows = wb.rows("Sheet1")
    finally:
        wb.close()
    if not rows:
        return out
    header = _header(rows)
    if "日期" not in header:
        raise ValueError("%s: 未找到「日期」列" % path)
    i_date = header.index("日期")
    hour_cols = []
    for h in range(24):
        name = "%d时" % h
        if name not in header:
            raise ValueError("%s: 未找到「%s」列" % (path, name))
        hour_cols.append(header.index(name))
    for r in rows[1:]:
        d = as_date_str(r[i_date]) if i_date < len(r) else None
        if not d:
            continue
        out[d] = [as_float(r[j]) if j < len(r) else None for j in hour_cols]
    return out


def _date_of_cell(cell, sheet_month=None):
    """申报记录表头单元格 -> 'YYYY-MM-DD'（支持 Excel 日期序列号与文本）。"""
    if cell is None:
        return None
    if isinstance(cell, float):
        return excel_serial_to_date(cell) if 20000 <= cell <= 80000 else None
    s = _s(cell)
    if not s:
        return None
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", s)
    if m:
        return "%04d-%02d-%02d" % (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.match(r"^(\d{1,2})月(\d{1,2})日?$", s)  # 如「6月1」，年份取所在 sheet
    if m:
        month = int(m.group(1))
        year = DEFAULT_YEAR + (1 if (sheet_month and month < sheet_month) else 0)
        return "%04d-%02d-%02d" % (year, month, int(m.group(2)))
    return None


def load_declaration_file(path):
    """申报记录 -> {date: [v0..v23]}。

    结构：sheet = 月份，行 = `0时`–`23时`，列 = 日期（Excel 日期序列号或文本）。
    同一个日期可能出现在相邻月份 sheet（如 5 月 sheet 末尾带一列 `6月1`），
    此时优先取「所属月份 sheet」的值。
    """
    cands = {}
    wb = Workbook(path)
    try:
        for sheet in wb.sheet_names():
            rows = wb.rows(sheet)
            if not rows:
                continue
            m = re.match(r"^(\d{1,2})月$", sheet)
            sheet_month = int(m.group(1)) if m else None
            hours = {}
            for r in rows[1:]:
                hm = re.match(r"^(\d{1,2})时$", _s(r[0]))
                if hm and 0 <= int(hm.group(1)) <= 23:
                    hours[int(hm.group(1))] = r
            if len(hours) != 24:
                print("  ! %s / sheet %s：小时行 %d 行（应为 24）"
                      % (path.name, sheet, len(hours)), file=sys.stderr)
            for j, cell in enumerate(rows[0]):
                if j == 0:
                    continue
                d = _date_of_cell(cell, sheet_month)
                if not d:
                    continue
                vals = [as_float(hours[h][j]) if j < len(hours[h]) else None
                        for h in sorted(hours)]
                prio = 0 if (sheet_month and int(d[5:7]) == sheet_month) else 1
                old = cands.get(d)
                if old is None or prio < old[0]:
                    cands[d] = (prio, vals)
    finally:
        wb.close()
    return {d: v for d, (_, v) in cands.items()}


def load_clear_file(path, keyword):
    """出清电量文件 -> [v0..v23]（「-{keyword}（全部）」sheet 的 电量(MWh) 列）。"""
    wb = Workbook(path)
    try:
        name = None
        for n in wb.sheet_names():
            if n.endswith("（全部）") and keyword in n:
                name = n
                break
        if name is None:
            return None
        rows = wb.rows(name)
    finally:
        wb.close()
    if not rows or len(rows[0]) < 2 or not _s(rows[0][1]).startswith("电量"):
        return None
    vals = [as_float(r[1]) if len(r) > 1 else None for r in rows[1:]]
    while vals and vals[-1] is None:
        vals.pop()
    return vals or None


def scan_dir(directory):
    """目录 -> {date: path}（同日多份文件保留第一个并告警）。"""
    out = {}
    if not directory.is_dir():
        return out
    for p in sorted(directory.iterdir()):
        if not p.is_file() or not p.name.endswith(".xlsx"):
            continue
        m = DATE_RE.search(p.name)
        if not m:
            continue
        d = m.group(1)
        if d in out:
            print("  ! %s 同日多份文件，忽略 %s" % (d, p.name), file=sys.stderr)
            continue
        out[d] = p
    return out


def scan_info(prefix):
    """信息披露 -> {date: path}，prefix 如「信息披露查询预测信息」。"""
    out = {}
    if not INFO_ROOT.is_dir():
        return out
    for month_dir in sorted(INFO_ROOT.iterdir()):
        if not month_dir.is_dir():
            continue
        for p in sorted(month_dir.iterdir()):
            if not p.is_file() or not p.name.endswith(".xlsx"):
                continue
            if not p.name.startswith(prefix):
                continue
            m = DATE_RE.search(p.name)
            if m:
                out[m.group(1)] = p
    return out


def to_wide96(src, next_src):
    """96 点披露序列 -> 96 点宽表列（24:00 取次日文件 00:00）。"""
    out = [src.get(t) for t in WIDE_TIMES[:-1]]
    out.append((next_src or {}).get("00:00"))
    return out


def wide_column(mapping, date, key, next_date):
    """从 {date: {key: 96点序列}} 取 96 点宽表列（次日用于补 24:00）。"""
    s = mapping.get(date, {}).get(key)
    if s is None:
        return [None] * 96
    nxt = mapping.get(next_date, {}) if next_date else {}
    return to_wide96(s, nxt.get(key))


def hours_column(mapping, date, next_date):
    """从 {date: [24 点小时值]} 取 96 点宽表列（24:00 取次日 0 时）。"""
    vals = mapping.get(date)
    if not vals:
        return [None] * 96
    col = broadcast_hours(vals)
    nxt = mapping.get(next_date) if next_date else None
    col.append(nxt[0] if nxt else None)
    return col


def fmt(value):
    if value is None:
        return ""
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return repr(round(value, 6))
    return str(value)


def write_csv(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "time"] + columns)
        for date, cols in rows:
            for i, t in enumerate(WIDE_TIMES):
                w.writerow([date, t] + [fmt(cols[c][i]) for c in columns])


def coverage(rows, cols):
    out = []
    for c in cols:
        days = sum(1 for _, m in rows if any(v is not None for v in m[c]))
        pts = sum(1 for _, m in rows for v in m[c] if v is not None)
        out.append((c, days, len(rows), pts))
    return out


def print_report(da_rows, rt_rows, decl_rows, last_date):
    print("\n覆盖率（按列统计有值天数 / 总天数）：")
    for label, rows, cols in (("日前", da_rows, DA_COLUMNS),
                              ("实时", rt_rows, RT_COLUMNS),
                              ("申报记录", decl_rows, DECL_COLUMNS)):
        print("  [%s]" % label)
        for c, days, total, pts in coverage(rows, cols):
            print("    %-34s %3d/%d 天，%6d 点" % (c, days, total, pts))
    if decl_rows:
        print("  申报记录日期范围：%s ~ %s"
              % (decl_rows[0][0], decl_rows[-1][0]))
    print("  末点 24:00 需次日数据，%s 无次日数据（该点留空）" % last_date)


def main():
    ap = argparse.ArgumentParser(description="构建日前/实时现货信息宽表")
    ap.add_argument("--start", help="起始日期 YYYY-MM-DD")
    ap.add_argument("--end", help="结束日期 YYYY-MM-DD")
    ap.add_argument("--out-dir", default=str(OUT_DIR), help="输出目录")
    args = ap.parse_args()

    forecast_files = scan_info("信息披露查询预测信息")
    actual_files = scan_info("信息披露查询实际信息")
    da_clear_files = scan_dir(DA_CLEAR_DIR)
    rt_clear_files = scan_dir(RT_CLEAR_DIR)
    print("源文件：预测 %d 天 / 实际 %d 天 / 日前出清 %d 天 / 实时出清 %d 天"
          % (len(forecast_files), len(actual_files), len(da_clear_files), len(rt_clear_files)))

    def load_interval(name, directory):
        path = find_interval_file(directory)
        if path:
            data = load_hour_file(path)
            print("%s文件：%s（%d 天）" % (name, path.name, len(data)))
            return data
        print("  ! %s 下未找到 20260101-*.xlsx" % directory, file=sys.stderr)
        return {}

    da_price = load_interval("日前电价", DA_PRICE_DIR)
    rt_price = load_interval("实时电价", RT_PRICE_DIR)
    user_load = load_interval("用户负荷", USER_LOAD_DIR)

    decl_file = find_declaration_file(DECL_DIR)
    if decl_file:
        decl_all = load_declaration_file(decl_file)
        print("申报记录文件：%s（%d 天）" % (decl_file.name, len(decl_all)))
    else:
        decl_all = {}
        print("  ! %s 下未找到 xlsx" % DECL_DIR, file=sys.stderr)

    dates = sorted(set(forecast_files) | set(actual_files) | set(da_clear_files)
                   | set(rt_clear_files) | set(da_price) | set(rt_price) | set(user_load))
    if args.start:
        dates = [d for d in dates if d >= args.start]
    if args.end:
        dates = [d for d in dates if d <= args.end]
    if not dates:
        print("没有可用日期", file=sys.stderr)
        return 1
    print("日期范围：%s ~ %s，共 %d 天" % (dates[0], dates[-1], len(dates)))

    # 1) 披露文件：96 点序列 + 结构化（补 24:00 需次日文件，先整段入内存）
    forecast_series, structured = {}, {}
    for i, d in enumerate(dates, 1):
        p = forecast_files.get(d)
        if p:
            s, st = load_forecast_file(p)
            forecast_series[d] = s
            if st:
                structured[d] = st
        else:
            forecast_series[d] = {}
        if i % 50 == 0 or i == len(dates):
            print("  预测信息披露已解析 %d/%d 天" % (i, len(dates)))
    actual_series = {}
    for i, d in enumerate(dates, 1):
        p = actual_files.get(d)
        actual_series[d] = load_actual_file(p) if p else {}
        if p:
            structured.setdefault(d, {}).update(load_actual_text_file(p))
        if i % 50 == 0 or i == len(dates):
            print("  实际信息披露已解析 %d/%d 天" % (i, len(dates)))

    # 2) 24 点源（出清电量）保持 24 点，组装时再展开为 96 点
    da_clear24, rt_clear24 = {}, {}
    for i, d in enumerate(dates, 1):
        if d in da_clear_files:
            v = load_clear_file(da_clear_files[d], "日前")
            if v:
                da_clear24[d] = v
        if d in rt_clear_files:
            v = load_clear_file(rt_clear_files[d], "实时")
            if v:
                rt_clear24[d] = v
        if i % 50 == 0 or i == len(dates):
            print("  出清电量已解析 %d/%d 天" % (i, len(dates)))

    # 3) 组装宽表
    da_rows, rt_rows = [], []
    for i, d in enumerate(dates):
        nxt = dates[i + 1] if i + 1 < len(dates) else None
        f_cur = forecast_series.get(d, {})
        da = {
            "da_uniform_price": hours_column(da_price, d, nxt),
            "da_system_load_forecast": wide_column(forecast_series, d, "da_system_load_forecast", nxt),
            "system_wind_forecast": wide_column(forecast_series, d, "system_wind_forecast", nxt),
            "system_solar_forecast": wide_column(forecast_series, d, "system_solar_forecast", nxt),
            "tie_line_da": wide_column(forecast_series, d, "tie_line_da", nxt),
            "maintenance_capacity": broadcast_scalar(f_cur.get("maintenance_capacity")),
            "reserve_positive": wide_column(forecast_series, d, "reserve_positive", nxt),
            "reserve_negative": wide_column(forecast_series, d, "reserve_negative", nxt),
            "reserve_primary_frequency": wide_column(forecast_series, d, "reserve_primary_frequency", nxt),
            "da_a_class_power_forecast": wide_column(forecast_series, d, "da_a_class_power_forecast", nxt),
            "da_b_class_power_forecast": wide_column(forecast_series, d, "da_b_class_power_forecast", nxt),
            "da_local_generation_forecast": wide_column(forecast_series, d, "da_local_generation_forecast", nxt),
            "da_system_load_actual": wide_column(actual_series, d, "da_system_load_actual", nxt),
            "system_wind_actual": wide_column(actual_series, d, "system_wind_actual", nxt),
            "system_solar_actual": wide_column(actual_series, d, "system_solar_actual", nxt),
            "da_clear_volume": hours_column(da_clear24, d, nxt),
            "user_loads": hours_column(user_load, d, nxt),
        }
        rt = {
            "rt_uniform_price": hours_column(rt_price, d, nxt),
            "rt_volume": hours_column(rt_clear24, d, nxt),
            "rt_tie_line": wide_column(actual_series, d, "rt_tie_line", nxt),
            "rt_reserve_positive": wide_column(actual_series, d, "rt_reserve_positive", nxt),
            "rt_reserve_negative": wide_column(actual_series, d, "rt_reserve_negative", nxt),
            "gen_rt_power": wide_column(actual_series, d, "gen_rt_power", nxt),
        }
        for field in DISCLOSURE_FIELDS:
            key = field["name"]
            target, values = (da, forecast_series) if field["source"] == "forecast" else (rt, actual_series)
            target[key] = (broadcast_scalar(values.get(d, {}).get(key))
                           if field["granularity"] == "daily_scalar"
                           else wide_column(values, d, key, nxt))
        for short, _ in GRID_CHANNELS:
            rt["grid_operation_" + short] = wide_column(actual_series, d, "grid_operation_" + short, nxt)
        da_rows.append((d, da))
        rt_rows.append((d, rt))

    # 4) 申报记录（调整系数）单独成表
    decl_dates = sorted(d for d in decl_all
                        if (not args.start or d >= args.start) and (not args.end or d <= args.end))
    decl_rows = []
    for i, d in enumerate(decl_dates):
        nxt = decl_dates[i + 1] if i + 1 < len(decl_dates) else None
        decl_rows.append((d, {"declaration_ratio": hours_column(decl_all, d, nxt)}))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "日前现货信息.csv", DA_COLUMNS, da_rows)
    write_csv(out_dir / "实时现货信息.csv", RT_COLUMNS, rt_rows)
    write_csv(out_dir / "申报记录.csv", DECL_COLUMNS, decl_rows)
    with (out_dir / "日前现货信息_structured.json").open("w", encoding="utf-8") as fh:
        json.dump(structured, fh, ensure_ascii=False, indent=1, sort_keys=True)

    print("\n输出：")
    print("  %s（%d 天 × 96 点，%d 列）" % (out_dir / "日前现货信息.csv", len(da_rows), len(DA_COLUMNS)))
    print("  %s（%d 天 × 96 点，%d 列）" % (out_dir / "实时现货信息.csv", len(rt_rows), len(RT_COLUMNS)))
    print("  %s（%d 天 × 96 点，%d 列）" % (out_dir / "申报记录.csv", len(decl_rows), len(DECL_COLUMNS)))
    print("  %s（%d 天结构化）" % (out_dir / "日前现货信息_structured.json", len(structured)))
    print_report(da_rows, rt_rows, decl_rows, dates[-1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
