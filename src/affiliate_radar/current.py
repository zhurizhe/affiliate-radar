"""A snapshot is the complete set of versions at the latest UTC instant."""
import re
from .model import FIELDS, canonical, identifier


def recurrence_warning(row):
    """Flag narrow textual counterexamples without rewriting the source label."""
    flag, terms = row["recurring"], row["conditions"]
    if flag["state"] != "OBSERVED" or terms["state"] != "OBSERVED":
        return None
    text = " ".join(terms["value"].casefold().split())
    positive = re.sub(r"\b(?:non[- ]?|no |not |without )recurring\b", "", text)
    mentions_recurring = re.search(r"\brecurring\b", positive)
    if not flag["value"] and mentions_recurring:
        return "one-time flag with recurring terms"
    if flag["value"] and not mentions_recurring and re.search(r"\bfirst payment\b", text):
        return "recurring flag with first-payment terms"
    return None


def effective_row(row):
    """Apply in-memory historical reinterpretation before latest-plan filtering."""
    from .events import reinterpret
    overrides = reinterpret(row)
    if not overrides:
        return row
    result = dict(row)
    for field, box in overrides.items():
        result[field] = box
    return result


def current(rows):
    latest = {}
    for row in rows:
        row = effective_row(row)
        key = identifier(row)
        versions = latest.get(key)
        time = row["observed_at"]
        if not versions or time > versions[0]["observed_at"]:
            latest[key] = [row]
        elif time == versions[0]["observed_at"]:
            versions.append(row)
    result = []
    for key, versions in sorted(latest.items()):
        conflicts = []
        if len(versions) > 1:
            versions.sort(key=canonical)
            for field in FIELDS:
                values = {(r[field]["state"], canonical(r[field].get("value"))) for r in versions}
                if len(values) > 1:
                    conflicts.append(field)
        warnings = sorted({warning for v in versions if (warning := recurrence_warning(v))})
        result.append({"id": key, "versions": versions, "conflicts": conflicts,
                       "warnings": {"recurring": warnings} if warnings else {}})
    return result
