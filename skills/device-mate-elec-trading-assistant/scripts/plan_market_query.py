#!/usr/bin/env python3
"""Resolve common Guangdong/Hebei market questions into a local execution plan."""

import argparse
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
import re
from time import perf_counter
import unicodedata
from uuid import uuid4


BEIJING = timezone(timedelta(hours=8))
MARKET = "PRICE_MARKET_QUERY_GD"
HE_MARKET = "PRICE_MARKET_QUERY_HE"
STRATEGY = "PRICE_STRATEGY_QUERY_GD"
HEBEI_HINT = re.compile(r"河北南网|河北省|河北|石家庄|保定|沧州|衡水|邢台|邯郸|定州|辛集")
CATALOG = Path(__file__).resolve().parents[1] / "resources" / "query_intents.json"
WEEKDAY = dict(zip("一二三四五六日天", (0, 1, 2, 3, 4, 5, 6, 6)))
RELATIVE = {"前天": -2, "昨天": -1, "昨日": -1, "今天": 0, "今日": 0,
            "明天": 1, "明日": 1, "后天": 2}
DAY = re.compile(
    r"(?P<iso>(?<!\d)\d{4}-\d{1,2}-\d{1,2})|"
    r"(?P<md>(?:(?P<year>\d{4})年)?(?P<month>\d{1,2})月(?P<day>\d{1,2})[日号]?)|"
    r"(?P<week>上上周|上周|本周|这周)[一二三四五六日天]|"
    r"(?P<relative>前天|昨天|昨日|今天|今日|明天|明日|后天)|(?P<short>\d{1,2})[日号]"
)
RANGE = re.compile(r"^(?:至|到|截至|[-~–—])$")
WINDOW = re.compile(r"(?<!\d)(\d{1,2})(?:[:点时](\d{2})?分?)?(?:到|至|[-~–—])(\d{1,2})(?:[:点时](\d{2})?分?)(?!\d)")
CLOCK = re.compile(r"(?<!\d)(\d{1,2})(?:[:点时](\d{2})?分?)(?!\d)")
COMPARE = re.compile(r"对比|比较|叠在|叠加|同一张|区别|不同|相比")
REVIEW = re.compile(r"为什么|预测准不准|复盘|收益|测算|实际申报|滚动平均|相关性|四舍五入|误差|偏差|小时平均|排名|最大|最小|均值|平均|峰谷")
TIER_LABELS = {"conservative": "保守", "normal": "均衡", "aggressive": "激进"}


class NeedsIntent(ValueError):
    """The fixed rules need one structured interpretation from the host."""


def catalog():
    with CATALOG.open(encoding="utf-8") as stream:
        return json.load(stream)


def normalize_province(raw):
    val = (raw or "广东").strip()
    low = val.lower()
    if val in ("河北", "河北省", "河北南网") or low in ("he", "hebei"):
        return "河北"
    if val in ("广东", "广东省") or low in ("gd", "guangdong"):
        return "广东"
    raise ValueError(f"不支持的省份：{raw}（仅支持广东与河北南网）")


def detect_province(text="", explicit=None):
    if explicit:
        return normalize_province(explicit)
    if text and HEBEI_HINT.search(text):
        return "河北"
    return "广东"


def province_lookup(full_catalog, province="广东"):
    norm = normalize_province(province)
    if norm == "河北":
        he = full_catalog["provinces"]["he"]
        return {
            "province": "河北",
            "label": he["label"],
            "template_market": he["template_market"],
            "strategy_supported": bool(he.get("strategy_supported", False)),
            "clock_convention": he.get("clock_convention", "interval_end"),
            "default_weather_location": he.get("default_weather_location", "石家庄"),
            "metrics": he["metrics"],
            "fields": he["fields"],
            "strategy_aliases": full_catalog["strategy_aliases"],
            "weather_aliases": full_catalog["weather_aliases"],
            "weather_locations": full_catalog["weather_locations"],
        }
    return {
        "province": "广东",
        "label": "广东",
        "template_market": MARKET,
        "strategy_supported": True,
        "clock_convention": "interval_start",
        "default_weather_location": "广州",
        "metrics": full_catalog["metrics"],
        "fields": full_catalog["fields"],
        "strategy_aliases": full_catalog["strategy_aliases"],
        "weather_aliases": full_catalog["weather_aliases"],
        "weather_locations": full_catalog["weather_locations"],
    }


