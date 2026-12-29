"""Deterministic observed changes and append-only revisions, never market predictions."""
from contextlib import closing, nullcontext
from itertools import groupby
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import sqlite3

from .files import decode
from .model import canonical, require, text

CHANGE_FIELDS = ("product", "category", "tags", "website", "signup_url", "channel", "market", "promotion",
                 "commission", "event", "recurring", "duration", "conditions", "cookie_days",
                 "payout", "approval", "refund", "restrictions", "quote")
QUOTE_KEYS = ("commission", "payout", "restrictions")
NUMERIC = {"commission", "cookie_days", "payout"}
BASIS = {"commission": ("event", "product", "conditions", "recurring", "duration"),
         "cookie_days": ("conditions",), "payout": ("conditions",)}


def unique(items):
    return [decode(item) for item in sorted({canonical(item) for item in items})]


def effective_box(version, field):
    """Stored field box with supported historical reinterpretation applied in memory."""
    box = version["program_status"] if field == "program_status" else version["observation"][field]
    if field in ("commission", "duration"):
        override = reinterpret(version["observation"]).get(field)
        if override is not None:
            box = override
    return box


def reference(version, field=None):
    row = version["observation"]
    result = {"observation_id": hashlib.sha256(canonical(row).encode()).hexdigest(),
              "observed_at": row["observed_at"], "source_url": row["source_url"],
              "version": row.get("version")}
    if field is not None:
        box = effective_box(version, field)
        result["field_evidence"] = box
        result["url"] = box.get("url", row["source_url"])
    if field == "program_status":
        result["status_evidence"] = version["status_evidence"]
    return result


QUOTE_SENTINEL = object()
COMMISSION_RAW_FIELDS = {
    "openaffiliate-api": {
        "mode": ("commission",), "value": ("commission",), "currency": ("commission",),
        "rate": ("commission",), "type": ("commission", "recurring", "event"),
        "duration": ("duration",), "conditions": ("conditions",),
    },
    "klibon": {
        "type": ("commission", "recurring"), "percent": ("commission",),
        "amount": ("commission",), "currency": ("commission",),
        "recurring": ("recurring",), "duration_months": ("duration",),
    },
}
PAYOUT_RAW_FIELDS = {"minimum": ("payout",), "currency": ("payout",)}
QUOTE_CONFLICTS = {"commission": ("commission",), "payout": ("payout",), "restrictions": ()}
QUOTE_DEFAULTS = frozenset(("commission", "recurring", "duration", "conditions", "event", "product"))


def reinterpret(observation):
    """Recompute fields with changed mapping from stored raw evidence under current rules."""
    source = observation.get("source")
    if source == "openaffiliate-api":
        from .openaffiliate_api import reinterpret as current
        return current(observation)
    if source == "klibon":
        from .klibon import reinterpret as current
        return current(observation)
    return {}


def quote_value(version, key):
    if key not in version["field_coverage"]:
        return QUOTE_SENTINEL
    raw = version["observation"].get("raw")
    if not isinstance(raw, dict) or key not in raw:
        return QUOTE_SENTINEL
    return raw[key]


def quote_states(snapshot):
    """Per-key raw quote observations at one instant, after coverage and attribution filtering."""
    pending = {issue["field"] for issue in snapshot.get("attribution_issues", [])}
    states = {}
    for key in QUOTE_KEYS:
        if key in pending:
            continue
        pairs = []
        for version in snapshot["versions"]:
            value = quote_value(version, key)
            if value is not QUOTE_SENTINEL:
                pairs.append((version, value))
        if not pairs:
            continue
        values = unique(value for _, value in pairs)
        evidence = unique(reference(version) for version, _ in pairs)
        by_version = {}
        for version, value in pairs:
            by_version[canonical(reference(version))] = value
        if len(values) == 1:
            states[key] = {"state": "OBSERVED", "value": values[0], "values": None,
                           "observed_at": snapshot["observed_at"], "evidence": evidence,
                           "by_version": by_version}
        else:
            states[key] = {"state": "CONFLICT", "value": None, "values": values,
                           "observed_at": snapshot["observed_at"], "evidence": evidence,
                           "by_version": by_version}
    return states


def quote_state_key(state):
    return canonical([state["state"], state["values"] if state["state"] == "CONFLICT" else state["value"]])


