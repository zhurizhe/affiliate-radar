"""Complete Klibon v1 directory adapter for sync."""
from dataclasses import dataclass
import sqlite3
from uuid import uuid4

from . import klibon, sources
from .directory_http import DirectoryClient, utc_now
from .files import decode
from .model import Invalid, TOKEN, currency, number, require
from .sources import DirectoryFailure

SOURCE = "klibon"
VERSION = "v1"
PAGE_SIZE = 100
MAX_PAGES = 100
COMMISSION_KEYS = ("type", "percent", "amount", "currency", "recurring", "duration_months")


def permission(*, status=False):
    grant = sources.check_online_grant(sources.LIVE, SOURCE, VERSION, status=status)
    if grant.license != "CC-BY-4.0":
        raise DirectoryFailure("permission", "grant_mismatch")
    return grant


def permission_for(grant):
    if permission() != grant:
        raise DirectoryFailure("permission", "grant_changed")


def page_license(data, offset):
    try:
        license = data["license"]
        require(isinstance(license["attribution"], str), "Klibon attribution")
        return klibon.license_info(data)
    except (Invalid, KeyError, TypeError):
        raise DirectoryFailure("permission", "unexpected_license", offset) from None


def directory_row(program, license, observed_at, fields):
    for key in ("category", "website", "join_url", "updated_at"):
        require(program.get(key) is None or isinstance(program[key], str), key)
    days = program.get("cookie_days")
    require(days is None or (type(days) is int and days >= 0), "cookie_days")
    if "commission" in fields:
        raw = program["commission"]
        require(isinstance(raw, dict) and isinstance(program["terms"], str), "commission or terms")
        commission = {key: raw[key] for key in COMMISSION_KEYS if key in raw}
        if commission.get("percent") is not None:
            number(commission["percent"], "commission percent")
        if commission.get("currency") is not None:
            currency(commission["currency"], "commission currency")
        for key in ("amount", "duration_months"):
            value = commission.get(key)
            require(value is None or (type(value) is int and value >= 0), key)
        recurring = commission.get("recurring")
        require(recurring is None or type(recurring) is bool, "recurring")
        program = dict(program, commission=commission)
    return klibon.list_row(program, license, observed_at, fields)


@dataclass
class Directory:
    batch: dict
    rows: list
    evidence: dict
    grant: sources.Grant


def acquire(*, attempt_id=None, batch_id=None):
    """Acquire the directory and validated range evidence without a database."""
    started_at = utc_now()
    evidence = dict(total=None, received=0, unique=0, detail_requested=0, http=[])
    seen = set()
    observed_at = None
    current_offset = None
    try:
        grant = permission()
        client = DirectoryClient()
        evidence["http"] = client.http

        def check_permission():
            permission_for(grant)

        def get_page(offset):
            nonlocal current_offset, observed_at
            current_offset = offset
            url = klibon.API + klibon.list_suffix(PAGE_SIZE, offset)
            data, observed_at = client.get(url, offset=offset, check_permission=check_permission)
            total = data.get("total")
            if evidence["total"] is None and type(total) is int and total >= 0:
                evidence["total"] = total
            programs = data.get("programs")
            if isinstance(programs, list):
                evidence["received"] += len(programs)
                for program in programs:
                    slug = program.get("slug") if isinstance(program, dict) else None
                    if isinstance(slug, str) and TOKEN.fullmatch(slug):
                        seen.add(slug)
                evidence["unique"] = len(seen)
            if offset == 0 and evidence["total"] is not None and evidence["total"] > PAGE_SIZE * MAX_PAGES:
                raise DirectoryFailure("pagination", "too_many_pages", offset)
            limit = data.get("limit", PAGE_SIZE)
            if type(limit) is not int or limit != PAGE_SIZE:
                raise DirectoryFailure("pagination", "unexpected_limit", offset)
            check_permission()
            return data, page_license(data, offset)

        try:
            programs, licenses, pages, count = klibon.list_programs(get_page, PAGE_SIZE, exact_page_size=True)
        except (Invalid, KeyError, TypeError):
            raise DirectoryFailure("pagination", "invalid_page", current_offset) from None

        ids = sorted(programs)
        try:
            fields = klibon.list_fields(programs)
            rows = [directory_row(programs[slug], licenses[slug], observed_at, fields) for slug in ids]
        except (Invalid, KeyError, TypeError):
            raise DirectoryFailure("validation", "invalid_program") from None
        batch = dict(
            batch_id=uuid4().hex if batch_id is None else batch_id,
            attempt_id=uuid4().hex if attempt_id is None else attempt_id,
            source=SOURCE, source_version=VERSION, scope_revision=1, started_at=started_at,
            completed_at=observed_at, outcome="SUCCESS",
            scope=dict(directory=True, detail_ids=[], page_size=PAGE_SIZE, listing="complete_identity_validation"),
            list_coverage=dict(ids=ids, complete=True, requested="full_directory", total=count,
                               count=count, requested_count=count, failed_count=0, pages=pages),
            detail_coverage=dict(ids=[], complete=True, requested=[], count=0, requested_count=0, failed_count=0),
            field_coverage=dict(list=sorted(fields) if ids else [], detail=[]),
        )
        return Directory(batch, rows, evidence, grant)
    except DirectoryFailure as error:
        error.evidence = evidence
        raise
    finally:
        evidence["requests"] = len(evidence["http"])
        evidence["bytes"] = sum(entry["bytes"] or 0 for entry in evidence["http"])


def persist(db, directory, *, record_success=None):
    """Write observations and range in one transaction with final permission and identity checks."""
    urls = {f"{SOURCE}:{row['source_id']}": row["source_url"] for row in directory.rows}

    def check_commit(connection, _result):
        # Use the existing source URL evidence while the write transaction is locked.
        previous = connection.execute("""SELECT existing.id, existing.body
            FROM batch_observations AS incoming
            JOIN observations AS existing ON existing.id=incoming.id
            WHERE incoming.batch_id=? AND existing.body<>incoming.body""",
            (directory.batch["batch_id"],))
        if any(decode(body)["source_url"] != urls[key] for key, body in previous):
            raise DirectoryFailure("identity", "identity_conflict")
        if record_success is not None:
            record_success(connection, _result)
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
    except (OSError, sqlite3.Error, ValueError, KeyError):
        stage, code = "commit", "storage_failure"
    failure = DirectoryFailure(stage, code)
    failure.evidence = directory.evidence
    raise failure from None


def collect(db):
    """Fetch and store a full directory using the sync adapter boundary."""
    directory = acquire()
    counts = persist(db, directory)
    return dict(directory.evidence, **counts, batch=directory.batch)
