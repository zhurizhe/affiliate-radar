"""Monitoring regressions for AC-18, AC-30/31, AC-35 and AC-41.

Only synthetic records and temporary databases are used. The legacy cases
reproduce persisted layouts without requiring an older executable or Git.
"""
import csv
import json
import os
import shutil
import sqlite3
from unittest.mock import Mock, patch

from affiliate_radar import checks, events, klibon, signals, store
from affiliate_radar.model import canonical, normalize
from affiliate_radar.monitoring import batch_metadata
from tests.fixtures import write
from tests.legacy_layout import drop_legacy_sidecars, legacy_layout
from tests.monitoring_cases import T1, T2, T3, row
from tests.test_checks import CheckCase, commission_up, file_spec
from tests.test_cli import CLI


def listing_batch(name):
    fields = ["category", "tags"]
    if name == "B":
        fields.extend(["commission", "program_status"])
    return dict(batch_id=name, source="demo", scope={"catalog": "all"}, scope_revision=1,
                started_at=T2, completed_at=T2, outcome="SUCCESS",
                list_coverage={"ids": ["A"], "complete": True}, field_coverage={"list": fields})


def coverage_batch(name, fields):
    return dict(batch_id=name, source="demo", scope={"catalog": "all"}, scope_revision=1,
                started_at=T2, completed_at=T2, outcome="SUCCESS",
                list_coverage={"ids": ["A"], "complete": True}, field_coverage={"list": list(fields)})


def closed_evidence(status="CLOSED"):
    return {"observed_at": T2, "url": "https://example.org/status",
            "quote": "Pine program is " + status.lower() + "."}


def observation_count(db):
    with sqlite3.connect(db) as conn:
        return conn.execute("SELECT count(*) FROM observations").fetchone()[0]


