#!/usr/bin/env python3
"""Render a chart from locally downloaded market or strategy CSV files."""

import argparse
import csv
from datetime import date, datetime, time, timedelta, timezone
import json
import math
import os
from pathlib import Path
import tempfile
import warnings


BEIJING = timezone(timedelta(hours=8))
FONT_PRIORITY = {
    name.casefold(): index for index, name in enumerate((
        "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "思源黑体",
        "PingFang SC", "苹方-简", "Heiti SC", "Songti SC",
        "Microsoft YaHei", "Microsoft YaHei UI", "微软雅黑", "SimHei", "DengXian",
        "Arial Unicode MS",
    ))
}


class FontUnavailable(ValueError):
    """The host has no font usable for all chart labels."""


def timestamp(raw):
    value = raw.strip()
    if value.lstrip("-").isdigit():
        seconds = int(value)
        if abs(seconds) >= 10**12:
            seconds /= 1000
        return datetime.fromtimestamp(seconds, BEIJING)
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment.astimezone(BEIJING) if moment.tzinfo else moment.replace(tzinfo=BEIJING)


def _parse_clock_min(raw):
    text = str(raw).strip()
    if text == "24:00":
        return 24 * 60
    parsed = time.fromisoformat(text)
    if parsed.tzinfo is not None:
        raise ValueError("时段须用北京时间且开始时刻不得晚于结束时刻")
    return parsed.hour * 60 + parsed.minute


def _format_clock_min(minutes):
    if minutes == 24 * 60:
        return "24:00"
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def read_series(series, base_dir, step, x_mode, time_window, clock_convention="interval_start"):
    path = base_dir / series["csv"]
    column = series["column"]
    time_column = series["time_column"]
    label = series["label"]
    selected_date = date.fromisoformat(series["date"]) if "date" in series else None
    interval_end = clock_convention == "interval_end"
    if x_mode == "clock" and selected_date is None:
        raise ValueError(f"按时刻对比时必须为 {label} 指定交易日")
    points = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or not {column, time_column}.issubset(fields):
            raise ValueError(f"{path.name} 缺少列 {time_column}、{column} 或存在重复表头")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{path.name} 第 {reader.line_num} 行列数与表头不符")
            moment = timestamp(row[time_column])
            op_date = (moment - timedelta(minutes=15)).date() if interval_end else moment.date()
            cmin = 24 * 60 if (interval_end and moment.hour == 0 and moment.minute == 0) else (moment.hour * 60 + moment.minute)
            if selected_date is not None and op_date != selected_date:
                continue
            if time_window and not time_window[0] <= cmin <= time_window[1]:
                continue
            raw = row[column].strip()
            if moment.minute % step or moment.second or moment.microsecond:
                if not raw:
                    continue
                raise ValueError(f"{label} 在 {moment:%Y-%m-%d %H:%M:%S} 的数据与 {step} 分钟粒度不符")
            x = cmin if x_mode == "clock" else int(moment.timestamp()) // 60
            if x in points:
                raise ValueError(f"{label} 有重复时点 {moment:%Y-%m-%d %H:%M}")
            value = float(raw) if raw else None
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{label} 在 {moment:%Y-%m-%d %H:%M} 的值不是有限数值")
            points[x] = value
    return label, points


def read_spec(path):
    with path.open(encoding="utf-8-sig") as handle:
        spec = json.load(handle)
    if not isinstance(spec, dict):
        raise ValueError("绘图参数必须为 JSON 对象")
    kind = spec.get("kind", "line")
    x_mode = spec.get("x_mode", "timestamp")
    step = spec["interval_minutes"]
    series = spec["series"]
    clock_convention = spec.get("clock_convention", "interval_start")
    if clock_convention not in ("interval_start", "interval_end"):
        raise ValueError("clock_convention 须为 interval_start 或 interval_end")
    if kind not in ("line", "bar") or x_mode not in ("timestamp", "clock") or step not in (15, 60):
        raise ValueError("绘图类型、时间轴模式或时间粒度不受支持")
    if not isinstance(series, list) or not series:
        raise ValueError("至少需要一条数据序列")
    if not all(isinstance(spec[key], str) and spec[key].strip() for key in ("title", "ylabel")):
        raise ValueError("需要图表标题和纵轴单位")
    time_window = None
    if "time_window" in spec:
        window = spec["time_window"]
        if not isinstance(window, list) or len(window) != 2:
            raise ValueError("时段须为 [开始时刻, 结束时刻]")
        time_window = tuple(_parse_clock_min(value) for value in window)
        if time_window[0] > time_window[1]:
            raise ValueError("时段须用北京时间且开始时刻不得晚于结束时刻")
    for item in series:
        if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str) and item[key].strip()
                for key in ("csv", "column", "time_column", "label")):
            raise ValueError("每条序列需要 CSV 路径、数据列、时间列和图例名称")
        if "date" in item and not isinstance(item["date"], str):
            raise ValueError("交易日须为 YYYY-MM-DD")
    data = [read_series(item, path.parent, step, x_mode, time_window, clock_convention=clock_convention) for item in series]
    if len({label for label, _ in data}) != len(data):
        raise ValueError("图例名称必须唯一")
    return spec, kind, x_mode, step, data


