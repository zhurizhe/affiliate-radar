"""Deterministic observed changes and append-only revisions, never market predictions."""
from contextlib import closing, nullcontext
from itertools import groupby
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import sqlite3

from .files import decode
from .model import canonical, require

CHANGE_FIELDS = ("product", "category", "tags", "website", "signup_url", "channel", "market", "promotion",
                 "commission", "event", "recurring", "duration", "conditions", "cookie_days",
                 "payout", "approval", "refund", "restrictions", "quote")
QUOTE_KEYS = ("commission", "payout", "restrictions")
NUMERIC = {"commission", "cookie_days", "payout"}
BASIS = {"commission": ("event", "product", "conditions", "recurring", "duration"),
         "cookie_days": ("conditions",), "payout": ("conditions",)}


def unique(items):
    return [decode(item) for item in sorted({canonical(item) for item in items})]


def reference(version, field=None):
    row = version["observation"]
    result = {"observation_id": hashlib.sha256(canonical(row).encode()).hexdigest(),
              "observed_at": row["observed_at"], "source_url": row["source_url"],
              "version": row.get("version")}
    if field is not None:
        box = version["program_status"] if field == "program_status" else row[field]
        result["field_evidence"] = box
        result["url"] = box.get("url", row["source_url"])
    if field == "program_status":
        result["status_evidence"] = version["status_evidence"]
    return result


def quote_box(version):
    """Approved stored quote text only: no response metadata, notes or marketing text."""
    raw = version["observation"].get("raw")
    if not isinstance(raw, dict):
        return None
    value = {key: raw[key] for key in QUOTE_KEYS if key in raw}
    return {"state": "OBSERVED", "value": value} if value else None


def point(snapshot, field):
    if field == "quote":
        pairs = [(v, quote_box(v)) for v in snapshot["versions"]]
        pairs = [(v, box) for v, box in pairs if box is not None]
        if not pairs:
            return None
        values = unique({k: box[k] for k in ("state", "value")} for _, box in pairs)
        value = values[0] if len(values) == 1 else {"state": "CONFLICT", "versions": values}
        return {"observed_at": snapshot["observed_at"], "value": value,
                "evidence": unique(reference(v) for v, _ in pairs)}
    versions = [v for v in snapshot["versions"] if field in v["field_coverage"]]
    facts = [fact for fact in snapshot.get("certain", []) if fact["field"] == field]
    if not versions and not facts:
        return None
    boxes = [v["program_status"] if field == "program_status" else v["observation"][field] for v in versions]
    boxes.extend(fact["value"] for fact in facts)
    values = unique({k: b[k] for k in ("state", "value") if k in b} for b in boxes)
    value = values[0] if len(values) == 1 else {"state": "CONFLICT", "versions": values}
    references = [reference(v, field) for v in versions]
    for fact in facts:
        references.extend(reference(v, field) for v in fact["versions"])
    return {"observed_at": snapshot["observed_at"], "value": value,
            "evidence": unique(references)}


def state_reason(box, field):
    return {"UNKNOWN": "unknown", "ESTIMATED": "estimated", "NA": "not_applicable",
            "CONFLICT": field + "_conflict"}.get(box["state"])


def comparison(field, before, after):
    if field not in NUMERIC:
        conflict = field == "quote" and any(p["value"].get("state") == "CONFLICT" for p in (before, after))
        reason = "quote_conflict" if conflict else "text_only"
        return {"comparable": False, "reason": reason, "delta": None, "unit": None, "direction": None, "warnings": []}
    result = {"comparable": False, "reason": None, "delta": None, "unit": None, "direction": None,
              "warnings": sorted(set(before.get("warnings", []) + after.get("warnings", [])))}
    def reject(reason):
        result["reason"] = reason
        return result
    for p in (before, after):
        reason = state_reason(p["value"], field)
        if reason:
            return reject(reason)
    for dep in BASIS[field]:
        if before["basis"].get(dep, {}).get("attribution_unresolved") or after["basis"].get(dep, {}).get("attribution_unresolved"):
            return reject("attribution_unresolved")
    old, new = before["value"]["value"], after["value"]["value"]
    if field == "commission":
        if old["mode"] not in ("percent", "fixed") or new["mode"] not in ("percent", "fixed"):
            return reject("composite_rate")
        if old["mode"] != new["mode"]:
            return reject("mode_changed")
        if old["mode"] == "fixed" and old["currency"] != new["currency"]:
            return reject("currency_changed")
        unit = "percentage_point" if old["mode"] == "percent" else old["currency"]
    elif field == "payout":
        if old["currency"] != new["currency"]:
            return reject("currency_changed")
        unit = old["currency"]
    else:
        unit = "day"
    for dep in BASIS[field]:
        a, b = before["basis"][dep]["value"], after["basis"][dep]["value"]
        required = dep == "event" or (dep == "duration" and
            before["basis"]["recurring"]["value"] == {"state": "OBSERVED", "value": True})
        if not required and a["state"] == b["state"] == "UNKNOWN":
            result["warnings"].append("unreported_" + dep)
            continue
        if not required and a["state"] == b["state"] == "NA":
            continue
        if a["state"] != "OBSERVED" or b["state"] != "OBSERVED":
            return reject(dep + "_unresolved")
        if canonical(a) != canonical(b):
            return reject(dep + "_changed")
    old = old["amount"] if isinstance(old, dict) else old
    new = new["amount"] if isinstance(new, dict) else new
    a, b = Decimal(str(old)), Decimal(str(new))
    with localcontext() as context:
        context.prec = max(28, max(a.adjusted(), b.adjusted()) - min(a.as_tuple().exponent, b.as_tuple().exponent) + 3)
        delta = b - a
    delta_text = format(delta, "f")
    if "." in delta_text:
        delta_text = delta_text.rstrip("0").rstrip(".")
    result.update(comparable=True, reason="comparable", delta=delta_text if delta else "0", unit=unit,
                  direction="up" if delta > 0 else "down" if delta < 0 else "flat")
    return result


