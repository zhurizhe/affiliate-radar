"""Read an entire file before opening a database."""
import csv
from decimal import Decimal, InvalidOperation
import json
from .model import FIELDS, META, REQUIRED, Invalid, normalize, require
from .monitoring import EXTENSIONS


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def reject_constant(_):
    raise Invalid("non-finite number")


def decode(s):
    try:
        return json.loads(s, object_pairs_hook=unique, parse_constant=reject_constant, parse_float=Decimal)
    except InvalidOperation:
        raise Invalid("invalid decimal number") from None


def csv_rows(stream):
    reader = csv.reader(stream, strict=True)
    try:
        header = next(reader, [])
        require(len(header) == len(set(header)) and set(REQUIRED) <= set(header)
                and not set(header).difference(REQUIRED, META, FIELDS, EXTENSIONS), "line 1: CSV header")
        for fields in reader:
            require(len(fields) == len(header), f"line {reader.line_num}: CSV width")
            row = {}
            for key, raw in zip(header, fields):
                try:
                    row[key] = raw if key in REQUIRED else (decode(raw) if raw.strip() else None)
                except (ValueError, RecursionError):
                    raise Invalid(f"line {reader.line_num}: {key} JSON") from None
            yield f"line {reader.line_num}", row
    except csv.Error:
        raise Invalid(f"line {reader.line_num}: malformed CSV") from None


def batch(rows):
    result = []
    for location, item in rows:
        try:
            result.append(normalize(item))
        except Invalid as err:
            raise Invalid(f"{location}: {err}") from None
    require(result, "empty input")
    return result


def read_file(path):
    ext = path.suffix.lower()
    require(ext in {".json", ".csv"}, "expected .csv or .json")
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            if ext == ".csv":
                return batch(csv_rows(f))
            data = decode(f.read())
            require(isinstance(data, list), "expected JSON array")
            return batch((f"index {i}", item) for i, item in enumerate(data))
    except json.JSONDecodeError as err:
        raise Invalid(f"JSON line {err.lineno} column {err.colno}") from None
    except Invalid:
        raise
    except (ValueError, RecursionError, OSError):
        raise Invalid("unreadable input, invalid UTF-8 or malformed data") from None
