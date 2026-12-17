"""逐点结果宽表组装：每对象一列，可选每目标合计列（纯本地计算）。

用法：
  python3 assemble_output.py --response <response.json> --output <csv> [--total]

--total 仅对可加总目标（销量/流量/增量）使用；功率/温度/价格等状态量不得加总。
输出列：timestamp + 每「对象×目标」一列（<ts_id>:<target>）+ 可选 <target>:total。
"""
import argparse
import csv
import json
import sys


def main():
    parser = argparse.ArgumentParser(description="general-timeseries-forecast wide CSV assembly")
    parser.add_argument("--response", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--total", action="store_true")
    args = parser.parse_args()
    with open(args.response, encoding="utf-8") as handle:
        response = json.load(handle)

    predictions = response.get("predictions", [])
    targets = response.get("targets", [])
    timestamps = response.get("future_timestamps") or []
    horizon = response.get("horizon") or (len(timestamps) if timestamps else 0)
    if not predictions or not targets:
        print(json.dumps({"status": "REJECTED", "message": "response missing predictions/targets"},
                         ensure_ascii=False))
        return 2

    columns = ["timestamp"]
    for prediction in predictions:
        for target in targets:
            columns.append(f"{prediction['ts_id']}:{target}")
    if args.total:
        for target in targets:
            columns.append(f"{target}:total")

    with open(args.output, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        for step in range(horizon):
            row = [timestamps[step] if step < len(timestamps) else step + 1]
            for prediction in predictions:
                for target in targets:
                    row.append(prediction["point"][target][step])
            if args.total:
                for target in targets:
                    row.append(sum(p["point"][target][step] for p in predictions))
            writer.writerow(row)
    print(json.dumps({"status": "OK", "output": args.output, "rows": horizon,
                      "columns": len(columns)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
