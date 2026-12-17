#!/usr/bin/env python3
"""Download one completed Guangdong/Hebei forecast task and deliver its CSVs and summary image.

三种形态（算法 load-split 两任务设计 §6.4）：
    legacy 单任务（广东四码链 / 河北链 / 两步导入+预测）——原行为不变；
    方案一 双任务：--task-json <Task 1 公共链终态> --load-task-json <Task 2 窄预测+报量终态>
        ——价格五件取 Task 1 FORECAST 视图（user_consumption 键恒 null 不取），
        负荷预测取 Task 2 PRICE_USER_LOAD_FORECAST_GD 视图（G1 键），报量取 Task 2；
    方案二 单任务 load-only：--task-json <Task 2 形态终态> --mode load-only
        ——负荷预测 + 报量六件（本任务内）；价格列优先取 USER_LOAD 视图的公共价格
        随件（public* 四键，FC 按目标日锚定公共区价格直签——2026-12-10：四键齐则
        价格/价差/multiday 列与价格摘要补齐，price_source=public_forecast），随件缺席
        时价格列空占位（价格预测属公共区，price_source=public_area）。

取件双轨（2026-12-14 合并 offline 轮次契约）：响应含 LastRound 时按 ResultFiles
清单 + BatchGetTaskRunDownloadUrls 批量签名取件（主任务 --download-json、双任务
Task 2 --load-download-json，每任务一签）；legacy 响应（Templates 直出 files
预签名 URL）走原路径。"""

import argparse

from tool_response import read_api_response, run_result
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from pack_forecast_result import as_json, export_forecast_tables, merge_he_forecast_csv, read_get_task
from render_forecast_summary import render_summary


FORECAST_FILES = {
    "enhancedDayaheadCsvUrl": "enhanced_dayahead.csv",
    "enhancedRealtimeCsvUrl": "enhanced_realtime.csv",
    "spreadDirectionCsvUrl": "spread_direction.csv",
    "user_consumption_prediction_csv": "user_consumption_prediction.csv",
    "multiday_dayahead_prediction_csv": "multiday_dayahead_prediction.csv",
}
# 算法 load-split（2026-12-08 两任务设计 §6.4）：全量链（Task 1）FORECAST 视图的
# user_consumption_prediction_csv 键恒 null——价格五件不含该键；负荷预测唯一交付
# 来源 = Task 2 收窄链 PRICE_USER_LOAD_FORECAST_GD 视图（G1 键）。
FORECAST_PRICE_FILES = {
    "curveSvgUrl": "curve.svg",
    "enhancedDayaheadCsvUrl": "enhanced_dayahead.csv",
    "enhancedRealtimeCsvUrl": "enhanced_realtime.csv",
    "spreadDirectionCsvUrl": "spread_direction.csv",
    "multiday_dayahead_prediction_csv": "multiday_dayahead_prediction.csv",
}
USER_LOAD_VIEW = "PRICE_USER_LOAD_FORECAST_GD"
USER_LOAD_FILES = {"userConsumptionPredictionCsvUrl": "user_consumption_prediction.csv"}
# 公共价格随件（2026-12-10 窄链 load-only 交付价格列）：USER_LOAD 视图 files 的公共区
# 价格键（FC TASK_USER_LOAD_RESULT_QUERY 按目标日锚定公共 record 直签，fail-open 可
# null）。键 → 本地件名与 FORECAST 价格件同构（复用全量路径的列处理与校验）；
# 四键齐则价格列/价差列/multiday 值/价格摘要补齐（price_source=public_forecast），
# 任一缺席静默降级回 load-only 占位（可选件不进 failures）。curve 随件键不消费
# （四表客户端渲染，汇总图本地出）。
PUBLIC_PRICE_FILES = {
    "publicDayaheadCsvUrl": "enhanced_dayahead.csv",
    "publicRealtimeCsvUrl": "enhanced_realtime.csv",
    "publicSpreadDirectionCsvUrl": "spread_direction.csv",
    "publicMultidayDayaheadCsvUrl": "multiday_dayahead_prediction.csv",
}
PUBLIC_PRICE_LOCALS = frozenset(PUBLIC_PRICE_FILES.values())
# 河北交付对齐链路产物：曲线图 + 双侧增强 CSV + 价差方向（无报量/用户负荷/多日件），
# 三件 CSV 另合并客户版单文件（{M}月{D}日预测结果.csv）
HE_FORECAST_FILES = {
    "curveSvgUrl": "curve.svg",
    "enhancedDayaheadCsvUrl": "enhanced_dayahead.csv",
    "enhancedRealtimeCsvUrl": "enhanced_realtime.csv",
    "spreadDirectionCsvUrl": "spread_direction.csv",
}
HE_PRODUCTS = {
    "curveSvgUrl": "curve_svg",
    "enhancedDayaheadCsvUrl": "enhanced_dayahead",
    "enhancedRealtimeCsvUrl": "enhanced_realtime",
    "spreadDirectionCsvUrl": "spread_direction",
}
HE_CHAIN_CODES = ("PRICE_DOC_PARSE_HE", "PRICE_PARSE_INGEST_HE")
GD_CHAIN_CODES = ("PRICE_DOC_PARSE_GD", "PRICE_PARSE_INGEST_GD")
BIDDING_FILES = {"biddingStrategyJsonUrl": "strategy.json"}
RUN_SUCCESSES = {"SUCCESS", "SUCCEEDED"}
TERMINAL_FAILURES = {"FAILED", "TIMEOUT", "CANCELED", "STOPPED"}
REFRESHABLE = {"missing_url", "invalid_url", "http_401", "http_403", "http_404"}
PUBLIC_OSS_HOST = re.compile(r"(?:[a-z0-9-]+\.)?oss-[a-z0-9-]+\.aliyuncs\.com")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def secure_download_url(url, parts):
    host = parts.hostname
    if not host or parts.username is not None or parts.fragment or not parts.query:
        return None
    if parts.scheme == "https":
        return url
    if (parts.scheme == "http" and parts.netloc.lower() == host
            and PUBLIC_OSS_HOST.fullmatch(host) and not host.endswith("-internal.aliyuncs.com")):
        # An OSS presign does not sign the scheme. Keep the signed host, path and query intact.
        return "https" + url[4:]
    return None


