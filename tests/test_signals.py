"""Step 29 offline rule queries and pure reusable evaluation."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from affiliate_radar import events, signals, store
from affiliate_radar.model import Invalid, normalize
from tests import monitoring_cases as oracle
from tests.fixtures import write
from tests.test_cli import CLI

BASE_RULE = {"direction": "up", "minimum": "10", "unit": "percentage_point", "fields": ["commission"]}


class SignalRules(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.db = self.work / "signals.sqlite3"

    def save(self, rows, **kwargs):
        store.save(self.db, list(map(normalize, rows)), **kwargs)

    def test_independent_inclusive_threshold_direction_and_evidence(self):
        self.save(oracle.PERIODS)
        for case in oracle.RULES:
            rules = dict(BASE_RULE, direction=case["direction"], minimum=case["minimum"])
            result = signals.query(self.db, rules)
            self.assertEqual(result["outcome"], case["expected"])
            self.assertEqual(result["event_counts"]["match"], 1 if case["expected"] == "MATCH" else 0)
        row = signals.query(self.db, BASE_RULE)["rows"][0]
        self.assertEqual(row["event_status"], "active")
        self.assertEqual(row["status"], "MATCH")
        self.assertEqual(row["event"]["delta"], "10")
        self.assertEqual(row["event"]["unit"], "percentage_point")
        self.assertTrue(row["event"]["before"]["evidence"][0]["url"])
        self.assertTrue(row["event"]["after"]["evidence"][0]["url"])
        self.assertEqual({r["rule"] for r in row["reasons"]}, {"fields", "direction", "minimum", "unit"})
        self.assertEqual(signals.query(self.db, dict(BASE_RULE, direction="down", minimum="5"))["event_counts"]["match"], 1)

    def test_pure_replay_rules_roundtrip_windows_and_no_mutation(self):
        self.save(oracle.PERIODS)
        rows = events.query(self.db)["rows"]
        original = deepcopy(rows)
        rules = dict(BASE_RULE, start=oracle.T2, end=oracle.T3, ids=["demo:A", "demo:A"])
        before_rules = deepcopy(rules)
        evaluated = signals.evaluate(rows, rules)
        self.assertEqual(evaluated["event_counts"]["total"], 1)
        self.assertEqual(evaluated["event_counts"]["match"], 1)
        restored = json.loads(json.dumps(evaluated["rules"]))
        self.assertEqual(evaluated, signals.evaluate(rows, restored))
        self.assertEqual(rules, before_rules)
        self.assertEqual(rows, original)
        withdrawn = deepcopy(rows)
        for item in withdrawn:
            item["status"] = "retracted"
        self.assertEqual(signals.evaluate(withdrawn, rules)["event_counts"]["match"], 0)
        empty = signals.query(self.db, dict(BASE_RULE, start=oracle.T4, end=oracle.T5))
        self.assertEqual(empty["outcome"], "EMPTY_WINDOW")
        self.assertEqual(empty["event_counts"]["total"], 0)
        self.assertEqual(signals.query(self.db, dict(BASE_RULE, minimum="11"))["outcome"], "NO_MATCH")

    def test_source_id_category_tag_event_field_and_after_scope(self):
        self.save([oracle.PERIODS[0], dict(oracle.PERIODS[1], category="other", tags=["changed"]),
                   oracle.row(oracle.T1, source="other"), oracle.row(oracle.T2, 40, source="other")])
        rules = dict(BASE_RULE, sources=["demo"], ids=["demo:A"], categories=["OTHER"], tags=["CHANGED"], event_types=["field_changed"])
        result = signals.query(self.db, rules)
        self.assertEqual(result["event_counts"]["match"], 1)
        self.assertEqual(result["rows"][0]["event"]["plan_id"], "demo:A")
        self.assertEqual(signals.query(self.db, dict(rules, categories=["backup"]))["event_counts"]["match"], 0)
        self.assertEqual(signals.query(self.db, {"event_types": ["first_observed"], "sources": ["other"]})["event_counts"]["match"], 1)

    def test_incomparable_scope_review_and_known_exclusion(self):
        self.save([oracle.PERIODS[0], oracle.row(oracle.T2, commission=None)])
        result = signals.query(self.db, BASE_RULE, status="incomparable")
        self.assertEqual(result["outcome"], "INCOMPARABLE")
        self.assertEqual(result["event_counts"]["incomparable"], 1)
        self.assertEqual(result["rows"][0]["reasons"][-1]["reason"], "unknown")
        self.db = self.work / "scope.sqlite3"
        self.save([oracle.PERIODS[0], oracle.row(oracle.T2, 30, tags=None)])
        result = signals.query(self.db, dict(BASE_RULE, tags=["backup"]), status="scope_review")
        self.assertEqual(result["outcome"], "SCOPE_REVIEW")
        self.assertEqual(result["event_counts"]["scope_review"], 1)
        self.assertEqual(result["rows"][0]["reasons"][-1]["reason"], "scope_unknown")
        excluded = signals.query(self.db, dict(BASE_RULE, tags=["backup"], sources=["absent"]))
        self.assertEqual(excluded["outcome"], "NO_MATCH")
        self.assertEqual(excluded["event_counts"]["scope_review"], 0)
        mismatch = signals.query(self.db, dict(BASE_RULE, unit="USD"), status="incomparable")
        self.assertEqual(mismatch["rows"][0]["reasons"][-1]["reason"], "unit_mismatch")

    def test_event_and_distinct_plan_counts_are_separate(self):
        self.save(oracle.PERIODS)
        result = signals.query(self.db, {"event_types": ["field_changed"]})
        self.assertEqual(result["event_counts"]["match"], 2)
        self.assertEqual(result["plan_counts"]["match"], 1)
        self.assertEqual(result["plan_counts"]["total"], 1)
        self.assertEqual(result["coverage"]["market_completeness"], "UNKNOWN")
        self.assertEqual(result["coverage"]["collection"]["state"], "UNKNOWN")

    def test_cross_source_snapshots_and_different_billing_event(self):
        self.save(oracle.CASES["cross_source"]["rows"])
        self.assertEqual(signals.query(self.db, BASE_RULE)["outcome"], "NO_MATCH")
        self.assertEqual(signals.query(self.db, BASE_RULE)["event_counts"]["match"], 0)
        self.db = self.work / "event-change.sqlite3"
        self.save(oracle.CASES["event_changed"]["rows"])
        result = signals.query(self.db, BASE_RULE, status="incomparable")
        self.assertEqual(result["outcome"], "INCOMPARABLE")
        self.assertEqual(result["rows"][0]["event"]["reason"], "event_changed")
        event_change = signals.query(self.db, {"fields": ["event"]})
        self.assertEqual(event_change["event_counts"]["match"], 1)
        self.assertIsNone(event_change["rows"][0]["event"]["delta"])

    def test_batch_coverage_list_and_detail_separate(self):
        batch = {"batch_id": "coverage-1", "source": "demo", "scope": {"catalog": "all", "detail_ids": ["A"]},
                 "scope_revision": 1, "started_at": oracle.T1, "completed_at": oracle.T1, "outcome": "SUCCESS",
                 "list_coverage": {"ids": ["A", "B", "C"], "complete": True},
                 "detail_coverage": {"ids": ["A"], "complete": True},
                 "field_coverage": {"list": ["tags"], "detail": ["commission"]}}
        self.save([oracle.PERIODS[0]], batch=batch)
        coverage = signals.query(self.db, {})["coverage"]["collection"]
        self.assertEqual(coverage["state"], "OBSERVED")
        self.assertEqual(coverage["batches"][0]["list"]["count"], 3)
        self.assertEqual(coverage["batches"][0]["detail"]["count"], 1)
        self.assertEqual(coverage["batches"][0]["scope"], batch["scope"])

    def test_invalid_rules(self):
        for rules in ({"minimum": "10"}, {"minimum": "10", "direction": "up"},
                      dict(BASE_RULE, minimum="-1"), dict(BASE_RULE, minimum="NaN"), dict(BASE_RULE, minimum="Infinity"),
                      dict(BASE_RULE, unit="usd"), {"ids": ["bad"]}, {"sources": ["bad:source"]},
                      {"fields": ["verified_at"]}, {"event_types": ["launch"]}, {"version": True},
                      {"start": oracle.T3, "end": oracle.T2}):
            with self.subTest(rules=rules), self.assertRaises(Invalid):
                signals.normalize_rules(rules)
        self.assertFalse(self.db.exists())

    def test_decimal_amounts_and_thresholds_are_exact(self):
        from decimal import Decimal
        from affiliate_radar import files

        def record(time, amount):
            return files.decode(
                '{"source":"demo","source_id":"A","merchant":"Pine","source_url":"https://example.org/A",'
                '"observed_at":"%s","event":"sale","commission":{"mode":"percent","amount":%s}}' % (time, amount))

        self.save([record(oracle.T1, "29.999999999999999"), record(oracle.T2, "30")])
        self.assertEqual(store.history(self.db)[0]["commission"]["value"]["amount"],
                         Decimal("29.999999999999999"))
        event = next(r["event"] for r in events.query(self.db)["rows"] if r["event"]["field"] == "commission")
        self.assertEqual(event["delta"], "0.000000000000001")
        self.assertEqual(event["direction"], "up")
        exact = files.decode('{"fields":["commission"],"direction":"up","minimum":0.000000000000001,"unit":"percentage_point"}')
        above = files.decode('{"fields":["commission"],"direction":"up","minimum":0.0000000000000011,"unit":"percentage_point"}')
        self.assertEqual(signals.query(self.db, exact)["outcome"], "MATCH")
        self.assertEqual(signals.query(self.db, above)["outcome"], "NO_MATCH")
        self.assertEqual(signals.normalize_rules(above)["minimum"], "1.1E-15")


class SignalCommands(CLI):
    def test_offline_three_files_thresholds_and_evidence(self):
        root = Path(__file__).parent / "data" / "monitoring"
        for period in (1, 2, 3):
            self.call("import", root / f"period-{period}.json")
        command = ("signals", "--source", "demo", "--id", "demo:A", "--category", "backup", "--tag", "backup",
                   "--event", "field_changed", "--field", "commission", "--direction", "up", "--unit", "percentage_point")
        result = self.call(*command, "--minimum", "10")
        self.assertEqual(result["event_counts"]["match"], 1)
        event = result["rows"][0]["event"]
        self.assertEqual(event["before"]["value"]["value"]["amount"], 20)
        self.assertEqual(event["after"]["value"]["value"]["amount"], 30)
        self.assertEqual(event["delta"], "10")
        self.assertNotEqual(event["before"]["evidence"][0]["url"], event["after"]["evidence"][0]["url"])
        self.assertEqual(self.call(*command, "--minimum", "11")["outcome"], "NO_MATCH")
        self.assertEqual(self.call("signals", "--start", oracle.T4, "--end", oracle.T5)["outcome"], "EMPTY_WINDOW")
        self.call("signals", "--minimum", "10", code=2)

    def test_offline_cross_source_and_changed_event_cli(self):
        path = self.work / "cross.json"
        write(path, oracle.CASES["cross_source"]["rows"])
        self.call("import", path)
        self.assertEqual(self.call("signals", "--direction", "up", "--minimum", "10", "--unit", "percentage_point")["event_counts"]["match"], 0)
        other_db = self.work / "event.sqlite3"
        write(path, oracle.CASES["event_changed"]["rows"])
        self.call("--db", other_db, "import", path)
        result = self.call("--db", other_db, "signals", "--field", "commission", "--direction", "up", "--minimum", "10", "--unit", "percentage_point", "--status", "incomparable")
        self.assertEqual(result["outcome"], "INCOMPARABLE")
        self.assertEqual(result["rows"][0]["event"]["reason"], "event_changed")
        self.assertIsNone(result["rows"][0]["event"]["delta"])
