"""Independent step-26 oracle self-checks, NOT acceptance of product monitoring."""
from datetime import datetime, timezone
from decimal import Decimal
import ast
import json
from pathlib import Path
import unittest

from tests import monitoring_cases as m


def utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


class MonitoringContract(unittest.TestCase):
    def test_offline_inputs_match_frozen_periods(self):
        for i, expected in enumerate(m.PERIODS, 1):
            path = Path(__file__).parent / "data" / "monitoring" / f"period-{i}.json"
            self.assertEqual(json.loads(path.read_text()), [expected])
            self.assertEqual(expected["source"] + ":" + expected["source_id"], "demo:A")
            self.assertTrue(expected["source_url"].startswith("https://example.org/"))

    def test_oracle_has_no_product_dependency(self):
        for name in ("monitoring_cases.py", "test_monitoring_contract.py"):
            tree = ast.parse(Path(__file__).with_name(name).read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    self.assertFalse(any("affiliate_radar" in a.name for a in node.names))
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn("affiliate_radar", node.module or "")

    def test_period_arithmetic_and_units(self):
        self.assertEqual([r["commission"]["amount"] for r in m.PERIODS], [20, 30, 25])
        for before, after, event in zip(m.PERIODS, m.PERIODS[1:], m.EXPECTED_PERIODS[1:]):
            delta = Decimal(str(after["commission"]["amount"])) - Decimal(str(before["commission"]["amount"]))
            self.assertEqual(delta, Decimal(event["delta"]))
            self.assertEqual(event["unit"], "percentage_point")
            self.assertEqual(event["before"], before["observed_at"])
            self.assertEqual(event["after"], after["observed_at"])
            self.assertNotEqual(before["source_url"], after["source_url"])

    def test_order_replay_final_input_sets(self):
        expected = {json.dumps(r, sort_keys=True) for r in m.PERIODS}
        for order in m.ORDERS.values():
            self.assertEqual({json.dumps(m.PERIODS[i], sort_keys=True) for i in order}, expected)
        self.assertEqual(len(m.EXPECTED_PERIODS), 3)

    def test_late_revision_arithmetic(self):
        late = m.LATE_EXPECTED
        self.assertEqual(Decimal(late["before_insert"]["delta"]), Decimal(25) - Decimal(20))
        self.assertEqual(Decimal(late["after_insert"]["delta"]), Decimal(25) - Decimal(30))
        self.assertEqual(late["before_insert"]["after"], late["after_insert"]["after"])
        self.assertEqual(late["after_insert"]["revision"], 2)
        self.assertEqual(late["old_status"], "superseded")
        self.assertFalse(late["business_new_for_revision"])

    def test_half_open_windows(self):
        actual = []
        for window in m.WINDOWS:
            selected = [e["after"] for e in m.EXPECTED_PERIODS
                        if utc(window["start"]) <= utc(e["after"]) < utc(window["end"])]
            self.assertEqual(selected, window["event_after"])
            actual.extend(selected)
        self.assertEqual(actual, [m.T1, m.T2, m.T3])
        self.assertEqual(m.EXPECTED_PERIODS[1]["before"], m.T1)  # outside second window

    def test_rule_thresholds(self):
        delta = Decimal("10")
        for rule in m.RULES:
            result = "MATCH" if rule["direction"] == "up" and delta >= Decimal(rule["minimum"]) else "NO_MATCH"
            self.assertEqual(result, rule["expected"])

    def test_numeric_and_text_counterexamples(self):
        for name in ("different_currency", "event_changed", "duration_changed", "product_changed",
                     "conditions_changed", "one_sided_scope", "unknown", "estimated", "na", "mixed", "same_time_commission_conflict",
                     "unknown_barrier", "restrictions_only"):
            self.assertIsNone(m.CASES[name]["numeric"], name)
        for name, field, expected in (("cookie_zero", "cookie_days", "30"), ("payout_down", "payout", "-10")):
            before, after = m.CASES[name]["rows"]
            old, new = before[field], after[field]
            if field == "payout":
                self.assertEqual(old["currency"], new["currency"])
                old, new = old["amount"], new["amount"]
            self.assertEqual(Decimal(str(new)) - Decimal(str(old)), Decimal(expected))
            self.assertEqual(m.CASES[name]["numeric"], expected)
        before, after = m.CASES["restrictions_only"]["rows"]
        self.assertEqual(before["commission"], after["commission"])
        self.assertNotEqual(before["restrictions"], after["restrictions"])
        self.assertEqual(m.CASES["both_unreported_scope"]["numeric"], "10")

    def test_simultaneous_conflicts_and_duplicate(self):
        rows = m.CASES["same_time_commission_conflict"]["rows"]
        self.assertEqual(rows[1]["observed_at"], rows[2]["observed_at"])
        self.assertNotEqual(rows[1]["commission"], rows[2]["commission"])
        rows = m.CASES["unrelated_conflict"]["rows"]
        self.assertEqual(rows[1]["commission"], rows[2]["commission"])
        self.assertNotEqual(rows[1]["tags"], rows[2]["tags"])
        self.assertEqual(m.CASES["unrelated_conflict"]["numeric"], "10")
        a, b = m.CASES["timezone_replay"]["rows"]
        self.assertEqual(utc(a["observed_at"]), utc(b["observed_at"]))
        self.assertEqual({k: v for k, v in a.items() if k != "observed_at"},
                         {k: v for k, v in b.items() if k != "observed_at"})

    def test_plan_identity(self):
        for name in ("cross_source", "same_name_channels"):
            rows = m.CASES[name]["rows"]
            ids = {(r["source"], r["source_id"]) for r in rows}
            self.assertEqual(len(ids), 2)
            self.assertEqual(rows[0]["merchant"], rows[1]["merchant"])
            self.assertEqual(m.CASES[name]["changed"], [])

    def test_close_requires_evidence_not_absence(self):
        events = [e for attempt in m.LIFECYCLE for e in attempt["events"]]
        self.assertEqual(events, ["first_observed", "field_changed", "closed"])
        for attempt in m.LIFECYCLE:
            if attempt.get("status") == "CLOSED":
                evidence = attempt["evidence"]
                self.assertTrue(evidence["quote"])
                self.assertTrue(evidence["url"].startswith("https://"))
                self.assertEqual(evidence["observed_at"], attempt["time"])
            if attempt["outcome"] == "FAILED" or attempt.get("present") is False:
                self.assertEqual(attempt["events"], [])
        self.assertEqual(m.CLOSE_COUNTEREXAMPLES["closed_unknown_closed"], "ONE_CLOSE")
        self.assertEqual(m.CLOSE_COUNTEREXAMPLES["closed_active_closed"], "TWO_CLOSES")

    def test_batch_scope_and_baseline(self):
        coverage = m.COVERAGE
        self.assertEqual(len(coverage["list_coverage"]["ids"]), 3)
        self.assertEqual(len(coverage["detail_coverage"]["ids"]), 2)
        self.assertEqual(set(coverage["list_coverage"]["ids"]) - set(coverage["detail_coverage"]["ids"]), {"C"})
        self.assertNotIn("commission", coverage["list_fields"])
        self.assertFalse(coverage["expected"]["commission_cleared_by_list"])
        self.assertEqual(len(m.BATCH_FAILURES), 6)
        self.assertEqual(m.BASELINES["first_success"]["default_new_report"], [])
        self.assertEqual(m.BASELINES["same_third_success"]["default_new_report"], [])
        self.assertFalse(m.BASELINES["scope_expanded"]["market_launch_claim"])


if __name__ == "__main__":
    unittest.main()
