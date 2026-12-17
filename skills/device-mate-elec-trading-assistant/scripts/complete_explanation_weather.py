#!/usr/bin/env python3
"""Fill a missing Guangdong/Hebei weather section and print the explanation Markdown."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import subprocess
import sys

from weather_context import dates_for, location_for


WORKER = Path(__file__).with_name("weather_context.py")
BASIS = re.compile(r"^ {0,3}### +预测依据[ \t]*$")
SECTION_END = re.compile(r"^ {0,3}#{1,3}[ \t]")
WEATHER = re.compile(r"^ {0,3}[-*] +(?:\*\*)?【天气】")
NEARBY = re.compile(r"^ {0,3}[-*] +(?:\*\*)?【临近与相似日】")


def detect_province(report, explicit=None, brief_path=None):
    if explicit:
        return explicit
    if brief_path is not None and brief_path.is_file():
        try:
            brief = json.loads(brief_path.read_text(encoding="utf-8-sig"))
            if isinstance(brief, dict) and brief.get("province"):
                return str(brief["province"])
        except (OSError, ValueError):
            pass
    if "河北南网" in report or "石家庄" in report or "河北省" in report:
        return "河北"
    return "广东"


def fetch_day(day, attempts, timeout, province="广东"):
    command = [sys.executable, "-B", "-X", "utf8", str(WORKER), day,
               "--province", province, "--attempts", str(attempts)]
    try:
        process = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=timeout)
        if process.returncode == 0:
            return json.loads(process.stdout)
        reason = process.stderr.strip() or "天气查询失败"
    except subprocess.TimeoutExpired:
        reason = "天气查询超过等待上限"
    except (OSError, ValueError) as error:
        reason = str(error)
    print(f"{day}: {reason}", file=sys.stderr)
    return None


def weather_items(target, references, province="广东"):
    _, _, _, scope_text = location_for(province)
    kind = "归档天气预报口径" if target["data_kind"] == "archived_forecast" else "天气预报口径"
    periods = target["weather_periods"]
    periods_text = "、".join(f"{item['time_text']} {item['state']}" for item in periods[:6])
    if len(periods) > 6:
        periods_text += " 等"
    lines = [
        "- **【天气】**",
        f"  - **目标日（{scope_text}）**：{target['date']}（{kind}），"
        f"气温 {target['temperature_min_c']:.1f}–{target['temperature_max_c']:.1f}℃，"
        f"均温 {target['temperature_mean_c']:.1f}℃。主要时段 {periods_text}，"
        f"降雨类 {target['rain_hours']} 小时。",
    ]
    for label, reference in references:
        if reference is None:
            continue
        mean = target["temperature_mean_c"] - reference["temperature_mean_c"]
        minimum = target["temperature_min_c"] - reference["temperature_min_c"]
        maximum = target["temperature_max_c"] - reference["temperature_max_c"]
        rain = target["rain_hours"] - reference["rain_hours"]
        lines.append(f"  - **{label}**：{reference['date']}，均温 {mean:+.1f}℃"
                     f"（最低 {minimum:+.1f}℃、最高 {maximum:+.1f}℃），降雨小时 {rain:+d}。")
    lines.append("  - 数据来源 [Open-Meteo](https://open-meteo.com/)。")
    return lines


def complete_report(report, day, province="广东"):
    lines = report.splitlines(keepends=True)
    basis = next((i for i, line in enumerate(lines) if BASIS.fullmatch(line.rstrip("\r\n"))), None)
    if basis is None:
        return report
    end = next((i for i in range(basis + 1, len(lines)) if SECTION_END.match(lines[i])), len(lines))
    if any(WEATHER.match(line) for line in lines[basis + 1:end]):
        return report

    _, previous_day, previous_week = dates_for(day)
    target = fetch_day(day, attempts=2, timeout=6, province=province)
    if target is None:
        return report
    references = [
        ("较前一日", fetch_day(previous_day, attempts=1, timeout=3, province=province)),
        ("较上周同一天", fetch_day(previous_week, attempts=1, timeout=3, province=province)),
    ]
    insert_at = next((i for i in range(basis + 1, end) if NEARBY.match(lines[i])), end)
    if insert_at == end:
        while insert_at > basis + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
    newline = "\r\n" if lines[basis].endswith("\r\n") else "\n"
    before = "".join(lines[:insert_at])
    separator = "" if before.endswith(("\n", "\r")) else newline
    return before + separator + newline.join(weather_items(target, references, province=province)) + newline + "".join(lines[insert_at:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="解释任务 targetDate（YYYY-MM-DD）")
    parser.add_argument("--report", required=True, type=Path, help="平台解释报告 Markdown")
    parser.add_argument("--province", default=None, help="可选：省份（广东/河北，缺省按 brief/报告内容自动识别）")
    parser.add_argument("--brief", type=Path, default=None, help="可选：解释任务 brief.json 路径")
    args = parser.parse_args()
    try:
        if date.fromisoformat(args.date).isoformat() != args.date:
            raise ValueError
    except ValueError:
        parser.error("--date 必须为 YYYY-MM-DD")
    with args.report.open(encoding="utf-8", newline="") as source:
        report = source.read()
    province = detect_province(report, explicit=args.province, brief_path=args.brief)
    sys.stdout.buffer.write(complete_report(report, args.date, province=province).encode("utf-8"))


if __name__ == "__main__":
    main()
