"""Cross-version monitoring and read consistency, with synthetic SQLite databases only."""
from contextlib import closing, contextmanager
import csv
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch

from affiliate_radar import checks, events, signals, store, tables
from affiliate_radar.model import normalize
from tests.fixtures import write
from tests.monitoring_cases import T1, T2, T3, T4, row
from tests.test_checks import commission_up, file_spec
from tests.test_cli import CLI
from tests.test_monitoring_regressions import closed_evidence, coverage_batch, listing_batch

LEGACY = Path(__file__).parent / "data" / "monitoring" / "legacy-listing-v3.sql"
N1, N2, N3 = (t.replace("Z", ".000000Z") for t in (T1, T2, T3))
EMPTY = row(T2, commission=None)
LISTING = dict(EMPTY, observation_kind="list")
ENDS = [row(T1, 20), row(T3, 30)]


def full_batch(name):
    return dict(batch_id=name, source="demo", scope={"catalog": "all"}, scope_revision=1,
                started_at=T2, completed_at=T2, outcome="SUCCESS")


def declaration(status, quote):
    return dict(EMPTY, program_status=status, status_evidence=dict(closed_evidence(status), quote=quote))


def save(db, records, batch=None):
    return store.save(db, [normalize(r) for r in records], batch=batch)


def old_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def legacy_db(path, *, batch=None, closed=False, schema2=False, amount=None):
    """Start from the frozen old writer, before any new migration or read logic runs."""
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(LEGACY.read_text(encoding="utf-8"))
        if amount is not None:
            # Simulate a stale intersection result. Only the list value changes, so
            # the old A-only +10 at T3 still describes the pre-recovery conclusion.
            body = json.loads(db.execute("SELECT body FROM observations WHERE observed_at=?", (N2,)).fetchone()[0])
            body["commission"] = {"state": "OBSERVED", "value": {"mode": "percent", "amount": amount}}
            for table in ("observations", "observation_evidence", "batch_observations"):
                db.execute(f"UPDATE {table} SET body=? WHERE observed_at=?", (old_json(body), N2))
        if batch:
            name = batch["batch_id"]
            db.execute("INSERT INTO collection_batches VALUES (?,?)",
                       (name, old_json(dict(batch, started_at=N2, completed_at=N2))))
            db.execute("""INSERT INTO batch_observations
                          SELECT ?, id, observed_at, body FROM batch_observations WHERE batch_id='A'""", (name,))
        if closed:
            evidence = dict(observation_kind="list", program_status={"state": "OBSERVED", "value": "CLOSED"},
                            status_evidence=dict(closed_evidence(), observed_at=N2))
            db.execute("""INSERT INTO observation_evidence
                          SELECT id, observed_at, body, ? FROM observations WHERE observed_at=?""",
                       (old_json(evidence), N2))
        if schema2:
            db.execute("DROP TABLE signal_revisions")
            db.execute("PRAGMA user_version=2")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("inconsistent legacy fixture")
    return path


def commission_segments(db):
    result = signals.query(db, commission_up(), status="all")
    return [(r["event"]["before"]["observed_at"], r["event"]["observed_at"], r["event"]["delta"], r["status"])
            for r in result["rows"] if r["event"]["field"] == "commission"]


UNKNOWN_SEGMENTS = [(N1, N2, None, "INCOMPARABLE"), (N2, N3, None, "INCOMPARABLE")]


