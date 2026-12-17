#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""广东电价原始披露包解析入口：zip → GD TASK_INGEST 报文包。

独立运行时默认读取 imports/ 下唯一的 ZIP，解压后按数据日整理披露数据。
outputs/parse.zip 包含 manifest.json 和各数据日的 ingest_{date}.json。
outputs/origin.zip 保留原始 ZIP 的字节副本。

独立运行时，标准输出的最后一行为 JSON 格式的业务结果。
  {"success": true, "dayCount": N, "dataTypeCount": N, "dataDateRange": "A~B",
   "targetDate": "YYYY-MM-DD", "originName": "原始文件名去 .zip", "day": "北京时间今天",
   "parseZip": "outputs/parse.zip", "originCopy": "outputs/origin.zip", "noteCount": N}
失败时 {"success": false, "error": "..."}，退出码 2，不产出部分产物。

Python 3.9+，仅标准库。
"""
import argparse
import importlib.util
import json
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gd_parse_core as core  # noqa: E402
import extract_package  # noqa: E402
import gd_disclosure_format as fmt  # noqa: E402
import gd_workbook_layout as layout  # noqa: E402
import gd_canonical_input as canonical  # noqa: E402

VENDOR_DIR = Path(__file__).resolve().parent / "_vendor"


def load_build_wide(layout_notes):
    spec = importlib.util.spec_from_file_location("gd_build_wide", VENDOR_DIR / "build_wide.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    class DisclosureWorkbook(module.Workbook):
        def __init__(self, path):
            super().__init__(path)
            self.source_names = {}
            aliases = fmt.FORMAT["load_table"]["sheet_aliases"]
            canonical_names = (*aliases, *fmt.FORMAT["load_table"]["item_sheets"],
                               *fmt.FORMAT["load_table"]["scalar_sheets"])
            for original in super().sheet_names():
                normalized = fmt.label(original)
                name = original
                for canonical in canonical_names:
                    for prefix in (canonical, *aliases.get(canonical, ())):
                        if normalized.startswith(prefix):
                            name = canonical + normalized[len(prefix):]
                            break
                if name in self.source_names:
                    self.close()
                    raise fmt.DisclosureFormatError(f"工作表「{name}」存在多个同名候选")
                self.source_names[name] = original

        def sheet_names(self):
            return list(self.source_names)

        def rows(self, name):
            rows = super().rows(self.source_names[name])
            if not rows:
                return rows
            rules = fmt.FORMAT["load_table"]
            try:
                if name.startswith(core.CHANNEL_SHEETS):
                    return core.normalize_channel_rows(rows)
                if name.startswith(tuple(rules["item_sheets"])):
                    return layout.normalize_item_rows(rows)
                for prefix, columns in rules["scalar_sheets"].items():
                    if name.startswith(prefix):
                        return layout.normalize_scalar_rows(rows, columns)
            except fmt.DisclosureFormatError as error:
                layout_notes.append(f"跳过工作表 {name}（{Path(self.path).name}），{error}")
                return []
            return rows

    def resolve_input(path):
        with DisclosureWorkbook(path) as book:
            return layout.identity(path.name, book)

    def load_clear_file(path, keyword):
        path = str(path)
        if path not in clear_cache:
            with DisclosureWorkbook(path) as book:
                clear_cache[path] = layout.clear_curves(book)
        return clear_cache[path].get(keyword)

    clear_cache = {}
    module.Workbook = DisclosureWorkbook
    module.resolve_input = resolve_input
    module.load_clear_file = load_clear_file
    return module


def find_origin_zip(imports_dir):
    """imports/ 下定位唯一的原始 zip；多个或没有都判数据错误。"""
    zips = sorted(p for p in imports_dir.glob("*.zip") if p.is_file())
    if not zips:
        raise ValueError("imports/ 目录内没有 zip 文件")
    if len(zips) > 1:
        raise ValueError("imports/ 目录内有 %d 个 zip，本链路一次只解析一个原始包: %s"
                         % (len(zips), ", ".join(p.name for p in zips)))
    return zips[0]


def origin_stem(name):
    """原始文件名去掉 .zip 后缀（作为 parse_file 归档文件名的主体）。"""
    stem = name[:-4] if name.lower().endswith(".zip") else name
    if not stem or "/" in stem or "\\" in stem or any(ord(c) < 32 for c in stem):
        raise ValueError("原始文件名非法: %r" % name)
    return stem


def write_parse_zip(out_dir, envelopes, manifest):
    parse_zip = out_dir / "parse.zip"
    with zipfile.ZipFile(parse_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for env in envelopes:
            zf.writestr("ingest_%s.json" % env["dataDate"],
                        json.dumps(env["doc"], ensure_ascii=False))
    return parse_zip


def normalize_package(zip_path, out_dir, quiet=False):
    """Validate a prepared bundle or parse a raw ZIP to the same outgoing contract."""
    name = origin_stem(zip_path.name)
    with tempfile.TemporaryDirectory(prefix="gd-parse-") as tmp:
        work = Path(tmp)
        manifest = canonical.extract_bundle(zip_path, work)
        if manifest is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            for artifact in (canonical.PARSED, canonical.ORIGINAL):
                shutil.copyfile(work / artifact, out_dir / artifact)
            notes = manifest.get("notes", [])
        else:
            extracted = work / "extracted"
            written, skipped = extract_package.extract(zip_path, extracted, force=True)
            if not quiet:
                print("解压 %d 个文件（跳过 %d 项垃圾/目录条目）" % (len(written), len(skipped)), flush=True)

            layout_notes = []
            bw = load_build_wide(layout_notes)
            pkg_date = extract_package.infer_package_date(zip_path.stem)
            datasets, notes = core.collect(extracted, bw, pkg_date)
            notes = layout_notes + notes
            if not datasets:
                raise ValueError("包内未采集到任何有效数据（详见 notes: %s）" % "; ".join(notes))
            envelopes, data_types = core.assemble(datasets)
            days = [env["dataDate"] for env in envelopes]
            points_by_day = {env["dataDate"]: env["doc"]["data"]["points"] for env in envelopes}
            manifest = {
                "schemaVersion": 1,
                "originFileName": zip_path.name,
                "parsedAt": datetime.now(core.BJ_TZ).isoformat(timespec="seconds"),
                "dataDates": days,
                "targetDate": envelopes[-1]["targetDate"],
                "dataTypes": data_types,
                "reports": ["ingest_%s.json" % day for day in days],
                "notes": notes[:50],
                "sourceCoverage": [
                    {"file": item["source"], "date": item["date"], "field": item["data_type"],
                     "points": sum(point.get(item["data_type"]) is not None
                                   for point in points_by_day[item["date"]])}
                    for item in datasets
                ],
            }
            out_dir.mkdir(parents=True, exist_ok=True)
            write_parse_zip(out_dir, envelopes, manifest)
            shutil.copyfile(zip_path, out_dir / canonical.ORIGINAL)

    dates = manifest["dataDates"]
    return {
        "success": True,
        "dayCount": len(dates),
        "dataTypeCount": len(manifest["dataTypes"]),
        "dataDateRange": "%s~%s" % (dates[0], dates[-1]),
        "targetDate": manifest["targetDate"],
        "originName": name,
        "day": core.bj_today().isoformat(),
        "parseZip": "outputs/parse.zip",
        "originCopy": "outputs/origin.zip",
        "noteCount": len(notes),
    }


def run(input_dir, out_dir, explicit_zip=None):
    zip_path = Path(explicit_zip) if explicit_zip else find_origin_zip(Path(input_dir))
    reply = normalize_package(zip_path, out_dir)
    print(json.dumps(reply, ensure_ascii=False), flush=True)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="广东电价原始披露包 → GD TASK_INGEST 报文包")
    ap.add_argument("--input", default="imports/origin.zip",
                    help="原始 zip 路径；指向目录时自动定位其中唯一的 zip（默认 imports/）")
    ap.add_argument("--output", default="outputs", help="产物目录（默认 outputs）")
    args = ap.parse_args(argv)
    try:
        input_path = Path(args.input)
        if input_path.is_dir():
            return run(input_path, Path(args.output))
        return run(input_path.parent, Path(args.output), explicit_zip=input_path)
    except SystemExit as exit_error:  # extract_package.fail() 以 SystemExit(2) 终止
        message = "解压失败（退出码 %s）" % exit_error.code
        print("错误: %s" % message, flush=True)
        print(json.dumps({"success": False, "error": message}, ensure_ascii=False), flush=True)
        return 2
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        print("错误: %s" % error, flush=True)
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False), flush=True)
        return 2
    except Exception as error:  # noqa: BLE001
        print("未处理异常: %s" % error, flush=True)
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False), flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