def batch_signed_map(path):
    """BatchGetTaskRunDownloadUrls 完整响应 → {(RunSeq, FileKey): DownloadUrl}。

    批量签名按 TaskId 单任务签发（1–50 项）；仅收集逐项 Success=True 的链接。"""
    if not path:
        return {}
    batch = read_api_response(path, "BatchGetTaskRunDownloadUrls")
    if batch.get("Success") is False:
        raise ValueError("BatchGetTaskRunDownloadUrls 调用失败")
    return {(item.get("RunSeq"), item.get("FileKey")): item.get("DownloadUrl")
            for item in (batch.get("Data") or {}).get("Files", [])
            if isinstance(item, dict) and item.get("Success") is True}


def round_file_url(view, original, signed_map):
    """轮次契约取件：在视图 ResultFiles 清单按文件名匹配交付件（基础名或带日期
    装饰的变体），批量签名响应须恰好命中一项；否则视为缺失。"""
    candidates = []
    stem, ext = original.rsplit(".", 1)
    for entry in view.get("ResultFiles") or []:
        file_key = entry.get("FileKey")
        if not isinstance(file_key, str):
            continue
        name = file_key.rsplit("/", 1)[-1]
        if (name == original or re.fullmatch(
                rf"{re.escape(stem)}_\d{{4}}-\d{{2}}-\d{{2}}_[A-Za-z0-9_-]+\.{re.escape(ext)}", name)):
            candidates.append(signed_map.get((view.get("RunSeq"), file_key)))
    return candidates[0] if len(candidates) == 1 else None


