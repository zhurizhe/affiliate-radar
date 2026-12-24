"""One writer transaction for an entire validated batch (Schema 4)."""
from contextlib import closing, nullcontext
from itertools import product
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
RULE_VERSION = "4"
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


def missing_revisions(db):
    """Plans with stored observations but no revision log yet."""
    if "signal_revisions" not in table_names(db):
        return {key for key, in db.execute("SELECT DISTINCT id FROM observations")}
    return {key for key, in db.execute("""SELECT p.id FROM plans p
        WHERE EXISTS (SELECT 1 FROM observations o WHERE o.id=p.id)
          AND NOT EXISTS (SELECT 1 FROM signal_revisions r WHERE r.plan_id=p.id)""")}


def revise_missing(db, missing):
    from .events import revise
    prior = {key: db.execute("SELECT max(observed_at) FROM observations WHERE id=?", (key,)).fetchone()[0]
             for key in missing}
    revise(db, sorted(missing), prior, {key: set() for key in missing})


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


def _load_base(db):
    obs, evidence = {}, {}
    tables = table_names(db)
    if "observations" not in tables:
        return obs, evidence, set()
    for key, time, body in db.execute("SELECT id,observed_at,body FROM observations ORDER BY id,observed_at,body"):
        obs.setdefault((key, time), {})[body] = decode(body)
    if "observation_evidence" in tables:
        for key, time, body, ev in db.execute(
                "SELECT id,observed_at,body,evidence FROM observation_evidence ORDER BY id,observed_at,body,evidence"):
            if (key, time) in obs and body in obs[(key, time)]:
                evidence.setdefault((key, time, body), []).append((ev, decode(ev)))
    virtual = set()
    for (key, time), bodies in obs.items():
        for body in bodies:
            if not evidence.get((key, time, body)):
                evidence[(key, time, body)] = [("{}", {})]
                virtual.add((key, time, body))
    return obs, evidence, virtual


