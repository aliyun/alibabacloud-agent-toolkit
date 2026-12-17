#!/usr/bin/env python3
"""Apply explicit hourly edits to a Guangdong forecast result."""

import argparse
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, DecimalException
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from pack_forecast_result import DECISION, DECISION_COLUMNS, TIERS

BEIJING = timezone(timedelta(hours=8))
SPREAD = "spread_probability"
TRADE = "trade_decision"
LOAD = "load_forecast"
STATS = ("positive_count", "negative_count", "total_points", "positive_ratio",
         "longest_positive_run", "longest_negative_run")
QUANTITY = {tier: f"{TRADE}_{tier}" for tier in TIERS}
FACTOR = {tier: f"{QUANTITY[tier]}_adjust_pct" for tier in TIERS}
REQUIRED = {
    SPREAD: {SPREAD, f"{SPREAD}_direction", f"{SPREAD}_status",
             *(f"{SPREAD}_{name}" for name in STATS)},
    TRADE: {f"{TRADE}_status", *QUANTITY.values(), *FACTOR.values()},
    LOAD: {LOAD, f"{LOAD}_status"},
}
SOURCE_ID = ".source.sha256"


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON 字段重复：{key}")
        result[key] = value
    return result


def number(value, label, minimum=0, maximum=None):
    try:
        result = Decimal(str(value))
    except DecimalException:
        raise ValueError(f"{label}须为数字") from None
    if not result.is_finite() or result < minimum or (maximum is not None and result > maximum):
        raise ValueError(f"{label}超出允许范围：{value}")
    return result


def parse_edits(spec):
    if not isinstance(spec, dict) or spec.keys() - {"date", "edits"}:
        raise ValueError("修改单只允许 date 和 edits")
    edits = spec.get("edits")
    if not isinstance(edits, list) or not edits:
        raise ValueError("edits 必须是非空修改列表")
    probabilities, bids = {}, {}
    for edit in edits:
        if not isinstance(edit, dict) or edit.keys() - {"hours", "probability", "direction", "bid"}:
            raise ValueError("每组修改只允许 hours、probability、direction、bid")
        hours = edit.get("hours")
        if (not isinstance(hours, list) or not hours
                or any(type(hour) is not int or not 0 <= hour < 24 for hour in hours)
                or len(set(hours)) != len(hours)):
            raise ValueError("hours 必须是 0–23 内不重复的整数小时")
        if "direction" in edit and "probability" not in edit:
            raise ValueError("手动修改方向时需要给出正价差概率")
        if "probability" not in edit and "bid" not in edit:
            raise ValueError("每组至少指定 probability 或 bid")
        if "probability" in edit:
            probability = number(edit["probability"], "正价差概率", maximum=1)
            direction = int(probability >= Decimal("0.5"))
            if "direction" in edit and (type(edit["direction"]) is not int or edit["direction"] != direction):
                raise ValueError("方向与指定的正价差概率不一致")
            for hour in hours:
                if hour in probabilities:
                    raise ValueError(f"{hour:02d}:00 重复指定概率")
                probabilities[hour] = (str(probability), str(direction))
        if "bid" in edit:
            bid = edit["bid"]
            if not isinstance(bid, dict) or bid.keys() - {"basis", "factor", "tiers"}:
                raise ValueError("bid 只允许 basis、factor、tiers")
            basis = bid.get("basis")
            if basis not in ("p50", "current_quantity"):
                raise ValueError("报量基准须为 p50 或 current_quantity")
            factor = number(bid.get("factor"), "报量倍率")
            tiers = bid.get("tiers", list(TIERS))
            if (not isinstance(tiers, list) or not tiers or any(tier not in TIERS for tier in tiers)
                    or len(set(tiers)) != len(tiers)):
                raise ValueError("tiers 须为不重复的 conservative、normal、aggressive")
            for hour in hours:
                tier_edits = bids.setdefault(hour, {})
                for tier in tiers:
                    if tier in tier_edits:
                        raise ValueError(f"{hour:02d}:00 的 {tier} 档重复指定报量")
                    tier_edits[tier] = (basis, factor)
    return probabilities, bids


def member_text(archive, name):
    members = [item for item in archive.infolist() if item.filename == name]
    if len(members) != 1:
        raise ValueError(f"结果包缺少文件或有重名文件：{name}")
    if members[0].file_size > 256 * 1024:
        raise ValueError(f"结果包文件超出逐小时表大小：{name}")
    return archive.read(members[0]).decode("utf-8-sig")