def quote_residual(key, value, source):
    """Whole raw value for sources without a registered field mapping."""
    if key == "commission" and isinstance(value, dict) and source in COMMISSION_RAW_FIELDS:
        return canonical({})
    if key == "payout" and isinstance(value, dict):
        return canonical({name: item for name, item in value.items()
                          if name not in PAYOUT_RAW_FIELDS})
    return canonical(value)


def raw_diff(before, after):
    if not isinstance(before, dict) or not isinstance(after, dict):
        return None
    return [name for name in sorted(set(before) | set(after))
            if (name in before) != (name in after)
            or canonical(before[name]) != canonical(after[name])]


def _observed(box):
    return box.get("value") if isinstance(box, dict) and box.get("state") == "OBSERVED" else None


def _fee(box):
    value = _observed(box)
    return value if isinstance(value, dict) else None


def _same_number(left, right):
    try:
        return Decimal(str(left)) == Decimal(str(right))
    except (InvalidOperation, ValueError, TypeError):
        return False


def _open_side(name, box, raw):
    fee = _fee(box)
    if name == "value":
        return fee is not None and fee.get("mode") in ("percent", "fixed") and _same_number(
            fee.get("amount"), raw.get("value"))
    if name == "currency":
        return fee is not None and fee.get("mode") == "fixed" and fee.get("currency") == raw.get("currency")
    if name == "rate":
        if fee is None:
            return False
        if fee.get("mode") in ("conditional", "tiered", "hybrid"):
            return fee.get("rate") == raw.get("rate")
        if fee.get("mode") in ("percent", "fixed"):
            from .openaffiliate_api import single_value
            return single_value(raw.get("mode"), raw.get("rate"), raw.get("value"), raw.get("currency"))
        return False
    return False


def _open_fee_key(name, before, after, changed):
    if name == "conditions":
        return "conditions" in changed
    if name == "duration":
        return "duration" in changed
    if name == "type":
        return any(field in changed for field in ("commission", "recurring", "event"))
    if name == "mode":
        return "commission" in changed
    if name not in ("value", "currency", "rate") or "commission" not in changed:
        return False
    return (_open_side(name, changed["commission"][0], before)
            and _open_side(name, changed["commission"][1], after))


def _klibon_side(name, box, raw):
    fee = _fee(box)
    if fee is None:
        return False
    if name == "percent":
        return fee.get("mode") == "percent" and _same_number(fee.get("amount"), raw.get("percent"))
    if name == "amount":
        from .klibon import major
        if fee.get("mode") != "fixed" or raw.get("currency") != fee.get("currency"):
            return False
        try:
            amount = major(raw.get("amount"), raw.get("currency"))
        except Exception:
            return False
        return _same_number(fee.get("amount"), amount)
    if name == "currency":
        return fee.get("mode") == "fixed" and fee.get("currency") == raw.get("currency")
    return False


def _klibon_key(name, before, after, changed):
    if name == "duration_months":
        return "duration" in changed
    if name == "recurring":
        return "recurring" in changed
    if name == "type":
        return any(field in changed for field in ("commission", "recurring", "event"))
    if "commission" not in changed:
        return False
    return (_klibon_side(name, changed["commission"][0], before)
            and _klibon_side(name, changed["commission"][1], after))


def _payout_side(name, box, raw):
    value = _observed(box)
    if not isinstance(value, dict):
        return False
    if name == "minimum":
        return _same_number(value.get("amount"), raw.get("minimum"))
    if name == "currency":
        return value.get("currency") == raw.get("currency")
    return False


def _payout_key(name, before, after, changed):
    if "payout" not in changed:
        return False
    return (_payout_side(name, changed["payout"][0], before)
            and _payout_side(name, changed["payout"][1], after))


def quote_explained(key, before, after, changed, source):
    if before["state"] == "CONFLICT" or after["state"] == "CONFLICT":
        return False
    a, b = before["value"], after["value"]
    if key == "commission":
        mapping = COMMISSION_RAW_FIELDS.get(source)
        if mapping is None:
            if quote_residual(key, a, source) != quote_residual(key, b, source):
                return False
            return bool(set(changed).intersection(QUOTE_DEFAULTS))
        diff = raw_diff(a, b)
        if diff is None:
            return False
        # A state change to or from ESTIMATED/UNKNOWN/NA is already the commission
        # event's full meaning; do not duplicate the accompanying raw text change.
        if "commission" in changed and any(
                box.get("state") != "OBSERVED" for box in changed["commission"]):
            return True
        # Each changed raw sub-item must be fully represented by a canonical change,
        # not merely share a canonical field that changed for another reason.
        if source == "openaffiliate-api":
            return all(_open_fee_key(name, a, b, changed) for name in diff)
        if source == "klibon":
            return all(_klibon_key(name, a, b, changed) for name in diff)
        return all(set(changed).intersection(mapping.get(name, ())) for name in diff)
    if key == "payout":
        diff = raw_diff(a, b)
        if diff is None:
            return a == b and "payout" in changed
        return all(_payout_key(name, a, b, changed) for name in diff)
    if key == "restrictions":
        return "restrictions" in changed
    return False


