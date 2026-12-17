"""Resolve disclosure workbooks and present normalized tables to the parser."""

from datetime import date
import re

import gd_disclosure_format as fmt

ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
HOUR = re.compile(r"(\d{1,2})(?::00|时)")
DATE_COLUMNS = {"日期", "交易日期", "用电日期", "数据日期"}
ITEM_COLUMNS = {"数据项", "类型", "指标名称", "通道名称", "时刻"}
CLEAR_TIME_COLUMNS = {"时刻", "时间", "出清时刻", "时段"}
CLEAR_VALUE_COLUMNS = {"电量(MWh)", "出清电量(MWh)"}


def hour_index(value):
    match = HOUR.fullmatch(fmt.label(value))
    hour = int(match[1]) if match else -1
    return hour if 0 <= hour < 24 else None


def names_for(book, role):
    if role in ("forecast", "actual"):
        prefixes = fmt.FORMAT["load_table"]["sheet_prefixes"][role]
        return [name for name in book.sheet_names()
                if any(fmt.label(name).startswith(prefix) for prefix in prefixes)]
    return book.sheet_names()


def identity(filename, book):
    """File name hints and workbook signatures converge on one role and data date."""
    role = fmt.file_role(filename)
    if role is None:
        names = [fmt.label(name) for name in book.sheet_names()]
        candidates = []
        for stage, key in (("日前", "dayahead_price"), ("实时", "realtime_price")):
            hinted = any(stage + mark in name for name in names
                         for mark in ("节点电价", "出清结果-节点详情"))
            if hinted or (stage in filename and any(mark in filename for mark in ("节点详情", "节点电价"))):
                candidates.append(key)
        for key in ("forecast", "actual"):
            if names_for(book, key):
                candidates.append(key)
        if any("出清电量" in n and ("日前" in n or "实时" in n) and "全部" in n for n in names):
            candidates.append("clear_volume")
        if not candidates and (any(mark in filename for mark in ("售电", "分时", "用电量"))
                               or any("分时电量" in n for n in names)):
            if user_table(book):
                candidates.append("user_load")
        if len(candidates) > 1:
            raise fmt.DisclosureFormatError("工作簿同时符合多个披露类型")
        role = candidates[0] if candidates else None
        if role is None:
            price = fmt.FORMAT["price_table"]
            price_headers = any(
                fmt.find_header(book.rows(name), [price["node_headers"], price["metric_headers"]])
                is not None for name in book.sheet_names()
            )
            if (price_headers or any("节点电价" in n or "出清结果-节点详情" in n for n in names)
                    or any(mark in filename for mark in ("节点电价", "节点详情"))):
                raise fmt.DisclosureFormatError("节点电价工作簿无法确认日前或实时口径")
    if role in fmt.PRICE_ROLES:
        curve = fmt.find_curve(book, role)
        candidates = [curve.sheet]
    elif role in ("forecast", "actual"):
        candidates = names_for(book, role)
    elif role == "clear_volume":
        candidates = [name for name in book.sheet_names() if "全部" in name]
    else:
        return role, None

    filename_days = set(ISO_DAY.findall(fmt.label(filename)))
    sheet_days = {day for name in candidates for day in ISO_DAY.findall(fmt.label(name))}
    days = filename_days | sheet_days
    if len(days) > 1:
        raise fmt.DisclosureFormatError("文件名与关键工作表的数据日期不一致或不唯一")
    if not days:
        raise fmt.DisclosureFormatError("文件名和关键工作表内均缺少完整数据日期")
    try:
        return role, date.fromisoformat(days.pop()).isoformat()
    except ValueError as error:
        raise fmt.DisclosureFormatError("披露数据日期不合法") from error