def task_plan(args):
    doc = read_get_task(args.task_json)
    data = doc["Data"]
    if doc.get("Success") is False or data.get("TaskId") != args.task_id:
        raise ValueError("GetTask 调用失败或响应与指定任务不一致")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", args.task_id):
        raise ValueError("无效的 TaskId")
    load_only = args.mode == "load-only"
    dual = args.load_task_json is not None
    if dual and load_only:
        raise ValueError("--mode load-only 为单任务形态，不接受 --load-task-json")
    # 轮次契约视图提取：LastRound.Templates[] 以 Runs[0] 合并 run 层字段（ResultDetail /
    # ResultFiles / RunSeq / RunId）；无 LastRound 回落 legacy data["Templates"]（files
    # 直取）。批量签名响应（BatchGetTaskRunDownloadUrls）按任务一一对应：主任务走
    # --download-json，双任务 Task 2 走 --load-download-json。
    last_round = data.get("LastRound")
    templates = last_round.get("Templates", []) if isinstance(last_round, dict) else data.get("Templates", [])
    views = {}
    for item in templates:
        runs = item.get("Runs") or []
        views[item["TemplateCode"]] = {**runs[0], **item} if runs else item
    round_mode = isinstance(last_round, dict)
    signed = batch_signed_map(getattr(args, "download_json", None))
    # 视图归属（code → (view, 所属任务终态)）：双任务形态合并 Task 2 视图（同码不覆盖）
    owners = {code: (view, data.get("Status")) for code, view in views.items()}
    load_signed, load_round_mode = {}, False
    if dual:
        load_doc = read_get_task(args.load_task_json)
        load_data = load_doc["Data"]
        if load_doc.get("Success") is False or load_data.get("TaskId") != args.load_task_id:
            raise ValueError("GetTask 调用失败或响应与指定负荷任务不一致")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", args.load_task_id):
            raise ValueError("无效的负荷任务 TaskId")
        load_round = load_data.get("LastRound")
        load_templates = load_round.get("Templates", []) if isinstance(load_round, dict) else load_data.get("Templates", [])
        for item in load_templates:
            runs = item.get("Runs") or []
            owners.setdefault(item["TemplateCode"],
                              ({**runs[0], **item} if runs else item, load_data.get("Status")))
        load_signed = batch_signed_map(getattr(args, "load_download_json", None))
        load_round_mode = isinstance(load_round, dict)
    load_view, _load_task_status = owners.get(USER_LOAD_VIEW, (None, None))
    if (dual or load_only) and (load_view is None or load_view.get("Status") not in RUN_SUCCESSES):
        raise ValueError("负荷预测尚无成功结果（收窄链 PRICE_USER_LOAD_FORECAST_GD 视图）")
    hebei = not load_only and "PRICE_FORECAST_HE" in owners
    forecast_view, forecast_task_status = (None, None) if load_only else (
        owners.get("PRICE_FORECAST_HE") or owners.get("PRICE_FORECAST_GD") or (None, None))
    # 视图归属即报量终态判定的所有者：legacy 单任务（四码链）归本任务；双任务 /
    # load-only 形态归负荷任务（owners 按来源任务记录状态）
    bidding_view, bidding_task_status = owners.get("PRICE_BIDDING_GD", (None, None))
    if not load_only:
        if forecast_view is None or forecast_view.get("Status") not in RUN_SUCCESSES:
            raise ValueError("预测尚无成功结果")
        # 仅 legacy 四码链（报量与本任务同体）允许任务因报量失败处于非 SUCCEEDED
        task1_bidding_failed = (bidding_view is not None
                                and "PRICE_BIDDING_GD" in views
                                and bidding_view.get("Status") in TERMINAL_FAILURES
                                and forecast_task_status in TERMINAL_FAILURES)
        if forecast_task_status != "SUCCEEDED" and not task1_bidding_failed:
            raise ValueError("需要终态的预测任务响应")
    bidding_failed = (bidding_view is not None and bidding_view.get("Status") in TERMINAL_FAILURES
                      and bidding_task_status in TERMINAL_FAILURES)
    if not bidding_failed and bidding_view is not None:
        if bidding_view.get("Status") not in RUN_SUCCESSES or bidding_task_status != "SUCCEEDED":
            raise ValueError("需要终态的报量任务响应")

    # groups: (view, 期望键集, 本任务批量签名表, 本任务是否轮次契约形态)
    groups = []
    if load_only:
        groups.append((load_view, USER_LOAD_FILES, signed, round_mode))
    elif hebei:
        groups.append((forecast_view, HE_FORECAST_FILES, signed, round_mode))
    elif dual:
        groups.append((forecast_view, FORECAST_PRICE_FILES, signed, round_mode))
        groups.append((load_view, USER_LOAD_FILES, load_signed, load_round_mode))
    else:
        groups.append((forecast_view, FORECAST_FILES, signed, round_mode))
    if bidding_view is not None and not bidding_failed:
        groups.append((bidding_view, BIDDING_FILES, load_signed if dual else signed,
                       load_round_mode if dual else round_mode))

    days = {args.date} if args.date else set()
    for code in (*(HE_CHAIN_CODES if hebei else GD_CHAIN_CODES), USER_LOAD_VIEW):
        view = owners.get(code, (None, None))[0] or {}
        if view.get("Status") in RUN_SUCCESSES:
            result = as_json(view.get("ResultSummary")) or {}
            target_date = result.get("targetDate")
            if isinstance(target_date, str) and target_date:
                days.add(target_date)
    artifacts, failures, optional_keys, runs = {}, {}, set(), []
    for view, expected, signed_map, view_round in groups:
        run_id = view.get("RunId")
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("GetTask 响应缺少成功环节的 RunId")
        runs.append(run_id)
        result = run_result(view)
        summary = as_json(result.get("summary")) or result
        if view is bidding_view and isinstance(summary.get("date"), str) and summary["date"]:
            days.add(summary["date"])
        files = as_json(result.get("files")) or {}
        result_files = view.get("ResultFiles") if view_round else None
        if view is load_view and not files and not result_files:
            # G1 装配未上线（视图无 files / 轮次清单）或产物缺失——如实失败，提示重查
            failures["userConsumptionPredictionCsvUrl"] = "missing_url"
            continue
        for key, original in expected.items():
            url = round_file_url(view, original, signed_map) if view_round else files.get(key)
            if url is None or url == "":
                failures[key] = "missing_url"
                continue
            if not isinstance(url, str) or any(char.isspace() or ord(char) < 32 for char in url):
                failures[key] = "invalid_url"
                continue
            try:
                parts = urlsplit(url)
            except ValueError:
                failures[key] = "invalid_url"
                continue
            name = unquote(parts.path).rsplit("/", 1)[-1]
            stem, ext = original.rsplit(".", 1)
            decorated = re.fullmatch(rf"{stem}_(\d{{4}}-\d{{2}}-\d{{2}})_[A-Za-z0-9_-]+\.{ext}", name)
            if decorated:
                days.add(decorated[1])
            download_url = secure_download_url(url, parts)
            if (download_url is None or "[REDACTED]" in unquote(url).upper()
                    or (name != original and not decorated)):
                failures[key] = "invalid_url"
                continue
            artifacts[key] = (name, download_url)
        if view is load_view and load_only:
            # 公共价格随件（可选件）：缺键/坏键静默降级（价格列回落占位），不进
            # failures——URL 校验与强制件同规，文件名装饰日期参与交易日收敛
            for key, original in PUBLIC_PRICE_FILES.items():
                url = round_file_url(view, original, signed_map) if view_round else files.get(key)
                if not isinstance(url, str) or not url or any(
                        char.isspace() or ord(char) < 32 for char in url):
                    continue
                try:
                    parts = urlsplit(url)
                except ValueError:
                    continue
                name = unquote(parts.path).rsplit("/", 1)[-1]
                stem, ext = original.rsplit(".", 1)
                decorated = re.fullmatch(rf"{stem}_(\d{{4}}-\d{{2}}-\d{{2}})_[A-Za-z0-9_-]+\.{ext}", name)
                download_url = secure_download_url(url, parts)
                if (download_url is None or "[REDACTED]" in unquote(url).upper()
                        or (name != original and not decorated)):
                    continue
                if decorated:
                    days.add(decorated[1])
                artifacts[key] = (name, download_url)
                optional_keys.add(key)
    if len(days) != 1:
        raise ValueError("无法唯一确定结果日，请核对原响应的交易日和产物文件名")
    day = days.pop()
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("产物交易日非法")
    fingerprint = hashlib.sha256(json.dumps([day, *runs]).encode("utf-8")).hexdigest()[:24]
    cache = args.work_dir / args.task_id / fingerprint
    return day, artifacts, failures, optional_keys, cache, bidding_failed, hebei, load_only


