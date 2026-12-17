"""Create a compatibility copy of plain node-price workbooks for an older parser."""

from io import BytesIO
import re
from zipfile import ZipFile
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from _vendor.xlsx_lite import NS

FORMULA = re.compile(rb"<(?:[\w.-]+:)?f(?:\s|/?>)")
DEPENDENT_PARTS = ("xl/externalLinks/", "xl/charts/", "xl/pivot", "xl/drawings/", "xl/tables/")


def legacy_price_sheet(source, original_sheet, new_sheet):
    with ZipFile(source) as old:
        workbook = old.read("xl/workbook.xml")
        root = ElementTree.fromstring(workbook)
        sheets = tuple(root.iter(NS + "sheet"))
        if any(s.get("name") == new_sheet for s in sheets):
            raise ValueError("兼容页名和现有工作表重名")
        if any(root.iter(NS + "definedName")) or any(
                name.startswith(DEPENDENT_PARTS) for name in old.namelist()
        ) or any(
                FORMULA.search(old.read(name)) for name in old.namelist()
                if name.startswith("xl/worksheets/") and name.endswith(".xml")
        ):
            raise ValueError("工作簿含公式或关联对象，请使用支持新版页名的解析环境")

        # Replace just the validated sheet name. Preserve namespace declarations and other parts.
        quoted_name = escape(original_sheet, {'"': "&quot;"})
        needle = b'name="' + quoted_name.encode("utf-8") + b'"'
        if workbook.count(needle) != 1:
            raise ValueError("无法唯一定位原工作表名称，请使用支持新版页名的解析环境")
        workbook = workbook.replace(needle, b'name="' + new_sheet.encode("utf-8") + b'"', 1)
        data = BytesIO()
        with ZipFile(data, "w") as new:
            for info in old.infolist():
                part = workbook if info.filename == "xl/workbook.xml" else old.read(info)
                new.writestr(info, part)
        return data.getvalue()
