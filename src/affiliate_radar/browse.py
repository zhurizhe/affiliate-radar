"""Browse selected plans by objective group metrics and drill into members and events."""
from contextlib import closing
from fractions import Fraction
import sqlite3

from . import events, reports
from .files import decode
from .model import FIELDS, STATES, canonical, require
from .query import fold, select
from .store import history, history_arguments

SORT_METRICS = ("plan_count", "first_observed", "changed_plans", "closed_plans", "coverage")
DRILL_METRICS = (*SORT_METRICS, "incomparable_events", "conflict_plans")
STATUSES = ("match", "review", "exclude", "all")

NOTES = {
    "population": "plan_count, coverage and conflicts use each plan's latest observation; window filters event metrics only",
    "membership": "group labels come from the latest observation, same as group and stats; events belong to their plan's groups by plan ID",
    "first_observed": "local first observation only, not a market launch; added sources or expanded collection scope can increase local first observations",
    "coverage_ratio": "numerator and denominator are observed plans over selected group plans; zero denominator has null ratio",
    "coverage_batches": "stored collection batches are scope evidence and may not cover the selected event window; check changes before reading first_observed growth",
}


def checked(by, status, start, end):
    require(by in ("tag", "category"), "browse group field")
    require(status is None or status in STATUSES, "browse status")
    _, start, end = history_arguments(None, start, end)
    return start, end


def group_members(rows, by):
    groups, unassigned = {}, []
    for row in rows:
        labels, evidence = reports.membership(row, by)
        if not labels:
            unassigned.append((row, evidence))
        for label in labels:
            groups.setdefault(label, []).append(row)
    return groups, unassigned


def load_events(path, start, end, plan_ids):
    grouped = {}
    if not plan_ids:
        return grouped
    for record in events.query(path, start=start, end=end)["rows"]:
        plan_id = record["event"]["plan_id"]
        if plan_id in plan_ids:
            grouped.setdefault(plan_id, []).append(record)
    return grouped


def event_order(record):
    return record["event"]["observed_at"], record["event_id"]


def collect(members, events_by_plan):
    first, changed, closed = [], [], []
    for row in members:
        for record in events_by_plan.get(row["id"], []):
            kind = record["event"]["type"]
            if kind == "first_observed":
                first.append(record)
            elif kind == "field_changed":
                changed.append(record)
            elif kind == "closed":
                closed.append(record)
    first = sorted(first, key=event_order)
    changed = sorted(changed, key=event_order)
    closed = sorted(closed, key=event_order)
    incomparable = [record for record in changed
                    if record["event"]["field"] in events.NUMERIC and not record["event"]["comparable"]]
    coverage = {}
    for field in FIELDS:
        counts = dict.fromkeys((*STATES, "CONFLICT"), 0)
        for row in members:
            counts[reports.state(row, field)] += 1
        denominator = len(members)
        coverage[field] = dict(counts=counts, numerator=counts["OBSERVED"], denominator=denominator,
                               ratio=counts["OBSERVED"] / denominator if denominator else None)
    return dict(plan_count=len(members), first=first, changed=changed, closed=closed,
                incomparable=incomparable, conflicts=[row for row in members if row["conflicts"]],
                coverage=coverage)


def summary_row(data):
    def plan_ids(records):
        return {record["event"]["plan_id"] for record in records}
    return {
        "plan_count": data["plan_count"],
        "first_observed_plans": len(plan_ids(data["first"])),
        "first_observed_events": len(data["first"]),
        "changed_plans": len(plan_ids(data["changed"])),
        "change_events": len(data["changed"]),
        "closed_plans": len(plan_ids(data["closed"])),
        "close_events": len(data["closed"]),
        "incomparable_events": len(data["incomparable"]),
        "conflict_plans": len(data["conflicts"]),
        "coverage": data["coverage"],
    }


def sort_value(row, metric, field):
    if metric == "coverage":
        entry = row["coverage"][field]
        return None if entry["denominator"] == 0 else Fraction(entry["numerator"], entry["denominator"])
    key = {"plan_count": "plan_count", "first_observed": "first_observed_plans",
           "changed_plans": "changed_plans", "closed_plans": "closed_plans"}[metric]
    return row[key]


