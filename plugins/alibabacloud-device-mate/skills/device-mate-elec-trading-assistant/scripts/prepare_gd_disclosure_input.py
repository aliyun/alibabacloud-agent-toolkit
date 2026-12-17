#!/usr/bin/env python3
"""Prepare a Guangdong disclosure folder or an existing ZIP for upload."""

import argparse
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
from tempfile import TemporaryDirectory, mkdtemp
import unicodedata
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from xml.etree.ElementTree import ParseError

sys.path.insert(0, str(Path(__file__).resolve().parent / "_gd_standard"))
from _vendor.xlsx_lite import Workbook
import gd_disclosure_format as disclosure
import gd_canonical_input as canonical
from parse_origin_package import normalize_package
from legacy_gd_price import legacy_price_sheet


WORKBOOK_SUFFIXES = {".xlsx", ".xlsm"}
PRICE_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
FORECAST_DATE = re.compile(r"预测信息\s*\(\s*(\d{4}-\d{2}-\d{2})\s*\)")


def walk_error(error):
    raise error


def disclosure_workbooks(source):
    workbooks = {}
    for root, dirs, files in os.walk(source, onerror=walk_error, followlinks=False):
        dirs[:] = sorted(name for name in dirs if name != "__MACOSX")
        for name in sorted(files):
            path = Path(root) / name
            if name.startswith(("~$", "._")) or path.suffix.lower() not in WORKBOOK_SUFFIXES:
                continue
            relative = path.relative_to(source)
            if not stat.S_ISREG(path.lstat().st_mode):
                raise ValueError(f"披露表须为实际文件：{relative}")
            if "\\" in name:
                raise ValueError(f"披露表文件名含路径分隔符：{relative}")
            basename = unicodedata.normalize("NFC", name).casefold()
            if basename in workbooks:
                other = workbooks[basename].relative_to(source)
                raise ValueError(f"发现同名披露表，无法确定平台应使用哪一份：{other}、{relative}")
            workbooks[basename] = path
    if not workbooks:
        raise ValueError("文件夹中没有可上传的 .xlsx 或 .xlsm 披露表")
    return list(workbooks.values())


def archive_workbooks(archive):
    workbooks = {}
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        name = entry.filename
        if not entry.flag_bits & 0x800:
            try:
                name = name.encode("cp437").decode("gbk")
            except UnicodeError:
                pass
        parts = name.split("/")
        basename = parts[-1]
        if "__MACOSX" in parts or basename.startswith(("~$", "._")) \
                or Path(basename).suffix.lower() not in WORKBOOK_SUFFIXES:
            continue
        if any(part in ("", ".", "..") for part in parts) or "\\" in name \
                or stat.S_ISLNK(entry.external_attr >> 16):
            raise disclosure.DisclosureFormatError(f"压缩包内工作簿路径不可用，{name}")
        key = unicodedata.normalize("NFC", basename).casefold()
        if key in workbooks:
            raise disclosure.DisclosureFormatError(f"压缩包内存在同名披露表，{basename}")
        workbooks[key] = (basename, entry)
    return list(workbooks.values())


def check_date(filenames, target_date):
    if target_date is None:
        return {"date_check": "not_requested"}
    candidates = set()
    for name in filenames:
        if name.startswith(("~$", "._")) or Path(name).suffix.lower() not in WORKBOOK_SUFFIXES:
            continue
        for candidate in FORECAST_DATE.findall(unicodedata.normalize("NFKC", name)):
            try:
                candidates.add(date.fromisoformat(candidate))
            except ValueError:
                continue
    if len(candidates) != 1:
        return {"date_check": "unverified", "requested_date": target_date.isoformat()}
    package_date = candidates.pop()
    return {
        "date_check": "match" if package_date == target_date else "conflict",
        "requested_date": target_date.isoformat(),
        "package_date": package_date.isoformat(),
    }


