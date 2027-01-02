"""One writer transaction for an entire validated batch (Schema 4)."""
from contextlib import closing, nullcontext
import os
import sqlite3
from uuid import uuid4
from pathlib import Path
from tempfile import TemporaryDirectory
from .current import current
from .files import decode
from .model import FIELDS, Invalid, canonical, identifier, require
from .monitoring import EXTENSIONS, batch_metadata

SCHEMA_VERSION = 4
# Marker for the per-field evidence attribution rule.
RULE_VERSION = "7"
STATUS_FIELDS = ("program_status",)


def identity(row):
    values = [row["merchant"]]
    for key in ("channel", "market"):
        box = row[key]
        values.append(box["value"] if box["state"] == "OBSERVED" else None)
    return tuple(s.strip().casefold() if s else None for s in values)


def full_coverage(extra):
    fields = set(FIELDS)
    if "program_status" in extra:
        fields.add("program_status")
    return sorted(fields)


def table_names(db):
    return {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def index_names(db):
    return {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}


def columns(db, table):
    return [row[1] for row in db.execute(f"PRAGMA table_info({table})")]


def add(db, row):
    extra = {k: v for k, v in row.items() if k in EXTENSIONS}
    row = {k: v for k, v in row.items() if k not in EXTENSIONS}
    key = identifier(row)
    known = db.execute("SELECT merchant,channel,market FROM plans WHERE id=?", (key,)).fetchone()
    incoming = identity(row)
    if known:
        require(all(not x or not y or x == y for x, y in zip(known, incoming)), "identity conflict")
        channel = known[1] or incoming[1]
        market = known[2] or incoming[2]
        if (channel, market) != (known[1], known[2]):
            db.execute("UPDATE plans SET channel=?, market=? WHERE id=?", (channel, market, key))
    else:
        db.execute("INSERT INTO plans VALUES (?,?,?,?)", (key, *incoming))
    body = canonical(row)
    inserted = db.execute("""
        INSERT INTO observations VALUES (?,?,?)
        ON CONFLICT(id,observed_at,body) DO NOTHING
    """, (key, row["observed_at"], body)).rowcount
    evidence = canonical(extra) if extra else "{}"
    db.execute("INSERT OR IGNORE INTO observation_evidence VALUES (?,?,?,?)",
               (key, row["observed_at"], body, evidence))
    return inserted


def meta_value(db, key):
    if "schema_meta" not in table_names(db):
        return None
    row = db.execute("SELECT value FROM schema_meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(db, key, value):
    current_value = meta_value(db, key)
    if current_value == value:
        return
    db.execute("""INSERT INTO schema_meta(key,value) VALUES (?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (key, value))


def validate_schema(db):
    expected = {"plans": [("id", 1), ("merchant", 0), ("channel", 0), ("market", 0)],
                "observations": [("id", 1), ("observed_at", 2), ("body", 3)]}
    for table, wanted in expected.items():
        actual = [(row[1], row[5]) for row in db.execute("PRAGMA table_info(" + table + ")")]
        require(actual == wanted, "not an AffiliateRadar database")
    links = list(db.execute("PRAGMA foreign_key_list(observations)"))
    require(any(row[2:5] == ("plans", "id", "id") for row in links), "invalid observation relation")


def migrate(db):
    """Create or supplement the Schema 4 structures without resolving legacy facts."""
    db.execute("""CREATE TABLE IF NOT EXISTS observation_evidence(
        id TEXT, observed_at TEXT, body TEXT, evidence TEXT,
        PRIMARY KEY(id,observed_at,body,evidence),
        FOREIGN KEY(id,observed_at,body) REFERENCES observations(id,observed_at,body)) WITHOUT ROWID""")
    db.execute("CREATE TABLE IF NOT EXISTS collection_batches(batch_id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS batch_observations(
        batch_id TEXT REFERENCES collection_batches(batch_id), id TEXT, observed_at TEXT, body TEXT,
        PRIMARY KEY(batch_id,id,observed_at,body),
        FOREIGN KEY(id,observed_at,body) REFERENCES observations(id,observed_at,body)) WITHOUT ROWID""")
    if "signal_revisions" not in table_names(db):
        db.execute("""CREATE TABLE signal_revisions(
            seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL, revision INTEGER NOT NULL,
            plan_id TEXT NOT NULL, event_time TEXT NOT NULL, content TEXT NOT NULL,
            recorded_at TEXT NOT NULL, change_kind TEXT NOT NULL, status TEXT NOT NULL, historical INTEGER NOT NULL,
            UNIQUE(event_id,revision))""")
        db.execute("CREATE INDEX IF NOT EXISTS signal_plan ON signal_revisions(plan_id,event_id,revision)")
    db.execute("""CREATE TABLE IF NOT EXISTS schema_meta(
        key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS attribution_reviews(
        batch_id TEXT NOT NULL, id TEXT NOT NULL, observed_at TEXT NOT NULL, body TEXT NOT NULL,
        candidates TEXT NOT NULL, reason TEXT NOT NULL,
        PRIMARY KEY(batch_id,id,observed_at,body)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS observation_occurrences(
        id TEXT NOT NULL,
        observed_at TEXT NOT NULL,
        body TEXT NOT NULL,
        evidence TEXT NOT NULL,
        batch_id TEXT REFERENCES collection_batches(batch_id),
        kind TEXT NOT NULL CHECK (kind IN ('full','list','detail')),
        field_coverage TEXT NOT NULL,
        origin TEXT NOT NULL CHECK (origin IN ('direct','recovered','replayed')),
        CHECK (batch_id IS NOT NULL OR kind = 'full'),
        FOREIGN KEY (id,observed_at,body,evidence)
            REFERENCES observation_evidence(id,observed_at,body,evidence),
        FOREIGN KEY (batch_id,id,observed_at,body)
            REFERENCES batch_observations(batch_id,id,observed_at,body)
    )""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS occurrence_with_batch
        ON observation_occurrences(id,observed_at,body,evidence,kind,batch_id)
        WHERE batch_id IS NOT NULL""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS occurrence_without_batch
        ON observation_occurrences(id,observed_at,body,evidence,kind)
        WHERE batch_id IS NULL""")
    db.execute("CREATE INDEX IF NOT EXISTS occurrence_by_batch ON observation_occurrences(batch_id,id,observed_at)")


def validate_v4_structure(db):
    tables = table_names(db)
    required = {"plans", "observations", "observation_evidence", "collection_batches",
                "batch_observations", "observation_occurrences", "attribution_reviews",
                "signal_revisions", "schema_meta"}
    require(required <= tables, "incompatible schema 4 structure")
    require(columns(db, "observation_occurrences") ==
            ["id", "observed_at", "body", "evidence", "batch_id", "kind", "field_coverage", "origin"],
            "incompatible occurrence relation")
    require(columns(db, "attribution_reviews") ==
            ["batch_id", "id", "observed_at", "body", "candidates", "reason"],
            "incompatible review relation")
    require({"occurrence_with_batch", "occurrence_without_batch", "occurrence_by_batch"} <= index_names(db),
            "missing schema 4 index")


def _count(db, table):
    return str(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])


def validate_ownership(db):
    """Never derive a retraction from a lost occurrence. Reviews can stand alone."""
    for table in ("observation_occurrences", "attribution_reviews"):
        expected = meta_value(db, table + "_count")
        if expected is not None:
            require(expected == _count(db, table), "incomplete observation ownership")
    if meta_value(db, "observation_occurrences_count") is not None:
        return
    # Earlier schema-4 writers did not store counts. Check the links themselves.
    for table in ("observations", "batch_observations"):
        keys = "id,observed_at,body" if table == "observations" else "batch_id,id,observed_at,body"
        missing = db.execute(f"""SELECT {keys} FROM {table}
            EXCEPT SELECT {keys} FROM observation_occurrences
            EXCEPT SELECT {keys} FROM attribution_reviews LIMIT 1""").fetchone()
        require(not missing, "incomplete observation ownership")


def needs_rebuild(db, version):
    if version != SCHEMA_VERSION:
        return True
    validate_v4_structure(db)
    validate_ownership(db)
    # A plan may still have its first_observed row after losing another event.
    return (meta_value(db, "revision_rule") != RULE_VERSION
            or meta_value(db, "revision_count") != _count(db, "signal_revisions"))


def _record_ownership(db):
    for table in ("observation_occurrences", "attribution_reviews"):
        set_meta(db, table + "_count", _count(db, table))


def backup_locked(path, backup):
    require(path.resolve() != backup.resolve(), "backup cannot be database")
    with TemporaryDirectory(dir=backup.parent) as tmp:
        staged = Path(tmp) / "backup.sqlite3"
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(staged)) as target:
                source.backup(target)
        os.link(staged, backup)


