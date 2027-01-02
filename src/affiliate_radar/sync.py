"""Sequential directory synchronization. No argument parsing or output here."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from . import checks, store
from .directory_http import utc_now
from .model import canonical, require
from .sources import DirectoryFailure, Unavailable
from .sync_state import CHANNELS, PREFIX, History, disabled_reason, history, result, selected


@dataclass(frozen=True)
class Result:
    exit_code: int
    report: dict | None = None
    error: str | None = None


STORAGE_ERRORS = (OSError, sqlite3.Error, ValueError, KeyError, TypeError, RecursionError, OverflowError)


def snapshot(path):
    if not path.exists():
        return History()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        store.validate_schema(db)
        version = db.execute("PRAGMA user_version").fetchone()[0]
        require(version in (0, 2, 3, 4), "unsupported database version")
        if version == 4:
            store.validate_v4_structure(db)
            store.validate_ownership(db)
        return history(db)


def status(path):
    try:
        return Result(0, snapshot(Path(path).resolve()).report("status"))
    except STORAGE_ERRORS:
        return Result(3, error="unreadable_sync_state")


def save_run(db, number, run):
    key, value = PREFIX + str(number), canonical(run)
    store.set_meta(db, key, value)
    require(store.meta_value(db, key) == value, "sync state write failed")


def start_run(path, run):
    def register(db, _counts):
        nonlocal number
        old = history(db)
        interrupted = False
        for item in old.run.values():
            if result(item) == "RUNNING":
                item.update(result="FAILED", failure=dict(stage="interrupted", code="interrupted", offset=None))
                interrupted = True
            elif result(item) == "PENDING":
                item["result"] = "NOT_STARTED"
                interrupted = True
        if interrupted:
            save_run(db, old.number, old.run)
        number = old.number + 1
        save_run(db, number, run)

    number = None
    store.prepare_sync(path, register)
    return number


@contextmanager
def writer(path):
    # A lost database must not silently become a new run.
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db


def transition(db, number, run, name, entry):
    key = PREFIX + str(number)
    require(store.meta_value(db, key) == canonical(run)
            and store.meta_value(db, PREFIX + str(number + 1)) is None, "sync run changed")
    updated = dict(run, **{name: entry})
    save_run(db, number, updated)
    return updated


def execute_source(path, number, run, name):
    adapter = CHANNELS[name]
    started = dict(result="RUNNING", attempt_id=uuid4().hex, started_at=utc_now())
    with writer(path) as db:
        run = transition(db, number, run, name, started)

    committed = None

    def record_success(db, counts):
        nonlocal committed
        reference = dict(batch_id=directory.batch["batch_id"], attempt_id=started["attempt_id"],
                         http=directory.evidence["http"], finished_at=utc_now(),
                         inserted=counts["inserted"], duplicates=counts["duplicates"], conflicts=counts["conflicts"])
        if counts.get("rejected_count"):
            reference["result"] = "PARTIAL" if counts["input"] else "FAILED"
        committed = transition(db, number, run, name, reference)

    try:
        directory = adapter.acquire(attempt_id=started["attempt_id"])
        directory.batch["started_at"] = started["started_at"]
        adapter.persist(path, directory, record_success=record_success)
        require(committed is not None, "missing sync reference")
        return committed
    except DirectoryFailure as error:
        evidence = error.evidence
        failure = dict(started, result="FAILED", finished_at=utc_now(), failure=error.failure,
                       total=evidence["total"], received=evidence["received"], unique=evidence["unique"],
                       http=evidence["http"])
        with writer(path) as db:
            # A commit can succeed even if the caller subsequently sees an error.
            if committed is not None and store.meta_value(db, PREFIX + str(number)) == canonical(committed):
                current = history(db)
                require(current.number == number, "sync run changed")
                return current.run
            return transition(db, number, run, name, failure)


def synchronize(path, source=None):
    if os.getenv("RADAR_OFFLINE") == "1":
        return Result(2, error="offline")
    if source is not None and source not in CHANNELS:
        return Result(2, error="unknown_source")
    run = {}
    for name, adapter in CHANNELS.items():
        if source is not None and name != source:
            run[name] = dict(result="NOT_SELECTED")
            continue
        reason = disabled_reason(adapter)
        if reason and source is not None:
            return Result(2, error=reason)
        run[name] = dict(result="SKIPPED", reason=reason) if reason else dict(result="PENDING")
    names = selected(run)
    if not names:
        return Result(2, error="no_enabled_source")

    try:
        path = Path(path).resolve()
        with checks.locked(path.with_name(path.name + ".sync.lock")):
            require(not path.exists() or path.stat().st_nlink == 1, "ambiguous database path")
            number = start_run(path, run)
            for name in names:
                try:
                    run = execute_source(path, number, run, name)
                except STORAGE_ERRORS:
                    # Stop requests. Only the committed snapshot can resolve the outcome.
                    break
            current = snapshot(path)
            require(current.number == number, "sync run changed")
            report = current.report("sync")
            return Result(0 if report["outcome"] == "SUCCESS" else 3, report)
    except Unavailable:
        return Result(3, error="sync_busy")
    except STORAGE_ERRORS:
        return Result(3, error="sync_storage_failure")