def check_artifact(path, name):
    if path.stat().st_size == 0:
        raise ValueError("空产物")
    if name.endswith(".csv"):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if "timestamp" not in (reader.fieldnames or ()) or next(reader, None) is None:
                raise ValueError("CSV 缺少时间列或数据")
    elif name.endswith(".json"):
        with path.open(encoding="utf-8-sig") as stream:
            value = json.load(stream)
        if not isinstance(value, dict) or not isinstance(value.get("normal"), list) or not value["normal"]:
            raise ValueError("策略 JSON 缺少均衡档数据")


def download(cache, name, url):
    destination = cache / name
    if destination.is_file():
        try:
            check_artifact(destination, name)
            return None
        except (OSError, ValueError, csv.Error):
            pass
    opener = build_opener(NoRedirect())
    for attempt in range(2):
        temporary = None
        try:
            # The path and query always retain the exact signed bytes from GetTask.
            with opener.open(url, timeout=12) as response:
                with NamedTemporaryFile(dir=cache, prefix=".part-", delete=False) as stream:
                    temporary = Path(stream.name)
                    shutil.copyfileobj(response, stream)
                length = response.headers.get("Content-Length")
                if length is not None and int(length) != temporary.stat().st_size:
                    raise HTTPException("下载长度不符")
            check_artifact(temporary, name)
            temporary.replace(destination)
            return None
        except HTTPError as error:
            failure = f"http_{error.code}"
            if error.fp is not None:
                error.close()
            if error.code not in (408, 429) and not 500 <= error.code < 600:
                return failure
        except (OSError, HTTPException):
            failure = "transfer_failed"
        except (ValueError, csv.Error):
            return "invalid_content"
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        if attempt == 0:
            time.sleep(1)
    return failure