# ---------------------------------------------------------------------------
# Legacy Schema 0/2/3 reading and evidence attribution recovery


def _plan_filter(ids):
    if ids is None:
        return "", ()
    return " WHERE id IN (" + ",".join("?" for _ in ids) + ")", tuple(ids)


def _load_base(db, ids=None):
    where, params = _plan_filter(ids)
    obs, evidence = {}, {}
    tables = table_names(db)
    if "observations" not in tables:
        return obs, evidence, set()
    for key, time, body in db.execute("SELECT id,observed_at,body FROM observations" + where +
                                      " ORDER BY id,observed_at,body", params):
        obs.setdefault((key, time), {})[body] = decode(body)
    if "observation_evidence" in tables:
        for key, time, body, ev in db.execute(
                "SELECT id,observed_at,body,evidence FROM observation_evidence" + where +
                " ORDER BY id,observed_at,body,evidence", params):
            if (key, time) in obs and body in obs[(key, time)]:
                evidence.setdefault((key, time, body), []).append((ev, decode(ev)))
    virtual = set()
    for (key, time), bodies in obs.items():
        for body in bodies:
            if not evidence.get((key, time, body)):
                evidence[(key, time, body)] = [("{}", {})]
                virtual.add((key, time, body))
    return obs, evidence, virtual