class BatchEvidence(CLI):
    def setUp(self):
        super().setUp()
        self.db = self.work / "events.db"
        self.listing = row(T2, observation_kind="list", commission=None)
        self.closed = dict(self.listing, program_status="CLOSED", status_evidence={
            "observed_at": T2, "url": "https://example.org/status", "quote": "Pine program closed."})
        store.save(self.db, [normalize(row(T1, 20)), normalize(row(T3, 30))])

    def add(self, name, record):
        return store.save(self.db, [normalize(record)], batch=listing_batch(name))

    def check_distinct_evidence(self):
        # A covers category and tags. B has separate explicit close evidence and an
        # unknown commission, so comparing T1 directly to T3 would be wrong.
        def result():
            active = events.query(self.db)["rows"]
            closed = [r["event"]["plan_id"] for r in active if r["event"]["type"] == "closed"]
            changes = [r["event"]["delta"] for r in active if r["event"]["field"] == "commission"]
            return closed, changes, signals.query(self.db, commission_up())["outcome"]

        before = result()
        position = events.query(self.db)["last_seq"]
        self.assertEqual(self.add("A", self.listing)["inserted"], 0)
        after = result()
        expected = (["demo:A"], [None, None], "INCOMPARABLE")
        self.assertEqual((before, after), (expected, expected))
        self.assertEqual(events.query(self.db)["last_seq"], position)

    def test_distinct_evidence_on_new_database(self):
        self.add("A", self.listing)
        self.add("B", self.closed)
        self.check_distinct_evidence()

    def test_distinct_evidence_in_reverse_order(self):
        self.add("B", self.closed)
        self.add("A", self.listing)
        self.check_distinct_evidence()

    def test_distinct_evidence_after_legacy_batch(self):
        self.add("A", self.listing)
        drop_legacy_sidecars(self.db)
        self.add("B", self.closed)
        self.check_distinct_evidence()

    def test_distinct_evidence_after_explicit_upgrade(self):
        self.add("A", self.listing)
        drop_legacy_sidecars(self.db)
        store.upgrade(self.db, self.work / "backup.db")
        self.add("B", self.closed)
        self.check_distinct_evidence()

    def legacy_union(self):
        # Both batches are linked to the same listing evidence without an ownership
        # table. B explicitly covers commission with an empty value, so the correct
        # per-field result is two incomparable segments; the revisions persisted by
        # the current writer already say so.
        self.add("B", self.listing)
        drop_legacy_sidecars(self.db)
        with sqlite3.connect(self.db) as db:
            db.execute("INSERT INTO collection_batches VALUES (?,?)",
                       ("A", canonical(batch_metadata(listing_batch("A")))))
            db.execute("""INSERT INTO batch_observations
                          SELECT 'A', id, observed_at, body FROM batch_observations WHERE batch_id='B'""")

    def legacy_intersection(self):
        # Old intersection coverage persisted T1->T3 +10 although batch B (linked to the
        # same list body) proves commission was covered with an unknown value at T2.
        self.add("A", self.listing)
        drop_legacy_sidecars(self.db)
        with sqlite3.connect(self.db) as db:
            db.execute("INSERT INTO collection_batches VALUES (?,?)",
                       ("B", canonical(batch_metadata(listing_batch("B")))))
            db.execute("""INSERT INTO batch_observations
                          SELECT 'B', id, observed_at, body FROM batch_observations WHERE batch_id='A'""")

    def assert_revision_consistency(self, expected_reasons=("unknown", "unknown"), expected_deltas=(None, None)):
        effective = events.query(self.db)["rows"]
        log = events.query(self.db, revisions=True)["rows"]
        persisted = {(r["event_id"], r["revision"], r["seq"]): r["event"] for r in log}
        changes = [r for r in effective if r["event"]["field"] == "commission"]
        self.assertEqual([r["event"]["reason"] for r in changes], list(expected_reasons))
        self.assertEqual([r["event"]["delta"] for r in changes], list(expected_deltas))
        for record in effective:
            if record["derived"]:
                self.assertIsNone(record["revision"])
                self.assertIsNone(record["seq"])
                self.assertIsNone(record["recorded_at"])
                self.assertIsNone(record["change_kind"])
                self.assertIsNone(record["historical"])
            else:
                key = record["event_id"], record["revision"], record["seq"]
                self.assertIn(key, persisted)
                self.assertEqual(record["event"], persisted[key], str(key))
        return effective, log

    def test_read_only_view_cannot_reuse_a_revision_for_different_content(self):
        self.legacy_intersection()
        before = self.db.read_bytes()
        self.addCleanup(lambda: self.assertEqual(self.db.read_bytes(), before))
        effective, log = self.assert_revision_consistency()
        t2, t3 = normalize(row(T2))["observed_at"], normalize(row(T3))["observed_at"]
        changes = [r for r in effective if r["event"]["field"] == "commission"]
        self.assertEqual([r["event"]["observed_at"] for r in changes], [t2, t3])
        self.assertTrue(all(r["derived"] for r in changes))
        old = [r for r in log if r["event"]["field"] == "commission"]
        self.assertEqual([(r["revision"], r["event"]["delta"], r["status"]) for r in old], [(1, "10", "active")])
        self.assertIn(old[0]["event_id"], {r["event_id"] for r in changes})
        self.assertTrue(next(r for r in changes if r["event_id"] == old[0]["event_id"])["derived"])
        self.assertEqual(events.query(self.db)["last_seq"], log[-1]["seq"])

    def test_upgraded_view_agrees_with_revision_log(self):
        self.legacy_intersection()
        backup = self.work / "backup.db"
        with self.subTest(check="upgrade result"):
            self.assertEqual(store.upgrade(self.db, backup), {"schema_version": 4, "upgraded": True})
        self.assertTrue(backup.exists())
        effective, log = self.assert_revision_consistency()
        self.assertTrue(all(not r["derived"] for r in effective))
        t3 = normalize(row(T3))["observed_at"]
        old = [r for r in log if r["event"]["field"] == "commission"
               and r["event"]["observed_at"] == t3 and r["revision"] == 1]
        self.assertEqual([(r["event"]["delta"], r["status"], r["conclusion_status"]) for r in old],
                         [("10", "superseded", "active")])
        history = events.query(self.db, revisions=True)
        with self.subTest(check="second upgrade result"):
            self.assertEqual(store.upgrade(self.db, self.work / "again.db"), {"schema_version": 4, "upgraded": False})
        self.assertEqual(events.query(self.db, revisions=True), history)
        # The pre-upgrade backup still restores the legacy view without writing.
        restored = self.work / "restored.db"
        shutil.copyfile(backup, restored)
        before = restored.read_bytes()
        rows = events.query(restored)["rows"]
        changes = [r for r in rows if r["event"]["field"] == "commission"]
        self.assertEqual([(r["event"]["reason"], r["derived"]) for r in changes],
                         [("unknown", True), ("unknown", True)])
        self.assertEqual(restored.read_bytes(), before)

    def test_legacy_union_attribution_is_recovered_consistently(self):
        self.legacy_union()
        before = self.db.read_bytes()
        self.assert_revision_consistency()
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(store.upgrade(self.db, self.work / "union-backup.db")["upgraded"], True)
        effective, _ = self.assert_revision_consistency()
        self.assertTrue(all(not r["derived"] for r in effective))
        log_before = events.query(self.db, revisions=True)
        self.assertEqual(store.upgrade(self.db, self.work / "union-again.db")["upgraded"], False)
        self.assertEqual(events.query(self.db, revisions=True), log_before)

    def test_read_only_view_reuses_revision_when_content_matches(self):
        self.add("A", self.listing)
        drop_legacy_sidecars(self.db)
        before = self.db.read_bytes()
        effective, log = self.assert_revision_consistency(expected_reasons=("comparable",), expected_deltas=("10",))
        self.assertTrue(all(not r["derived"] for r in effective))
        self.assertEqual([r["event"]["delta"] for r in effective if r["event"]["field"] == "commission"], ["10"])
        self.assertEqual(self.db.read_bytes(), before)
        log_before = events.query(self.db, revisions=True)
        with self.subTest(check="upgrade result"):
            self.assertEqual(store.upgrade(self.db, self.work / "same-backup.db"), {"schema_version": 4, "upgraded": True})
        self.assertEqual(events.query(self.db, revisions=True), log_before)

    def test_late_same_value_retracts_original_change_with_traceable_evidence(self):
        self.add("A", self.listing)
        effective = events.query(self.db)["rows"]
        old = next(r for r in effective if r["event"]["field"] == "commission")
        t2, t3 = normalize(row(T2))["observed_at"], normalize(row(T3))["observed_at"]
        self.assertEqual((old["event"]["delta"], old["event"]["observed_at"]), ("10", t3))
        store.save(self.db, [normalize(row(T2, 30))])
        changes = [r for r in events.query(self.db)["rows"] if r["event"]["field"] == "commission"]
        self.assertEqual([(r["event"]["observed_at"], r["event"]["delta"], r["event"]["direction"]) for r in changes],
                         [(t2, "10", "up")])
        log = events.query(self.db, revisions=True)["rows"]
        same = [r for r in log if r["event_id"] == old["event_id"]]
        self.assertEqual([(r["revision"], r["status"]) for r in same], [(1, "superseded"), (2, "retracted")])
        self.assertEqual(same[-1]["event"]["retraction"]["reason"], "recomputed_history")
        self.assertTrue(any(e["observed_at"] == t2 for e in same[-1]["event"]["retraction"]["evidence"]))


