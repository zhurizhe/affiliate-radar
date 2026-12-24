"""Schema 4 acceptance. All database files and reports are temporary. No Git or network needed."""
from contextlib import closing
import csv
from itertools import permutations
import json
import sqlite3
from unittest.mock import patch

from affiliate_radar import checks, events, store
from tests import schema4_cases as c
from tests.fixtures import write
from tests.legacy_layout import legacy_layout
from tests.test_checks import commission_up, file_spec
from tests.test_cli import CLI
from tests.test_history import version


MATCH = [("MATCH", "10", "comparable")]
UNKNOWN = [("INCOMPARABLE", None, "unknown")]
ISSUE = {"plan_id": "demo:A", "observed_at": c.N2, "field": "commission",
         "reason": "attribution_unresolved", "batch_ids": ["X"]}


def frozen(path, name):
    with closing(sqlite3.connect(path)) as db:
        db.executescript((c.DATA / f"schema4-{name}-v3.sql").read_text(encoding="utf-8"))
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise AssertionError("broken snapshot")
    return path


def values(db, sql, params=()):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        return conn.execute(sql, params).fetchall()


def old_misattribution(path):
    """Model schema 3 after the former per-body resolver confirmed both kinds for X."""
    with closing(sqlite3.connect(path)) as conn, conn:
        legacy_layout(conn, ownership="multi")
        conn.execute("""INSERT INTO evidence_batches
            SELECT e.id,e.observed_at,e.body,e.evidence,b.batch_id
            FROM observation_evidence e JOIN batch_observations b USING(id,observed_at,body)
            WHERE b.batch_id='X' OR e.evidence='{"observation_kind":"detail"}'""")
        conn.execute("CREATE TABLE schema_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO schema_meta VALUES ('legacy_attribution','done'),('revision_rule','3')")
        conn.execute("""CREATE TABLE attribution_reviews(batch_id TEXT NOT NULL, id TEXT NOT NULL,
            observed_at TEXT NOT NULL, body TEXT NOT NULL, candidates TEXT NOT NULL, reason TEXT NOT NULL,
            PRIMARY KEY(batch_id,id,observed_at,body)) WITHOUT ROWID""")


class Cases(CLI):
    def setUp(self):
        super().setUp()
        self.csv_count = 0

    def save(self, db, rows, batch=None, code=0):
        path, meta = self.work / "rows.json", self.work / "meta.json"
        write(path, rows)
        if batch:
            write(meta, batch)
        return self.call("--db", db, "import", path, *(["--batch", meta] if batch else []), code=code)

    def point(self, db):
        point, = self.call("--db", db, "history", "--start", c.T2, "--end", c.T3)["rows"]
        return point

    def log(self, db):
        return self.call("--db", db, "events", "--revisions")

    def result(self, db):
        signals = self.call("--db", db, "signals", *c.UP, "--status", "all")
        return [(r["status"], r["event"]["delta"], r["event"]["reason"])
                for r in signals["rows"] if r["event"]["field"] == "commission"]

    def export(self, db):
        self.csv_count += 1
        output = self.work / f"signals-{self.csv_count}.csv"
        summary = self.call("--db", db, "export-signals", *c.UP, "--output", output)
        with output.open(encoding="utf-8", newline="") as stream:
            rows = [(r["plan_id"], r["observed_at"], r["delta"]) for r in csv.DictReader(stream)]
        self.assertEqual(summary["written"], len(rows))
        return summary, rows

    def upgrade(self, db):
        return self.call("--db", db, "upgrade", "--backup", db.with_suffix(".bak"))

    def assert_commission(self, db, expected):
        expected_rows = [("demo:A", c.N2, "10")] if expected == MATCH else []
        self.assertEqual((self.result(db), self.export(db)[1]), (expected, expected_rows))