def read_table(text, kind, day, legacy=True):
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = reader.fieldnames or []
    if legacy:
        required = REQUIRED[kind] | {"time", "runTime"}
    else:
        required = set(DECISION_COLUMNS) if kind == DECISION else {"runTime", LOAD}
    if len(header) != len(set(header)) or not required.issubset(header):
        raise ValueError(f"{kind} 表头缺列或重复")
    start = datetime.combine(day, datetime.min.time(), tzinfo=BEIJING)
    times = {f"{day} {hour:02d}:00:00": hour for hour in range(24)}
    rows = {}
    for row in reader:
        hour = times.get(row["runTime"])
        if None in row or None in row.values() or hour is None or hour in rows:
            raise ValueError(f"{kind} 有重复时段、无效时点或行列不齐：{row.get('runTime')}")
        if "time" in row and row["time"] != str(int(start.timestamp()) + hour * 3600):
            raise ValueError(f"{kind} 的 time 与北京时间 runTime 不一致：{row['runTime']}")
        rows[hour] = row
    missing = sorted(set(range(24)) - rows.keys())
    if missing:
        times_missing = "、".join(f"{hour:02d}:00" for hour in missing)
        raise ValueError(f"{kind} 缺少时段：{times_missing}")
    return header, rows


def update_stats(rows):
    labels = [number(rows[hour][f"{SPREAD}_direction"], f"{hour:02d}:00 方向标签", maximum=1)
              for hour in range(24)]
    if any(value not in (0, 1) for value in labels):
        raise ValueError("方向标签须为 0 或 1")
    positive = int(sum(labels))
    longest = {0: 0, 1: 0}
    last, run = None, 0
    for label in labels:
        run = run + 1 if label == last else 1
        longest[label] = max(longest[label], run)
        last = label
    values = (positive, 24 - positive, 24, round(Decimal(positive) / 24, 4),
              longest[1], longest[0])
    columns = {f"{SPREAD}_{key}": str(value) for key, value in zip(STATS, values)}
    for row in rows.values():
        row.update(columns)


def apply_edits(spread_rows, trade_rows, load_rows, probabilities, bids):
    changes = []
    for hour in sorted(probabilities.keys() | bids.keys()):
        clock = f"{hour:02d}:00"
        change = {"hour": clock}
        if hour in probabilities:
            row = spread_rows[hour]
            if row.get(f"{SPREAD}_status", "ready") != "ready":
                raise ValueError(f"{clock} 的正价差概率尚未就绪")
            before = row[SPREAD]
            number(before, f"{clock} 原正价差概率", maximum=1)
            row[SPREAD], row[f"{SPREAD}_direction"] = probabilities[hour]
            change["probability"] = {"before": before, "after": row[SPREAD],
                                     "direction": row[f"{SPREAD}_direction"]}
        if hour in bids:
            row = trade_rows[hour]
            load = load_rows[hour]
            if row.get(f"{TRADE}_status", "ready") != "ready" or load.get(f"{LOAD}_status", "ready") != "ready":
                raise ValueError(f"{clock} 的三档报量或负荷预测尚未就绪")
            p50 = number(load[LOAD], f"{clock} 负荷预测")
            if p50 == 0:
                raise ValueError(f"{clock} 的负荷预测须大于 0")
            changes_by_tier = {}
            for tier, (basis, factor) in bids[hour].items():
                quantity_col, factor_col = QUANTITY[tier], FACTOR[tier]
                old_quantity, old_factor = row[quantity_col], row[factor_col]
                quantity = number(old_quantity, f"{clock} {tier} 原报量")
                ratio = number(old_factor, f"{clock} {tier} 原倍率")
                expected_quantity = p50 * ratio
                if abs(expected_quantity - quantity) > max(Decimal("1e-5"), expected_quantity * Decimal("1e-5")):
                    raise ValueError(f"{clock} {tier} 档的原报量、倍率和负荷预测不一致")
                if basis == "p50":
                    new_quantity, new_factor = p50 * factor, factor
                else:
                    new_quantity = quantity * factor
                    new_factor = new_quantity / p50
                row[quantity_col], row[factor_col] = str(new_quantity), str(new_factor)
                changes_by_tier[tier] = {"basis": basis,
                                         "quantity_before": old_quantity, "quantity_after": row[quantity_col],
                                         "factor_before": old_factor, "factor_after": row[factor_col]}
            change["bids"] = changes_by_tier
        changes.append(change)
    if probabilities and f"{SPREAD}_positive_count" in spread_rows[0]:
        update_stats(spread_rows)
    return changes


def write_results(destination, tables, digest):
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"输出目录已存在，请选新目录：{destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".manual-", dir=destination.parent) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        for name, (header, rows) in tables.items():
            with (stage / name).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, header, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows[hour] for hour in range(24))
        (stage / SOURCE_ID).write_text(digest + "\n", encoding="ascii")
        stage.rename(destination)


