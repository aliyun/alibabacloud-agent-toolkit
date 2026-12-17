#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解压广东电力交易中心的披露 ZIP。

对未设置 UTF-8 标志的中文文件名，尝试按 cp437→gbk 还原。
解压时去掉包内的日期目录，跳过 macOS 元数据与 Office 临时文件。
独立运行时直接传入上传的 ZIP。未指定工作目录时，在 ZIP 所在目录下按包日期解压。
可用 `--out` 直接指定解压目录。

包日期从 zip 文件名推断：优先取其中的 YYYY-MM-DD；若只有「10月15日」这类中文写法，
则补一个年份，使该日期最接近今天且不晚于明天（跨年时自动进位）。

Python 3.9+，仅标准库。
"""
import argparse
import datetime
import re
import zipfile
from pathlib import Path

SKIP_PREFIXES = ("~$", "._")
SKIP_NAMES = {".DS_Store", "Thumbs.db"}
SKIP_DIRS = {"__MACOSX"}
ISO_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
CN_RE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日")


def fail(msg, code=2):
    print("错误: " + msg, flush=True)
    raise SystemExit(code)


def bj_today():
    """用北京时间推断包日期，避免宿主时区不同导致跨日偏差。"""
    utc8 = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.now(datetime.timezone.utc).astimezone(utc8).date()


def decode_name(info):
    """zip 条目名转码：置了 UTF-8 标志位的直接用，否则按 cp437→gbk 还原。"""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("gbk")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def infer_package_date(stem, today=None):
    """从 zip 文件名推断包日期 YYYY-MM-DD；推不出返回 None。"""
    today = today or bj_today()
    m = ISO_RE.search(stem)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    m = CN_RE.search(stem)
    if not m:
        return None
    month, day = int(m.group(1)), int(m.group(2))
    # 跨年：若按今年算会晚于明天，说明这个包属于去年年底。
    for year in (today.year, today.year - 1, today.year + 1):
        try:
            cand = datetime.date(year, month, day)
        except ValueError:
            continue
        if abs((cand - today).days) <= 1:
            return cand.isoformat()
    return None


def should_skip(name, is_dir=False):
    if is_dir or name.endswith("/"):
        return True
    parts = [p for p in name.split("/") if p]
    if not parts:
        return True
    if any(p in SKIP_DIRS for p in parts):
        return True
    base = parts[-1]
    return base in SKIP_NAMES or base.startswith(SKIP_PREFIXES)


def extract(zip_path, out_dir, force=False):
    if not zip_path.is_file():
        fail("zip 不存在: %s" % zip_path)
    if out_dir.exists() and any(out_dir.iterdir()) and not force:
        fail("输出目录已存在且非空: %s（确认要覆盖请加 --force）" % out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    written, skipped = [], []
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = decode_name(info)
            if should_skip(name, info.is_dir()):
                skipped.append(name)
                continue
            # 拍平：只保留文件名，丢掉 zip 内层的日期目录
            target = out_dir / Path(name).name
            with zf.open(info) as src, open(target, "wb") as dst:
                dst.write(src.read())
            written.append(target.name)

    if not written:
        fail("zip 内没有可用文件: %s（跳过项: %s）" % (zip_path, ", ".join(skipped) or "无"))
    return sorted(written), skipped


def main(argv=None):
    ap = argparse.ArgumentParser(description="客户数据 zip 安全解压（GBK 文件名 + 拍平内层目录）")
    ap.add_argument("zip", type=Path, help="用户上传的披露 ZIP 路径")
    ap.add_argument("--work-dir", "--project-root", type=Path, help="工作目录，未指定时使用 ZIP 所在目录")
    ap.add_argument("--out", type=Path, help="直接指定解压目录，未指定时使用 <工作目录>/<包日期>/")
    ap.add_argument("--force", action="store_true", help="允许写入已存在且非空的输出目录")
    args = ap.parse_args(argv)

    zip_path = args.zip.expanduser().resolve()
    pkg_date = infer_package_date(zip_path.stem)
    if args.out:
        out_dir = args.out.expanduser().resolve()
    else:
        if not pkg_date:
            fail("无法从 ZIP 名 %r 推断包日期，请用 --out 指定解压目录" % zip_path.stem)
        work_dir = args.work_dir.expanduser().resolve() if args.work_dir else zip_path.parent
        out_dir = work_dir / pkg_date

    written, skipped = extract(zip_path, out_dir, args.force)
    print("zip: %s" % zip_path, flush=True)
    print("包日期: %s%s" % (pkg_date or "(未识别)", "" if args.out else "  → 输出目录按此命名"),
          flush=True)
    print("输出目录: %s" % out_dir, flush=True)
    print("解出 %d 个文件:" % len(written), flush=True)
    for name in written:
        print("  - %s" % name, flush=True)
    if skipped:
        print("跳过 %d 项（macOS 垃圾 / Office 临时文件 / 目录条目）" % len(skipped), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as error:  # noqa: BLE001
        print("未处理异常: %s" % error, flush=True)
        raise SystemExit(2)
