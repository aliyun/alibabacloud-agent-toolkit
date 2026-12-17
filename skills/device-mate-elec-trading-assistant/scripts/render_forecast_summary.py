#!/usr/bin/env python3
"""Render the fixed 24-hour forecast summary as a PNG (Guangdong)."""

import argparse
from datetime import date
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re

from pack_forecast_result import DECISION, FACTOR_COLUMNS, PRICE_INFO, read_csv


HEADERS = ("时间", "价差方向", "保守倍率", "均衡倍率", "激进倍率", "实时价格", "日前价格", "用户负荷")
COLUMN_WIDTHS = (128, 140, 182, 182, 182, 196, 196, 200)
DIRECTION = {"1": "正", "0": "负"}


def font_for_text(strings, explicit):
    from matplotlib import font_manager

    script = Path(__file__).resolve().with_name("render_query_chart.py")
    spec = spec_from_file_location("gd_market_query_chart", script)
    chart = module_from_spec(spec)
    spec.loader.exec_module(chart)
    characters = {ord(char) for string in strings for char in string if not char.isspace()}
    return chart.select_font(font_manager, characters, explicit)[0]


def wrap(text, width, draw, font):
    lines = []
    line = ""
    for token in re.findall(r"[-+]?\d+(?:[,.-]\d+)*|[A-Za-z]+(?:/[A-Za-z]+)*|.", text):
        candidate = line + token
        if line and draw.textlength(candidate, font=font) > width:
            lines.append(line.rstrip())
            line = token.lstrip()
        else:
            line = candidate
    return [*lines, line.rstrip()]


def display_number(value):
    return f"{Decimal(value):,.2f}" if value else "—"


def render_summary(files, day, output, bidding_status="complete", font_file=None):
    from PIL import Image, ImageDraw, ImageFont

    trade_date = date.fromisoformat(day)
    title = f"{trade_date.month}月{trade_date.day}日预测结果汇总"
    decision = read_csv(files[DECISION])
    info, = read_csv(files[PRICE_INFO])
    if len(decision) != 24:
        raise ValueError("生成汇总图需要完整的 24 小时预测")
    load = {row["runTime"]: row["load_forecast"] for row in read_csv(files["load_forecast"])}
    if len(load) != 24:
        raise ValueError("生成汇总图需要完整的 24 小时预测")
    headers, column_widths = HEADERS, COLUMN_WIDTHS
    rows = []
    for row in decision:
        rows.append((
            row["runTime"][11:16],
            DIRECTION.get(row["spread_probability_direction"], "—"),
            *(display_number(row[column]) for column in FACTOR_COLUMNS),
            display_number(row["realtime_price"]),
            display_number(row["day_ahead_price"]),
            display_number(load[row["runTime"]]),
        ))
    note = "北京时间  |  电价：元/MWh  |  用户负荷：MWh  |  价差方向来自独立预测"
    if bidding_status == "failed":
        note += "  |  报量未成功"
    elif all(not row[FACTOR_COLUMNS[0]] for row in decision):
        note += "  |  本次无报量结果"
    elif all(not row["day_ahead_price"] and not row["realtime_price"] for row in decision):
        note += "  |  价格预测属公共区，可走广东市场查数"
    summary = (
        f"日前预测均价为 {display_number(info['day_ahead_price_mean'])} 元/MWh，"
        f"最低 {display_number(info['day_ahead_price_valley'])}，"
        f"最高 {display_number(info['day_ahead_price_peak'])}。"
        f"实时预测均价为 {display_number(info['realtime_price_mean'])} 元/MWh，"
        f"最低 {display_number(info['realtime_price_valley'])}，"
        f"最高 {display_number(info['realtime_price_peak'])}。"
    )
    evidence = " ".join(info["price_evidence"].split())
    paragraphs = (summary, "资讯背景：" + (evidence or "本次未返回资讯背景。"))
    strings = (title, note, *paragraphs, *headers, *(cell for row in rows for cell in row))
    font_path = font_for_text(strings, font_file)
    face = getattr(font_path, "face_index", 0)
    title_font, body_font, cell_font, note_font = (
        ImageFont.truetype(str(font_path), size, index=face) for size in (52, 28, 27, 23)
    )
    margin, row_height = 48, 48
    table_width = sum(column_widths)
    width = table_width + 2 * margin
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lines = [wrap(paragraph, table_width, measure, body_font) for paragraph in paragraphs]
    table_top = 146 + sum(40 * len(group) + 12 for group in lines)
    table_bottom = table_top + row_height * (1 + len(rows))
    image = Image.new("RGB", (width, table_bottom + 83), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 10), fill="#224A73")
    draw.text((margin, 51), title, font=title_font, fill="#132A43")
    y = 135
    for group in lines:
        for line in group:
            draw.text((margin, y), line, font=body_font, fill="#34495D")
            y += 40
        y += 12
    for index, row in enumerate((headers, *rows)):
        top = table_top + index * row_height
        fill = "#224A73" if index == 0 else ("#F1F5FA" if index % 2 == 0 else "#FFFFFF")
        draw.rectangle((margin, top, margin + table_width, top + row_height), fill=fill)
        x = margin
        for column, (label, cell_width) in enumerate(zip(row, column_widths)):
            color = "#FFFFFF" if index == 0 else "#203246"
            if index and column == 1:
                color = "#A64037" if label == "正" else "#226B57"
            draw.text((x + cell_width / 2, top + row_height / 2), label,
                      font=cell_font, fill=color, anchor="mm")
            x += cell_width
    draw.line((margin, table_bottom, margin + table_width, table_bottom), fill="#B9CBDB", width=2)
    draw.text((margin, table_bottom + 22), note, font=note_font, fill="#45586C")
    image.save(output, format="PNG")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result-dir", type=Path, required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--font-file", type=Path)
    args = parser.parse_args()
    files = {
        DECISION: args.result_dir / f"{DECISION}_{args.date}.csv",
        PRICE_INFO: args.result_dir / f"{PRICE_INFO}.csv",
        "load_forecast": args.result_dir / f"load_forecast_{args.date}.csv",
    }
    output = args.result_dir / f"forecast_summary_{args.date}.png"
    render_summary(files, args.date, output, font_file=args.font_file)
    print(output)


if __name__ == "__main__":
    main()
