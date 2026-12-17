"""Check an uploaded-case manifest and select the CreateTask parameter channel."""

import argparse
import json
import re
from pathlib import Path

FILE_KEY = re.compile(r"params_[A-Za-z0-9]{8,64}\.[Cc][Ss][Vv]")
SPLITS = {"train", "validation", "test"}
INLINE_LIMIT = 32 * 1024
FILE_LIMIT = 32 * 1024 * 1024


def prepare(request):
    if not isinstance(request, dict) or not isinstance(request.get("cases"), list) or not request["cases"]:
        raise ValueError("需要包含非空 cases 数组的 buildRequest 对象")
    if request.get("caseFileBizScene") != "task_params":
        raise ValueError("caseFileBizScene 必须为 task_params")

    cases = request["cases"]
    explicit_split = any(isinstance(case, dict) and "split" in case for case in cases)
    ids = set()
    groups = {}
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("每条 case 必须为对象")
        case_id = case.get("id")
        if (not isinstance(case_id, str) or not 1 <= len(case_id) <= 64
                or case_id == "." or ".." in case_id or "/" in case_id or "\\" in case_id or case_id in ids):
            raise ValueError("case ID 必须唯一，长度为 1–64 字符，且能用作文件名")
        ids.add(case_id)
        key = case.get("dataFileKey")
        if not isinstance(key, str) or not FILE_KEY.fullmatch(key):
            raise ValueError(f"{case_id} 需要 task_params 签发的 CSV 文件键")
        group = case.get("group", case_id)
        if not isinstance(group, str) or not 1 <= len(group) <= 64:
            raise ValueError(f"{case_id} 的 group 必须为 1–64 字符")
        label = case.get("is_anomaly")
        if label is not None and not isinstance(label, bool):
            raise ValueError(f"{case_id} 的 is_anomaly 须为布尔值或 null")
        if explicit_split:
            split = case.get("split")
            if not isinstance(split, str) or split not in SPLITS:
                raise ValueError(f"{case_id} 缺少有效切分，需使用 train / validation / test")
            if groups.setdefault(group, split) != split:
                raise ValueError(f"{group} 跨越了训练、验证或测试集合")
            if split != "train" and (case.get("prior_exposed") or label is None):
                raise ValueError(f"{case_id} 缺少明确二分类标签或已参与选型，不能进入 {split}")
    return request


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--request-file", type=Path, required=True, help="大型请求的 JSON 输出文件")
    args = parser.parse_args()
    try:
        request = prepare(json.loads(args.manifest.read_text(encoding="utf-8-sig")))
        params = encode({"buildRequest": request})
        if len(params.encode("utf-8")) < INLINE_LIMIT:
            print(encode({"channel": "Params", "Params": params}))
        else:
            payload = encode(request).encode("utf-8")
            if len(payload) > FILE_LIMIT:
                raise ValueError("buildRequest 超过 32 MiB")
            with args.request_file.open("xb") as file:
                file.write(payload)
            print(encode({"channel": "ParamsUri", "file": str(args.request_file)}))
    except (OSError, ValueError) as error:
        print(encode({"error": str(error)}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
