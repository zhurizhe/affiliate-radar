"""Bounded HTTP JSON transport and cache evidence for directory adapters."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
import math
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import (HTTPRedirectHandler, ProxyHandler, Request, build_opener,
                            parse_http_list)

from .files import decode
from .sources import DirectoryFailure

MAX_BODY = 8_000_000
MIN_INTERVAL = 0.51
TIME = r"[0-9]{2}:[0-9]{2}:[0-9]{2}"
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
WEEKDAY = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
HTTP_DATE = re.compile(
    rf"{WEEKDAY}, [0-9]{{2}} {MONTH} [0-9]{{4}} {TIME} GMT"
    rf"|(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), [0-9]{{2}}-{MONTH}-[0-9]{{2}} {TIME} GMT"
    rf"|{WEEKDAY} {MONTH} (?: [0-9]|[0-9]{{2}}) {TIME} [0-9]{{4}}"
)


def utc_now():
    return utc_text(datetime.now(timezone.utc))


def utc_text(value):
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def single_header(headers, name, stage, offset):
    values = headers.get_all(name, [])
    if len(values) > 1:
        raise DirectoryFailure(stage, "conflicting_header", offset)
    return values[0].strip() if values else None


def seconds(value, stage, code, offset):
    if re.fullmatch(r"[0-9]+", value):
        try:
            return int(value)
        except ValueError:
            pass
    raise DirectoryFailure(stage, code, offset)


def http_date(value, stage, code, offset):
    if not HTTP_DATE.fullmatch(value):
        raise DirectoryFailure(stage, code, offset)
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        raise DirectoryFailure(stage, code, offset) from None


def retry_delay(headers, entry):
    offset = entry["offset"]
    value = single_header(headers, "Retry-After", "request", offset)
    if value is None:
        return 1
    if re.fullmatch(r"[0-9]+", value):
        delay = seconds(value, "request", "invalid_retry_after", offset)
    else:
        date = http_date(value, "request", "invalid_retry_after", offset)
        delay = math.ceil((date - datetime.fromisoformat(entry["received_at"])).total_seconds())
    if delay > 60:
        raise DirectoryFailure("request", "retry_after_exceeds_limit", offset)
    return max(1, delay)


def cache_evidence(headers, entry):
    offset = entry["offset"]
    directives = {}
    prohibited = set()
    for item in parse_http_list(",".join(headers.get_all("Cache-Control", []))):
        name, _, value = item.partition("=")
        name = name.strip().lower()
        if name in ("no-store", "no-cache"):
            prohibited.add(name)
        if name in ("s-maxage", "max-age", "stale-while-revalidate", "stale-if-error"):
            value = value.strip()
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            age_limit = seconds(value, "cache", "invalid_cache_directive", offset)
            if name in directives and directives[name] != age_limit:
                raise DirectoryFailure("cache", "conflicting_cache_directive", offset)
            directives[name] = age_limit

    age_header = single_header(headers, "Age", "cache", offset)
    age = None if age_header is None else seconds(age_header, "cache", "invalid_age", offset)
    date_header = single_header(headers, "Date", "cache", offset)
    if date_header is not None:
        date = http_date(date_header, "cache", "invalid_date", offset)
        entry["date"] = utc_text(date)
        apparent_age = max(0, (datetime.fromisoformat(entry["received_at"]) - date).total_seconds())
        age = apparent_age if age is None else max(age, apparent_age)
    ttl = directives.get("s-maxage", directives.get("max-age"))
    freshness = "UNKNOWN" if ttl is None or age is None else ("STALE" if age >= ttl else "FRESH")
    entry.update(age=age, ttl=ttl, freshness=freshness)
    if "no-store" in prohibited:
        raise DirectoryFailure("cache", "no_store", offset)
    if "no-cache" in prohibited:
        raise DirectoryFailure("cache", "requires_revalidation", offset)
    if freshness == "STALE":
        raise DirectoryFailure("cache", "stale_response", offset)


class DirectoryClient:
    def __init__(self):
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.opener.addheaders = [
            ("User-Agent", "AffiliateRadar/0.2 (local research CLI)"),
            ("Accept", "application/json"), ("Accept-Encoding", "identity"),
        ]
        self.http = []
        self.last_started = None

    def get(self, url, *, check_permission, offset, api_version=None):
        """Return an object and the UTC time its complete body was received."""
        headers = {"API-Version": api_version} if api_version is not None else {}
        request = Request(url, headers=headers, method="GET")
        for attempt in range(2):
            check_permission()
            if self.last_started is not None:
                remaining = MIN_INTERVAL - (time.monotonic() - self.last_started)
                if remaining > 0:
                    time.sleep(remaining)
            check_permission()
            self.last_started = time.monotonic()
            entry = dict(offset=offset, requested_at=utc_now(), received_at=None, status=None,
                         bytes=None, api_version=None, date=None, age=None, ttl=None, freshness=None)
            self.http.append(entry)
            try:
                with self.opener.open(request, timeout=15) as response:
                    return self._accepted(response, entry, check_permission, api_version)
            except HTTPError as error:
                with error:
                    entry.update(status=error.code, received_at=utc_now(), bytes=0)
                    check_permission()
                    if error.code != 429 or attempt:
                        raise DirectoryFailure("response", "http_error", offset) from None
                    delay = retry_delay(error.headers, entry)
                time.sleep(delay)
            except IncompleteRead as error:
                entry.update(bytes=len(error.partial), received_at=utc_now())
                check_permission()
                raise DirectoryFailure("response", "incomplete_body", offset) from None
            except (URLError, OSError, HTTPException) as error:
                check_permission()
                cause = error.reason if isinstance(error, URLError) else error
                code = "timeout" if isinstance(cause, TimeoutError) else "connection_failed"
                raise DirectoryFailure("request", code, offset) from None

    @staticmethod
    def _accepted(response, entry, check_permission, api_version):
        offset = entry["offset"]
        entry.update(status=response.status, received_at=utc_now(), bytes=0)
        check_permission()
        if response.status != 200:
            raise DirectoryFailure("response", "http_error", offset)
        headers = response.headers
        version = single_header(headers, "API-Version", "response", offset)
        if version is not None and re.fullmatch(r"[0-9]{1,10}", version):
            entry["api_version"] = version
        if api_version is not None and version != api_version:
            raise DirectoryFailure("response", "unexpected_version", offset)
        encoding = single_header(headers, "Content-Encoding", "response", offset)
        if encoding is not None and encoding.lower() != "identity":
            raise DirectoryFailure("response", "unexpected_encoding", offset)
        length = single_header(headers, "Content-Length", "response", offset)
        declared = None if length is None else seconds(length, "response", "invalid_length", offset)
        payload = response.read(MAX_BODY + 1)
        entry.update(bytes=len(payload), received_at=utc_now())
        check_permission()
        if len(payload) > MAX_BODY:
            raise DirectoryFailure("response", "body_too_large", offset)
        if declared is not None and declared != len(payload):
            raise DirectoryFailure("response", "length_mismatch", offset)
        cache_evidence(headers, entry)
        try:
            body = decode(payload.decode("utf-8"))
        except (ValueError, RecursionError):
            raise DirectoryFailure("response", "invalid_json", offset) from None
        if not isinstance(body, dict):
            raise DirectoryFailure("response", "expected_object", offset)
        return body, entry["received_at"]