def _load_relations(db):
    batches, links, stored = {}, {}, {}
    tables = table_names(db)
    if "collection_batches" in tables:
        for batch_id, body in db.execute("SELECT batch_id, body FROM collection_batches ORDER BY batch_id"):
            batches[batch_id] = decode(body)
    if "batch_observations" in tables and columns(db, "batch_observations")[:4] == ["batch_id", "id", "observed_at", "body"]:
        for batch_id, key, time, body in db.execute(
                "SELECT batch_id,id,observed_at,body FROM batch_observations ORDER BY batch_id,id,observed_at,body"):
            links.setdefault((key, time), {}).setdefault(body, set()).add(batch_id)
    if "evidence_batches" in tables:
        cols = columns(db, "evidence_batches")
        if {"batch_id", "id", "observed_at", "body", "evidence"} <= set(cols):
            for batch_id, key, time, body, ev in db.execute(
                    "SELECT batch_id,id,observed_at,body,evidence FROM evidence_batches"):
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
            if any(not cands[body] for body in linked):
                for body in linked:
                    values = sorted({cand["ev"] for cand in cands[body]})
                    review(key, time, body, batch_id, values,
                           "ambiguous_legacy_attribution" if values else "no_matching_evidence")
                continue
            combos = [tuple(zip(linked, pick)) for pick in product(*[cands[body] for body in linked])]
            fc = batch.get("field_coverage") or {}
            declared = set(fc) if fc else {"full"}
            valid = [combo for combo in combos if declared <= {cand["kind"] for _, cand in combo}]
            options = valid or combos
            unique = {}
            for combo in options:
                identity_key = tuple((body, cand["ev"], cand["kind"]) for body, cand in combo)
                unique[identity_key] = combo
            if len(unique) == 1:
                combo = next(iter(unique.values()))
                for body, cand in combo:
                    group_occ.append(occurrence(key, time, body, cand["ev"], batch_id,
                                                cand["kind"], cand["coverage"]))
            else:
                for body in linked:
                    values = sorted({cand["ev"] for cand in cands[body]})
                    review(key, time, body, batch_id, values,
                           "ambiguous_legacy_attribution" if values else "no_matching_evidence")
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

        # Build feasible attribution analysis from frozen reviews per batch.
        analyses = {}
        reviews_by_batch = {}
        for item in group_reviews:
            reviews_by_batch.setdefault(item["batch_id"], []).append(item)
        for batch_id in sorted(reviews_by_batch):
            batch = batches.get(batch_id)
            if batch is None:
                continue
            choices = {}
            ok = True
            for item in reviews_by_batch[batch_id]:
                body = item["body"]
                ev_lookup = {ev: extra for ev, extra in evidence.get((key, time, body), [])}
                options = []
                for ev_text in sorted(set(item["candidates"])):
                    if ev_text not in ev_lookup:
                        continue
                    extra = ev_lookup[ev_text]
                    kind = extra.get("observation_kind") if extra.get("observation_kind") in ("list", "detail") else "full"
                    options.append((ev_text, kind, _batch_coverage(batch, kind, extra)))
                if not options:
                    ok = False
                choices[body] = options
            if not ok or not choices:
                continue
            bodies_sorted = sorted(choices)
            combos = []
            for pick in product(*[choices[body] for body in bodies_sorted]):
                combos.append(tuple((body, ev, kind, coverage)
                                    for body, (ev, kind, coverage) in zip(bodies_sorted, pick)))
            fc = batch.get("field_coverage") or {}
            declared = set(fc) if fc else {"full"}
            valid = [combo for combo in combos if declared <= {entry[2] for entry in combo}]
            assignments = valid or combos
            seen_assignments = {}
            for combo in assignments:
                ids_key = tuple((entry[0], entry[1], entry[2]) for entry in combo)
                seen_assignments[ids_key] = combo
            assignments = list(seen_assignments.values())
            if not assignments:
                continue
            fact_fields, pending_fields = {}, set()
            for field in (*FIELDS, *STATUS_FIELDS):
                assignment_results = []
                for assignment in assignments:
                    boxes = []
                    for body, ev, kind, coverage in assignment:
                        if field in coverage:
                            version = version_map.get((body, ev))
                            if version is not None:
                                boxes.append(_version_box(version, field))
                    assignment_results.append(boxes)
                if not any(assignment_results):
                    continue
                covered = all(assignment_results)
                all_boxes = [box for boxes in assignment_results for box in boxes]
                if covered and all_boxes and len({(box["state"], canonical(box.get("value")))
                                                 for box in all_boxes}) == 1:
                    wanted = all_boxes[0]
                    ref_versions, seen_refs = [], set()
                    for assignment in assignments:
                        for body, ev, kind, coverage in assignment:
                            if field not in coverage:
                                continue
                            version = version_map.get((body, ev))
                            if version is None:
                                continue
                            box = _version_box(version, field)
                            if (box["state"], canonical(box.get("value"))) != (wanted["state"], canonical(wanted.get("value"))):
                                continue
                            marker = (body, ev)
                            if marker not in seen_refs:
                                seen_refs.add(marker)
                                ref_versions.append(version)
                    fact_fields[field] = {"field": field, "value": wanted, "versions": ref_versions}
                else:
                    pending_fields.add(field)
            analyses[batch_id] = (fact_fields, pending_fields)

        certain, pending_issue_fields = [], {}
        for field in (*FIELDS, *STATUS_FIELDS):
            confirmed_boxes = [_version_box(v, field) for v in versions if field in v["field_coverage"]]
            if confirmed_boxes:
                continue
            facts = []
            pending_batches = set()
            for batch_id, (fact_fields, pending_fields) in analyses.items():
                if field in fact_fields:
                    facts.append(fact_fields[field])
                if field in pending_fields:
                    pending_batches.add(batch_id)
            if pending_batches:
                pending_issue_fields[field] = pending_batches
                continue
            certain.extend(facts)

        conflicts = []
        for field in (*FIELDS, *STATUS_FIELDS):
            boxes = [_version_box(v, field) for v in versions if field in v["field_coverage"]]
            boxes.extend(fact["value"] for fact in certain if fact["field"] == field)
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
            tables = table_names(db)
            obs, evidence, virtual = _load_base(db)
            batches, links, stored = _load_relations(db)
            if {"observation_occurrences", "attribution_reviews", "observation_evidence"} <= tables:
                occurrences = []
                for key, time, body, ev, batch_id, kind, coverage, origin in db.execute(
                        "SELECT id,observed_at,body,evidence,batch_id,kind,field_coverage,origin "
                        "FROM observation_occurrences"):
                    occurrences.append({"id": key, "observed_at": time, "body": body, "evidence": ev,
                                        "batch_id": batch_id, "kind": kind,
                                        "field_coverage": decode(coverage), "origin": origin})
                reviews = []
                for batch_id, key, time, body, candidates, reason in db.execute(
                        "SELECT batch_id,id,observed_at,body,candidates,reason FROM attribution_reviews"):
                    reviews.append({"batch_id": batch_id, "id": key, "observed_at": time, "body": body,
                                    "candidates": decode(candidates), "reason": reason})
            else:
                frozen = _load_legacy_reviews(db)
                occurrences, reviews = _resolve_legacy(obs, evidence, virtual, batches, links, stored, frozen)
            rows = _build_rows(obs, evidence, batches, occurrences, reviews)
            result["rows"] = [row for row in rows
                              if (ids is None or row["id"] in ids)
                              and not (start and row["observed_at"] < start)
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


def _field_coverage(batch, row, kind, extra):
    if kind == "full":
        return full_coverage(extra)
    fields = batch["field_coverage"].get(kind, [])
    return sorted(set(fields))


def write_db(path, rows, new, batch=None, _capture=None):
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
        legacy = old_version != 4
        repair = False
        if old_version == 4:
            validate_v4_structure(db)
            repair = (bool(missing_revisions(db)) or meta_value(db, "revision_rule") != RULE_VERSION)
        needs_work = legacy or repair
        if batch is not None and "collection_batches" in table_names(db):
            prior = db.execute("SELECT body FROM collection_batches WHERE batch_id=?",
                               (batch["batch_id"],)).fetchone()
            require(prior is None or prior[0] == canonical(batch), "batch ID conflict")
        if not new and needs_work:
            backup = path.with_name(path.name + f".v{old_version}.backup")
            if backup.exists():
                backup = backup.with_name(backup.name + "." + uuid4().hex)
            backup_locked(path, backup)
        if old_version != 4 or repair:
            migrate(db)
        if legacy:
            resolve_legacy_and_persist(db)
            migrated_plans = {key for key, in db.execute("SELECT DISTINCT id FROM observations")}
        elif repair:
            migrate(db)
            migrated_plans = {key for key, in db.execute("SELECT DISTINCT id FROM observations")}
        else:
            migrated_plans = set()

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
        plans = sorted(touched | migrated_plans)
        prior_latest = {key: db.execute("SELECT max(observed_at) FROM observations WHERE id=?",
                                        (key,)).fetchone()[0] for key in plans}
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
                    require(bool(db.execute(
                        "SELECT 1 FROM observation_evidence WHERE id=? AND observed_at=? AND body=? AND evidence=?",
                        (key, row["observed_at"], body, evidence)).fetchone()),
                        "replay evidence mismatch")
                coverage = full_coverage(extra) if batch is None or kind == "full" else \
                    _field_coverage(batch, row, kind, extra)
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
                    origin = "replayed" if (preexisting_batch and batch is not None) else "direct"
                    db.execute("""INSERT INTO observation_occurrences
                        (id,observed_at,body,evidence,batch_id,kind,field_coverage,origin)
                        VALUES (?,?,?,?,?,?,?,?)""",
                               (key, row["observed_at"], body, evidence, batch_id, kind,
                                canonical(coverage), origin))
            except Invalid as err:
                raise Invalid(f"record {position}: {err}") from None
        from .events import revise
        revise(db, plans, prior_latest, {key: set() for key in plans})
        set_meta(db, "revision_rule", RULE_VERSION)
        set_meta(db, "legacy_attribution", "done")
        if old_version != SCHEMA_VERSION or repair:
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        conflicts = sum(bool(plan["conflicts"]) for plan in snapshot(db) if plan["id"] in touched)
        result = {"input": len(rows), "inserted": inserted, "duplicates": len(rows) - inserted,
                  "conflicts": conflicts}
        if _capture is not None:
            _capture.update(capture_snapshot(db))
        return result


def save(path, rows, *, batch=None, _capture=None):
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
        return write_db(path, rows, False, batch, _capture)
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "new.sqlite3"
        result = write_db(staged, rows, True, batch, _capture)
        os.link(staged, path)
        return result


def snapshot(db):
    query = """SELECT body FROM observations JOIN
               (SELECT id, max(observed_at) AS observed_at FROM observations GROUP BY id)
               USING(id, observed_at)"""
    return current(decode(body) for body, in db.execute(query))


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
        if version == 4:
            validate_v4_structure(db)
            missing = missing_revisions(db)
            if not missing and meta_value(db, "revision_rule") == RULE_VERSION:
                return {"schema_version": SCHEMA_VERSION, "upgraded": False}
            backup_locked(path, backup)
            migrate(db)
            from .events import revise
            plans = [key for key, in db.execute("SELECT DISTINCT id FROM observations ORDER BY id")]
            prior = {key: db.execute("SELECT max(observed_at) FROM observations WHERE id=?",
                                     (key,)).fetchone()[0] for key in plans}
            revise(db, plans, prior, {key: set() for key in plans})
            set_meta(db, "revision_rule", RULE_VERSION)
            set_meta(db, "legacy_attribution", "done")
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            return {"schema_version": SCHEMA_VERSION, "upgraded": True}
        backup_locked(path, backup)
        migrate(db)
        resolve_legacy_and_persist(db)
        from .events import revise
        plans = [key for key, in db.execute("SELECT DISTINCT id FROM observations ORDER BY id")]
        prior = {key: db.execute("SELECT max(observed_at) FROM observations WHERE id=?",
                                 (key,)).fetchone()[0] for key in plans}
        revise(db, plans, prior, {key: set() for key in plans})
        set_meta(db, "revision_rule", RULE_VERSION)
        set_meta(db, "legacy_attribution", "done")
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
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
