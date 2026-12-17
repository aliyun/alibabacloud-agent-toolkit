#!/usr/bin/env python3
"""Upload a Guangdong disclosure ZIP, original load file or Hebei curve file using saved OSS configuration."""

import argparse
import base64
import binascii
import re
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from tool_response import read_api_response


FORM_FIELDS = (
    ("key", "ObjectKey"),
    ("policy", "Policy"),
    ("OSSAccessKeyId", "Credential"),
    ("Signature", "Signature"),
)
UPLOAD_SUFFIXES = (".zip", ".xls", ".xlsx", ".csv", ".json")
CONTENT_TYPES = {
    ".zip": "application/zip",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".json": "application/json",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def timestamp(value=None):
    moment = datetime.now(timezone.utc) if value is None else datetime.fromtimestamp(value, timezone.utc)
    return moment.isoformat(timespec="milliseconds")


class InvalidSigningConfig(ValueError):
    """上传配置中的签名字段未通过本地格式校验。"""


_MASK_MARKERS = ("[redacted]", "redacted", "***", "masked", "<hidden>")
_OSS_CODE_RE = re.compile(r"<Code>([^<]+)</Code>")
_OSS_MESSAGE_RE = re.compile(r"<Message>([^<]*)</Message>")


def _strict_base64(value):
    try:
        base64.b64decode(value, validate=True)
        return True
    except (binascii.Error, ValueError):
        return False


def _valid_post_policy(value):
    try:
        doc = json.loads(base64.b64decode(value, validate=True).decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return False
    return isinstance(doc, dict) and "expiration" in doc


def _oss_error_detail(error):
    try:
        text = error.read(4096).decode("utf-8", "replace")
    except OSError:
        return {}
    finally:
        error.close()
    code = _OSS_CODE_RE.search(text)
    message = _OSS_MESSAGE_RE.search(text)
    if not code and not message:
        return {}
    return {"code": code.group(1) if code else None, "message": message.group(1) if message else None}


def upload_config(path):
    response = read_api_response(path, "GenerateFileUploadConfig")
    if response.get("Success") is False:
        raise ValueError("GenerateFileUploadConfig 返回失败")
    data = response["Data"]
    if data.get("StorageType", "oss") != "oss":
        raise ValueError("上传配置的存储类型须为 OSS")
    for field in ("Endpoint", "FileKey", *(key for _, key in FORM_FIELDS)):
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ValueError(f"上传配置缺少 Data.{field}")
    if data.get("ExtraCredential") is not None and not isinstance(data["ExtraCredential"], str):
        raise ValueError("上传配置的 Data.ExtraCredential 须为字符串")
    for field in ("Policy", "Signature", "ExtraCredential"):
        value = data.get(field)
        if isinstance(value, str) and any(marker in value.lower() for marker in _MASK_MARKERS):
            raise InvalidSigningConfig(f"Data.{field} 包含占位值")
    if not _valid_post_policy(data["Policy"]):
        raise InvalidSigningConfig("Data.Policy 应为含 expiration 的 JSON 经 base64 编码后的值")
    if not _strict_base64(data["Signature"]):
        raise InvalidSigningConfig("Data.Signature 的 base64 格式无效")
    endpoint = data["Endpoint"]
    try:
        url = urlsplit(endpoint)
        valid_endpoint = (
            url.scheme == "https" and url.hostname and not url.fragment
            and url.username is None and url.password is None and url.port in (None, 443)
        )
    except ValueError:
        valid_endpoint = False
    if not valid_endpoint or any(char.isspace() for char in endpoint):
        raise ValueError("上传配置的 Data.Endpoint 须为有效的 OSS HTTPS 地址")
    return data


def multipart_prefix(data, boundary, filename):
    fields = [(name, data[field]) for name, field in FORM_FIELDS]
    if data.get("ExtraCredential"):
        fields.append(("x-oss-security-token", data["ExtraCredential"]))
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in fields
    ]
    quoted = filename.replace("\\", "%5C").replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")
    content_type = CONTENT_TYPES.get(Path(filename).suffix.lower(), "application/octet-stream")
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{quoted}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    )
    return "".join(parts).encode("utf-8")


