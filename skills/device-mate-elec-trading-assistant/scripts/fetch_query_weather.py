#!/usr/bin/env python3
"""Collect hourly weather on the host while the market tasks are running."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date, datetime, timedelta
from http.client import HTTPException
import json
import math
from pathlib import Path
import sys
from time import perf_counter
from urllib.parse import urlencode

from plan_market_query import BEIJING, catalog, date_ranges


sys.path.insert(0, str(Path(__file__).resolve().parent))
from weather_context import FORECAST, fetch


ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
FIELDS = ("temperature_2m", "precipitation", "weather_code")


def fetch_range(first, last, kind, location, coordinates):
    lat, lon = coordinates
    host = ARCHIVE if kind == "历史再分析" else FORECAST
    params = {"latitude": lat, "longitude": lon, "timezone": "Asia/Shanghai",
              "temperature_unit": "celsius", "precipitation_unit": "mm",
              "hourly": ",".join(FIELDS), "start_date": first.isoformat(), "end_date": last.isoformat()}
    raw = fetch(host + "?" + urlencode(params), 1)
    if raw.get("utc_offset_seconds") != 28800:
        raise ValueError("天气时区不是北京时间")
    units = raw.get("hourly_units") or {}
    if units.get("temperature_2m") != "°C" or units.get("precipitation") != "mm":
        raise ValueError("天气温度或降水的单位与请求不符")
    hourly = raw["hourly"]
    expected = [(datetime.combine(first, datetime.min.time()) + timedelta(hours=i)).isoformat(timespec="minutes")
                for i in range(((last - first).days + 1) * 24)]
    if hourly["time"] != expected or any(len(hourly[key]) != len(expected) for key in FIELDS):
        raise ValueError("天气返回的时点不完整")
    rows = []
    for stamp, *values in zip(hourly["time"], *(hourly[key] for key in FIELDS)):
        if any(value is not None and (isinstance(value, bool) or not isinstance(value, (float, int))
                                      or not math.isfinite(value)) for value in values):
            raise ValueError("天气数据有无效数值")
        rows.append([stamp, *values, location, kind, "Open-Meteo"])
    return rows


def collect(first, last, kind, location, coordinates):
    try:
        return fetch_range(first, last, kind, location, coordinates)
    except (HTTPException, OSError, ValueError, TypeError, KeyError, AttributeError):
        return []


def run(plan_path):
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    weather = plan.get("weather")
    if not weather:
        return {"success": True, "status": "skipped"}
    cache = plan_path.resolve().parent / "query-results"
    cache.mkdir(exist_ok=True, mode=0o700)
    location = weather["location"]
    coordinates = catalog()["weather_locations"][location]
    days = [date.fromisoformat(value) for value in weather["dates"]]
    boundary = datetime.now(BEIJING).date() - timedelta(days=5)
    groups = [
        (first, last, kind, location, coordinates)
        for selected, kind in (([day for day in days if day < boundary], "历史再分析"),
                               ([day for day in days if day >= boundary], "预报接口"))
        for first, last in date_ranges(selected)
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(lambda args: collect(*args), groups))
    rows = sorted(row for batch in batches for row in batch)
    data_days = {row[0][:10] for row in rows
                 if any(row[1 + FIELDS.index(field)] is not None for field in weather["variables"])}
    missing = sorted(set(weather["dates"]) - data_days)
    result = {"success": bool(rows), "missing": missing, "status": "partial" if missing else "complete"}
    if rows:
        path = cache / "weather.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["ts", *FIELDS, "location", "data_kind", "source"])
            writer.writerows(rows)
        result["csv"] = str(path)
    else:
        result["status"] = "unavailable"
    (cache / "weather.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    started = perf_counter()
    try:
        result = run(parser.parse_args().plan)
    except (OSError, TypeError, ValueError, KeyError, OverflowError) as error:
        result = {"success": False, "error": str(error)}
    result["weather_ms"] = round((perf_counter() - started) * 1000, 1)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