def derive(snapshots):
    """A plan's complete, ordered timeline -> current event set; no persistence."""
    if not snapshots:
        return []
    events, previous = [], {}
    closed_phase = False
    previous_status = None
    key = snapshots[0]["id"]
    def append(kind, field, snapshot, before, after, calculated):
        scope = {name: (point(snapshot, name) or {"value": {"state": "UNKNOWN"}})["value"] for name in ("category", "tags")}
        events.append(dict(event_id=canonical([2, key, kind, field, snapshot["observed_at"]]),
                           plan_id=key, type=kind, field=field, observed_at=snapshot["observed_at"],
                           before=before, after=after, scope=scope, **calculated))
    empty = {"comparable": False, "reason": "not_numeric", "delta": None, "unit": None, "direction": None, "warnings": []}
    first = snapshots[0]
    append("first_observed", None, first, None,
           {"observed_at": first["observed_at"], "evidence": unique(reference(v) for v in first["versions"])}, empty)
    from .current import recurrence_warning
    for snapshot in snapshots:
        pending = {issue["field"] for issue in snapshot.get("attribution_issues", [])}
        changed = False
        for field in CHANGE_FIELDS:
            if field == "quote":
                continue
            if field in pending:
                previous.pop(field, None)
                continue
            after = point(snapshot, field)
            if after is None:
                continue  # not covered, unlike an explicit unknown
            if field in NUMERIC:
                after["warnings"] = sorted({warning for v in snapshot["versions"]
                    if (warning := recurrence_warning(v["observation"]))})
                basis = {}
                for dep in BASIS[field]:
                    if dep in pending:
                        basis[dep] = {"value": {"state": "UNKNOWN"}, "evidence": [],
                                      "attribution_unresolved": True}
                    else:
                        basis[dep] = point(snapshot, dep) or {"value": {"state": "UNKNOWN"}, "evidence": []}
                after["basis"] = basis
            before = previous.get(field)
            if before is not None and canonical(before["value"]) != canonical(after["value"]):
                append("field_changed", field, snapshot, before, after, comparison(field, before, after))
                changed = True
            previous[field] = after
        quote = point(snapshot, "quote")
        if quote is not None:
            before = previous.get("quote")
            if (not changed and before is not None
                    and canonical(before["value"]) != canonical(quote["value"])):
                append("field_changed", "quote", snapshot, before, quote, comparison("quote", before, quote))
            previous["quote"] = quote
        if "program_status" in pending:
            continue
        status = point(snapshot, "program_status")
        if status is None:
            continue
        prior_status = previous_status
        previous_status = status
        if status["value"]["state"] != "OBSERVED":
            continue
        if status["value"]["value"] == "ACTIVE":
            closed_phase = False
        elif not closed_phase:
            append("closed", None, snapshot, prior_status, status, empty)
            closed_phase = True
    return sorted(events, key=lambda event: (event["observed_at"], event["event_id"]))


