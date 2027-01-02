"""Schema 4 run records. Only a matching committed directory batch proves success."""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
import re

from . import klibon_sync, openaffiliate_api, store
from .directory_http import utc_now
from .files import decode
from .model import TOKEN, canonical, instant, require
from .monitoring import batch_metadata
from .sources import DirectoryFailure

CHANNELS = {"klibon": klibon_sync, "openaffiliate": openaffiliate_api}
PREFIX = "sync.v1.run."
IN_PROGRESS = ("PENDING", "RUNNING")
NO_ATTEMPT = ("SKIPPED", "NOT_SELECTED", "PENDING", "NOT_STARTED")
STAGES = ("permission", "request", "response", "cache", "pagination", "validation",
          "identity", "commit", "interrupted")
HTTP_FIELDS = set("offset requested_at received_at status bytes api_version date age ttl freshness".split())


def disabled_reason(adapter):
    try:
        adapter.permission(status=True)
    except DirectoryFailure as error:
        return error.failure["code"]


def result(item):
    return item.get("result", "SUCCESS") if "batch_id" in item else item["result"]


def selected(run):
    return [name for name in CHANNELS if result(run[name]) not in ("SKIPPED", "NOT_SELECTED")]


def outcome(run):
    if not run:
        return "NEVER"
    states = [result(run[name]) for name in selected(run)]
    require(states, "empty sync selection")
    if any(state in IN_PROGRESS for state in states):
        return "INCOMPLETE"
    successes = states.count("SUCCESS")
    if successes == len(states):
        return "SUCCESS"
    return "PARTIAL" if successes or "PARTIAL" in states else "FAILED"


def count(value):
    return type(value) is int and value >= 0


def check_http(items):
    require(isinstance(items, list), "sync http")
    for entry in items:
        require(isinstance(entry, dict) and entry.keys() == HTTP_FIELDS, "sync http fields")
        require(count(entry["offset"]) and instant(entry["requested_at"]) == entry["requested_at"], "sync request")
        for key in ("received_at", "date"):
            require(entry[key] is None or instant(entry[key]) == entry[key], "sync response time")
        for key in ("status", "bytes", "ttl"):
            require(entry[key] is None or count(entry[key]), "sync response count")
        age = entry["age"]
        require(age is None or count(age) or (isinstance(age, Decimal) and age >= 0), "sync age")
        require(entry["api_version"] is None or re.fullmatch(r"[0-9]{1,10}", entry["api_version"]), "sync version")
        require(entry["freshness"] in (None, "UNKNOWN", "FRESH", "STALE"), "sync freshness")


def success_batch(db, adapter, item):
    row = db.execute("SELECT body FROM collection_batches WHERE batch_id=?", (item["batch_id"],)).fetchone()
    require(row, "missing sync batch")
    batch = batch_metadata(decode(row[0]))
    require(batch["batch_id"] == item["batch_id"] and batch["attempt_id"] == item["attempt_id"]
            and batch["source"] == adapter.SOURCE and batch["source_version"] == adapter.VERSION
            and batch["scope_revision"] == 1, "sync batch mismatch")
    scope = dict(directory=True, detail_ids=[], listing="complete_identity_validation")
    if adapter is klibon_sync:
        scope["page_size"] = adapter.PAGE_SIZE
    coverage = batch["list_coverage"]
    ids = coverage["ids"]
    rejected = batch.get("rejected", [])
    partial = batch["outcome"] == "PARTIAL"
    state = result(item)
    require(state == (("PARTIAL" if ids else "FAILED") if partial else "SUCCESS"), "sync batch outcome")
    rejected_ids = [row["id"].split(":", 1)[1] for row in rejected]
    require(all(TOKEN.fullmatch(slug) for slug in rejected_ids), "sync rejected identity")
    require(batch["scope"] == scope and coverage["requested"] == "full_directory"
            and coverage["total"] == len(ids) + len(rejected) and coverage["count"] == len(ids)
            and ids == sorted(ids) and all(TOKEN.fullmatch(slug) for slug in ids)
            and batch["detail_coverage"]["ids"] == [] and batch["field_coverage"]["detail"] == []
            and "list" in batch["field_coverage"], "sync batch scope")
    stored = db.execute("SELECT id, observed_at FROM batch_observations WHERE batch_id=?",
                        (item["batch_id"],)).fetchall()
    require(sorted({key for key, _ in stored}) == [adapter.SOURCE + ":" + slug for slug in ids]
            and all(at == batch["completed_at"] for _, at in stored), "sync batch members")
    require(all(count(item[key]) for key in ("inserted", "duplicates", "conflicts"))
            and item["inserted"] + item["duplicates"] == len(ids) and item["conflicts"] <= len(ids),
            "sync write counts")
    responses = [e for e in item["http"] if e["status"] == 200]
    require(responses and responses[-1]["received_at"] == batch["completed_at"]
            and [e["offset"] for e in responses] == [p["offset"] for p in coverage["pages"]]
            and sum(p["count"] for p in coverage["pages"]) == coverage["total"],
            "sync response mismatch")
    return batch