def clear_curves(book):
    """Use hourly timestamps and named columns to resolve all-scope volume curves."""
    curves = {}
    for sheet in book.sheet_names():
        name = fmt.label(sheet)
        sides = [side for side in ("日前", "实时") if side in name]
        if "全部" not in name or len(sides) != 1:
            continue
        for index, row in enumerate(book.rows(sheet)[:fmt.HEADER_SCAN_ROWS]):
            header = [fmt.label(value) for value in row]
            times = [i for i, title in enumerate(header) if title in CLEAR_TIME_COLUMNS]
            quantities = [i for i, title in enumerate(header) if title in CLEAR_VALUE_COLUMNS]
            if not (times and quantities):
                continue
            side = sides[0]
            if len(times) != 1 or len(quantities) != 1 or side in curves:
                raise fmt.DisclosureFormatError(f"工作表「{sheet}」的出清电量候选不唯一")
            values = {}
            for record in book.rows(sheet)[index + 1:]:
                hour = hour_index(fmt.cell(record, times[0]))
                if hour is None:
                    continue
                if hour in values:
                    raise fmt.DisclosureFormatError(f"工作表「{sheet}」的出清时刻重复")
                values[hour] = fmt.numeric(fmt.cell(record, quantities[0]))
            if any(v is not None for v in values.values()):
                curves[side] = [values.get(hour) for hour in range(24)]
            break
    if not curves:
        raise fmt.DisclosureFormatError("没有可用的日前或实时全量出清电量工作表")
    return curves


def user_table(book):
    """Find the unique date-by-hour sheet and its numbered columns."""
    candidates = []
    for sheet in book.sheet_names():
        rows = book.rows(sheet)
        for i, row in enumerate(rows[:fmt.HEADER_SCAN_ROWS]):
            labels = [fmt.label(value) for value in row]
            date_cols = [j for j, name in enumerate(labels) if name in DATE_COLUMNS]
            hours = [(hour_index(value), j) for j, value in enumerate(row)]
            hours = [(hour, j) for hour, j in hours if hour is not None]
            if not hours:
                continue
            # Some legacy exports put dates below a blank first header.
            if not date_cols and labels and not labels[0] and any(
                    day_text(fmt.cell(record, 0)) for record in rows[i+1:i+6]):
                date_cols = [0]
            if not date_cols:
                continue
            if len(date_cols) != 1 or len(hours) != len({hour for hour, _ in hours}):
                raise fmt.DisclosureFormatError(f"工作表「{sheet}」的日期列或小时列重复")
            candidates.append((date_cols[0], hours, rows[i+1:]))
            break
    if len(candidates) > 1:
        raise fmt.DisclosureFormatError("分时电量工作簿内有多个匹配工作表")
    return candidates[0] if candidates else None


def day_text(value):
    text = str(value or "").strip()
    return bool(re.fullmatch(r"\d{8}(?:\.0)?|\d{4}-\d{2}-\d{2}|\d{5}(?:\.0)?", text))


def normalize_item_rows(rows):
    header = fmt.find_header(rows, [ITEM_COLUMNS])
    if header is None:
        raise fmt.DisclosureFormatError("未找到数据项列和 15 分钟刻点表头")
    (item,), times, body = header
    return [["数据项", *(title for _, title in times)]] + [
        [fmt.label(fmt.cell(row, item)), *(fmt.cell(row, col) for col, _ in times)]
        for row in body if fmt.label(fmt.cell(row, item))
    ]


def normalize_scalar_rows(rows, columns):
    for index, row in enumerate(rows[:fmt.HEADER_SCAN_ROWS]):
        header = [fmt.label(v) for v in row]
        found = [field for field in columns if fmt.label(field) in header]
        if not found:
            continue
        if any(header.count(fmt.label(field)) != 1 for field in found):
            raise fmt.DisclosureFormatError("容量列重复")
        indices = [header.index(fmt.label(field)) for field in found]
        return [found] + [[fmt.cell(record, col) for col in indices] for record in rows[index+1:]]
    raise fmt.DisclosureFormatError("未找到容量和单位对应的列")