def _load_relations(db, ids=None, *, legacy=True):
    where, params = _plan_filter(ids)
    batches, links, stored = {}, {}, {}
    tables = table_names(db)
    if "collection_batches" in tables:
        by_batch = " WHERE batch_id IN (SELECT batch_id FROM batch_observations" + where + ")" if where else ""
        for batch_id, body in db.execute("SELECT batch_id, body FROM collection_batches" + by_batch +
                                         " ORDER BY batch_id", params):
            batches[batch_id] = decode(body)
    if not legacy:
        return batches, links, stored
    if "batch_observations" in tables and columns(db, "batch_observations")[:4] == ["batch_id", "id", "observed_at", "body"]:
        for batch_id, key, time, body in db.execute(
                "SELECT batch_id,id,observed_at,body FROM batch_observations" + where +
                " ORDER BY batch_id,id,observed_at,body", params):
            links.setdefault((key, time), {}).setdefault(body, set()).add(batch_id)
    if "evidence_batches" in tables:
        cols = columns(db, "evidence_batches")
        if {"batch_id", "id", "observed_at", "body", "evidence"} <= set(cols):
            for batch_id, key, time, body, ev in db.execute(
                    "SELECT batch_id,id,observed_at,body,evidence FROM evidence_batches" + where, params):
                if batch_id in batches and ev is not None:
                    stored.setdefault((key, time), {}).setdefault(body, {}).setdefault(ev, set()).add(batch_id)
    return batches, links, stored


def _load_legacy_reviews(db):
    """Frozen candidate scopes persisted by older builders, if any."""
    tables = table_names(db)
    result = {}
    if "attribution_reviews" not in tables:
        return result
    if columns(db, "attribution_reviews") != ["batch_id", "id", "observed_at", "body", "candidates", "reason"]:
        return result
    for batch_id, key, time, body, candidates, reason in db.execute(
            "SELECT batch_id,id,observed_at,body,candidates,reason FROM attribution_reviews"):
        result.setdefault((key, time), {}).setdefault(batch_id, {})[body] = {
            "candidates": decode(candidates), "reason": reason}
    return result


