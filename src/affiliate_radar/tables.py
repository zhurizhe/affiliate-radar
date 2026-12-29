"""Readable flat tables: one row per plan and one row per evaluated signal event."""
from contextlib import closing
import sqlite3
from . import export, reports, signals
from .model import FIELDS, canonical, require
from .query import by_id, fold, select
from .store import history, snapshot

TOPIC_RULES = ("category", "tag")

PLAN_COLUMNS = (
    "id", "merchant", "source", "observed_at", "source_url",
    "status", "pending", "groups", "group_state",
    "commission", "commission_unit", "commission_mode", "commission_state",
    "event", "recurring", "duration", "conditions", "restrictions",
    "cookie_days", "cookie_days_state",
    "payout", "payout_unit", "payout_state",
    "channel", "market", "promotion", "category", "tags",
    "product", "website", "signup_url", "approval", "refund",
    "reasons", "gaps", "warnings", "conflicts", "scope", "rules", "selection_status",
)

SIGNAL_COLUMNS = (
    "event_id", "revision", "seq", "event_status", "change_kind", "historical",
    "status", "plan_id", "merchant", "event_type", "field", "observed_at",
    "before", "after", "delta", "unit", "direction", "comparable", "reason", "warnings",
    "before_observed_at", "after_observed_at", "before_urls", "after_urls", "status_quote",
    "scope_category", "scope_tags", "reasons", "rules", "collection", "rule_source",
)


def format_box(field, box):
    """Display an observed or estimated field box; composite commission keeps the original text."""
    value = box["value"]
    if field == "commission":
        mode = value["mode"]
        if mode == "percent":
            return f"{value['amount']}%"
        if mode == "fixed":
            return f"{value['amount']} {value['currency']}"
        return value["rate"]
    if field == "payout":
        return f"{value['amount']} {value['currency']}"
    if field in ("recurring", "verified"):
        return "true" if value else "false"
    if field in ("tags", "promotion", "restrictions"):
        return "; ".join(value)
    if field == "quote":
        return canonical(value)
    return str(value)


def box_text(field, box):
    state = box["state"]
    if state == "ESTIMATED":
        return "ESTIMATED: " + format_box(field, box)
    if state in ("OBSERVED", "UNKNOWN", "NA"):
        return format_box(field, box) if state == "OBSERVED" else state
    return state


def conflict_text(field, versions):
    """Keep conflict versions distinct by state and original value, not display text."""
    entries, seen = [], set()
    for item in versions:
        key = (item["state"], canonical(item.get("value")))
        if key in seen:
            continue
        seen.add(key)
        entries.append((item, box_text(field, item)))
    counts = {}
    for _, text in entries:
        counts[text] = counts.get(text, 0) + 1
    rendered = []
    for item, text in entries:
        if counts[text] > 1 and "value" in item:
            rendered.append(f"{text} {canonical(item['value'])}")
        else:
            rendered.append(text)
    return " | ".join(rendered)


def point_text(field, box):
    state = box["state"]
    if state == "CONFLICT":
        return conflict_text(field, box.get("versions", []))
    if state in ("UNKNOWN", "NA"):
        return state
    return box_text(field, box)


def plan_state(plan, field):
    return "CONFLICT" if field in plan["conflicts"] else plan["versions"][0][field]["state"]


def plan_text(plan, field):
    state = plan_state(plan, field)
    if state == "CONFLICT":
        return conflict_text(field, [version[field] for version in plan["versions"]])
    if state in ("UNKNOWN", "NA"):
        return ""
    return format_box(field, plan["versions"][0][field])


def commission_attr(plan, attribute):
    state = plan_state(plan, "commission")
    boxes = [version["commission"] for version in plan["versions"]] if state == "CONFLICT" else [plan["versions"][0]["commission"]]
    values = []
    for box in boxes:
        if box["state"] not in ("OBSERVED", "ESTIMATED"):
            continue
        mode = box["value"]["mode"]
        if attribute == "mode":
            text = mode
        elif mode == "percent":
            text = "%"
        elif mode == "fixed":
            text = box["value"]["currency"]
        else:
            text = ""
        if text and text not in values:
            values.append(text)
    return " | ".join(values)


def payout_unit(plan):
    state = plan_state(plan, "payout")
    boxes = [version["payout"] for version in plan["versions"]] if state == "CONFLICT" else [plan["versions"][0]["payout"]]
    values = []
    for box in boxes:
        if box["state"] in ("OBSERVED", "ESTIMATED") and box["value"]["currency"] not in values:
            values.append(box["value"]["currency"])
    return " | ".join(values)


