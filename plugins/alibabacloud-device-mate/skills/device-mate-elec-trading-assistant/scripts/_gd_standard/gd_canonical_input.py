"""Package and validate the canonical Guangdong disclosure input."""

from datetime import date, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile, is_zipfile

import gd_parse_core as core

MARKER = "gd-normalized-v1.json"
PARSED = "parse.zip"
ORIGINAL = "origin.zip"
PARTS = {MARKER, PARSED, ORIGINAL}
PARSE_LIMIT = 64 * 1024 * 1024  # Matches the FC parse-file size limit.
COPY_CHUNK = 1024 * 1024


def file_hash(path):
    digest = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(COPY_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def unique_keys(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("标准报文的 JSON 字段重复")
    return obj


def read_json(archive, member, limit=PARSE_LIMIT):
    if archive.getinfo(member).file_size > limit:
        raise ValueError(f"标准报文 {member} 超出大小限制")
    return json.loads(archive.read(member), object_pairs_hook=unique_keys)


def iso_date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("标准报文日期格式不正确")
    return value


def validate_points(doc, day, target):
    if not isinstance(doc, dict) or set(doc) != {"unit", "province", "dataDate", "targetDate", "data"}:
        raise ValueError(f"{day} 标准报文结构不匹配")
    if (doc["unit"], doc["province"], doc["dataDate"], doc["targetDate"]) != ("gd-province", "广东", day, target):
        raise ValueError(f"{day} 标准报文地区或日期不一致")
    data = doc["data"]
    if not isinstance(data, dict) or set(data) != {"points"}:
        raise ValueError(f"{day} 标准报文缺少时点数据")
    points = data["points"]
    if not isinstance(points, list) or len(points) != len(core.DAY_TIMES):
        raise ValueError(f"{day} 标准报文须包含 96 个时点")
    if not isinstance(points[0], dict):
        raise ValueError(f"{day} 标准报文时点应为对象")
    fields = set(points[0]) - {"ts"}
    if not fields or fields - core.CONTRACT_TYPES:
        raise ValueError(f"{day} 标准报文含缺失或未知类型列")
    nonempty = dict.fromkeys(fields, 0)
    for stamp, point in zip(core.DAY_TIMES, points):
        if not isinstance(point, dict) or set(point) != fields | {"ts"}:
            raise ValueError(f"{day} {stamp} 标准报文列不一致")
        if point["ts"] != f"{day} {stamp}:00":
            raise ValueError(f"{day} 标准报文的刻点不一致")
        for field in fields:
            value = point[field]
            if value is None:
                continue
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{day} {field} 存在非有限数值")
            if field in core.REPORT_SLOTS and stamp not in core.REPORT_SLOTS[field]:
                raise ValueError(f"{day} {field} 落在非整点")
            nonempty[field] += 1
    if not all(nonempty.values()):
        raise ValueError(f"{day} 标准报文包含整列空值")
    for field in fields & core.DAILY_SCALAR_TYPES:
        if any(point[field] != points[0][field] for point in points):
            raise ValueError(f"{day} {field} 的日值不一致")
    return nonempty


def validate_parsed(path):
    if path.stat().st_size > PARSE_LIMIT:
        raise ValueError("标准报文压缩包超出大小限制")
    with ZipFile(path) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > PARSE_LIMIT:
            raise ValueError("解压后的标准报文超出大小限制")
        manifest = read_json(archive, "manifest.json")
        if not isinstance(manifest, dict) or manifest.get("schemaVersion") != 1:
            raise ValueError("不支持的入库报文版本")
        days = manifest.get("dataDates")
        if not isinstance(days, list) or not days:
            raise ValueError("标准报文缺少数据日")
        if [iso_date(day) for day in days] != sorted(set(days)):
            raise ValueError("标准报文的数据日重复或顺序错误")
        target = iso_date(manifest.get("targetDate"))
        reports = [f"ingest_{day}.json" for day in days]
        if manifest.get("reports") != reports or sorted(archive.namelist()) != sorted(["manifest.json", *reports]):
            raise ValueError("标准报文清单与文件不一致")
        fields, forecast_days, observed = set(), [], {}
        for day, member in zip(days, reports):
            present = validate_points(read_json(archive, member), day, target)
            fields.update(present)
            observed.update({(day, field): count for field, count in present.items()})
            if present.keys() & core.FORECAST_TYPES:
                forecast_days.append(day)
        expected = max(forecast_days) if forecast_days else (date.fromisoformat(days[-1]) + timedelta(days=1)).isoformat()
        if target != expected or manifest.get("dataTypes") != sorted(fields):
            raise ValueError("标准报文目标日或字段清单与数据不一致")
        coverage = manifest.get("sourceCoverage")
        if not isinstance(coverage, list):
            raise ValueError("标准报文缺少来源清单")
        listed = {}
        for item in coverage:
            if not isinstance(item, dict) or set(item) != {"file", "date", "field", "points"}:
                raise ValueError("标准报文的来源记录格式不正确")
            source, day, field, points = (item[key] for key in ("file", "date", "field", "points"))
            if any(not isinstance(value, str) or not value for value in (source, day, field)) \
                    or type(points) is not int or (day, field) in listed:
                raise ValueError("标准报文的来源记录无效或重复")
            listed[(day, field)] = points
        if observed != listed:
            raise ValueError("标准报文的来源点数与时点数据不一致")
        notes = manifest.get("notes", [])
        if not isinstance(notes, list) or any(not isinstance(note, str) for note in notes):
            raise ValueError("标准报文说明不合法")
        return manifest


def write_bundle(destination, original, parsed):
    meta = {
        "version": 1,
        "sha256": {ORIGINAL: file_hash(original), PARSED: file_hash(parsed)},
    }
    with ZipFile(destination, "x", compression=ZIP_STORED) as archive:
        archive.writestr(MARKER, json.dumps(meta, separators=(",", ":")))
        archive.write(original, ORIGINAL)
        archive.write(parsed, PARSED)


def extract_bundle(path, dest):
    """Return the validated manifest, or None for a regular raw ZIP."""
    with ZipFile(path) as archive:
        if MARKER not in archive.namelist():
            return None
        if sorted(archive.namelist()) != sorted(PARTS):
            raise ValueError("标准化上传包的文件集合不正确")
        meta = read_json(archive, MARKER, 8192)
        if not isinstance(meta, dict) or type(meta.get("version")) is not int or meta["version"] != 1:
            raise ValueError("不支持的标准化上传包版本")
        hashes = meta.get("sha256")
        if not isinstance(hashes, dict) or set(hashes) != {ORIGINAL, PARSED}:
            raise ValueError("标准化上传包缺少文件校验值")
        if archive.getinfo(PARSED).file_size > PARSE_LIMIT:
            raise ValueError("标准报文超出大小限制")
        for member in (ORIGINAL, PARSED):
            digest = sha256()
            with archive.open(member) as source, (dest / member).open("xb") as output:
                for chunk in iter(lambda: source.read(COPY_CHUNK), b""):
                    digest.update(chunk)
                    output.write(chunk)
            if digest.hexdigest() != hashes[member]:
                raise ValueError(f"标准化上传包成员 {member} 校验失败")
    if not is_zipfile(dest / ORIGINAL):
        raise ValueError("原始披露数据须为 ZIP")
    return validate_parsed(dest / PARSED)


def inspect_bundle(path):
    with TemporaryDirectory(prefix="gd-canonical-check-") as work:
        return extract_bundle(path, Path(work))
