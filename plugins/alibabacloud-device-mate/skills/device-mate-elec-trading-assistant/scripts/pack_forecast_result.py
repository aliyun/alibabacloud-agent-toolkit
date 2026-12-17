#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""电价预测逐时表规整器；独立命令保留 forecast_result ZIP 的导出方式。

输入 = 落盘目录（专家套件「交付落盘清单」的产物，文件名含 _auto-{runId} 段）：
    enhanced_dayahead_{date}_*.csv            → day_ahead_price_{date}.csv
    enhanced_realtime_{date}_*.csv            → realtime_price_{date}.csv
    user_consumption_prediction_{date}_*.csv  → load_forecast_{date}.csv
    multiday_dayahead_prediction_{date}_*.csv → multiday_dayahead_{date}.csv
    spread_direction_{date}_*.csv             → spread_probability_{date}.csv
    strategy_{date}_*.json（三档报量策略）      → trade_decision_{date}.csv
    （user_consumption / multiday / strategy 缺文件记入 manifest.skipped_optional，不阻断打包）

换算口径（对客 forecast_result 契约）：
    - 15 分钟网格 → 小时粒度：仅取整点槽位（minute==0）行，24 点/日（multiday 5 日 120 点）
    - time = 北京时间整点 epoch 秒；runTime = "YYYY-MM-DD HH:MM:SS"
    - day_ahead_price = corrected；_raw = predicted；_delta = delta；正/负 → 1/0
    - mean/valley/peak 与 spread 六项统计、evidence 文本：优先取 GetTask 响应 FORECAST
      ResultDetail（缺省读 ResultSummary）的 dayahead/realtime/spread/evidence（平台权威值）；未提供 --task-json
      时按落盘数据重算、evidence 取 enhanced_dayahead 的 background 列
    - trade_decision 三档 quantity/adjust_pct 逐字保留 strategy JSON 浮点精度

用法：
    python3 pack_forecast_result.py <落盘目录> [--task-json <GetTask响应.json>] \
        [--date YYYY-MM-DD] [--out <输出.zip>] [--keep-raw]
    缺省输出：<落盘目录>/forecast_result_{目标日}.zip（zip 内文件平铺根级，无嵌套目录）
    打包即清理（缺省）：zip 完整性校验通过后删除落盘原料（预测 6 件 + strategy + curve
    SVG）与规整暂存目录，交付目录只剩 zip；--keep-raw 保留全部中间产物（排查用）。