def plan_gaps(plan):
    return "; ".join(f"{field}={plan_state(plan, field)}" for field in FIELDS
                     if plan_state(plan, field) != "OBSERVED")


def plan_warnings(plan):
    parts = []
    for key, messages in plan.get("warnings", {}).items():
        for message in messages:
            parts.append(f"{key}: {message}")
    return "; ".join(parts)


def target_text(reason):
    value = reason.get("target")
    if reason.get("rule") in ("payout_max", "fixed_min") and isinstance(value, list) and len(value) == 2:
        return f"{value[0]} {value[1]}"
    return value if isinstance(value, str) else canonical(value)


def reasons_text(reasons):
    parts = []
    for reason in reasons:
        item = f"{reason['rule']}={target_text(reason)}: {reason['result']}"
        detail = reason.get("reason")
        if detail and detail != "satisfied":
            item += f" ({detail})"
        parts.append(item)
    return "; ".join(parts)


def pending_kind(row):
    if row.get("status") != "review":
        return ""
    kinds = set()
    for reason in row.get("reasons", []):
        if reason["result"] != "review":
            continue
        kinds.add("topic" if reason["rule"] in TOPIC_RULES else "scope")
    return ";".join(kind for kind in ("topic", "scope") if kind in kinds)


def plan_row(plan, selection, by, scope):
    labels, group_state = reports.membership(plan, by)
    version = plan["versions"][0]
    urls = []
    for item in plan["versions"]:
        if item["source_url"] not in urls:
            urls.append(item["source_url"])
    row = {
        "id": plan["id"],
        "merchant": version["merchant"],
        "source": plan["id"].split(":", 1)[0],
        "observed_at": version["observed_at"],
        "source_url": "; ".join(urls),
        "status": plan["status"],
        "pending": pending_kind(plan),
        "groups": "; ".join(labels),
        "group_state": group_state,
        "commission_unit": commission_attr(plan, "unit"),
        "commission_mode": commission_attr(plan, "mode"),
        "commission_state": plan_state(plan, "commission"),
        "cookie_days_state": plan_state(plan, "cookie_days"),
        "payout_unit": payout_unit(plan),
        "payout_state": plan_state(plan, "payout"),
        "reasons": reasons_text(plan["reasons"]),
        "gaps": plan_gaps(plan),
        "warnings": plan_warnings(plan),
        "conflicts": "; ".join(plan["conflicts"]),
        "scope": canonical(scope),
        "rules": canonical(selection["rules"]),
        "selection_status": selection["status"],
    }
    for field in FIELDS:
        row[field] = plan_text(plan, field)
    return row


def pending_members(plans, rules):
    topic, scope = set(), set()
    for row in select(plans, rules, "review")["rows"]:
        for reason in row["reasons"]:
            if reason["result"] != "review":
                continue
            (topic if reason["rule"] in TOPIC_RULES else scope).add(row["id"])
    return {"topic": {"plan_count": len(topic), "members": sorted(topic)},
            "scope": {"plan_count": len(scope), "members": sorted(scope)}}


def export_plans(db, output, *, rules, status=None, by="tag", ids=None, group=None, unassigned=False, pending=None):
    """Write one readable row per selected plan; --group restricts to confirmed members first."""
    require(by in ("tag", "category"), "export group field")
    require(not (group is not None and unassigned), "choose --group or --unassigned")
    if group is not None:
        require(isinstance(group, str) and group.strip(), "--group")
    if pending is not None:
        require(pending in ("topic", "scope"), "--pending")
        if status is None:
            status = "review"
        else:
            require(status in ("review", "all"), "--pending requires review or all status")
    if ids is not None:
        require(not rules and status is None and group is None and not unassigned and pending is None,
                "--ids cannot be combined with filters")
    plans = history(db, latest=True)
    population = plans
    if group is not None:
        wanted = fold(group)
        population = [plan for plan in plans if wanted in reports.membership(plan, by)[0]]
    elif unassigned:
        population = [plan for plan in plans if not reports.membership(plan, by)[0]]
    if ids is not None:
        ordered = sorted(ids)
        selection = select(by_id(population, ordered), {})
        selection["rules"] = {"ids": ordered}
        for row in selection["rows"]:
            row["reasons"].append({"rule": "id", "target": row["id"], "result": "match", "reason": "explicit ID"})
    else:
        selection = select(population, rules, status)
    pending_list = pending_members(population, rules)
    rows = selection["rows"]
    if pending is not None:
        rows = [row for row in rows if pending in pending_kind(row).split(";")]
    scope = {"by": by, "group": fold(group) if group is not None else None, "unassigned": bool(unassigned)}
    table = [plan_row(row, selection, by, scope) for row in rows]
    written = export.write_table(output, PLAN_COLUMNS, table)
    return {"written": written, "format": "csv", "table": "plans",
            "counts": selection["counts"], "pending": pending_list}