def _clock_minutes_and_str(hour, minute):
    if hour == 24 and minute == 0:
        return 24 * 60, "24:00"
    parsed = time(hour, minute)
    return parsed.hour * 60 + parsed.minute, parsed.isoformat(timespec="minutes")


def _parse_clock_str(raw):
    text = str(raw).strip()
    if text == "24:00":
        return 24 * 60, "24:00"
    parsed = time.fromisoformat(text)
    if parsed.tzinfo or parsed.second or parsed.microsecond:
        raise ValueError("time_window 须按 HH:mm 升序")
    return parsed.hour * 60 + parsed.minute, parsed.isoformat(timespec="minutes")


def compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def require_date(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("日期须为 YYYY-MM-DD")
    return parsed


def days_between(start, end):
    length = (end - start).days + 1
    if not 1 <= length <= 31:
        raise ValueError("查数区间须为含首尾的 1–31 天")
    return [start + timedelta(days=i) for i in range(length)]


def mentioned_days(text, reference):
    recent = re.search(r"(?:最近|过去|近)(\d{1,2}|一|二|两|三|四|五|六|七|八|九|十)[天日周]", text)
    if recent:
        other = text[:recent.start()] + text[recent.end():]
        if DAY.search(other):
            raise NeedsIntent("相对区间和日期同时出现")
        word = recent[1]
        count = int(word) if word.isdigit() else "一二三四五六七八九十".index(word.replace("两", "二")) + 1
        if recent[0].endswith("周"):
            count *= 7
        return days_between(reference - timedelta(days=count - 1), reference)
    matches = []
    for match in DAY.finditer(text):
        if match.group("iso"):
            day = date(*map(int, match.group().split("-")))
        elif match.group("md"):
            day = date(int(match["year"] or reference.year), int(match["month"]), int(match["day"]))
        elif match.group("week"):
            offset = {"上上周": -14, "上周": -7, "本周": 0, "这周": 0}[match["week"]]
            day = reference + timedelta(days=offset + WEEKDAY[match.group()[-1]] - reference.weekday())
        elif match.group("relative"):
            day = reference + timedelta(days=RELATIVE[match["relative"]])
        elif matches:
            previous = matches[-1][1]
            day = date(previous.year, previous.month, int(match["short"]))
        else:
            raise NeedsIntent("只有日号，需判断月份")
        matches.append((match, day))
    if matches:
        days = [matches[0][1]]
        for (prev_span, previous), (span, current) in zip(matches, matches[1:]):
            if RANGE.fullmatch(text[prev_span.end():span.start()]):
                days.extend(days_between(previous, current)[1:])
            else:
                days.append(current)
        return sorted(set(days))
    if "本月以来" in text or "这个月以来" in text:
        return days_between(reference.replace(day=1), reference)
    return []


def matching_routes(text, lookup):
    entries = [(alias, "metric", key) for key, item in lookup["metrics"].items()
               for alias in [key, *item["aliases"]]]
    entries += [(alias, "field", key) for key, item in lookup["fields"].items()
                for alias in [key, *item[0]]]
    entries += [(alias, "strategy", "") for alias in lookup["strategy_aliases"]]
    matches = []
    for alias, kind, key in entries:
        token = compact(alias)
        boundary = r"(?<![a-z0-9_-]){}(?![a-z0-9_-])" if token.isascii() else "{}"
        matches.extend((hit.start(), hit.end(), kind, key)
                       for hit in re.finditer(boundary.format(re.escape(token)), text))
    selected = []
    for start, end, kind, key in sorted(matches, key=lambda record: (record[0] - record[1], record[0])):
        if all(end <= a or start >= b for a, b, _, _ in selected):
            selected.append((start, end, kind, key))
    return sorted(selected)


def window_in(text):
    match = WINDOW.search(text)
    if not match:
        return None, text
    start_min, start_str = _clock_minutes_and_str(int(match[1]), int(match[2] or 0))
    end_min, end_str = _clock_minutes_and_str(int(match[3]), int(match[4] or 0))
    if start_min > end_min:
        raise NeedsIntent("跨午夜时段需要明确日期")
    return [start_str, end_str], text[:match.start()] + text[match.end():]


def weather_intent(text, days, window, lookup):
    locations = [key for key in lookup["weather_locations"] if key in text]
    if len(locations) > 1 or (not locations and re.search(r"北京|上海|天津|重庆|杭州|南京|成都|[\u4e00-\u9fff]+[县区市]", text)):
        raise NeedsIntent("需要确认天气地点")
    if not days:
        raise NeedsIntent("需要确认天气日期")
    fields = []
    if "天气" in text or any(key in text for key in ("气温", "温度")):
        fields.append("temperature_2m")
    if "天气" in text or any(key in text for key in ("降雨", "降水")):
        fields.append("precipitation")
    default_loc = lookup.get("default_weather_location", "广州")
    return {"dates": [day.isoformat() for day in days], "location": locations[0] if locations else default_loc,
            "compare": len(days) > 1 and bool(COMPARE.search(text)), "time_window": window,
            "variables": fields}


def split_weather(text, weather_at, market_at):
    first_a, first_b = sorted((weather_at, market_at))
    separators = list(re.finditer(r"[，,。；;]|再(?:查|看|帮)|同时|以及|另外|然后", text[first_a:first_b]))
    if not separators:
        raise NeedsIntent("天气与市场条件需要分别理解")
    separator = separators[-1]
    left, right = text[:first_a + separator.start()], text[first_a + separator.end():]
    return (left, right) if weather_at < market_at else (right, left)


def understand(text, reference, lookup):
    if not text or REVIEW.search(text):
        raise NeedsIntent("超出常用查数问法或包含额外计算")
    matches = matching_routes(text, lookup)
    weather_at = min((text.find(term) for term in lookup["weather_aliases"] if term in text), default=-1)
    weather = None
    market_days = []
    market_text = text
    if weather_at >= 0:
        weather_text = text
        if matches:
            weather_text, market_text = split_weather(text, weather_at, matches[0][0])
        weather_window, weather_text = window_in(weather_text)
        weather_days = mentioned_days(weather_text, reference)
        weather = weather_intent(weather_text, weather_days, weather_window, lookup)
        earlier = [day for day in weather_days if day < reference]
        if len(earlier) == 2 and re.search(r"那两天|前两天|这两天", market_text):
            market_days = earlier
        matches = matching_routes(market_text, lookup)
    if not matches:
        if weather and market_text == text and not re.search(r"价差|电价|电量|备用|出力|申报|行情", text):
            return [], weather
        raise NeedsIntent("词表未命中市场指标")
    if re.search(r"广西|云南|贵州|海南|湖南|福建|江西|四川|山东|江苏|浙江|上海|北京(?!时间)|重庆|内蒙古|陕北", market_text):
        raise NeedsIntent("市场查数仅支持广东与河北南网，需要确认省份")

    routes = {(kind, key) for _, _, kind, key in matches}
    if routes == {("metric", "dayahead-price-forecast"), ("metric", "realtime-price-forecast")}:
        routes = {("metric", "predicted-prices")}
    if routes in ({("field", "da_uniform_price"), ("field", "rt_uniform_price")},
                  {("field", "da_price"), ("field", "rt_price")}):
        routes = {("metric", "actual-prices")}
    if len(routes) != 1:
        raise NeedsIntent("有多个查数指标或别名冲突")
    (kind, key), = routes
    if kind == "strategy" and not lookup.get("strategy_supported", True):
        raise ValueError("河北南网暂不支持推荐报量策略查询")
    window, market_text = window_in(market_text)
    days = mentioned_days(market_text, reference) or market_days
    if not days:
        raise NeedsIntent("需要明确市场查询日期")
    bits = {"actual": bool(re.search(r"实际|实测|实况|真值", market_text)),
            "forecast": bool(re.search(r"预测|预报|预计", market_text))}
    view = next((name for name, present in bits.items() if present), "all") if sum(bits.values()) == 1 else "all"
    query = {kind: True if kind == "strategy" else key, "dates": [day.isoformat() for day in days],
             "view": view, "compare": len(days) > 1 and bool(
                 COMPARE.search(market_text) or market_days
                 or (len(date_ranges(days)) > 1 and not re.search(r"走势|趋势", market_text))),
             "time_window": window}
    clock = CLOCK.search(market_text)
    if kind == "strategy":
        tiers = [tier for tier, label in TIER_LABELS.items() if label in market_text]
        if tiers:
            query["tiers"] = tiers
        if re.search(r"回放|申报当时|当时|已上传|截至|时点", market_text) or clock:
            if not clock or len(days) != 1:
                raise NeedsIntent("推荐报量回放需要明确日期和时刻")
            moment = time(int(clock[1]), int(clock[2] or 0))
            query["as_of"] = datetime.combine(days[0], moment).isoformat(sep=" ")
    elif clock and window is None:
        _, moment_str = _clock_minutes_and_str(int(clock[1]), int(clock[2] or 0))
        query["time_window"] = [moment_str, moment_str]
    return [query], weather


def time_window(value):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("time_window 须包含两个北京时间时刻")
    first_min, first_str = _parse_clock_str(value[0])
    last_min, last_str = _parse_clock_str(value[1])
    if first_min > last_min:
        raise ValueError("time_window 须按 HH:mm 升序")
    return [first_str, last_str]


def validate_days(values):
    if not isinstance(values, list) or not values:
        raise ValueError("dates 须为非空交易日数组")
    days = sorted({require_date(item) for item in values})
    if len(days) > 31:
        raise ValueError("单次查询最多 31 个交易日")
    return days


def date_ranges(days):
    ranges = []
    for day in days:
        if ranges and day == ranges[-1][1] + timedelta(days=1):
            ranges[-1][1] = day
        else:
            ranges.append([day, day])
    return ranges


def parameters(query, days, kind, key):
    if kind != "strategy":
        for first, last in date_ranges(days):
            yield {kind: key, "startDate": first.isoformat(), "endDate": last.isoformat()}
        return
    tiers = query.get("tiers") or list(TIER_LABELS)
    if not isinstance(tiers, list) or set(tiers) - TIER_LABELS.keys() or len(set(tiers)) != len(tiers):
        raise ValueError("非法报量档位")
    as_of = query.get("as_of")
    if as_of is not None:
        stamp = datetime.fromisoformat(as_of)
        if stamp.tzinfo or stamp.isoformat(sep=" ") != as_of:
            raise ValueError("as_of 须为北京时间 YYYY-MM-DD HH:mm:ss")
    for day in days:
        params = {"targetDate": day.isoformat()}
        if tiers != list(TIER_LABELS):
            params["tiers"] = ",".join(tiers)
        if as_of:
            params["asOf"] = as_of
        yield params


def execution_plan(queries, weather, lookup, reference, province="广东"):
    if not isinstance(queries, list) or not (queries or weather):
        raise ValueError("需要有效的市场或天气请求")
    spec = lookup if "template_market" in lookup else province_lookup(lookup, province)
    prov = spec["province"]
    clock_conv = spec["clock_convention"]
    market_template = spec["template_market"]
    idem_prefix = "he-query" if prov == "河北" else "gd-query"
    request_id = uuid4().hex
    jobs, plots = [], []
    for query in queries:
        kinds = query.keys() & {"metric", "field", "strategy"}
        if len(kinds) != 1:
            raise ValueError("每组查询须指定一个指标、字段或推荐报量")
        kind, = kinds
        key = query[kind]
        if kind == "strategy" and not spec.get("strategy_supported", True):
            raise ValueError("河北南网暂不支持推荐报量策略查询")
        if (kind == "metric" and key not in spec["metrics"]
                or kind == "field" and key not in spec["fields"]
                or kind == "strategy" and key is not True):
            raise ValueError("查询字段或指标不在套件词表中")
        days = validate_days(query["dates"])
        view = query.get("view", "all")
        if view not in ("all", "actual", "forecast"):
            raise ValueError("view 须为 all、actual 或 forecast")
        window = time_window(query.get("time_window"))
        compare = query.get("compare", False)
        if type(compare) is not bool:
            raise ValueError("compare 须为布尔值")
        ids = []
        template = STRATEGY if kind == "strategy" else market_template
        for params in parameters(query, days, kind, key):
            job_id = f"market-{len(jobs) + 1}"
            ids.append(job_id)
            dates = params.get("targetDate") or params["startDate"] + "_" + params["endDate"]
            biz_key = f"{prov}#查数#{dates}#{'strategy' if kind == 'strategy' else key}"
            idem = f"{idem_prefix}-{request_id}-{len(jobs) + 1}"
            request = {"SceneCode": "ELECTRICITY_PRICE_FORECAST", "Templates": [template],
                       "Params": params, "BizKey": biz_key, "IdempotencyKey": idem}
            jobs.append({"id": job_id, "template": template, "params": params,
                         "biz_key": biz_key, "idempotency_key": idem, "action": "CreateTask", "request": request})
        if kind == "strategy":
            key = "strategy"
        plots.append({"kind": kind, "key": key, "dates": [day.isoformat() for day in days],
                      "job_ids": ids, "view": view, "compare": compare, "time_window": window,
                      "province": prov, "clock_convention": clock_conv})
    if weather is not None:
        location = weather.get("location", spec.get("default_weather_location", "广州"))
        if location not in spec["weather_locations"]:
            raise ValueError("天气地点须为套件支持的代表点")
        days = validate_days(weather["dates"])
        variables = weather.get("variables") or ["temperature_2m", "precipitation"]
        if not isinstance(variables, list) or set(variables) - {"temperature_2m", "precipitation"}:
            raise ValueError("天气图只支持气温和降水")
        weather = {"location": location, "dates": [day.isoformat() for day in days],
                   "time_window": time_window(weather.get("time_window")),
                   "variables": list(dict.fromkeys(variables)), "compare": bool(weather.get("compare", len(days) > 1))}
    return {"request_id": request_id, "province": prov, "clock_convention": clock_conv,
            "reference_date": reference.isoformat(), "jobs": jobs,
            "plots": plots, "weather": weather}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--query", help="用户原句")
    inputs.add_argument("--query-file", type=Path)
    inputs.add_argument("--intent", type=Path, help="仅在词表未识别时由宿主提供的结构化 JSON")
    parser.add_argument("--province", default=None, help="可选：省份（广东/河北；缺省自动识别，默认广东）")
    parser.add_argument("--reference-date", type=require_date)
    parser.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    started = perf_counter()
    try:
        full_lookup = catalog()
        reference = args.reference_date or datetime.now(BEIJING).date()
        if args.intent is not None:
            original = json.loads(args.intent.read_text(encoding="utf-8-sig"))
            prov = detect_province(explicit=args.province or original.get("province"))
            lookup = province_lookup(full_lookup, prov)
            queries, weather = original.get("queries", []), original.get("weather")
        else:
            raw = args.query if args.query is not None else args.query_file.read_text(encoding="utf-8-sig")
            prov = detect_province(raw, explicit=args.province)
            lookup = province_lookup(full_lookup, prov)
            queries, weather = understand(compact(raw), reference, lookup)
        plan = execution_plan(queries, weather, lookup, reference, province=prov)
        args.work_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = args.work_dir.resolve() / "query-plan.json"
        with path.open("x", encoding="utf-8") as stream:
            json.dump(plan, stream, ensure_ascii=False)
        result = {
            "success": True, "status": "ready", "province": prov, "plan": str(path),
            "weather": bool(plan["weather"]),
            "jobs": [{key: job[key] for key in ("id", "action", "request", "biz_key", "idempotency_key")}
                     for job in plan["jobs"]],
        }
    except NeedsIntent as error:
        result = {"success": True, "status": "needs_intent", "reason": str(error)}
    except (OSError, ValueError, KeyError, OverflowError, TypeError, AttributeError) as error:
        result = {"success": False, "status": "invalid_request", "error": str(error)}
    result["plan_ms"] = round((perf_counter() - started) * 1000, 1)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