def result_date(manifest_text, spec):
    manifest = json.loads(manifest_text, object_pairs_hook=unique_object)
    raw_date = manifest.get("date") if isinstance(manifest, dict) else None
    if not isinstance(raw_date, str):
        raise ValueError("结果的 manifest.json 缺少交易日期")
    return checked_date(raw_date, spec)


def checked_date(raw_date, spec):
    try:
        day = date.fromisoformat(raw_date)
    except ValueError:
        raise ValueError("结果交易日期须为 YYYY-MM-DD") from None
    if day.isoformat() != raw_date or ("date" in spec and spec["date"] != raw_date):
        raise ValueError(f"修改单日期与结果交易日不一致：{raw_date}")
    return day


def load_original(args, spec, need_load):
    if args.input_dir:
        decisions = sorted(args.input_dir.glob(f"{DECISION}_*.csv"))
        if decisions:
            if len(decisions) != 1:
                raise ValueError("结果目录应只包含一个交易日的预测与报量合并表")
            decision, = decisions
            day = checked_date(decision.stem[len(DECISION) + 1:], spec)
            load = args.input_dir / f"{LOAD}_{day}.csv"
            raw = decision.read_bytes()
            originals = {DECISION: raw.decode("utf-8-sig")}
            source = hashlib.sha256(hashlib.sha256(raw).digest())
            if need_load or load.is_file():
                raw = load.read_bytes()
                source.update(hashlib.sha256(raw).digest())
                originals[LOAD] = raw.decode("utf-8-sig")
            return day, originals, source.hexdigest()
        manifest = (args.input_dir / "manifest.json").read_bytes()
        day = result_date(manifest.decode("utf-8-sig"), spec)
        source = hashlib.sha256(hashlib.sha256(manifest).digest())
        originals = {}
        for kind in (SPREAD, TRADE, LOAD):
            path = args.input_dir / f"{kind}_{day}.csv"
            if kind == LOAD and not need_load and not path.is_file():
                continue
            raw = path.read_bytes()
            originals[kind] = raw.decode("utf-8-sig")
            source.update(hashlib.sha256(raw).digest())
        return day, originals, source.hexdigest()

    with args.input_zip.open("rb") as stream, ZipFile(stream) as archive:
        day = result_date(member_text(archive, "manifest.json"), spec)
        kinds = (SPREAD, TRADE, LOAD) if need_load else (SPREAD, TRADE)
        originals = {kind: member_text(archive, f"{kind}_{day}.csv") for kind in kinds}
        # Preserve the source fingerprint for hand edits already made from a ZIP.
        source = hashlib.sha256()
        stream.seek(0)
        for chunk in iter(lambda: stream.read(64 * 1024), b""):
            source.update(chunk)
        return day, originals, source.hexdigest()


def run(args):
    spec = json.loads(args.spec.read_text(encoding="utf-8-sig"), parse_float=Decimal,
                      object_pairs_hook=unique_object)
    probabilities, bids = parse_edits(spec)
    day, originals, digest = load_original(args, spec, bool(bids))
    if args.base_dir and (args.base_dir / SOURCE_ID).read_text(encoding="ascii").strip() != digest:
        raise ValueError("上一版手调表与本次指定的原结果不匹配")
    legacy = DECISION not in originals
    kinds = (SPREAD, TRADE) if legacy else (DECISION,)
    tables = {}
    for kind in kinds:
        text = originals[kind]
        if args.base_dir:
            text = (args.base_dir / f"{kind}_{day}_manual.csv").read_text(encoding="utf-8-sig")
        tables[kind] = read_table(text, kind, day, legacy=legacy)
    load_rows = read_table(originals[LOAD], LOAD, day, legacy=legacy)[1] if bids else {}
    spread_rows = tables[SPREAD if legacy else DECISION][1]
    trade_rows = tables[TRADE if legacy else DECISION][1]
    changes = apply_edits(spread_rows, trade_rows, load_rows, probabilities, bids)
    names = {kind: f"{kind}_{day}_manual.csv" for kind in tables}
    destination = args.output_dir.absolute()
    write_results(destination, {names[kind]: table for kind, table in tables.items()}, digest)
    return {"success": True, "date": day.isoformat(),
            "files": {kind: str(destination / name) for kind, name in names.items()},
            "changes": changes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--input-dir", type=Path, help="主链交付的原始结果目录")
    inputs.add_argument("--input-zip", type=Path, help="历史预测结果 ZIP")
    parser.add_argument("--spec", type=Path, required=True, help="JSON 修改单")
    parser.add_argument("--output-dir", type=Path, required=True, help="本版手调表的新目录")
    parser.add_argument("--base-dir", type=Path, help="上一版手调表所在目录")
    try:
        result = run(parser.parse_args())
    except (OSError, ValueError, BadZipFile, DecimalException, csv.Error, RuntimeError) as exc:
        print(json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