def quote_side(states):
    if any(state["state"] == "CONFLICT" for state in states.values()):
        version_keys = sorted({version_key for state in states.values()
                               for version_key in state.get("by_version", {})})
        versions = []
        if version_keys:
            for version_key in version_keys:
                box = {}
                for key, state in states.items():
                    mapping = state.get("by_version", {})
                    if version_key in mapping:
                        box[key] = mapping[version_key]
                if box:
                    versions.append({"state": "OBSERVED", "value": {name: box[name] for name in sorted(box)}})
        else:
            merged = [{}]
            for key, state in states.items():
                if state["state"] == "CONFLICT":
                    expanded = []
                    for base in merged:
                        for value in state["values"]:
                            expanded.append(dict(base, **{key: value}))
                    merged = expanded
                else:
                    for base in merged:
                        base[key] = state["value"]
            versions = [{"state": "OBSERVED", "value": {name: base[name] for name in sorted(base)}}
                        for base in merged]
        value = {"state": "CONFLICT", "versions": unique(versions)}
    else:
        value = {"state": "OBSERVED", "value": {key: state["value"] for key, state in states.items()}}
    times = {state["observed_at"] for state in states.values()}
    groups = {(state["observed_at"], canonical(state["evidence"])) for state in states.values()}
    side = {"observed_at": next(iter(times)) if len(times) == 1 else None, "value": value,
            "evidence": unique(item for state in states.values() for item in state["evidence"])}
    if len(groups) > 1:
        side["evidence_by_key"] = {key: state["evidence"] for key, state in states.items()}
    return side


def point(snapshot, field):
    versions = [v for v in snapshot["versions"] if field in v["field_coverage"]]
    facts = [fact for fact in snapshot.get("certain", []) if fact["field"] == field]
    if not versions and not facts:
        return None
    boxes = [effective_box(version, field) for version in versions]
    for fact in facts:
        if field in ("commission", "duration") and fact["versions"]:
            boxes.extend(effective_box(version, field) for version in fact["versions"])
        else:
            boxes.append(fact["value"])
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


def comparison(field, before, after, *, quote_conflict=False):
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
    if quote_conflict and field in ("commission", "payout"):
        return reject("quote_conflict")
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
    events, previous, quote_previous, quote_conflicts = [], {}, {}, {}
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
        quote_now = quote_states(snapshot)
        conflict_fields = {field for quote_key, state in quote_now.items()
                           if state["state"] == "CONFLICT" for field in QUOTE_CONFLICTS[quote_key]}
        changed = {}
        for field in CHANGE_FIELDS:
            if field == "quote":
                continue
            if field in pending:
                previous.pop(field, None)
                quote_conflicts.pop(field, None)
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
                prior_conflict = quote_conflicts.get(field, False) or field in conflict_fields
                append("field_changed", field, snapshot, before, after,
                       comparison(field, before, after, quote_conflict=prior_conflict))
                changed[field] = (before["value"], after["value"])
            previous[field] = after
            if field in NUMERIC:
                quote_conflicts[field] = field in conflict_fields
        source = snapshot["versions"][0]["observation"].get("source") if snapshot["versions"] else None
        pending_quote = {}
        for quote_key in QUOTE_KEYS:
            state = quote_now.get(quote_key)
            if state is None:
                continue
            before_state = quote_previous.get(quote_key)
            if (before_state is not None
                    and quote_state_key(before_state) != quote_state_key(state)
                    and not quote_explained(quote_key, before_state, state, changed, source)):
                pending_quote[quote_key] = (before_state, state)
            quote_previous[quote_key] = state
        if pending_quote:
            before = quote_side({name: pair[0] for name, pair in pending_quote.items()})
            after = quote_side({name: pair[1] for name, pair in pending_quote.items()})
            append("field_changed", "quote", snapshot, before, after, comparison("quote", before, after))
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
