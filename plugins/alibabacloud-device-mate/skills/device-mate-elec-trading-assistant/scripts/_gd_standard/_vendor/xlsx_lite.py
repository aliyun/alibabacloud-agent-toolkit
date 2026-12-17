"""纯标准库 xlsx 读取器（无 openpyxl/pandas 依赖）。

只实现本任务需要的子集：
- 读取 xl/workbook.xml 与 rels，得到「sheet 名 -> 内部路径」映射；
- 读取 xl/sharedStrings.xml（共享字符串）；
- 按需解析指定 sheet 的 <sheetData>，返回 行 x 列 的二维表。

单元格取值规则：
- t="s"          -> 共享字符串
- t="inlineStr"  -> <is><t> 内联字符串
- t="str"        -> 公式字符串结果
- 其它/无 t      -> 数字（能转 float 就转，否则原样返回字符串）
- 空单元格       -> None
"""

import re
import zipfile
from xml.etree import ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

_CELL_REF = re.compile(r"([A-Za-z]+)")


def col_index(ref):
    """'AB12' -> 27（0 基列号）"""
    m = _CELL_REF.match(ref or "")
    if not m:
        return None
    n = 0
    for ch in m.group(1).upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


class Workbook:
    """一个 xlsx 文件；sheet 按需解析。"""

    def __init__(self, path):
        self.path = str(path)
        self._zip = zipfile.ZipFile(self.path)
        root = ET.fromstring(self._zip.read("xl/workbook.xml"))
        rels = ET.fromstring(self._zip.read("xl/_rels/workbook.xml.rels"))
        rid2target = {r.get("Id"): r.get("Target") for r in rels}
        self.sheets = {}
        for sheet in root.iter(NS + "sheet"):
            target = rid2target.get(sheet.get(RNS + "id"))
            if not target:
                continue
            target = target.lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            self.sheets[sheet.get("name")] = target
        self._sst = None
        self._cache = {}

    def close(self):
        self._zip.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def shared_strings(self):
        if self._sst is None:
            try:
                data = self._zip.read("xl/sharedStrings.xml")
            except KeyError:
                self._sst = []
            else:
                root = ET.fromstring(data)
                self._sst = [
                    "".join(t.text or "" for t in si.iter(NS + "t"))
                    for si in root.iter(NS + "si")
                ]
        return self._sst

    def sheet_names(self):
        return list(self.sheets)

    def rows(self, name):
        """返回二维列表 [[cell, ...], ...]，列宽为该 sheet 最大列数，空位为 None。"""
        if name in self._cache:
            return self._cache[name]
        try:
            target = self.sheets[name]
        except KeyError:
            raise KeyError("sheet not found: %s (have: %s)" % (name, list(self.sheets)))
        root = ET.fromstring(self._zip.read(target))
        sst = self.shared_strings()
        data = {}
        width = 0
        for row in root.iter(NS + "row"):
            r = int(row.get("r") or (len(data) + 1))
            cells = {}
            for c in row.iter(NS + "c"):
                col = col_index(c.get("r"))
                if col is None:
                    col = (max(cells) + 1) if cells else 0
                t = c.get("t")
                v = c.find(NS + "v")
                if t == "s":
                    val = sst[int(v.text)] if (v is not None and v.text not in (None, "")) else None
                elif t == "inlineStr":
                    is_el = c.find(NS + "is")
                    val = "".join(x.text or "" for x in is_el.iter(NS + "t")) if is_el is not None else None
                elif t == "str":
                    val = v.text if v is not None else None
                elif t == "e":
                    val = None
                else:
                    val = None
                    if v is not None and v.text not in (None, ""):
                        try:
                            val = float(v.text)
                        except ValueError:
                            val = v.text
                cells[col] = val
            if cells:
                width = max(width, max(cells) + 1)
                # 同号行可能重复出现（含空行）：只合并非空单元格，避免空行覆盖数据行
                data.setdefault(r, {}).update(cells)
        out = []
        for r in sorted(data):
            cells = data[r]
            out.append([cells.get(i) for i in range(width)])
        self._cache[name] = out
        return out


def excel_serial_to_date(serial):
    """Excel 1900 日期序列号 -> 'YYYY-MM-DD'（用于个别把日期存成数字的列）。"""
    import datetime
    base = datetime.date(1899, 12, 30)
    return (base + datetime.timedelta(days=int(serial))).isoformat()


def as_date_str(value):
    """把单元格值尽量转成 'YYYY-MM-DD'；无法判断时返回 None。"""
    if value is None:
        return None
    if isinstance(value, float):
        if 20000 <= value <= 80000:  # 1954-01-01 ~ 2119 年
            return excel_serial_to_date(value)
        return None
    s = str(value).strip()
    if not s:
        return None
    return s[:10]


def as_float(value):
    """数值单元格 -> float；空/非数值返回 None（'-' 等占位符也视为空）。"""
    if value is None:
        return None
    if isinstance(value, float):
        return value
    s = str(value).strip().replace(",", "")
    if not s or s in {"-", "--", "/", "N/A", "null", "None"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None