class BatchFieldCoverage(CLI):
    """AC-31a/AC-31b: field attribution and status evidence stay independent."""

    CASES = (
        (False, None, "comparable", 0),
        (True, None, "incomparable", 0),
        (True, "ACTIVE", "incomparable", 0),
        (True, "CLOSED", "incomparable", 1),
        (False, "CLOSED", "comparable", 1),
    )

    def run_case(self, db, covers_commission, status, order):
        store.save(db, [normalize(row(T1, 20)), normalize(row(T3, 30))])
        a_row = row(T2, observation_kind="list", commission=None)
        b_row = dict(a_row)
        b_fields = ["category", "tags", "program_status"]
        if covers_commission:
            b_fields.append("commission")
        if status:
            b_row.update(program_status=status, status_evidence=closed_evidence(status))
        batches = {"A": coverage_batch("a", ["category", "tags"]), "B": coverage_batch("b", b_fields)}
        records = {"A": a_row, "B": b_row}
        for name in order:
            store.save(db, [normalize(records[name])], batch=batches[name])
        return batches, records

    def replay_last(self, db, covers_commission, status, name):
        a_row = row(T2, observation_kind="list", commission=None)
        b_row = dict(a_row)
        b_fields = ["category", "tags", "program_status"]
        if covers_commission:
            b_fields.append("commission")
        if status:
            b_row.update(program_status=status, status_evidence=closed_evidence(status))
        record = a_row if name == "A" else b_row
        batch = coverage_batch(name.lower(), ["category", "tags"] if name == "A" else b_fields)
        return store.save(db, [normalize(record)], batch=batch)

    def summary(self, db):
        t1, t2, t3 = [normalize(row(t))["observed_at"] for t in (T1, T2, T3)]
        rows = events.query(db)["rows"]
        closed = [r["event"] for r in rows if r["event"]["type"] == "closed"]
        changes = [r["event"] for r in rows if r["event"]["field"] == "commission"]
        signal = signals.query(db, commission_up())
        return dict(
            closed=[(e["observed_at"], e["after"]["value"]["value"],
                     e["after"]["evidence"][0]["status_evidence"]["quote"]) for e in closed],
            changes=[(e["observed_at"], e["before"]["observed_at"] if e["before"] else None, e["delta"],
                      e["comparable"], e["reason"], e["direction"], e["unit"]) for e in changes],
            outcome=signal["outcome"], counts=signal["event_counts"])

    def stability(self, db):
        return observation_count(db), events.query(db)["rows"], events.query(db)["last_seq"]

    def test_field_coverage_and_status_evidence_combinations_are_order_stable(self):
        t1, t2, t3 = [normalize(row(t))["observed_at"] for t in (T1, T2, T3)]
        for index, (covers, status, kind, closed_count) in enumerate(self.CASES):
            expected_changes = ([(t3, t1, "10", True, "comparable", "up", "percentage_point")] if kind == "comparable"
                                else [(t2, t1, None, False, "unknown", None, None),
                                      (t3, t2, None, False, "unknown", None, None)])
            expected_closed = [(t2, "CLOSED", "Pine program is closed.")] if closed_count else []
            expected_outcome = "MATCH" if kind == "comparable" else "INCOMPARABLE"
            for order in (("A", "B"), ("B", "A"), ("A", "B", "B"), ("B", "A", "A")):
                with self.subTest(case=index, order=order):
                    db = self.work / f"case-{index}-{''.join(order)}.sqlite3"
                    self.run_case(db, covers, status, order)
                    summary = self.summary(db)
                    self.assertEqual(summary["changes"], expected_changes)
                    self.assertEqual(summary["closed"], expected_closed)
                    self.assertEqual(summary["outcome"], expected_outcome)
                    self.assertEqual(summary["counts"]["match"], 1 if kind == "comparable" else 0)
                    self.assertEqual(summary["counts"]["incomparable"], 2 if kind == "incomparable" else 0)
                    before = self.stability(db)
                    self.assertEqual(self.replay_last(db, covers, status, order[-1])["inserted"], 0)
                    self.assertEqual(self.stability(db), before)

    def test_only_batch_a_or_neither_covering_commission_keeps_bridge(self):
        t1, t3 = normalize(row(T1))["observed_at"], normalize(row(T3))["observed_at"]
        expected = [(t3, t1, "10", True, "comparable", "up", "percentage_point")]
        db = self.work / "only-a.sqlite3"
        store.save(db, [normalize(row(T1, 20)), normalize(row(T3, 30))])
        store.save(db, [normalize(row(T2, observation_kind="list", commission=None))],
                   batch=coverage_batch("a", ["category", "tags"]))
        self.assertEqual(self.summary(db)["changes"], expected)
        self.assertEqual(self.summary(db)["outcome"], "MATCH")

        db = self.work / "neither-covers.sqlite3"
        self.run_case(db, False, None, ("A", "B"))
        summary = self.summary(db)
        self.assertEqual(summary["changes"], expected)
        self.assertEqual(summary["closed"], [])
        self.assertEqual(summary["outcome"], "MATCH")

    def test_complete_unknown_row_blocks_bridge_even_with_uncovered_list_row(self):
        t1, t2, t3 = [normalize(row(t))["observed_at"] for t in (T1, T2, T3)]
        db = self.work / "complete-unknown.sqlite3"
        store.save(db, [normalize(row(T1, 20)), normalize(row(T2, commission=None)), normalize(row(T3, 30))])
        store.save(db, [normalize(row(T2, observation_kind="list", commission=None))],
                   batch=coverage_batch("a", ["category", "tags"]))
        summary = self.summary(db)
        self.assertEqual(summary["changes"], [
            (t2, t1, None, False, "unknown", None, None),
            (t3, t2, None, False, "unknown", None, None)])
        self.assertEqual(summary["outcome"], "INCOMPARABLE")


