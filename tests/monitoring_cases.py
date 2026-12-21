"""Step 26 independent synthetic inputs and frozen expectations; no product imports.

This is an oracle for later implementation tests, not a monitoring implementation.
JSON files are standard contract-1 input; batch/status extras stay in this module.
"""
from copy import deepcopy

T1 = "2026-01-10T00:00:00Z"
T2 = "2026-01-11T00:00:00Z"
T3 = "2026-01-12T00:00:00Z"
T4 = "2026-01-13T00:00:00Z"
T5 = "2026-01-14T00:00:00Z"


def row(time=T1, amount=20, **changes):
    result = dict(
        source="demo", source_id="A", merchant="Pine",
        source_url="https://example.org/A/" + time[:10], observed_at=time,
        product=None, category="backup", tags=["backup", "storage"],
        channel="N1", market="US", promotion=["content"],
        commission={"mode": "percent", "amount": amount}, event="sale",
        recurring=True, duration="first 12 months",
        conditions=None,
        restrictions=["No branded keyword bidding"], cookie_days=0,
        payout={"amount": 50, "currency": "USD"},
    )
    result.update(deepcopy(changes))
    return result


PERIODS = [row(T1, 20), row(T2, 30), row(T3, 25)]
# Frozen event rows, not calculated from the input by product code.
EXPECTED_PERIODS = [
    {"type": "first_observed", "field": None, "before": None, "after": T1,
     "delta": None, "unit": None, "direction": None},
    {"type": "field_changed", "field": "commission", "before": T1, "after": T2,
     "delta": "10", "unit": "percentage_point", "direction": "up"},
    {"type": "field_changed", "field": "commission", "before": T2, "after": T3,
     "delta": "-5", "unit": "percentage_point", "direction": "down"},
]
ORDERS = {
    "forward": [0, 1, 2], "reverse": [2, 1, 0],
    "late": [0, 2, 1], "replay": [0, 1, 2, 2, 1, 0],
}
LATE_EXPECTED = {
    "before_insert": {"after": T3, "before": T1, "delta": "5", "revision": 1},
    "after_insert": {"after": T3, "before": T2, "delta": "-5", "revision": 2},
    "new_event": {"after": T2, "delta": "10"},
    "old_status": "superseded", "business_new_for_revision": False,
}
WINDOWS = [
    {"start": T1, "end": T2, "event_after": [T1]},
    {"start": T2, "end": T3, "event_after": [T2]},
    {"start": T3, "end": T4, "event_after": [T3]},
    {"start": T4, "end": T5, "event_after": []},
]
RULES = [
    {"direction": "up", "minimum": "10", "expected": "MATCH"},
    {"direction": "up", "minimum": "11", "expected": "NO_MATCH"},
    {"direction": "down", "minimum": "10", "expected": "NO_MATCH"},
]

# Each case is isolated; changes are complete rows, not patches submitted to radar.
CASES = {
    "different_currency": {
        "rows": [row(commission={"mode": "fixed", "amount": 15, "currency": "USD"}),
                 row(T2, commission={"mode": "fixed", "amount": 20, "currency": "EUR"})],
        "changed": ["commission"], "numeric": None, "reason": "currency_changed"},
    "event_changed": {
        "rows": [row(), row(T2, 30, event="registration")],
        "changed": ["commission", "event"], "numeric": None, "reason": "event_changed"},
    "duration_changed": {
        "rows": [row(), row(T2, 30, duration="first 6 months")],
        "changed": ["commission", "duration"], "numeric": None, "reason": "duration_changed"},
    "product_changed": {
        "rows": [row(product="standard plan"), row(T2, 30, product="premium plan")],
        "changed": ["commission", "product"], "numeric": None, "reason": "product_changed"},
    "conditions_changed": {
        "rows": [row(conditions="All sales"), row(T2, 30, conditions="Only first sales")],
        "changed": ["commission", "conditions"], "numeric": None, "reason": "conditions_changed"},
    "one_sided_scope": {
        "rows": [row(), row(T2, 30, conditions="Only first sales")],
        "changed": ["commission", "conditions"], "numeric": None, "reason": "conditions_missing_one_side"},
    "restrictions_only": {
        "rows": [row(), row(T2, restrictions=["No paid advertisements"])],
        "changed": ["restrictions"], "numeric": None, "reason": "text_only"},
    "cookie_zero": {
        "rows": [row(), row(T2, cookie_days=30)],
        "changed": ["cookie_days"], "numeric": "30", "reason": "comparable", "unit": "day"},
    "unknown": {
        "rows": [row(), row(T2, commission=None)],
        "changed": ["commission"], "numeric": None, "reason": "unknown"},
    "estimated": {
        "rows": [row(), row(T2, commission={"state": "ESTIMATED", "value":
                  {"mode": "percent", "amount": 30}, "reason": "synthetic estimate"})],
        "changed": ["commission"], "numeric": None, "reason": "estimated"},
    "na": {
        "rows": [row(), row(T2, commission={"state": "NA"})],
        "changed": ["commission"], "numeric": None, "reason": "not_applicable"},
    "mixed": {
        "rows": [row(), row(T2, commission={"mode": "hybrid", "rate": "10% + USD 5"})],
        "changed": ["commission"], "numeric": None, "reason": "composite_rate"},
    "both_unreported_scope": {
        "rows": [row(conditions=None), row(T2, 30, conditions=None)],
        "changed": ["commission"], "numeric": "10", "reason": "comparable_unreported_scope",
        "unit": "percentage_point"},
    "same_time_commission_conflict": {
        "rows": [row(), row(T2, 30), row(T2, 40, source_url="https://example.org/A/alternate")],
        "changed": ["commission"], "numeric": None, "reason": "commission_conflict",
        "versions_at_t2": 2},
    "unrelated_conflict": {
        "rows": [row(), row(T2, 30), row(T2, 30, tags=["other"],
                source_url="https://example.org/A/alternate")],
        "changed": ["commission", "tags"], "numeric": "10", "reason": "comparable",
        "unit": "percentage_point", "conflicts": ["tags"]},
    "same_time_same_value": {
        "rows": [row(), row(T2, 30), row(T2, 30, source_url="https://example.org/A/alternate")],
        "changed": ["commission"], "numeric": "10", "reason": "comparable",
        "unit": "percentage_point", "versions_at_t2": 2, "conflicts": []},
    "timezone_replay": {
        "rows": [row(), row("2026-01-10T08:00:00+08:00",
                            source_url="https://example.org/A/2026-01-10")],
        "changed": [], "numeric": None, "reason": "duplicate", "observations": 1},
    "unknown_barrier": {
        "rows": [row(), row(T2, commission=None), row(T3, 25)],
        "changed": ["commission"], "numeric": None, "reason": "no_bridge_over_unknown"},
    "cross_source": {
        "rows": [row(), row(T2, 30, source="other")],
        "changed": [], "numeric": None, "reason": "two_first_observed", "plans": 2},
    "same_name_channels": {
        "rows": [row(), row(T2, 30, source_id="B", channel="N2")],
        "changed": [], "numeric": None, "reason": "two_first_observed", "plans": 2},
    "payout_down": {
        "rows": [row(), row(T2, payout={"amount": 40, "currency": "USD"})],
        "changed": ["payout"], "numeric": "-10", "unit": "USD", "reason": "comparable"},
}