class EvidenceBoundaries(CLI):
    def exported(self, db, *args):
        output = db.with_suffix(".csv")
        summary = self.call("--db", db, "export-signals", *args, "--output", output)
        with output.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(summary["written"], len(rows))
        return rows

    def assert_complete_and_list(self, db):
        versions = store.timeline(db, start=T2, end=T3)["rows"][0]["versions"]
        self.assertEqual(sorted((b["batch_id"], "commission" in v["field_coverage"])
                                for v in versions for b in v["batches"]), [("A", False), ("full", True)])

    def test_ac31c_full_batch_survives_legacy_read_and_migration(self):
        for mode in ("read", "auto", "explicit"):
            with self.subTest(mode=mode):
                db = legacy_db(self.work / (mode + ".db"), batch=full_batch("full"))
                original = db.read_bytes()
                if mode == "auto":
                    save(db, [ENDS[1]])
                if mode == "explicit":
                    store.upgrade(db, self.work / "before.db")
                segments = commission_segments(db)
                csv_rows = self.exported(db, "--field", "commission", "--direction", "up",
                                         "--minimum", "10", "--unit", "percentage_point")
                with self.subTest(check="signals and CSV"):
                    self.assertEqual((segments, [r["delta"] for r in csv_rows]), (UNKNOWN_SEGMENTS, []))
                with self.subTest(check="coverage"):
                    self.assert_complete_and_list(db)
                if mode == "read":
                    self.assertEqual(db.read_bytes(), original)
                else:
                    log = events.query(db, revisions=True)
                    self.assertEqual(save(db, [EMPTY], full_batch("full"))["inserted"], 0)
                    replay = events.query(db, revisions=True)
                    self.assertEqual(replay["last_seq"], log["last_seq"])
                    self.assertEqual(replay, log)

    def test_ac31c_new_orders_and_uncovered_legacy_control(self):
        facts = [(EMPTY, full_batch("full")), (LISTING, listing_batch("A"))]
        for i, order in enumerate((facts, facts[::-1])):
            db = self.work / f"new-{i}.db"
            save(db, ENDS)
            for record, batch in order:
                save(db, [record], batch)
            self.assert_complete_and_list(db)
            self.assertEqual(commission_segments(db), UNKNOWN_SEGMENTS)
        db = legacy_db(self.work / "list-only.db")
        self.assertEqual(commission_segments(db), [(N1, N3, "10", "MATCH")])
        store.upgrade(db, self.work / "list-only.bak")
        self.assertEqual(commission_segments(db), [(N1, N3, "10", "MATCH")])

    def test_ac29b_same_instant_confirmed_close_and_real_conflict(self):
        quote = "Notice C confirms that the program is closed."
        record = dict(declaration("CLOSED", quote), observation_kind="list")
        batch = coverage_batch("C", ["category", "tags", "commission", "program_status"])
        rule = {"event_types": ["closed"]}
        for mode in ("new", "auto", "explicit"):
            with self.subTest(mode=mode):
                db = self.work / (mode + ".db")
                if mode == "new":
                    save(db, ENDS)
                    save(db, [LISTING], listing_batch("A"))
                    save(db, [dict(LISTING, program_status="CLOSED", status_evidence=closed_evidence())],
                         listing_batch("B"))
                else:
                    legacy_db(db, batch=listing_batch("B"), closed=True)
                    self.assertEqual(signals.query(db, rule)["rows"], [])
                    self.assertEqual(commission_segments(db), UNKNOWN_SEGMENTS)
                    if mode == "explicit":
                        store.upgrade(db, self.work / "ambiguous.bak")
                save(db, [record], batch)
                point, = store.timeline(db, start=T2, end=T3)["rows"]
                self.assertEqual([b["batch_id"] for v in point["versions"]
                                  if (v["status_evidence"] or {}).get("quote") == quote for b in v["batches"]], ["C"])
                matches = signals.query(db, rule)["rows"]
                csv_rows = self.exported(db, "--event", "closed")
                self.assertEqual(commission_segments(db), UNKNOWN_SEGMENTS)
                log = events.query(db, revisions=True)
                self.assertEqual(save(db, [record], batch)["inserted"], 0)
                self.assertEqual(events.query(db, revisions=True), log)
                with self.subTest(check="confirmed C"):
                    expected = [("demo:A", N2)]
                    self.assertEqual(([(r["event"]["plan_id"], r["event"]["observed_at"]) for r in matches],
                                      [(r["plan_id"], r["observed_at"]) for r in csv_rows]), (expected, expected))
                    evidence = matches[0]["event"]["after"]["evidence"]
                    self.assertIn(quote, [(x.get("status_evidence") or {}).get("quote") for x in evidence])
                    self.assertNotIn("program_status", point["conflicts"])
                save(db, [declaration("ACTIVE", "The program is active.")], full_batch("D"))
                self.assertIn("program_status", store.timeline(db, start=T2, end=T3)["rows"][0]["conflicts"])
                self.assertEqual(signals.query(db, rule)["rows"], [])

    def test_ac29c_plain_status_versions_keep_their_own_batches(self):
        facts = [(declaration("ACTIVE", "Program active."), full_batch("D")),
                 (declaration("CLOSED", "Program closed."), full_batch("E"))]
        for i, order in enumerate((facts, facts[::-1])):
            with self.subTest(order=i):
                db = self.work / f"versions-{i}.db"
                for record, batch in order + order:
                    save(db, [record], batch)
                point, = self.call("--db", db, "history")["rows"]
                self.assertIn("program_status", point["conflicts"])
                self.assertEqual(signals.query(db, {"event_types": ["closed"]})["rows"], [])
                self.assertEqual(sorted((v["program_status"]["value"], [b["batch_id"] for b in v["batches"]])
                                        for v in point["versions"]), [("ACTIVE", ["D"]), ("CLOSED", ["E"])])


