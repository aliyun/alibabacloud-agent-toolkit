"""结果契约校验（零模型零网络）。校验服务端 result.json 的对客字段白名单与枚举取值。

用法：python validate_result.py --result <result.json路径>
输出：stdout JSON {ok, issues[]}；exit 0 通过 / 1 拒绝（REJECTED，只报诊断不发布结论）。
"""
import argparse
import json
import sys

VERDICTS = {"NORMAL", "ABNORMAL"}
REQUIRED_LISTS = ("basis", "limits", "gaps", "artifacts")


def validate(payload):
    issues = []
    if not isinstance(payload, dict):
        return ["result 不是 JSON 对象"]
    summary = payload.get("resultSummary")
    if not isinstance(summary, dict):
        return ["缺少 resultSummary 对象"]
    verdict = summary.get("bizVerdict")
    if not isinstance(verdict, str) or verdict not in VERDICTS:
        issues.append(f"bizVerdict 非法: {verdict!r}（成功结论须为 NORMAL/ABNORMAL；失败/证据不足不得作为成功结论）")
    for key in REQUIRED_LISTS:
        if not isinstance(summary.get(key), list):
            issues.append(f"{key} 须为数组")
    if not summary.get("basis"):
        issues.append("basis 为空：成功结论必须携带可核验依据")
    artifacts = summary.get("artifacts")
    if not isinstance(artifacts, list):
        artifacts = []
    if "report.html" not in artifacts:
        issues.append("缺少 report.html 产物")
    if not any(isinstance(a, str) and a.startswith("charts/") for a in artifacts):
        issues.append("缺少 charts/ 证据图产物")
    if not isinstance(summary.get("predictionId"), str) or not summary.get("predictionId"):
        issues.append("predictionId 缺失")
    if not isinstance(summary.get("artifactBase"), str) or not summary.get("artifactBase"):
        issues.append("artifactBase 缺失")
    return issues


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", required=True)
    args = parser.parse_args()
    try:
        payload = json.loads(open(args.result, encoding="utf-8").read())
    except (OSError, ValueError) as error:
        print(json.dumps({"ok": False, "issues": [f"result 不可读: {error}"]}, ensure_ascii=False))
        return 1
    issues = validate(payload)
    print(json.dumps({"ok": not issues, "issues": issues}, ensure_ascii=False))
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