def coverage_changes(raw):
    changes = []
    ordered = sorted(raw, key=lambda batch: (batch.get("completed_at") or "", batch["batch_id"]))
    first_time = min((batch.get("completed_at") or "" for batch in ordered), default=None)
    previous = {}
    for batch in ordered:
        if batch.get("outcome") == "PARTIAL":
            # Quarantined rows are present upstream but not accepted observations.
            # Keep the complete membership baseline intact.
            continue
        source = batch["source"]
        prior = previous.get(source)
        at = batch.get("completed_at")
        if prior is None:
            if at and at > first_time:
                changes.append({"kind": "source_added", "source": source, "batch_id": batch["batch_id"],
                                "completed_at": at, "scope_revision": batch.get("scope_revision")})
        else:
            base = {"source": source, "from_batch_id": prior["batch_id"], "to_batch_id": batch["batch_id"],
                    "completed_at": at}
            if batch.get("scope_revision") != prior.get("scope_revision"):
                changes.append(dict(base, kind="scope_revision_changed",
                                    from_scope_revision=prior.get("scope_revision"),
                                    to_scope_revision=batch.get("scope_revision")))
            if canonical(batch.get("scope")) != canonical(prior.get("scope")):
                changes.append(dict(base, kind="scope_changed", from_scope=prior.get("scope"),
                                    to_scope=batch.get("scope")))
            if canonical(batch.get("field_coverage")) != canonical(prior.get("field_coverage")):
                changes.append(dict(base, kind="field_coverage_changed",
                                    from_field_coverage=prior.get("field_coverage"),
                                    to_field_coverage=batch.get("field_coverage")))
            for kind in ("list", "detail"):
                old = set((prior.get(kind + "_coverage") or {}).get("ids", []))
                new = set((batch.get(kind + "_coverage") or {}).get("ids", []))
                if old != new:
                    changes.append(dict(base, kind=kind + "_coverage_changed",
                                        added=sorted(new - old), removed=sorted(old - new)))
        previous[source] = batch
    return changes


def coverage_context(path, sources):
    result = {"state": "UNKNOWN", "sources": sorted(sources), "batches": [], "changes": [],
              "changed": False, "note": NOTES["coverage_batches"]}
    if not path.exists() or not sources:
        return result
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='collection_batches'").fetchone():
            return result
        raw = []
        for payload, in db.execute("SELECT body FROM collection_batches ORDER BY batch_id"):
            batch = decode(payload)
            if batch["source"] in sources:
                raw.append(batch)
    raw.sort(key=lambda batch: (batch.get("completed_at") or "", batch["batch_id"]))
    for batch in raw:
        entry = {key: batch.get(key) for key in ("batch_id", "source", "scope", "scope_revision",
                 "started_at", "completed_at", "outcome", "field_coverage")}
        for kind in ("list", "detail"):
            value = batch.get(kind + "_coverage")
            entry[kind] = {"count": len(value["ids"]), "complete": value["complete"]} if value else None
        if batch.get("rejected"):
            entry["rejected_count"] = len(batch["rejected"])
        result["batches"].append(entry)
    if result["batches"]:
        result["state"] = "OBSERVED"
    result["changes"] = coverage_changes(raw)
    result["changed"] = bool(result["changes"])
    return result


def pending(plans, rules):
    topic, scope = set(), set()
    for row in select(plans, rules, "review")["rows"]:
        for reason in row["reasons"]:
            if reason["result"] != "review":
                continue
            if reason["rule"] in ("category", "tag"):
                topic.add(row["id"])
            else:
                scope.add(row["id"])
    return {"topic": {"plan_count": len(topic), "members": sorted(topic)},
            "scope": {"plan_count": len(scope), "members": sorted(scope)},
            "note": "plans with both unconfirmed topic and unconfirmed scope appear in both lists"}