def check_workbooks(entries, archive=None, legacy=False, profile="auto"):
    reports, corrections, warnings = [], {}, []
    roles, curve_dates = set(), set()
    with TemporaryDirectory(prefix="gd-disclosure-check-") as temp:
        for index, (name, item) in enumerate(entries):
            try:
                role = disclosure.file_role(name)
                if not role:
                    warnings.append(f"未识别文件类型，{name}")
                    continue
                roles.add(role)
                if role not in disclosure.PRICE_ROLES and role not in ("forecast", "actual"):
                    continue
                file_date = PRICE_DATE.search(name)
                if role in disclosure.PRICE_ROLES and not file_date:
                    raise disclosure.DisclosureFormatError("文件名中缺少电价数据日期")
                if file_date:
                    scope = (role, file_date.group())
                    if scope in curve_dates:
                        raise disclosure.DisclosureFormatError("同一数据日存在多份同类披露表")
                    curve_dates.add(scope)
                path = Path(temp) / f"{index}.xlsx" if archive else item
                if archive:
                    with archive.open(item) as source, path.open("wb") as destination:
                        shutil.copyfileobj(source, destination)
                with Workbook(path) as book:
                    try:
                        curve = disclosure.find_curve(book, role)
                    except disclosure.DisclosureFormatError as error:
                        if profile != "history" or role in disclosure.PRICE_ROLES:
                            raise
                        warnings.append(f"{name}，{error}")
                        continue
                    present = sum(value is not None for value in curve.values.values())
                    if present < 96:
                        warnings.append(f"{name} 的「{curve.sheet}」有效刻点 {present}/96")
                    reports.append({"file": name, "role": role, "sheet": curve.sheet, "points": present})
                    if legacy and role in disclosure.PRICE_ROLES:
                        kind = "日前" if role == "dayahead_price" else "实时"
                        old_name = f"{kind}节点电价查询({file_date.group()}){Path(name).suffix}"
                        if not curve.sheet.startswith("全省") or "节点电价查询" not in name:
                            if Path(name).suffix.lower() != ".xlsx":
                                raise disclosure.DisclosureFormatError("此工作簿须使用支持新版格式的解析环境")
                            raw = book.rows(curve.sheet)
                            if raw[0][:2] != ["节点名称", "数据项"] or not any(
                                    row[:2] == ["全省", "电价(元/MWh)"] for row in raw[1:]
                            ):
                                raise disclosure.DisclosureFormatError("此电价表头须使用支持新版格式的解析环境")
                            data = (path.read_bytes() if curve.sheet.startswith("全省")
                                    else legacy_price_sheet(path, curve.sheet, f"全省-{kind}节点电价"))
                            corrections[item] = (old_name, data)
            except (OSError, ValueError, KeyError, BadZipFile, ParseError, RuntimeError) as error:
                raise disclosure.DisclosureFormatError(f"{name}，{error}") from error
    if not roles:
        raise disclosure.DisclosureFormatError("没有找到可识别的广东原始披露工作簿")
    if profile == "daily" and "forecast" not in roles:
        raise disclosure.DisclosureFormatError("日常预测披露包缺少预测信息工作簿")
    return {"format_status": "normalized" if corrections else "ready",
            "format_version": disclosure.FORMAT["version"], "format_checks": reports,
            "format_warnings": warnings}, corrections


def output_archive(source, work_dir, entries, corrections, original=None):
    if work_dir is None:
        raise ValueError("生成上传包需要指定本任务的临时工作目录")
    name = source.name if source.name.lower().endswith(".zip") else f"{source.name}.zip"
    scratch = work_dir.expanduser().resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix="gd-disclosure-", dir=scratch))
    path = directory / name
    try:
        with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=1) as output:
            for basename, item in entries:
                if item in corrections:
                    corrected_name, data = corrections[item]
                    output.writestr(corrected_name, data)
                elif original:
                    with original.open(item) as raw, output.open(basename, "w") as member:
                        shutil.copyfileobj(raw, member)
                else:
                    output.write(item, item.relative_to(source).as_posix())
        return path
    except (OSError, ValueError, RuntimeError, BadZipFile):
        shutil.rmtree(directory)
        raise


def standard_result(path, manifest, target_date, dates, profile):
    target = manifest["targetDate"]
    if target_date is not None and target_date.isoformat() != target:
        return {"date_check": "conflict", "requested_date": target_date.isoformat(), "package_date": target}
    # The complete profile is only required for a daily forecast. History can contain one role.
    if profile == "daily" and not any(
            item.get("date") == target and item.get("field") == "da_system_load_forecast"
            and type(item.get("points")) is int and item["points"] > 0
            for item in manifest.get("sourceCoverage", []) if isinstance(item, dict)):
        raise disclosure.DisclosureFormatError(f"{target} 缺少可用的统调负荷预测")
    coverage = manifest.get("sourceCoverage", [])
    warnings = [note for note in manifest.get("notes", [])
                if not note.startswith(("跳过预测信息文件中的 ", "跳过实际信息文件中的 "))]
    if profile == "daily":
        fields = set(manifest["dataTypes"])
        warnings.extend(f"本批披露数据未携带{label}" for field, label in
                        (("da_uniform_price", "日前全省电价"), ("rt_uniform_price", "实时全省电价"))
                        if field not in fields)
    return {
        "path": str(path), "filename": path.name, "file_size": path.stat().st_size,
        "format_status": "normalized", "format_version": disclosure.FORMAT["version"],
        "target_date": target, "data_dates": manifest["dataDates"],
        "format_checks": coverage, "format_warnings": warnings, **dates,
    }