class Occurrences(Cases):
    def test_ac42_full_list_status_orders_and_replay(self):
        inputs = {"D": ([c.EMPTY], c.batch("D")), "E": ([c.CLOSED], c.batch("E")),
                  "A": ([dict(c.EMPTY, observation_kind="list")], c.batch("A", list=["category"]))}
        for order in permutations("DAE"):
            with self.subTest(order="".join(order)):
                db = self.work / ("".join(order) + ".db")
                for key in order:
                    self.save(db, *inputs[key])
                point, log = self.point(db), self.log(db)
                for key in order:
                    self.assertEqual(self.save(db, *inputs[key])["inserted"], 0)
                self.assertEqual(self.point(db), point)
                self.assertEqual(self.log(db), log)
                self.assertEqual(values(db, "SELECT count(*) FROM observations"), [(1,)])
                self.assertCountEqual([(v["observation_kind"], v["program_status"].get("value"),
                                        [b["batch_id"] for b in v["batches"]]) for v in point["versions"]],
                                      [("UNKNOWN", None, ["D"]), ("UNKNOWN", "CLOSED", ["E"]),
                                       ("list", None, ["A"])])
                self.assertEqual(self.call("--db", db, "signals", "--event", "closed")["event_counts"]["match"], 1)

    def test_ac42_null_batch_is_distinct_and_deduplicated(self):
        db = self.work / "plain.db"
        for _ in range(2):
            self.save(db, [c.EMPTY])
            self.save(db, [c.EMPTY], c.batch("D"))
        version_row, = self.point(db)["versions"]
        self.assertIn("occurrences", version_row)
        self.assertCountEqual([(o["batch_id"], o["kind"], o["origin"]) for o in version_row["occurrences"]],
                              [(None, "full", "direct"), ("D", "full", "direct")])
        self.assertEqual(values(db, "SELECT count(*) FROM observation_occurrences"), [(2,)])
        self.assertEqual(values(db, "SELECT count(*) FROM collection_batches"), [(1,)])

    def test_ac42_old_closed_does_not_gain_an_active_owner(self):
        for mode in ("auto", "explicit"):
            with self.subTest(mode=mode):
                db = frozen(self.work / f"{mode}.db", "full")
                if mode == "explicit":
                    self.upgrade(db)
                self.save(db, [c.ACTIVE], c.batch("E"))
                point = self.point(db)
                self.assertIn("program_status", point["conflicts"])
                self.assertFalse(self.call("--db", db, "signals", "--event", "closed")["rows"])
                self.assertCountEqual([(v["program_status"]["value"], [b["batch_id"] for b in v["batches"]])
                                       for v in point["versions"]], [("CLOSED", ["D"]), ("ACTIVE", ["E"])])

    def test_ac43_merchant_is_plain_text_even_with_ambiguous_versions(self):
        for merchant in (False, True):
            for mode in ("history", "signals", "explicit", "auto"):
                with self.subTest(merchant=merchant, mode=mode):
                    db = frozen(self.work / f"{merchant}-{mode}.db", "merchant")
                    if not merchant:
                        with closing(sqlite3.connect(db)) as conn, conn:
                            conn.execute("""UPDATE collection_batches SET body=replace(body, ',"merchant"', '')
                                WHERE batch_id='B'""")
                        meta = json.loads(values(db, "SELECT body FROM collection_batches WHERE batch_id='B'")[0][0])
                        self.assertEqual(meta["field_coverage"]["list"], ["category", "commission", "program_status"])
                    before = db.read_bytes()
                    if mode == "explicit":
                        self.upgrade(db)
                    elif mode == "auto":
                        self.save(db, [c.FIRST])
                    elif mode == "signals":
                        self.assertEqual(self.result(db), UNKNOWN)
                    versions = self.point(db)["versions"]
                    self.assertEqual(len(versions), 2)
                    self.assertTrue(all(v["observation"]["merchant"] == "Pine" and v.get("unresolved")
                                        for v in versions))
                    self.assertEqual(self.result(db), UNKNOWN)
                    self.assertFalse(self.call("--db", db, "signals", "--event", "closed")["rows"])
                    if mode in ("history", "signals"):
                        self.assertEqual(db.read_bytes(), before)

    def test_ac44_new_writer_keeps_the_two_detail_records_separate(self):
        for order in (c.shared(), c.shared()[::-1]):
            with self.subTest(first=order[0][1]["batch_id"]):
                db = self.work / (order[0][1]["batch_id"] + ".db")
                self.save(db, [c.FIRST])
                for rows, meta in order:
                    self.save(db, rows, meta)
                self.assert_commission(db, MATCH)

    def test_ac44_resolve_across_bodies_before_assigning_coverage(self):
        for mode in ("read", "explicit", "auto", "replay", "previously-misassigned"):
            with self.subTest(mode=mode):
                db = frozen(self.work / f"{mode}.db", "shared")
                if mode == "previously-misassigned":
                    old_misattribution(db)
                    self.assertEqual(values(db, "SELECT count(*) FROM evidence_batches"), [(4,)])
                before = db.read_bytes()
                if mode == "auto":
                    self.save(db, [c.FIRST])
                elif mode != "read":
                    self.upgrade(db)
                if mode == "replay":
                    for rows, meta in c.shared():
                        self.assertEqual(self.save(db, rows, meta)["inserted"], 0)
                self.assert_commission(db, MATCH)
                point = self.point(db)
                self.assertNotIn("commission", point["conflicts"])
                empty, = [v for v in point["versions"] if v["observation_kind"] == "detail"
                          and v["observation"]["commission"]["state"] == "UNKNOWN"]
                self.assertEqual([b["batch_id"] for b in empty["batches"]], ["Y"])
                if mode == "read":
                    self.assertEqual(db.read_bytes(), before)
                else:
                    revisions = [r for r in self.log(db)["rows"] if r["event"]["field"] == "commission"]
                    self.assertTrue(any(r["event"]["reason"] == "commission_conflict"
                                        and r["status"] == "superseded" for r in revisions))
                    self.assertEqual(revisions[-1]["event"]["delta"], "10")


