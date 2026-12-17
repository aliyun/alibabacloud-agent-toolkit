"""本地预检与任务参数构造（纯本地计算，零网络、零凭证）。

用法：
  python3 preflight.py --history <csv> --time-column date --targets load --horizon 96 \
      [--id-column store] [--future <csv>] [--past-covariates a,b] [--future-covariates a,b] \
      [--freq 15min] [--context-length N] [--quantiles 0.1,0.5,0.9] \
      [--weather lat,lon,scenario]

输出 JSON：status / mode / request_summary / issues / alternatives / spec（仅 READY）。
退出码：0=READY，2=BLOCKED，3=NEEDS_CONFIRMATION。

--weather 模式（光伏/风电内置天气）：本地只校验功率数据本身，天气协变量的合并与
完整校验在执行期完成；spec 携带 weather 配置。
"""
import argparse
import json
import sys

import core

def _split(value):
    return [item.strip() for item in value.split(",") if item.strip()] if value else []


def main():
    parser = argparse.ArgumentParser(description="general-timeseries-forecast local preflight")
    parser.add_argument("--history", required=True)
    parser.add_argument("--time-column", required=True)
    parser.add_argument("--targets", required=True)
    parser.add_argument("--horizon", required=True, type=int)
    parser.add_argument("--id-column")
    parser.add_argument("--future")
    parser.add_argument("--past-covariates", default="")
    parser.add_argument("--future-covariates", default="")
    parser.add_argument("--freq")
    parser.add_argument("--context-length", type=int)
    parser.add_argument("--quantiles", default="")
    parser.add_argument("--weather", default="", help="lat,lon,scenario(solar|wind)")
    args = parser.parse_args()

    targets = _split(args.targets)
    past_covariates = _split(args.past_covariates)
    future_covariates = _split(args.future_covariates)
    quantiles = [float(q) for q in _split(args.quantiles)]

    weather = None
    if args.weather:
        parts = _split(args.weather)
        if len(parts) != 3:
            print(json.dumps({"status": "BLOCKED", "reason_code": "INVALID_WEATHER",
                              "message": "--weather 需要 lat,lon,scenario 三段",
                              "network_call_made": False}, ensure_ascii=False))
            return 2
        weather = {"provider": "open-meteo", "lat": float(parts[0]), "lon": float(parts[1]),
                   "scenario": parts[2]}
        # 内置天气：未来协变量在执行期合并，本地不声明 future_covariates
        future_covariates = []

    plan = core.build_forecast_plan(
        args.history, args.time_column, targets, args.horizon,
        id_column=args.id_column,
        future_path=args.future if not weather else None,
        past_covariates=past_covariates,
        future_covariates=future_covariates,
        freq=args.freq, context_length=args.context_length,
        quantiles=quantiles or None,
    )
    out = {"status": plan["status"], "network_call_made": False}
    for key in ("mode", "request_summary", "reason_code", "message", "issues", "alternatives"):
        if key in plan:
            out[key] = plan[key]

    if plan["status"] == "READY":
        spec = {"time_column": args.time_column, "targets": targets, "horizon": args.horizon}
        if args.id_column:
            spec["id_column"] = args.id_column
        if past_covariates:
            spec["past_covariates"] = past_covariates
        if future_covariates:
            spec["future_covariates"] = future_covariates
        if args.freq:
            spec["freq"] = args.freq
        if args.context_length:
            spec["context_length"] = args.context_length
        if quantiles:
            spec["quantiles"] = quantiles
        if weather:
            spec["weather"] = weather
            out["weather_server_merge"] = True
        out["spec"] = spec

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return {"READY": 0, "BLOCKED": 2, "NEEDS_CONFIRMATION": 3}.get(plan["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
