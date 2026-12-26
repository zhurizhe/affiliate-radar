"""Regression cases for multi-instant batches, repair and bounded timeline reads."""
from contextlib import closing
import sqlite3
from unittest.mock import patch

from affiliate_radar import checks, events, signals, store
from affiliate_radar.model import Invalid, normalize
from tests import schema4_cases as c
from tests.test_checks import commission_up
from tests.test_schema4 import Cases, ISSUE, frozen, values


class Attribution(Cases):
    def test_scope_is_not_proof_of_a_detail_at_every_instant(self):
        for extra, expected in ((False, ["20"]), (True, ["10", "10"])):
            db = self.work / f"direct-{extra}.db"
            for rows, meta in c.spanning_batch(extra):
                self.save(db, rows, meta)
            self.assertEqual([r[2] for r in self.export(db)[1]], expected)
        for mode in ("read", "upgrade", "auto"):
            with self.subTest(mode=mode):
                db = frozen(self.work / f"{mode}.db", "span")
                original = db.read_bytes()
                if mode == "upgrade":
                    self.upgrade(db)
                elif mode == "auto":
                    self.save(db, [c.FIRST])
                point = self.point(db)
                self.assertIn(ISSUE, point["attribution_issues"])
                self.assertEqual(self.result(db), [])
                self.assertEqual(self.export(db)[1], [])
                self.assertEqual([(v["observation_kind"], b["batch_id"]) for v in point["versions"]
                                  for b in v["batches"] if v["observation_kind"] == "detail"], [("detail", "Y")])
                if mode == "read":
                    self.assertEqual(db.read_bytes(), original)
                else:
                    # Replaying only positive list evidence cannot exclude an extra detail.
                    self.save(db, *c.spanning_batch(False)[-1])
                    self.assertIn(ISSUE, self.point(db)["attribution_issues"])
                    self.assertEqual(self.result(db), [])
                    self.save(db, *c.spanning_batch(True)[-1])
                    self.assertEqual([r[2] for r in self.export(db)[1]], ["10", "10"])

    def test_pre_fix_v4_rechecks_recovered_kind_but_keeps_direct_occurrences(self):
        db = frozen(self.work / "previous.db", "span")
        self.upgrade(db)
        self.save(db, [dict(c.RATE, observation_kind="list")], c.batch("Z", list=["category"]))
        with closing(sqlite3.connect(db)) as conn, conn:
            # State persisted by rule 4. Only the inferred X detail is wrong.
            conn.execute("DELETE FROM attribution_reviews WHERE batch_id='X' AND observed_at=?", (c.N2,))
            conn.execute("""INSERT OR IGNORE INTO observation_occurrences
                SELECT id, observed_at, body, evidence, 'X', kind, '["commission","event","recurring"]', 'recovered'
                FROM observation_occurrences WHERE batch_id='Y'""")
            conn.execute("DELETE FROM schema_meta WHERE key NOT IN ('revision_rule','legacy_attribution')")
            conn.execute("UPDATE schema_meta SET value='4' WHERE key='revision_rule'")
        before = db.read_bytes()
        self.assertIn(ISSUE, self.point(db)["attribution_issues"])
        self.assertEqual(db.read_bytes(), before)
        backup = self.work / "v4.bak"
        self.assertTrue(store.upgrade(db, backup)["upgraded"])
        self.assertEqual(self.result(db), [])
        self.assertIn(ISSUE, self.point(db)["attribution_issues"])
        self.assertEqual(values(db, "SELECT origin,kind FROM observation_occurrences WHERE batch_id='Z'"),
                         [("direct", "list")])
        self.assertEqual(values(backup, "SELECT value FROM schema_meta WHERE key='revision_rule'"), [("4",)])
        self.assertFalse(store.upgrade(db, backup)["upgraded"])

    def test_common_unknown_conflicts_with_confirmed_amount(self):
        for mode in ("explicit", "auto"):
            with self.subTest(mode=mode):
                db = frozen(self.work / f"{mode}.db", "merchant")
                if mode == "explicit":
                    self.upgrade(db)
                self.save(db, [dict(c.RATE, observation_kind="detail")],
                          c.batch("Z", detail=["commission", "event", "recurring"]))
                self.assertIn("commission", self.point(db)["conflicts"])
                self.assertEqual(self.result(db), [("INCOMPARABLE", None, "commission_conflict")])
                self.assertEqual(self.export(db)[1], [])
                rule = db.with_suffix(".rule")
                checks.save_rule(rule, "test", 1, {"rules": commission_up()})
                report = checks.check(db, rule, db.with_suffix(".state"), db.with_suffix(".out"))
                self.assertEqual([r["status"] for r in report["baseline"] if r["event"]["field"] == "commission"],
                                 ["INCOMPARABLE"])
                previous = self.log(db)
                self.save(db, *c.merchant(True)[1])
                self.assertEqual(self.result(db), [("INCOMPARABLE", None, "commission_conflict")])
                self.assertEqual([r for r in self.log(db)["rows"] if r["event"]["field"] == "commission"],
                                 [r for r in previous["rows"] if r["event"]["field"] == "commission"])

    def test_other_batch_cannot_expand_frozen_or_direct_versions(self):
        for mode in ("frozen", "direct"):
            with self.subTest(mode=mode):
                db = self.work / f"{mode}.db"
                original, batch = c.merchant(True)[1]
                if mode == "frozen":
                    self.upgrade(frozen(db, "merchant"))
                else:
                    self.save(db, original, batch)
                active = dict(c.ACTIVE, observation_kind="list")
                self.save(db, [active], c.batch("C", list=["program_status"]))
                before, log = self.point(db), self.log(db)
                self.save(db, [*original, active], batch, code=2)
                self.assertEqual((self.point(db), self.log(db)), (before, log))
                self.save(db, original, batch)
                self.assertEqual([(v["program_status"]["value"], b["batch_id"]) for v in self.point(db)["versions"]
                                  for b in v["batches"] if b["batch_id"] == "B"], [("CLOSED", "B")])

    def test_previous_rule_discards_already_misassigned_replay_only(self):
        for mode in ("direct", "frozen", "recovered"):
            with self.subTest(mode=mode):
                db = self.work / f"{mode}.db"
                if mode == "frozen":
                    self.upgrade(frozen(db, "merchant"))
                else:
                    self.save(db, *c.merchant(True)[1])
                self.save(db, [dict(c.ACTIVE, observation_kind="list")],
                          c.batch("C", list=["program_status"]))
                with closing(sqlite3.connect(db)) as conn, conn:
                    # Reproduce the additional relation accepted by the rule-4 writer.
                    if mode == "recovered":
                        conn.execute("UPDATE observation_occurrences SET origin='recovered' WHERE batch_id='B'")
                    conn.execute("""INSERT INTO observation_occurrences
                        SELECT id, observed_at, body, evidence, 'B', kind,
                        '["category","commission","merchant","program_status"]', 'replayed'
                        FROM observation_occurrences WHERE batch_id='C'""")
                    conn.execute("DELETE FROM schema_meta WHERE key NOT IN ('revision_rule','legacy_attribution')")
                    conn.execute("UPDATE schema_meta SET value='4' WHERE key='revision_rule'")
                for phase in ("read", "auto"):
                    if phase == "auto":
                        self.save(db, [c.FIRST])
                    active, = [v for v in self.point(db)["versions"] if v["program_status"].get("value") == "ACTIVE"]
                    self.assertEqual([(o["batch_id"], o["origin"]) for o in active["occurrences"]],
                                     [("C", "direct")])
                self.save(db, *c.merchant(True)[1])
                self.assertEqual(values(db, "SELECT count(*) FROM observation_occurrences WHERE batch_id='B'"), [(1,)])


