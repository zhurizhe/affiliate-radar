"""Step 28 acceptance against the independent step-26 oracle."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import types
import unittest
from unittest.mock import patch

from affiliate_radar import events, store
from affiliate_radar.model import normalize
from tests import monitoring_cases as oracle
from tests.test_cli import CLI
from tests.test_history import legacy, status_row, version
from tests.fixtures import write
from tests.legacy_layout import legacy_layout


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

    def test_later_list_evidence_keeps_plain_observation_coverage(self):
        self.save([oracle.row(oracle.T1, 20), oracle.row(oracle.T2, commission=None), oracle.row(oracle.T3, 30)])
        before = [e for e in self.effective() if e["field"] == "commission"]
        self.assertEqual([(e["observed_at"], e["reason"], e["delta"]) for e in before], [
            (normalize(oracle.row(oracle.T2))["observed_at"], "unknown", None),
            (normalize(oracle.row(oracle.T3))["observed_at"], "unknown", None)])
        batch = {"batch_id": "list-only", "source": "demo", "scope": {"catalog": "all"}, "scope_revision": 1,
                 "started_at": oracle.T2, "completed_at": oracle.T2, "outcome": "SUCCESS",
                 "list_coverage": {"ids": ["A"], "complete": True}, "field_coverage": {"list": ["tags", "category"]}}
        self.save([dict(oracle.row(oracle.T2, commission=None), observation_kind="list")], batch=batch)
        self.assertEqual([e for e in self.effective() if e["field"] == "commission"], before)
        versions = store.timeline(self.db, ids=["demo:A"])["rows"][1]["versions"]
        self.assertTrue(any("commission" in v["field_coverage"] and v["observation_kind"] == "UNKNOWN"
                            for v in versions))
        self.assertTrue(any(v["observation_kind"] == "list" and "commission" not in v["field_coverage"]
                            for v in versions))

    def test_plain_row_after_list_evidence_adds_full_coverage(self):
        self.save([oracle.PERIODS[0]])
        batch = {"batch_id": "list-only", "source": "demo", "scope": {"catalog": "all"}, "scope_revision": 1,
                 "started_at": oracle.T2, "completed_at": oracle.T2, "outcome": "SUCCESS",
                 "list_coverage": {"ids": ["A"], "complete": True}, "field_coverage": {"list": ["tags", "category"]}}
        self.save([oracle.row(oracle.T2, commission=None, observation_kind="list")], batch=batch)
        self.assertEqual(len(self.effective()), 1)
        self.save([oracle.row(oracle.T2, commission=None)])
        change = next(e for e in self.effective() if e["field"] == "commission")
        self.assertEqual(change["observed_at"], normalize(oracle.row(oracle.T2))["observed_at"])
        self.assertEqual(change["reason"], "unknown")
        self.assertIsNone(change["delta"])

    def test_batch_coverage_stays_with_the_batch_that_introduced_evidence(self):
        detail = ["commission", "event", "product", "conditions", "recurring", "duration", "payout", "tags",
                  "category", "merchant", "channel", "market", "website", "signup_url", "promotion",
                  "cookie_days", "approval", "refund", "restrictions"]

        def batch(batch_id, kind, fields):
            return {"batch_id": batch_id, "source": "demo", "scope": {"catalog": "all"}, "scope_revision": 1,
                    "started_at": oracle.T2, "completed_at": oracle.T2, "outcome": "SUCCESS",
                    kind + "_coverage": {"ids": ["A"], "complete": True}, "field_coverage": {kind: fields}}

        self.save([dict(oracle.row(oracle.T1, 20), observation_kind="detail")], batch=batch("d1", "detail", detail))
        listing = dict(oracle.row(oracle.T2, 20), commission=None, observation_kind="list")
        self.save([listing], batch=batch("a", "list", ["tags", "category"]))
        self.save([dict(oracle.row(oracle.T3, 30), observation_kind="detail")], batch=batch("d2", "detail", detail))
        before = [e for e in self.effective() if e["field"] == "commission"]
        self.assertEqual([(e["delta"], e["reason"]) for e in before], [("10", "comparable")])

        # Only 甲 covers category/tags: T2 commission is NOT_COVERED, so T1->T3 stays comparable.
        versions = store.timeline(self.db, ids=["demo:A"])["rows"][1]["versions"]
        self.assertEqual(len(versions), 1)
        self.assertEqual(versions[0]["field_coverage"], ["category", "tags"])
        self.assertEqual([b["batch_id"] for b in versions[0]["batches"]], ["a"])

        # 乙 explicitly covers commission with an empty value: T2 is covered-and-unknown,
        # so both segments are incomparable. 甲's attribution is preserved, not rewritten.
        self.save([listing], batch=batch("b", "list", ["tags", "category", "commission"]))
        after = [e for e in self.effective() if e["field"] == "commission"]
        self.assertEqual([(e["observed_at"], e["delta"], e["reason"]) for e in after], [
            (normalize(oracle.row(oracle.T2))["observed_at"], None, "unknown"),
            (normalize(oracle.row(oracle.T3))["observed_at"], None, "unknown")])
        versions = store.timeline(self.db, ids=["demo:A"])["rows"][1]["versions"]
        self.assertEqual(len(versions), 1)
        self.assertEqual(versions[0]["field_coverage"], ["category", "commission", "tags"])
        self.assertEqual([b["batch_id"] for b in versions[0]["batches"]], ["a", "b"])
        self.assertEqual({b["batch_id"]: b["field_coverage"]["list"] for b in versions[0]["batches"]},
                         {"a": ["tags", "category"], "b": ["tags", "category", "commission"]})

        # Distinct evidence introduced by 乙 keeps only 乙's own declared coverage.
        self.save([dict(listing, program_status="ACTIVE", status_evidence={
            "quote": "The Pine program is active.", "url": "https://example.org/status",
            "observed_at": oracle.T2, "version": "synthetic-1"})],
            batch=batch("b2", "list", ["tags", "category", "commission", "program_status"]))
        versions = store.timeline(self.db, ids=["demo:A"])["rows"][1]["versions"]
        self.assertEqual(sorted((v["observation_kind"], tuple(v["field_coverage"])) for v in versions),
                         [("list", ("category", "commission", "program_status", "tags")),
                          ("list", ("category", "commission", "tags"))])
        self.assertEqual([v["program_status"] for v in versions if "program_status" in v["field_coverage"]],
                         [{"state": "OBSERVED", "value": "ACTIVE"}])

    def test_batch_coverage_without_commission_evidence_stays_comparable(self):
        def batch(name):
            return {"batch_id": name, "source": "demo", "scope": {"catalog": "all"}, "scope_revision": 1,
                    "started_at": oracle.T2, "completed_at": oracle.T2, "outcome": "SUCCESS",
                    "list_coverage": {"ids": ["A"], "complete": True},
                    "field_coverage": {"list": ["tags", "category"]}}
        ends = [oracle.row(oracle.T1, 20), oracle.row(oracle.T3, 30)]
        listing = dict(oracle.row(oracle.T2, commission=None), observation_kind="list")
        expected = [("10", "comparable")]

        def summarize(db):
            return [(e["delta"], e["reason"]) for e in
                    (r["event"] for r in events.query(db)["rows"]) if e["field"] == "commission"]

        for label, sequence in (("AB", ("A", "B")), ("BA", ("B", "A")), ("ABB", ("A", "B", "B")), ("BAA", ("B", "A", "A"))):
            db = self.work / ("same-" + label + ".sqlite3")
            store.save(db, list(map(normalize, ends)))
            for name in sequence:
                store.save(db, [normalize(listing)], batch=batch(name))
            self.assertEqual(summarize(db), expected, label)
            versions = store.timeline(db, ids=["demo:A"])["rows"][1]["versions"]
            self.assertEqual(len(versions), 1)
            self.assertEqual(versions[0]["field_coverage"], ["category", "tags"])
            self.assertEqual([b["batch_id"] for b in versions[0]["batches"]], ["A", "B"])

        # Legacy databases created before evidence ownership existed still agree.
        for label, sequence in (("oldAB", ("A", "B")), ("oldBA", ("B", "A"))):
            db = self.work / (label + ".sqlite3")
            store.save(db, list(map(normalize, ends)))
            for name in sequence:
                store.save(db, [normalize(listing)], batch=batch(name))
            with sqlite3.connect(db) as conn:
                legacy_layout(conn)
            self.assertEqual(summarize(db), expected, label)

        # Old database with batch A, then new code imports B: legacy and new ownership mix.
        db = self.work / "oldA-newB-same.sqlite3"
        store.save(db, list(map(normalize, ends)))
        store.save(db, [normalize(listing)], batch=batch("A"))
        with sqlite3.connect(db) as conn:
            legacy_layout(conn)
        store.save(db, [normalize(listing)], batch=batch("B"))
        self.assertEqual(summarize(db), expected, "oldA-newB")

    def test_batch_coverage_explicit_unknown_commission_blocks_bridge(self):
        def batch(name):
            return {"batch_id": name, "source": "demo", "scope": {"catalog": "all"}, "scope_revision": 1,
                    "started_at": oracle.T2, "completed_at": oracle.T2, "outcome": "SUCCESS",
                    "list_coverage": {"ids": ["A"], "complete": True},
                    "field_coverage": {"list": ["tags", "category"] + (["commission"] if name == "B" else [])}}
        ends = [oracle.row(oracle.T1, 20), oracle.row(oracle.T3, 30)]
        listing = dict(oracle.row(oracle.T2, commission=None), observation_kind="list")
        expected = [(None, "unknown"), (None, "unknown")]

        def summarize(db):
            return [(e["delta"], e["reason"]) for e in
                    (r["event"] for r in events.query(db)["rows"]) if e["field"] == "commission"]

        for label, sequence in (("AB", ("A", "B")), ("BA", ("B", "A")), ("ABB", ("A", "B", "B")), ("BAA", ("B", "A", "A"))):
            db = self.work / ("unknown-" + label + ".sqlite3")
            store.save(db, list(map(normalize, ends)))
            for name in sequence:
                store.save(db, [normalize(listing)], batch=batch(name))
            self.assertEqual(summarize(db), expected, label)
            versions = store.timeline(db, ids=["demo:A"])["rows"][1]["versions"]
            self.assertEqual(len(versions), 1)
            self.assertEqual(versions[0]["field_coverage"], ["category", "commission", "tags"])
            self.assertEqual([b["batch_id"] for b in versions[0]["batches"]], ["A", "B"])
            self.assertEqual({b["batch_id"]: b["field_coverage"]["list"] for b in versions[0]["batches"]},
                             {"A": ["tags", "category"], "B": ["tags", "category", "commission"]})

        # Legacy no-ownership layouts: both batches are linked to the same body, 乙 covers commission.
        for label, sequence in (("oldAB", ("A", "B")), ("oldBA", ("B", "A"))):
            db = self.work / ("old-" + label + ".sqlite3")
            store.save(db, list(map(normalize, ends)))
            for name in sequence:
                store.save(db, [normalize(listing)], batch=batch(name))
            with sqlite3.connect(db) as conn:
                legacy_layout(conn)
            self.assertEqual(summarize(db), expected, label)

        # Old database with batch A, then new code imports B.
        db = self.work / "oldA-newB-unknown.sqlite3"
        store.save(db, list(map(normalize, ends)))
        store.save(db, [normalize(listing)], batch=batch("A"))
        with sqlite3.connect(db) as conn:
            legacy_layout(conn)
        store.save(db, [normalize(listing)], batch=batch("B"))
        self.assertEqual(summarize(db), expected, "oldA-newB")

        # Old database with both batches and stale intersection revisions (+10) reads and upgrades consistently.
        from affiliate_radar.model import canonical
        from affiliate_radar.monitoring import EXTENSIONS, batch_metadata
        db = self.work / "old-stale-unknown.sqlite3"
        store.save(db, list(map(normalize, ends)))
        store.save(db, [normalize(listing)], batch=batch("A"))
        record = normalize(listing)
        body = canonical({k: v for k, v in record.items() if k not in EXTENSIONS})
        with sqlite3.connect(db) as conn:
            legacy_layout(conn)
            conn.execute("INSERT INTO collection_batches VALUES (?,?)",
                         ("B", canonical(batch_metadata(batch("B")))))
            conn.execute("INSERT INTO batch_observations VALUES (?,?,?,?)",
                         ("B", "demo:A", record["observed_at"], body))
        self.assertEqual(summarize(db), expected, "old-stale-read")
        backup = self.work / "old-stale-unknown.backup.sqlite3"
        self.assertTrue(store.upgrade(db, backup)["upgraded"])
        self.assertEqual(summarize(db), expected, "old-stale-upgraded")

    def test_revision_query_reads_consistent_snapshot(self):
        self.save([oracle.row(oracle.T1, 20), oracle.row(oracle.T2, 30)])
        real_connect = sqlite3.connect
        state = {"in_transaction": [], "injected": False}

        class Proxy:
            def __init__(self, connection):
                self._connection = connection

            def execute(self, sql, params=()):
                if "FROM signal_revisions" in sql:
                    state["in_transaction"].append(self._connection.in_transaction)
                    if (sql.lstrip().startswith("SELECT seq") and not state["injected"]
                            and not self._connection.in_transaction):
                        state["injected"] = True
                        self.save([oracle.row(oracle.T3, 40)])
                return self._connection.execute(sql, params)

            def __getattr__(self, name):
                return getattr(self._connection, name)

        with patch.object(events, "sqlite3", types.SimpleNamespace(
                connect=lambda *args, **kwargs: Proxy(real_connect(*args, **kwargs)), Error=sqlite3.Error)):
            result = events.query(self.db, revisions=True)
        self.assertEqual(state["in_transaction"], [True, True])
        self.assertFalse(state["injected"])
        self.assertTrue(all(row["seq"] <= result["last_seq"] for row in result["rows"]))
        self.assertEqual(result["last_seq"], max(row["seq"] for row in result["rows"]))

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
            legacy_layout(db, version=2)
        self.save([oracle.PERIODS[2]])
        with self.subTest(check="stored schema"):
            self.assertEqual(version(self.db), 4)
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
