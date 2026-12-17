"""Validate a backtest timeline and its requested windows before upload."""

import argparse
import csv
import json
from datetime import timedelta

from core import _format_frequency, _numeric_column, _parse_frequency, _parse_timestamp, _read_csv


def prepare(timeline, time_column, targets, horizon, origins, freq=None):
    columns, rows = _read_csv(timeline)
    if horizon < 1 or not targets or not origins:
        raise ValueError("需要目标列、窗口起点和大于零的预测步数")
    if len(rows) < 2 or any(column not in columns for column in [time_column, *targets]):
        raise ValueError("时间线至少需要两行，并包含时间列和全部目标列")
    if len(columns) != len(set(columns)) or time_column in targets or len(targets) != len(set(targets)):
        raise ValueError("时间列、目标列和 CSV 表头不得重复")
    timestamps = [_parse_timestamp(row[time_column]) for row in rows]
    delta = _parse_frequency(freq) if freq else timestamps[1] - timestamps[0]
    if delta <= timedelta(0) or any(right - left != delta for left, right in zip(timestamps, timestamps[1:])):
        raise ValueError("时间线必须严格递增且等间隔")
    for target in targets:
        _numeric_column(rows, target, "timeline")
    indices = {stamp: idx for idx, stamp in enumerate(timestamps)}
    window_starts = [_parse_timestamp(origin) for origin in origins]
    if len(window_starts) != len(set(window_starts)):
        raise ValueError("回测窗口起点不得重复")
    for origin, stamp in zip(origins, window_starts):
        index = indices.get(stamp)
        if index is None or index == 0 or index + horizon > len(rows):
            raise ValueError(f"窗口 {origin} 缺少历史或完整真实值")
    return {
        "origins": origins,
        "spec": {"time_column": time_column, "targets": targets, "horizon": horizon,
                 "freq": freq or _format_frequency(delta)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeline", required=True)
    parser.add_argument("--time-column", required=True)
    parser.add_argument("--targets", nargs="+", required=True)
    parser.add_argument("--horizon", type=int, required=True)
    parser.add_argument("--origins", nargs="+", required=True)
    parser.add_argument("--freq")
    args = parser.parse_args()
    try:
        result = prepare(**vars(args))
    except (ValueError, OSError, TypeError, csv.Error) as error:
        print(json.dumps({"status": "BLOCKED", "message": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps({"status": "READY", **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