def normalized_upload(raw, work_dir, target_date, dates, profile):
    if work_dir is None:
        raise ValueError("生成标准化上传包需要指定本任务的临时工作目录")
    scratch = work_dir.expanduser().resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="gd-standard-", dir=scratch) as temp:
        parsed = Path(temp)
        try:
            normalize_package(raw, parsed, quiet=True)
            manifest = canonical.validate_parsed(parsed / canonical.PARSED)
        except (OSError, ValueError, KeyError, BadZipFile, RuntimeError) as error:
            raise disclosure.DisclosureFormatError(str(error)) from error
        result = standard_result(raw, manifest, target_date, dates, profile)
        if result["date_check"] == "conflict":
            return result
        directory = Path(mkdtemp(prefix="gd-upload-", dir=scratch))
        destination = directory / raw.name
        try:
            canonical.write_bundle(destination, parsed / canonical.ORIGINAL, parsed / canonical.PARSED)
        except (OSError, ValueError, RuntimeError, BadZipFile):
            shutil.rmtree(directory)
            raise
    return {**result, "path": str(destination), "file_size": destination.stat().st_size}


def prepare(source, work_dir, target_date=None, legacy=False, profile="auto"):
    source = source.expanduser().absolute()
    if source.is_file():
        if source.suffix.lower() != ".zip":
            raise ValueError("请选择原始披露 ZIP，或包含披露 Excel 表的文件夹")
        with ZipFile(source) as archive:
            if canonical.MARKER in archive.namelist():
                if legacy:
                    raise ValueError("请提供原始披露 ZIP 或文件夹以生成旧版兼容包")
                try:
                    manifest = canonical.inspect_bundle(source)
                except (OSError, ValueError, KeyError, BadZipFile) as error:
                    raise disclosure.DisclosureFormatError(str(error)) from error
                dates = {"date_check": "match" if target_date else "not_requested"}
                return {**standard_result(source, manifest, target_date, dates, profile), "source": "zip"}
            entries = archive_workbooks(archive)
            dates = check_date((name for name, _ in entries), target_date)
            if dates["date_check"] == "conflict":
                return dates
            if legacy:
                checked, corrections = check_workbooks(entries, archive, True, profile)
                path = output_archive(source, work_dir, entries, corrections, archive) if corrections else source
                return {"path": str(path), "filename": path.name, "file_size": path.stat().st_size,
                        "source": "zip", "workbook_count": len(entries), **dates, **checked}
        return {**normalized_upload(source, work_dir, target_date, dates, profile),
                "source": "zip", "workbook_count": len(entries)}
    if not source.is_dir():
        raise ValueError("宿主无法读取指定的披露文件夹或 ZIP")
    source = Path(os.path.abspath(source))
    if not source.name or "\\" in source.name:
        raise ValueError("请选择实际披露数据所在的文件夹")
    entries = [(path.name, path) for path in disclosure_workbooks(source)]
    dates = check_date((name for name, _ in entries), target_date)
    if dates["date_check"] == "conflict":
        return dates
    if legacy:
        checked, corrections = check_workbooks(entries, legacy=True, profile=profile)
        path = output_archive(source, work_dir, entries, corrections)
        result = {"path": str(path), "filename": path.name, "file_size": path.stat().st_size,
                  **dates, **checked}
    else:
        if work_dir is None:
            raise ValueError("准备披露文件夹需要指定本任务的临时工作目录")
        scratch = work_dir.expanduser().resolve()
        scratch.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="gd-raw-", dir=scratch) as temp:
            raw = output_archive(source, Path(temp), entries, {})
            result = normalized_upload(raw, scratch, target_date, dates, profile)
    return {**result, "source": "folder", "workbook_count": len(entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="披露文件夹或原始 ZIP")
    parser.add_argument("--work-dir", type=Path, help="生成临时上传包的任务工作目录")
    parser.add_argument("--target-date", type=date.fromisoformat, help="用户明确指定的 YYYY-MM-DD")
    parser.add_argument("--profile", choices=("auto", "daily", "history"), default="auto",
                        help="日常预测检查预测文件，历史补录允许负荷缺项")
    parser.add_argument("--legacy-price-sheet-names", action="store_true",
                        help="仅用于已确认依赖固定页名前缀的解析环境，生成临时兼容包")
    args = parser.parse_args()
    try:
        result = prepare(args.input, args.work_dir, args.target_date,
                         args.legacy_price_sheet_names, args.profile)
    except disclosure.DisclosureFormatError as error:
        print(json.dumps({"success": False, "format_status": "blocked", "error": str(error)},
                         ensure_ascii=False))
        return 1
    except (OSError, ValueError, RuntimeError, BadZipFile) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        return 1
    result["success"] = result["date_check"] != "conflict"
    if result["success"]:
        result["ready_at"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
