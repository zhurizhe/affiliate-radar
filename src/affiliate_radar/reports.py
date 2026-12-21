"""Report a selected population once per plan, independent of observation count."""
from .model import FIELDS, STATES
from .query import fold


def state(plan, key):
    return "CONFLICT" if key in plan["conflicts"] else plan["versions"][0][key]["state"]


def stats(selection, by):
    rows = selection["rows"]
    coverage = {}
    for field in FIELDS:
        counts = dict.fromkeys((*STATES, "CONFLICT"), 0)
        for row in rows:
            counts[state(row, field)] += 1
        coverage[field] = dict(counts=counts, flagged=sum(field in r["warnings"] for r in rows),
                               numerator=counts["OBSERVED"], denominator=len(rows),
                               ratio=counts["OBSERVED"] / len(rows) if rows else None)
    distribution = {}
    for row in rows:
        bucket = state(row, by)
        label = None
        if bucket == "OBSERVED":
            value = row["versions"][0][by]["value"]
            label = fold(value) if by == "category" else value["mode"]
        key = bucket, label
        distribution[key] = distribution.get(key, 0) + 1
    return dict(total=len(rows), counts=selection["counts"], status=selection["status"],
                rules=selection["rules"], by=by, coverage=coverage,
                distribution=[dict(state=s, key=k, count=n) for (s, k), n in sorted(distribution.items())])


def membership(row, by):
    field = "tags" if by == "tag" else "category"
    evidence = state(row, field)
    if evidence != "OBSERVED":
        return [], evidence
    value = row["versions"][0][field]["value"]
    return sorted({fold(v) for v in (value if by == "tag" else [value])}), evidence


def group(selection, by, key=None):
    key = key or selection["rules"].get(by)
    wanted = fold(key) if key else None
    groups = {wanted: []} if wanted else {}
    unassigned = []
    for row in selection["rows"]:
        labels, evidence = membership(row, by)
        member = dict(id=row["id"], status=row["status"], reasons=row["reasons"], warnings=row["warnings"],
                      gaps={k: state(row, k) for k in FIELDS if state(row, k) != "OBSERVED"})
        if not labels:
            unassigned.append(dict(member, reason=evidence))
        for label in labels:
            if not wanted or wanted == label:
                groups.setdefault(label, []).append(dict(member, included_by={by: label}))
    return dict(by=by, rules=selection["rules"], status=selection["status"], counts=selection["counts"],
                total=len(selection["rows"]), demand="UNKNOWN", unassigned=unassigned,
                groups=[dict(key=k, count=len(v), members=v) for k, v in sorted(groups.items())])
