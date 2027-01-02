"""OpenAffiliate REST v1 complete active directory, with separate source identity."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
import sqlite3
from uuid import uuid4

from . import sources
from .directory_http import DirectoryClient, utc_now
from .model import Invalid, TOKEN, currency, number, require, text, validate_value
from .sources import DirectoryFailure

API = "https://openaffiliate.dev/api/programs"
SOURCE = "openaffiliate-api"
VERSION = "api-v1"
API_VERSION = "1"
FIELD_COVERAGE = (
    "approval", "category", "channel", "commission", "conditions", "cookie_days", "duration",
    "event", "merchant", "payout", "program_status", "recurring", "restrictions", "signup_url",
    "tags", "updated_at", "verified", "verified_at", "website",
)
TERMS = ("commission", "recurring", "duration", "conditions", "event", "cookie_days",
         "approval", "payout", "restrictions")
MODES = ("percentage", "flat", "tiered", "hybrid", "unknown")
TYPES = ("one-time", "recurring", "tiered", "hybrid")
CONDITIONAL = re.compile(
    r"\b(?:up to|at most|as high as|maximum|between|tier(?:ed|s)?|"
    r"depending on|subject to|only|on some|provided that|if|minimum|at least)\b"
    r"|\d\s*%?\s*(?:[-–—]|\bto\b)\s*(?:[$€£]\s*)?\d"
    r"|\b(?:above|over|under|after)\s+(?:[$€£]\s*)?\d"
    r"|\d\s*\+\s*(?:sales?|referrals?|conversions?|purchases?)\b|[<>≥≤]=?\s*\d"
    r"|%\s*\+\s*(?:[$€£]\s*\d|\d+(?:\.\d+)?\s+[A-Z]{3}\b)", re.IGNORECASE,
)


def permission(*, status=False):
    return sources.check_online_grant(sources.LIVE_OPENAFFILIATE, SOURCE, VERSION, status=status)


def permission_for(grant):
    if permission() != grant:
        raise DirectoryFailure("permission", "grant_changed")


def license_info(grant):
    return dict(name=grant.license, url="https://openaffiliate.dev/about",
                attribution="OpenAffiliate https://openaffiliate.dev", changes="normalized facts")


def pick(obj, keys):
    return {key: obj[key] for key in keys if key in obj}


def aliased(obj, primary, outer, alias):
    if alias in outer:
        require(primary not in obj or obj[primary] == outer[alias], "conflicting alias")
        if primary not in obj:
            obj[primary] = outer[alias]


def known_object(value, keys, field):
    require(value is None or isinstance(value, dict), field)
    return pick(value or {}, keys)


def optional_text(value, field):
    require(value is None or isinstance(value, str) and "\0" not in value, field)
    return value


def optional_field(value, field):
    if value is None:
        return None
    if field in ("updated_at", "verified_at", "website", "signup_url"):
        optional_text(value, field)
        if not text(value):
            return None
    return validate_value(field, value)


def offer_terms(program):
    original = program.get("commission")
    terms = known_object(original, ("mode", "value", "currency", "rate", "type", "duration", "conditions"),
                         "commission")
    aliased(terms, "duration", program, "commissionDuration")
    aliased(terms, "conditions", program, "commissionConditions")
    mode, kind = terms.get("mode"), terms.get("type")
    require(mode is None or mode in MODES, "commission mode")
    require(kind is None or kind in TYPES, "commission type")
    value, code, rate = terms.get("value"), terms.get("currency"), terms.get("rate")
    if value is not None:
        number(value, "commission value")
    if code is not None:
        currency(code, "commission currency")
    if rate is not None and not isinstance(rate, str):
        # OpenAPI allows string or number; keep a stable decimal text as the rate.
        terms["rate"] = str(number(rate, "commission rate"))
    for field in ("rate", "duration", "conditions"):
        optional_text(terms.get(field), "commission " + field)
    return terms if terms or original is not None else original


def offer(program):
    return offer_terms(program)


SINGLE_PERCENT = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*%?\s*$")
SINGLE_AMOUNT = re.compile(
    r"^\s*(?:(?P<symbol>[$€£])\s*)?(?P<number>\d+(?:\.\d+)?)(?:\s*(?P<code>[A-Z]{3}))?\s*$")
SYMBOL_CURRENCY = {"€": "EUR", "£": "GBP"}  # A bare dollar sign does not identify one currency.
DOLLAR_CODES = frozenset(("USD", "CAD", "AUD", "NZD", "HKD", "SGD"))


def single_value(mode, rate, value, currency):
    """A rate text must match the structured value and any explicit currency in the agreed format."""
    if not text(rate):
        return True
    if mode == "percentage":
        match = SINGLE_PERCENT.fullmatch(rate)
        if not match:
            return False
        try:
            return Decimal(match.group(1)) == Decimal(str(value))
        except InvalidOperation:
            return False
    match = SINGLE_AMOUNT.fullmatch(rate)
    if not match:
        return False
    try:
        if Decimal(match.group("number")) != Decimal(str(value)):
            return False
    except InvalidOperation:
        return False
    code, symbol = match.group("code"), match.group("symbol")
    hinted = SYMBOL_CURRENCY.get(symbol) if symbol else None
    if code is not None:
        if code != currency or hinted is not None and hinted != code:
            return False
        # A dollar sign only corroborates the agreed compatible currency set.
        return symbol != "$" or code in DOLLAR_CODES
    if symbol == "$":
        return currency in DOLLAR_CODES
    if hinted is not None:
        return hinted == currency
    return True


def normalize_fee(offer):
    mode, rate = offer.get("mode"), offer.get("rate")
    if mode in ("tiered", "hybrid"):
        return dict(mode=mode, rate=rate) if text(rate) else None
    if mode not in ("percentage", "flat"):
        return None
    value, currency_code = offer.get("value"), offer.get("currency")
    if value is None or mode == "flat" and currency_code is None:
        return None
    terms = (rate, offer.get("conditions"))
    if offer.get("type") in ("tiered", "hybrid") or any(
        text(term) and CONDITIONAL.search(term) for term in terms
    ):
        return dict(mode="conditional", rate=rate) if text(rate) else None
    if not single_value(mode, rate, value, currency_code):
        return dict(mode="conditional", rate=rate) if text(rate) else None
    if mode == "percentage":
        return dict(mode="percent", amount=value)
    return dict(mode="fixed", amount=value, currency=currency_code)


def reinterpret(observation):
    """Recompute commission from stored raw evidence under current mapping; no stored body rewrite."""
    if observation.get("version") != VERSION:
        return {}
    stored = observation.get("commission")
    if not (isinstance(stored, dict) and stored.get("state") == "OBSERVED"):
        return {}
    raw = observation.get("raw")
    if not isinstance(raw, dict):
        return {}
    verified = observation.get("verified")
    if not (isinstance(verified, dict) and verified.get("state") == "OBSERVED" and verified.get("value") is True):
        return {}
    if "commission" not in raw:
        return {}
    offer = raw.get("commission")
    # Without a recognizable stored offer structure there is no raw evidence to re-parse;
    # keep the imported canonical field as the standard import contract requires.
    if not isinstance(offer, dict) or not any(name in offer for name in
            ("mode", "value", "currency", "rate", "type", "duration", "conditions")):
        return {}
    try:
        validated = offer_terms({"commission": offer})
    except Invalid:
        # Recognizable structure with illegal values cannot yield a definite amount.
        return {"commission": {"state": "UNKNOWN"}}
    fee = normalize_fee(validated)
    return {"commission": {"state": "OBSERVED", "value": fee} if fee else {"state": "UNKNOWN"}}


def payment(program):
    original = program.get("payout")
    payout = known_object(original, ("minimum", "currency", "methods", "frequency", "conditions"), "payout")
    aliased(payout, "methods", program, "payoutMethods")
    amount, code, methods = payout.get("minimum"), payout.get("currency"), payout.get("methods")
    if amount is not None:
        number(amount, "payout minimum")
    if code is not None:
        currency(code, "payout currency")
    if methods is not None:
        require(isinstance(methods, list) and all(map(text, methods)), "payout methods")
    for field in ("frequency", "conditions"):
        optional_text(payout.get(field), "payout " + field)
    return payout if payout or original is not None else original


def convert(program, observed_at, license):
    slug = program["slug"]
    url = API + "/" + slug
    status = program.get("status")
    require(status in (None, "active"), "directory status")
    verified = optional_field(program.get("verified"), "verified")
    cookie_days = optional_field(program.get("cookieDays"), "cookie_days")
    approval = optional_text(program.get("approval"), "approval")
    restrictions = optional_field(program.get("restrictions"), "restrictions")
    raw = pick(program, ("createdAt", "cookieDays", "approval", "approvalTime", "restrictions",
                         "statusNote", "statusCheckedAt"))
    for field in ("createdAt", "statusCheckedAt"):
        optional_field(raw.get(field), "updated_at")
    for field in ("statusNote", "approvalTime"):
        optional_text(raw.get(field), field)
    raw_offer, raw_payout = offer(program), payment(program)
    if "commission" in program or raw_offer is not None:
        raw["commission"] = raw_offer
    if "payout" in program or raw_payout is not None:
        raw["payout"] = raw_payout
    commission, payout = raw_offer or {}, raw_payout or {}
    recurring = {"one-time": False, "recurring": True}.get(commission.get("type"))
    conditions = commission.get("conditions")
    event = ("sale" if recurring is not None and text(conditions)
             and conditions.strip().casefold() == "per sale" else None)
    minimum, code = payout.get("minimum"), payout.get("currency")
    threshold = (dict(amount=minimum, currency=code) if minimum is not None and code is not None
                 and not text(payout.get("conditions")) else None)
    row = dict(source=SOURCE, source_id=slug, merchant=program.get("name"),
               source_url=url, version=VERSION, observed_at=observed_at, license=license, raw=raw,
               observation_kind="list", website=optional_field(program.get("url"), "website"),
               signup_url=optional_field(program.get("signupUrl"), "signup_url"),
               channel=optional_text(program.get("network"), "channel"),
               category=optional_text(program.get("category"), "category"),
               tags=optional_field(program.get("tags"), "tags"), verified=verified,
               updated_at=optional_field(program.get("updatedAt"), "updated_at"),
               verified_at=optional_field(program.get("lastVerifiedAt"), "verified_at"),
               commission=normalize_fee(commission), recurring=recurring, conditions=conditions,
               duration=commission.get("duration"), event=event, cookie_days=cookie_days,
               approval=approval, payout=threshold, restrictions=restrictions,
               program_status="ACTIVE" if status == "active" else None)
    require(text(row["merchant"]), "name")
    if status == "active":
        row["status_evidence"] = dict(quote=status, url=url, observed_at=observed_at, version=VERSION)
    if verified is not True:
        row.update({field: dict(state="UNKNOWN", reason="unverified") for field in TERMS})
    return row


def empty_selection(value):
    return value is None or value == [] or value == {} or value == ""


def no_effective_filter(key, value):
    # The API echoes its default sort ("relevance", per OpenAPI) even when no
    # filter was sent. Any other sort or filter value means an effective filter.
    if key == "sort" and value == "relevance":
        return True
    return empty_selection(value)


def check_paging(obj):
    for key in ("offset", "limit"):
        if key in obj and (type(obj[key]) is not int or obj[key] != 0):
            raise DirectoryFailure("pagination", "unexpected_page", 0)
    if (any(obj.get(key, False) is not False for key in ("hasMore", "hasNextPage", "truncated"))
            or any(not empty_selection(obj.get(key)) for key in ("next", "nextPage", "nextOffset", "nextCursor"))):
        raise DirectoryFailure("pagination", "partial_directory", 0)


def members(body, evidence):
    total, programs, filters = body.get("total"), body.get("programs"), body.get("filters")
    if type(total) is int and total >= 0:
        evidence["total"] = total
    if isinstance(programs, list):
        evidence["received"] = len(programs)
    else:
        raise DirectoryFailure("pagination", "invalid_directory", 0)
    known = {}
    for program in programs:
        slug = program.get("slug") if isinstance(program, dict) else None
        if isinstance(slug, str) and TOKEN.fullmatch(slug):
            known[slug] = program
    evidence["unique"] = len(known)
    if evidence["total"] is None:
        raise DirectoryFailure("pagination", "invalid_total", 0)
    if not isinstance(filters, dict) or not all(no_effective_filter(k, v) for k, v in filters.items()):
        raise DirectoryFailure("pagination", "unexpected_filters", 0)
    check_paging(body)
    if "pagination" in body:
        page = body["pagination"]
        if not isinstance(page, dict):
            raise DirectoryFailure("pagination", "invalid_pagination", 0)
        check_paging(page)
    if evidence["received"] != evidence["unique"]:
        raise DirectoryFailure("pagination", "duplicate_or_invalid_slug", 0)
    if total != evidence["received"]:
        raise DirectoryFailure("pagination", "total_mismatch", 0)
    return known


@dataclass
class Directory:
    batch: dict
    rows: list
    evidence: dict
    grant: sources.Grant


def acquire(*, attempt_id=None, batch_id=None):
    """Read and validate a complete directory without a database or detail requests."""
    started_at = utc_now()
    evidence = dict(total=None, received=0, unique=0, detail_requested=0, http=[])
    try:
        grant = permission()
        client = DirectoryClient()
        evidence["http"] = client.http
        data, observed_at = client.get(API, api_version=API_VERSION, offset=0,
                                       check_permission=lambda: permission_for(grant))
        programs = members(data, evidence)
        ids = sorted(programs)
        license = license_info(grant)
        try:
            rows = [convert(programs[slug], observed_at, license) for slug in ids]
        except Invalid:
            raise DirectoryFailure("validation", "invalid_program", 0) from None
        count = len(ids)
        batch = dict(
            batch_id=uuid4().hex if batch_id is None else batch_id,
            attempt_id=uuid4().hex if attempt_id is None else attempt_id,
            source=SOURCE, source_version=VERSION, scope_revision=1, started_at=started_at,
            completed_at=observed_at, outcome="SUCCESS",
            scope=dict(directory=True, detail_ids=[], listing="complete_identity_validation"),
            list_coverage=dict(ids=ids, complete=True, requested="full_directory", total=count,
                               count=count, requested_count=count, failed_count=0,
                               pages=[dict(offset=0, count=count)]),
            detail_coverage=dict(ids=[], complete=True, requested=[], count=0, requested_count=0, failed_count=0),
            field_coverage=dict(list=list(FIELD_COVERAGE) if ids else [], detail=[]),
        )
        return Directory(batch, rows, evidence, grant)
    except DirectoryFailure as error:
        error.evidence = evidence
        raise
    finally:
        evidence["requests"] = len(evidence["http"])
        evidence["bytes"] = sum(entry["bytes"] or 0 for entry in evidence["http"])


def persist(db, directory, *, record_success=None):
    """Write a complete directory, including exact replays, with a commit-time permission check."""
    def check_commit(_db, _result):
        if record_success is not None:
            record_success(_db, _result)
        permission_for(directory.grant)

    try:
        permission_for(directory.grant)
        return sources.ingest(db, directory.grant, VERSION, lambda: iter(directory.rows),
                              metadata=directory.batch, _before_commit=check_commit,
                              _quarantine_identity=record_success is not None)
    except DirectoryFailure as error:
        error.evidence = directory.evidence
        raise
    except Invalid as error:
        # Recheck in case ingest concurrently noticed a permission change.
        try:
            permission_for(directory.grant)
        except DirectoryFailure as denied:
            denied.evidence = directory.evidence
            raise denied from None
        reason = str(error)
        if reason.endswith(": identity conflict"):
            stage, code = "identity", "identity_conflict"
        elif reason.startswith("record "):
            stage, code = "validation", "invalid_program"
        else:
            stage, code = "commit", "invalid_batch_or_database"
    except (OSError, sqlite3.Error):
        stage, code = "commit", "storage_failure"
    failure = DirectoryFailure(stage, code)
    failure.evidence = directory.evidence
    raise failure from None


def collect(db):
    """Fetch, validate and store a complete API v1 directory."""
    directory = acquire()
    counts = persist(db, directory)
    return dict(directory.evidence, **counts, batch=directory.batch)