def _resolve_legacy(obs, evidence, virtual, batches, links, stored, frozen_reviews=None):
    occurrences, reviews = [], []

    def occurrence(key, time, body, ev, batch_id, kind, coverage):
        item = {"id": key, "observed_at": time, "body": body, "evidence": ev,
                "batch_id": batch_id, "kind": kind,
                "field_coverage": sorted(set(coverage)), "origin": "recovered"}
        return item

    def review(key, time, body, batch_id, candidates, reason):
        reviews.append({"batch_id": batch_id, "id": key, "observed_at": time, "body": body,
                        "candidates": sorted(set(candidates)), "reason": reason})

    for (key, time) in sorted(obs):
        bodies = obs[(key, time)]
        links_group = links.get((key, time), {})
        stored_group = stored.get((key, time), {})
        group_occ = []
        full_claims = set()

        def add_virtual(body):
            items = evidence.setdefault((key, time, body), [])
            if not any(ev == "{}" for ev, _ in items):
                items.append(("{}", {}))
            virtual.add((key, time, body))

        def candidates(batch_id, body):
            batch = batches.get(batch_id)
            if batch is None:
                return []
            items = evidence.get((key, time, body), [("{}", {})])
            fc = batch.get("field_coverage") or {}
            if not fc:
                result = []
                for ev, extra in items:
                    if extra.get("observation_kind") is None:
                        result.append({"ev": ev, "kind": "full",
                                       "coverage": full_coverage(extra), "extra": extra})
                if not result:
                    add_virtual(body)
                    items = evidence.get((key, time, body), [])
                    seen = set()
                    for ev, extra in items:
                        if (ev == "{}" or extra.get("observation_kind") is None) and ev not in seen:
                            seen.add(ev)
                            result.append({"ev": ev, "kind": "full",
                                           "coverage": full_coverage(extra), "extra": extra})
                return result
            source_id = key.split(":", 1)[1] if ":" in key else key
            result = []
            for kind in sorted(fc):
                if kind not in ("list", "detail"):
                    continue
                coverage = batch.get(kind + "_coverage") or {}
                ids = coverage.get("ids")
                if ids is not None and source_id not in ids:
                    continue
                fields = sorted(set(fc[kind] or []))
                for ev, extra in items:
                    if extra.get("observation_kind") == kind:
                        result.append({"ev": ev, "kind": kind, "coverage": fields, "extra": extra})
            return result

        involved = set()
        for body, batch_ids in links_group.items():
            involved.update(batch_ids)
        for body, mapping in stored_group.items():
            for ev, batch_ids in mapping.items():
                involved.update(batch_ids)
        involved &= set(batches)

        stored_by_batch = {}
        for body, mapping in stored_group.items():
            for ev, batch_ids in mapping.items():
                for batch_id in batch_ids:
                    if batch_id in involved and body in bodies:
                        stored_by_batch.setdefault(batch_id, {}).setdefault(body, set()).add(ev)

        for batch_id in sorted(involved):
            batch = batches[batch_id]
            linked = sorted({body for body, batch_ids in links_group.items()
                             if batch_id in batch_ids and body in bodies})
            if not linked:
                continue
            frozen_for_batch = (frozen_reviews or {}).get((key, time), {}).get(batch_id, {})
            cands = {}
            for body in linked:
                values = candidates(batch_id, body)
                if body in frozen_for_batch:
                    allowed = set(frozen_for_batch[body]["candidates"])
                    values = [cand for cand in values if cand["ev"] in allowed]
                cands[body] = values
            if not (batch.get("field_coverage") or {}):
                for body in linked:
                    for cand in cands[body]:
                        full_claims.add((body, cand["ev"]))
            held = {body: evs for body, evs in stored_by_batch.get(batch_id, {}).items() if body in linked}
            trusted = False
            if held and set(held) == set(linked):
                feasible = True
                kinds_by_body = {}
                for body, evs in held.items():
                    mapping = {cand["ev"]: cand for cand in cands[body]}
                    for ev in evs:
                        cand = mapping.get(ev)
                        if cand is None:
                            feasible = False
                        else:
                            kinds_by_body.setdefault(body, set()).add(cand["kind"])
                if feasible and not any(len(kinds) > 1 for kinds in kinds_by_body.values()):
                    trusted = True
            if trusted:
                for body in sorted(held):
                    mapping = {cand["ev"]: cand for cand in cands[body]}
                    for ev in sorted(held[body]):
                        cand = mapping[ev]
                        group_occ.append(occurrence(key, time, body, ev, batch_id, cand["kind"], cand["coverage"]))
                continue
            # A batch can span several times and submit several kinds on one
            # body. The scope does not require every kind at each instant.
            for body, options in cands.items():
                if len(options) == 1:
                    cand = options[0]
                    group_occ.append(occurrence(key, time, body, cand["ev"], batch_id,
                                                cand["kind"], cand["coverage"]))
                else:
                    review(key, time, body, batch_id, [cand["ev"] for cand in options],
                           "ambiguous_legacy_attribution" if options else "no_matching_evidence")
        existing = {(item["body"], item["evidence"]) for item in group_occ}
        for body in sorted(bodies):
            for ev, extra in evidence.get((key, time, body), []):
                if extra.get("observation_kind") is not None:
                    continue
                if (body, ev) in existing or (body, ev) in full_claims:
                    continue
                item = occurrence(key, time, body, ev, None, "full", full_coverage(extra))
                group_occ.append(item)
                existing.add((body, ev))
        occurrences.extend(group_occ)
    return occurrences, reviews


def resolve_legacy_and_persist(db):
    obs, evidence, virtual = _load_base(db)
    if not obs:
        return
    batches, links, stored = _load_relations(db)
    frozen = _load_legacy_reviews(db)
    occurrences, reviews = _resolve_legacy(obs, evidence, virtual, batches, links, stored, frozen)
    for key, time, body in sorted(virtual):
        db.execute("INSERT OR IGNORE INTO observation_evidence VALUES (?,?,?,?)",
                   (key, time, body, "{}"))
    _persist_relations(db, occurrences, reviews)


def _persist_relations(db, occurrences, reviews):
    db.execute("DELETE FROM observation_occurrences")
    db.execute("DELETE FROM attribution_reviews")
    for item in sorted(occurrences, key=lambda x: (x["id"], x["observed_at"], x["body"], x["evidence"],
                                                   x["kind"], "" if x["batch_id"] is None else x["batch_id"])):
        db.execute("""INSERT INTO observation_occurrences
            (id,observed_at,body,evidence,batch_id,kind,field_coverage,origin)
            VALUES (?,?,?,?,?,?,?,?)""",
                   (item["id"], item["observed_at"], item["body"], item["evidence"], item["batch_id"],
                    item["kind"], canonical(item["field_coverage"]), item["origin"]))
    for item in sorted(reviews, key=lambda x: (x["batch_id"], x["id"], x["observed_at"], x["body"])):
        db.execute("""INSERT OR REPLACE INTO attribution_reviews
            (batch_id,id,observed_at,body,candidates,reason) VALUES (?,?,?,?,?,?)""",
                   (item["batch_id"], item["id"], item["observed_at"], item["body"],
                    canonical(item["candidates"]), item["reason"]))


# ---------------------------------------------------------------------------
# Reading timelines: confirmed occurrences and unresolved attribution


