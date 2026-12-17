#!/usr/bin/env python3
"""Download raw CSVs and render the fixed charts for a local market query plan."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date, time, timedelta
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile
from time import perf_counter
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import build_opener

from plan_market_query import HE_MARKET, STRATEGY, TIER_LABELS, catalog, province_lookup
from render_query_chart import FontUnavailable, draw_chart, timestamp
from deliver_forecast_result import NoRedirect, secure_download_url
from tool_response import as_json, read_api_response, run_result


SUCCESS = {"SUCCESS", "SUCCEEDED"}
FAILURE = {"FAILED", "TIMEOUT", "CANCELED", "STOPPED", "SKIPPED"}
DATE_COLOURS = ("#2563a5", "#d46b27", "#2d8a72", "#8755a1", "#9b7b38", "#cb4b71")
TIME_COLUMNS = ("ts", "timestamp", "runTime", "time")


def read_json(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def csv_table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)):
            raise ValueError(f"{path.name} 存在重复表头")
        column = next((item for item in TIME_COLUMNS if item in fields), None)
        if not column:
            raise ValueError(f"{path.name} 没有可识别的时间列")
        rows, seen = [], set()
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path.name} 第 {reader.line_num} 行列数与表头不符")
            stamp = timestamp(row[column])
            if stamp.second or stamp.microsecond or stamp in seen:
                raise ValueError(f"{path.name} 含重复时间或非分钟时点")
            rows.append((stamp, row))
            seen.add(stamp)
    return fields, rows


def job_scope(job):
    params = job["params"]
    if job["template"] == STRATEGY:
        return params["targetDate"], params["targetDate"]
    return params["startDate"], params["endDate"]


def csv_url(result, template):
    files = as_json(result.get("files")) or {}
    key = "strategyDataUrl" if template == STRATEGY else "marketDataUrl"
    return files.get(key) or files.get("csvUrl") or result.get("csvUrl")


def multiday_url(result, template):
    """多日日前价随件（2026-12-09 查数扩展）：market 查数 files 契约的第二个键；
    键为 null（无公共预测或占位）时返回 None。策略查数无随件。轮次契约形态
    （LastRound / ResultFiles）下随件键不在 files 契约中，返回 None 如实降级
    （主 CSV 交付不受影响）。"""
    if template == STRATEGY:
        return None
    files = as_json(result.get("files")) or {}
    return files.get("multidayDataUrl")


def get_terminal(job, task_id, path, download_path=None):
    response = read_api_response(path, "GetTask")
    data = response.get("Data") or {}
    if response.get("Success") is False or data.get("TaskId") != task_id:
        raise ValueError("GetTask 响应与本次 TaskId 不一致")
    last_round = data.get("LastRound")
    views = (last_round.get("Templates") if isinstance(last_round, dict) else data.get("Templates")) or []
    view = next((item for item in views if item.get("TemplateCode") == job["template"]), {})
    if views and not view:
        raise ValueError("任务模板与本次查询计划不符")
    runs = view.get("Runs") or []
    if runs:
        view = {**runs[0], **view}
    status = view.get("Status") or data.get("Status")
    if status in FAILURE or data.get("Status") in FAILURE:
        return "failed", None, None
    if data.get("Status") not in SUCCESS or status not in SUCCESS:
        return "pending", None, None
    result = run_result(view) or as_json(data.get("ResultSummary")) or {}
    scope = as_json(result.get("queryScope")) or as_json(result.get("summary")) or result
    start, end = job_scope(job)
    for expected, keys in ((start, ("start_date", "startDate", "tradeDate", "trade_date", "targetDate")),
                           (end, ("end_date", "endDate", "tradeDate", "trade_date", "targetDate"))):
        if any(scope.get(key) and scope[key] != expected for key in keys):
            raise ValueError("任务结果日期与本次查询计划不符")
    if isinstance(last_round, dict):
        coords = {file.get("FileKey") for file in view.get("ResultFiles") or []
                  if isinstance(file.get("FileKey"), str) and file["FileKey"].lower().endswith(".csv")}
        url = None
        if len(coords) == 1 and download_path:
            signed = read_api_response(download_path, "BatchGetTaskRunDownloadUrls")
            if signed.get("Success") is False:
                raise ValueError("BatchGetTaskRunDownloadUrls 调用失败")
            for item in (signed.get("Data") or {}).get("Files", []):
                if (item.get("Success") is True and item.get("RunSeq") == view.get("RunSeq")
                        and item.get("FileKey") in coords):
                    url = item.get("DownloadUrl")
                    break
    else:
        url = csv_url(result, job["template"])
    extra = multiday_url(result, job["template"])
    if not url and (result.get("status") == "no_data" or scope.get("status") == "no_data"):
        return "no_data", None, None
    return "ready", url, extra


def _op_day(stamp, interval_end=False):
    if interval_end:
        return (stamp - timedelta(minutes=15)).date().isoformat()
    return stamp.date().isoformat()


def _clock_minute(stamp, interval_end=False):
    if interval_end and stamp.hour == 0 and stamp.minute == 0:
        return 24 * 60
    return stamp.hour * 60 + stamp.minute


def _parse_clock_min(raw):
    text = str(raw).strip()
    if text == "24:00":
        return 24 * 60
    parsed = time.fromisoformat(text)
    return parsed.hour * 60 + parsed.minute


def download_csv(url, directory, expected_scope, interval_end=False):
    if not isinstance(url, str) or any(char.isspace() or ord(char) < 32 for char in url):
        return None, "refresh_get_task"
    try:
        parts = urlsplit(url)
        secured = secure_download_url(url, parts)
    except ValueError:
        return None, "refresh_get_task"
    filename = unquote(parts.path).rsplit("/", 1)[-1]
    if not secured or "[REDACTED]" in unquote(url).upper() or not re.fullmatch(r"[\w.-]+\.csv", filename):
        return None, "refresh_get_task"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination = directory / filename
    opener = build_opener(NoRedirect())
    for attempt in range(2):
        temporary = None
        try:
            with opener.open(secured, timeout=12) as response, NamedTemporaryFile(
                    dir=directory, prefix=".csv-", delete=False) as output:
                temporary = Path(output.name)
                shutil.copyfileobj(response, output)
                length = response.headers.get("Content-Length")
                if length is not None and output.tell() != int(length):
                    raise HTTPException("CSV 下载长度不符")
            _, rows = csv_table(temporary)
            if any(not expected_scope[0] <= _op_day(stamp, interval_end) <= expected_scope[1] for stamp, _ in rows):
                raise ValueError("CSV 时点超出该任务的查询日期")
            temporary.replace(destination)
            return str(destination), None
        except HTTPError as error:
            code = error.code
            if error.fp is not None:
                error.close()
            if code in (401, 403, 404):
                return None, "refresh_get_task"
            if code not in (408, 429) and not 500 <= code <= 599:
                return None, f"http_{code}"
        except (OSError, HTTPException):
            pass
        except (ValueError, OverflowError, csv.Error):
            return None, "invalid_csv"
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
    return None, "download_failed"


def collect(job, task_id, response, cache, interval_end=False, download_path=None):
    base = {"job_id": job["id"], "task_id": task_id}
    record = cache / f"{job['id']}.json"
    is_end = interval_end or (job.get("template") == HE_MARKET)
    try:
        previous = read_json(record) if record.is_file() else {}
        if previous and previous["task_id"] != task_id:
            raise ValueError("已记录不同的 TaskId，请使用本次查数的独立工作目录")
        if previous.get("status") == "ready" and Path(previous["csv"]).is_file():
            if previous.get("multiday") and not Path(previous["multiday"]).is_file():
                previous.pop("multiday", None)
            return previous
        status, url, extra = get_terminal(job, task_id, response, download_path)
        result = {**base, "status": status}
        if status == "ready":
            raw, error = download_csv(url, cache / job["id"] / task_id, job_scope(job), interval_end=is_end)
            if raw:
                result["csv"] = raw
                if extra:
                    # 多日随件 fail-open：跨目标日起 4 天（放宽时点校验区间）；
                    # 失败/缺失不影响主交付，交付面如实少一件
                    start, end = job_scope(job)
                    extended = (start, (date.fromisoformat(end) + timedelta(days=4)).isoformat())
                    try:
                        multiday_raw, _ = download_csv(extra, cache / job["id"] / task_id, extended)
                    except (ValueError, OverflowError):
                        multiday_raw = None
                    if multiday_raw:
                        result["multiday"] = multiday_raw
            else:
                result.update(status=error)
        write_json(record, result)
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        return {**base, "status": "invalid_response", "error": str(error)}


def numeric(raw):
    if raw is None or not raw.strip():
        return None
    try:
        result = Decimal(raw.strip())
    except InvalidOperation:
        raise ValueError("CSV 含非数值字段") from None
    if not result.is_finite():
        raise ValueError("CSV 含非有限数值")
    return result


def hourly_means(rows, columns, interval_end=False):
    values = {}
    for stamp, row in rows:
        if interval_end:
            hour = (stamp - timedelta(minutes=15)).replace(minute=0) + timedelta(hours=1)
        else:
            hour = stamp.replace(minute=0)
        group = values.setdefault(hour, {name: [] for name in columns})
        for name in columns:
            value = numeric(row[name])
            if value is not None:
                group[name].append(value)
    return {
        hour: {name: sum(series) / len(series) if series else None
               for name, series in group.items()}
        for hour, group in values.items()
    }


def fixed_series(plot, jobs, tables, lookup, province="广东"):
    spec_lookup = province_lookup(lookup, plot.get("province") or province)
    interval_end = (plot.get("clock_convention") or spec_lookup["clock_convention"]) == "interval_end"
    key = plot["key"]
    transform = None
    if plot["kind"] == "metric":
        config = spec_lookup["metrics"][key]
        label, unit, step = config["label"], config["unit"], config["minutes"]
        transform = config.get("transform")
        entries = config["series"]
    elif plot["kind"] == "field":
        field = spec_lookup["fields"][key]
        label, unit, step = field[1:4]
        transform = field[4] if len(field) > 4 else None
        entries = [[key, label]]
    else:
        label, unit, step = "推荐报量策略", "MWh", 60
        tiers = {tier for job_id in plot["job_ids"]
                 for tier in jobs[job_id]["params"].get("tiers", ",".join(TIER_LABELS)).split(",")}
        entries = [[tier, name] for tier, name in TIER_LABELS.items() if tier in tiers]
    if key == "system-load":
        view = plot["view"]
        if view in ("actual", "forecast"):
            label += {"actual": "实际", "forecast": "预测"}[view]
    columns = [entry for entry in entries if len(entry) == 2 or plot["view"] in ("all", entry[2])]
    by_time = {}
    for job_id in plot["job_ids"]:
        if job_id not in tables:
            continue
        fields, rows = tables[job_id]
        if not rows:
            continue
        price_pair = (
            ("da_price", "rt_price")
            if {"da_price", "rt_price"}.issubset(fields)
            else ("da_uniform_price", "rt_uniform_price")
            if {"da_uniform_price", "rt_uniform_price"}.issubset(fields)
            else None
        )
        if transform == "actual_spread" and price_pair is not None:
            da_col, rt_col = price_pair
            by_time.update({
                stamp: {"actual_spread": (row[rt_col] - row[da_col]
                                          if None not in row.values() else None)}
                for stamp, row in hourly_means(rows, [da_col, rt_col], interval_end=interval_end).items()
            })
        elif transform == "hourly_prices":
            required = [entry[0] for entry in columns]
            if not set(required).issubset(fields):
                raise ValueError(f"{job_id} 的 CSV 缺少 {', '.join(set(required) - set(fields))}")
            by_time.update(hourly_means(rows, required, interval_end=interval_end))
        else:
            available = [entry[0] for entry in columns if entry[0] in fields]
            if len(available) != len(columns) and plot["kind"] != "strategy":
                raise ValueError(f"{job_id} 的 CSV 缺少绘图列")
            for stamp, row in rows:
                by_time[stamp] = {name: numeric(row[name]) for name in available}
    if plot["kind"] == "strategy" and any(stamp.minute for stamp in by_time):
        step = 15
    return label, unit, step, columns, by_time


def plot_data(plot, label, unit, step, columns, by_time):
    clock_conv = plot.get("clock_convention", "interval_start")
    interval_end = clock_conv == "interval_end"
    heatmap = plot["key"] == "spread-direction" and len(plot["dates"]) > 1
    mode = "clock" if plot["compare"] or heatmap or len(plot["dates"]) == 1 else "timestamp"
    kind = "heatmap" if heatmap else ("bar" if plot["kind"] == "strategy" else "line")
    dates = plot["dates"]
    plots, styles = [], {}
    window = tuple(_parse_clock_min(item) for item in plot["time_window"]) if plot.get("time_window") else None
    for index, day in enumerate(dates if mode == "clock" else [None]):
        for column, name, *role in columns:
            series = day if heatmap else f"{day} {name}" if day and len(dates) > 1 else name
            points = {}
            for stamp, row in by_time.items():
                op_day = _op_day(stamp, interval_end)
                cmin = _clock_minute(stamp, interval_end)
                if day and op_day != day or window and not window[0] <= cmin <= window[1]:
                    continue
                value = row.get(column)
                if stamp.minute % step:
                    if value is not None:
                        raise ValueError(f"{name} 的时点与 {step} 分钟粒度不符")
                    continue
                if heatmap or column == "spread_predicted":
                    if value is not None and not 0 <= value <= 1:
                        raise ValueError("独立正价差概率须为 0–1")
                x = cmin if mode == "clock" else int(stamp.timestamp()) // 60
                points[x] = float(value) if value is not None else None
            plots.append((series, points))
            if day and len(dates) > 1 and len(columns) <= 2:
                dashed = role == ["forecast"] or (not role and len(columns) == 2 and column == columns[0][0])
                styles[series] = {"color": DATE_COLOURS[index % len(DATE_COLOURS)],
                                  "linestyle": "--" if dashed else "-"}
    missing = [name for name, values in plots if not any(value is not None for value in values.values())]
    slot_range = range(step, 24 * 60 + 1, step) if interval_end else range(0, 24 * 60, step)
    if window:
        slots = sum(window[0] <= minute <= window[1] for minute in slot_range)
    else:
        slots = (24 * 60) // step
    expected = slots if mode == "clock" else slots * len(dates)
    partial = []
    for name, values in plots:
        count = sum(value is not None for value in values.values())
        if 0 < count < expected:
            partial.append(f"{name} {count}/{expected}")
    date_label = dates[0] if len(dates) == 1 else f"{dates[0]} 至 {dates[-1]}"
    spec = {"title": f"{label} · {date_label}", "ylabel": unit, "styles": styles,
            "clock_convention": clock_conv}
    if window:
        spec["time_window"] = plot["time_window"]
    if kind == "heatmap":
        spec["ylabel"] = "交易日"
    if plot["key"] == "spread-direction" and not heatmap:
        spec["reference_line"] = 0.5
    notes = []
    if interval_end:
        notes.append("河北南网运行日 00:15–次日 00:00（24:00）")
    if missing:
        notes.append(f"无有效点 {missing[0]}" + (f" 等 {len(missing)} 项" if len(missing) > 1 else ""))
    if partial and plot["kind"] != "strategy":
        notes.append(f"点数 {partial[0]}" + (f" 等 {len(partial)} 项缺数" if len(partial) > 1 else ""))
    if notes:
        spec["note"] = " · ".join(notes)
    return spec, kind, mode, step, plots


def publish_chart(spec, kind, mode, step, plots, output, font):
    with NamedTemporaryFile(dir=output.parent, prefix=".chart-", suffix=".png", delete=False) as handle:
        temp = Path(handle.name)
    try:
        draw_chart(spec, kind, mode, step, plots, temp, font)
        temp.replace(output)
    finally:
        temp.unlink(missing_ok=True)


def weather_plots(plan, ready):
    weather = plan["weather"]
    label = weather["location"] + "代表点"
    fields, rows = csv_table(Path(ready["csv"]))
    selected = [name for name in weather["variables"] if name in fields]
    data = {stamp: {name: numeric(row[name]) for name in selected} for stamp, row in rows}
    sources = dict.fromkeys(row.get("data_kind") for _, row in rows)
    for variable in selected:
        title, unit = {"temperature_2m": ("气温", "°C"), "precipitation": ("降水量", "mm")}[variable]
        plot = {**weather, "key": variable, "kind": "weather", "clock_convention": "interval_start"}
        spec, kind, mode, step, points = plot_data(plot, label + title, unit, 60, [[variable, title]], data)
        note = "Open-Meteo " + "、".join(kind for kind in sources if kind)
        spec["note"] = " · ".join(filter(None, (note, spec.get("note"))))
        yield (spec, kind, mode, step, points)


def run(args):
    started = perf_counter()
    plan = read_json(args.plan)
    jobs = {job["id"]: job for job in plan["jobs"]}
    cache = args.plan.resolve().parent / "query-results"
    cache.mkdir(exist_ok=True, mode=0o700)
    responses = args.response or []
    if len({item[0] for item in responses}) != len(responses):
        raise ValueError("同一次取件不能为一个查询重复提供响应")
    for key, task_id, _ in responses:
        if key not in jobs or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", task_id):
            raise ValueError("不属于本次计划的查询编号或无效 TaskId")
    download_responses = dict(getattr(args, "download_response", None) or [])
    if not set(download_responses).issubset({item[0] for item in responses}):
        raise ValueError("批量签名响应须关联本次 --response 中的查询编号")
    plan_province = plan.get("province", "广东")
    plan_interval_end = plan.get("clock_convention") == "interval_end"
    with ThreadPoolExecutor(max_workers=4) as pool:
        fetched = list(pool.map(
            lambda item: collect(jobs[item[0]], item[1], Path(item[2]), cache,
                                 interval_end=plan_interval_end, download_path=download_responses.get(item[0])),
            responses,
        ))
    records = {key: read_json(cache / f"{key}.json") for key in jobs if (cache / f"{key}.json").is_file()}
    records.update({record["job_id"]: record for record in fetched})
    pending = [key for key in jobs if records.get(key, {}).get("status") in (None, "pending")]
    refresh = [item for item in records.values() if item["status"] == "refresh_get_task"]
    failures = [item for item in records.values() if item["status"] not in ("ready", "pending", "no_data", "refresh_get_task")]
    weather_path = cache / "weather.json"
    weather_pending = bool(plan["weather"] and not weather_path.is_file())
    result = {"success": not failures, "pending": pending, "refresh": refresh, "failures": failures,
              "weather_pending": weather_pending,
              "no_data": [item["job_id"] for item in records.values() if item["status"] == "no_data"]}
    result["fetch_ms"] = round((perf_counter() - started) * 1000, 1)
    if args.fetch_only or ((refresh or pending or weather_pending) and not args.allow_partial):
        return result
    started = perf_counter()
    output = args.output_dir.resolve()
    ownership = cache / "output-dir"
    same_output = ownership.is_file() and ownership.read_text(encoding="utf-8") == str(output)
    output.mkdir(parents=True, exist_ok=True)
    if not same_output and any(output.iterdir()):
        raise ValueError("请为本次查询选择一个空的输出目录")
    ownership.write_text(str(output), encoding="utf-8")
    lookup = catalog()
    tables, csv_paths, charts = {}, [], []
    for key, record in records.items():
        if record["status"] != "ready":
            continue
        source = Path(record["csv"])
        folder = args.output_dir / key
        folder.mkdir(exist_ok=True)
        target = folder / source.name
        shutil.copyfile(source, target)
        csv_paths.append(str(target.resolve()))
        tables[key] = csv_table(target)
        multiday = record.get("multiday")
        if multiday and Path(multiday).is_file():
            # 多日日前价随件（market 查数）：随主 CSV 落同目录（表头占位=无该日
            # 公共预测，如实交付空表）
            multiday_target = folder / Path(multiday).name
            shutil.copyfile(multiday, multiday_target)
            csv_paths.append(str(multiday_target.resolve()))
    os.environ.setdefault("MPLCONFIGDIR", str(cache / "matplotlib"))
    errors = []
    for index, plot in enumerate(plan["plots"], 1):
        target = args.output_dir / f"market-chart-{index}.png"
        try:
            plot_with_prov = {"province": plan_province, "clock_convention": plan.get("clock_convention", "interval_start"), **plot}
            spec, kind, mode, step, points = plot_data(
                plot_with_prov, *fixed_series(plot_with_prov, jobs, tables, lookup, province=plan_province)
            )
            if not any(any(value is not None for value in series.values()) for _, series in points):
                errors.append({"plot": index, "code": "no_data"})
                continue
            publish_chart(spec, kind, mode, step, points, target, args.font_file)
            charts.append(str(target.resolve()))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
            errors.append({"plot": index, "code": "FONT_UNAVAILABLE" if isinstance(error, FontUnavailable) else "chart_failed",
                           "error": str(error)})
    if plan["weather"]:
        ready = read_json(weather_path) if weather_path.is_file() else {}
        result["weather_missing"] = ready.get("missing", plan["weather"]["dates"])
        if ready.get("csv"):
            target = args.output_dir / "weather.csv"
            shutil.copyfile(ready["csv"], target)
            csv_paths.append(str(target.resolve()))
            for index, (spec, kind, mode, step, points) in enumerate(weather_plots(plan, ready), 1):
                target = args.output_dir / f"weather-chart-{index}.png"
                try:
                    publish_chart(spec, kind, mode, step, points, target, args.font_file)
                    charts.append(str(target.resolve()))
                except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
                    errors.append({"weather_plot": index, "error": str(error)})
    result.update(success=bool(csv_paths or charts) or not failures, files={"csv": csv_paths, "charts": charts},
                  chart_errors=errors, render_ms=round((perf_counter() - started) * 1000, 1))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--response", action="append", nargs=3, metavar=("JOB", "TASK_ID", "GET_TASK_JSON"))
    parser.add_argument("--download-response", action="append", nargs=2,
                        metavar=("JOB", "BATCH_SIGNING_JSON"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--fetch-only", action="store_true")
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--font-file", type=Path)
    started = perf_counter()
    try:
        result = run(parser.parse_args())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, csv.Error) as error:
        result = {"success": False, "error": str(error)}
    result["local_ms"] = round((perf_counter() - started) * 1000, 1)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