def line_points(points, step):
    x_values, y_values = [], []
    for x, y in sorted(points.items()):
        if x_values and x - x_values[-1] > step:
            x_values.append(x_values[-1] + step)
            y_values.append(math.nan)
        x_values.append(x)
        y_values.append(y if y is not None else math.nan)
    return x_values, y_values


def set_time_ticks(axis, x_mode, positions, has_window, clock_convention="interval_start", step=15):
    if x_mode == "clock" and not has_window:
        if clock_convention == "interval_end":
            if step == 60:
                ticks = [60, 240, 420, 600, 780, 960, 1140, 1320, 1440]
                axis.set_xlim(30, 1470)
            else:
                ticks = [15, 180, 360, 540, 720, 900, 1080, 1260, 1440]
                axis.set_xlim(0, 1455)
            axis.set_xticks(ticks, [_format_clock_min(item) for item in ticks])
            return
        ticks = [*range(0, 24 * 60, 180), 23 * 60]
        axis.set_xticks(ticks, [_format_clock_min(item) for item in ticks])
        axis.set_xlim(-15, 24 * 60)
        return
    stride = math.ceil(len(positions) / 7)
    ticks = sorted(set(positions[::stride]) | {positions[-1]})
    labels = ([_format_clock_min(item) for item in ticks] if x_mode == "clock"
              else [datetime.fromtimestamp(item * 60, BEIJING).strftime("%m-%d\n%H:%M") for item in ticks])
    axis.set_xticks(ticks, labels)


def direction_heatmap(figure, axis, data, clock_convention="interval_start"):
    from matplotlib import pyplot as plt
    import numpy as np

    interval_end = clock_convention == "interval_end"
    hour_keys = [(hour + 1) * 60 for hour in range(24)] if interval_end else [hour * 60 for hour in range(24)]
    matrix = np.array([[points.get(key) if points.get(key) is not None else np.nan
                        for key in hour_keys] for _, points in data])
    cmap = plt.get_cmap("RdBu_r").copy()
    cmap.set_bad("#E5E7EB")
    chart = axis.imshow(matrix, cmap=cmap, aspect="auto", vmin=0, vmax=1)
    if interval_end:
        tick_idx = [0, 3, 6, 9, 12, 15, 18, 21, 23]
        axis.set_xticks(tick_idx, [f"{idx + 1:02d}:00" for idx in tick_idx])
    else:
        axis.set_xticks(range(0, 24, 3), [f"{hour:02d}:00" for hour in range(0, 24, 3)])
    axis.set_yticks(range(len(data)), [label for label, _ in data])
    colorbar = figure.colorbar(chart, ax=axis, ticks=[0, 0.5, 1])
    colorbar.set_label("独立正价差概率")

def font_candidates(font_manager, explicit):
    if explicit is not None:
        yield str(explicit.expanduser().absolute())

    installed = set(font_manager.findSystemFonts())
    manager = font_manager.fontManager
    indexed = {entry.fname for entry in manager.ttflist}
    for path in sorted(installed - indexed):
        try:
            manager.addfont(path)
        except (OSError, RuntimeError, TypeError, ValueError):
            continue

    def rank(entry):
        family = entry.name.casefold()
        weight = font_manager.weight_dict.get(entry.weight, entry.weight)
        distance = abs(weight - 400) if isinstance(weight, (int, float)) else 0
        return (FONT_PRIORITY.get(family, len(FONT_PRIORITY)), family,
                entry.style != "normal", distance, entry.fname)

    entries = (entry for entry in manager.ttflist if entry.fname in installed)
    font_path_type = getattr(font_manager, "FontPath", None)
    for entry in sorted(entries, key=rank):
        # Newer Matplotlib versions index the individual faces in a font collection.
        face_index = getattr(entry, "index", 0)
        yield font_path_type(entry.fname, face_index) if font_path_type and face_index else entry.fname
    yield from sorted(installed)


