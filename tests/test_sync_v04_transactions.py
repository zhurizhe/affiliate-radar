"""AC-60–64: committed SQLite facts, read snapshots, recovery and old data."""
from contextlib import closing
import json
import os
import sqlite3
import time

from tests import sync_v04_fixtures as f
from tests.legacy_layout import legacy_layout
from tests.sync_v04_support import SyncCase, manifest, rows, source_of


class Transactions(SyncCase):
    def test_ac60_both_partial_results_full_failure_and_persisted_status(self):
        for k_ok, o_ok, outcome, counts in [(True, True, "SUCCESS", (2, 3, 3)),
                                            (True, False, "PARTIAL", (1, 1, 1)),
                                            (False, True, "PARTIAL", (1, 2, 2)),
                                            (False, False, "FAILED", (0, 0, 0))]:
            with self.subTest(k_ok=k_ok, o_ok=o_ok):
                s = self.scenario()
                report, trace = s.sync(grant="synthetic", outcome=outcome, wire=[
                    f.k(f.K_A) if k_ok else f.timeout(f.K_URL), f.o(f.O_A, f.O_U) if o_ok else f.timeout(f.O_URL)])
                self.assertEqual(report["selected"], [f.K, f.O])
                seen_ids = set()
                for name, ok, ids in [(f.K, k_ok, [f.K_ID]), (f.O, o_ok, [f.O_ID, f.U_ID])]:
                    if ok:
                        attempt, _ = s.success(report, name, ids, f.T1, trace=trace)
                        self.assertEqual(attempt["conflicts"], 0)
                        seen_ids.add(attempt["batch_id"])
                    else:
                        attempt = s.failed(report, name, stage="request", counts=(None, 0, 0), trace=trace)
                    seen_ids.add(attempt["attempt_id"])
                self.assertEqual(len(seen_ids), 2 + int(k_ok) + int(o_ok))
                self.assertEqual(s.counts(), counts)
                self.assertEqual(s.status(grant="synthetic"), dict(report, mode="status"))

    def test_ac60_previous_success_survives_failure_and_later_single_source_restart(self):
        s = self.scenario()
        first, _ = s.sync(grant="synthetic", wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)])
        second, trace = s.sync(grant="synthetic", at=f.T2, outcome="PARTIAL", wire=[f.k(f.K_A), f.timeout(f.O_URL)])
        prev = source_of(first, f.O)["last_success"]
        k, _ = s.success(second, f.K, [f.K_ID], f.T2, absent=[], trace=trace)
        s.failed(second, f.O, stage="request", counts=(None, 0, 0), last_success=prev, trace=trace)
        self.assertEqual(s.counts(), (3, 4, 3))
        third, trace = s.sync(f.O, at=f.T3, grant="synthetic", wire=[f.o(f.O_A, f.O_U)])
        s.success(third, f.O, [f.O_ID, f.U_ID], f.T3, absent=[], trace=trace)
        self.assertEqual((source_of(third, f.K)["result"], source_of(third, f.K)["last_success"]), ("NOT_SELECTED", k))
        self.assertLess(int(first["run_id"]), int(second["run_id"]))
        self.assertLess(int(second["run_id"]), int(third["run_id"]))
        self.assertEqual(s.counts(), (4, 6, 3))
        self.assertEqual([event for event in s.events() if event["type"] != "first_observed"], [])
        s.never(s.status(at=f.T3, grant="synthetic", db=s.work / "other"))

    def test_ac61_first_empty_directory_commits_a_full_batch(self):
        for channel, response in ((f.K, f.k()), (f.O, f.o())):
            with self.subTest(channel=channel):
                s = self.scenario()
                report, trace = s.sync(channel, grant="synthetic", wire=[response])
                s.success(report, channel, [], f.T1, trace=trace, pages=[{"offset": 0, "count": 0}])
                self.assertEqual(s.counts(), (1, 0, 0))
                self.assertEqual(s.cli("history", offline=True)["rows"], [])

    def test_ac61_failed_directory_does_not_set_absence_and_empty_keeps_history(self):
        s = self.scenario()
        first, trace = s.sync(f.O, grant="synthetic", wire=[f.o(f.O_A, f.O_U)])
        initial, _ = s.success(first, f.O, [f.O_ID, f.U_ID], f.T1, trace=trace)
        second, trace = s.sync(f.O, grant="synthetic", at=f.T2, wire=[f.timeout(f.O_URL)], outcome="FAILED")
        s.failed(second, f.O, last_success=initial, stage="request", trace=trace)
        self.assertEqual(source_of(s.status(at=f.T2, grant="synthetic"), f.O)["last_success"], initial)
        for at, absent in [(f.T3, [f.O_ID, f.U_ID]), (f.T4, [])]:
            report, trace = s.sync(f.O, grant="synthetic", wire=[f.o()], at=at)
            a, _ = s.success(report, f.O, [], at, trace=trace, absent=absent)
            self.assertEqual(source_of(s.status(at=at, grant="synthetic"), f.O)["last_success"], a)
            history = s.cli("history", offline=True)["rows"]
            self.assertEqual([(row["id"], row["observed_at"]) for row in history], [(f.O_ID, f.T1), (f.U_ID, f.T1)])
        self.assertEqual(s.counts(), (3, 2, 2))
        self.assertEqual([event for event in s.events() if event["type"] == "closed"], [])

    def test_ac63a_declared_batch_members_must_match_stored_batch_observations(self):
        s = self.scenario()
        report, _ = s.sync(f.K, wire=[f.k(f.K_A)])
        batch_id = source_of(report, f.K)["last_success"]["batch_id"]
        before = s.facts()
        before_events = s.events("--id", f.K_ID)
        (body,), = rows(s.db, "SELECT body FROM collection_batches WHERE batch_id=?", (batch_id,))
        batch = json.loads(body)
        self.assertEqual(batch["list_coverage"]["ids"], ["A"])
        self.assertEqual(rows(s.db, "SELECT id FROM batch_observations WHERE batch_id=?", (batch_id,)),
                         [(f.K_ID,)])
        batch["list_coverage"]["ids"] = ["B"]
        altered = json.dumps(batch, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        with closing(sqlite3.connect(s.db)) as conn, conn:
            conn.execute("UPDATE collection_batches SET body=? WHERE batch_id=?", (altered, batch_id))
        tampered = s.facts()
        knobs = rows(s.db, "SELECT * FROM schema_meta ORDER BY key")
        self.assertEqual(tampered["batch_observations"], before["batch_observations"])
        self.assertIsNone(s.status(code=3))
        self.assertEqual(s.facts(), tampered)
        out, err, trace = s.call("sync", "--source", f.K, code=3, expected_calls=[], at=f.T2,
                                 wire=[f.k(f.K_A)])
        self.assertEqual(out, "")
        self.assertTrue(err.strip())
        self.assertEqual(trace["calls"], [])
        self.assertEqual(s.facts(), tampered)
        self.assertEqual(rows(s.db, "SELECT * FROM schema_meta ORDER BY key"), knobs)
        self.assertEqual(s.events("--id", f.K_ID), before_events)
        self.assertEqual(s.cli("search", offline=True)["rows"][0]["id"], f.K_ID)

    def test_ac63a_empty_directory_and_identical_replay_remain_valid(self):
        empty = self.scenario()
        report, _ = empty.sync(f.K, wire=[f.k()])
        empty.success(report, f.K, [], f.T1, pages=[{"offset": 0, "count": 0}])
        self.assertEqual(empty.status(at=f.T1)["outcome"], "SUCCESS")
        replay = self.scenario()
        result, _ = replay.sync(f.K, wire=[f.k(f.K_A)])
        _, batch = replay.success(result, f.K, [f.K_ID], f.T1)
        before = replay.facts()
        version = replay.latest(f.K_ID)
        payload = replay.input("same-rows.json", [dict(version["observation"], observation_kind="list")])
        metadata = replay.input("same-batch.json", batch)
        self.assertEqual(replay.cli("import", payload, "--batch", metadata, offline=True)["duplicates"], 1)
        self.assertEqual(replay.facts(), before)
        self.assertEqual(replay.status(at=f.T1)["outcome"], "SUCCESS")

    def test_ac62_lock_contention_and_readonly_running_snapshot(self):
        s = self.scenario()
        ready, release = s.control / "ready", s.control / "release"
        os.mkfifo(release)
        descriptor = os.open(release, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, descriptor)
        hook = dict(point="request", action="pause", ready=str(ready), release=str(release))
        handle = s.start("sync", grant="synthetic", wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], hook=hook)
        process, _ = handle
        deadline = time.monotonic() + 8
        try:
            while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.015)
            if not ready.exists():
                rc, _, err, _ = s.finish(handle)
                self.assertEqual(rc, 0, f"sync failed before request barrier: {err}")
                self.fail("first request failed to reach the barrier")
            # The holder stays live while these two independent invocations finish.
            before = manifest(s.work)
            out, err, _ = s.call("sync", "--source", f.K, code=3, expected_calls=[])
            self.assertEqual(out, "")
            self.assertTrue(err.strip())
            self.assertEqual(manifest(s.work), before)
            status = s.status(grant="synthetic")
            self.assertEqual(status["outcome"], "INCOMPLETE")
            self.assertEqual([v["result"] for v in status["sources"]], ["RUNNING", "PENDING"])
            self.assertIsNone(source_of(status, f.K)["last_attempt"]["finished_at"])
            self.assertIsNone(source_of(status, f.O)["last_attempt"])
        finally:
            os.write(descriptor, b"x")
        rc, out, err, trace = s.finish(handle)
        self.assertEqual((rc, err, trace["hits"]), (0, "", ["request"]))
        s.requests(trace, [f.K_URL, f.O_URL])
        self.assertEqual(json.loads(out)["outcome"], "SUCCESS")
        self.assertEqual(s.counts(), (2, 3, 3))

    def test_ac62_observation_write_error_rolls_back_only_openaffiliate(self):
        s = self.scenario()
        report, trace = s.sync(grant="synthetic", wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], outcome="PARTIAL",
                               hook=dict(point="o_observation", action="error"))
        s.success(report, f.K, [f.K_ID], f.T1, trace=trace)
        s.failed(report, f.O, stage="commit", trace=trace)
        self.assertEqual(s.counts(), (1, 1, 1))
        self.assertEqual(s.status(grant="synthetic"), dict(report, mode="status"))

    def test_ac62_crash_before_commit_between_sources_and_after_final_commit(self):
        for point, state, old_o, calls, counts, final_o in [
            ("o_observation", "INCOMPLETE", "RUNNING", [f.K_URL, f.O_URL], (1, 1, 1), "FAILED"),
            ("k_committed", "INCOMPLETE", "PENDING", [f.K_URL], (1, 1, 1), "NOT_STARTED"),
            ("o_committed", "SUCCESS", "SUCCESS", [f.K_URL, f.O_URL], (2, 3, 3), "SUCCESS"),
        ]:
            with self.subTest(point=point):
                s = self.scenario()
                out, _, trace = s.call("sync", code=71, expected_calls=calls, grant="synthetic",
                                       wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], hook=dict(point=point, action="exit"))
                self.assertEqual(out, "")
                self.assertEqual(trace["hits"], [point])
                status = s.status(grant="synthetic")
                self.assertEqual((status["outcome"], source_of(status, f.K)["result"], source_of(status, f.O)["result"]),
                                 (state, "SUCCESS", old_o))
                self.assertEqual(s.counts(), counts)
                before_k = source_of(status, f.K)["last_success"]
                before_o = source_of(status, f.O)["last_success"]
                key, = [key for (key,) in rows(s.db, "SELECT key FROM schema_meta WHERE key LIKE 'sync.v1.run.%'")]
                retry, trace = s.sync(f.K, grant="synthetic", at=f.T2, wire=[f.k(f.K_A)])
                s.success(retry, f.K, [f.K_ID], f.T2, trace=trace, absent=[])
                self.assertEqual(source_of(retry, f.O)["last_success"], before_o)
                self.assertEqual(s.counts(), tuple(n + delta for n, delta in zip(counts, (1, 1, 0))))
                stored, = rows(s.db, "SELECT value FROM schema_meta WHERE key=?", (key,))
                original = json.loads(stored[0])
                words = json.dumps(original)
                self.assertIn(str(before_k["batch_id"]), words)
                self.assertIn(f'"{final_o}"', words if final_o != "SUCCESS" else json.dumps(source_of(status, f.O)))
                if final_o == "FAILED":
                    self.assertIn('"interrupted"', words)
                if final_o == "NOT_STARTED":
                    self.assertNotIn('"interrupted"', words)
                self.assertNotEqual(retry["run_id"], status["run_id"])