def revise(db, ids, prior_latest=None, trigger_times=None):
    """Append only changed conclusions, in the caller's write transaction."""
    from .store import timeline
    recorded_at = datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    rows = timeline(None, ids=ids, _db=db)["rows"]
    for key, group in groupby(rows, key=lambda row: row["id"]):
        snapshots = list(group)
        desired = {event["event_id"]: event for event in derive(snapshots)}
        old = {}
        for eid, revision, content, status in db.execute(
                "SELECT event_id,revision,content,status FROM signal_revisions WHERE plan_id=? ORDER BY revision", (key,)):
            old[eid] = (revision, content, status)
        for eid in sorted(set(old) | set(desired)):
            prior = old.get(eid)
            event = desired.get(eid)
            if event is None:
                if prior[2] == "retracted":
                    continue
                event = decode(prior[1])
                # Cite the observations up to the retracted conclusion, including recovered
                # legacy evidence, rather than only the import that happened to trigger recomputation.
                event["retraction"] = {"reason": "recomputed_history", "evidence": unique(
                    reference(v, "program_status" if "program_status" in v["field_coverage"] else None)
                    for snapshot in snapshots
                    if snapshot["observed_at"] <= event["observed_at"]
                    for v in snapshot["versions"])}
                status, kind = "retracted", "retracted"
            else:
                status = "active"
                kind = "created" if prior is None else "reinstated" if prior[2] == "retracted" else "revised"
            content = canonical(event)
            if prior and prior[1] == content and prior[2] == status:
                continue
            historical = bool(prior_latest and prior_latest.get(key) and event["observed_at"] <= prior_latest[key])
            db.execute("""INSERT INTO signal_revisions
                (event_id,revision,plan_id,event_time,content,recorded_at,change_kind,status,historical)
                VALUES (?,?,?,?,?,?,?,?,?)""", (eid, prior[0] + 1 if prior else 1, key, event["observed_at"],
                content, recorded_at, kind, status, int(historical)))


def query(path, *, ids=None, start=None, end=None, revisions=False, since_seq=None, _db=None, _timeline=None):
    """Read effective events or immutable revisions; never upgrade a database."""
    from .store import history_arguments, timeline
    ids, start, end = history_arguments(ids, start, end)
    require(since_seq is None or type(since_seq) is int and since_seq >= 0, "revision position")
    result = {"window": {"start": start, "end": end}, "rows": [], "last_seq": 0}
    if _db is None and not path.exists():
        return result
    connection = nullcontext(_db) if _db is not None else closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))
    with connection as db:
        # One read transaction keeps last_seq and the revision rows on the same snapshot.
        if _db is None:
            db.execute("BEGIN")
        try:
            tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            has_revisions = "signal_revisions" in tables
            persisted, latest = [], {}
            if has_revisions:
                result["last_seq"] = db.execute("SELECT coalesce(max(seq),0) FROM signal_revisions").fetchone()[0]
                where, params = (" WHERE plan_id IN (" + ",".join("?" for _ in ids) + ")", list(ids)) if ids is not None else ("", [])
                if ids is None or ids:
                    for seq, eid, rev, key, content, recorded, kind, status, historical in db.execute(
                            "SELECT seq,event_id,revision,plan_id,content,recorded_at,change_kind,status,historical FROM signal_revisions" + where + " ORDER BY seq", params):
                        row = dict(seq=seq, event_id=eid, revision=rev, status=status, change_kind=kind,
                                   historical=bool(historical), recorded_at=recorded, event=decode(content), derived=False)
                        persisted.append(row)
                        latest[eid] = row
            if revisions:
                for row in persisted:
                    row["conclusion_status"] = row["status"]
                    if row["revision"] < latest[row["event_id"]]["revision"]:
                        row["status"] = "superseded"
                rows = persisted
            else:
                # Effective content is recomputed from the same field facts used by monitoring.
                # A stored revision may be reused only when its content is identical; otherwise
                # the row is derived and carries no persistent cursor or revision metadata.
                snapshots = _timeline if _timeline is not None else timeline(None, ids=ids, _db=db)
                rows = []
                for _, group in groupby(snapshots["rows"], key=lambda row: row["id"]):
                    for event in derive(list(group)):
                        stored = latest.get(event["event_id"])
                        if (stored is not None and stored["status"] == "active"
                                and canonical(stored["event"]) == canonical(event)):
                            rows.append(dict(stored, event=event, derived=False))
                        else:
                            rows.append(dict(seq=None, event_id=event["event_id"], revision=None, status="active",
                                             change_kind=None, historical=None, recorded_at=None,
                                             event=event, derived=True))
            result["rows"] = sorted([r for r in rows if (start is None or r["event"]["observed_at"] >= start)
                and (end is None or r["event"]["observed_at"] < end)
                and (since_seq is None or r["seq"] is not None and r["seq"] > since_seq)],
                key=(lambda r: r["seq"]) if revisions else (lambda r: (r["event"]["observed_at"], r["event_id"])))
        finally:
            if _db is None:
                db.rollback()
    return result
