"""User-defined signal rules; normalization and evaluation are pure and reusable."""
from decimal import Decimal, InvalidOperation
import re
from contextlib import closing, nullcontext
import sqlite3

from . import events
from .files import decode
from .model import TOKEN, require, text
from .store import history_arguments, coverage_snapshot, timeline as store_timeline

STATUSES = ("MATCH", "NO_MATCH", "INCOMPARABLE", "SCOPE_REVIEW")
TYPES = ("first_observed", "field_changed", "closed")
RULE_FIELDS = {"version", "start", "end", "sources", "ids", "categories", "tags", "event_types", "fields", "direction", "minimum", "unit"}


def normalize_rules(value):
    require(isinstance(value, dict) and not set(value).difference(RULE_FIELDS), "signal rules")
    require(type(value.get("version", 1)) is int and value.get("version", 1) == 1, "signal rule version")
    rules = {"version": 1}
    for name in ("sources", "ids", "categories", "tags", "event_types", "fields"):
        items = value.get(name, [])
        require(isinstance(items, list) and all(text(item) for item in items), "signal " + name)
        if name in ("categories", "tags"):
            items = [item.strip().casefold() for item in items]
        rules[name] = sorted(set(items))
    ids, start, end = history_arguments(rules["ids"], value.get("start"), value.get("end"))
    rules.update(ids=ids, start=start, end=end)
    require(all(TOKEN.fullmatch(source) for source in rules["sources"]), "signal sources")
    require(all(kind in TYPES for kind in rules["event_types"]), "signal event types")
    require(all(field in events.CHANGE_FIELDS for field in rules["fields"]), "signal fields")
    direction = value.get("direction")
    require(direction is None or direction in ("up", "down", "flat"), "signal direction")
    unit = value.get("unit")
    require(unit is None or isinstance(unit, str) and (unit in ("percentage_point", "day") or re.fullmatch("[A-Z]{3}", unit)), "signal unit")
    minimum = value.get("minimum")
    if minimum is not None:
        require(type(minimum) in (str, int, float, Decimal), "signal minimum")
        try:
            threshold = Decimal(str(minimum))
        except InvalidOperation:
            require(False, "signal minimum")
        require(threshold.is_finite() and threshold >= 0, "signal minimum")
        require(unit is not None, "minimum requires explicit unit")
        require(direction is not None, "minimum requires direction")
        require(direction != "flat" or threshold == 0, "flat direction requires zero minimum")
        minimum = str(threshold)
        if "." in minimum and "E" not in minimum:
            minimum = minimum.rstrip("0").rstrip(".")
    rules.update(direction=direction, minimum=minimum, unit=unit)
    return rules


