"""Read Alibaba Cloud Device Mate API responses saved by the host."""

import json


def as_json(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, dict) else None


def run_result(view):
    """Read scene detail with the previous response format as a fallback."""
    return as_json(view.get("ResultDetail")) or as_json(view.get("ResultSummary")) or {}


def read_api_response(path, action):
    """Read a raw API response or the JSON envelope returned by MCP."""
    with open(path, encoding="utf-8-sig") as stream:
        value = json.load(stream)
    for _ in range(6):
        doc = as_json(value)
        if doc is None or doc.get("isError") is True:
            break
        if isinstance(doc.get("Data"), dict) or doc.get("Success") is False:
            return doc
        if isinstance(doc.get("result"), (dict, str)):
            value = doc["result"]
        elif isinstance(doc.get("structuredContent"), dict) and doc["structuredContent"]:
            value = doc["structuredContent"]
        elif isinstance(doc.get("content"), list):
            value = "".join(item["text"] for item in doc["content"]
                            if isinstance(item, dict) and item.get("type") == "text"
                            and isinstance(item.get("text"), str))
        else:
            break
    raise ValueError(f"需要完整的 {action} 响应 JSON")
