"""Exercise the frozen cases at the coordinator boundary, without installing a CLI."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

from tests import sync_v04_fixtures as f
from tests import test_sync_v04_requests as requests, test_sync_v04_transactions as transactions
from tests.sync_v04_support import Scenario, SyncCase, rows, source_of


class Direct(Scenario):
    def start(self, *args, **options):
        if args[:1] == ("sync",):
            options["entry"] = Path(__file__).with_name("coordinator_worker.py")
        return super().start(*args, **options)


class Coordinator:
    def scenario(self):
        self.num += 1
        return Direct(self, self.folder / str(self.num))


class Transactions(Coordinator, transactions.Transactions):
    pass


class Compatibility(Coordinator, transactions.Compatibility):
    pass


class Requests(Coordinator, requests.Requests):
    pass


class Admission(Coordinator, SyncCase):
    # AC-49 is specifically about the future CLI, so exercise only AC-50–52 here.
    test_read_only = requests.Admission.test_ac50_read_only_status_does_not_infer_sync_from_other_commands
    test_denial = requests.Admission.test_ac51_default_dual_and_explicit_permission_deny_without_starting
    test_single = requests.Admission.test_ac51_synthetic_single_source_does_not_select_klibon
    test_no_writes = requests.Admission.test_ac51_offline_and_missing_grants_leave_empty_directory_empty
    test_revocation = requests.Admission.test_ac52_revocation_before_request_during_wait_after_body_and_before_reference
    test_preselection = requests.Admission.test_ac52_preselection_revocation_preserves_first_attempt


class Recovery(Coordinator, SyncCase):
    def test_ignored_reference_write_rolls_back_batch_and_preserves_success(self):
        s = self.scenario()
        initial, _ = s.sync(f.K, wire=[f.k(f.K_A)])
        before = s.facts()
        with closing(sqlite3.connect(s.db)) as db, db:
            db.execute("""CREATE TRIGGER skip_reference BEFORE UPDATE ON schema_meta
                       WHEN NEW.key='sync.v1.run.2' AND instr(NEW.value, '"batch_id"')
                       BEGIN SELECT RAISE(IGNORE); END""")
        report, trace = s.sync(f.K, at=f.T2, wire=[f.k()], outcome="FAILED")
        s.failed(report, f.K, stage="commit", last_success=source_of(initial, f.K)["last_success"], trace=trace)
        self.assertEqual(s.facts(), before)
        self.assertEqual(s.status(at=f.T2), dict(report, mode="status"))

    def test_error_after_commit_does_not_overwrite_success_or_repeat_request(self):
        s = self.scenario()
        report, trace = s.sync(grant="synthetic", wire=[f.k(f.K_A), f.o(f.O_A)],
                               hook=dict(point="k_committed", action="error"))
        s.success(report, f.K, [f.K_ID], f.T1, trace=trace)
        s.success(report, f.O, [f.O_ID], f.T1, trace=trace)
        self.assertEqual(s.counts(), (2, 2, 2))
        self.assertEqual(s.status(grant="synthetic"), dict(report, mode="status"))

    def test_failure_record_unwritable_stops_requests_and_recovers_on_next_run(self):
        s = self.scenario()
        initial, _ = s.sync(f.K, wire=[f.k(f.K_A)])
        with closing(sqlite3.connect(s.db)) as db, db:
            db.execute("""CREATE TRIGGER reject_failure BEFORE UPDATE ON schema_meta
                       WHEN NEW.key LIKE 'sync.v1.run.%' AND instr(NEW.value, '"FAILED"')
                       BEGIN SELECT RAISE(ABORT, 'synthetic interruption'); END""")
        report, _ = s.sync(grant="synthetic", at=f.T2, wire=[f.timeout(f.K_URL)], outcome="INCOMPLETE")
        self.assertEqual([item["result"] for item in report["sources"]], ["RUNNING", "PENDING"])
        self.assertEqual(s.status(at=f.T2, grant="synthetic"), dict(report, mode="status"))
        self.assertEqual(source_of(report, f.K)["last_success"], source_of(initial, f.K)["last_success"])
        with closing(sqlite3.connect(s.db)) as db, db:
            db.execute("DROP TRIGGER reject_failure")
        retry, _ = s.sync(f.O, grant="synthetic", at=f.T3, wire=[f.o()])
        previous = source_of(retry, f.K)["last_attempt"]
        self.assertEqual(previous["failure"]["stage"], "interrupted")
        for field in ("finished_at", "requests", "bytes", "total", "received", "unique", "http"):
            self.assertIsNone(previous[field])
        self.assertEqual(s.counts(), (2, 1, 1))

    def test_numeric_order_survives_clock_reversal_and_ten_runs(self):
        s = self.scenario()
        for n in range(1, 11):
            report, _ = s.sync(f.K, wire=[f.k(f.K_A)], at=f.T2 if n < 10 else f.T1)
            self.assertEqual(report["run_id"], n)
        self.assertEqual(s.status(), dict(report, mode="status"))
        self.assertEqual(source_of(report, f.K)["last_success"]["observed_at"], f.T1)
        # Backfilling T1 creates a new first observation and retracts T2's.
        self.assertEqual(s.counts(), (10, 2, 3))
        self.assertEqual(rows(s.db, "SELECT event_time,change_kind FROM signal_revisions ORDER BY seq"),
                         [(f.T2, "created"), (f.T1, "created"), (f.T2, "retracted")])
        self.assertEqual([(e["type"], e["observed_at"]) for e in s.events()], [("first_observed", f.T1)])
        self.assertEqual(rows(s.db, "PRAGMA integrity_check"), [("ok",)])
        self.assertEqual(rows(s.db, "PRAGMA foreign_key_check"), [])

    def test_alias_lock_and_multiple_hard_links_refuse_before_request(self):
        import fcntl
        s = self.scenario()
        s.sync(f.K, wire=[f.k()])
        alias = s.work / "alias"
        alias.symlink_to(s.db)
        with (s.work / "D.sync.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            out, err, _ = s.call("sync", db=alias, code=3, expected_calls=[])
            self.assertEqual((out, err.strip()), ("", "sync_busy"))
        os.link(s.db, s.work / "hard")
        s.call("sync", code=3, expected_calls=[])
        self.assertEqual(s.status(db=alias)["run_id"], 1)

    def test_invalid_references_or_unknown_sync_versions_fail_closed(self):
        for field, value in [("source", "other"), ("source_version", "v9"), ("scope_revision", 2),
                             ("attempt_id", "other"), ("outcome", "FAILED"), ("key", "sync.v2.run.1")]:
            with self.subTest(field=field):
                s = self.scenario()
                s.sync(f.K, wire=[f.k(f.K_A)])
                with closing(sqlite3.connect(s.db)) as db, db:
                    if field == "key":
                        db.execute("UPDATE schema_meta SET key=? WHERE key='sync.v1.run.1'", (value,))
                    else:
                        body = json.loads(db.execute("SELECT body FROM collection_batches").fetchone()[0])
                        body[field] = value
                        db.execute("UPDATE collection_batches SET body=?", (json.dumps(body),))
                before = s.db.read_bytes()
                self.assertIsNone(s.status(code=3))
                s.call("sync", code=3, expected_calls=[])
                self.assertEqual(s.db.read_bytes(), before)