def _read_v4(db, ids=None):
    where, params = _plan_filter(ids)
    occurrences = []
    for key, time, body, ev, batch_id, kind, coverage, origin in db.execute(
            "SELECT id,observed_at,body,evidence,batch_id,kind,field_coverage,origin "
            "FROM observation_occurrences" + where, params):
        occurrences.append({"id": key, "observed_at": time, "body": body, "evidence": ev,
                            "batch_id": batch_id, "kind": kind,
                            "field_coverage": decode(coverage), "origin": origin})
    reviews = []
    for batch_id, key, time, body, candidates, reason in db.execute(
            "SELECT batch_id,id,observed_at,body,candidates,reason FROM attribution_reviews" + where, params):
        reviews.append({"batch_id": batch_id, "id": key, "observed_at": time, "body": body,
                        "candidates": decode(candidates), "reason": reason})
    return occurrences, reviews


def _review_previous_rule(occurrences, reviews, evidence):
    """Undo forced cross-kind guesses from rule 4. Never expand an existing review."""
    def group(item):
        return item["id"], item["observed_at"], item["batch_id"]

    frozen = {(*group(r), r["body"]): r["candidates"] for r in reviews}
    kinds = {}
    for item in occurrences:
        if item["origin"] == "recovered":
            kinds.setdefault(group(item), set()).add(item["kind"])
    kept = []
    for item in occurrences:
        key, time, batch = group(item)
        body = item["body"]
        link = key, time, batch, body
        if (item["origin"] == "recovered" and link not in frozen
                and kinds[group(item)] == {"list", "detail"}):
            options = [(ev, extra.get("observation_kind")) for ev, extra in evidence[key, time, body]
                       if extra.get("observation_kind") in ("list", "detail")]
            if len({kind for _, kind in options}) == 2:
                frozen[link] = sorted(ev for ev, _ in options)
                reviews.append(dict(id=key, observed_at=time, body=body, batch_id=batch,
                                    candidates=frozen[link],
                                    reason="ambiguous_legacy_attribution"))
                continue
        kept.append(item)
    # Apply the same limit as a new replay, after restoring any missing reviews.
    return [o for o in kept if o["origin"] != "replayed" or
            o["evidence"] in frozen.get((*group(o), o["body"]), ())], reviews


def _batch_coverage(batch, kind, extra):
    if kind == "full":
        return full_coverage(extra)
    fc = batch.get("field_coverage") or {}
    return sorted(set(fc.get(kind) or []))


def _version_box(version, field):
    if field == "program_status":
        return version["program_status"]
    return version["observation"][field]


def _build_rows(obs, evidence, batches, occurrences, reviews):
    occ_by_group, rev_by_group = {}, {}
    for item in occurrences:
        occ_by_group.setdefault((item["id"], item["observed_at"]), []).append(item)
    for item in reviews:
        rev_by_group.setdefault((item["id"], item["observed_at"]), []).append(item)
    rows = []
    for (key, time) in sorted(obs):
        bodies = obs[(key, time)]
        group_occs = occ_by_group.get((key, time), [])
        group_reviews = rev_by_group.get((key, time), [])
        versions = []
        version_map = {}
        for body in sorted(bodies):
            observation = bodies[body]
            for ev_text, extra in evidence.get((key, time, body), [("{}", {})]):
                related = sorted([o for o in group_occs if o["body"] == body and o["evidence"] == ev_text],
                                 key=lambda o: ("" if o["batch_id"] is None else o["batch_id"],
                                                o["kind"], canonical(o["field_coverage"])))
                coverage = sorted({field for o in related for field in o["field_coverage"]})
                batch_ids = sorted({o["batch_id"] for o in related if o["batch_id"] is not None
                                    and o["batch_id"] in batches})
                unresolved = []
                for item in group_reviews:
                    if item["body"] == body and ev_text in item["candidates"]:
                        unresolved.append({"batch_id": item["batch_id"], "reason": item["reason"],
                                           "candidates": sorted(item["candidates"])})
                unresolved.sort(key=lambda x: (x["batch_id"], x["reason"], canonical(x["candidates"])))
                version = {
                    "observation": observation,
                    "program_status": extra.get("program_status", {"state": "UNKNOWN"}),
                    "status_evidence": extra.get("status_evidence"),
                    "observation_kind": extra.get("observation_kind")
                    if extra.get("observation_kind") in ("list", "detail") else "UNKNOWN",
                    "field_coverage": coverage,
                    "batches": [batches[bid] for bid in batch_ids],
                    "occurrences": [{"batch_id": o["batch_id"], "kind": o["kind"],
                                     "field_coverage": sorted(o["field_coverage"]),
                                     "origin": o["origin"]} for o in related],
                }
                if unresolved:
                    version["unresolved"] = unresolved
                versions.append(version)
                version_map[(body, ev_text)] = version
        versions.sort(key=lambda value: canonical(value))

        # Each review proves at least one submission of this body. A field
        # common to all its candidates is evidence, even alongside a direct
        # occurrence. Possible values alone never override such a fact.
        certain, pending_issue_fields = [], {}
        for review in group_reviews:
            body, batch_id = review["body"], review["batch_id"]
            require(batch_id in batches, "missing review batch")
            batch = batches[batch_id]
            options = []
            for ev in review["candidates"]:
                require((body, ev) in version_map, "missing review evidence")
                version = version_map[(body, ev)]
                extra = decode(ev)
                kind = extra.get("observation_kind", "full")
                options.append((version, _batch_coverage(batch, kind, extra)))
            for field in (*FIELDS, *STATUS_FIELDS):
                refs = [v for v, coverage in options if field in coverage]
                if not refs:
                    continue
                boxes = [_version_box(v, field) for v in refs]
                if len(refs) == len(options) and len({
                        (box["state"], canonical(box.get("value"))) for box in boxes}) == 1:
                    certain.append({"field": field, "value": boxes[0], "versions": refs})
                else:
                    pending_issue_fields.setdefault(field, set()).add(batch_id)

        conflicts = []
        for field in (*FIELDS, *STATUS_FIELDS):
            boxes = [_version_box(v, field) for v in versions if field in v["field_coverage"]]
            boxes.extend(fact["value"] for fact in certain if fact["field"] == field)
            if boxes:
                pending_issue_fields.pop(field, None)
            if len({(box["state"], canonical(box.get("value"))) for box in boxes}) > 1:
                conflicts.append(field)

        issues = [{"plan_id": key, "observed_at": time, "field": field,
                   "reason": "attribution_unresolved", "batch_ids": sorted(pending_issue_fields[field])}
                  for field in sorted(pending_issue_fields)]
        row = {"id": key, "observed_at": time, "conflicts": conflicts,
               "versions": versions, "attribution_issues": issues}
        if certain:
            row["certain"] = certain
        rows.append(row)
    return rows