def summary(path, rules, by, *, status=None, start=None, end=None, sort=None, order=None, field=None, key=None):
    start, end = checked(by, status, start, end)
    metric = sort or "plan_count"
    order = order or "desc"
    require(metric in SORT_METRICS, "browse sort metric")
    require(order in ("asc", "desc"), "browse sort order")
    if metric == "coverage":
        require(field in FIELDS, "coverage sort requires --field")
    else:
        require(field is None, "--field requires coverage sort")
    if key is not None:
        require(isinstance(key, str) and key.strip(), "--key")
    plans = history(path, latest=True)
    selection = select(plans, rules, status)
    rows = selection["rows"]
    groups, unassigned = group_members(rows, by)
    events_by_plan = load_events(path, start, end, {row["id"] for row in rows})
    overall = summary_row(collect(rows, events_by_plan))
    group_rows = [dict(summary_row(collect(members, events_by_plan)), key=label)
                  for label, members in groups.items()]
    if key is not None:
        wanted = fold(key)
        if not any(row["key"] == wanted for row in group_rows):
            group_rows.append(dict(summary_row(collect([], events_by_plan)), key=wanted))
    present = [row for row in group_rows if sort_value(row, metric, field) is not None]
    absent = [row for row in group_rows if sort_value(row, metric, field) is None]
    present.sort(key=lambda row: row["key"])
    present.sort(key=lambda row: sort_value(row, metric, field), reverse=order == "desc")
    group_rows = present + sorted(absent, key=lambda row: row["key"])
    unassigned_rows = [row for row, _ in unassigned]
    reasons = {}
    for _, state in unassigned:
        reasons[state] = reasons.get(state, 0) + 1
    unassigned_summary = dict(summary_row(collect(unassigned_rows, events_by_plan)), reasons=reasons)
    sources = {row["id"].split(":", 1)[0] for row in rows}
    return {
        "by": by,
        "rules": selection["rules"],
        "status": selection["status"],
        "window": {"start": start, "end": end},
        "total": len(rows),
        "counts": selection["counts"],
        "sort": {"metric": metric, "order": order, "field": field if metric == "coverage" else None},
        "overall": overall,
        "groups": group_rows,
        "unassigned": unassigned_summary,
        "pending": pending(plans, rules),
        "coverage": coverage_context(path, sources),
        "notes": dict(NOTES),
    }


def drill(path, rules, by, *, metric, status=None, start=None, end=None, field=None, group=None, unassigned=False):
    start, end = checked(by, status, start, end)
    require(metric in DRILL_METRICS, "browse metric")
    require(not (group is not None and unassigned), "choose --group or --unassigned")
    if group is not None:
        require(isinstance(group, str) and group.strip(), "--group")
    if metric == "coverage":
        require(field in FIELDS, "coverage drill requires --field")
    else:
        require(field is None, "--field requires coverage metric")
    plans = history(path, latest=True)
    selection = select(plans, rules, status)
    rows = selection["rows"]
    groups, unassigned_pairs = group_members(rows, by)
    if unassigned:
        target = {"kind": "unassigned", "key": None}
        members = [row for row, _ in unassigned_pairs]
    elif group is not None:
        label = fold(group)
        target = {"kind": "group", "key": label}
        members = groups.get(label, [])
    else:
        target = {"kind": "overall", "key": None}
        members = rows
    events_by_plan = load_events(path, start, end, {row["id"] for row in rows})
    data = collect(members, events_by_plan)
    non_observed = None
    if metric == "plan_count":
        value = {"plan_count": data["plan_count"]}
        selected_members, selected_events = members, []
    elif metric in ("first_observed", "changed_plans", "closed_plans", "incomparable_events"):
        selected_events = {"first_observed": data["first"], "changed_plans": data["changed"],
                           "closed_plans": data["closed"], "incomparable_events": data["incomparable"]}[metric]
        ids = {record["event"]["plan_id"] for record in selected_events}
        selected_members = [row for row in members if row["id"] in ids]
        value = {"plan_count": len(ids), "event_count": len(selected_events)}
    elif metric == "conflict_plans":
        selected_members, selected_events = data["conflicts"], []
        value = {"plan_count": len(selected_members)}
    else:
        value = dict(data["coverage"][field])
        selected_members = [row for row in members if reports.state(row, field) == "OBSERVED"]
        non_observed = [{"id": row["id"], "state": reports.state(row, field)}
                        for row in members if reports.state(row, field) != "OBSERVED"]
        selected_events = []
    result = {
        "by": by, "target": target, "metric": metric, "field": field,
        "rules": selection["rules"], "status": selection["status"],
        "window": {"start": start, "end": end}, "value": value,
        "members": selected_members, "events": selected_events,
    }
    if non_observed is not None:
        result["non_observed"] = non_observed
    return result