class InformationLoss(Cases):
    def test_ac45_complete_inputs_are_distinguishable(self):
        for reverse, expected in ((False, MATCH), (True, UNKNOWN)):
            with self.subTest(reverse=reverse):
                db = self.work / f"fresh-{reverse}.db"
                self.save(db, [c.FIRST])
                for rows, meta in c.twins(reverse):
                    self.save(db, rows, meta)
                self.assert_commission(db, expected)
                first = self.log(db)
                for rows, meta in c.twins(reverse):
                    self.assertEqual(self.save(db, rows, meta)["inserted"], 0)
                self.assertEqual(self.log(db), first)

    def test_ac45_only_confirmed_occurrences_drive_comparison(self):
        db = self.work / "fresh.db"
        self.save(db, [c.FIRST])
        for rows, meta in c.twins():
            self.save(db, rows, meta)
        versions = self.point(db)["versions"]
        self.assertTrue(all("occurrences" in v for v in versions))
        relations = [(o["batch_id"], o["kind"], v["observation"]["commission"]["state"],
                      o["field_coverage"]) for v in versions for o in v["occurrences"]]
        self.assertCountEqual(relations, [
            ("P0", "list", "UNKNOWN", ["category"]), ("P0", "detail", "OBSERVED", ["category"]),
            ("P1", "list", "OBSERVED", ["category"]), ("P1", "detail", "UNKNOWN", ["category"]),
            ("X", "list", "UNKNOWN", ["category"]),
            ("X", "detail", "OBSERVED", ["commission", "event", "recurring"])])
        self.assertEqual(values(db, "SELECT count(*) FROM observations"), [(3,)])
        self.assertEqual(values(db, "SELECT count(*) FROM observation_occurrences"), [(7,)])

    def test_ac45_no_guessed_conflict_or_change_before_or_after_migration(self):
        for mode in ("read", "explicit", "auto"):
            db = frozen(self.work / f"twins-{mode}.db", "twins")
            before = db.read_bytes()
            if mode == "explicit":
                self.upgrade(db)
            elif mode == "auto":
                self.save(db, [c.FIRST])
            point = self.point(db)
            with self.subTest(mode=mode, view="history"):
                self.assertNotIn("commission", point["conflicts"])
                self.assertIn(ISSUE, point["attribution_issues"])
                self.assertTrue(any(v.get("unresolved") for v in point["versions"]))
            with self.subTest(mode=mode, view="signals"):
                self.assertEqual(self.result(db), [])
                summary = self.call("--db", db, "signals", *c.UP)
                self.assertIn(ISSUE, summary["coverage"]["attribution_issues"])
            with self.subTest(mode=mode, view="CSV"):
                summary, rows = self.export(db)
                self.assertEqual(rows, [])
                self.assertIn(ISSUE, summary.get("attribution_issues", []))
            if mode == "read":
                self.assertEqual(db.read_bytes(), before)
            else:
                with self.subTest(mode=mode, view="revisions"):
                    log = [r for r in self.log(db)["rows"] if r["event"]["field"] == "commission"]
                    self.assertEqual([r["status"] for r in log], ["superseded", "retracted"])

    def test_ac45_pending_point_breaks_the_chain_and_is_visible_in_check(self):
        db = frozen(self.work / "gap.db", "twins")
        self.save(db, [c.LATER])
        rule = self.work / "rule.json"
        checks.save_rule(rule, "gap", 1, {"rules": commission_up()})
        report = self.call("--db", db, "check", "--rule", rule, "--state", self.work / "state.json",
                           "--output", self.work / "check.json")
        with self.subTest(view="no bridge"):
            self.assertEqual(self.result(db), [])
            self.assertFalse([r for r in report["baseline"] if r["event"]["field"] == "commission"])
        with self.subTest(view="coverage"):
            self.assertIn(ISSUE, report["coverage"].get("attribution_issues", []))

    def test_ac46_replay_recovers_exactly_one_history(self):
        for reverse, expected in ((False, MATCH), (True, UNKNOWN)):
            with self.subTest(reverse=reverse):
                db = frozen(self.work / f"recover-{reverse}.db", "twins")
                self.upgrade(db)
                original = self.log(db)
                rows, meta = c.twins(reverse)[-1]
                self.assertEqual(self.save(db, rows, meta)["inserted"], 0)
                self.assert_commission(db, expected)
                point, log = self.point(db), self.log(db)
                self.assertNotIn(ISSUE, point["attribution_issues"])
                self.assertEqual(self.export(db)[0]["attribution_issues"], [])
                self.assertGreater(log["last_seq"], original["last_seq"])
                active, = [r for r in log["rows"] if r["event"]["field"] == "commission"
                           and r["status"] == "active"]
                self.assertTrue(active["historical"])
                self.assertEqual(active["event"]["delta"], expected[0][1])
                self.assertEqual(sum(o["batch_id"] == "X" and o["origin"] == "replayed"
                                     for v in point["versions"] for o in v["occurrences"]), 2)
                self.assertEqual(self.save(db, rows, meta)["inserted"], 0)
                self.assertEqual(self.point(db), point)
                self.assertEqual(self.log(db), log)

    def test_ac46_invalid_replay_rolls_back_the_whole_batch(self):
        db = frozen(self.work / "rollback.db", "twins")
        self.upgrade(db)
        before, log = self.point(db), self.log(db)
        rows, meta = c.twins()[-1]
        for records, batch in ((rows, dict(meta, scope_revision=2)),
                               ([rows[0], dict(rows[1], merchant="Other")], meta)):
            with self.subTest(scope=batch["scope_revision"]):
                self.save(db, records, batch, code=2)
                self.assertEqual(self.point(db), before)
                self.assertEqual(self.log(db), log)