def deliver_tables(day, cache, artifacts, args, bidding_failed, hebei=False, load_only=False):
    out = args.output_dir / f"forecast_result_{day}"
    if out.exists() or out.is_symlink():
        raise FileExistsError("本目录已有同交易日的结果，请为本任务选择新交付目录")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if hebei:
        return _deliver_he_files(day, cache, artifacts, out)
    # 双任务形（342c80d）收集 FORECAST_PRICE_FILES（含 curveSvgUrl 五件强校验），曲线图
    # 不进四表交付（四表客户端渲染、汇总图本地出——同 load-only「curve 随件键不消费」
    # 口径），仅入 file_spec 完成键映射，否则 curveSvgUrl 在此 KeyError（2026-12-10 实发）
    file_spec = {**FORECAST_FILES, **FORECAST_PRICE_FILES, **USER_LOAD_FILES,
                 **BIDDING_FILES, **PUBLIC_PRICE_FILES}
    paths = {file_spec[key]: cache / name for key, (name, _) in artifacts.items()}
    # 公共价格随件四 CSV 齐 → 走全量列处理（价格/价差/multiday/价格摘要补齐，价格
    # 摘要经 load_summary 回落 USER_LOAD 视图 publicForecast）；任一缺席 → load-only
    # 占位（价格列空，公共区提示行）
    has_public_price = load_only and PUBLIC_PRICE_LOCALS <= set(paths)
    files_spec_load_only = load_only and not has_public_price
    summary_error = None
    with TemporaryDirectory(dir=args.output_dir, prefix=".delivery-") as staging:
        tables = Path(staging) / "tables"
        files = export_forecast_tables(day, tables, args.task_json, paths, load_only=files_spec_load_only)
        summary = tables / f"forecast_summary_{day}.png"
        try:
            render_summary(files, day, summary,
                           bidding_status="failed" if bidding_failed else "complete",
                           font_file=args.font_file)
        except (ImportError, OSError, ValueError, RuntimeError) as error:
            summary_error = str(error)
            summary.unlink(missing_ok=True)
        else:
            files["forecast_summary"] = summary
        tables.rename(out)
    return out, {product: str((out / path.name).resolve()) for product, path in files.items()}, summary_error


