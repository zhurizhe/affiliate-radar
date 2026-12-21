"""Validate an observation without storage, network access or implicit enrichment."""
from datetime import date, datetime, timezone
import json
import math
import re
from urllib.parse import unquote, urlsplit

REQUIRED = ("source", "source_id", "merchant", "source_url", "observed_at")
META = {"raw", "version", "license"}
FIELDS = tuple("""
product category tags website signup_url channel market promotion commission event recurring
duration conditions cookie_days payout approval refund restrictions updated_at verified_at verified
""".split())
STATES = ("OBSERVED", "UNKNOWN", "ESTIMATED", "NA")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
SECRET = re.compile(r"(?:^|[?&#;])[^?&#;=]*(?:pass(?:word|wd)?|pwd|secret|token|credential|key|signature|auth|session|sig)=", re.I)


class Invalid(ValueError):
    """Only safe diagnostics, never input values."""


def require(condition, label):
    if not condition:
        raise Invalid(label)


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def identifier(row):
    return row["source"] + ":" + row["source_id"]


def text(value):
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def link(value, field):
    require(text(value) and not re.search(r"[\s\x00-\x1f\\]", value), field)
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise Invalid(field) from None
    require(parsed.scheme in {"http", "https"} and host and parsed.username is None
            and "%" not in host and (port is None or port > 0)
            and not SECRET.search(unquote(value)), field)


def instant(value, field="observed_at"):
    require(text(value) and re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", value), field)
    try:
        utc = datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise Invalid(field) from None
    return utc.isoformat(timespec="microseconds").replace("+00:00", "Z")


def number(value, field):
    require(type(value) in (int, float) and value >= 0 and
            (type(value) is int or math.isfinite(value)), field)
    return int(value) if int(value) == value else value


def currency(value, field):
    require(text(value) and re.fullmatch("[A-Z]{3}", value), field)


def amount(value, field, part=False):
    require(isinstance(value, dict), field)
    obj = value.copy()
    mode = "fixed" if field == "payout" else obj.get("mode")
    keys = set() if field == "payout" else {"mode"}
    if part:
        for k in ("event", "condition", "duration", "product"):
            if k in obj:
                require(text(obj[k]), field)
                keys.add(k)
    if mode in ("fixed", "percent"):
        keys.add("amount")
        obj["amount"] = number(obj.get("amount"), field)
        if mode == "fixed":
            keys.add("currency")
            currency(obj.get("currency"), field)
    else:
        require(not part and mode in ("conditional", "tiered", "hybrid")
                and text(obj.get("rate")), field)
        keys.add("rate")
        if "parts" in obj:
            keys.add("parts")
            require(isinstance(obj["parts"], list) and obj["parts"], field)
            obj["parts"] = [amount(item, field, True) for item in obj["parts"]]
    require(set(obj) == keys, field)
    return obj


def validate_value(field, v):
    if field in ("commission", "payout"):
        return amount(v, field)
    if field in ("website", "signup_url"):
        link(v, field)
    elif field in ("recurring", "verified"):
        require(type(v) is bool, field)
    elif field in ("tags", "promotion", "restrictions"):
        require(isinstance(v, list) and all(map(text, v)), field)
    elif field == "cookie_days":
        require(type(v) is int and v >= 0, field)
    elif field == "market":
        require(text(v) and re.fullmatch("[A-Z]{2}", v), field)
    elif field in ("updated_at", "verified_at"):
        if text(v) and re.fullmatch(r"\d{4}-\d\d-\d\d", v):
            try:
                date.fromisoformat(v)
            except ValueError:
                raise Invalid(field) from None
        else:
            return instant(v, field)
    else:
        require(text(v), field)
    return v


def evidence(field, item):
    box = item if isinstance(item, dict) and "state" in item else {"value": item}
    require(set(box) <= {"state", "value", "url", "reason"}, field)
    v = box.get("value")
    empty = v is None or v == [] or isinstance(v, str) and not v.strip()
    state = box.get("state", "UNKNOWN" if empty else "OBSERVED")
    require(state in STATES and empty == (state in ("UNKNOWN", "NA")), field)
    result = {"state": state}
    if not empty:
        result["value"] = validate_value(field, v)
    if "url" in box:
        link(box["url"], field)
        result["url"] = box["url"]
    if "reason" in box:
        require(text(box["reason"]), field)
        result["reason"] = box["reason"]
    return result


EMBEDDED_LINK = re.compile(r"""https?://[^\s<>"']+""", re.I)


def check_links(item):
    """Also guard URLs embedded inside raw facts, rules and free-form text."""
    if isinstance(item, dict):
        for key, value in item.items():
            check_links(key)
            check_links(value)
    elif isinstance(item, list):
        for value in item:
            check_links(value)
    elif isinstance(item, str):
        for match in EMBEDDED_LINK.finditer(item):
            link(match.group(), "embedded link")


def check_metadata(item):
    if isinstance(item, dict):
        for key, value in item.items():
            require(not SECRET.search("?" + key + "="), "metadata")
            check_metadata(value)
    elif isinstance(item, list):
        for child in item:
            check_metadata(child)



def normalize(row):
    from .monitoring import EXTENSIONS, extensions
    require(isinstance(row, dict) and not set(row).difference(REQUIRED, FIELDS, META, EXTENSIONS), "record schema")
    for key in REQUIRED:
        require(text(row.get(key)), key)
    for key in ("source", "source_id"):
        require(TOKEN.fullmatch(row[key]), key)
    link(row["source_url"], "source_url")
    result = {k: row[k] for k in REQUIRED}
    result["observed_at"] = instant(row["observed_at"])
    for key in META.intersection(row):
        if row[key] is None:
            continue
        value = row[key]
        require(text(value) if key == "version" else isinstance(value, dict), key)
        if key == "license":
            require(all(text(value.get(k)) for k in ("name", "attribution", "changes")), key)
            link(value.get("url"), key)
        check_metadata(value)
        result[key] = value
    result.update({k: evidence(k, row.get(k)) for k in FIELDS})
    result.update(extensions(row, result["observed_at"]))
    check_links(result)
    try:
        canonical(result).encode("utf-8")
    except (UnicodeError, ValueError):
        raise Invalid("record encoding") from None
    return result