class LegacyAttribution(CLI):
    """AC-29a: old evidence attribution, migration and ambiguity stay bounded."""

    def setUp(self):
        super().setUp()
        self.listing = row(T2, observation_kind="list", commission=None)
        self.closed = dict(self.listing, program_status="CLOSED", status_evidence=closed_evidence())
        self.a_batch = coverage_batch("A", ["category", "tags"])
        self.b_batch = coverage_batch("B", ["category", "tags", "commission", "program_status"])

    def base(self, db, closed=None):
        store.save(db, [normalize(row(T1, 20)), normalize(row(T3, 30))])
        store.save(db, [normalize(self.listing)], batch=self.a_batch)
        store.save(db, [normalize(closed or self.closed)], batch=self.b_batch)

    def project(self, db):
        t1, t2, t3 = [normalize(row(t))["observed_at"] for t in (T1, T2, T3)]
        rows = events.query(db)["rows"]
        closed = [r["event"] for r in rows if r["event"]["type"] == "closed"]
        changes = [r["event"] for r in rows if r["event"]["field"] == "commission"]
        return dict(
            closed=[(e["plan_id"], e["observed_at"], e["after"]["evidence"][0]["status_evidence"]["quote"])
                    for e in closed],
            changes=[(e["observed_at"], e["delta"], e["comparable"], e["reason"],
                      e["before"]["observed_at"], e["after"]["observed_at"]) for e in changes],
            outcome=signals.query(db, commission_up())["outcome"],
            expected_times=(t1, t2, t3))

    def test_legacy_append_matches_new_database_from_first_receipt_of_second_batch(self):
        db_new = self.work / "new.db"
        self.base(db_new)

        db_direct = self.work / "direct.db"
        store.save(db_direct, [normalize(row(T1, 20)), normalize(row(T3, 30))])
        store.save(db_direct, [normalize(self.listing)], batch=self.a_batch)
        drop_legacy_sidecars(db_direct)
        store.save(db_direct, [normalize(self.closed)], batch=self.b_batch)

        db_upgrade = self.work / "upgrade.db"
        store.save(db_upgrade, [normalize(row(T1, 20)), normalize(row(T3, 30))])
        store.save(db_upgrade, [normalize(self.listing)], batch=self.a_batch)
        drop_legacy_sidecars(db_upgrade)
        upgrade_backup = self.work / "upgrade-backup.db"
        with self.subTest(check="upgrade result"):
            self.assertEqual(store.upgrade(db_upgrade, upgrade_backup), {"schema_version": 4, "upgraded": True})
        store.save(db_upgrade, [normalize(self.closed)], batch=self.b_batch)

        expected = self.project(db_new)
        self.assertEqual(expected["closed"], [("demo:A", normalize(row(T2))["observed_at"],
                                               "Pine program is closed.")])
        self.assertEqual(expected["changes"], [
            (expected["expected_times"][1], None, False, "unknown",
             expected["expected_times"][0], expected["expected_times"][1]),
            (expected["expected_times"][2], None, False, "unknown",
             expected["expected_times"][1], expected["expected_times"][2])])
        self.assertEqual(expected["outcome"], "INCOMPARABLE")
        for db in (db_direct, db_upgrade):
            self.assertEqual(self.project(db), expected, db.name)

        # Exact replay of 甲 adds no observation, event or revision in any path.
        for db in (db_new, db_direct, db_upgrade):
            before_count = observation_count(db)
            effective = events.query(db)["rows"]
            log = events.query(db, revisions=True)
            position = events.query(db)["last_seq"]
            self.assertEqual(store.save(db, [normalize(self.listing)], batch=self.a_batch)["inserted"], 0)
            self.assertEqual(observation_count(db), before_count)
            self.assertEqual(events.query(db)["rows"], effective)
            self.assertEqual(events.query(db)["last_seq"], position)
            self.assertEqual(events.query(db, revisions=True), log)

        # Auto and explicit upgrades keep restorable pre-migration backups.
        direct_backup = db_direct.with_name(db_direct.name + ".v3.backup")
        self.assertTrue(direct_backup.exists())
        for backup, original in ((direct_backup, db_direct), (upgrade_backup, db_upgrade)):
            restored = self.work / ("restored-" + original.stem + ".db")
            shutil.copyfile(backup, restored)
            before = restored.read_bytes()
            rows = events.query(restored)["rows"]
            self.assertEqual([r["event"]["delta"] for r in rows if r["event"]["field"] == "commission"], ["10"])
            self.assertFalse([r for r in rows if r["event"]["type"] == "closed"])
            self.assertEqual(restored.read_bytes(), before)

    def test_legacy_layouts_replay_same_facts_and_keep_explicit_attribution(self):
        reference = self.work / "reference.db"
        self.base(reference)
        expected = self.project(reference)
        log_reference = events.query(reference, revisions=True)

        # Multi-owner copy: replaying the same facts changes nothing.
        multi = self.work / "multi.db"
        shutil.copyfile(reference, multi)
        before = multi.read_bytes()
        for rows, batch in (([row(T1, 20), row(T3, 30)], None),
                            ([self.listing], self.a_batch), ([self.closed], self.b_batch)):
            result = store.save(multi, list(map(normalize, rows)), batch=batch)
            self.assertEqual(result["inserted"], 0)
        self.assertEqual(self.project(multi), expected)
        self.assertEqual(events.query(multi, revisions=True), log_reference)
        self.assertEqual(multi.read_bytes(), before)

        # The working writer may already be schema 4. Exercise a genuine schema-3
        # multi-owner layout separately from replaying the current database.
        previous = self.work / "multi-v3.db"
        shutil.copyfile(reference, previous)
        with sqlite3.connect(previous) as conn:
            legacy_layout(conn, ownership="multi")
        self.assertEqual(self.project(previous), expected)
        self.assertTrue(store.upgrade(previous, self.work / "multi-v3.bak")["upgraded"])
        self.assertEqual(self.project(previous), expected)
        self.assertEqual(events.query(previous, revisions=True), log_reference)

        # Old single-owner layout: one owner per evidence version, migrated on replay.
        single = self.work / "single.db"
        shutil.copyfile(reference, single)
        with sqlite3.connect(single) as conn:
            legacy_layout(conn, ownership="single")
            self.assertEqual(conn.execute("SELECT count(*) FROM evidence_batches").fetchone()[0], 2)
        self.assertEqual(self.project(single), expected)
        for rows, batch in (([row(T1, 20), row(T3, 30)], None),
                            ([self.listing], self.a_batch), ([self.closed], self.b_batch)):
            result = store.save(single, list(map(normalize, rows)), batch=batch)
            self.assertEqual(result["inserted"], 0)
        self.assertEqual(self.project(single), expected)
        self.assertEqual(events.query(single, revisions=True), log_reference)
        with self.subTest(check="migrated owner links"), sqlite3.connect(single) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 4)
            self.assertEqual(conn.execute("""SELECT batch_id FROM observation_occurrences
                WHERE batch_id IS NOT NULL ORDER BY batch_id""").fetchall(), [("A",), ("B",)])

        # No-ownership layout with uniquely matching evidence versions recovers the same facts.
        closed_distinct = dict(self.closed, source_url="https://example.org/A/closed")
        unique_reference = self.work / "unique-reference.db"
        self.base(unique_reference, closed=closed_distinct)
        expected_unique = self.project(unique_reference)
        unique = self.work / "unique-none.db"
        shutil.copyfile(unique_reference, unique)
        drop_legacy_sidecars(unique)
        self.assertEqual(self.project(unique), expected_unique)
        for rows, batch in (([row(T1, 20), row(T3, 30)], None),
                            ([self.listing], self.a_batch), ([closed_distinct], self.b_batch)):
            result = store.save(unique, list(map(normalize, rows)), batch=batch)
            self.assertEqual(result["inserted"], 0)
        self.assertEqual(self.project(unique), expected_unique)
        self.assertEqual(events.query(unique, revisions=True), events.query(unique_reference, revisions=True))

        # No-ownership layout with two indistinguishable list versions is ambiguous:
        # neither close nor numeric change may be guessed, and the reason stays visible.
        ambiguous = self.work / "ambiguous.db"
        shutil.copyfile(reference, ambiguous)
        drop_legacy_sidecars(ambiguous)
        before = ambiguous.read_bytes()
        projected = self.project(ambiguous)
        self.assertEqual(projected["closed"], [])
        self.assertEqual(projected["changes"], [
            (projected["expected_times"][1], None, False, "unknown",
             projected["expected_times"][0], projected["expected_times"][1]),
            (projected["expected_times"][2], None, False, "unknown",
             projected["expected_times"][1], projected["expected_times"][2])])
        self.assertEqual(projected["outcome"], "INCOMPARABLE")
        self.assertEqual(ambiguous.read_bytes(), before)
        history = store.timeline(ambiguous, ids=["demo:A"])["rows"][1]["versions"]
        self.assertTrue(all(v.get("unresolved") for v in history))
        reasons = {(entry["batch_id"], entry["reason"]) for v in history for entry in v["unresolved"]}
        self.assertEqual(reasons, {("A", "ambiguous_legacy_attribution"), ("B", "ambiguous_legacy_attribution")})

        # Interrupted migration leaves the original database untouched and keeps a backup.
        interrupted = self.work / "interrupted-backup.db"
        real_revise = events.revise

        def fail(*args, **kwargs):
            real_revise(*args, **kwargs)
            raise sqlite3.OperationalError("simulated interruption")

        with patch.object(events, "revise", fail), self.assertRaises(sqlite3.OperationalError):
            store.upgrade(ambiguous, interrupted)
        self.assertEqual(ambiguous.read_bytes(), before)
        self.assertTrue(interrupted.exists())
        self.assertEqual(store.upgrade(ambiguous, self.work / "ambiguous-backup.db")["upgraded"], True)
        after_upgrade = self.project(ambiguous)
        self.assertEqual(after_upgrade, projected)
        log = events.query(ambiguous, revisions=True)["rows"]
        self.assertTrue(any(r["event"]["type"] == "closed" and r["status"] == "retracted" for r in log))
        versions = store.timeline(ambiguous, ids=["demo:A"])["rows"][1]["versions"]
        self.assertTrue(all(v.get("unresolved") for v in versions))
        log_after = events.query(ambiguous, revisions=True)
        self.assertEqual(store.upgrade(ambiguous, self.work / "ambiguous-again.db")["upgraded"], False)
        self.assertEqual(events.query(ambiguous, revisions=True), log_after)

        # New explicit evidence after the old ambiguity is attributed to its own batch only.
        new_time = "2026-01-13T00:00:00Z"
        new_row = row(new_time, 30, observation_kind="list", program_status="CLOSED", status_evidence={
            "observed_at": new_time, "url": "https://example.org/status", "quote": "Pine program closed."})
        new_batch = dict(coverage_batch("C", ["category", "tags", "commission", "program_status"]),
                         started_at=new_time, completed_at=new_time)
        self.assertEqual(store.save(ambiguous, [normalize(new_row)], batch=new_batch)["inserted"], 1)
        rows = events.query(ambiguous)["rows"]
        closed = [r["event"] for r in rows if r["event"]["type"] == "closed"]
        self.assertEqual([(e["plan_id"], e["observed_at"]) for e in closed], [("demo:A", normalize(new_row)["observed_at"])])
        latest_versions = store.timeline(ambiguous, ids=["demo:A"])["rows"][-1]["versions"]
        self.assertTrue(all(not v.get("unresolved") for v in latest_versions))
        self.assertEqual([b["batch_id"] for b in latest_versions[0]["batches"]], ["C"])


