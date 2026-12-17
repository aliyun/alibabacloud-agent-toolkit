"""结果契约校验（纯本地计算，零网络、零凭证）。

用法：
  python3 validate_result.py --request <request.json> --response <response.json>

两个文件均来自任务产物（经结果文件回传拉到会话）。对同一份护栏代码复跑响应校验：
模式 / 序列数与 ts_id / 逐目标长度 / 有限数 / 分位数层级与顺序 / 未来时间戳全网格。
输出 JSON：status=VALIDATED|REJECTED、issues、stats（逐序列逐目标均值/峰/谷；
请求含分位数时附 quantiles 逐层级统计，键为 0.1~0.9，对应 P10~P90）。
退出码：0=VALIDATED，2=REJECTED 或输入非法。
"""
import argparse
import json
import sys

import core


def _mode_of(request):
    if request.get("future_covariates"):
        return "future_covariates"
    if request.get("past_covariates"):
        return "past_covariates"
    return "mimo" if len(request.get("targets", [])) > 1 else "siso"


def _value_stats(values, timestamps):
    peak = max(range(len(values)), key=lambda i: values[i])
    valley = min(range(len(values)), key=lambda i: values[i])
    return {"mean": round(sum(values) / len(values), 4),
            "peak": values[peak],
            "peak_time": timestamps[peak] if peak < len(timestamps) else None,
            "valley": values[valley],
            "valley_time": timestamps[valley] if valley < len(timestamps) else None}


def _stats(response, request):
    timestamps = response.get("future_timestamps") or []
    quantiles = request.get("quantiles") or []
    stats = []
    for prediction in response.get("predictions", []):
        for target in request.get("targets", []):
            values = prediction.get("point", {}).get(target, [])
            if not values:
                continue
            item = {"ts_id": prediction.get("ts_id"), "target": target,
                    **_value_stats(values, timestamps)}
            if quantiles:
                # 逐分位数独立统计：正文分位数表必须取对应层级的数值，不得跨层引用
                item["quantiles"] = {
                    str(q): _value_stats(prediction["quantiles"][target][str(q)], timestamps)
                    for q in quantiles}
            stats.append(item)
    return stats


def main():
    parser = argparse.ArgumentParser(description="general-timeseries-forecast result validation")
    parser.add_argument("--request", required=True)
    parser.add_argument("--response", required=True)
    args = parser.parse_args()
    try:
        with open(args.request, encoding="utf-8") as handle:
            request = json.load(handle)
        with open(args.response, encoding="utf-8") as handle:
            response = json.load(handle)
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "REJECTED", "reason_code": "INVALID_INPUT_FILE",
                          "message": str(error)}, ensure_ascii=False))
        return 2

    plan = {"mode": _mode_of(request), "request": request}
    issues = core.validate_response(response, plan)
    if issues:
        print(json.dumps({"status": "REJECTED", "reason_code": "RESPONSE_CONTRACT_FAILED",
                          "issues": issues}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps({"status": "VALIDATED", "mode": plan["mode"],
                      "stats": _stats(response, request)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