def evaluate(rows, value):
    """Evaluate effective event rows without I/O, mutating neither input nor rules."""
    rules = normalize_rules(value)
    results = []
    numeric = any(rules[key] is not None for key in ("direction", "minimum", "unit"))
    for original in rows:
        event = original["event"]
        if (rules["start"] is not None and event["observed_at"] < rules["start"]) or (rules["end"] is not None and event["observed_at"] >= rules["end"]):
            continue
        reasons = []
        def reason(name, result, actual, target, detail=None):
            reasons.append(dict(rule=name, result=result, actual=actual, target=target, reason=detail))
        event_status = original.get("event_status", original.get("status"))
        if event_status != "active":
            reason("event_status", "NO_MATCH", event_status, "active", "event_not_active")
        source = event["plan_id"].split(":", 1)[0]
        for name, actual in (("sources", source), ("ids", event["plan_id"]),
                             ("event_types", event["type"]), ("fields", event["field"])):
            if rules[name]:
                reason(name, "MATCH" if actual in rules[name] else "NO_MATCH", actual, rules[name])
        for name, field in (("categories", "category"), ("tags", "tags")):
            if not rules[name]:
                continue
            box = event["scope"][field]
            if box["state"] == "NA":
                verdict, detail = "NO_MATCH", "not_applicable"
            elif box["state"] != "OBSERVED":
                verdict, detail = "SCOPE_REVIEW", "scope_" + box["state"].lower()
            else:
                actual = box["value"] if field == "tags" else [box["value"]]
                present = {item.strip().casefold() for item in actual}
                verdict, detail = ("MATCH" if present.intersection(rules[name]) else "NO_MATCH"), None
            reason(name, verdict, box, rules[name], detail)
        if any(r["result"] == "NO_MATCH" for r in reasons):
            status = "NO_MATCH"
        elif any(r["result"] == "SCOPE_REVIEW" for r in reasons):
            status = "SCOPE_REVIEW"
        else:
            status = "MATCH"
            if numeric:
                if event["type"] != "field_changed" or event["field"] not in events.NUMERIC:
                    status = "NO_MATCH"
                    reason("comparison", status, event["type"], "numeric field change", "not_numeric_event")
                elif not event["comparable"]:
                    status = "INCOMPARABLE"
                    reason("comparison", status, event["reason"], "comparable numeric change", event["reason"])
                elif rules["unit"] is not None and event["unit"] != rules["unit"]:
                    status = "INCOMPARABLE"
                    reason("unit", status, event["unit"], rules["unit"], "unit_mismatch")
                else:
                    if rules["unit"] is not None:
                        reason("unit", "MATCH", event["unit"], rules["unit"])
                    if rules["direction"] is not None:
                        verdict = "MATCH" if event["direction"] == rules["direction"] else "NO_MATCH"
                        reason("direction", verdict, event["direction"], rules["direction"])
                    if rules["minimum"] is not None:
                        delta = Decimal(event["delta"])
                        verdict = "MATCH" if delta.copy_abs() >= Decimal(rules["minimum"]) else "NO_MATCH"
                        reason("minimum", verdict, event["delta"], rules["minimum"], "inclusive_absolute_difference")
                    if any(r["result"] == "NO_MATCH" for r in reasons):
                        status = "NO_MATCH"
        if not reasons:
            reason("all_events", "MATCH", event["type"], "all local observed events")
        results.append(dict(original, event_status=event_status, status=status, reasons=reasons))
    return {"rules": rules, **summarize(results), "rows": results,
            "coverage": {"kind": "local_observed_events", "sources": sorted({r["event"]["plan_id"].split(":", 1)[0] for r in results}),
            "window": {"start": rules["start"], "end": rules["end"]}, "market_completeness": "UNKNOWN"}}


def summarize(results):
    """Counts and outcome over evaluated rows; empty window differs from zero matches."""
    event_counts = {s.lower(): sum(r["status"] == s for r in results) for s in STATUSES}
    plan_counts = {s.lower(): len({r["event"]["plan_id"] for r in results if r["status"] == s}) for s in STATUSES}
    event_counts["total"] = len(results)
    plan_counts["total"] = len({r["event"]["plan_id"] for r in results})
    outcome = next((s for s in ("MATCH", "SCOPE_REVIEW", "INCOMPARABLE") if event_counts[s.lower()]),
                   "NO_MATCH" if results else "EMPTY_WINDOW")
    return {"outcome": outcome, "event_counts": event_counts, "plan_counts": plan_counts}


def coverage_from_snapshot(snapshot, rules):
    result = {"state": "UNKNOWN", "batches": []}
    for batch in snapshot.get("batches", []):
        if rules["sources"] and batch["source"] not in rules["sources"]:
            continue
        if rules["ids"]:
            linked = set(snapshot.get("links", {}).get(batch["batch_id"], ()))
            affected = linked | {row["id"] for row in batch.get("rejected", [])}
            if not affected.intersection(rules["ids"]):
                continue
        coverage = {key: batch.get(key) for key in ("batch_id", "source", "scope", "scope_revision", "started_at", "completed_at", "outcome", "field_coverage")}
        for kind in ("list", "detail"):
            value = batch.get(kind + "_coverage")
            coverage[kind] = {"count": len(value["ids"]), "complete": value["complete"]} if value else None
        if batch.get("rejected"):
            coverage["rejected_count"] = len(batch["rejected"])
        result["batches"].append(coverage)
    if result["batches"]:
        result["state"] = "OBSERVED"
    result["meaning"] = "stored collection scopes; timestamps may differ from the event window; no claim of complete market coverage"
    return result


