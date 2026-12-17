#!/usr/bin/env python3
"""Prepare a Hebei public_curve flat wide-table file for upload."""

import argparse
from datetime import datetime, timezone
import json
import stat
from pathlib import Path


CURVE_SUFFIXES = {".xls", ".xlsx", ".csv"}


def prepare(source):
    source = source.expanduser().absolute()
    if source.is_dir():
        raise ValueError("河北链一次只接受一个原始宽表文件（.xls / .xlsx / .csv），不接受文件夹或压缩包")
    if not source.is_file():
        raise ValueError("宿主无法读取指定的河北原始宽表文件")
    if "\\" in source.name:
        raise ValueError("宽表文件名含路径分隔符")
    if source.suffix.lower() not in CURVE_SUFFIXES:
        raise ValueError("河北链仅接受 .xls / .xlsx / .csv 原始宽表文件，请重新上传，勿改名换后缀")
    info = source.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("宽表须为实际文件")
    if info.st_size <= 0:
        raise ValueError("宽表文件为空文件")
    return {"path": str(source), "filename": source.name,
            "file_size": info.st_size, "source": "he-curve"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="河北 public_curve 原始宽表文件")
    args = parser.parse_args()
    try:
        result = prepare(args.input)
    except (OSError, ValueError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        return 1
    result["success"] = True
    result["ready_at"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