def timeline(path, *, ids=None, start=None, end=None, _db=None):
    """Return same-instant versions plus unresolved attribution, inside one snapshot."""
    ids, start, end = history_arguments(ids, start, end)
    result = {"window": {"start": start, "end": end}, "rows": []}
    if _db is None and (path is None or not path.exists()):
        return result
    own = _db is None
    connection = (nullcontext(_db) if _db is not None else
                  closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)))
    with connection as db:
        if own:
            db.execute("BEGIN")
        try:
            v4 = db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            if v4:
                validate_v4_structure(db)
                validate_ownership(db)
            obs, evidence, virtual = _load_base(db, ids)
            batches, links, stored = _load_relations(db, ids, legacy=not v4)
            if v4:
                occurrences, reviews = _read_v4(db, ids)
                if meta_value(db, "revision_rule") != RULE_VERSION:
                    occurrences, reviews = _review_previous_rule(occurrences, reviews, evidence)
            else:
                frozen = _load_legacy_reviews(db)
                occurrences, reviews = _resolve_legacy(obs, evidence, virtual, batches, links, stored, frozen)
            rows = _build_rows(obs, evidence, batches, occurrences, reviews)
            result["rows"] = [row for row in rows
                              if not (start and row["observed_at"] < start)
                              and not (end and row["observed_at"] >= end)]
        finally:
            if own:
                db.rollback()
    return result


def coverage_snapshot(db):
    snapshot = {"batches": [], "links": {}}
    tables = table_names(db)
    if "collection_batches" in tables:
        snapshot["batches"] = [decode(body) for _, body in
                               db.execute("SELECT batch_id, body FROM collection_batches ORDER BY batch_id")]
    if "batch_observations" in tables:
        for batch_id, key in db.execute("SELECT batch_id, id FROM batch_observations"):
            snapshot["links"].setdefault(batch_id, set()).add(key)
    return snapshot


def all_attribution_issues(db, *, _timeline=None):
    rows = (_timeline if _timeline is not None else timeline(None, _db=db))["rows"]
    unique = {}
    for row in rows:
        for issue in row.get("attribution_issues", []):
            key = (issue["plan_id"], issue["observed_at"], issue["field"])
            if key not in unique:
                unique[key] = {"plan_id": issue["plan_id"], "observed_at": issue["observed_at"],
                               "field": issue["field"], "reason": issue["reason"],
                               "batch_ids": sorted(set(issue["batch_ids"]))}
    return [unique[key] for key in sorted(unique)]


def capture_snapshot(db):
    from .events import query
    captured = query(None, revisions=True, _db=db)
    captured["collection_snapshot"] = coverage_snapshot(db)
    captured["attribution_issues"] = all_attribution_issues(db)
    return captured


# ---------------------------------------------------------------------------
# Writer transaction and upgrade