def multipart_body(prefix, stream, size, suffix):
    yield prefix
    remaining = size
    while remaining:
        chunk = stream.read(min(remaining, 1024 * 1024))
        if not chunk:
            raise OSError("待上传文件在传输期间缩短")
        yield chunk
        remaining -= len(chunk)
    yield suffix


def upload_file(source, expected_size, data):
    if source.suffix.lower() not in UPLOAD_SUFFIXES or not source.is_file():
        raise ValueError("请使用输入准备脚本返回的上传文件路径")
    boundary = uuid4().hex
    prefix = multipart_prefix(data, boundary, source.name)
    suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
    with source.open("rb") as stream:
        file_info = os.fstat(stream.fileno())
        if not stat.S_ISREG(file_info.st_mode) or file_info.st_size != expected_size or expected_size <= 0:
            raise ValueError("文件与准备输入时的大小不符，请重新准备输入和签发配置")
        request = Request(
            data["Endpoint"], method="POST",
            data=multipart_body(prefix, stream, expected_size, suffix),
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Content-Length": str(len(prefix) + expected_size + len(suffix)),
            },
        )
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            return response.status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", "--zip", dest="file", required=True, type=Path,
                        help="广东披露 ZIP、河北原始宽表或广东负荷原文件（CSV / XLS / XLSX）的路径")
    parser.add_argument("--file-size", required=True, type=int, help="输入准备脚本返回的 file_size")
    parser.add_argument("--config-json", required=True, type=Path, help="完整的 GenerateFileUploadConfig 响应")
    args = parser.parse_args()
    try:
        config_saved_at = timestamp(args.config_json.stat().st_mtime)
        data = upload_config(args.config_json)
    except (OSError, UnicodeError, json.JSONDecodeError):
        result = {"success": False, "error": "无法读取上传配置 JSON"}
    except InvalidSigningConfig as error:
        result = {
            "success": False,
            "error": f"{error}。请回读上传配置，逐项核对本次 GenerateFileUploadConfig 的响应。",
            "next_action": "reload_raw_config",
        }
    except ValueError as error:
        result = {"success": False, "error": str(error)}
    else:
        upload_started_at = timestamp()
        start = monotonic()
        oss_detail = {}
        try:
            status = upload_file(args.file, args.file_size, data)
        except HTTPError as error:
            status = error.code
            oss_detail = _oss_error_detail(error)
        except (URLError, OSError):
            status = None
        except ValueError as error:
            print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
            return 1
        result = {
            "success": status == 204,
            "upload_status": status,
            "config_saved_at": config_saved_at,
            "upload_started_at": upload_started_at,
            "upload_completed_at": timestamp(),
            "upload_elapsed_seconds": round(monotonic() - start, 3),
        }
        if oss_detail.get("code") or oss_detail.get("message"):
            result["oss_code"] = oss_detail.get("code")
            result["oss_message"] = oss_detail.get("message")
        if status == 204:
            result["file_key"] = data["FileKey"]
        elif status == 403:
            if oss_detail.get("code") == "InvalidSecurityToken":
                result.update(
                    error="OSS 拒绝直传（HTTP 403 InvalidSecurityToken）。请回读上传配置，"
                          "核对本次签发的 ExtraCredential 和其他签名字段。",
                    next_action="reload_raw_config",
                )
            else:
                result.update(error="OSS 拒绝直传（HTTP 403）", next_action="refresh_upload_config")
        elif status is None:
            result["error"] = "OSS 直传未收到 HTTP 响应"
        else:
            result["error"] = f"OSS 直传未成功（HTTP {status}）"
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