"""

import argparse
import csv
from decimal import Decimal, InvalidOperation
import glob
import json
import os
from pathlib import Path
import re
import shutil
import sys
import zipfile
from datetime import datetime, timedelta, timezone

from tool_response import as_json, read_api_response, run_result

BJ = timezone(timedelta(hours=8))
PRODUCT_ORDER = ["day_ahead_price", "realtime_price", "load_forecast",
                 "trade_decision", "spread_probability", "multiday_dayahead"]
DECISION = "forecast_decision"
TIERS = ("conservative", "normal", "aggressive")
QUANTITY_COLUMNS = tuple(f"trade_decision_{tier}" for tier in TIERS)
FACTOR_COLUMNS = tuple(f"{column}_adjust_pct" for column in QUANTITY_COLUMNS)
DECISION_COLUMNS = ("runTime", "day_ahead_price", "realtime_price",
                    "spread_probability", "spread_probability_direction",
                    *QUANTITY_COLUMNS, *FACTOR_COLUMNS)
# 河北客户版合并单文件（{M}月{D}日预测结果.csv）表头
HE_MERGED_HEADER = ("时间戳", "正价差概率", "价差方向", "日前预测价（元/MWh）", "实时预测价（元/MWh）")
HE_SPREAD_LABELS = ("正", "负", "中性")


def he_spread_label(row, rt):
    """校验并原样返回河北独立预测的价差方向，取值为正、负或中性。"""
    label = str(row.get("predicted_direction_label") or "").strip()
    if label not in HE_SPREAD_LABELS:
        raise ValueError(f"{rt} 的独立方向标签须为 正/负/中性，实际为 {label!r}")
    return label


def merge_he_forecast_csv(day, source_paths, output):
    """河北三件交付 CSV（日前/实时增强 + 价差方向）按整点合并为客户版单文件。

    输出包含时间戳、正价差概率（原样精度）、三态方向、
    双侧增强后预测价（enhanced corrected，数值校验后原样字符串写出）。
    """
    start = parse_ts(f"{day} 00:00:00")
    expected = {start + timedelta(hours=hour): None for hour in range(24)}
    dayahead = verified_hours(source_paths["enhanced_dayahead.csv"], expected)
    realtime = verified_hours(source_paths["enhanced_realtime.csv"], expected)
    spread = verified_hours(source_paths["spread_direction.csv"], expected)
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HE_MERGED_HEADER)
        for stamp in expected:
            rt = stamp.isoformat(sep=" ")
            da = checked_number(dayahead[stamp].get("corrected"), f"{rt} 日前预测")
            real = checked_number(realtime[stamp].get("corrected"), f"{rt} 实时预测")
            p = checked_number(spread[stamp].get("predicted"), f"{rt} 独立正价差概率", 0, 1)
            writer.writerow((rt, str(p), he_spread_label(spread[stamp], rt), str(da), str(real)))
    return output
PRICE_INFO = "price_prediction_info"
PRICE_INFO_COLUMNS = tuple(
    f"{price}_{stat}"
    for price in ("day_ahead_price", "realtime_price")
    for stat in ("mean", "valley", "peak")
) + ("price_evidence",)


def fail(msg):
    print(f"pack_forecast_result: {msg}", file=sys.stderr)
    sys.exit(1)


def parse_ts(s):
    return datetime.strptime(s.strip(), "%Y-%m-%d %H:%M:%S")


def epoch(ts):
    return int(ts.replace(tzinfo=BJ).timestamp())


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def hourly_rows(path):
    """96 格网格 → 整点行（保持原顺序），并解析 timestamp。"""
    out = []
    for r in read_csv(path):
        try:
            ts = parse_ts(r["timestamp"])
        except (ValueError, KeyError):
            continue
        if ts.minute == 0 and ts.second == 0:
            out.append((ts, r))
    return out


def find_one(directory, prefix, ext):
    hits = sorted(glob.glob(os.path.join(directory, f"{prefix}_*.{ext}")))
    return hits[0] if hits else None


def read_get_task(path):
    """Read the original API response or its MCP JSON envelope."""
    doc = read_api_response(path, "GetTask")
    if not isinstance(doc.get("Data"), dict):
        raise ValueError("需要完整的 GetTask 响应 JSON")
    return doc


def direction_label(raw):
    raw = (raw or "").strip()
    return {"正": "1", "负": "0"}.get(raw, raw)


def longest_runs(labels):
    best_pos = best_neg = cur = 0
    last = None
    for d in labels:
        cur = (cur + 1) if d == last else 1
        if d == 1:
            best_pos = max(best_pos, cur)
        else:
            best_neg = max(best_neg, cur)
        last = d
    return best_pos, best_neg


def load_summary(task_json_path):
    """GetTask 响应 → (evidence, dayahead, realtime, spread)；缺字段为 None。

    2026-12-10 公共价格随件：无 FORECAST 视图的任务（窄链 load-only + 公共随件）回落
    USER_LOAD 视图 summary.publicForecast——FC TASK_USER_LOAD_RESULT_QUERY 按目标日
    锚定公共区价格的同源摘要（dayahead/realtime 峰谷均值 + evidence）；两类视图
    皆缺才报错。"""
    doc = read_get_task(task_json_path)
    data = doc.get("Data") or {}
    round_view = data.get("LastRound")
    templates = round_view.get("Templates") if isinstance(round_view, dict) else data.get("Templates")
    public_fallback = None
    for t in templates or []:
        code = t.get("TemplateCode")
        if code in ("PRICE_FORECAST_GD", "PRICE_FORECAST", "PRICE_FORECAST_HE"):
            runs = t.get("Runs") or []
            current = runs[0] if runs else t
            result = run_result(current)
            summary = as_json(result.get("summary"))
            summary = result if summary is None else summary
            return (summary.get("evidence"), as_json(summary.get("dayahead")),
                    as_json(summary.get("realtime")), as_json(summary.get("spread")))
        if code == "PRICE_USER_LOAD_FORECAST_GD" and public_fallback is None:
            runs = t.get("Runs") or []
            current = runs[0] if runs else t
            result = run_result(current)
            public_fallback = as_json(result.get("publicForecast"))
    if public_fallback is not None:
        return (public_fallback.get("evidence"), as_json(public_fallback.get("dayahead")),
                as_json(public_fallback.get("realtime")), as_json(public_fallback.get("spread")))
    raise ValueError("GetTask 响应中未找到 PRICE_FORECAST(_GD) 模板视图")


def fmt(x):
    return str(float(x)) if x is not None else ""


def export_legacy_tables(src, date, stage, task_json=None):
    """Preserve the standalone ZIP command's historical output contract."""
    def locate(prefix, ext):
        probe = find_one(src, f"{prefix}_{date}", ext)
        # Some platform runs sign an undecorated filename in the same run directory.
        bare = os.path.join(src, f"{prefix}.{ext}")
        return probe or (bare if os.path.isfile(bare) else None)

    evidence = day_stats = rt_stats = sp_stats = None
    if task_json:
        evidence, day_stats, rt_stats, sp_stats = load_summary(task_json)

    produced = {}      # name -> {"header": [...], "rows": [...], "status", "message", "points"}
    missing, skipped = [], []

    def register(name, header, rows, present, status, message):
        if not present:
            skipped.append(name)
            return
        produced[name] = {"header": header, "rows": rows, "status": status,
                          "message": message, "points": len(rows)}
        if status != "ready":
            missing.append(name)

    def rt(x, ts):
        return ts.strftime("%Y-%m-%d %H:%M:%S")

    # ---------- day_ahead_price / realtime_price ----------
    for name, prefix, stats in [("day_ahead_price", "enhanced_dayahead", day_stats),
                                ("realtime_price", "enhanced_realtime", rt_stats)]:
        path = locate(prefix, "csv")
        if not path:
            register(name, [], [], False, "skipped", "")
            continue
        rows = hourly_rows(path)
        if not rows:
            register(name, [], [], True, "not_ready", "无整点数据")
            continue
        vals = [float(r["corrected"]) for _, r in rows if (r.get("corrected") or "").strip()]
        if stats:
            mean, valley, peak = stats.get("mean"), stats.get("valley"), stats.get("peak")
        elif vals:
            mean, valley, peak = (round(sum(vals) / len(vals), 2),
                                  round(min(vals), 2), round(max(vals), 2))
        else:
            mean = valley = peak = None
        if evidence is None:
            for _, r in rows:
                if (r.get("background") or "").strip():
                    evidence = r["background"].strip()
                    break
        out = []
        for ts, r in rows:
            out.append([epoch(ts), rt(name, ts), r.get("corrected", ""), r.get("predicted", ""),
                        r.get("delta", ""), direction_label(r.get("spread_direction")),
                        r.get("reason", ""),
                        "ready" if (r.get("corrected") or "").strip() else "not_ready", "",
                        mean if mean is not None else "", valley if valley is not None else "",
                        peak if peak is not None else "", evidence or ""])
        register(name, [name, f"{name}_raw", f"{name}_delta", f"{name}_direction",
                        f"{name}_reason", f"{name}_status", f"{name}_message",
                        f"{name}_mean", f"{name}_valley", f"{name}_peak", f"{name}_evidence"],
                 out, True, "ready" if all(str(x[7]) == "ready" for x in out) else "not_ready", "")

    # ---------- load_forecast ----------
    path = locate("user_consumption_prediction", "csv")
    if path:
        rows = hourly_rows(path)
        out = [[epoch(ts), rt(None, ts), r.get("predicted", ""),
                "ready" if (r.get("predicted") or "").strip() else "not_ready", ""]
               for ts, r in rows]
        register("load_forecast",
                 ["load_forecast", "load_forecast_status", "load_forecast_message"],
                 out, True,
                 ("ready" if rows and all(str(x[3]) == "ready" for x in out) else "not_ready"),
                 "" if rows else "无整点数据")
    else:
        register("load_forecast", [], [], False, "skipped", "")

    # ---------- trade_decision（strategy JSON 三档） ----------
    path = locate("strategy", "json")
    if path:
        with open(path, encoding="utf-8") as f:
            strategy = json.load(f)
        tiers = {k: {int(e["time"]): e for e in (strategy.get(k) or [])}
                 for k in ("conservative", "normal", "aggressive")}
        times = sorted(tiers["normal"])
        out = []
        for t in times:
            row = [t, datetime.fromtimestamp(t, BJ).strftime("%Y-%m-%d %H:%M:%S")]
            for tier in ("conservative", "normal", "aggressive"):
                e = tiers[tier].get(t)
                row.append(fmt(e["quantity"]) if e else "")
            for tier in ("conservative", "normal", "aggressive"):
                e = tiers[tier].get(t)
                row.append(fmt(e["adjust_pct"]) if e else "")
            row.extend(["ready", ""])
            out.append(row)
        register("trade_decision",
                 ["trade_decision_conservative", "trade_decision_normal", "trade_decision_aggressive",
                  "trade_decision_conservative_adjust_pct", "trade_decision_normal_adjust_pct",
                  "trade_decision_aggressive_adjust_pct", "trade_decision_status",
                  "trade_decision_message"],
                 out, True, "ready" if out else "not_ready", "" if out else "策略为空")
    else:
        register("trade_decision", [], [], False, "skipped", "")

    # ---------- spread_probability ----------
    path = locate("spread_direction", "csv")
    if path:
        rows = hourly_rows(path)
        labels = []
        for _, r in rows:
            raw = (r.get("predicted_direction_label") or "").strip()
            labels.append(int(float(raw)) if raw else 0)
        if sp_stats:
            pos, neg = sp_stats.get("positiveCount"), sp_stats.get("negativeCount")
            total, ratio = sp_stats.get("totalPoints"), sp_stats.get("positiveRatio")
            lpos, lneg = sp_stats.get("longestPositiveRun"), sp_stats.get("longestNegativeRun")
        elif labels:
            pos, neg = sum(labels), len(labels) - sum(labels)
            total, ratio = len(labels), round(pos / len(labels), 4)
            lpos, lneg = longest_runs(labels)
        else:
            pos = neg = total = ratio = lpos = lneg = None
        out = []
        for ts, r in rows:
            out.append([epoch(ts), rt(None, ts), r.get("predicted", ""),
                        r.get("predicted_direction_label", ""),
                        "ready" if (r.get("predicted") or "").strip() else "not_ready", "",
                        pos if pos is not None else "", neg if neg is not None else "",
                        total if total is not None else "", ratio if ratio is not None else "",
                        lpos if lpos is not None else "", lneg if lneg is not None else ""])
        register("spread_probability",
                 ["spread_probability", "spread_probability_direction", "spread_probability_status",
                  "spread_probability_message", "spread_probability_positive_count",
                  "spread_probability_negative_count", "spread_probability_total_points",
                  "spread_probability_positive_ratio", "spread_probability_longest_positive_run",
                  "spread_probability_longest_negative_run"],
                 out, True,
                 ("ready" if rows and all(str(x[4]) == "ready" for x in out) else "not_ready"),
                 "" if rows else "无整点数据")
    else:
        register("spread_probability", [], [], False, "skipped", "")

    # ---------- multiday_dayahead ----------
    path = locate("multiday_dayahead_prediction", "csv")
    if path:
        rows = hourly_rows(path)
        out = []
        for ts, r in rows:
            out.append([epoch(ts), rt(None, ts), r.get("predicted", ""), r.get("predicted", ""),
                        "ready" if (r.get("predicted") or "").strip() else "not_ready", "",
                        evidence or ""])
        register("multiday_dayahead",
                 ["multiday_dayahead", "multiday_dayahead_raw", "multiday_dayahead_status",
                  "multiday_dayahead_message", "multiday_dayahead_evidence"],
                 out, True,
                 ("ready" if rows and all(str(x[4]) == "ready" for x in out) else "not_ready"),
                 "" if rows else "无整点数据")
    else:
        register("multiday_dayahead", [], [], False, "skipped", "")

    if "day_ahead_price" not in produced and "realtime_price" not in produced:
        raise ValueError("无 enhanced_dayahead / enhanced_realtime 交付件")

    os.makedirs(stage, exist_ok=True)

    types, files = {}, {}
    for name in PRODUCT_ORDER:
        if name not in produced:
            continue
        spec = produced[name]
        header = ["time", "runTime"] + spec["header"]
        rows = spec["rows"]
        with open(os.path.join(stage, f"{name}_{date}.csv"), "w",
                  encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)
        types[name] = {"status": spec["status"], "message": spec["message"],
                        "points": spec["points"]}
        files[name] = {"csv": f"{name}_{date}.csv", "rows": spec["points"],
                       "columns": header, "status": spec["status"],
                       "message": spec["message"], "points": spec["points"]}

    manifest = {
        "date": date,
        "generated_at": datetime.now(BJ).strftime("%Y-%m-%d %H:%M:%S +0800"),
        "source": "预测结果查询",
        "types": types,
        "files": files,
        "rows": sum(v["rows"] for v in files.values()),
        "complete": not missing,
        "missing": missing,
        "skipped_optional": [n for n in PRODUCT_ORDER if n in skipped],
    }
    with open(os.path.join(stage, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return manifest


def checked_number(value, label, minimum=None, maximum=None):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{label} 缺少有效数值") from None
    if not number.is_finite() or (minimum is not None and number < minimum) or (
            maximum is not None and number > maximum):
        raise ValueError(f"{label} 数值超出允许范围")
    return number


def verified_hours(path, expected):
    rows = {}
    for stamp, row in hourly_rows(path):
        if stamp in rows:
            raise ValueError(f"{path.name} 整点重复：{stamp}")
        rows[stamp] = row
    if rows.keys() != expected.keys():
        raise ValueError(f"{path.name} 未覆盖要求的 {len(expected)} 个北京时间整点")
    return rows


def strategy_by_hour(path, day, expected):
    rows = {stamp: [""] * 6 for stamp in expected}
    if path is None:
        return rows
    with path.open(encoding="utf-8-sig") as stream:
        strategy = json.load(stream, parse_float=Decimal)
    if strategy.get("date") != day:
        raise ValueError("报量策略与预测交易日不一致")
    unix_hours = {str(epoch(stamp)): stamp for stamp in expected}
    for index, tier in enumerate(TIERS):
        seen = set()
        for entry in strategy.get(tier) or []:
            stamp = unix_hours.get(str(entry.get("time")))
            if stamp is None or stamp in seen:
                raise ValueError(f"{tier} 报量含错误日期、非整点或重复时点")
            seen.add(stamp)
            for offset, field in ((0, "quantity"), (3, "adjust_pct")):
                value = checked_number(entry.get(field), f"{tier} {stamp} {field}", minimum=0)
                rows[stamp][index + offset] = str(value)
        if seen != expected.keys():
            raise ValueError(f"{tier} 报量未覆盖 24 个整点")
    return rows


def price_info(task_json, prices):
    evidence, dayahead, realtime, _ = load_summary(task_json)
    values = []
    for summary, curve in zip((dayahead, realtime), prices):
        for stat, fallback in (("mean", sum(curve) / len(curve)),
                               ("valley", min(curve)), ("peak", max(curve))):
            value = (summary or {}).get(stat)
            values.append(checked_number(value, f"预测摘要 {stat}")
                          if value is not None else round(fallback, 2))
    if isinstance(evidence, list):
        evidence = "；".join(str(item) for item in evidence if item)
    return [*values, evidence or ""]


def export_forecast_tables(day, stage, task_json, source_paths, load_only=False):
    """Write the four user-facing tables directly from the signed task artifacts.

    load_only=True（方案二单任务形态，算法 load-split 两任务设计 §6.4）：本任务无价格
    产物且公共随件缺席——forecast_decision 的价格列与价差列留空、倍率列照常有值，
    multiday 列留空，price_prediction_info 以公共区提示行占位；负荷预测与报量策略
    照常校验导出。load_only=False 时价格五件 CSV 须齐（全量任务自有产物，或窄链
    load-only 的公共随件——调用方按 USER_LOAD 视图 public* 键位决定；后者的价格
    摘要经 load_summary 回落 USER_LOAD 视图 summary.publicForecast）。"""
    start = parse_ts(f"{day} 00:00:00")
    expected = {start + timedelta(hours=hour): None for hour in range(24)}
    horizon = {start + timedelta(hours=hour): None for hour in range(120)}
    bids = strategy_by_hour(source_paths.get("strategy.json"), day, expected)
    decision_rows, load_rows = [], []
    if load_only:
        load = verified_hours(source_paths["user_consumption_prediction.csv"], expected)
        for stamp in expected:
            rt = stamp.isoformat(sep=" ")
            user_load = checked_number(load[stamp].get("predicted"), f"{rt} 用户负荷", minimum=0)
            decision_rows.append([rt, "", "", "", "", *bids[stamp]])
            load_rows.append([rt, user_load])
        multi_rows = [[stamp.isoformat(sep=" "), ""] for stamp in horizon]
        info_rows = [[""] * 6 + ["负荷上报单任务：当日价格预测属公共区（可走广东市场查数），价格列为空"]]
    else:
        dayahead = verified_hours(source_paths["enhanced_dayahead.csv"], expected)
        realtime = verified_hours(source_paths["enhanced_realtime.csv"], expected)
        spread = verified_hours(source_paths["spread_direction.csv"], expected)
        load = verified_hours(source_paths["user_consumption_prediction.csv"], expected)
        multiday = verified_hours(source_paths["multiday_dayahead_prediction.csv"], horizon)
        prices = ([], [])
        for stamp in expected:
            rt = stamp.isoformat(sep=" ")
            da = checked_number(dayahead[stamp].get("corrected"), f"{rt} 日前预测")
            real = checked_number(realtime[stamp].get("corrected"), f"{rt} 实时预测")
            prices[0].append(da)
            prices[1].append(real)
            p = checked_number(spread[stamp].get("predicted"), f"{rt} 独立正价差概率", 0, 1)
            direction = checked_number(spread[stamp].get("predicted_direction_label"), f"{rt} 独立方向", 0, 1)
            if direction not in (0, 1):
                raise ValueError(f"{rt} 的独立方向标签须为 0 或 1")
            user_load = checked_number(load[stamp].get("predicted"), f"{rt} 用户负荷", minimum=0)
            decision_rows.append([rt, da, real, p, int(direction), *bids[stamp]])
            load_rows.append([rt, user_load])
        multi_rows = [
            [stamp.isoformat(sep=" "), checked_number(multiday[stamp].get("predicted"), f"{stamp} 多日日前预测")]
            for stamp in horizon
        ]
        info_rows = [price_info(task_json, prices)]

    tables = {
        DECISION: (f"{DECISION}_{day}.csv", DECISION_COLUMNS, decision_rows),
        PRICE_INFO: (f"{PRICE_INFO}.csv", PRICE_INFO_COLUMNS, info_rows),
        "multiday_dayahead": (f"multiday_dayahead_{day}.csv", ("runTime", "multiday_dayahead"), multi_rows),
        "load_forecast": (f"load_forecast_{day}.csv", ("runTime", "load_forecast"), load_rows),
    }
    stage.mkdir(parents=True, exist_ok=True)
    files = {}
    for product, (filename, columns, rows) in tables.items():
        path = stage / filename
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(columns)
            writer.writerows(rows)
        files[product] = path
    return files


def main():
    ap = argparse.ArgumentParser(description="电价逐时表 ZIP 导出（forecast_result 契约）")
    ap.add_argument("delivery_dir", help="落盘交付目录（含 _auto-{runId} 原名文件）")
    ap.add_argument("--task-json", help="GetTask 响应 JSON 文件（统计/evidence 权威源，推荐）")
    ap.add_argument("--date", help="目标日 YYYY-MM-DD（缺省从文件名提取）")
    ap.add_argument("--out", help="输出 zip 路径（缺省 <落盘目录>/forecast_result_{日期}.zip）")
    ap.add_argument("--keep-raw", action="store_true",
                    help="保留落盘原料与暂存目录（缺省打包校验通过后清理，只留 zip）")
    args = ap.parse_args()

    src = args.delivery_dir
    if not os.path.isdir(src):
        fail(f"落盘目录不存在: {src}")
    date = args.date
    if not date:
        probe = find_one(src, "enhanced_dayahead", "csv")
        match = re.search(r"_(\d{4}-\d{2}-\d{2})_", os.path.basename(probe)) if probe else None
        date = match[1] if match else None
    if not date:
        fail("无法确定目标日：请用 --date 指定，或确认目录内有 enhanced_dayahead_{日期}_*.csv")

    out_zip = args.out or os.path.join(src, f"forecast_result_{date}.zip")
    stage = os.path.join(os.path.dirname(os.path.abspath(out_zip)), f"forecast_result_{date}")
    try:
        manifest = export_legacy_tables(src, date, stage, args.task_json)
    except ValueError as error:
        fail(str(error))
    files = manifest["files"]

    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for item in files.values():
            z.write(os.path.join(stage, item["csv"]), item["csv"])
        z.write(os.path.join(stage, "manifest.json"), "manifest.json")

    # zip 完整性校验——通过才允许清理原料，失败保留全部现场
    expected = len(files) + 1
    with zipfile.ZipFile(out_zip) as z:
        if z.testzip() is not None or len(z.namelist()) != expected:
            fail(f"zip 校验失败（成员 {len(z.namelist())}/{expected}），保留原料与暂存目录: {out_zip}")

    print(f"打包完成: {out_zip}")
    print(f"  产物 {len(files)} 类 / {manifest['rows']} 行；"
          f"missing={manifest['missing'] or '[]'} skipped_optional={manifest['skipped_optional'] or '[]'}")

    if args.keep_raw:
        print(f"  --keep-raw：保留原料与规整目录（zip 同源）: {stage}")
        return

    # 打包即清理：暂存目录 + 落盘原料（按已知命名模式，只清本目标日交付件）
    shutil.rmtree(stage, ignore_errors=True)
    raw_prefixes = ["enhanced_dayahead", "enhanced_realtime", "user_consumption_prediction",
                    "multiday_dayahead_prediction", "spread_direction", "strategy", "curve"]
    removed = []
    for prefix in raw_prefixes:
        for f in glob.glob(os.path.join(src, f"{prefix}_{date}_*.*")):
            try:
                os.remove(f)
                removed.append(os.path.basename(f))
            except OSError:
                pass
    print(f"  已清理原料 {len(removed)} 件与暂存目录，交付目录只剩: {os.path.basename(out_zip)}")


if __name__ == "__main__":
    main()