class MigrationBoundaries(CLI):
    def test_ac29d_schema_two_saves_ownership_on_first_upgrade(self):
        for mode in ("auto", "explicit"):
            with self.subTest(mode=mode):
                db = legacy_db(self.work / (mode + ".db"), schema2=True)
                if mode == "auto":
                    save(db, [ENDS[1]])
                    backup = self.work / "auto.db.v2.backup"
                else:
                    backup = self.work / "explicit.bak"
                    self.assertTrue(store.upgrade(db, backup)["upgraded"])
                self.assertTrue(backup.is_file())
                with closing(sqlite3.connect(backup)) as old:
                    self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 2)
                    self.assertEqual(old.execute("SELECT count(*) FROM observations").fetchone()[0], 3)
                with self.subTest(check="first commit"), closing(sqlite3.connect(db)) as conn:
                    self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 4)
                    links = conn.execute("""SELECT batch_id,id,observed_at,evidence
                        FROM observation_occurrences WHERE batch_id IS NOT NULL""").fetchall()
                    self.assertEqual(links, [("A", "demo:A", N2, '{"observation_kind":"list"}')])
                log = events.query(db, revisions=True)
                again = self.work / (mode + "-again.bak")
                second = store.upgrade(db, again)
                self.assertEqual(events.query(db, revisions=True), log)
                self.assertEqual((second["upgraded"], again.exists()), (False, False))

    def test_ac30b_retraction_cites_recovered_observation_not_just_import(self):
        for mode in ("explicit", "auto"):
            with self.subTest(mode=mode):
                batch = coverage_batch("B", ["commission", "event", "recurring", "duration"])
                db = legacy_db(self.work / (mode + ".db"), batch=batch, amount=30)
                old, = [r for r in events.query(db, revisions=True)["rows"] if r["event"]["field"] == "commission"]
                self.assertEqual((old["event"]["observed_at"], old["event"]["delta"]), (N3, "10"))
                if mode == "explicit":
                    store.upgrade(db, self.work / "before.db")
                save(db, [row(T4, 30)])
                self.assertEqual(commission_segments(db), [(N1, N2, "10", "MATCH")])
                log = events.query(db, revisions=True)
                save(db, [row(T4, 30)])
                self.assertEqual(events.query(db, revisions=True), log)
                prior = [r for r in log["rows"] if r["event_id"] == old["event_id"]]
                self.assertEqual([(r["revision"], r["status"]) for r in prior], [(1, "superseded"), (2, "retracted")])
                self.assertEqual(prior[0]["event"], old["event"])
                evidence = prior[1]["event"]["retraction"]["evidence"]
                self.assertIn((N2, row(T2)["source_url"]), [(e["observed_at"], e["source_url"]) for e in evidence])