class StorageAndChecks(Cases):
    def test_ac47_new_storage_enforces_unique_keys_and_foreign_keys(self):
        db = self.work / "keys.db"
        self.save(db, [c.EMPTY])
        self.save(db, [c.EMPTY], c.batch("D"))
        self.save(db, [c.FIRST], dict(c.batch("E"), started_at=c.T1, completed_at=c.T1))
        self.assertEqual(version(db), 4)
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("PRAGMA foreign_keys=ON")
            refs = conn.execute("""SELECT id,observed_at,body,evidence,batch_id,kind,field_coverage,origin
                FROM observation_occurrences WHERE observed_at=? ORDER BY batch_id""", (c.N2,)).fetchall()
            self.assertEqual([r[4] for r in refs], [None, "D"])
            plain, named = refs
            for label, record in [
                ("null duplicate", plain),
                ("changed origin", (*named[:-1], "recovered")),
                ("unlinked body", (*named[:4], "E", *named[5:])),
                ("missing evidence", (*named[:3], '{"missing":true}', *named[4:])),
                ("unbatched list", (*plain[:5], "list", *plain[6:])),
            ]:
                with self.subTest(label=label), self.assertRaises(sqlite3.IntegrityError):
                    conn.execute("""INSERT INTO observation_occurrences
                        (id,observed_at,body,evidence,batch_id,kind,field_coverage,origin)
                        VALUES (?,?,?,?,?,?,?,?)""", record)
            conn.rollback()
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_ac47_first_migration_is_complete_and_second_is_a_no_op(self):
        for mode in ("auto", "explicit"):
            for initial in (0, 2, 3):
                with self.subTest(mode=mode, initial=initial):
                    db = frozen(self.work / f"{mode}-{initial}.db", "full")
                    if initial != 3:
                        with closing(sqlite3.connect(db)) as conn, conn:
                            legacy_layout(conn, version=2)
                            if initial == 0:
                                for table in ("observation_evidence", "batch_observations", "collection_batches"):
                                    conn.execute(f"DROP TABLE {table}")
                                conn.execute("PRAGMA user_version=0")
                    originals = values(db, "SELECT * FROM observations")
                    before = db.read_bytes()
                    self.point(db)
                    self.assertEqual(db.read_bytes(), before)
                    if mode == "explicit":
                        result = self.upgrade(db)
                        backup = db.with_suffix(".bak")
                    else:
                        self.save(db, [c.FIRST])
                        backup = db.with_name(db.name + f".v{initial}.backup")
                    self.assertTrue(backup.is_file())
                    self.assertEqual(version(backup), initial)
                    self.assertEqual(values(backup, "SELECT * FROM observations"), originals)
                    self.assertEqual(values(db, "SELECT * FROM observations WHERE observed_at=?", (c.N2,)), originals)
                    self.assertEqual(version(db), 4)
                    if mode == "explicit":
                        self.assertEqual(result, {"schema_version": 4, "upgraded": True})
                    self.assertEqual(values(db, "PRAGMA foreign_key_check"), [])
                    self.assertEqual(values(db, """SELECT kind,batch_id,origin FROM observation_occurrences
                        WHERE observed_at=?""", (c.N2,)), [("full", "D" if initial else None, "recovered")])
                    stable = db.read_bytes()
                    again = db.with_suffix(".again")
                    self.assertEqual(self.call("--db", db, "upgrade", "--backup", again),
                                     {"schema_version": 4, "upgraded": False})
                    self.assertFalse(again.exists())
                    self.assertEqual(db.read_bytes(), stable)

    def test_ac47_interruption_after_revisions_keeps_backup_and_original(self):
        for mode in ("auto", "explicit"):
            with self.subTest(mode=mode):
                db = frozen(self.work / f"interrupted-{mode}.db", "shared")
                before = db.read_bytes()
                log = self.log(db)
                revise = events.revise

                def fail_after_revise(*args, **kwargs):
                    revise(*args, **kwargs)
                    raise sqlite3.OperationalError("injected before commit")

                backup = db.with_suffix(".bak") if mode == "explicit" else db.with_name(db.name + ".v3.backup")
                with patch.object(events, "revise", fail_after_revise), self.assertRaisesRegex(
                        sqlite3.OperationalError, "injected before commit"):
                    if mode == "explicit":
                        store.upgrade(db, backup)
                    else:
                        store.save(db, store.history(db)[:1])
                self.assertEqual(db.read_bytes(), before)
                self.assertEqual(version(backup), 3)
                self.assertEqual(self.log(backup), log)
                self.assertEqual(values(backup, "PRAGMA integrity_check"), [("ok",)])

    def test_ac48_check_does_not_read_coverage_after_its_snapshot(self):
        for kind in ("database", "file"):
            with self.subTest(kind=kind):
                db = self.work / f"{kind}.db"
                rule, state = db.with_suffix(".rule"), db.with_suffix(".state")
                self.save(db, [c.FIRST])
                spec = {"rules": {"event_types": ["closed"]}}
                options = {}
                if kind == "file":
                    spec = file_spec(spec["rules"])
                    options["input_path"] = self.work / "members.json"
                    write(options["input_path"], [c.FIRST])
                checks.save_rule(rule, "watch", 1, spec)

                def run(label):
                    output = db.with_suffix("." + label)
                    checks.check(db, rule, state, output, **options)
                    return json.loads(output.read_text(encoding="utf-8"))

                baseline = run("baseline")
                acquire = checks.acquire

                def add_batch_after_capture(*args, **kwargs):
                    captured = acquire(*args, **kwargs)
                    self.save(db, [dict(c.CLOSED, observation_kind="list")],
                              c.batch("B", list=["program_status"]))
                    return captured

                with patch.object(checks, "acquire", side_effect=add_batch_after_capture) as hook:
                    during = run("during")
                hook.assert_called_once()
                after, repeated = run("after"), run("repeated")
                self.assertEqual([r["outcome"] for r in (baseline, during, after, repeated)],
                                 ["BASELINE", "EMPTY_WINDOW", "MATCH", "EMPTY_WINDOW"])
                self.assertEqual(during["through_seq"], baseline["through_seq"])
                self.assertEqual(after["from_seq"], during["through_seq"])
                self.assertGreater(after["through_seq"], during["through_seq"])
                self.assertEqual([r["event"]["type"] for r in after["new_events"]], ["closed"])
                self.assertEqual([b["batch_id"] for b in after["coverage"]["batches"]], ["B"])
                self.assertEqual(during["coverage"]["batches"], [])