def attempt(db, adapter, run_id, item, previous):
    """Reconstruct summaries without duplicating membership or last-success pointers."""
    state = result(item)
    if state in NO_ATTEMPT:
        if state == "SKIPPED":
            require(set(item) == {"result", "reason"} and TOKEN.fullmatch(item["reason"]), "sync skip")
        else:
            require(set(item) == {"result"}, "sync selection")
        return None
    require(state in ("SUCCESS", "FAILED", "RUNNING", "PARTIAL") and TOKEN.fullmatch(item["attempt_id"]), "sync attempt")
    summary = dict(run_id=run_id, attempt_id=item["attempt_id"], batch_id=None, source_version=adapter.VERSION,
                   scope="directory", scope_revision=1, outcome=state, observed_at=None, finished_at=None,
                   requests=None, bytes=None, total=None, received=None, unique=None, inserted=None,
                   duplicates=None, conflicts=None, list_complete=None, detail_requested=0,
                   field_coverage=None, absent_ids=None, http=None, failure=None)
    committed = "batch_id" in item
    if not committed:
        require(state != "PARTIAL" and state != "SUCCESS", "sync missing batch")
        summary["started_at"] = instant(item["started_at"])
        keys = {"result", "attempt_id", "started_at"}
        if state == "RUNNING":
            require(set(item) == keys, "sync running")
            return summary
        failure = item["failure"]
        require(set(failure) == {"stage", "code", "offset"} and failure["stage"] in STAGES
                and re.fullmatch(r"[a-zA-Z0-9_-]+", failure["code"])
                and (failure["offset"] is None or count(failure["offset"])), "sync failure")
        summary.update(failure=failure, inserted=0, duplicates=0, list_complete=False)
        keys.add("failure")
        if failure["stage"] == "interrupted":
            require(set(item) == keys, "interrupted sync")
            return summary
        require(set(item) == keys | {"finished_at", "http", "total", "received", "unique"}
                and (item["total"] is None or count(item["total"]))
                and count(item["received"]) and count(item["unique"]) and item["unique"] <= item["received"],
                "sync failure counts")
        summary.update(total=item["total"], received=item["received"], unique=item["unique"])
    check_http(item["http"])
    summary.update(finished_at=instant(item["finished_at"]), http=item["http"], requests=len(item["http"]),
                   bytes=sum(e["bytes"] or 0 for e in item["http"]))
    if committed:
        keys = {"batch_id", "attempt_id", "http", "finished_at", "inserted", "duplicates", "conflicts"}
        require(set(item) == (keys if state == "SUCCESS" else keys | {"result"}), "sync reference")
        batch = success_batch(db, adapter, item)
        ids = set(batch["list_coverage"]["ids"])
        rejected = batch.get("rejected", [])
        full = state == "SUCCESS"
        if full:
            if adapter.SOURCE in previous:
                summary["absent_ids"] = [adapter.SOURCE + ":" + slug for slug in sorted(previous[adapter.SOURCE] - ids)]
            previous[adapter.SOURCE] = ids
        summary.update({key: value for key, value in item.items() if key != "result"},
                       started_at=batch["started_at"], observed_at=batch["completed_at"],
                       total=len(ids) + len(rejected), received=len(ids) + len(rejected),
                       unique=len(ids) + len(rejected), list_complete=full,
                       field_coverage=batch["field_coverage"])
        if rejected:
            summary.update(rejected_count=len(rejected), rejected=rejected,
                           failure=dict(stage="identity", code="identity_conflict", offset=None))
    return summary


@dataclass
class History:
    number: int = 0
    run: dict = field(default_factory=dict)
    attempts: dict = field(default_factory=dict)
    successes: dict = field(default_factory=dict)

    def report(self, mode):
        now = utc_now()
        sources = []
        for name, adapter in CHANNELS.items():
            reason = disabled_reason(adapter)
            item = self.run.get(name, {"result": "NEVER"})
            last = self.successes.get(name)
            stale = None
            if last and now >= last["observed_at"]:
                age = datetime.fromisoformat(now) - datetime.fromisoformat(last["observed_at"])
                stale = age.total_seconds() >= 86400
            sources.append(dict(source=name, plan_source=adapter.SOURCE, enabled=reason is None,
                                disabled_reason=reason, result=result(item), skip_reason=item.get("reason"),
                                last_attempt=self.attempts.get(name), last_success=last, stale=stale))
        return dict(format_version=1, mode=mode, as_of=now, run_id=self.number or None,
                    selected=selected(self.run) if self.run else [], outcome=outcome(self.run), sources=sources)


def history(db):
    state = History()
    previous = {}
    seen = set()
    if "schema_meta" not in store.table_names(db):
        return state
    records = db.execute("""SELECT key,value FROM schema_meta WHERE key GLOB 'sync.*'
                            ORDER BY length(key),key""")
    for number, (key, value) in enumerate(records, 1):
        require(key == PREFIX + str(number) and outcome(state.run) != "INCOMPLETE", "sync run sequence")
        run = decode(value)
        require(isinstance(run, dict) and run.keys() == CHANNELS.keys() and canonical(run) == value,
                "invalid sync run")
        require(all(isinstance(v, dict) for v in run.values()) and selected(run), "invalid sync selection")
        for name, adapter in CHANNELS.items():
            entry = attempt(db, adapter, number, run[name], previous)
            if entry is not None:
                for uid in (entry["attempt_id"], entry["batch_id"]):
                    if uid is not None:
                        require(uid not in seen, "duplicate sync identifier")
                        seen.add(uid)
                state.attempts[name] = entry
                if entry["outcome"] == "SUCCESS":
                    state.successes[name] = entry
        state.number, state.run = number, run
    return state