class Compatibility(SyncCase):
    def legacy_db(self, s, version):
        self.assertEqual(s.import_rows(f.full_row())["inserted"], 1)
        if version != 4:
            with closing(sqlite3.connect(s.db)) as conn, conn:
                legacy_layout(conn, version=2 if version in (0, 2) else 3)
                if version == 0:
                    conn.execute("DROP TABLE collection_batches")
                    conn.execute("DROP TABLE batch_observations")
                    conn.execute("DROP TABLE observation_evidence")
                    conn.execute("PRAGMA user_version=0")
        self.assertEqual(rows(s.db, "PRAGMA user_version"), [(version,)])

    def test_ac63_readonly_and_sync_upgrade_v0_v2_v3_v4_preserve_facts_and_backup(self):
        for version in (0, 2, 3, 4):
            with self.subTest(version=version):
                s = self.scenario()
                self.legacy_db(s, version)
                old_rows = rows(s.db, "SELECT * FROM observations")
                s.never(s.status())
                result, trace = s.sync(f.K, wire=[f.k(f.K_A)], at=f.T2)
                s.success(result, f.K, [f.K_ID], f.T2, trace=trace)
                upgraded_schema = s.schema()
                self.assertEqual(rows(s.db, "SELECT * FROM observations WHERE id='demo:A'"), old_rows)
                self.assertEqual([(e["plan_id"], e["observed_at"]) for e in s.events("--id", "demo:A")], [("demo:A", f.T1)])
                backups = list(s.work.glob("D.v*.backup*"))
                self.assertEqual(len(backups), int(version != 4))
                if backups:
                    self.assertEqual(rows(backups[0], "PRAGMA user_version"), [(version,)])
                    self.assertEqual(rows(backups[0], "SELECT * FROM observations"), old_rows)
                s.sync(f.K, wire=[f.k(f.K_A)], at=f.T3)
                self.assertEqual(list(s.work.glob("D.v*.backup*")), backups)
                self.assertEqual(upgraded_schema, ([(4,)], [(f.TARGET_RULE,)]))

    def test_ac71a_upgrade_does_not_report_mapping_only_commission_change(self):
        s = self.scenario()
        quote = dict(f.O_A["commission"], value=50, rate="50% then 20%")
        # Observation body written by the step-52 mapping: trusted value 50 as a single percent rate.
        s.import_rows(f.full_row(f.T1, source="openaffiliate-api", source_url=f.O_URL + "/A", version="api-v1",
                                 channel="N1", conditions="per sale", event="sale", recurring=False, verified=True,
                                 commission={"mode": "percent", "amount": 50}, raw={"commission": quote}))
        with closing(sqlite3.connect(s.db)) as conn, conn:
            conn.execute("UPDATE schema_meta SET value='5' WHERE key='revision_rule'")
        spec = s.input("rule-source.json", f.UP_RULE)
        rule, state = s.work / "rule.json", s.work / "state.json"
        s.cli("rule-save", "--name", "watch", "--revision", "1", "--input", spec, "--output", rule, offline=True)
        prefix = ("check", "--rule", rule, "--state", state, "--output")
        self.assertEqual(s.cli(*prefix, s.work / "baseline.json", offline=True, at=f.T1)["outcome"], "BASELINE")
        upgraded_schema = s.schema()
        s.sync(f.O, at=f.T2, grant="synthetic", wire=[f.o(dict(f.O_A, commission=quote))])
        self.assertEqual([event for event in s.events("--id", f.O_ID) if event["field"] == "commission"], [])
        after = s.cli(*prefix, s.work / "next.json", offline=True, at=f.T2)
        self.assertEqual([row for row in after["new_events"] if row["event"]["field"] == "commission"], [])
        self.assertEqual(after["historical_revisions"], [])
        self.assertNotEqual(after["outcome"], "MATCH")
        self.assertEqual(upgraded_schema, ([(4,)], [(f.TARGET_RULE,)]))

    def test_ac71b_upgrade_moves_historical_quote_changes_into_first_baseline(self):
        s = self.scenario()

        def quote(value):
            return dict(f.O_U, commission=dict(f.O_U["commission"], value=value, rate=f"{value}%"))

        for at, value in ((f.T1, 80), (f.T2, 70)):
            s.sync(f.O, at=at, grant="synthetic", wire=[f.o(quote(value))])
        with closing(sqlite3.connect(s.db)) as conn, conn:
            conn.execute("DELETE FROM signal_revisions WHERE content LIKE '%\"field\":\"quote\"%'")
            count = conn.execute("SELECT count(*) FROM signal_revisions").fetchone()[0]
            conn.execute("UPDATE schema_meta SET value='5' WHERE key='revision_rule'")
            conn.execute("UPDATE schema_meta SET value=? WHERE key='revision_count'", (str(count),))
        # The historical quote change is still readable before upgrading.
        self.assertIn("quote", [event["field"] for event in s.events("--id", f.U_ID)])
        spec = s.input("quote-rule.json", {"collection": {"kind": "database"},
                                            "rules": {"event_types": ["field_changed"], "fields": ["quote"]}})
        rule, state = s.work / "saved-quote-rule.json", s.work / "quote-state.json"
        s.cli("rule-save", "--name", "quotes", "--revision", "1", "--input", spec, "--output", rule, offline=True)
        prefix = ("check", "--rule", rule, "--state", state, "--output")
        first = s.cli(*prefix, s.work / "first.json", offline=True, at=f.T2)
        self.assertEqual(first["outcome"], "BASELINE")
        quote_rows = [row for row in first["baseline"] if row["event"]["field"] == "quote"]
        self.assertEqual(len(quote_rows), 1)
        self.assertTrue(quote_rows[0]["historical"])
        upgraded_schema = s.schema()
        s.sync(f.O, at=f.T3, grant="synthetic", wire=[f.o(quote(70))])
        second = s.cli(*prefix, s.work / "second.json", offline=True, at=f.T3)
        self.assertEqual((second["outcome"], second["new_events"], second["historical_revisions"]),
                         ("EMPTY_WINDOW", [], []))
        self.assertEqual(upgraded_schema, ([(4,)], [(f.TARGET_RULE,)]))

    def test_ac63_backup_and_migration_failure_refuse_before_first_request(self):
        for point in ("backup", "migrate"):
            with self.subTest(point=point):
                s = self.scenario()
                self.legacy_db(s, 3)
                before = s.db.read_bytes()
                out, err, trace = s.call("sync", "--source", f.K, code=3, expected_calls=[], hook=dict(point=point, action="error"))
                self.assertEqual(out, "")
                self.assertTrue(err.strip())
                self.assertEqual(trace["hits"], [point])
                self.assertEqual(s.db.read_bytes(), before)
                self.assertEqual([r["id"] for r in s.cli("search", offline=True)["rows"]], ["demo:A"])
                s.never(s.status())

    def test_ac63_corrupt_and_dangling_state_neither_repair_nor_fetch(self):
        for variant in ("bad-json", "dangling-batch"):
            with self.subTest(variant=variant):
                s = self.scenario()
                report, _ = s.sync(f.K, wire=[f.k(f.K_A)])
                attempt = source_of(report, f.K)["last_success"]
                (key, value), = rows(s.db, "SELECT key,value FROM schema_meta WHERE key LIKE 'sync.v1.run.%'")
                if variant == "bad-json":
                    altered = "{ invalid synthetic JSON"
                else:
                    self.assertIn(str(attempt["batch_id"]), value)
                    altered = value.replace(str(attempt["batch_id"]), "synthetic-missing-batch")
                with closing(sqlite3.connect(s.db)) as conn, conn:
                    conn.execute("UPDATE schema_meta SET value=? WHERE key=?", (altered, key))
                self.assertIsNone(s.status(code=3))
                before = s.facts()
                knobs = rows(s.db, "SELECT * FROM schema_meta ORDER BY key")
                out, err, _ = s.call("sync", "--source", f.K, code=3, expected_calls=[])
                self.assertEqual(out, "")
                self.assertTrue(err.strip())
                self.assertEqual(s.facts(), before)
                self.assertEqual(rows(s.db, "SELECT * FROM schema_meta ORDER BY key"), knobs)

    def test_ac63_sync_preserves_saved_check_state_and_recovers_exact_pending_report(self):
        s = self.scenario()
        s.import_rows(f.full_row())
        spec = s.input("rule-source.json", f.UP_RULE)
        rule, state = s.work / "rule.json", s.work / "state.json"
        s.cli("rule-save", "--name", "watch", "--revision", "1", "--input", spec, "--output", rule, offline=True)
        prefix = ("check", "--rule", rule, "--state", state, "--output")
        self.assertEqual(s.cli(*prefix, s.work / "baseline.json", offline=True)["outcome"], "BASELINE")
        s.import_rows(f.full_row(f.T2, commission={"mode": "percent", "amount": 50}))
        missing = s.work / "out" / "pending-result.json"
        self.assertEqual(s.cli(*prefix, missing, code=3, at=f.T2, offline=True)["outcome"], "FAILED")
        pending = s.work / "state.json.pending"
        watched = [path.read_bytes() for path in (rule, state, pending)]
        expected = json.loads(watched[2])["report"]
        self.assertEqual((expected["outcome"], len(expected["new_events"])), ("MATCH", 1))
        s.never(s.status(at=f.T2))
        s.sync(f.K, wire=[f.k(f.K_A)], at=f.T3)
        self.assertEqual([path.read_bytes() for path in (rule, state, pending)], watched)
        missing.parent.mkdir()
        self.assertEqual(s.cli(*prefix, missing, at=f.T3, offline=True), expected)
        self.assertFalse(pending.exists())

    def test_ac62_transaction_barriers_on_real_sqlite_writes(self):
        # Prove both injection points surround the actual commit before sync exists.
        for point, committed in (("o_observation", False), ("o_committed", True)):
            with self.subTest(point=point):
                s = self.scenario()
                s.import_rows(f.full_row())
                payload, metadata = self.standard_batch(s)
                out, _, trace = s.call("import", payload, "--batch", metadata, code=71,
                                       offline=True, expected_calls=[], hook=dict(point=point, action="exit"))
                self.assertEqual((out, trace["hits"]), ("", [point]))
                self.assertEqual(s.counts(), (1, 3, 3) if committed else (0, 1, 1))

    def standard_batch(self, s):
        records = [
            f.full_row(source="openaffiliate-api", slug=slug, merchant=name, version="api-v1",
                       observation_kind="list", program_status="ACTIVE",
                       status_evidence={"quote": "active", "url": f.O_URL + "/" + slug,
                                        "observed_at": f.T1, "version": "api-v1"})
            for slug, name in [("A", "Pine"), ("U", "Elm")]
        ]
        batch = dict(batch_id="batch-1", attempt_id="attempt-1", source="openaffiliate-api",
                     source_version="api-v1", scope={"kind": "directory"}, scope_revision=1,
                     started_at=f.T1, completed_at=f.T1, outcome="SUCCESS",
                     list_coverage={"complete": True, "ids": ["A", "U"]},
                     detail_coverage={"complete": True, "ids": []},
                     field_coverage={"list": list(f.O_FIELDS), "detail": []})
        return s.input("standard.json", records), s.input("standard-batch.json", batch)

    def test_ac64_exact_batch_replay_on_standard_import(self):
        s = self.scenario()
        payload, metadata = self.standard_batch(s)
        self.assertEqual(s.cli("import", payload, "--batch", metadata, offline=True)["inserted"], 2)
        self.assertEqual(s.counts(), (1, 2, 2))
        self.assert_replay(s, json.loads(metadata.read_text()))

    def test_ac64_historical_and_live_identities_replay_and_same_value_refresh(self):
        s = self.scenario()
        s.import_rows(f.full_row(source="openaffiliate"))
        result, trace = s.sync(grant="synthetic", wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)])
        _, batch = s.success(result, f.O, [f.O_ID, f.U_ID], f.T1, trace=trace)
        self.assertEqual(rows(s.db, "SELECT id FROM plans ORDER BY id"), [(v,) for v in [f.K_ID, f.O_ID, f.U_ID, f.OLD_ID]])
        self.assert_replay(s, batch)
        second, trace = s.sync(f.O, at=f.T2, grant="synthetic", wire=[f.o(f.O_A, f.O_U)])
        s.success(second, f.O, [f.O_ID, f.U_ID], f.T2, trace=trace, absent=[])
        self.assertTrue(all(event["type"] == "first_observed" for event in s.events()))
        self.assertEqual(s.counts(), (3, 6, 4))

    def assert_replay(self, s, batch):
        before = s.facts()
        by_time = s.cli("history", offline=True)["rows"]
        replay_rows = [dict(version["observation"], observation_kind="list", program_status=version["program_status"],
                            status_evidence=version["status_evidence"])
                       for point in by_time if point["id"] in [f.O_ID, f.U_ID] for version in point["versions"]]
        payload = s.input("same-rows.json", replay_rows)
        metadata = s.input("same-batch.json", batch)
        self.assertEqual(s.cli("import", payload, "--batch", metadata, offline=True),
                         {"input": 2, "inserted": 0, "duplicates": 2, "conflicts": 0})
        self.assertEqual(s.facts(), before)

    def test_ac64_identity_conflicts_quarantine_only_bad_records(self):
        for channel, response, rejected, good in [
            (f.O, f.o(f.open_fee(50), dict(f.O_U, name="Different Elm")), f.U_ID, f.O_ID),
            (f.O, f.o(f.open_fee(50), dict(f.O_U, network="Other")), f.U_ID, f.O_ID),
            (f.K, f.k(dict(f.K_A, url="https://klibon.com/programs/other"),
                      dict(f.K_A, slug="B", name="New", url="https://klibon.com/programs/B")), f.K_ID, "klibon:B")]:
            with self.subTest(source=channel, rejected=rejected):
                s = self.scenario()
                first, _ = s.sync(grant="synthetic", wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)])
                old = s.latest(rejected)
                baseline = source_of(first, channel)["last_success"]
                report, trace = s.sync(channel, grant="synthetic", wire=[response], at=f.T2, outcome="PARTIAL")
                source = source_of(report, channel)
                attempt = source["last_attempt"]
                self.assertEqual(source["result"], "PARTIAL")
                self.assertEqual(source["last_success"], baseline)
                self.assertEqual((attempt["received"], attempt["inserted"], attempt["rejected_count"],
                                  attempt["list_complete"], attempt["absent_ids"]), (2, 1, 1, False, None))
                self.assertEqual([x["id"] for x in attempt["rejected"]], [rejected])
                self.assertEqual(s.latest(rejected), old)
                self.assertEqual(s.latest(good)["observation"]["observed_at"], f.T2)
                self.assertEqual(rows(s.db, "SELECT id FROM batch_observations WHERE batch_id=?", (attempt["batch_id"],)), [(good,)])
                self.assertEqual(s.status(at=f.T2, grant="synthetic"), dict(report, mode="status"))

    def test_all_conflicts_keep_history_and_record_quarantine(self):
        s = self.scenario()
        first, _ = s.sync(f.O, wire=[f.o(f.O_A, f.O_U)])
        old = s.facts()
        report, _ = s.sync(f.O, at=f.T2, wire=[f.o(dict(f.O_A, network="Other"),
                                                   dict(f.O_U, network="Other"))], outcome="FAILED")
        source = source_of(report, f.O)
        attempt = source["last_attempt"]
        self.assertEqual(source["result"], "FAILED")
        self.assertEqual(source["last_success"], source_of(first, f.O)["last_success"])
        self.assertEqual((attempt["inserted"], attempt["rejected_count"], attempt["absent_ids"]), (0, 2, None))
        self.assertEqual(s.facts()["observations"], old["observations"])
        self.assertEqual(s.facts()["signal_revisions"], old["signal_revisions"])
        self.assertEqual(s.status(at=f.T2), dict(report, mode="status"))

    def test_partial_does_not_advance_complete_absence_baseline(self):
        s = self.scenario()
        first, _ = s.sync(f.O, wire=[f.o(f.O_A, f.O_U)])
        second, _ = s.sync(f.O, at=f.T2, wire=[f.o(f.open_fee(50), dict(f.O_U, network="Other"))], outcome="PARTIAL")
        self.assertEqual(source_of(second, f.O)["last_attempt"]["absent_ids"], None)
        third, trace = s.sync(f.O, at=f.T3, wire=[f.o(f.open_fee(50), f.O_U)])
        s.success(third, f.O, [f.O_ID, f.U_ID], f.T3, absent=[], trace=trace)
        self.assertEqual([row["event"] for row in s.cli("events", offline=True)["rows"] if row["event"]["type"] == "closed"], [])

    def test_two_channel_conflicts_keep_other_rows_and_report_full_evidence(self):
        s = self.scenario()
        v = dict(f.O_U, slug="V", name="Other", url="https://example.org/V")
        first, _ = s.sync(f.O, wire=[f.o(f.O_A, f.O_U, v)])
        good = dict(f.O_A, slug="W", name="New", url="https://example.org/W")
        report, _ = s.sync(f.O, at=f.T2, wire=[f.o(f.open_fee(50), dict(f.O_U, network="Other"),
                            dict(v, network="Direct"), good)], outcome="PARTIAL")
        a = source_of(report, f.O)["last_attempt"]
        self.assertEqual((a["total"], a["inserted"], a["rejected_count"]), (4, 2, 2))
        self.assertEqual([(x["id"], x["old"], x["new"]) for x in a["rejected"]],
                         [(f.U_ID, {"channel": "n1"}, {"channel": "other"}),
                          ("openaffiliate-api:V", {"channel": "n1"}, {"channel": "direct"})])
        self.assertEqual(a["absent_ids"], None)
        batch, = rows(s.db, "SELECT body FROM collection_batches WHERE batch_id=?", (a["batch_id"],))
        data = json.loads(batch[0]); self.assertFalse(data["list_coverage"]["complete"])
        self.assertEqual(data["list_coverage"]["ids"], ["A", "W"])
        from affiliate_radar.browse import coverage_changes
        batches = [json.loads(x[0]) for x in rows(s.db, "SELECT body FROM collection_batches")]
        self.assertEqual(coverage_changes(batches), [])
        self.assertEqual(s.status(at=f.T2), dict(report, mode="status"))

    def test_partial_write_error_rolls_back_valid_rows_and_quarantine(self):
        s = self.scenario()
        first, _ = s.sync(f.O, wire=[f.o(f.O_A, f.O_U)])
        initial = s.facts()
        failed, _ = s.sync(f.O, at=f.T2, wire=[f.o(f.open_fee(50), dict(f.O_U, network="Other"))],
                           outcome="FAILED", hook=dict(point="o_observation", action="error"))
        s.failed(failed, f.O, stage="commit", last_success=source_of(first, f.O)["last_success"])
        self.assertEqual(s.facts(), initial)

    def test_partial_source_plus_successful_source_reports_partial(self):
        s = self.scenario()
        first, _ = s.sync(grant="synthetic", wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)])
        report, _ = s.sync(grant="synthetic", at=f.T2, wire=[f.k(f.K_A),
                            f.o(f.open_fee(50), dict(f.O_U, network="Other"))], outcome="PARTIAL")
        self.assertEqual(source_of(report, f.K)["result"], "SUCCESS")
        self.assertEqual(source_of(report, f.O)["result"], "PARTIAL")
        self.assertEqual(s.status(at=f.T2, grant="synthetic"), dict(report, mode="status"))
