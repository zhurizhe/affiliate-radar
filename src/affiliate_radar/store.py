"""One writer transaction for an entire validated batch."""
from contextlib import closing, nullcontext
import json
import os
import sqlite3
from uuid import uuid4
from pathlib import Path
from tempfile import TemporaryDirectory
from .current import current
from .model import FIELDS, Invalid, canonical, identifier, require
from .monitoring import EXTENSIONS, batch_metadata


def identity(row):
    values = [row["merchant"]]
    for key in ("channel", "market"):
        box = row[key]
        values.append(box["value"] if box["state"] == "OBSERVED" else None)
    return tuple(s.strip().casefold() if s else None for s in values)


def add(db, row):
    extra = {k: v for k, v in row.items() if k in EXTENSIONS}
    row = {k: v for k, v in row.items() if k not in EXTENSIONS}
    key = identifier(row)
    known = db.execute("SELECT merchant,channel,market FROM plans WHERE id=?", (key,)).fetchone()
    incoming = identity(row)
    if known:
        require(all(not x or not y or x == y for x, y in zip(known, incoming)), "identity conflict")
        db.execute("UPDATE plans SET channel=coalesce(channel,?), market=coalesce(market,?) WHERE id=?",
                   (*incoming[1:], key))
    else:
        db.execute("INSERT INTO plans VALUES (?,?,?,?)", (key, *incoming))
    inserted = db.execute("""
        INSERT INTO observations VALUES (?,?,?)
        ON CONFLICT(id,observed_at,body) DO NOTHING
    """, (key, row["observed_at"], canonical(row))).rowcount
    if extra:
        db.execute("INSERT OR IGNORE INTO observation_evidence VALUES (?,?,?,?)",
                   (key, row["observed_at"], canonical(row), canonical(extra)))
    return inserted


def validate_schema(db):
    expected = {"plans": [("id", 1), ("merchant", 0), ("channel", 0), ("market", 0)],
                "observations": [("id", 1), ("observed_at", 2), ("body", 3)]}
    for table, columns in expected.items():
        actual = [(row[1], row[5]) for row in db.execute("PRAGMA table_info(" + table + ")")]
        require(actual == columns, "not an AffiliateRadar database")
    links = list(db.execute("PRAGMA foreign_key_list(observations)"))
    require(any(row[2:5] == ("plans", "id", "id") for row in links), "invalid observation relation")


def backup_locked(path, backup):
    require(path.resolve() != backup.resolve(), "backup cannot be database")
    with TemporaryDirectory(dir=backup.parent) as tmp:
        staged = Path(tmp) / "backup.sqlite3"
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(staged)) as target:
                source.backup(target)
        os.link(staged, backup)