def compact(value):
    if isinstance(value, dict) and "state" in value:
        if "value" in value:
            return f"{value['state']}:{compact(value['value'])}"
        return value["state"]
    return value if isinstance(value, str) else canonical(value)


def signal_reasons_text(reasons):
    parts = []
    for reason in reasons:
        item = (f"{reason['rule']}: {reason['result']} (actual={compact(reason.get('actual'))}, "
                f"target={compact(reason.get('target'))}")
        if reason.get("reason"):
            item += f", {reason['reason']}"
        parts.append(item + ")")
    return "; ".join(parts)


def event_side_text(field, point):
    if not point or "value" not in point:
        return ""
    if field == "quote" and point.get("evidence_by_key"):
        box = point["value"]
        value = dict(box["value"]) if box.get("state") == "OBSERVED" else dict(box)
        value["_evidence_by_key"] = point["evidence_by_key"]
        return canonical(value)
    return point_text(field or "program_status", point["value"])


def evidence_urls(point):
    if not point:
        return ""
    urls = []
    for item in point.get("evidence", []):
        for candidate in (item.get("url"), item.get("source_url"),
                          (item.get("status_evidence") or {}).get("url")):
            if candidate and candidate not in urls:
                urls.append(candidate)
    return "; ".join(urls)


def status_quote(point):
    if not point:
        return ""
    for item in point.get("evidence", []):
        evidence = item.get("status_evidence")
        if evidence and evidence.get("quote"):
            return evidence["quote"]
    return ""


def signal_row(record, rules, rule_source, merchants, collection):
    event = record["event"]
    field = event["field"]
    before, after = event.get("before"), event.get("after")
    scope = event.get("scope", {})
    return {
        "event_id": record["event_id"],
        "revision": "" if record["revision"] is None else str(record["revision"]),
        "seq": "" if record["seq"] is None else str(record["seq"]),
        "event_status": record["event_status"],
        "change_kind": record.get("change_kind") or "",
        "historical": "" if record.get("historical") is None else ("true" if record["historical"] else "false"),
        "status": record["status"],
        "plan_id": event["plan_id"],
        "merchant": merchants.get(event["plan_id"], ""),
        "event_type": event["type"],
        "field": field or "",
        "observed_at": event["observed_at"],
        "before": event_side_text(field, before),
        "after": event_side_text(field, after),
        "delta": event.get("delta") or "",
        "unit": event.get("unit") or "",
        "direction": event.get("direction") or "",
        "comparable": "true" if event.get("comparable") else "false",
        "reason": event.get("reason") or "",
        "warnings": "; ".join(event.get("warnings", [])),
        "before_observed_at": before["observed_at"] if before else "",
        "after_observed_at": after["observed_at"] if after else "",
        "before_urls": evidence_urls(before),
        "after_urls": evidence_urls(after),
        "status_quote": status_quote(after),
        "scope_category": point_text("category", scope["category"]) if scope.get("category") else "",
        "scope_tags": point_text("tags", scope["tags"]) if scope.get("tags") else "",
        "reasons": signal_reasons_text(record["reasons"]),
        "rules": canonical(rules),
        "collection": canonical(collection) if collection is not None else "",
        "rule_source": rule_source,
    }


def export_signals(db, output, rules, *, status="match", rule_source="inline", collection=None):
    """Write one readable row per evaluated signal event, reusing the signals query."""
    require(status in ("all", *(name.lower() for name in signals.STATUSES)), "signal status")
    if db.exists():
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.execute("BEGIN")
            try:
                result = signals.query(db, rules, status=status, collection=collection, _db=conn)
                merchants = {plan["id"]: plan["versions"][0]["merchant"] for plan in snapshot(conn)}
            finally:
                conn.rollback()
    else:
        result = signals.query(db, rules, status=status, collection=collection)
        merchants = {}
    table = [signal_row(row, result["rules"], rule_source, merchants, collection) for row in result["rows"]]
    written = export.write_table(output, SIGNAL_COLUMNS, table)
    return {"written": written, "format": "csv", "table": "signals",
            "outcome": result["outcome"], "event_counts": result["event_counts"],
            "plan_counts": result["plan_counts"],
            "attribution_issues": result["coverage"].get("attribution_issues", [])}