def select_font(font_manager, characters, explicit):
    seen = set()
    for path in font_candidates(font_manager, explicit):
        if path in seen:
            continue
        seen.add(path)
        try:
            font = font_manager.get_font(path)
        except (OSError, RuntimeError, ValueError):
            continue
        if all(font.get_char_index(char) for char in characters):
            return path, font.family_name
    raise FontUnavailable("绘图宿主没有能覆盖本图文字的可用字体")


def draw_chart(spec, kind, x_mode, step, data, output, font_file=None):
    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib import font_manager, pyplot as plt
        from matplotlib.text import Text
    except ImportError as error:
        raise ValueError("绘图环境需要 Matplotlib") from error

    counts = {label: sum(value is not None for value in points.values()) for label, points in data}
    available = [(label, points) for label, points in data if counts[label]]
    if not available:
        raise ValueError("所选日期和指标无有效数据")
    plt.rcParams.update({
        "axes.unicode_minus": False,
        "axes.formatter.use_mathtext": False,
        "text.usetex": False,
    })
    height = max(4.3, min(13, 2 + len(data) * 0.31)) if kind == "heatmap" else 5
    figure, axis = plt.subplots(figsize=(11, height), layout="constrained")
    clock_convention = spec.get("clock_convention", "interval_start")
    try:
        if kind == "heatmap":
            direction_heatmap(figure, axis, data, clock_convention=clock_convention)
        width = step * 0.8 / len(available)
        styles = spec.get("styles", {})
        for index, (label, points) in enumerate(available if kind != "heatmap" else ()):
            style = styles.get(label, {})
            if kind == "line":
                axis.plot(*line_points(points, step), label=label, marker=".", linewidth=1.7, **style)
            else:
                nonempty = sorted((x, y) for x, y in points.items() if y is not None)
                shift = (index - (len(available) - 1) / 2) * width
                axis.bar([x + shift for x, _ in nonempty], [y for _, y in nonempty], width, label=label)
        if kind != "heatmap":
            positions = sorted({x for _, points in available for x in points})
            set_time_ticks(axis, x_mode, positions, "time_window" in spec,
                           clock_convention=clock_convention, step=step)
            axis.grid(axis="y", alpha=0.25)
            axis.legend()
            if "reference_line" in spec:
                axis.axhline(spec["reference_line"], linewidth=0.8, color="#64748b", linestyle="--")
        axis.set(title=spec["title"], ylabel=spec["ylabel"], xlabel="" if spec.get("note") else "北京时间")
        axis.set_axisbelow(True)
        if spec.get("note"):
            figure.supxlabel("北京时间 · " + spec["note"], fontsize=9)

        axis.get_yticklabels()
        text_items = figure.findobj(match=Text)
        characters = {ord(char) for item in text_items for char in item.get_text() if not char.isspace()}
        characters.update(map(ord, "0123456789-.+e:"))
        font_path, font_family = select_font(font_manager, tuple(sorted(characters)), font_file)
        for item in text_items:
            properties = item.get_fontproperties().copy()
            properties.set_file(font_path)
            item.set_fontproperties(properties)
            item.set_parse_math(False)
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings("error", message=r"Glyph .* missing from .*font", category=UserWarning)
                figure.savefig(output, dpi=150)
        except UserWarning as error:
            if "Glyph" in str(error) and "missing from" in str(error):
                raise FontUnavailable(f"字体渲染校验失败：{error}") from None
            raise
    finally:
        plt.close(figure)
    return counts, font_family


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--font-file", type=Path, help="优先使用宿主可读取的本地字体文件")
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if output.suffix.lower() != ".png":
            raise ValueError("输出文件须为 PNG")
        spec, kind, x_mode, step, data = read_spec(args.spec.resolve())
        with tempfile.TemporaryDirectory(prefix="gd-query-chart-") as cache:
            os.environ.setdefault("MPLCONFIGDIR", cache)
            output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=output.parent) as staging:
                image = Path(staging) / "chart.png"
                counts, font_family = draw_chart(spec, kind, x_mode, step, data, image, args.font_file)
                image.replace(output)
    except FontUnavailable as error:
        print(json.dumps({"success": False, "code": "FONT_UNAVAILABLE", "error": str(error)}, ensure_ascii=False))
        return 1
    except (OSError, ValueError, TypeError, OverflowError, KeyError, RuntimeError, csv.Error, UserWarning) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps({"success": True, "path": str(output), "valid_points": counts,
                      "font_family": font_family}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