def collection_coverage(path, rules, _db=None):
    if _db is None and not path.exists():
        return {"state": "UNKNOWN", "batches": [],
                "meaning": "stored collection scopes; timestamps may differ from the event window; no claim of complete market coverage"}
    if _db is not None:
        return coverage_from_snapshot(coverage_snapshot(_db), rules)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return coverage_from_snapshot(coverage_snapshot(db), rules)


def filter_issues(issues, rules, ids=None):
    selected = None
    if rules.get("fields"):
        selected = set(rules["fields"])
        for field in list(selected):
            for dep in events.BASIS.get(field, ()):
                selected.add(dep)
    elif rules.get("event_types") == ["closed"]:
        selected = {"program_status"}
    result = {}
    for issue in issues:
        field = issue["field"]
        if selected is not None and field not in selected:
            continue
        plan_id = issue["plan_id"]
        if ids is not None and plan_id not in ids:
            continue
        if rules.get("sources") and plan_id.split(":", 1)[0] not in rules["sources"]:
            continue
        if rules.get("ids") and plan_id not in rules["ids"]:
            continue
        if rules.get("start") is not None and issue["observed_at"] < rules["start"]:
            continue
        if rules.get("end") is not None and issue["observed_at"] >= rules["end"]:
            continue
        key = (plan_id, issue["observed_at"], field)
        result[key] = {"plan_id": plan_id, "observed_at": issue["observed_at"], "field": field,
                       "reason": issue["reason"], "batch_ids": sorted(set(issue["batch_ids"]))}
    return [result[key] for key in sorted(result)]


def collection_ids(path, collection, _db=None):
    """Plan IDs admitted by a saved monitoring collection; None means all local plans."""
    kind = collection.get("kind")
    if kind == "database":
        return None
    if _db is None and not path.exists():
        return []
    connection = (nullcontext(_db) if _db is not None else
                  closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)))
    with connection as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='plans'").fetchone():
            return []
        ids = [key for key, in db.execute("SELECT id FROM plans ORDER BY id")]
    if kind == "file":
        source = (collection.get("scope") or {}).get("source")
        if not isinstance(source, str):
            return None
        return [key for key in ids if key.split(":", 1)[0] == source]
    if kind == "klibon":
        if collection.get("directory"):
            return [key for key in ids if key.startswith("klibon:")]
        wanted = {"klibon:" + slug for slug in collection.get("slugs", [])}
        return [key for key in ids if key in wanted]
    return ids


def query(path, value, *, status="match", collection=None, _db=None):
    rules = normalize_rules(value)
    require(status in ("all", *(s.lower() for s in STATUSES)), "signal status")
    if _db is None and path.exists():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.execute("BEGIN")
            try:
                return _query(path, rules, status, collection, conn)
            finally:
                conn.rollback()
    return _query(path, rules, status, collection, _db)


def _query(path, rules, status, collection, db):
    ids = collection_ids(path, collection, _db=db) if collection is not None else None
    # Include pre-window observations for comparisons. filter_issues applies the window below.
    snapshots = store_timeline(path, ids=ids, _db=db)
    history = events.query(path, ids=ids, start=rules["start"], end=rules["end"], _db=db,
                           _timeline=snapshots)
    result = evaluate(history["rows"], rules)
    result["last_seq"] = history["last_seq"]
    result["coverage"]["collection"] = collection_coverage(path, rules, _db=db)
    issues = [issue for row in snapshots["rows"] for issue in row.get("attribution_issues", [])]
    result["coverage"]["attribution_issues"] = filter_issues(issues, rules, ids=ids)
    result["rows"] = [r for r in result["rows"] if status == "all" or r["status"].lower() == status]
    return result
