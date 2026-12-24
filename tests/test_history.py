"""Step 27: historical evidence, transactional upgrade and legacy compatibility."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from affiliate_radar import events, store
from affiliate_radar.model import Invalid, canonical, normalize
from affiliate_radar.monitoring import batch_metadata
from tests.fixtures import demo, write
from tests.legacy_layout import legacy_layout
from tests.monitoring_cases import PERIODS, T1, T2, T3, row
from tests.test_cli import CLI


def legacy(path, records):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE plans(id TEXT PRIMARY KEY, merchant TEXT NOT NULL, channel TEXT, market TEXT)")
        db.execute("CREATE TABLE observations(id TEXT REFERENCES plans(id), observed_at TEXT, body TEXT, PRIMARY KEY(id,observed_at,body)) WITHOUT ROWID")
        for r in records:
            key = r["source"] + ":" + r["source_id"]
            db.execute("INSERT OR IGNORE INTO plans VALUES (?,?,?,?)", (key, *store.identity(r)))
            db.execute("INSERT INTO observations VALUES (?,?,?)", (key, r["observed_at"], canonical(r)))


def version(path):
    with sqlite3.connect(path) as db:
        return db.execute("PRAGMA user_version").fetchone()[0]


def status_row(time=T2, status="CLOSED"):
    return row(time, 30, program_status=status, status_evidence={
        "quote": "The Pine program is " + status.lower() + ".", "url": "https://example.org/status",
        "observed_at": time, "version": "synthetic-1"})


class HistoricalStorage(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.db = self.work / "old.sqlite3"

    def test_upgrade_backup_replay_restore_and_read_does_not_migrate(self):
        records = list(map(normalize, demo()))
        legacy(self.db, records)
        original_bytes = self.db.read_bytes()
        original = store.history(self.db, latest=True)
        timeline = store.timeline(self.db)
        self.assertEqual(version(self.db), 0)
        self.assertTrue(all(v["program_status"] == {"state": "UNKNOWN"} for r in timeline["rows"] for v in r["versions"]))
        backup = self.work / "safe.sqlite3"
        with self.subTest(check="upgrade result"):
            self.assertEqual(store.upgrade(self.db, backup), {"schema_version": 4, "upgraded": True})
        self.assertEqual(version(backup), 0)
        self.assertEqual(store.history(self.db, latest=True), original)
        self.assertEqual(store.save(self.db, records), dict(input=5, inserted=0, duplicates=5, conflicts=0))
        self.assertEqual(store.history(self.db), records)
        self.assertEqual(store.upgrade(self.db, backup)["upgraded"], False)
        shutil.copyfile(backup, self.db)
        self.assertEqual(version(self.db), 0)
        self.assertEqual(store.history(self.db), records)
        self.assertEqual(self.db.read_bytes(), backup.read_bytes())

    def test_v3_upgrade_heals_plans_missing_revisions(self):
        records = list(map(normalize, demo()))
        store.save(self.db, records)
        with sqlite3.connect(self.db) as db:
            legacy_layout(db)
            db.execute("DELETE FROM signal_revisions WHERE plan_id != ?", ("demo:A",))
            db.execute("UPDATE sqlite_sequence SET seq=1 WHERE name='signal_revisions'")
        backup = self.work / "heal-backup.sqlite3"
        with self.subTest(check="upgrade result"):
            self.assertEqual(store.upgrade(self.db, backup), {"schema_version": 4, "upgraded": True})
        self.assertEqual(version(backup), 3)
        with self.subTest(check="stored schema"):
            self.assertEqual(version(self.db), 4)
        healed = events.query(self.db, revisions=True)["rows"]
        self.assertEqual(sorted(r["event"]["plan_id"] for r in healed),
                         ["demo:A", "demo:B", "demo:C", "demo:D", "demo:E"])
        self.assertTrue(all(r["historical"] for r in healed if r["event"]["plan_id"] != "demo:A"))
        again = self.work / "again.sqlite3"
        with self.subTest(check="second upgrade result"):
            self.assertEqual(store.upgrade(self.db, again), {"schema_version": 4, "upgraded": False})
        self.assertFalse(again.exists())

    def test_upgrade_rollback_and_automatic_backup(self):
        records = [normalize(demo()[0])]
        legacy(self.db, records)
        before = self.db.read_bytes()
        real_migrate = store.migrate
        def interrupted(db):
            real_migrate(db)
            raise sqlite3.OperationalError("simulated interruption")
        backup = self.work / "failed-upgrade-backup.sqlite3"
        with patch.object(store, "migrate", interrupted), self.assertRaises(sqlite3.OperationalError):
            store.upgrade(self.db, backup)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(version(self.db), 0)
        self.assertEqual(store.history(backup), records)
        self.assertEqual(store.save(self.db, records)["inserted"], 0)
        automatic = self.db.with_name(self.db.name + ".v0.backup")
        self.assertEqual(version(automatic), 0)
        self.assertEqual(store.history(automatic), records)
        with self.subTest(check="stored schema"):
            self.assertEqual(version(self.db), 4)
        shutil.copyfile(automatic, self.db)
        with patch.object(store, "migrate", interrupted), self.assertRaises(sqlite3.OperationalError):
            store.save(self.db, records)
        self.assertEqual(version(self.db), 0)
        self.assertEqual(store.save(self.db, records)["duplicates"], 1)
        self.assertEqual(store.history(automatic), records)  # original backup never replaced

    def test_refuse_unrelated_database_backup_overwrite_and_future_version(self):
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE unrelated(value TEXT)")
        before = self.db.read_bytes()
        backup = self.work / "never.sqlite3"
        with self.assertRaises(Invalid):
            store.upgrade(self.db, backup)
        self.assertFalse(backup.exists())
        self.assertEqual(self.db.read_bytes(), before)
        self.db.unlink()
        legacy(self.db, [normalize(demo()[0])])
        backup.write_text("preserve")
        with self.assertRaises(FileExistsError):
            store.upgrade(self.db, backup)
        self.assertEqual(backup.read_text(), "preserve")
        self.assertEqual(version(self.db), 0)
        with sqlite3.connect(self.db) as db:
            db.execute("PRAGMA user_version=99")
        with self.assertRaises(Invalid):
            store.upgrade(self.db, self.work / "future.sqlite3")
        self.assertFalse((self.work / "future.sqlite3").exists())

    def test_legacy_float_bodies_stay_deduplicated_with_exact_decimals(self):
        from decimal import Decimal
        record = normalize(row(T1, 0.00001, raw={"note": 1.0}))

        def legacy_value(value):
            if isinstance(value, Decimal):
                return float(value)
            if isinstance(value, dict):
                return {key: legacy_value(item) for key, item in value.items()}
            if isinstance(value, list):
                return [legacy_value(item) for item in value]
            return value

        body = json.dumps(legacy_value(record), ensure_ascii=False, sort_keys=True,
                          allow_nan=False, separators=(",", ":"))
        self.assertIn('"amount":1e-05', body)
        self.assertIn('"note":1.0', body)
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE plans(id TEXT PRIMARY KEY, merchant TEXT NOT NULL, channel TEXT, market TEXT)")
            db.execute("CREATE TABLE observations(id TEXT REFERENCES plans(id), observed_at TEXT, body TEXT, "
                       "PRIMARY KEY(id,observed_at,body)) WITHOUT ROWID")
            db.execute("INSERT INTO plans VALUES (?,?,?,?)", ("demo:A", *store.identity(record)))
            db.execute("INSERT INTO observations VALUES (?,?,?)", ("demo:A", record["observed_at"], body))
        store.upgrade(self.db, self.work / "decimal-backup.sqlite3")
        revisions = events.query(self.db, revisions=True)
        self.assertEqual(store.save(self.db, [record]), dict(input=1, inserted=0, duplicates=1, conflicts=0))
        self.assertEqual(store.history(self.db), [record])
        self.assertEqual(events.query(self.db, revisions=True), revisions)
        versions = store.timeline(self.db, ids=["demo:A"])["rows"][0]["versions"]
        self.assertEqual(len(versions), 1)

    def test_timeline_late_same_time_versions_timezone_and_identities(self):
        records = list(map(normalize, [PERIODS[2], PERIODS[0], PERIODS[1],
            row(T2, 40, source_url="https://example.org/alternative"),
            row(T2, 30, source_url="https://example.org/second-proof"),
            row(T1, source_id="B", channel="N2"), row(T1, source="other")]))
        store.save(self.db, records)
        replay = normalize(dict(PERIODS[0], observed_at="2026-01-10T08:00:00+08:00"))
        self.assertEqual(store.save(self.db, [replay])["duplicates"], 1)
        result = store.timeline(self.db, ids=["demo:A"])["rows"]
        self.assertEqual([r["observed_at"] for r in result], [normalize(row(t))["observed_at"] for t in (T1, T2, T3)])
        self.assertEqual(len(result[1]["versions"]), 3)
        self.assertEqual(result[1]["conflicts"], ["commission"])
        bounded = store.timeline(self.db, ids=["demo:A"], start=T2, end=T3)["rows"]
        self.assertEqual(bounded, result[1:2])
        self.assertEqual(len(store.timeline(self.db)["rows"]), 5)
        with self.assertRaises(Invalid):
            store.timeline(self.db, start=T3, end=T2)

    def test_evidence_sidecar_and_transaction_rollback(self):
        plain = normalize(row(T2, 30))
        store.save(self.db, [plain])
        before = store.history(self.db, latest=True)
        closed = normalize(status_row())
        self.assertEqual(store.save(self.db, [closed])["duplicates"], 1)
        self.assertEqual(store.history(self.db, latest=True), before)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT body FROM observations").fetchone()[0], canonical(plain))
        active = normalize(status_row(status="ACTIVE"))
        store.save(self.db, [active, closed])
        historical = store.timeline(self.db)["rows"][0]
        self.assertEqual(historical["conflicts"], ["program_status"])
        # Plain, ACTIVE and CLOSED have distinct submission records even without a batch.
        with self.subTest(check="full row retained"):
            self.assertCountEqual([v["program_status"].get("value") for v in historical["versions"]],
                                  [None, "ACTIVE", "CLOSED"])
        snapshot = store.timeline(self.db)
        original_add = store.add
        def fail(db, record):
            original_add(db, record)
            raise sqlite3.OperationalError("simulated write failure")
        with patch.object(store, "add", fail), self.assertRaises(sqlite3.OperationalError):
            store.save(self.db, [normalize(status_row(T3))])
        self.assertEqual(store.timeline(self.db), snapshot)
        new = self.work / "new.sqlite3"
        with patch.object(store, "add", fail), self.assertRaises(sqlite3.OperationalError):
            store.save(new, [closed])
        self.assertFalse(new.exists())

    def test_batch_metadata_and_rollback(self):
        batch = {"batch_id": "demo-1", "source": "demo", "scope": {"ids": ["A"]},
                 "scope_revision": 1, "started_at": T2, "completed_at": T2, "outcome": "SUCCESS",
                 "detail_coverage": {"ids": ["A"], "complete": True},
                 "field_coverage": {"detail": ["commission", "program_status"]}}
        record = normalize(dict(status_row(), observation_kind="detail"))
        store.save(self.db, [record], batch=batch)
        self.assertEqual(store.save(self.db, [record], batch=batch)["duplicates"], 1)
        result = store.timeline(self.db)["rows"][0]["versions"][0]
        self.assertEqual(result["observation_kind"], "detail")
        self.assertEqual(result["batches"], [batch_metadata(batch)])
        for bad in [dict(batch, scope={"api_key": "secret"}),
                    dict(batch, field_coverage={"detail": [{}]}),
                    dict(batch, outcome="FAILED"),
                    dict(batch, detail_coverage={"ids": ["B"], "complete": True})]:
            with self.assertRaises(Invalid):
                store.save(self.db, [record], batch=bad)
        before = store.timeline(self.db)
        with self.assertRaises(Invalid):
            store.save(self.db, [normalize(dict(status_row(T3), market="GB"))], batch=dict(batch, batch_id="demo-2"))
        self.assertEqual(store.timeline(self.db), before)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM collection_batches").fetchone()[0], 1)

    @unittest.skipUnless(os.environ.get("RADAR_LEGACY_TEST_DB"), "external legacy database not configured")
    def test_real_legacy_copy_upgrade_rollback_replay_and_restore(self):
        source = Path(os.environ["RADAR_LEGACY_TEST_DB"])
        original_bytes = source.read_bytes()
        with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as old, sqlite3.connect(self.db) as copy:
            old.backup(copy)
        self.assertEqual(version(self.db), 0)
        baseline = store.history(self.db)
        self.assertEqual(len(baseline), 65)
        snapshot = store.history(self.db, latest=True)
        before = self.db.read_bytes()
        real_migrate = store.migrate
        def interrupted(db):
            real_migrate(db)
            raise sqlite3.OperationalError("simulated interruption")
        with patch.object(store, "migrate", interrupted), self.assertRaises(sqlite3.OperationalError):
            store.upgrade(self.db, self.work / "interrupted.sqlite3")
        self.assertEqual(self.db.read_bytes(), before)
        backup = self.work / "real-backup.sqlite3"
        store.upgrade(self.db, backup)
        with self.subTest(check="schema 4 and complete migrated facts"):
            self.assertEqual(version(self.db), 4)
            with sqlite3.connect(self.db) as conn:
                self.assertEqual(conn.execute("""SELECT count(*) FROM observation_occurrences
                    WHERE kind='full' AND batch_id IS NULL""").fetchone()[0], 65)
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(store.save(self.db, baseline), dict(input=65, duplicates=65, inserted=0, conflicts=0))
        self.assertEqual(store.history(self.db), baseline)
        self.assertEqual(store.history(self.db, latest=True), snapshot)
        self.assertTrue(all(v["program_status"] == {"state": "UNKNOWN"} for r in store.timeline(self.db)["rows"] for v in r["versions"]))
        shutil.copyfile(backup, self.db)
        self.assertEqual(version(self.db), 0)
        self.assertEqual(store.history(self.db), baseline)
        self.assertEqual(source.read_bytes(), original_bytes)


class HistoryCommands(CLI):
    def test_status_json_csv_and_history(self):
        for ext in ("json", "csv"):
            path = self.work / ("status." + ext)
            r = status_row()
            r["observation_kind"] = None  # empty optional CSV column defaults absent
            write(path, [r])
            result = self.call("import", path)
            self.assertEqual(set(result), {"input", "duplicates", "inserted", "conflicts"})
        result = self.call("history", "--id", "demo:A", "--start", T2, "--end", T3)
        self.assertEqual(result["rows"][0]["versions"][0]["program_status"]["value"], "CLOSED")
        self.assertEqual(len(result["rows"][0]["versions"]), 1)
        self.call("history", "--start", T3, "--end", T2, code=2)
        self.call("history", "--id", "bad", code=2)
        for bad in [dict(status_row(), status_evidence=None),
                    dict(status_row(), status_evidence={"quote": "closed", "url": "https://example.org", "observed_at": T1}),
                    dict(status_row(), status_evidence={"quote": "https://example.org?token=hidden", "url": "https://example.org", "observed_at": T2})]:
            write(self.work / "bad.json", [bad])
            self.assertNotIn("hidden", self.call("import", self.work / "bad.json", code=2))

    def test_explicit_upgrade_command(self):
        db = self.work / "radar.sqlite3"
        legacy(db, [normalize(row())])
        with self.subTest(check="upgrade command"):
            self.assertEqual(self.call("upgrade", "--backup", self.work / "backup.sqlite3"),
                             {"schema_version": 4, "upgraded": True})
        self.assertEqual(version(self.work / "backup.sqlite3"), 0)
        self.assertEqual(len(self.call("history")["rows"]), 1)

    def test_no_db_read_upgrade_errors_and_batch_file(self):
        self.assertEqual(self.call("history")["rows"], [])
        self.assertFalse((self.work / "radar.sqlite3").exists())
        self.call("upgrade", "--backup", self.work / "backup", code=2)
        batch = {"batch_id": "batch-file", "source": "demo", "scope": {"ids": ["A"]},
                 "scope_revision": 1, "started_at": T1, "completed_at": T2, "outcome": "SUCCESS"}
        path = self.work / "plain.json"
        write(path, [row()])
        meta = self.work / "batch.json"
        meta.write_text(json.dumps(batch))
        self.call("import", path, "--batch", meta)
        self.assertEqual(self.call("history")["rows"][0]["versions"][0]["batches"][0]["batch_id"], "batch-file")