CLOSED_EVIDENCE = {"quote": "The Pine affiliate program is closed.",
                   "url": "https://example.org/A/closed", "observed_at": T4, "version": None}
# Batch annotations are separate from the standard input rows.
LIFECYCLE = [
    {"time": T1, "outcome": "SUCCESS", "present": True, "status": "ACTIVE", "observation": row(), "events": ["first_observed"]},
    {"time": T2, "outcome": "SUCCESS", "present": True, "status": "ACTIVE", "observation": row(T2, 30), "events": ["field_changed"]},
    {"time": "2026-01-11T12:00:00Z", "outcome": "FAILED", "failure": "request_failed", "events": []},
    {"time": T3, "outcome": "SUCCESS", "present": False, "events": []},
    {"time": T4, "outcome": "SUCCESS", "present": True, "status": "CLOSED",
     "evidence": CLOSED_EVIDENCE, "observation": row(T4, 30), "events": ["closed"]},
    {"time": T5, "outcome": "SUCCESS", "present": True, "status": "CLOSED",
     "evidence": dict(CLOSED_EVIDENCE, observed_at=T5), "observation": row(T5, 30), "events": []},
]
CLOSE_COUNTEREXAMPLES = {
    "http_404": "FAILED", "three_absences": "NO_CLOSE", "blank_terms": "NO_CLOSE",
    "closed_without_quote": "REJECT_BATCH", "closed_wrong_evidence_time": "REJECT_BATCH",
    "estimated_closed": "REVIEW", "same_time_active_closed": "REVIEW",
    "closed_unknown_closed": "ONE_CLOSE", "closed_active_closed": "TWO_CLOSES",
}
COVERAGE = {
    "batch_id": "synthetic-catalog-v1", "attempt_id": "attempt-1", "source": "demo",
    "source_version": None,
    "scope": {"catalog": "all", "detail_ids": ["A", "B"]}, "scope_revision": 1,
    "started_at": T2, "completed_at": T2, "outcome": "SUCCESS",
    "list_coverage": {"requested_pages": [1, 2], "received_pages": [1, 2],
                      "ids": ["A", "B", "C"], "complete": True},
    "detail_coverage": {"requested_ids": ["A", "B"], "ids": ["A", "B"], "complete": True},
    "list_fields": ["merchant", "tags"], "detail_fields": ["commission", "event", "conditions"],
    "expected": {"catalog_count": 3, "detail_count": 2, "uncovered_detail": ["C"],
                 "commission_cleared_by_list": False, "close_count": 0},
}
BATCH_FAILURES = ["duplicate_page", "missing_page", "rate_limit_exhausted", "interrupted",
                  "permission_expired", "detail_identity_mismatch"]
BASELINES = {
    "first_success": {"first_observed": ["A", "B"], "default_new_report": []},
    "second_success": {"changed": ["A"], "first_observed": ["C"], "absent": ["B"],
                       "closed": [], "default_new_report": ["A", "C"]},
    "same_third_success": {"default_new_report": []},
    "scope_expanded": {"new_baseline": ["D"], "market_launch_claim": False},
}
