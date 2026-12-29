"""Klibon public v1 acquisition and field conversion."""
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
import hashlib
from http.client import HTTPException
import re
import sqlite3
import time
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler

from .files import decode
from .model import Invalid, TOKEN, require
from .sources import FROZEN, LIST_SHA, LIVE, Unavailable, ingest

API = "https://klibon.com/api/v1/open/programs"
BY = "https://creativecommons.org/licenses/by/4.0/"
LIST_FIELDS = frozenset({"merchant", "channel", "category", "website", "signup_url", "updated_at", "cookie_days"})
COMMISSION_FIELDS = frozenset({"commission", "recurring", "duration", "conditions"})


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def wait_seconds(header):
    if not header:
        return 1
    try:
        return max(1, int(header))
    except ValueError:
        try:
            return max(1, (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            raise Unavailable("invalid Retry-After") from None


class Client:
    def __init__(self):
        opener = build_opener(NoRedirect())
        opener.addheaders = [("User-Agent", "AffiliateRadar/0.1 (local research CLI)"),
                             ("Accept", "application/json")]
        self.open = opener.open
        self.last = None
        self.calls = 0

    def get(self, suffix):
        for attempt in range(2):
            LIVE.check("v1")
            if self.last is not None:
                time.sleep(max(0, 0.51 - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            self.calls += 1
            try:
                with self.open(API + suffix, timeout=15) as response:
                    payload = response.read(8_000_001)
                    require(len(payload) <= 8_000_000, "source response too large")
                    return decode(payload)
            except HTTPError as err:
                err.close()
                if err.code == 429 and not attempt:
                    delay = wait_seconds(err.headers.get("Retry-After"))
                    if delay <= 60:
                        time.sleep(delay)
                        continue
                raise Unavailable(f"Klibon HTTP {err.code}") from None
            except (OSError, HTTPException):
                raise Unavailable("Klibon connection failed") from None
            except (ValueError, RecursionError):
                raise Unavailable("invalid Klibon response") from None


def license_info(data):
    lic = data["license"]
    require(lic["id"] == "CC-BY-4.0" and lic["url"] == BY
            and "Klibon" in lic["attribution"] and "https://klibon.com/programs" in lic["attribution"],
            "Klibon license")
    return dict(name=lic["id"], url=BY, attribution=lic["attribution"], changes="normalized facts")


def major(minor, code):
    require(type(minor) is int and minor >= 0, "invalid minor units")
    # Only convert units whose scale is known. Never guess a currency's exponent.
    require(code in ("USD", "EUR", "GBP", "CAD", "AUD", "CHF", "JPY"), "unsupported currency")
    return minor if code == "JPY" else Decimal(minor) / Decimal(100)


def duration_value(commission, terms):
    months = commission.get("duration_months")
    if months is not None:
        return f"{months} months"
    if re.fullmatch(r"\s*\d+(?:\.\d+)?%\s+lifetime\s*", terms, re.IGNORECASE):
        # Only the explicit agreed format is trusted; other mentions stay in terms as UNKNOWN.
        return "lifetime"
    return None


def reinterpret(observation):
    """Recompute duration from stored raw evidence under current rules; no stored body rewrite."""
    if observation.get("version") not in ("v1", LIST_SHA):
        return {}
    stored = observation.get("duration")
    if not (isinstance(stored, dict) and stored.get("state") == "OBSERVED"):
        return {}
    raw = observation.get("raw")
    if not isinstance(raw, dict):
        return {}
    commission = raw.get("commission")
    conditions = observation.get("conditions")
    if not (isinstance(commission, dict) and isinstance(conditions, dict)
            and conditions.get("state") == "OBSERVED"):
        return {}
    if not any(name in commission for name in ("type", "percent", "amount", "currency", "duration_months")):
        return {}
    duration = duration_value(commission, conditions["value"])
    return {"duration": {"state": "OBSERVED", "value": duration} if duration else {"state": "UNKNOWN"}}


def convert(p, lic, version, when, detail=False):
    c, terms = p["commission"], p["terms"]
    partial = "on some products" in terms.lower()
    recurring = {"state": "UNKNOWN", "reason": "partial products"} if partial else c["recurring"]
    duration = duration_value(c, terms)
    require(c["type"] in ("percent", "fixed"), "commission mode")
    if partial or terms.lower().startswith("up to"):
        fee = dict(mode="conditional", rate=terms)
    elif c["type"] == "percent":
        fee = dict(mode="percent", amount=c["percent"])
    else:
        fee = dict(mode="fixed", amount=major(c["amount"], c["currency"]), currency=c["currency"])
    raw = dict(commission=c, kind=None, payout=None, restrictions=None)
    row = dict(source="klibon", source_id=p["slug"], merchant=p["name"], source_url=p["url"],
               observed_at=when, version=version, license=lic, raw=raw, category=p.get("category"),
               website=p.get("website"), signup_url=p.get("join_url"), channel="Klibon",
               commission=fee, recurring=recurring, duration=duration, conditions=terms,
               cookie_days=p.get("cookie_days"), updated_at=p.get("updated_at"))
    if detail:
        rules = p.get("promotion_rules")
        if rules and rules.strip():
            row["restrictions"] = [rules]
        row["approval"] = p.get("approval_mode")
        if p.get("refund_window_days") is not None:
            row["refund"] = f"{p['refund_window_days']} days"
        if p.get("min_payout_amount") is not None:
            code = p["payout_currency"]
            row["payout"] = dict(amount=major(p["min_payout_amount"], code), currency=code)
        raw.update(products=[{"name": product["name"], "commission": product["commission"]}
                             for product in p.get("products") or []],
                   restrictions=rules, payout=p.get("min_payout_amount"), payout_currency=p.get("payout_currency"))
    return row


def list_fields(programs):
    # Omission from the listing schema leaves detail evidence intact.
    schemas = {("commission" in p, "terms" in p) for p in programs.values()}
    require(not schemas or schemas in ({(True, True)}, {(False, False)}),
            "inconsistent listing field coverage")
    return LIST_FIELDS | COMMISSION_FIELDS if schemas == {(True, True)} else LIST_FIELDS


def list_row(program, license, when, fields):
    if "commission" in fields:
        row = convert(program, license, "v1", when)
    else:
        row = dict(source="klibon", source_id=program["slug"], merchant=program["name"],
                   source_url=program["url"], observed_at=when, version="v1", license=license,
                   channel="Klibon", category=program.get("category"), website=program.get("website"),
                   signup_url=program.get("join_url"), updated_at=program.get("updated_at"),
                   cookie_days=program.get("cookie_days"))
    return dict(row, observation_kind="list")


def list_suffix(page_size, offset):
    return f"?limit={page_size}" + (f"&offset={offset}" if offset else "")


def list_programs(get_page, page_size, *, accept_page=None, exact_page_size=False):
    programs, licenses, pages = {}, {}, []
    total = None
    while total is None or len(programs) < total:
        offset = len(programs)
        data, lic = get_page(offset)
        if total is None:
            total = data["total"]
        require(type(total) is int and total >= 0 and type(data["total"]) is int
                and data["total"] == total and type(data["offset"]) is int
                and data["offset"] == offset and isinstance(data["programs"], list),
                "inconsistent page")
        count = len(data["programs"])
        expected = min(page_size, total - offset)
        require(count <= expected and (count > 0 or total == 0)
                and (not exact_page_size or count == expected), "incomplete page")
        for p in data["programs"]:
            slug = p["slug"]
            require(isinstance(slug, str) and TOKEN.fullmatch(slug) and slug not in programs,
                    "duplicate or invalid listing slug")
            programs[slug], licenses[slug] = p, lic
        pages.append(dict(offset=offset, count=count))
        if accept_page is not None:
            accept_page(total, len(programs))
    return programs, licenses, pages, total


def replay(db, path):
    def read():
        try:
            raw = path.read_bytes()
        except OSError:
            raise Invalid("unreadable Klibon file") from None
        require(hashlib.sha256(raw).hexdigest() == LIST_SHA, "Klibon snapshot version")
        payload = decode(raw)
        lic = license_info(payload)
        for item in payload["programs"]:
            yield convert(item, lic, LIST_SHA, "2026-12-19T09:46:47Z")
    return ingest(db, FROZEN, LIST_SHA, read)


def fetch(db, slug, client=None):
    """Backward-compatible single-item entry, using the batch acquisition path."""
    require(isinstance(slug, str) and TOKEN.fullmatch(slug), "invalid slug")
    try:
        report = collect(db, slugs=[slug], client=client)
    except CollectionFailure as error:
        failure = error.report["failure"]
        if failure["kind"] == "Invalid":
            raise Invalid(failure["reason"]) from None
        raise Unavailable(failure["reason"]) from None
    return {**{key: report[key] for key in ("input", "inserted", "duplicates", "conflicts")},
            "source": "klibon", "version": "v1", "total": report["total"],
            "observed_at": report["batch"]["completed_at"], "requests": report["requests"]}


class CollectionFailure(Unavailable):
    """Structured safe diagnostics; failed attempts never commit observations."""
    def __init__(self, report):
        self.report = report
        super().__init__("Klibon collection failed")


def collect(db, *, directory=False, slugs=(), page_size=100, scope_revision=1, client=None, _capture=None):
    """One complete listing pass and selected details in one atomic commit.

    Reusable by a single-shot checker. The caller owns scheduling and report
    publication. The returned batch is the committed coverage evidence.
    """
    from uuid import uuid4
    require(type(directory) is bool and type(page_size) is int and 1 <= page_size <= 100,
            "collection page size")
    require(type(scope_revision) is int and scope_revision > 0, "collection scope revision")
    require(isinstance(slugs, (tuple, list)) and all(isinstance(s, str) and TOKEN.fullmatch(s) for s in slugs),
            "collection slugs")
    slugs = sorted(set(slugs))
    require(directory or slugs, "collection requires directory or details")
    client = client or Client()
    start_calls = client.calls
    now = lambda: datetime.now(timezone.utc).isoformat()
    meta = dict(batch_id=uuid4().hex, attempt_id=uuid4().hex, source="klibon",
                source_version="v1", scope_revision=scope_revision, started_at=now(),
                completed_at=None, outcome="FAILED",
                scope=dict(directory=directory, detail_ids=slugs, page_size=page_size,
                           listing="complete_identity_validation"))
    report = dict(batch=meta, requests=0, total=None, list_received=0, detail_received=0, failure_count=0,
                  failure=None)
    location = "permission"
    try:
        LIVE.check("v1")

        def get_page(offset):
            nonlocal location
            location = f"list offset {offset}"
            LIVE.check("v1")
            data = client.get(list_suffix(page_size, offset))
            return data, license_info(data)

        def accept_page(total, received):
            report.update(total=total, list_received=received)

        programs, licenses, pages, total = list_programs(get_page, page_size, accept_page=accept_page)
        require(set(slugs) <= programs.keys(), "selected detail absent from listing")
        details = []
        for slug in slugs:
            location = "detail " + slug
            LIVE.check("v1")
            detail = client.get("/" + slug)
            lic = license_info(detail)
            require(all(detail.get(key) == programs[slug][key] for key in
                        ("slug", "name", "url", "updated_at", "terms", "commission", "cookie_days")
                        if key in programs[slug]), "listing/detail mismatch")
            require(detail["slug"] == slug, "detail identity mismatch")
            details.append((detail, lic))
            report["detail_received"] += 1
        when = now()
        rows = []
        fields = list_fields(programs)
        if directory:
            for slug, p in programs.items():
                if slug in slugs:
                    continue  # Verified detail also proves this directory member; one complete row.
                rows.append(list_row(p, licenses[slug], when, fields))
        for p, lic in details:
            rows.append(dict(convert(p, lic, "v1", when, True), observation_kind="detail"))
        meta.update(completed_at=when, outcome="SUCCESS",
                    list_coverage=dict(ids=list(programs), complete=True, requested="full_directory",
                                       count=len(programs), requested_count=total, failed_count=0,
                                       total=total, pages=pages),
                    detail_coverage=dict(ids=slugs, complete=True, requested=slugs, count=len(slugs),
                                         requested_count=len(slugs), failed_count=0),
                    field_coverage=dict(list=sorted(fields) if directory else [],
                                        detail=sorted(fields | COMMISSION_FIELDS
                                                      | {"payout", "approval", "refund", "restrictions"})))
        location = "validation or commit"
        result = ingest(db, LIVE, "v1", lambda: iter(rows), metadata=meta, _capture=_capture)
        report.update(result)
        report["requests"] = client.calls - start_calls
        return report
    except (Invalid, Unavailable, KeyError, IndexError, TypeError, AttributeError, OverflowError,
            OSError, sqlite3.Error) as error:
        meta.update(outcome="FAILED", completed_at=None)
        for kind in ("list_coverage", "detail_coverage"):
            if kind in meta:
                meta[kind]["complete"] = False
        # Never include an input value, response body or credential in failures.
        reason = str(error) if isinstance(error, (Invalid, Unavailable)) else "invalid Klibon schema"
        if isinstance(error, (OSError, sqlite3.Error)):
            reason = "storage failure"
        report.update(requests=client.calls - start_calls,
                      failure_count=1,
                      failure=dict(kind=type(error).__name__, location=location, reason=reason))
        raise CollectionFailure(report) from None