class MonitoringScope(CheckCase):
    def test_check_tracks_members_across_sources_and_ignores_other_imports(self):
        # AC-35. The manifest adds B. C only entered via a separate import.
        self.save_rule(file_spec(commission_up()))
        write(self.work / "first.json", [row(T1)])
        self.assertEqual(self.check("first.json", output="first-report.json")["outcome"], "BASELINE")
        write(self.work / "expand.json", [row(T2), row(T2, source="other", source_id="B")])
        report = self.check("expand.json", output="expand-report.json")
        self.assertEqual(report["baseline_reason"], "source_expansion")
        self.import_rows([row(T1, 20, source_id="C"), row(T3, 40, source_id="C")])
        write(self.work / "final.json", [row(T3, 30), row(T3, 40, source="other", source_id="B")])
        report = self.check("final.json", output="final-report.json")
        hits = [(r["event"]["plan_id"], r["event"]["delta"])
                for r in report["new_events"] if r["status"] == "MATCH"]
        self.assertCountEqual(hits, [("demo:A", "10"), ("other:B", "20")])

    def test_export_uses_explicit_ids_even_when_another_plan_has_the_same_increase(self):
        # AC-32/41. Export receives a rule, not a particular check's state.
        # The saved IDs themselves give an unambiguous expected membership.
        self.save_rule({"collection": {"kind": "database"},
                        "rules": dict(commission_up(), ids=["demo:A", "other:B"])})
        self.import_rows([row(t, value, source=source, source_id=key)
                          for source, key, end in [("demo", "A", 30), ("other", "B", 40), ("demo", "C", 40)]
                          for t, value in [(T1, 20), (T2, end)]])
        summary = self.call("--db", "work.sqlite3", "export-signals", "--rule", "rule-watch-1.json",
                            "--output", "matches.csv")
        with (self.work / "matches.csv").open(encoding="utf-8-sig", newline="") as stream:
            exported = [(r["plan_id"], r["delta"]) for r in csv.DictReader(stream)]
        self.assertEqual(summary["written"], len(exported))
        self.assertCountEqual(exported, [("demo:A", "10"), ("other:B", "20")])

    def test_check_and_history_export_reconcile_exact_ids_and_thresholds(self):
        # AC-41a: actual monitoring manifest vs later historical export with explicit IDs.
        self.save_rule(file_spec(commission_up()))
        write(self.work / "first.json", [row(T1, 20)])
        first = self.check("first.json", output="first-report.json")
        self.assertEqual((first["outcome"], first["baseline_reason"]), ("BASELINE", "first_check"))
        self.import_rows([row(T1, 20, source_id="C"), row(T2, 40, source_id="C")], name="c-only.json")
        write(self.work / "second.json", [row(T2, 20), row(T1, 20, source="other", source_id="B")])
        second = self.check("second.json", output="second-report.json")
        self.assertEqual(second["baseline_reason"], "source_expansion")
        self.assertEqual(self.event_ids(second["baseline"]), [("other:B", "first_observed", None)])
        self.assertEqual(second["new_events"], [])
        write(self.work / "third.json", [row(T3, 30), row(T3, 40, source="other", source_id="B")])
        third = self.check("third.json", output="third-report.json")
        self.assertEqual(third["outcome"], "MATCH")
        self.assertEqual(self.event_ids(third["new_events"]),
                         [("demo:A", "field_changed", "commission"), ("other:B", "field_changed", "commission")])
        self.assertCountEqual([(r["event"]["plan_id"], r["event"]["delta"]) for r in third["new_events"]],
                              [("demo:A", "10"), ("other:B", "20")])
        self.assertNotIn("demo:C", json.dumps(third))
        self.assertEqual(json.loads((self.work / "third-report.json").read_text(encoding="utf-8")), third)
        replay = self.check("third.json", output="fourth-report.json")
        self.assertEqual((replay["outcome"], replay["new_events"]), ("EMPTY_WINDOW", []))

        self.save_rule({"collection": {"kind": "database"},
                        "rules": dict(commission_up(), ids=["demo:A", "other:B"])},
                       name="history", revision=1, filename="rule-history-1.json")
        summary = self.call("--db", "work.sqlite3", "export-signals", "--rule", "rule-history-1.json",
                            "--output", "history.csv")
        self.assertEqual(summary["written"], 2)
        with (self.work / "history.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([(r["plan_id"], r["event_type"], r["field"], r["delta"], r["unit"],
                           r["before"], r["after"], r["status"], r["revision"], r["seq"]) for r in rows],
                         [("demo:A", "field_changed", "commission", "10", "percentage_point",
                           "20%", "30%", "MATCH", "1", "5"),
                          ("other:B", "field_changed", "commission", "20", "percentage_point",
                           "20%", "40%", "MATCH", "1", "6")])
        self.assertTrue(all(r["event_id"] and r["before_observed_at"] and r["after_observed_at"]
                            and r["before_urls"] and r["after_urls"] for r in rows))

        self.save_rule({"collection": {"kind": "database"},
                        "rules": dict(commission_up("21"), ids=["demo:A", "other:B"])},
                       name="history", revision=2, filename="rule-history-2.json")
        strict = self.call("--db", "work.sqlite3", "export-signals", "--rule", "rule-history-2.json",
                           "--output", "history-21.csv")
        self.assertEqual((strict["written"], strict["outcome"]), (0, "NO_MATCH"))
        self.assertEqual(strict["event_counts"]["match"], 0)
        self.call("--db", "work.sqlite3", "export-signals", "--rule", "rule-history-2.json",
                  "--status", "all", "--output", "history-21-all.csv")
        with (self.work / "history-21-all.csv").open(encoding="utf-8-sig", newline="") as stream:
            candidates = [(r["plan_id"], r["delta"], r["status"]) for r in csv.DictReader(stream)
                          if r["plan_id"] in ("demo:A", "other:B") and r["event_type"] == "field_changed"]
        self.assertEqual(candidates, [("demo:A", "10", "NO_MATCH"), ("other:B", "20", "NO_MATCH")])


