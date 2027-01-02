"""Single-shot local checks: immutable rules, process lock, recoverable report publication."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import os
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile
from uuid import uuid4

from . import events, klibon, signals
from .files import decode, read_file
from .model import Invalid, TOKEN, canonical, require
from .sources import Unavailable
from .store import capture_snapshot, save, upgrade


class CheckFailure(Unavailable):
    def __init__(self, report):
        self.report = report
        super().__init__("check failed; success position unchanged")


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def default_state():
    return {"format_version": 1, "database": None, "rules": {}}


def read_json(path):
    try:
        return decode(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        raise Invalid("unreadable check configuration") from None


def specification(value):
    require(isinstance(value, dict) and not set(value).difference({"rules", "collection"}), "check specification")
    rules = signals.normalize_rules(value.get("rules", {}))
    collection = value.get("collection", {"kind": "database"})
    require(isinstance(collection, dict), "check collection")
    kind = collection.get("kind")
    require(kind in ("database", "file", "klibon"), "check collection kind")
    allowed = {"kind", "scope"} | ({"complete"} if kind == "file" else
              {"directory", "slugs", "page_size", "scope_revision"} if kind == "klibon" else set())
    require(not set(collection).difference(allowed), "check collection fields")
    scope = collection.get("scope", {"database": "all_local_observations"} if kind == "database" else None)
    require(isinstance(scope, dict) and scope, "check explicit collection scope")
    result = dict(kind=kind, scope=scope)
    if kind == "file":
        require(type(collection.get("complete", False)) is bool, "file completeness")
        result["complete"] = collection.get("complete", False)
    if kind == "klibon":
        slugs = collection.get("slugs", [])
        require(isinstance(slugs, list) and all(isinstance(s, str) and TOKEN.fullmatch(s) for s in slugs), "check slugs")
        directory, size, revision = (collection.get("directory", False), collection.get("page_size", 100),
                                     collection.get("scope_revision", 1))
        require(type(directory) is bool and (directory or slugs), "check Klibon range")
        require(type(size) is int and 1 <= size <= 100 and type(revision) is int and revision > 0, "check Klibon pagination")
        result.update(directory=directory, slugs=sorted(set(slugs)), page_size=size, scope_revision=revision)
    # Reject secrets/unsafe links and invalid JSON through existing metadata checks.
    from .model import check_metadata, check_links
    check_metadata(result)
    check_links(result)
    canonical(result)
    return dict(rules=rules, collection=result)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_json(path, value, *, replace=False):
    """Fully durable file before exposing its name; reports never overwrite."""
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(canonical(value) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(tmp, path)
        else:
            os.link(tmp, path)
        sync_directory(path.parent)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def save_rule(path, name, revision, value):
    require(isinstance(name, str) and TOKEN.fullmatch(name), "rule name")
    require(type(revision) is int and revision > 0, "saved rule revision")
    rule = dict(format_version=1, name=name, revision=revision, **specification(value))
    rule["fingerprint"] = digest(rule)
    require(not path.exists(), "saved rule output already exists")
    atomic_json(path, rule)
    return rule


def load_rule(path):
    rule = read_json(path)
    require(isinstance(rule, dict) and set(rule) == {"format_version", "name", "revision", "rules", "collection", "fingerprint"}, "saved rule format")
    require(rule["format_version"] == 1 and type(rule["revision"]) is int and rule["revision"] > 0
            and isinstance(rule["name"], str) and TOKEN.fullmatch(rule["name"]), "saved rule identity")
    expected = dict(format_version=1, name=rule["name"], revision=rule["revision"],
                    **specification({"rules": rule["rules"], "collection": rule["collection"]}))
    require(digest(expected) == rule["fingerprint"], "saved rule fingerprint")
    return rule


@contextmanager
def locked(path):
    # Keep the lock inode: unlinking it would let two processes lock different files.
    with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR, 0o600), "a+") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Unavailable("check already running") from None
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def identity(db):
    stat = db.stat()
    return dict(path=str(db.resolve()), device=stat.st_dev, inode=stat.st_ino)


def publish(pending_path, state_path, output, pending, state):
    require(pending["output"] == str(output.resolve()), "retry pending check with its original output")
    require(digest(state) in (pending["before"], digest(pending["next_state"])), "pending state conflict")
    if output.exists():
        require(read_json(output) == pending["report"], "existing report conflicts with pending check")
        sync_directory(output.parent)
    else:
        atomic_json(output, pending["report"])
    atomic_json(state_path, pending["next_state"], replace=True)
    pending_path.unlink()
    sync_directory(pending_path.parent)
    return pending["report"]


def acquire(db, collection, input_path, batch_path, online, client):
    """Collect the member manifest together with a revision snapshot from one consistent view."""
    kind = collection["kind"]
    captured = {}
    if kind == "file":
        rows = read_file(input_path)
        meta = read_json(batch_path) if batch_path else None
        result = save(db, rows, batch=meta, _capture=captured)
        ids = sorted({row["source"] + ":" + row["source_id"] for row in rows})
        sources = {row["source"] for row in rows}
        complete = collection["complete"]
        scope = collection
        if meta:
            sources.add(meta["source"])
            scope = dict(collection=collection, source=meta["source"], scope=meta["scope"], scope_revision=meta["scope_revision"])
            list_coverage = meta.get("list_coverage") or {}
            if meta.get("outcome") == "PARTIAL":
                complete = False
            elif list_coverage.get("complete"):
                ids = sorted(meta["source"] + ":" + key for key in list_coverage["ids"])
                complete = True
        return result, ids, complete, scope, captured, sorted(sources)
    if kind == "klibon":
        if not online:
            raise Unavailable("Klibon requires explicit --online for this check")
        result = klibon.collect(db, **{key: collection[key] for key in ("directory", "slugs", "page_size", "scope_revision")},
                                client=client, _capture=captured)
        if collection["directory"]:
            ids = sorted("klibon:" + key for key in result["batch"]["list_coverage"]["ids"])
        else:
            ids = sorted("klibon:" + key for key in collection["slugs"])
        return result, ids, True, collection, captured, ["klibon"]
    if not db.exists():
        raise Unavailable("check database does not exist")
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        # Members and revisions come from one read transaction, so a plan committed
        # concurrently is either in both or in neither.
        conn.execute("BEGIN")
        try:
            ids = [key for key, in conn.execute("SELECT id FROM plans ORDER BY id")]
            captured = capture_snapshot(conn)
        finally:
            conn.rollback()
    return None, ids, False, collection, captured, sorted({key.split(":", 1)[0] for key in ids})


def check_coverage(captured, rule, tracked):
    coverage = signals.coverage_from_snapshot(captured.get("collection_snapshot", {}), rule["rules"])
    coverage["attribution_issues"] = signals.filter_issues(
        captured.get("attribution_issues", []), rule["rules"], ids=set(tracked))
    return coverage


def check(db, rule_path, state_path, output, *, input_path=None, batch_path=None, online=False, client=None):
    rule = load_rule(rule_path)
    kind = rule["collection"]["kind"]
    require(kind == "file" or input_path is None and batch_path is None, "input requires file rule")
    if kind == "file":
        require(input_path is not None, "file rule requires input")
    if online:
        require(kind == "klibon", "online requires Klibon rule")
    key = rule["name"] + ":" + str(rule["revision"])
    pending_path = state_path.with_name(state_path.name + ".pending")
    lock_path = state_path.with_name(state_path.name + ".lock")
    protected = [db, rule_path, state_path, pending_path, lock_path]
    require(len({p.resolve() for p in protected}) == len(protected), "check paths must differ")
    require(output.resolve() not in {p.resolve() for p in protected + [p for p in (input_path, batch_path) if p]}, "report path conflicts with input or state")
    if not pending_path.exists():
        require(not output.exists(), "check output already exists")
    previous_success = None
    try:
        with locked(lock_path):
            state = read_json(state_path) if state_path.exists() else default_state()
            require(isinstance(state, dict) and state.get("format_version") == 1 and isinstance(state.get("rules"), dict), "check state format")
            entry = state["rules"].get(key)
            if entry:
                previous_success = entry["last_success_at"]
                require(entry["fingerprint"] == rule["fingerprint"], "saved rule changed without new revision")
            if state["database"] is not None:
                require(db.exists() and identity(db) == state["database"], "check database identity changed or missing")
            if pending_path.exists():
                pending = read_json(pending_path)
                require(pending["rule_key"] == key and pending["fingerprint"] == rule["fingerprint"], "pending check belongs to another rule")
                require(db.exists() and identity(db) == pending["next_state"]["database"], "pending database identity changed")
                return publish(pending_path, state_path, output, pending, state)
            require(not output.exists(), "check output already exists")
            if rule["collection"]["kind"] == "database":
                require(db.exists(), "check database does not exist")
            if db.exists():
                # Upgrade a legacy database before recording a stable revision cursor; original bodies stay immutable.
                upgrade(db, db.with_name(db.name + ".check-backup-" + uuid4().hex))
            _, members, complete, scope, revision_log, declared_sources = acquire(
                db, rule["collection"], input_path, batch_path, online, client)
            high = revision_log["last_seq"]
            cursor = entry["last_seq"] if entry else 0
            require(high >= cursor, "check position exceeds database history")
            latest = {}
            for row in revision_log["rows"]:
                latest[row["event_id"]] = dict(row, status=row.get("conclusion_status", row["status"]))
            current_members = set(members)
            current_sources = set(declared_sources)
            scope_hash = digest(scope)
            if entry is None:
                baseline_reason, full_baseline = "first_check", True
            elif entry["scope"] != scope_hash:
                baseline_reason, full_baseline = "scope_changed", True
            else:
                full_baseline = False
                previous_tracked = set(entry.get("tracked", entry["members"]))
                previous_sources = set(entry["sources"])
                collection = rule["collection"]
                if (collection["kind"] == "klibon" and collection.get("directory") is True
                        and entry.get("last_success_at") and entry["members"] == []
                        and not previous_tracked and not previous_sources):
                    # Older writers inferred sources from the empty member list.  The stored
                    # successful empty directory proves the same Klibon source was checked.
                    previous_sources = {"klibon"}
                new_sources = current_sources - previous_sources
                new_members = current_members - previous_tracked
                baseline_reason = "source_expansion" if new_sources else None
            old_matches = {} if full_baseline else dict(entry["matched"])
            matched = dict(old_matches)
            chosen, retracted_rows = [], []
            if full_baseline:
                tracked = current_members
                chosen = [row for row in latest.values()
                          if row["status"] == "active" and row["event"]["plan_id"] in current_members]
            else:
                tracked = current_members | previous_tracked
                for row in latest.values():
                    plan_id = row["event"]["plan_id"]
                    if plan_id not in tracked:
                        continue
                    if row["status"] == "active":
                        if row["seq"] <= cursor:
                            # A plan newly entering the monitored manifest has pre-existing stock history.
                            if plan_id in new_members:
                                chosen.append(row)
                            continue
                        chosen.append(row)
                    elif (row["status"] == "retracted" and row["seq"] > cursor
                          and row["event_id"] in old_matches):
                        matched[row["event_id"]] = False
                        retracted_rows.append(dict(
                            event_id=row["event_id"], revision=row["revision"], seq=row["seq"],
                            plan_id=plan_id, status="retracted", change_kind=row["change_kind"],
                            previous_match=bool(old_matches[row["event_id"]]),
                            recorded_at=row["recorded_at"], event=row["event"],
                            retraction=row["event"].get("retraction")))
            chosen.sort(key=lambda row: (row["event"]["observed_at"], row["event_id"]))
            retracted_rows.sort(key=lambda row: row["seq"])
            assessed = signals.evaluate(chosen, rule["rules"])
            baseline_rows, new_rows, revision_rows, insufficient, report_rows = [], [], [], [], []
            for row in assessed["rows"]:
                eid = row["event_id"]
                row["previous_match"] = bool(old_matches.get(eid))
                matched[eid] = row["status"] == "MATCH"
                plan_id = row["event"]["plan_id"]
                source = plan_id.split(":", 1)[0]
                if full_baseline:
                    is_baseline = True
                else:
                    is_baseline = (source in new_sources or
                                   (plan_id in new_members and row["seq"] <= cursor))
                if is_baseline:
                    baseline_rows.append(row)
                    continue
                report_rows.append(row)
                if row["historical"] or row["revision"] > 1 or row["change_kind"] != "created":
                    revision_rows.append(row)
                else:
                    new_rows.append(row)
                if row["status"] in ("INCOMPARABLE", "SCOPE_REVIEW"):
                    insufficient.append(row)
            summary = signals.summarize(report_rows)
            outcome = "BASELINE" if full_baseline or (not report_rows and baseline_rows) else summary["outcome"]
            completed_at = now()
            report = dict(
                format_version=1, report_id=uuid4().hex, rule=rule,
                outcome=outcome, baseline_reason=baseline_reason,
                baseline=baseline_rows, new_events=new_rows,
                historical_revisions=revision_rows, retracted=retracted_rows,
                evidence_insufficient=insufficient,
                event_counts=summary["event_counts"], plan_counts=summary["plan_counts"],
                absence=dict(state="OBSERVED" if complete and entry is not None and not full_baseline else "UNKNOWN",
                             ids=sorted(set(entry["members"]) - current_members)
                                 if complete and entry is not None and not full_baseline else []),
                collection=rule["collection"], collection_failures=[],
                previous_success_at=previous_success, successful_at=completed_at,
                from_seq=cursor, through_seq=high,
                coverage=check_coverage(revision_log, rule, tracked))
            next_state = decode(canonical(state))
            next_state["database"] = identity(db)
            next_state["rules"][key] = dict(
                fingerprint=rule["fingerprint"], last_seq=high, last_success_at=completed_at,
                scope=scope_hash,
                sources=sorted(current_sources if full_baseline else current_sources | previous_sources),
                members=sorted(current_members),
                tracked=sorted(tracked),
                matched=matched, last_report=str(output.resolve()))
            pending = dict(rule_key=key, fingerprint=rule["fingerprint"], output=str(output.resolve()),
                           report=report, before=digest(state), next_state=next_state)
            atomic_json(pending_path, pending)
            return publish(pending_path, state_path, output, pending, state)
    except (Invalid, Unavailable, OSError, sqlite3.Error, KeyError, TypeError, ValueError) as error:
        if previous_success is None and state_path.exists():
            try:
                saved = read_json(state_path)
                saved_entry = saved.get("rules", {}).get(key) if isinstance(saved, dict) and isinstance(saved.get("rules"), dict) else None
                if isinstance(saved_entry, dict):
                    previous_success = saved_entry.get("last_success_at")
            except Invalid:
                pass
        reason = str(error) if isinstance(error, (Invalid, Unavailable)) else "check storage or configuration failure"
        raise CheckFailure(dict(
            outcome="FAILED", rule_name=rule["name"], rule_revision=rule["revision"],
            previous_success_at=previous_success, failed_at=now(),
            success_position_advanced=False, failure=reason,
            collection_failures=[error.report] if isinstance(error, klibon.CollectionFailure) else [])) from None
