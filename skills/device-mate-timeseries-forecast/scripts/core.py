"""Local input and response validation for Lingjiang2.0 forecasting."""

from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


MAX_CONTEXT_LENGTH = 15360
ALLOWED_QUANTILES = {round(i / 10, 1) for i in range(1, 10)}
def _issue(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"code": code, "message": message, **details}


def _parse_timestamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("时间戳必须是字符串")
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    return datetime.fromisoformat(normalized)


def _parse_frequency(value: str) -> timedelta:
    match = re.fullmatch(r"\s*(\d+)?\s*(min|m|h|d|w)\s*", value, flags=re.IGNORECASE)
    if not match:
        raise ValueError("频率仅支持分钟、小时、天或周，例如 15min、1h、1D、1W")
    count = int(match.group(1) or "1")
    unit = match.group(2).lower()
    if count <= 0:
        raise ValueError("频率必须大于 0")
    if unit in {"min", "m"}:
        return timedelta(minutes=count)
    if unit == "h":
        return timedelta(hours=count)
    if unit == "d":
        return timedelta(days=count)
    return timedelta(weeks=count)


def _format_frequency(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    if seconds % 604800 == 0:
        return f"{seconds // 604800}W"
    if seconds % 86400 == 0:
        return f"{seconds // 86400}D"
    if seconds % 3600 == 0:
        return f"{seconds // 3600}h"
    if seconds % 60 == 0:
        return f"{seconds // 60}min"
    raise ValueError("采样间隔不能表示为整分钟")


def _read_csv(path_value: str) -> tuple[list[str], list[dict[str, str]]]:
    path = Path(path_value).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"文件不存在：{path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"CSV 缺少表头：{path}")
        rows = [dict(row) for row in reader]
    if not rows:
        raise ValueError(f"CSV 没有数据行：{path}")
    return list(reader.fieldnames), rows


def _group_rows(rows: list[dict[str, str]], id_column: str | None) -> dict[str, list[dict[str, str]]]:
    if not id_column:
        return {"series-1": rows}
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for index, row in enumerate(rows, start=2):
        key = (row.get(id_column) or "").strip()
        if not key:
            raise ValueError(f"{id_column} 在第 {index} 行为空")
        grouped[key].append(row)
    return dict(grouped)


def _numeric_column(rows: list[dict[str, str]], column: str, series_id: str) -> list[float]:
    values: list[float] = []
    for index, row in enumerate(rows, start=2):
        raw = row.get(column)
        try:
            value = float(raw) if raw is not None and raw.strip() else math.nan
        except (TypeError, ValueError):
            value = math.nan
        if not math.isfinite(value):
            raise ValueError(f"序列 {series_id} 的 {column} 在数据行 {index} 不是有限数")
        values.append(value)
    return values


def _timestamp_diagnostics(
    rows: list[dict[str, str]],
    time_column: str,
    series_id: str,
    expected_delta: timedelta | None,
) -> tuple[list[str], list[datetime], timedelta | None, list[dict[str, Any]]]:
    raw_values = [(row.get(time_column) or "").strip() for row in rows]
    issues: list[dict[str, Any]] = []
    parsed: list[datetime] = []
    for index, raw in enumerate(raw_values, start=2):
        try:
            parsed.append(_parse_timestamp(raw))
        except (TypeError, ValueError):
            issues.append(
                _issue(
                    "INVALID_TIMESTAMP",
                    f"序列 {series_id} 的时间戳无法解析",
                    row=index,
                    value=raw,
                )
            )
            return raw_values, parsed, expected_delta, issues

    deltas = [right - left for left, right in zip(parsed, parsed[1:])]
    if any(delta <= timedelta(0) for delta in deltas):
        duplicate_values = sorted({raw_values[i] for i, delta in enumerate(deltas) if delta == timedelta(0)})
        issues.append(
            _issue(
                "DUPLICATE_OR_UNSORTED_TIMESTAMPS",
                f"序列 {series_id} 存在重复或非递增时间戳，修复会改变输入语义",
                duplicates=duplicate_values[:20],
            )
        )
        return raw_values, parsed, expected_delta, issues

    inferred = expected_delta
    if inferred is None and deltas:
        if len(set(deltas)) == 1:
            inferred = deltas[0]
        else:
            issues.append(
                _issue(
                    "IRREGULAR_INTERVAL",
                    f"序列 {series_id} 的采样间隔不规则，不能自动插值",
                )
            )
            return raw_values, parsed, inferred, issues

    if inferred is not None:
        gaps = []
        for left, right in zip(parsed, parsed[1:]):
            if right - left != inferred:
                gaps.append(
                    {
                        "after": left.isoformat(sep=" "),
                        "before": right.isoformat(sep=" "),
                        "actual_seconds": int((right - left).total_seconds()),
                        "expected_seconds": int(inferred.total_seconds()),
                    }
                )
        if gaps:
            issues.append(
                _issue(
                    "TIME_GAP",
                    f"序列 {series_id} 存在 {len(gaps)} 处时间缺口；禁止静默补齐",
                    gaps=gaps[:20],
                )
            )
    return raw_values, parsed, inferred, issues


def _blocked(reason_code: str, message: str, issues: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "status": "BLOCKED",
        "reason_code": reason_code,
        "message": message,
        "issues": issues or [],
        "network_call_made": False,
    }


def _needs_confirmation(
    reason_code: str,
    message: str,
    issues: list[dict[str, Any]],
    alternatives: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "status": "NEEDS_CONFIRMATION",
        "reason_code": reason_code,
        "message": message,
        "issues": issues,
        "alternatives": alternatives or [],
        "network_call_made": False,
    }


def build_forecast_plan(
    history_path: str,
    time_column: str,
    targets: list[str],
    horizon: int,
    *,
    id_column: str | None = None,
    future_path: str | None = None,
    past_covariates: list[str] | None = None,
    future_covariates: list[str] | None = None,
    freq: str | None = None,
    context_length: int | None = None,
    quantiles: list[float] | None = None,
) -> dict[str, Any]:
    """Build an EAS request only when all deterministic gates pass."""

    targets = list(dict.fromkeys(targets or []))
    past_covariates = list(dict.fromkeys(past_covariates or []))
    future_covariates = list(dict.fromkeys(future_covariates or []))
    quantiles = list(dict.fromkeys(quantiles or []))

    if not targets:
        return _blocked("TARGET_REQUIRED", "至少需要一个目标列")
    if horizon <= 0:
        return _blocked("INVALID_HORIZON", "horizon 必须大于 0")
    if context_length is not None and not 1 <= context_length <= MAX_CONTEXT_LENGTH:
        return _blocked(
            "INVALID_CONTEXT_LENGTH",
            f"context_length 必须在 1 到 {MAX_CONTEXT_LENGTH} 之间",
        )
    invalid_quantiles = [q for q in quantiles if round(float(q), 1) not in ALLOWED_QUANTILES]
    if invalid_quantiles:
        return _blocked(
            "INVALID_QUANTILES",
            "分位数仅支持 0.1 到 0.9，步长 0.1",
            [_issue("INVALID_QUANTILE", "不支持的分位数", values=invalid_quantiles)],
        )

    overlap = sorted(set(targets) & (set(past_covariates) | set(future_covariates)))
    if overlap:
        return _blocked(
            "COLUMN_ROLE_CONFLICT",
            "目标列不能同时声明为协变量",
            [_issue("COLUMN_ROLE_CONFLICT", "列角色冲突", columns=overlap)],
        )

    if len(targets) > 1 and (past_covariates or future_covariates):
        return _needs_confirmation(
            "UNSUPPORTED_MULTI_TARGET_WITH_COVARIATES",
            "当前 EAS v1 不支持多目标与协变量组合，必须由用户选择替代方案",
            [
                _issue(
                    "CAPABILITY_MISMATCH",
                    "多目标 + 协变量不能构造成有效请求",
                    targets=targets,
                    past_covariates=past_covariates,
                    future_covariates=future_covariates,
                )
            ],
            [
                {
                    "plan_id": "split-single-target",
                    "description": "按目标拆成多个单目标协变量请求，保留协变量",
                },
                {
                    "plan_id": "mimo-without-covariates",
                    "description": "保留多目标 MIMO，但明确移除全部协变量",
                },
            ],
        )

    try:
        history_header, history_rows = _read_csv(history_path)
    except ValueError as exc:
        return _blocked("INVALID_HISTORY_FILE", str(exc))

    required_history = [time_column, *targets, *past_covariates, *future_covariates]
    if id_column:
        required_history.append(id_column)
    missing_history = sorted(set(required_history) - set(history_header))
    if missing_history:
        return _blocked(
            "MISSING_HISTORY_COLUMNS",
            "历史文件缺少必需列",
            [_issue("MISSING_COLUMNS", "历史文件缺少列", columns=missing_history)],
        )

    try:
        groups = _group_rows(history_rows, id_column)
    except ValueError as exc:
        return _blocked("INVALID_SERIES_ID", str(exc))

    try:
        expected_delta = _parse_frequency(freq) if freq else None
    except ValueError as exc:
        return _blocked("INVALID_FREQUENCY", str(exc))

    data_quality_issues: list[dict[str, Any]] = []
    parsed_history: dict[str, dict[str, Any]] = {}
    inferred_deltas: list[timedelta] = []
    required_numeric = list(dict.fromkeys([*targets, *past_covariates, *future_covariates]))

    for series_id, rows in groups.items():
        raw_ts, parsed_ts, inferred, timestamp_issues = _timestamp_diagnostics(
            rows,
            time_column,
            series_id,
            expected_delta,
        )
        data_quality_issues.extend(timestamp_issues)
        if inferred is not None:
            inferred_deltas.append(inferred)

        history: dict[str, Any] = {"ts": raw_ts}
        for column in required_numeric:
            try:
                history[column] = _numeric_column(rows, column, series_id)
            except ValueError as exc:
                data_quality_issues.append(
                    _issue(
                        "NON_FINITE_OR_MISSING_VALUE",
                        str(exc),
                        series_id=series_id,
                        column=column,
                    )
                )

        length = len(rows)
        effective_context = context_length or length
        if effective_context > MAX_CONTEXT_LENGTH:
            data_quality_issues.append(
                _issue(
                    "CONTEXT_TRUNCATION_REQUIRES_CONFIRMATION",
                    f"序列 {series_id} 有 {length} 行，超过最大上下文；需显式选择 context_length",
                    max_context_length=MAX_CONTEXT_LENGTH,
                )
            )
        elif effective_context > length:
            data_quality_issues.append(
                _issue(
                    "CONTEXT_EXCEEDS_HISTORY",
                    f"序列 {series_id} 的 context_length 超过实际历史长度",
                    context_length=effective_context,
                    history_length=length,
                )
            )
        elif effective_context < length:
            history = {key: values[-effective_context:] for key, values in history.items()}

        parsed_history[series_id] = {
            "history": history,
            "last_timestamp": parsed_ts[-1] if parsed_ts else None,
            "history_length": length,
        }

    if data_quality_issues:
        hard_codes = {"NON_FINITE_OR_MISSING_VALUE", "CONTEXT_EXCEEDS_HISTORY"}
        if any(item["code"] in hard_codes for item in data_quality_issues):
            return _blocked(
                "DATA_VALIDATION_FAILED",
                "历史数据不满足 EAS 输入契约",
                data_quality_issues,
            )
        return _needs_confirmation(
            "SEMANTIC_DATA_REPAIR_REQUIRED",
            "检测到重复、缺口或上下文裁剪；工具不会静默插值、删零值或改写时间轴",
            data_quality_issues,
        )

    if expected_delta is None:
        if not inferred_deltas or len(set(inferred_deltas)) != 1:
            return _blocked("FREQUENCY_NOT_DETERMINED", "无法从全部序列一致地推断采样频率")
        expected_delta = inferred_deltas[0]
        try:
            freq = _format_frequency(expected_delta)
        except ValueError as exc:
            return _blocked("INVALID_FREQUENCY", str(exc))

    last_timestamps = {item["last_timestamp"] for item in parsed_history.values()}
    if len(last_timestamps) != 1:
        return _blocked(
            "HISTORY_END_MISMATCH",
            "批量序列历史终点不同，无法共享同一个未来时间轴；请拆分请求",
        )

    future_by_id: dict[str, dict[str, Any]] = {}
    if future_covariates:
        if not future_path:
            return _blocked("FUTURE_FILE_REQUIRED", "声明未来协变量时必须提供 future_path")
        try:
            future_header, future_rows = _read_csv(future_path)
        except ValueError as exc:
            return _blocked("INVALID_FUTURE_FILE", str(exc))

        required_future = [time_column, *future_covariates]
        if id_column:
            required_future.append(id_column)
        missing_future = sorted(set(required_future) - set(future_header))
        if missing_future:
            return _blocked(
                "MISSING_FUTURE_COLUMNS",
                "未来协变量文件缺少必需列",
                [_issue("MISSING_COLUMNS", "未来文件缺少列", columns=missing_future)],
            )
        leaked_targets = sorted(set(targets) & set(future_header))
        if leaked_targets:
            return _blocked(
                "FUTURE_TARGET_LEAKAGE",
                "未来协变量文件包含目标真实值列，禁止发送到预测服务",
                [_issue("LEAKED_TARGET_COLUMNS", "未来文件包含目标列", columns=leaked_targets)],
            )

        try:
            future_groups = _group_rows(future_rows, id_column)
        except ValueError as exc:
            return _blocked("INVALID_SERIES_ID", str(exc))
        if set(future_groups) != set(groups):
            return _blocked(
                "FUTURE_SERIES_MISMATCH",
                "历史与未来协变量的对象集合不一致",
                [
                    _issue(
                        "SERIES_SET_MISMATCH",
                        "对象集合不一致",
                        history_ids=sorted(groups),
                        future_ids=sorted(future_groups),
                    )
                ],
            )

        future_issues: list[dict[str, Any]] = []
        for series_id, rows in future_groups.items():
            if len(rows) != horizon:
                last_history = parsed_history[series_id]["last_timestamp"]
                expected_times = [last_history + expected_delta * step for step in range(1, horizon + 1)]
                actual_values = {(row.get(time_column) or "").strip() for row in rows}
                missing_times = [
                    point.isoformat(sep=" ")
                    for point in expected_times
                    if point.isoformat(sep=" ") not in actual_values
                ]
                future_issues.append(
                    _issue(
                        "FUTURE_LENGTH_MISMATCH",
                        f"序列 {series_id} 的未来协变量长度必须等于 horizon",
                        expected=horizon,
                        actual=len(rows),
                        missing_timestamps=missing_times[:20],
                    )
                )
                continue

            raw_ts, parsed_ts, _, timestamp_issues = _timestamp_diagnostics(
                rows,
                time_column,
                series_id,
                expected_delta,
            )
            future_issues.extend(timestamp_issues)
            expected_start = parsed_history[series_id]["last_timestamp"] + expected_delta
            if parsed_ts and parsed_ts[0] != expected_start:
                future_issues.append(
                    _issue(
                        "FUTURE_START_MISMATCH",
                        f"序列 {series_id} 的未来时间没有紧接历史终点",
                        expected=expected_start.isoformat(sep=" "),
                        actual=parsed_ts[0].isoformat(sep=" "),
                    )
                )
            future: dict[str, Any] = {"ts": raw_ts}
            for column in future_covariates:
                try:
                    future[column] = _numeric_column(rows, column, series_id)
                except ValueError as exc:
                    future_issues.append(
                        _issue(
                            "NON_FINITE_OR_MISSING_VALUE",
                            str(exc),
                            series_id=series_id,
                            column=column,
                        )
                    )
            future_by_id[series_id] = future

        if future_issues:
            return _blocked(
                "FUTURE_VALIDATION_FAILED",
                "未来协变量未覆盖完整预测区间，修复前禁止调用 EAS",
                future_issues,
            )
    elif future_path:
        return _blocked(
            "UNDECLARED_FUTURE_DATA",
            "提供了 future_path，但没有声明 future_covariates",
        )

    mode = (
        "future_covariates"
        if future_covariates
        else "past_covariates"
        if past_covariates
        else "mimo"
        if len(targets) > 1
        else "siso"
    )
    series = []
    for series_id, item in parsed_history.items():
        entry: dict[str, Any] = {"ts_id": series_id, "history": item["history"]}
        if future_covariates:
            entry["future"] = future_by_id[series_id]
        series.append(entry)

    request: dict[str, Any] = {
        "targets": targets,
        "horizon": horizon,
        "past_covariates": past_covariates,
        "future_covariates": future_covariates,
        "freq": freq,
        "series": series,
    }
    if context_length is not None:
        request["context_length"] = context_length
    if quantiles:
        request["quantiles"] = [round(float(value), 1) for value in quantiles]

    return {
        "status": "READY",
        "mode": mode,
        "request": request,
        "request_summary": {
            "mode": mode,
            "targets": targets,
            "past_covariates": past_covariates,
            "future_covariates": future_covariates,
            "horizon": horizon,
            "freq": freq,
            "quantiles": request.get("quantiles", []),
            "series_count": len(series),
            "series": [
                {
                    "ts_id": entry["ts_id"],
                    "history_length": len(entry["history"][targets[0]]),
                    "future_length": len(entry.get("future", {}).get("ts", [])),
                }
                for entry in series
            ],
        },
        "network_call_made": False,
    }


def validate_response(response: dict[str, Any], plan: dict[str, Any]) -> list[dict[str, Any]]:
    request = plan["request"]
    issues: list[dict[str, Any]] = []
    if response.get("mode") != plan["mode"]:
        issues.append(
            _issue(
                "MODE_MISMATCH",
                "响应模式与请求推导模式不一致",
                expected=plan["mode"],
                actual=response.get("mode"),
            )
        )

    predictions = response.get("predictions")
    if not isinstance(predictions, list):
        return issues + [_issue("PREDICTIONS_MISSING", "响应缺少 predictions 数组")]
    expected_ids = [entry["ts_id"] for entry in request["series"]]
    actual_ids = [entry.get("ts_id") for entry in predictions if isinstance(entry, dict)]
    if len(predictions) != len(expected_ids) or set(actual_ids) != set(expected_ids):
        issues.append(
            _issue(
                "SERIES_MISMATCH",
                "响应序列数量或 ts_id 与请求不一致",
                expected=expected_ids,
                actual=actual_ids,
            )
        )

    by_id = {entry.get("ts_id"): entry for entry in predictions if isinstance(entry, dict)}
    horizon = request["horizon"]
    quantiles = request.get("quantiles", [])
    for series_id in expected_ids:
        prediction = by_id.get(series_id)
        if not isinstance(prediction, dict):
            continue
        points = prediction.get("point")
        if not isinstance(points, dict):
            issues.append(_issue("POINT_MISSING", "响应缺少点预测", ts_id=series_id))
            continue
        for target in request["targets"]:
            values = points.get(target)
            if not isinstance(values, list) or len(values) != horizon:
                issues.append(
                    _issue(
                        "POINT_LENGTH_MISMATCH",
                        "点预测长度与 horizon 不一致",
                        ts_id=series_id,
                        target=target,
                        expected=horizon,
                        actual=len(values) if isinstance(values, list) else None,
                    )
                )
                continue
            if any(not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) for value in values):
                issues.append(
                    _issue(
                        "NON_FINITE_PREDICTION",
                        "点预测包含非数值、NaN 或 Inf",
                        ts_id=series_id,
                        target=target,
                    )
                )

            if quantiles:
                target_quantiles = prediction.get("quantiles", {}).get(target, {})
                ordered_values: list[list[float]] = []
                for quantile in quantiles:
                    q_values = target_quantiles.get(str(quantile))
                    if not isinstance(q_values, list) or len(q_values) != horizon:
                        issues.append(
                            _issue(
                                "QUANTILE_LENGTH_MISMATCH",
                                "分位数长度与 horizon 不一致",
                                ts_id=series_id,
                                target=target,
                                quantile=quantile,
                            )
                        )
                        ordered_values = []
                        break
                    if any(
                        not isinstance(value, (int, float))
                        or isinstance(value, bool)
                        or not math.isfinite(value)
                        for value in q_values
                    ):
                        issues.append(
                            _issue(
                                "NON_FINITE_QUANTILE",
                                "分位数包含非数值、NaN 或 Inf",
                                ts_id=series_id,
                                target=target,
                                quantile=quantile,
                            )
                        )
                    ordered_values.append(q_values)
                if ordered_values:
                    for step in range(horizon):
                        if any(
                            ordered_values[index][step] > ordered_values[index + 1][step]
                            for index in range(len(ordered_values) - 1)
                        ):
                            issues.append(
                                _issue(
                                    "CROSSED_QUANTILES",
                                    "分位数区间发生交叉",
                                    ts_id=series_id,
                                    target=target,
                                    step=step,
                                )
                            )
                            break

    future_timestamps = response.get("future_timestamps")
    if request.get("freq"):
        if not isinstance(future_timestamps, list) or len(future_timestamps) != horizon:
            issues.append(
                _issue(
                    "FUTURE_TIMESTAMP_LENGTH_MISMATCH",
                    "未来时间戳数量与 horizon 不一致",
                    expected=horizon,
                    actual=len(future_timestamps) if isinstance(future_timestamps, list) else None,
                )
            )
        elif request["series"]:
            try:
                delta = _parse_frequency(request["freq"])
                last_history = _parse_timestamp(request["series"][0]["history"]["ts"][-1])
                first_future = _parse_timestamp(future_timestamps[0])
                if first_future != last_history + delta:
                    issues.append(
                        _issue(
                            "FUTURE_TIMESTAMP_START_MISMATCH",
                            "响应未来时间戳未从历史终点的下一个采样点开始",
                        )
                    )
                for index, timestamp in enumerate(future_timestamps):
                    if _parse_timestamp(timestamp) != last_history + (index + 1) * delta:
                        issues.append(
                            _issue(
                                "FUTURE_TIMESTAMP_GRID_MISMATCH",
                                "响应未来时间戳未逐点匹配完整预测时间网格",
                                step=index + 1,
                            )
                        )
                        break
            except (TypeError, ValueError):
                issues.append(_issue("INVALID_RESPONSE_TIMESTAMPS", "响应未来时间戳无法解析"))
    return issues