def _prepare_rebuild(db, version):
    """Prepare backed-up data. Return whether all plans still need recomputation."""
    if version == SCHEMA_VERSION:
        gap = db.execute("""SELECT 1 FROM signal_revisions GROUP BY event_id
            HAVING min(revision) != 1 OR max(revision) != count(*) LIMIT 1""").fetchone()
        require(not gap, "incomplete revision history; restore a matching backup")
    if version != SCHEMA_VERSION:
        migrate(db)
        resolve_legacy_and_persist(db)
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    elif meta_value(db, "revision_rule") != RULE_VERSION:
        _, evidence, _ = _load_base(db)
        occurrences, reviews = _read_v4(db)
        updated, reviews = _review_previous_rule(occurrences, reviews, evidence)
        if len(updated) != len(occurrences):
            _persist_relations(db, updated, reviews)
    set_meta(db, "revision_rule", RULE_VERSION)
    set_meta(db, "legacy_attribution", "done")
    # Repair before accepting new observations. New events cannot fill a hole
    # in an older log, and superseded content cannot be invented from today's facts.
    expected = meta_value(db, "revision_count")
    if expected is not None and expected != _count(db, "signal_revisions"):
        prior = _prior_times(db)
        _revise(db, prior.keys(), prior)
        require(expected == _count(db, "signal_revisions"),
                "incomplete revision history; restore a matching backup")
        return False
    return True


def _prior_times(db, ids=None):
    where, params = _plan_filter(ids)
    return dict(db.execute("SELECT id,max(observed_at) FROM observations" + where + " GROUP BY id", params))


def _revise(db, plans, prior):
    from .events import revise
    _record_ownership(db)
    revise(db, sorted(plans), prior)
    set_meta(db, "revision_count", _count(db, "signal_revisions"))


def _partition_directory(db, rows, batch, check_source_url=False):
    """Only called inside the writer transaction, after full wire validation.

    Quarantine identity mismatches, not arbitrary validation or storage errors.
    The accepted subset and rejection evidence commit together.
    """
    accepted, rejected = [], []
    for row in rows:
        key = identifier(row)
        known = db.execute("SELECT merchant,channel,market FROM plans WHERE id=?", (key,)).fetchone()
        incoming = identity(row)
        old, new = {}, {}
        if known:
            for field, before, after in zip(("merchant", "channel", "market"), known, incoming):
                if before and after and before != after:
                    old[field], new[field] = before, after
            if check_source_url:
                for (body,) in db.execute("SELECT body FROM observations WHERE id=? ORDER BY observed_at,body", (key,)):
                    previous = decode(body)["source_url"]
                    if previous != row["source_url"]:
                        old["source_url"], new["source_url"] = previous, row["source_url"]
                        break
        if old:
            rejected.append(dict(id=key, reason="identity_conflict", old=old, new=new))
        else:
            accepted.append(row)
    if not rejected:
        return rows, batch
    coverage = dict(batch["list_coverage"], ids=sorted(row["source_id"] for row in accepted),
                    complete=False, count=len(accepted), failed_count=len(rejected))
    partial = batch_metadata(dict(batch, outcome="PARTIAL", list_coverage=coverage,
                                  rejected=sorted(rejected, key=lambda r: r["id"])))
    return accepted, partial