class IntegrityAndReads(Cases):
    def test_lost_superseded_revision_is_not_recoverable_from_current_facts(self):
        db = self.work / "lost-history.db"
        self.save(db, [c.FIRST, c.LATER])
        self.save(db, [c.RATE])
        with closing(sqlite3.connect(db)) as conn, conn:
            deleted = conn.execute("""DELETE FROM signal_revisions
                WHERE event_time LIKE '2026-01-12%' AND revision=1""")
            self.assertEqual(deleted.rowcount, 1)
        before = db.read_bytes()
        with self.assertRaises(Invalid):
            store.upgrade(db, self.work / "before.bak")
        with self.assertRaises(Invalid):
            store.save(db, [normalize(dict(c.FIRST, source_id="B"))])
        self.assertEqual(db.read_bytes(), before)

    def test_partial_revision_loss_is_backed_up_and_repaired_once(self):
        for mode in ("explicit", "auto", "check"):
            with self.subTest(mode=mode):
                db = self.work / f"{mode}.db"
                self.save(db, [c.FIRST, c.RATE])
                previous = self.log(db)
                with closing(sqlite3.connect(db)) as conn, conn:
                    conn.execute("DELETE FROM signal_revisions WHERE event_time=?", (c.N2,))
                damaged = self.log(db)
                self.assertEqual(len(damaged["rows"]), 1)
                backup = db.with_suffix(".bak")
                if mode == "explicit":
                    self.assertTrue(self.upgrade(db)["upgraded"])
                elif mode == "auto":
                    self.save(db, [dict(c.FIRST, source_id="B")])
                    backup = db.with_name(db.name + ".v4.backup")
                else:
                    rule = db.with_suffix(".rule")
                    checks.save_rule(rule, "test", 1, {"rules": commission_up()})
                    report = checks.check(db, rule, db.with_suffix(".state"), db.with_suffix(".out"))
                    self.assertEqual([r["event"]["delta"] for r in report["baseline"] if r["status"] == "MATCH"],
                                     ["10"])
                    backup, = self.work.glob(db.name + ".check-backup-*")
                self.assertTrue(backup.is_file())
                self.assertEqual(self.log(backup), damaged)
                restored = self.log(db)
                self.assertEqual(restored["rows"][0], damaged["rows"][0])
                item, = [r for r in restored["rows"] if r["event"]["field"] == "commission"]
                self.assertEqual(item["event"]["delta"], "10")
                self.assertTrue(item["historical"])
                self.assertGreater(item["seq"], previous["last_seq"])
                self.assertFalse(store.upgrade(db, self.work / "unused.bak")["upgraded"])
                self.assertEqual(self.log(db), restored)

    def test_missing_occurrence_blocks_upgrade_and_writes_without_retraction(self):
        for named in (False, True):
            with self.subTest(named=named):
                db = self.work / f"missing-{named}.db"
                self.save(db, [c.FIRST, c.RATE], c.batch("B") if named else None)
                with closing(sqlite3.connect(db)) as conn, conn:
                    conn.execute("DELETE FROM observation_occurrences WHERE observed_at=?", (c.N2,))
                before = db.read_bytes()
                with self.assertRaises(Invalid):
                    store.upgrade(db, self.work / "unused.bak")
                with self.assertRaises(Invalid):
                    store.save(db, [normalize(c.FIRST)])
                with self.assertRaises(Invalid):
                    events.query(db)
                self.assertEqual(db.read_bytes(), before)

    def test_bulk_import_and_effective_queries_do_not_scan_per_plan(self):
        db = self.work / "many.db"
        records = [normalize(dict(c.FIRST, source_id=f"A{i}")) for i in range(25)]
        # Count actual reads of stored observations instead of timing CI hosts.
        connect = sqlite3.connect
        def traced(*args, **kwargs):
            conn = connect(*args, **kwargs)
            conn.set_trace_callback(queries.append)
            return conn
        with patch.object(sqlite3, "connect", side_effect=traced):
            for command in ("import", "events", "signals"):
                queries = []
                if command == "import":
                    self.assertEqual(store.save(db, records)["inserted"], len(records))
                else:
                    result = events.query(db) if command == "events" else signals.query(db, {})
                    self.assertEqual({r["event"]["plan_id"] for r in result["rows"]},
                                     {f"demo:A{i}" for i in range(25)})
                with self.subTest(command=command):
                    reads = [q for q in queries if " from observations" in " ".join(q.lower().split())
                             and "max(observed_at)" not in q.lower()]
                    self.assertLessEqual(len(reads), 3, f"{command}: {len(reads)} observation scans")
        with patch.object(store, "decode", wraps=store.decode) as decoder:
            row, = store.timeline(db, ids=["demo:A2"])["rows"]
            self.assertEqual(row["id"], "demo:A2")
            self.assertLess(sum('"merchant":' in str(call.args[0]) for call in decoder.call_args_list), 3)
