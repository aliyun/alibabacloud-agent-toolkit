"""Inspect the original UTF-8 CSV without changing data or using the network."""

import argparse
import csv
import json
import math
from pathlib import Path


def is_finite_number(value):
    try:
        return math.isfinite(float(value))
    except ValueError:
        return False


def inspect(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, strict=True)
        columns = next(reader, [])
        names = [name.strip() for name in columns]
        if not names or "" in names or len(names) != len(set(names)):
            raise ValueError("CSV 需要非空且唯一的列名")
        missing = dict.fromkeys(names, 0)
        numeric = dict.fromkeys(names, 0)
        rows = 0
        for row in reader:
            if not row:
                continue
            if len(row) != len(names):
                raise ValueError(f"第 {reader.line_num} 行列数与表头不一致")
            rows += 1
            for name, value in zip(names, row):
                if not value.strip():
                    missing[name] += 1
                elif is_finite_number(value):
                    numeric[name] += 1
    numeric_columns = [
        name for name in names
        if numeric[name] and numeric[name] + missing[name] == rows
    ]
    if not numeric_columns:
        raise ValueError("没有可用的数值列")
    return {"rows": rows, "columns": columns, "numericColumns": numeric_columns, "missing": missing}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = {"ok": True, "summary": inspect(args.data)}
    except (OSError, ValueError, csv.Error) as error:
        output = {"ok": False, "reason": str(error)}
    print(json.dumps(output, ensure_ascii=False))
    return 0 if output["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