class ReadSnapshots(CLI):
    """AC-39b. Trigger a real CLI commit between reads. Never mock query results."""

    def setUp(self):
        super().setUp()
        self.db = self.work / "wal.db"
        save(self.db, [row(T1, 20)])
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")

    @contextmanager
    def commit_after_read(self, table, rows, batch=None):
        path = self.work / "input.json"
        write(path, rows)
        args = ["--db", self.db, "import", path]
        if batch:
            meta = self.work / "batch.json"
            write(meta, batch)
            args.extend(["--batch", meta])
        connect = sqlite3.connect
        armed = committed = False

        class Reader(sqlite3.Connection):
            def execute(reader, sql, *params):
                nonlocal armed, committed
                query = " ".join(sql.lower().split())
                if not committed and query.startswith("select "):
                    # Wait until the reader has consumed the selected rows. The next
                    # SELECT can be on a new connection, before it pins its snapshot.
                    if armed:
                        committed = True
                        result = self.call(*args)
                        self.assertEqual(result["inserted"], len(rows))
                    elif f" from {table}" in query:
                        armed = True
                return super().execute(sql, *params)

        with patch.object(sqlite3, "connect", side_effect=lambda *a, **kw: connect(*a, factory=Reader, **kw)):
            yield
        self.assertTrue(committed, f"did not exercise the read of {table}")

    def test_ac39b_saved_export_reads_members_and_events_together(self):
        rule = checks.save_rule(self.work / "rule.json", "demo", 1, file_spec(commission_up()))

        def export(label):
            path = self.work / (label + ".csv")
            result = tables.export_signals(self.db, path, rule["rules"], collection=rule["collection"],
                                           rule_source="demo:1")
            with path.open(encoding="utf-8", newline="") as stream:
                items = sorted((r["plan_id"], r["delta"], r["observed_at"]) for r in csv.DictReader(stream))
            return result["written"], result["event_counts"]["match"], items

        before = (0, 0, [])
        after = (2, 2, [("demo:A", "10", N2), ("demo:B", "20", N2)])
        self.assertEqual(export("before"), before)
        rows = [row(T2, 30), row(T1, 20, source_id="B"), row(T2, 40, source_id="B")]
        with self.commit_after_read("plans", rows):
            during = export("during")
        self.assertEqual(export("after"), after)
        self.assertIn(during, (before, after))

    def test_ac39b_history_reads_batch_and_observation_together(self):
        record = dict(LISTING, program_status="CLOSED", status_evidence=closed_evidence())
        batch = listing_batch("B")

        def history():
            return [(p["id"], p["observed_at"], v["program_status"].get("value"),
                     (v["status_evidence"] or {}).get("quote"), [b["batch_id"] for b in v["batches"]],
                     sorted(v["field_coverage"]))
                    for p in store.timeline(self.db, start=T2)["rows"] for v in p["versions"]]

        after = [("demo:A", N2, "CLOSED", closed_evidence()["quote"], ["B"], sorted(batch["field_coverage"]["list"]))]
        self.assertEqual(history(), [])
        with self.commit_after_read("collection_batches", [record], batch):
            during = history()
        self.assertEqual(history(), after)
        self.assertIn(during, ([], after))

    def test_ac39b_signals_read_coverage_and_events_together(self):
        record = dict(LISTING, program_status="CLOSED", status_evidence=closed_evidence())

        def signals_and_batches():
            result = signals.query(self.db, {"event_types": ["closed"]})
            return ([(r["event"]["plan_id"], r["event"]["observed_at"]) for r in result["rows"]],
                    [b["batch_id"] for b in result["coverage"]["collection"]["batches"]])

        before, after = ([], []), ([("demo:A", N2)], ["B"])
        self.assertEqual(signals_and_batches(), before)
        with self.commit_after_read("signal_revisions", [record], listing_batch("B")):
            during = signals_and_batches()
        self.assertEqual(signals_and_batches(), after)
        self.assertIn(during, (before, after))