class DirectoryBaseline(CheckCase):
    def setUp(self):
        super().setUp()
        self.rule, self.state_path = self.work / "rule.json", self.work / "state.json"
        checks.save_rule(self.rule, "directory", 1, {
            "collection": {"kind": "klibon", "directory": True, "scope": {"catalog": "klibon"}},
            "rules": {"event_types": ["first_observed"]}})

    def client(self, slugs):
        client = Mock(calls=0)
        client.get.return_value = dict(
            offset=0, total=len(slugs),
            programs=[dict(slug=s, name=s, url="https://example.org/" + s, cookie_days=30) for s in slugs],
            license=dict(id="CC-BY-4.0", attribution="Klibon https://klibon.com/programs", url=klibon.BY))
        return client

    def run_check(self, n, slugs, *, rule=None, client=None):
        with patch.dict(os.environ, RADAR_OFFLINE="0"), patch("socket.socket", side_effect=AssertionError):
            return checks.check(self.work / "watch.db", rule or self.rule, self.state_path,
                                self.work / f"report-{n}.json", online=True,
                                client=client or self.client(slugs))

    def check_sequence(self, legacy):
        self.assertEqual(self.run_check(0, [])["outcome"], "BASELINE")
        if legacy:
            # The previous writer inferred sources from the empty member list.
            saved = self.state("state.json")
            saved["rules"]["directory:1"]["sources"] = []
            write(self.state_path, saved)
        first = self.run_check(1, ["a"])
        replay = self.run_check(2, ["a"])
        self.assertEqual((first["outcome"], first["baseline_reason"], replay["outcome"]),
                         ("MATCH", None, "EMPTY_WINDOW"))
        self.assertEqual(self.event_ids(first["new_events"]), [("klibon:a", "first_observed", None)])
        self.assertEqual(replay["new_events"], [])
        entry = self.state("state.json")["rules"]["directory:1"]
        self.assertEqual(entry["sources"], ["klibon"])
        self.assertEqual(entry["members"], ["klibon:a"])
        self.assertEqual(entry["tracked"], ["klibon:a"])
        self.assertEqual(entry["last_seq"], 1)
        self.assertEqual(entry["last_success_at"], replay["successful_at"])

    def test_first_member_reported_once(self):
        self.check_sequence(legacy=False)

    def test_first_member_reported_once_after_legacy_empty_baseline(self):
        self.check_sequence(legacy=True)

    def test_first_failure_does_not_create_baseline_until_success(self):
        failed_client = Mock(calls=0)
        failed_client.get.side_effect = klibon.Unavailable("Klibon connection failed")
        with self.assertRaises(checks.CheckFailure):
            self.run_check(0, [], client=failed_client)
        self.assertFalse(self.state_path.exists())
        first = self.run_check(1, ["a"])
        self.assertEqual((first["outcome"], first["baseline_reason"]), ("BASELINE", "first_check"))
        self.assertEqual(self.event_ids(first["baseline"]), [("klibon:a", "first_observed", None)])
        self.assertEqual(self.run_check(2, ["a"])["outcome"], "EMPTY_WINDOW")

    def test_legacy_empty_state_is_not_recovered_when_scope_changed(self):
        self.assertEqual(self.run_check(0, [])["outcome"], "BASELINE")
        saved = self.state("state.json")
        entry = saved["rules"]["directory:1"]
        entry["sources"] = []
        entry["scope"] = "0" * 64
        write(self.state_path, saved)
        changed = self.run_check(1, ["a"])
        self.assertEqual((changed["outcome"], changed["baseline_reason"]), ("BASELINE", "scope_changed"))
        self.assertEqual(self.event_ids(changed["baseline"]), [("klibon:a", "first_observed", None)])

    def test_scope_revision_change_rebuilds_klibon_baseline(self):
        self.assertEqual(self.run_check(0, [])["outcome"], "BASELINE")
        second_rule = self.work / "rule-2.json"
        checks.save_rule(second_rule, "directory", 2, {
            "collection": {"kind": "klibon", "directory": True, "scope": {"catalog": "klibon"},
                           "scope_revision": 2},
            "rules": {"event_types": ["first_observed"]}})
        rebuilt = self.run_check(1, ["a"], rule=second_rule)
        self.assertEqual((rebuilt["outcome"], rebuilt["baseline_reason"]), ("BASELINE", "first_check"))
        self.assertEqual(self.event_ids(rebuilt["baseline"]), [("klibon:a", "first_observed", None)])