def write_db(path, rows, new, batch=None, _capture=None, *, _before_commit=None, _quarantine_identity=False):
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
        require(old_version in (0, 2, 3, 4), "unsupported database version")
        needs_work = needs_rebuild(db, old_version)
        if batch is not None and "collection_batches" in table_names(db):
            prior = db.execute("SELECT body FROM collection_batches WHERE batch_id=?",
                               (batch["batch_id"],)).fetchone()
            require(prior is None or prior[0] == canonical(batch), "batch ID conflict")
        if not new and needs_work:
            backup = path.with_name(path.name + f".v{old_version}.backup")
            if backup.exists():
                backup = backup.with_name(backup.name + "." + uuid4().hex)
            backup_locked(path, backup)
        recompute_all = needs_work and _prepare_rebuild(db, old_version)

        if _quarantine_identity:
            require(batch is not None and batch["outcome"] == "SUCCESS" and batch["scope"].get("listing")
                    == "complete_identity_validation", "quarantine requires a complete directory")
            rows, batch = _partition_directory(db, rows, batch, check_source_url=batch["source"] == "klibon")
        elif batch is not None and batch["outcome"] == "PARTIAL":
            # An exact replay may reference a previously committed partial batch; an
            # external import cannot manufacture new quarantine provenance.
            require(db.execute("SELECT 1 FROM collection_batches WHERE batch_id=?", (batch["batch_id"],)).fetchone(),
                    "partial batch requires sync provenance")
        preexisting_batch = False
        if batch is not None:
            existing = db.execute("SELECT body FROM collection_batches WHERE batch_id=?",
                                  (batch["batch_id"],)).fetchone()
            require(existing is None or existing[0] == canonical(batch), "batch ID conflict")
            preexisting_batch = existing is not None
            if existing is None:
                db.execute("INSERT INTO collection_batches VALUES (?,?)",
                           (batch["batch_id"], canonical(batch)))
        touched = {identifier(r) for r in rows}
        prior_latest = _prior_times(db, None if recompute_all else touched)
        plans = touched | prior_latest.keys()
        inserted = 0
        for position, row in enumerate(rows, 1):
            try:
                extra = {k: v for k, v in row.items() if k in EXTENSIONS}
                kind = extra.get("observation_kind") if extra.get("observation_kind") in ("list", "detail") else "full"
                body = canonical({k: v for k, v in row.items() if k not in EXTENSIONS})
                evidence = canonical(extra) if extra else "{}"
                key = identifier(row)
                if preexisting_batch:
                    require(bool(db.execute(
                        "SELECT 1 FROM batch_observations WHERE batch_id=? AND id=? AND observed_at=? AND body=?",
                        (batch["batch_id"], key, row["observed_at"], body)).fetchone()),
                        "replay outside batch observation")
                coverage = _batch_coverage(batch, kind, extra)
                inserted += add(db, row)
                if batch is not None:
                    db.execute("INSERT OR IGNORE INTO batch_observations VALUES (?,?,?,?)",
                               (batch["batch_id"], key, row["observed_at"], body))
                batch_id = None if batch is None else batch["batch_id"]
                if batch_id is None:
                    existing = db.execute("""SELECT field_coverage, origin FROM observation_occurrences
                        WHERE id=? AND observed_at=? AND body=? AND evidence=? AND kind=? AND batch_id IS NULL""",
                        (key, row["observed_at"], body, evidence, kind)).fetchone()
                else:
                    existing = db.execute("""SELECT field_coverage, origin FROM observation_occurrences
                        WHERE id=? AND observed_at=? AND body=? AND evidence=? AND kind=? AND batch_id=?""",
                        (key, row["observed_at"], body, evidence, kind, batch_id)).fetchone()
                if existing is not None:
                    require(decode(existing[0]) == coverage, "occurrence coverage conflict")
                else:
                    if preexisting_batch:
                        frozen = db.execute("""SELECT candidates FROM attribution_reviews
                            WHERE batch_id=? AND id=? AND observed_at=? AND body=?""",
                            (batch_id, key, row["observed_at"], body)).fetchone()
                        require(frozen is not None and evidence in decode(frozen[0]),
                                "replay outside frozen candidates")
                    origin = "replayed" if preexisting_batch else "direct"
                    db.execute("""INSERT INTO observation_occurrences
                        (id,observed_at,body,evidence,batch_id,kind,field_coverage,origin)
                        VALUES (?,?,?,?,?,?,?,?)""",
                               (key, row["observed_at"], body, evidence, batch_id, kind,
                                canonical(coverage), origin))
            except Invalid as err:
                raise Invalid(f"record {position}: {err}") from None
        _revise(db, plans, prior_latest)
        conflicts = sum(bool(plan["conflicts"]) for plan in snapshot(db, touched))
        result = {"input": len(rows), "inserted": inserted, "duplicates": len(rows) - inserted,
                  "conflicts": conflicts}
        if _quarantine_identity and batch["outcome"] == "PARTIAL":
            result.update(rejected_count=len(batch["rejected"]), rejected=batch["rejected"])
        if _capture is not None:
            _capture.update(capture_snapshot(db))
        if _before_commit is not None:
            _before_commit(db, result)
        return result


def save(path, rows, *, batch=None, _capture=None, _before_commit=None, _quarantine_identity=False):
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
    return _save_validated(path, rows, batch, _capture, _before_commit, _quarantine_identity)


def prepare_sync(path, start_run):
    """Publish the initial run with the normal schema setup, without an import."""
    return _save_validated(path, [], None, None, start_run)


def _save_validated(path, rows, batch, _capture, _before_commit, _quarantine_identity=False):
    if path.exists():
        return write_db(path, rows, False, batch, _capture, _before_commit=_before_commit, _quarantine_identity=_quarantine_identity)
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "new.sqlite3"
        result = write_db(staged, rows, True, batch, _capture, _before_commit=_before_commit, _quarantine_identity=_quarantine_identity)
        os.link(staged, path)
        return result


def snapshot(db, ids=None):
    where, params = _plan_filter(ids)
    query = """SELECT body FROM observations JOIN
               (SELECT id, max(observed_at) AS observed_at FROM observations""" + where + """ GROUP BY id)
               USING(id, observed_at)"""
    return current(decode(body) for body, in db.execute(query, params))


def history(path, *, latest=False):
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if latest:
            return snapshot(db)
        return [decode(body) for body, in db.execute("SELECT body FROM observations ORDER BY id,observed_at,body")]


def upgrade(path, backup):
    """Backup the locked legacy database before a reversible transactional upgrade."""
    require(path.exists(), "database does not exist")
    require(path.resolve() != backup.resolve(), "backup cannot be database")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        validate_schema(db)
        version = db.execute("PRAGMA user_version").fetchone()[0]
        require(version in (0, 2, 3, 4), "unsupported database version")
        if not needs_rebuild(db, version):
            return {"schema_version": SCHEMA_VERSION, "upgraded": False}
        backup_locked(path, backup)
        if _prepare_rebuild(db, version):
            prior = _prior_times(db)
            _revise(db, prior.keys(), prior)
    return {"schema_version": SCHEMA_VERSION, "upgraded": True}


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
