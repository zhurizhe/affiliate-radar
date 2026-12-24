"""Evaluate only selected evidence, without combining incompatible amounts."""
from decimal import Decimal, InvalidOperation
from .model import FIELDS, currency, number, require

STATUSES = ("match", "review", "exclude")
MODES = ("percent", "fixed", "tiered", "hybrid", "conditional")
FIELDS_BY_RULE = {
    "name": "merchant", "category": "category", "tag": "tags", "channel": "channel",
    "market": "market", "promotion": "promotion", "mode": "commission",
    "percent_min": "commission", "fixed_min": "commission", "recurring": "recurring",
    "payout_max": "payout", "cookie_min_days": "cookie_days",
}


def add_filters(parser):
    for key in ("name", "category", "tag", "channel", "market", "promotion"):
        parser.add_argument("--" + key)
    parser.add_argument("--mode", choices=MODES)
    parser.add_argument("--recurring", action="store_true", default=None)
    parser.add_argument("--cookie-min-days", type=int)
    parser.add_argument("--percent-min")
    for flag in ("--payout-max", "--fixed-min"):
        parser.add_argument(flag, nargs=2, metavar=("AMOUNT", "CURRENCY"))
    parser.add_argument("--missing", choices=FIELDS)
    parser.add_argument("--status", choices=(*STATUSES, "all"))


def filters(args):
    rules = {}
    for key in (*FIELDS_BY_RULE, "missing"):
        value = getattr(args, key)
        if value is None:
            continue
        label = "--" + key.replace("_", "-")
        if isinstance(value, str):
            value = value.strip()
            require(value, label)
        if key in ("fixed_min", "payout_max"):
            try:
                amount = number(Decimal(value[0].strip()), label)
            except InvalidOperation:
                require(False, label)
            currency(value[1], label)
            value = [amount, value[1]]
        if key == "percent_min":
            try:
                value = number(Decimal(value.strip()), label)
            except InvalidOperation:
                require(False, label)
        if key == "cookie_min_days":
            require(value >= 0, label)
        if key == "market":
            require(len(value) == 2 and value.isascii() and value.isalpha(), label)
        rules[key] = value
    return rules


def fold(s):
    return s.strip().casefold()


def test_value(key, value, target):
    if key == "name":
        return fold(target) in fold(value)
    if key in ("tag", "promotion"):
        return fold(target) in map(fold, value)
    if key == "recurring":
        return value
    if key == "mode":
        return value["mode"] == target
    if key == "cookie_min_days":
        return value >= target
    if key in ("percent_min", "fixed_min"):
        if value["mode"] not in ("percent", "fixed"):
            return None
        if value["mode"] != key.split("_")[0]:
            return False
        if key == "percent_min":
            return value["amount"] >= target
    if key in ("fixed_min", "payout_max"):
        if value["currency"] != target[1]:
            return None
        return value["amount"] >= target[0] if key == "fixed_min" else value["amount"] <= target[0]
    return fold(value) == fold(target)


def evaluate(plan, key, target):
    field = target if key == "missing" else FIELDS_BY_RULE[key]
    if field in plan["conflicts"]:
        return "review", "CONFLICT"
    if key != "missing" and field in plan["warnings"]:
        return "review", "check terms against source flag"
    row = plan["versions"][0]
    box = {"state": "OBSERVED", "value": row[field]} if key == "name" else row[field]
    state = box["state"]
    if key == "missing":
        return ("match" if state == "UNKNOWN" else "exclude"), state
    if state != "OBSERVED":
        return ("exclude" if state == "NA" else "review"), state
    result = test_value(key, box["value"], target)
    if result is None:
        return "review", "incomparable"
    return ("match", "satisfied") if result else ("exclude", "not satisfied")


def select(plans, rules, status=None):
    counts = dict.fromkeys(STATUSES, 0)
    rows = []
    for plan in plans:
        reasons = []
        outcome = "match"
        for key, target in rules.items():
            verdict, why = evaluate(plan, key, target)
            reasons.append({"rule": key, "target": target, "result": verdict, "reason": why})
            if verdict == "exclude" or outcome == "match":
                outcome = verdict
        counts[outcome] += 1
        if (status or "match") in (outcome, "all"):
            rows.append(dict(plan, status=outcome, reasons=reasons))
    return dict(counts=counts, rules=rules, status=status or "match", rows=rows)


def by_id(plans, ids, minimum=1):
    index = {p["id"]: p for p in plans}
    require(len(ids) >= minimum, f"expected at least {minimum} IDs")
    require(len(set(ids)) == len(ids), "duplicate ID")
    require(all(key in index for key in ids), "unknown ID")
    return [index[key] for key in ids]


def compare(plans, ids):
    rows = by_id(plans, ids, minimum=2)
    columns = {}
    for field in ("merchant", "source_url", "observed_at", *FIELDS):
        columns[field] = [[version[field] for version in row["versions"]] for row in rows]
    return {"ids": ids, "rows": rows, "columns": columns,
            "differences": [key for key, cells in columns.items() if any(c != cells[0] for c in cells[1:])]}
