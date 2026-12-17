"""Fixed layout rules shared by the Guangdong uploader and disclosure parser."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from unicodedata import normalize


class DisclosureFormatError(ValueError):
    """The source cannot be mapped to a unique, usable series."""


with Path(__file__).with_suffix(".json").open(encoding="utf-8") as stream:
    FORMAT = json.load(stream)

QUARTERS = frozenset("%02d:%02d" % (h, m) for h in range(24) for m in range(0, 60, 15))
HEADER_SCAN_ROWS = FORMAT["header_scan_rows"]
PRICE_ROLES = {"dayahead_price", "realtime_price"}


@dataclass(frozen=True)
class Curve:
    sheet: str
    values: dict


def label(value):
    return "".join(normalize("NFKC", value).split()) if isinstance(value, str) else ""


def file_role(name):
    name = label(name)
    roles = [role for role, rule in FORMAT["file_roles"].items()
             if all(part in name for part in rule["contains"])
             and any(alias in name for alias in rule["aliases"])]
    if len(roles) > 1:
        raise DisclosureFormatError("文件名同时匹配多个披露类型")
    return roles[0] if roles else None


def cell(row, index):
    return row[index] if index < len(row) else None


def time_columns(header):
    return [(i, title.zfill(5)) for i, title in enumerate(header) if title.zfill(5) in QUARTERS]


def find_header(rows, groups, compact_header=None):
    for index, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        header = [label(value) for value in row]
        cols = [[i for i, title in enumerate(header) if title in names] for names in groups]
        if compact_header and not cols[0]:
            cols[0] = [i for i, title in enumerate(header) if title == compact_header]
        times = time_columns(header)
        if not all(cols) or not times:
            continue
        if any(len(group) != 1 for group in cols) or len(times) != len({title for _, title in times}):
            raise DisclosureFormatError("指标列或刻点表头重复")
        return tuple(group[0] for group in cols), times, rows[index + 1:]
    return None


def load_header(rows):
    rule = FORMAT["load_table"]
    header = find_header(rows, [rule["metric_headers"]], rule["compact_metric_header"])
    if header is None:
        raise DisclosureFormatError(f"前 {HEADER_SCAN_ROWS} 行内未找到可识别的指标列和 15 分钟刻点表头")
    return header


def numeric(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value.replace(",", "") if isinstance(value, str) else value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def find_curve(book, role):
    names = book.sheet_names()
    if role in PRICE_ROLES:
        rule = FORMAT["price_table"]
        groups = [rule["node_headers"], rule["metric_headers"]]
        expected = [rule["scope_labels"], rule["price_labels"]]
        opposite = "实时" if role == "dayahead_price" else "日前"
        named = [name for name in names if opposite not in label(name)]
        candidates = [name for name in named if rule["sheet_hint"] in label(name)] or named
    else:
        rule = FORMAT["load_table"]
        candidates = [name for name in names
                      if name.startswith(tuple(rule["sheet_prefixes"][role]))]
        expected = [rule["load_labels"]]

    matches, other_scope_metrics = [], []
    for name in candidates:
        try:
            rows = book.rows(name)
            table = find_header(rows, groups) if role in PRICE_ROLES else load_header(rows)
        except DisclosureFormatError as error:
            raise DisclosureFormatError(f"工作表「{name}」的{error}") from error
        if not table:
            continue
        columns, times, rows = table
        for row in rows:
            labels = [label(cell(row, col)) for col in columns]
            if labels[0] not in expected[0]:
                continue
            if len(labels) == 2 and labels[1] not in expected[1]:
                other_scope_metrics.append(f"「{name}」的「{labels[1] or '空数据项'}」")
                continue
            matches.append(Curve(name, {title: numeric(cell(row, col)) for col, title in times}))

    if not matches and other_scope_metrics:
        found = "、".join(dict.fromkeys(other_scope_metrics))
        supported = "、".join(expected[1])
        raise DisclosureFormatError(f"全省行的指标或单位不符，发现 {found}，需要「{supported}」")
    if len(matches) != 1:
        context = "、".join(dict.fromkeys(match.sheet for match in matches)) or "、".join(candidates[:5])
        what = FORMAT["file_roles"][role]["label"]
        why = "匹配到多个数据行" if matches else "找不到唯一有效的数据行"
        suffix = f"（工作表：{context}）" if context else ""
        raise DisclosureFormatError(f"{what}{why}{suffix}")
    curve = matches[0]
    if all(value is None for value in curve.values.values()):
        raise DisclosureFormatError(f"工作表「{curve.sheet}」的曲线没有有效数值")
    return curve
