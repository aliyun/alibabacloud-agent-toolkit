"""Fetch and validate one day of Guangdong/Hebei weather for the explanation report."""
import argparse
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
import json
import math
import ssl
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

TZ = timezone(timedelta(hours=8))
LAT, LON = 23.1291, 113.2644
PROVINCE_LOCATIONS = {
    '广东': ('广州', 23.1291, 113.2644, '以广州为代表'),
    '广东省': ('广州', 23.1291, 113.2644, '以广州为代表'),
    'gd': ('广州', 23.1291, 113.2644, '以广州为代表'),
    'guangdong': ('广州', 23.1291, 113.2644, '以广州为代表'),
    '河北': ('石家庄', 38.0428, 114.5149, '以石家庄为代表'),
    '河北省': ('石家庄', 38.0428, 114.5149, '以石家庄为代表'),
    '河北南网': ('石家庄', 38.0428, 114.5149, '以石家庄为代表'),
    'he': ('石家庄', 38.0428, 114.5149, '以石家庄为代表'),
    'hebei': ('石家庄', 38.0428, 114.5149, '以石家庄为代表'),
}


def location_for(province='广东'):
    key = (province or '广东').strip()
    return PROVINCE_LOCATIONS.get(key) or PROVINCE_LOCATIONS.get(key.lower()) or ('广州', LAT, LON, '以广州为代表')
FORECAST = 'https://api.open-meteo.com/v1/forecast'
HISTORICAL = 'https://historical-forecast-api.open-meteo.com/v1/forecast'
FIELDS = ('temperature_2m', 'weather_code')
CODES = {0: '晴', 1: '晴间多云', 2: '多云', 3: '阴', 45: '雾', 48: '雾凇',
         51: '小毛毛雨', 53: '中等毛毛雨', 55: '强毛毛雨',
         56: '轻微冻毛毛雨', 57: '强冻毛毛雨',
         61: '小雨', 63: '中雨', 65: '大雨', 66: '轻微冻雨', 67: '强冻雨',
         71: '小雪', 73: '中雪', 75: '大雪', 77: '米雪',
         80: '小阵雨', 81: '中等阵雨', 82: '强阵雨', 85: '小阵雪', 86: '强阵雪',
         95: '雷暴', 96: '雷暴伴小冰雹', 99: '雷暴伴大冰雹'}
RAIN = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}


def dates_for(target):
    day = date.fromisoformat(target)
    return [day.isoformat(), (day-timedelta(days=1)).isoformat(),
            (day-timedelta(days=7)).isoformat()]


def request_for(day, today, province='广东'):
    _, lat, lon, _ = location_for(province)
    day = date.fromisoformat(day)
    if day > today + timedelta(days=15):
        raise ValueError('目标日期超出16天天气预报范围')
    historical = day < today - timedelta(days=5)
    endpoint = HISTORICAL if historical else FORECAST
    params = dict(latitude=lat, longitude=lon, hourly=','.join(FIELDS),
                  timezone='Asia/Shanghai', temperature_unit='celsius',
                  start_date=day.isoformat(), end_date=day.isoformat())
    return endpoint+'?'+urlencode(params), ('archived_forecast' if day < today else 'forecast')


def fetch(url, attempts):
    """Retry a transient error only when the caller gave this date room for a retry."""
    for attempt in range(attempts):
        try:
            with urlopen(url, timeout=2.5) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code not in (408, 429) and not 500 <= error.code < 600:
                raise
            if attempt + 1 == attempts:
                raise
        except ssl.SSLCertVerificationError:
            raise
        except (OSError, HTTPException) as error:
            if (attempt + 1 == attempts
                    or (isinstance(error, URLError)
                        and isinstance(error.reason, ssl.SSLCertVerificationError))):
                raise
        time.sleep(0.4)


def finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('天气数据包含空值或无效数值')
    return float(value)


def summarize_day(raw, day, kind, province='广东'):
    location, lat, lon, _ = location_for(province)
    if not isinstance(raw, dict) or raw.get('utc_offset_seconds') != 28800:
        raise ValueError('天气时区不是北京时间')
    if abs(finite(raw.get('latitude'))-lat) > .15 or abs(finite(raw.get('longitude'))-lon) > .15:
        raise ValueError(f'天气网格不在{location}代表点附近')
    if raw.get('hourly_units', {}).get('temperature_2m') != '°C':
        raise ValueError('天气温度单位不是摄氏度')
    if kind not in ('forecast', 'archived_forecast'):
        raise ValueError('未知天气数据口径')
    hourly = raw['hourly']
    expected = [f'{day}T{h:02}:00' for h in range(24)]
    if hourly['time'] != expected or any(len(hourly[k]) != 24 for k in FIELDS):
        raise ValueError('天气必须为目标日期00:00至23:00完整且不重复的24小时')
    temperatures = [finite(v) for v in hourly['temperature_2m']]
    codes = [finite(v) for v in hourly['weather_code']]
    if any(v not in CODES for v in codes):
        raise ValueError('未知天气状态码')
    periods = []
    for h, code in enumerate(codes):
        label = CODES[code]
        if periods and periods[-1]['state'] == label:
            periods[-1]['end_hour'] = h
            periods[-1]['hours'] += 1
        else:
            periods.append({'start_hour': h, 'end_hour': h, 'state': label, 'hours': 1})
    for p in periods:
        a, b = p['start_hour'], p['end_hour']
        p['time_text'] = '全天' if p['hours'] == 24 else (f'{a:02}:00' if a == b else f'{a:02}:00–{b:02}:00')
    return {'date': day, 'data_kind': kind, 'temperature_min_c': min(temperatures),
            'temperature_max_c': max(temperatures), 'temperature_mean_c': sum(temperatures)/24,
            'rain_hours': sum(c in RAIN for c in codes),
            'weather_periods': periods}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('date')
    parser.add_argument('--province', default='广东')
    parser.add_argument('--attempts', type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    try:
        url, kind = request_for(args.date, datetime.now(TZ).date(), province=args.province)
        summary = summarize_day(fetch(url, args.attempts), args.date, kind, province=args.province)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