def _deliver_he_files(day, cache, artifacts, out):
    """河北交付：链路原产物（曲线图 + 双侧增强 CSV + 价差方向）原样落盘，
    并把三件 CSV 按整点合并为客户版单文件（{M}月{D}日预测结果.csv）。"""
    paths = {HE_FORECAST_FILES[key]: cache / name for key, (name, _) in artifacts.items()}
    month, day_of_month = (int(part) for part in day.split("-")[1:3])
    merged_name = f"{month}月{day_of_month}日预测结果.csv"
    with TemporaryDirectory(dir=out.parent, prefix=".delivery-") as staging:
        tables = Path(staging) / "tables"
        tables.mkdir()
        files = {}
        for key, spec in HE_FORECAST_FILES.items():
            name = artifacts[key][0]
            shutil.copyfile(cache / name, tables / name)
            files[HE_PRODUCTS[key]] = tables / name
        merged = merge_he_forecast_csv(day, paths, tables / merged_name)
        files["merged_forecast"] = merged
        tables.rename(out)
    return out, {product: str((out / path.name).resolve()) for product, path in files.items()}, None


def run(args):
    day, artifacts, failures, optional_keys, cache, bidding_failed, hebei, load_only = task_plan(args)
    cache.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {key: pool.submit(download, cache, name, url) for key, (name, url) in artifacts.items()}
        for key, future in pending.items():
            failure = future.result()
            if failure:
                if key in optional_keys:
                    # 公共随件为可选件：下载失败静默降级（价格列回落占位），不失败主交付
                    artifacts.pop(key, None)
                    continue
                failures[key] = failure
    if failures:
        refresh = any(reason in REFRESHABLE for reason in failures.values())
        return {"success": False, "date": day, "task_id": args.task_id, "failures": failures,
                "next_action": "refresh_get_task" if refresh else "check_download",
                "ready_files": len(artifacts.keys() - failures.keys()), "work_dir": str(cache)}
    out, files, summary_error = deliver_tables(
        day, cache, artifacts, args, bidding_failed, hebei=hebei, load_only=load_only)
    result = {"success": True, "date": day, "task_id": args.task_id,
              "path": str(out.resolve()), "files": files, "downloaded_files": len(artifacts),
              "status": "bidding_failed_forecast_delivered" if bidding_failed else "complete"}
    if load_only:
        # 方案二（单任务）：价格来源两态——公共随件四键齐（price_source=public_forecast，
        # 价格列补齐公共区预测）或随件缺席（public_area 占位，走广东市场查数）
        if set(PUBLIC_PRICE_FILES) <= artifacts.keys():
            result["price_source"] = "public_forecast"
            result["price_note"] = "价格列来自公共区价格预测随件（按目标日锚定同源产物）"
        else:
            result["price_source"] = "public_area"
            result["price_note"] = "当日价格预测属公共区，可走广东市场查数"
    if summary_error is not None:
        result.update(summary_status="unavailable", summary_error=summary_error)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-json", required=True, type=Path,
                        help="Task 1 公共链终态响应（方案一）/ 单任务终态响应（legacy 与 load-only）")
    parser.add_argument("--download-json", type=Path,
                        help="主任务（或单任务形态）的完整批量签名响应（轮次契约形态时必传）")
    parser.add_argument("--load-download-json", type=Path,
                        help="方案一双任务形态：Task 2 的完整批量签名响应")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--load-task-json", type=Path,
                        help="方案一双任务形态：Task 2（窄预测+报量）终态 GetTask 响应")
    parser.add_argument("--load-task-id",
                        help="Task 2 的 TaskId（与 --load-task-json 配套）")
    parser.add_argument("--mode", choices=("default", "load-only"), default="default",
                        help="load-only=方案二单任务形态（负荷+报量；价格列优先公共随件补齐，"
                             "随件缺席时空——价格预测属公共区）")
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--date", help="仅在原始文件名无日期时，传已核实的交易日")
    parser.add_argument("--font-file", type=Path, help="用于汇总图的宿主中文字体文件")
    args = parser.parse_args()
    if args.load_task_json is not None and not args.load_task_id:
        parser.error("--load-task-json 需要配套 --load-task-id")
    if args.load_download_json is not None and args.load_task_json is None:
        parser.error("--load-download-json 需要配套 --load-task-json")
    try:
        reply = run(args)
    except (OSError, TypeError, ValueError, KeyError, AttributeError, OverflowError, csv.Error) as error:
        reply = {"success": False, "error": str(error)}
    print(json.dumps(reply, ensure_ascii=False))
    return 0 if reply["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
