"""Step 28 acceptance against the independent step-26 oracle."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from affiliate_radar import events, store
from affiliate_radar.model import normalize
from tests import monitoring_cases as oracle
from tests.test_cli import CLI
from tests.test_history import legacy, status_row, version
from tests.fixtures import write


class ObservedEvents(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name)
        self.db = self.work / "events.sqlite3"

    def save(self, records, **kwargs):
        return store.save(self.db, list(map(normalize, records)), **kwargs)

    def effective(self, **kwargs):
        return [r["event"] for r in events.query(self.db, **kwargs)["rows"]]

    def test_independent_three_periods_orders_and_windows(self):
        effective = []
        for label, order in oracle.ORDERS.items():
            self.db = self.work / (label + ".sqlite3")
            for i in order:
                self.save([oracle.PERIODS[i]])
            actual = self.effective()
            effective.append(actual)
            projected = [{"type": r["type"], "field": r["field"],
                "before": r["before"]["observed_at"] if r["before"] else None,
                "after": r["after"]["observed_at"], "delta": r["delta"], "unit": r["unit"],
                "direction": r["direction"]} for r in actual]
            expected = deepcopy(oracle.EXPECTED_PERIODS)
            for record in expected:
                for name in ("before", "after"):
                    if record[name] is not None:
                        record[name] = datetime.fromisoformat(record[name].replace("Z", "+00:00")).astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
            self.assertEqual(projected, expected, label)
            for window in oracle.WINDOWS:
                self.assertEqual([r["observed_at"] for r in self.effective(start=window["start"], end=window["end"])],
                                 [normalize(oracle.row(t))["observed_at"] for t in window["event_after"]])
        for actual in effective[1:]:
            self.assertEqual(actual, effective[0])

    def test_every_independent_counterexample(self):
        for name, case in oracle.CASES.items():
            with self.subTest(name=name):
                self.db = self.work / (name + ".sqlite3")
                self.save(case["rows"])
                actual = self.effective()
                changed = [e for e in actual if e["type"] == "field_changed"]
                self.assertEqual(sorted({e["field"] for e in changed}), sorted(case["changed"]))
                numeric = [e for e in changed if e["delta"] is not None]
                if case["numeric"] is None:
                    self.assertEqual(numeric, [])
                else:
                    self.assertEqual(len(numeric), 1)
                    self.assertEqual(numeric[0]["delta"], case["numeric"])
                    self.assertEqual(numeric[0]["unit"], case["unit"])
                if "plans" in case:
                    self.assertEqual(len({e["plan_id"] for e in actual}), case["plans"])
                if name == "same_time_same_value":
                    self.assertEqual(len(numeric[0]["after"]["evidence"]), 2)
                if name == "both_unreported_scope":
                    self.assertIn("unreported_conditions", numeric[0]["warnings"])

    def test_late_revisions_superseded_and_checkpoint(self):
        self.save([oracle.PERIODS[0], oracle.PERIODS[2]])
        initial = events.query(self.db)
        old = next(e for e in initial["rows"] if e["event"]["type"] == "field_changed")
        self.assertEqual(old["event"]["delta"], "5")
        position = initial["last_seq"]
        self.save([oracle.PERIODS[1]])
        revisions = events.query(self.db, revisions=True)["rows"]
        same = [r for r in revisions if r["event_id"] == old["event_id"]]
        self.assertEqual([r["revision"] for r in same], [1, 2])
        self.assertEqual([r["event"]["delta"] for r in same], ["5", "-5"])
        self.assertEqual(same[0]["status"], "superseded")
        self.assertTrue(same[1]["historical"])
        changes = events.query(self.db, revisions=True, since_seq=position)["rows"]
        self.assertEqual({r["change_kind"] for r in changes}, {"created", "revised"})
        self.assertTrue(all(r["historical"] for r in changes))
        self.assertEqual(events.query(self.db, revisions=True, since_seq=events.query(self.db)["last_seq"])["rows"], [])
        before = events.query(self.db, revisions=True)
        self.save(oracle.PERIODS[::-1])
        self.assertEqual(events.query(self.db, revisions=True), before)
        self.assertEqual(events.query(self.db, ids=["demo:A", "demo:A"]), events.query(self.db, ids=["demo:A"]))

    def test_retracted_first_and_invalidated_numeric_claim(self):
        self.save([oracle.PERIODS[1]])
        first_id = self.effective()[0]["event_id"]
        self.save([oracle.PERIODS[0]])
        revisions = events.query(self.db, revisions=True)["rows"]
        old = [r for r in revisions if r["event_id"] == first_id]
        self.assertEqual(old[-1]["status"], "retracted")
        self.assertTrue(old[-1]["event"]["retraction"]["evidence"])
        self.assertNotIn(first_id, {e["event_id"] for e in self.effective()})
        changed = next(e for e in self.effective() if e["field"] == "commission")
        self.save([oracle.row(oracle.T2, 40, source_url="https://example.org/conflict")])
        replacement = next(e for e in self.effective() if e["field"] == "commission")
        self.assertEqual(replacement["event_id"], changed["event_id"])
        self.assertIsNone(replacement["delta"])
        self.assertEqual(replacement["reason"], "commission_conflict")

    def test_closed_lifecycle_fault_absence_unknown_and_conflict(self):
        self.save([dict(status_row(oracle.T1, "ACTIVE"), commission={"mode": "percent", "amount": 20})])
        self.save([status_row(oracle.T2, "ACTIVE")])
        # A failed attempt and a successful catalog absence submit no observations.
        self.save([status_row(oracle.T4), status_row(oracle.T5)])
        actual = self.effective()
        self.assertEqual([e["type"] for e in actual], ["first_observed", "field_changed", "closed"])
        close = actual[-1]
        self.assertEqual(close["before"]["value"]["value"], "ACTIVE")
        self.assertTrue(close["after"]["evidence"][0]["status_evidence"]["quote"])
        self.save([oracle.row("2026-01-15T00:00:00Z", 30, program_status=None)])
        self.save([status_row("2026-01-16T00:00:00Z")])
        self.assertEqual(len([e for e in self.effective() if e["type"] == "closed"]), 1)
        self.save([status_row(oracle.T4, "ACTIVE")])
        remaining = [e for e in self.effective() if e["type"] == "closed"]
        self.assertEqual(len(remaining), 1)  # earliest unambiguous CLOSED now at T5
        old_close = [r for r in events.query(self.db, revisions=True)["rows"] if r["event_id"] == close["event_id"]]
        self.assertEqual(old_close[-1]["status"], "retracted")
        self.save([status_row("2026-01-17T00:00:00Z", "ACTIVE"), status_row("2026-01-18T00:00:00Z")])
        self.assertEqual(len([e for e in self.effective() if e["type"] == "closed"]), 2)

    def test_list_uncovered_fields_do_not_clear_details(self):
        self.save([oracle.PERIODS[0]])
        batch = {"batch_id": "list-only", "source": "demo", "scope": {"catalog": "all"}, "scope_revision": 1,
                 "started_at": oracle.T2, "completed_at": oracle.T2, "outcome": "SUCCESS",
                 "list_coverage": {"ids": ["A"], "complete": True}, "field_coverage": {"list": ["tags", "category"]}}
        self.save([oracle.row(oracle.T2, commission=None, observation_kind="list")], batch=batch)
        self.assertEqual(len(self.effective()), 1)
        self.save([oracle.PERIODS[2]])
        change = next(e for e in self.effective() if e["field"] == "commission")
        self.assertEqual(change["delta"], "5")
        self.assertEqual(change["before"]["observed_at"], normalize(oracle.PERIODS[0])["observed_at"])
        self.assertNotIn("batch_id", json.dumps(change))

    def test_metadata_only_is_not_a_business_change(self):
        self.save([oracle.PERIODS[0]])
        self.save([oracle.row(oracle.T2, updated_at=oracle.T2, verified_at=oracle.T2, verified=True,
                              raw={"note": "metadata"}, version="new-source-version")])
        self.assertEqual([e["type"] for e in self.effective()], ["first_observed"])

    def test_transaction_failure_rolls_back_observations_and_revisions(self):
        self.save([oracle.PERIODS[0]])
        previous = events.query(self.db, revisions=True)
        original = events.revise
        def fail(*args, **kwargs):
            original(*args, **kwargs)
            raise sqlite3.OperationalError("after revision insertion")
        with patch.object(events, "revise", fail), self.assertRaises(sqlite3.OperationalError):
            self.save([oracle.PERIODS[1]])
        self.assertEqual(events.query(self.db, revisions=True), previous)
        self.assertEqual(len(store.history(self.db)), 1)
        self.db = self.work / "failed-new.sqlite3"
        with patch.object(events, "revise", fail), self.assertRaises(sqlite3.OperationalError):
            self.save([oracle.PERIODS[0]])
        self.assertFalse(self.db.exists())

    def test_legacy_readonly_derive_and_v2_upgrade(self):
        legacy(self.db, list(map(normalize, oracle.PERIODS)))
        original = self.db.read_bytes()
        old_effective = self.effective()
        self.assertEqual(len(old_effective), 3)
        self.assertEqual(self.db.read_bytes(), original)
        self.assertTrue(all(r["derived"] and r["seq"] is None for r in events.query(self.db)["rows"]))
        self.assertEqual(events.query(self.db, revisions=True)["rows"], [])
        store.upgrade(self.db, self.work / "v0.backup")
        self.assertEqual(self.effective(), old_effective)
        # Re-create the previous release's schema-2 shape in this isolated database.
        with sqlite3.connect(self.db) as db:
            db.execute("DROP TABLE signal_revisions")
            db.execute("PRAGMA user_version=2")
        self.save([oracle.PERIODS[2]])
        self.assertEqual(version(self.db), 3)
        self.assertEqual(version(self.db.with_name(self.db.name + ".v2.backup")), 2)
        self.assertEqual(self.effective(), old_effective)

    def test_duration_changes_with_false_or_unknown_recurring_and_existing_warning(self):
        for index, (recurring, first_duration, next_duration) in enumerate((
                (False, "first 12 months", "first 6 months"),
                (None, None, "first 6 months"), (False, None, "first 6 months"))):
            self.db = self.work / f"duration-{index}.sqlite3"
            self.save([oracle.row(oracle.T1, 20, recurring=recurring, duration=first_duration),
                       oracle.row(oracle.T2, 30, recurring=recurring, duration=next_duration)])
            commission = next(e for e in self.effective() if e["field"] == "commission")
            self.assertIsNone(commission["delta"])
            self.assertIn("duration", commission["reason"])
        self.db = self.work / "recurrence-warning.sqlite3"
        self.save([oracle.row(oracle.T1, 20, recurring=False, duration=None, conditions="Recurring commission on subscriptions"),
                   oracle.row(oracle.T2, 30, recurring=False, duration=None, conditions="Recurring commission on subscriptions")])
        commission = next(e for e in self.effective() if e["field"] == "commission")
        self.assertIn("one-time flag with recurring terms", commission["warnings"])

    def test_exact_decimal_and_large_integer_difference(self):
        for index, (old, new, expected) in enumerate(((0.1, 0.3, "0.2"), (10 ** 80, 10 ** 80 + 1, "1"))):
            self.db = self.work / f"decimal-{index}.sqlite3"
            self.save([oracle.row(oracle.T1, old), oracle.row(oracle.T2, new)])
            event = next(e for e in self.effective() if e["field"] == "commission")
            self.assertEqual(event["delta"], expected)

    def test_reinstated_event_keeps_identity_and_history(self):
        self.save([oracle.row(oracle.T1, 20), oracle.row(oracle.T3, 30)])
        original_id = next(e for e in self.effective() if e["field"] == "commission")["event_id"]
        self.save([oracle.row(oracle.T2, 30)])
        self.assertNotIn(original_id, {e["event_id"] for e in self.effective()})
        self.save([oracle.row(oracle.T2, 20, source_url="https://example.org/conflicting-proof")])
        row = next(r for r in events.query(self.db)["rows"] if r["event_id"] == original_id)
        self.assertEqual(row["revision"], 3)
        self.assertEqual(row["change_kind"], "reinstated")
        self.assertIsNone(row["event"]["delta"])

    def test_initial_closed_and_estimated_status(self):
        self.save([status_row(oracle.T1)])
        self.assertEqual([e["type"] for e in self.effective()], ["closed", "first_observed"])
        self.db = self.work / "estimated.sqlite3"
        estimated = status_row(oracle.T1)
        estimated["program_status"] = {"state": "ESTIMATED", "value": "CLOSED", "reason": "synthetic"}
        self.save([estimated])
        self.assertEqual([e["type"] for e in self.effective()], ["first_observed"])

    def test_only_touched_plans_recompute(self):
        self.save([oracle.PERIODS[0], oracle.row(source_id="B", channel="N2")])
        original = events.derive
        seen = []
        def inspect(snapshots):
            seen.append(snapshots[0]["id"])
            return original(snapshots)
        with patch.object(events, "derive", inspect):
            self.save([oracle.PERIODS[1]])
        self.assertEqual(seen, ["demo:A"])


class EventCommands(CLI):
    def test_events_readonly_and_revisions(self):
        self.assertEqual(self.call("events")["rows"], [])
        self.assertFalse((self.work / "radar.sqlite3").exists())
        data = self.work / "terms.json"
        write(data, oracle.PERIODS)
        self.call("import", data)
        rows = self.call("events", "--id", "demo:A", "--start", oracle.T2, "--end", oracle.T3)["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event"]["delta"], "10")
        self.call("events", "--since-seq", "-1", code=2)
        self.call("events", "--start", oracle.T3, "--end", oracle.T2, code=2)
        self.assertEqual(len(self.call("events", "--revisions")["rows"]), 3)