def migrate(db):
    validate_schema(db)
    version = db.execute("PRAGMA user_version").fetchone()[0]
    require(version in (0, 2, 3), "unsupported database version")
    if version == 3:
        return False
    if version == 2:
        create_event_schema(db)
        return True
    db.execute("""CREATE TABLE observation_evidence(
        id TEXT, observed_at TEXT, body TEXT, evidence TEXT,
        PRIMARY KEY(id,observed_at,body,evidence),
        FOREIGN KEY(id,observed_at,body) REFERENCES observations(id,observed_at,body)) WITHOUT ROWID""")
    db.execute("CREATE TABLE collection_batches(batch_id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    db.execute("""CREATE TABLE batch_observations(
        batch_id TEXT REFERENCES collection_batches(batch_id), id TEXT, observed_at TEXT, body TEXT,
        PRIMARY KEY(batch_id,id,observed_at,body),
        FOREIGN KEY(id,observed_at,body) REFERENCES observations(id,observed_at,body)) WITHOUT ROWID""")
    create_event_schema(db)
    return True



def create_event_schema(db):
    db.execute("""CREATE TABLE signal_revisions(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL, revision INTEGER NOT NULL,
        plan_id TEXT NOT NULL, event_time TEXT NOT NULL, content TEXT NOT NULL,
        recorded_at TEXT NOT NULL, change_kind TEXT NOT NULL, status TEXT NOT NULL, historical INTEGER NOT NULL,
        UNIQUE(event_id,revision))""")
    db.execute("CREATE INDEX signal_plan ON signal_revisions(plan_id,event_id,revision)")
    db.execute("PRAGMA user_version=3")

def write_db(path, rows, new, batch=None):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        if new:
            db.execute("""CREATE TABLE plans(
                id TEXT PRIMARY KEY, merchant TEXT NOT NULL, channel TEXT, market TEXT)""")
            db.execute("""CREATE TABLE observations(
                id TEXT REFERENCES plans(id), observed_at TEXT, body TEXT,
                PRIMARY KEY(id,observed_at,body)) WITHOUT ROWID""")
        validate_schema(db)
        old_version = db.execute("PRAGMA user_version").fetchone()[0]
        if not new and old_version in (0, 2):
            backup = path.with_name(path.name + f".v{old_version}.backup")
            if backup.exists():
                backup = backup.with_name(backup.name + "." + uuid4().hex)
            backup_locked(path, backup)
        migrate(db)
        if batch is not None:
            existing = db.execute("SELECT body FROM collection_batches WHERE batch_id=?", (batch["batch_id"],)).fetchone()
            require(existing is None or existing[0] == canonical(batch), "batch ID conflict")
            db.execute("INSERT OR IGNORE INTO collection_batches VALUES (?,?)", (batch["batch_id"], canonical(batch)))
        touched = {identifier(r) for r in rows}
        prior_latest = {key: db.execute("SELECT max(observed_at) FROM observations WHERE id=?", (key,)).fetchone()[0] for key in touched}
        trigger_times = {key: {r["observed_at"] for r in rows if identifier(r) == key} for key in touched}
        inserted = 0
        for position, row in enumerate(rows, 1):
            try:
                inserted += add(db, row)
                if batch is not None:
                    body = canonical({k: v for k, v in row.items() if k not in EXTENSIONS})
                    db.execute("INSERT OR IGNORE INTO batch_observations VALUES (?,?,?,?)",
                               (batch["batch_id"], identifier(row), row["observed_at"], body))
            except Invalid as err:
                raise Invalid(f"record {position}: {err}") from None
        from .events import revise
        revise(db, sorted(touched), prior_latest, trigger_times)
        conflicts = sum(bool(plan["conflicts"]) for plan in snapshot(db) if plan["id"] in touched)
        return {"input": len(rows), "inserted": inserted, "duplicates": len(rows) - inserted,
                "conflicts": conflicts}


def save(path, rows, *, batch=None):
    require(rows or batch is not None, "empty input")
    require(batch is not None or not any("observation_kind" in row for row in rows), "observation kind requires batch coverage")
    if batch is not None:
        batch = batch_metadata(batch)
        for row in rows:
            require(row["source"] == batch["source"], "batch source mismatch")
            kind = row.get("observation_kind")
            if kind:
                coverage = batch.get(kind + "_coverage") or {}
                require(row["source_id"] in coverage.get("ids", []), "batch observation outside coverage")
                require(kind in batch.get("field_coverage", {}), "batch field coverage missing")
                if "program_status" in row:
                    require("program_status" in batch["field_coverage"][kind], "status outside field coverage")
    if path.exists():
        return write_db(path, rows, False, batch)
    # Publish the initial database only after a successful commit, without replacing
    # a file another process may have created in the meantime.
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "new.sqlite3"
        result = write_db(staged, rows, True, batch)
        os.link(staged, path)
        return result


def snapshot(db):
    query = """SELECT body FROM observations JOIN
               (SELECT id, max(observed_at) AS observed_at FROM observations GROUP BY id)
               USING(id, observed_at)"""
    return current(json.loads(body) for body, in db.execute(query))


def history(path, *, latest=False):
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if latest:
            return snapshot(db)
        return [json.loads(body) for body, in db.execute("SELECT body FROM observations ORDER BY id,observed_at,body")]


def upgrade(path, backup):
    """Backup the locked legacy database before a reversible transactional upgrade."""
    require(path.exists(), "database does not exist")
    require(path.resolve() != backup.resolve(), "backup cannot be database")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        validate_schema(db)
        version = db.execute("PRAGMA user_version").fetchone()[0]
        require(version in (0, 2, 3), "unsupported database version")
        if version == 3:
            return {"schema_version": 3, "upgraded": False}
        backup_locked(path, backup)
        migrate(db)
        from .events import revise
        revise(db, [key for key, in db.execute("SELECT id FROM plans ORDER BY id")])
    return {"schema_version": 3, "upgraded": True}


def history_arguments(ids=None, start=None, end=None):
    from .model import TOKEN, instant
    if ids is not None:
        require(all(isinstance(key, str) and len(key.split(":")) == 2
                    and all(TOKEN.fullmatch(part) for part in key.split(":")) for key in ids), "history ID")
        ids = list(dict.fromkeys(ids))
    start = instant(start, "start") if start is not None else None
    end = instant(end, "end") if end is not None else None
    require(start is None or end is None or start < end, "history time range")
    return ids, start, end


def timeline(path, *, ids=None, start=None, end=None, _db=None):
    """Return all same-instant versions; legacy history()/snapshot() stay unchanged."""
    ids, start, end = history_arguments(ids, start, end)
    result = {"window": {"start": start, "end": end}, "rows": []}
    if _db is None and not path.exists():
        return result
    connection = nullcontext(_db) if _db is not None else closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))
    with connection as db:
        schema = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        grouped = {}
        query = "SELECT id,observed_at,body FROM observations"
        params = []
        if ids is not None:
            query += " WHERE id IN (" + ",".join("?" for _ in ids) + ")"
            params = list(ids)
        for key, time, body in db.execute(query + " ORDER BY id,observed_at,body", params):
            if (ids is not None and key not in ids) or (start and time < start) or (end and time >= end):
                continue
            observation = json.loads(body)
            extras = []
            if "observation_evidence" in schema:
                extras = [json.loads(extra) for extra, in db.execute(
                    "SELECT evidence FROM observation_evidence WHERE id=? AND observed_at=? AND body=? ORDER BY evidence",
                    (key, time, body))]
            batches = []
            if "batch_observations" in schema:
                batches = [json.loads(value) for value, in db.execute("""SELECT c.body FROM collection_batches c
                    JOIN batch_observations b USING(batch_id) WHERE b.id=? AND b.observed_at=? AND b.body=?
                    ORDER BY batch_id""", (key, time, body))]
            versions = grouped.setdefault((key, time), [])
            for extra in extras or [{}]:
                kind = extra.get("observation_kind")
                covered = sorted({field for batch in batches for field in batch.get("field_coverage", {}).get(kind, [])}) if kind else list(FIELDS) + (["program_status"] if "program_status" in extra else [])
                versions.append({"observation": observation,
                                 "program_status": extra.get("program_status", {"state": "UNKNOWN"}),
                                 "status_evidence": extra.get("status_evidence"),
                                 "observation_kind": extra.get("observation_kind", "UNKNOWN"),
                                 "field_coverage": covered, "batches": batches})
        for (key, time), versions in grouped.items():
            conflicts = []
            for field in (*FIELDS, "program_status"):
                boxes = [v["program_status"] if field == "program_status" else v["observation"][field]
                         for v in versions if field in v["field_coverage"]]
                if len({(b["state"], canonical(b.get("value"))) for b in boxes}) > 1:
                    conflicts.append(field)
            result["rows"].append({"id": key, "observed_at": time, "conflicts": conflicts,
                                   "versions": sorted(versions, key=canonical)})
    return result
