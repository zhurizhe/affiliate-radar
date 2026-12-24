"""Step 31 single-shot checks: baselines, scope isolation, revisions, recovery."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

from tests.fixtures import demo, write
from tests.legacy_layout import legacy_layout
from tests.test_cli import CLI, ROOT

T1 = "2026-01-10T00:00:00.000000Z"
T2 = "2026-01-11T00:00:00.000000Z"
T3 = "2026-01-12T00:00:00.000000Z"
T4 = "2026-01-13T00:00:00.000000Z"
TMID = "2026-01-10T12:00:00.000000Z"


def file_spec(rules=None, scope=None, complete=True):
    return {"rules": rules or {},
            "collection": {"kind": "file", "scope": scope or {"source": "demo", "catalog": "all"},
                           "complete": complete}}


def changed(row, at, **changes):
    return dict(row, observed_at=at, **changes)


def commission_up(minimum="10"):
    return {"fields": ["commission"], "direction": "up", "minimum": minimum, "unit": "percentage_point"}


class CheckCase(CLI):
    def invoke(self, *args, env=None):
        return subprocess.run(
            [sys.executable, "-c", "from affiliate_radar.cli import main; raise SystemExit(main())", *args],
            cwd=self.work,
            env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), RADAR_OFFLINE="1", **(env or {})),
            capture_output=True, text=True,
        )

    def call(self, *args, code=0):
        result = self.invoke(*args)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if code == 0:
            self.assertEqual(result.stderr, "")
            return result.stdout if "--help" in args else json.loads(result.stdout)
        if code == 2:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr)
            return result.stderr
        self.assertTrue(result.stderr)
        return json.loads(result.stdout)

    def path(self, name):
        return str(self.work / name)

    def save_rule(self, value, name="watch", revision=1, filename=None):
        spec_path = self.work / f"spec-{name}-{revision}.json"
        write(spec_path, value)
        output = self.path(filename or f"rule-{name}-{revision}.json")
        return self.call("rule-save", "--name", name, "--revision", str(revision),
                         "--input", str(spec_path), "--output", output)

    def check(self, input_name=None, *, output="out.json", state="state.json", rule="rule-watch-1.json",
              db="work.sqlite3", code=0, extra=(), batch=None):
        args = ["--db", self.path(db), "check", "--rule", self.path(rule),
                "--state", self.path(state), "--output", self.path(output)]
        if input_name is not None:
            args += ["--input", self.path(input_name)]
        if batch is not None:
            args += ["--batch", self.path(batch)]
        args += list(extra)
        result = self.call(*args, code=code)
        if code == 0:
            self.assertEqual(json.loads((self.work / output).read_text(encoding="utf-8")), result)
        return result

    def import_rows(self, rows, name="import.json", db="work.sqlite3"):
        write(self.work / name, rows)
        return self.call("--db", self.path(db), "import", self.path(name))

    def state(self, name="state.json"):
        return json.loads((self.work / name).read_text(encoding="utf-8"))

    def event_ids(self, rows):
        return [(r["event"]["plan_id"], r["event"]["type"], r["event"].get("field")) for r in rows]


class ScopeIsolation(CheckCase):
    def test_out_of_scope_import_is_not_reported(self):
        """Handoff counterexample: other:D imported between rounds must not be a hit."""
        self.save_rule(file_spec())
        write(self.work / "input-1.json", demo()[:2])
        first = self.check("input-1.json", output="out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")
        self.assertEqual(self.event_ids(first["baseline"]),
                         [("demo:A", "first_observed", None), ("demo:B", "first_observed", None)])
        self.assertEqual(first["new_events"], [])

        write(self.work / "other.json", [dict(demo()[3], source="other", observed_at=T2)])
        self.call("--db", self.path("work.sqlite3"), "import", self.path("other.json"))

        second_rows = [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30}),
                       changed(demo()[2], T2)]
        write(self.work / "input-2.json", second_rows)
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertEqual(self.event_ids(second["new_events"]),
                         [("demo:A", "field_changed", "commission"), ("demo:C", "first_observed", None)])
        self.assertEqual(second["absence"], {"state": "OBSERVED", "ids": ["demo:B"]})
        self.assertNotIn("other:D", json.dumps(second))

        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["new_events"], [])
        self.assertEqual(third["event_counts"]["total"], 0)
        self.assertEqual(third["outcome"], "EMPTY_WINDOW")

    def test_tracked_plan_absent_from_manifest_still_reports_other_import_changes(self):
        self.save_rule(file_spec())
        write(self.work / "input-1.json", demo()[:2])
        first = self.check("input-1.json", output="out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")
        # Another import changes tracked demo:B while the next manifest omits it.
        self.import_rows([changed(demo()[1], T2, commission={"mode": "percent", "amount": 30})], name="b-change.json")
        write(self.work / "input-2.json", [demo()[0]])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertEqual(self.event_ids(second["new_events"]), [("demo:B", "field_changed", "commission")])
        self.assertEqual(second["absence"], {"state": "OBSERVED", "ids": ["demo:B"]})
        self.assertEqual(second["historical_revisions"], [])
        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["outcome"], "EMPTY_WINDOW")
        self.assertEqual(third["new_events"], [])
        # B returns to the manifest: the already reported change is not replayed.
        write(self.work / "input-4.json",
              [demo()[0], changed(demo()[1], T2, commission={"mode": "percent", "amount": 30})])
        fourth = self.check("input-4.json", output="out-4.json")
        self.assertEqual(fourth["outcome"], "EMPTY_WINDOW")
        self.assertEqual(fourth["new_events"], [])
        self.assertEqual(fourth["absence"], {"state": "OBSERVED", "ids": []})


class Lifecycle(CheckCase):
    def test_baseline_absent_scope_change_and_state_reconciliation(self):
        self.save_rule(file_spec())
        write(self.work / "input-1.json", demo()[:2])
        first = self.check("input-1.json", output="out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")
        self.assertEqual(first["baseline_reason"], "first_check")
        self.assertEqual(self.event_ids(first["baseline"]),
                         [("demo:A", "first_observed", None), ("demo:B", "first_observed", None)])
        self.assertEqual(first["new_events"], [])
        self.assertEqual(first["historical_revisions"], [])
        self.assertEqual(first["retracted"], [])
        self.assertEqual(first["event_counts"], {"match": 0, "no_match": 0, "incomparable": 0,
                                                 "scope_review": 0, "total": 0})
        self.assertEqual(first["absence"], {"state": "UNKNOWN", "ids": []})
        self.assertIsNone(first["previous_success_at"])
        self.assertEqual((first["from_seq"], first["through_seq"]), (0, 2))
        self.assertEqual(set(first), {
            "format_version", "report_id", "rule", "outcome", "baseline_reason", "baseline",
            "new_events", "historical_revisions", "retracted", "evidence_insufficient",
            "event_counts", "plan_counts", "absence", "collection", "collection_failures",
            "previous_success_at", "successful_at", "from_seq", "through_seq", "coverage"})

        write(self.work / "input-2.json",
              [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30}), changed(demo()[2], T2)])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertIsNone(second["baseline_reason"])
        self.assertEqual(second["baseline"], [])
        self.assertEqual(self.event_ids(second["new_events"]),
                         [("demo:A", "field_changed", "commission"), ("demo:C", "first_observed", None)])
        self.assertEqual(second["absence"], {"state": "OBSERVED", "ids": ["demo:B"]})
        self.assertEqual(second["event_counts"], {"match": 2, "no_match": 0, "incomparable": 0,
                                                  "scope_review": 0, "total": 2})
        self.assertEqual(second["plan_counts"], {"match": 2, "no_match": 0, "incomparable": 0,
                                                 "scope_review": 0, "total": 2})
        self.assertEqual(second["previous_success_at"], first["successful_at"])
        self.assertEqual(second["from_seq"], first["through_seq"])
        self.assertEqual(second["collection"], file_spec()["collection"])

        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["outcome"], "EMPTY_WINDOW")
        self.assertEqual(third["new_events"], [])
        self.assertEqual(third["absence"], {"state": "OBSERVED", "ids": []})
        self.assertEqual(third["from_seq"], second["through_seq"])
        self.assertEqual(third["through_seq"], second["through_seq"])
        self.assertEqual(third["previous_success_at"], second["successful_at"])

        state = self.state()
        entry = state["rules"]["watch:1"]
        self.assertEqual(state["format_version"], 1)
        self.assertEqual(entry["fingerprint"], third["rule"]["fingerprint"])
        self.assertEqual(entry["last_seq"], third["through_seq"])
        self.assertEqual(entry["last_success_at"], third["successful_at"])
        self.assertEqual(entry["last_report"], str((self.work / "out-3.json").resolve()))
        self.assertEqual(entry["members"], ["demo:A", "demo:C"])
        self.assertEqual(entry["tracked"], ["demo:A", "demo:B", "demo:C"])
        self.assertEqual(entry["sources"], ["demo"])
        self.assertEqual(len(entry["matched"]), 4)
        self.assertTrue(all(entry["matched"].values()))
        self.assertFalse((self.work / "state.json.pending").exists())
        # The lock inode stays for reuse but is not held after the process exits.
        with open(self.work / "state.json.lock", "a+") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(stream, fcntl.LOCK_UN)

    def test_scope_revision_change_rebuilds_baseline_without_new_launch(self):
        self.save_rule(file_spec())
        batch1 = dict(batch_id="batch-1", source="demo", scope={"catalog": "all", "pages": 1},
                      scope_revision=1, started_at=T2, completed_at=T2, outcome="SUCCESS",
                      list_coverage={"ids": ["A", "B"], "complete": True})
        write(self.work / "batch-1.json", batch1)
        write(self.work / "input-1.json", [changed(demo()[0], T2), changed(demo()[1], T2)])
        first = self.check("input-1.json", batch="batch-1.json", output="out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")
        self.assertEqual(first["baseline_reason"], "first_check")
        self.assertEqual(self.event_ids(first["baseline"]),
                         [("demo:A", "first_observed", None), ("demo:B", "first_observed", None)])

        batch2 = dict(batch1, batch_id="batch-2", scope={"catalog": "all", "pages": 2}, scope_revision=2,
                      list_coverage={"ids": ["A", "B", "C"], "complete": True})
        write(self.work / "batch-2.json", batch2)
        write(self.work / "input-2.json",
              [changed(demo()[0], T3, commission={"mode": "percent", "amount": 30}), changed(demo()[2], T3)])
        second = self.check("input-2.json", batch="batch-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "BASELINE")
        self.assertEqual(second["baseline_reason"], "scope_changed")
        self.assertEqual(self.event_ids(second["baseline"]), [
            ("demo:A", "first_observed", None), ("demo:B", "first_observed", None),
            ("demo:A", "field_changed", "commission"), ("demo:C", "first_observed", None)])
        self.assertEqual(second["new_events"], [])
        self.assertEqual(second["event_counts"]["total"], 0)
        self.assertEqual(second["absence"], {"state": "UNKNOWN", "ids": []})
        self.assertEqual(second["coverage"]["state"], "OBSERVED")
        self.assertEqual([b["batch_id"] for b in second["coverage"]["batches"]], ["batch-1", "batch-2"])
        self.assertEqual([b["scope_revision"] for b in second["coverage"]["batches"]], [1, 2])
        state = self.state()
        entry = state["rules"]["watch:1"]
        self.assertEqual(entry["members"], ["demo:A", "demo:B", "demo:C"])
        self.assertEqual(len(entry["matched"]), 4)

    def test_same_source_different_manifest_keeps_historical_revisions(self):
        self.save_rule(file_spec())
        write(self.work / "input-1.json", demo()[:2])
        first = self.check("input-1.json", output="out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")

        self.import_rows([changed(demo()[1], T3, commission={"mode": "fixed", "amount": 20, "currency": "USD"})],
                         name="b-late-1.json")
        self.import_rows([changed(demo()[1], T2, commission={"mode": "fixed", "amount": 18, "currency": "USD"})],
                         name="b-late-2.json")
        write(self.work / "input-2.json", [demo()[0]])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertEqual(second["new_events"], [])
        self.assertEqual(second["absence"], {"state": "OBSERVED", "ids": ["demo:B"]})
        self.assertEqual(self.event_ids(second["historical_revisions"]),
                         [("demo:B", "field_changed", "commission"), ("demo:B", "field_changed", "commission")])
        self.assertEqual(sorted(r["revision"] for r in second["historical_revisions"]), [1, 2])
        self.assertTrue(all(r["historical"] and r["event"]["plan_id"] == "demo:B"
                            for r in second["historical_revisions"]))
        self.assertEqual(second["event_counts"], {"match": 2, "no_match": 0, "incomparable": 0,
                                                  "scope_review": 0, "total": 2})
        self.assertEqual(second["plan_counts"]["match"], 1)
        self.assertIn("demo:B", self.state()["rules"]["watch:1"]["tracked"])
        self.assertEqual(self.state()["rules"]["watch:1"]["members"], ["demo:A"])

        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["outcome"], "EMPTY_WINDOW")
        self.assertEqual(third["historical_revisions"], [])
        self.assertEqual(third["absence"], {"state": "OBSERVED", "ids": []})

        # B returns to the manifest: no replay of already reported revisions.
        write(self.work / "input-4.json", [demo()[0], changed(demo()[1], T3, commission={"mode": "fixed", "amount": 20, "currency": "USD"})])
        fourth = self.check("input-4.json", output="out-4.json")
        self.assertEqual(fourth["outcome"], "EMPTY_WINDOW")
        self.assertEqual(fourth["new_events"], [])
        self.assertEqual(fourth["historical_revisions"], [])


class RevisionsAndRetractions(CheckCase):
    def test_late_correction_is_historical_revision_not_new_event(self):
        self.save_rule(file_spec(commission_up("10")))
        write(self.work / "input-1.json", [demo()[0]])
        first = self.check("input-1.json", output="out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")

        write(self.work / "input-2.json", [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30})])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertEqual(len(second["new_events"]), 1)
        self.assertEqual(second["new_events"][0]["event"]["delta"], "10")
        self.assertEqual(second["event_counts"]["match"], 1)

        self.import_rows([changed(demo()[0], TMID, commission={"mode": "percent", "amount": 25})], name="late.json")
        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["outcome"], "NO_MATCH")
        self.assertEqual(third["new_events"], [])
        self.assertEqual(third["retracted"], [])
        self.assertEqual(len(third["historical_revisions"]), 2)
        self.assertEqual(sorted(r["revision"] for r in third["historical_revisions"]), [1, 2])
        self.assertTrue(all(r["historical"] for r in third["historical_revisions"]))
        self.assertEqual(sorted(r["event"]["delta"] for r in third["historical_revisions"]), ["5", "5"])
        by_revision = {r["revision"]: r for r in third["historical_revisions"]}
        self.assertEqual(by_revision[2]["event"]["observed_at"], T2)
        self.assertTrue(by_revision[2]["previous_match"])
        self.assertEqual(by_revision[1]["event"]["observed_at"], TMID)
        self.assertFalse(by_revision[1]["previous_match"])
        self.assertEqual(third["event_counts"], {"match": 0, "no_match": 2, "incomparable": 0,
                                                 "scope_review": 0, "total": 2})

        revisions = self.call("--db", self.path("work.sqlite3"), "events", "--revisions", "--id", "demo:A")
        old = [r for r in revisions["rows"] if r["revision"] == 1
               and r["event"]["observed_at"] == T2 and r["event"]["type"] == "field_changed"][0]
        self.assertEqual(old["event"]["delta"], "10")
        self.assertEqual(old["status"], "superseded")
        self.assertEqual(old["conclusion_status"], "active")

        fourth = self.check("input-2.json", output="out-4.json")
        self.assertEqual(fourth["outcome"], "EMPTY_WINDOW")
        self.assertEqual(fourth["historical_revisions"], [])

    def test_retracted_match_is_reported_once_and_state_updates(self):
        self.save_rule(file_spec(commission_up("10")))
        write(self.work / "input-1.json", [demo()[0]])
        self.check("input-1.json", output="out-1.json")
        write(self.work / "input-2.json", [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30})])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        old_eid = second["new_events"][0]["event_id"]
        self.assertTrue(self.state()["rules"]["watch:1"]["matched"][old_eid])

        self.import_rows([changed(demo()[0], TMID, commission={"mode": "percent", "amount": 30})], name="shift.json")
        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["outcome"], "MATCH")
        self.assertEqual(third["new_events"], [])
        self.assertEqual(len(third["historical_revisions"]), 1)
        new_row = third["historical_revisions"][0]
        self.assertEqual(new_row["event"]["observed_at"], TMID)
        self.assertEqual(new_row["event"]["delta"], "10")
        self.assertTrue(new_row["historical"])
        self.assertEqual(len(third["retracted"]), 1)
        gone = third["retracted"][0]
        self.assertEqual(gone["event_id"], old_eid)
        self.assertEqual(gone["plan_id"], "demo:A")
        self.assertEqual(gone["status"], "retracted")
        self.assertEqual(gone["change_kind"], "retracted")
        self.assertTrue(gone["previous_match"])
        self.assertEqual(gone["event"]["observed_at"], T2)
        self.assertEqual(gone["event"]["delta"], "10")
        self.assertTrue(gone["retraction"]["evidence"])
        self.assertEqual(gone["retraction"]["reason"], "recomputed_history")
        self.assertEqual(third["event_counts"], {"match": 1, "no_match": 0, "incomparable": 0,
                                                 "scope_review": 0, "total": 1})
        entry = self.state()["rules"]["watch:1"]
        self.assertFalse(entry["matched"][old_eid])
        self.assertTrue(entry["matched"][new_row["event_id"]])

        fourth = self.check("input-2.json", output="out-4.json")
        self.assertEqual(fourth["outcome"], "EMPTY_WINDOW")
        self.assertEqual(fourth["new_events"], [])
        self.assertEqual(fourth["historical_revisions"], [])
        self.assertEqual(fourth["retracted"], [])


class Baselines(CheckCase):
    def test_new_source_is_baselined_separately(self):
        self.save_rule(file_spec())
        write(self.work / "input-1.json", demo()[:2])
        first = self.check("input-1.json", output="out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")

        self.import_rows([dict(demo()[3], source="other", observed_at=T1)], name="other-first.json")
        write(self.work / "input-2.json", [
            changed(demo()[0], T2, commission={"mode": "percent", "amount": 30}),
            dict(changed(demo()[3], T2, commission={"mode": "fixed", "amount": 10, "currency": "USD"}), source="other")])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertEqual(second["baseline_reason"], "source_expansion")
        self.assertEqual(self.event_ids(second["baseline"]),
                         [("other:D", "first_observed", None), ("other:D", "field_changed", "commission")])
        self.assertEqual(self.event_ids(second["new_events"]),
                         [("demo:A", "field_changed", "commission")])
        self.assertEqual(second["event_counts"], {"match": 1, "no_match": 0, "incomparable": 0,
                                                  "scope_review": 0, "total": 1})
        self.assertEqual(second["absence"], {"state": "OBSERVED", "ids": ["demo:B"]})
        entry = self.state()["rules"]["watch:1"]
        self.assertEqual(entry["sources"], ["demo", "other"])
        self.assertEqual(entry["tracked"], ["demo:A", "demo:B", "other:D"])

        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["outcome"], "EMPTY_WINDOW")
        self.assertEqual(third["baseline"], [])
        self.assertIsNone(third["baseline_reason"])

    def test_database_collection_all_local_and_new_source_baseline(self):
        self.save_rule({"rules": {}, "collection": {"kind": "database"}})
        self.import_rows(demo()[:2], name="seed.json")
        first = self.check(None, output="out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")
        self.assertEqual(self.event_ids(first["baseline"]),
                         [("demo:A", "first_observed", None), ("demo:B", "first_observed", None)])
        self.assertEqual(first["collection"], {"kind": "database", "scope": {"database": "all_local_observations"}})
        self.assertEqual(first["absence"], {"state": "UNKNOWN", "ids": []})

        self.import_rows([changed(demo()[0], T2, commission={"mode": "percent", "amount": 30}),
                          dict(demo()[3], source="other", observed_at=T2)], name="more.json")
        second = self.check(None, output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertEqual(second["baseline_reason"], "source_expansion")
        self.assertEqual(self.event_ids(second["baseline"]), [("other:D", "first_observed", None)])
        self.assertEqual(self.event_ids(second["new_events"]),
                         [("demo:A", "field_changed", "commission")])
        self.assertEqual(second["absence"], {"state": "UNKNOWN", "ids": []})

        missing = self.check(None, output="out-3.json", db="missing.sqlite3", state="missing-state.json", code=3)
        self.assertEqual(missing["outcome"], "FAILED")
        self.assertEqual(missing["failure"], "check database does not exist")
        self.assertFalse((self.work / "missing.sqlite3").exists())

    def test_empty_directory_check_baselines_declared_source_and_reports_first_member(self):
        from unittest.mock import patch
        from affiliate_radar import checks, klibon

        class Fake:
            def __init__(self, slugs):
                self.slugs = slugs
                self.calls = 0

            def get(self, suffix):
                self.calls += 1
                return dict(offset=0, total=len(self.slugs),
                            programs=[dict(slug=k, name=k, url="https://example.org/" + k, cookie_days=30)
                                      for k in self.slugs],
                            license=dict(id="CC-BY-4.0", attribution="Klibon https://klibon.com/programs",
                                         url=klibon.BY))

        rule = self.work / "directory.json"
        checks.save_rule(rule, "directory", 1, dict(
            collection=dict(kind="klibon", scope={"catalog": "klibon"}, directory=True),
            rules={"event_types": ["first_observed"]}))
        db, state = self.work / "directory.db", self.work / "dir-state.json"
        with patch.dict(os.environ, RADAR_OFFLINE="0"), \
                patch("socket.socket", side_effect=AssertionError("network disabled")):
            first = checks.check(db, rule, state, self.work / "dir0.json", online=True, client=Fake(""))
            entry = self.state("dir-state.json")["rules"]["directory:1"]
            self.assertEqual(first["outcome"], "BASELINE")
            self.assertEqual(entry["sources"], ["klibon"])
            self.assertEqual(entry["members"], [])
            second = checks.check(db, rule, state, self.work / "dir1.json", online=True, client=Fake("a"))
            entry = self.state("dir-state.json")["rules"]["directory:1"]
            self.assertEqual(second["outcome"], "MATCH")
            self.assertIsNone(second["baseline_reason"])
            self.assertEqual(second["baseline"], [])
            self.assertEqual([(r["event"]["plan_id"], r["event"]["type"]) for r in second["new_events"]],
                             [("klibon:a", "first_observed")])
            self.assertEqual(second["event_counts"]["match"], 1)
            self.assertEqual(entry["sources"], ["klibon"])

    def test_null_batch_coverage_is_treated_as_unspecified(self):
        self.save_rule(file_spec(complete=False))
        write(self.work / "input-1.json", [demo()[0]])
        batch = dict(batch_id="null-coverage", source="demo", scope={"catalog": "all"}, scope_revision=1,
                     started_at=T1, completed_at=T1, outcome="SUCCESS",
                     list_coverage=None, detail_coverage=None)
        write(self.work / "batch.json", batch)
        report = self.check("input-1.json", batch="batch.json", output="out-1.json")
        self.assertEqual(report["outcome"], "BASELINE")
        self.assertEqual(report["absence"], {"state": "UNKNOWN", "ids": []})
        self.assertEqual(self.event_ids(report["baseline"]), [("demo:A", "first_observed", None)])
        self.assertEqual(self.state()["rules"]["watch:1"]["members"], ["demo:A"])


class FailuresAndConcurrency(CheckCase):
    def test_threshold_eleven_zero_hits_all_incomparable_and_failure_are_distinct(self):
        self.save_rule(file_spec(commission_up("11")))
        write(self.work / "input-1.json", demo()[:2])
        self.check("input-1.json", output="out-1.json")
        write(self.work / "input-2.json",
              [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30}), changed(demo()[2], T2)])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "NO_MATCH")
        self.assertEqual(len(second["new_events"]), 2)
        self.assertEqual([r["status"] for r in second["new_events"]], ["NO_MATCH", "NO_MATCH"])
        self.assertEqual(second["event_counts"], {"match": 0, "no_match": 2, "incomparable": 0,
                                                  "scope_review": 0, "total": 2})

        # All incomparable is its own outcome, not zero matches.
        self.save_rule(file_spec(commission_up("10")), name="inc", revision=1, filename="rule-inc.json")
        write(self.work / "inc-1.json", [demo()[0]])
        self.check("inc-1.json", output="inc-out-1.json", rule="rule-inc.json", db="inc.sqlite3", state="inc-state.json")
        write(self.work / "inc-2.json", [changed(demo()[0], T2, commission=None)])
        incomparable = self.check("inc-2.json", output="inc-out-2.json", rule="rule-inc.json", db="inc.sqlite3", state="inc-state.json")
        self.assertEqual(incomparable["outcome"], "INCOMPARABLE")
        self.assertEqual(len(incomparable["new_events"]), 1)
        self.assertEqual(incomparable["new_events"][0]["status"], "INCOMPARABLE")
        self.assertEqual(incomparable["new_events"][0]["event"]["reason"], "unknown")
        self.assertEqual(len(incomparable["evidence_insufficient"]), 1)
        self.assertEqual(incomparable["event_counts"], {"match": 0, "no_match": 0, "incomparable": 1,
                                                        "scope_review": 0, "total": 1})

        # A failed collection is reported separately and keeps the success position.
        state_before = (self.work / "state.json").read_bytes()
        (self.work / "broken.json").write_text("{broken", encoding="utf-8")
        failed = self.check("broken.json", output="out-3.json", code=3)
        self.assertEqual(failed["outcome"], "FAILED")
        self.assertEqual(failed["rule_name"], "watch")
        self.assertEqual(failed["rule_revision"], 1)
        self.assertEqual(failed["previous_success_at"], second["successful_at"])
        self.assertFalse(failed["success_position_advanced"])
        self.assertIn("JSON line 1", failed["failure"])
        self.assertEqual((self.work / "state.json").read_bytes(), state_before)
        self.assertFalse((self.work / "out-3.json").exists())
        self.assertFalse((self.work / "state.json.pending").exists())

    def test_collection_failure_retry_delivers_new_events_once(self):
        self.save_rule(file_spec(commission_up("10")))
        write(self.work / "input-1.json", [demo()[0]])
        first = self.check("input-1.json", output="out-1.json")
        state_before = (self.work / "state.json").read_bytes()

        (self.work / "invalid.json").write_text("not json", encoding="utf-8")
        failed = self.check("invalid.json", output="out-2.json", code=3)
        self.assertEqual(failed["outcome"], "FAILED")
        self.assertEqual(failed["previous_success_at"], first["successful_at"])
        self.assertEqual((self.work / "state.json").read_bytes(), state_before)
        self.assertFalse((self.work / "out-2.json").exists())

        write(self.work / "input-2.json",
              [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30}), changed(demo()[2], T2)])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertEqual(second["previous_success_at"], first["successful_at"])
        self.assertEqual(second["from_seq"], first["through_seq"])
        self.assertEqual(self.event_ids(second["new_events"]),
                         [("demo:A", "field_changed", "commission"), ("demo:C", "first_observed", None)])
        state_after = (self.work / "state.json").read_bytes()

        # Same output is refused; a new output path reports no duplicate delivery.
        refused = self.check("input-2.json", output="out-2.json", code=2)
        self.assertIn("check output already exists", refused)
        self.assertEqual((self.work / "state.json").read_bytes(), state_after)
        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["outcome"], "EMPTY_WINDOW")
        self.assertEqual(third["new_events"], [])
        self.assertEqual(third["event_counts"]["total"], 0)
        self.assertEqual(third["through_seq"], second["through_seq"])

    def test_report_write_failure_recovers_from_pending_without_duplicates(self):
        self.save_rule(file_spec(commission_up("10")))
        write(self.work / "input-1.json", [demo()[0]])
        first = self.check("input-1.json", output="out-1.json")
        state_before = (self.work / "state.json").read_bytes()

        write(self.work / "input-2.json", [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30})])
        failed = self.check("input-2.json", output="missing-dir/out-2.json", code=3)
        self.assertEqual(failed["outcome"], "FAILED")
        self.assertEqual(failed["previous_success_at"], first["successful_at"])
        self.assertEqual((self.work / "state.json").read_bytes(), state_before)
        self.assertFalse((self.work / "missing-dir" / "out-2.json").exists())
        pending_path = self.work / "state.json.pending"
        self.assertTrue(pending_path.exists())
        pending = json.loads(pending_path.read_text(encoding="utf-8"))
        self.assertEqual(pending["rule_key"], "watch:1")
        self.assertEqual(pending["output"], str((self.work / "missing-dir" / "out-2.json").resolve()))
        self.assertEqual(pending["report"]["outcome"], "MATCH")
        self.assertEqual(len(pending["report"]["new_events"]), 1)

        # Recovery publishes the pending report without re-reading the input snapshot.
        (self.work / "missing-dir").mkdir()
        (self.work / "input-2.json").unlink()
        recovered = self.check("input-2.json", output="missing-dir/out-2.json")
        self.assertEqual(recovered, pending["report"])
        self.assertFalse(pending_path.exists())
        self.assertTrue((self.work / "missing-dir" / "out-2.json").exists())
        entry = self.state()["rules"]["watch:1"]
        self.assertEqual(entry["last_seq"], recovered["through_seq"])
        self.assertEqual(entry["last_success_at"], recovered["successful_at"])

        # A later run cannot redeliver the same event.
        write(self.work / "input-2.json", [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30})])
        third = self.check("input-2.json", output="out-3.json")
        self.assertEqual(third["outcome"], "EMPTY_WINDOW")
        self.assertEqual(third["new_events"], [])
        self.assertEqual(third["through_seq"], recovered["through_seq"])

    def test_concurrent_process_is_rejected_and_recovers(self):
        self.save_rule(file_spec(commission_up("10")))
        write(self.work / "input-1.json", [demo()[0]])
        first = self.check("input-1.json", output="out-1.json")
        state_before = (self.work / "state.json").read_bytes()
        write(self.work / "input-2.json", [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30})])

        with open(self.work / "state.json.lock", "a+") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                failed = self.check("input-2.json", output="out-2.json", code=3)
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)
        self.assertEqual(failed["outcome"], "FAILED")
        self.assertEqual(failed["failure"], "check already running")
        self.assertEqual(failed["previous_success_at"], first["successful_at"])
        self.assertFalse(failed["success_position_advanced"])
        self.assertEqual((self.work / "state.json").read_bytes(), state_before)
        self.assertFalse((self.work / "out-2.json").exists())

        recovered = self.check("input-2.json", output="out-2.json")
        self.assertEqual(recovered["outcome"], "MATCH")
        self.assertEqual(len(recovered["new_events"]), 1)

    def test_database_plan_added_during_check_is_reported_not_baselined(self):
        from unittest.mock import patch
        from affiliate_radar import checks, store
        from affiliate_radar.model import normalize
        self.save_rule({"rules": {}, "collection": {"kind": "database"}})
        self.import_rows([demo()[0]], name="seed.json")
        db, rule, state = self.work / "work.sqlite3", self.work / "rule-watch-1.json", self.work / "state.json"
        first = checks.check(db, rule, state, self.work / "out-1.json")
        self.assertEqual(first["outcome"], "BASELINE")
        real_upgrade = checks.upgrade
        injected = []

        def upgrade_with_concurrent_import(path, backup):
            if not injected:
                injected.append(True)
                store.save(path, [normalize(dict(demo()[1], observed_at=T2))])
            return real_upgrade(path, backup)

        with patch.object(checks, "upgrade", upgrade_with_concurrent_import):
            second = checks.check(db, rule, state, self.work / "out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        self.assertEqual(self.event_ids(second["new_events"]), [("demo:B", "first_observed", None)])
        self.assertEqual(second["baseline"], [])
        third = checks.check(db, rule, state, self.work / "out-3.json")
        self.assertEqual(third["outcome"], "EMPTY_WINDOW")
        self.assertEqual(third["new_events"], [])
        self.assertEqual(third["baseline"], [])

    def test_file_plan_added_after_import_is_reported_when_it_enters_manifest(self):
        from unittest.mock import patch
        from affiliate_radar import checks, store
        from affiliate_radar.model import normalize
        self.save_rule(file_spec())
        write(self.work / "input-1.json", [demo()[0]])
        db, rule, state = self.work / "work.sqlite3", self.work / "rule-watch-1.json", self.work / "state.json"
        first = checks.check(db, rule, state, self.work / "out-1.json", input_path=self.work / "input-1.json")
        self.assertEqual(first["outcome"], "BASELINE")
        real_save = checks.save
        injected = []

        def save_with_concurrent_import(path, rows, **kwargs):
            result = real_save(path, rows, **kwargs)
            if not injected:
                injected.append(True)
                real_save(path, [normalize(dict(demo()[1], observed_at=T2))])
            return result

        with patch.object(checks, "save", save_with_concurrent_import):
            second = checks.check(db, rule, state, self.work / "out-2.json", input_path=self.work / "input-1.json")
        self.assertEqual(second["outcome"], "EMPTY_WINDOW")
        self.assertEqual(second["new_events"], [])
        self.assertEqual(second["through_seq"], first["through_seq"])
        write(self.work / "input-3.json", [demo()[0], dict(demo()[1], observed_at=T2)])
        third = checks.check(db, rule, state, self.work / "out-3.json", input_path=self.work / "input-3.json")
        self.assertEqual(third["outcome"], "MATCH")
        self.assertEqual(self.event_ids(third["new_events"]), [("demo:B", "first_observed", None)])
        self.assertEqual(third["baseline"], [])


class RuleVersions(CheckCase):
    def test_rule_revisions_are_isolated_and_immutable(self):
        self.save_rule(file_spec(commission_up("10")))
        write(self.work / "input-1.json", [demo()[0]])
        self.check("input-1.json", output="out-1.json")
        write(self.work / "input-2.json", [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30})])
        second = self.check("input-2.json", output="out-2.json")
        self.assertEqual(second["outcome"], "MATCH")
        entry_v1 = self.state()["rules"]["watch:1"]

        self.save_rule(file_spec(commission_up("11")), name="watch", revision=2, filename="rule-watch-2.json")
        baseline_v2 = self.check("input-2.json", output="v2-out-1.json", rule="rule-watch-2.json")
        self.assertEqual(baseline_v2["outcome"], "BASELINE")
        self.assertEqual(baseline_v2["baseline_reason"], "first_check")
        self.assertEqual(len(baseline_v2["baseline"]), 2)
        self.assertEqual(self.state()["rules"]["watch:1"], entry_v1)

        self.import_rows([changed(demo()[0], T3, commission={"mode": "percent", "amount": 40})], name="t3.json")
        v1 = self.check("input-2.json", output="out-3.json")
        self.assertEqual(v1["outcome"], "MATCH")
        self.assertEqual(len(v1["new_events"]), 1)
        self.assertEqual(v1["new_events"][0]["event"]["delta"], "10")
        self.assertEqual(v1["new_events"][0]["status"], "MATCH")
        v2 = self.check("input-2.json", output="v2-out-2.json", rule="rule-watch-2.json")
        self.assertEqual(v2["outcome"], "NO_MATCH")
        self.assertEqual(len(v2["new_events"]), 1)
        self.assertEqual(v2["new_events"][0]["event"]["delta"], "10")
        self.assertEqual(v2["new_events"][0]["status"], "NO_MATCH")
        self.assertEqual(v2["event_counts"]["match"], 0)
        state = self.state()
        self.assertTrue(state["rules"]["watch:1"]["matched"][v1["new_events"][0]["event_id"]])
        self.assertFalse(state["rules"]["watch:2"]["matched"][v2["new_events"][0]["event_id"]])
        self.assertEqual(self.check("input-2.json", output="out-4.json")["outcome"], "EMPTY_WINDOW")

        # Immutable saved rules: no overwrite, tamper detection, no silent change under the same version.
        refused = self.call("rule-save", "--name", "watch", "--revision", "1", "--input", self.path("spec-watch-1.json"),
                            "--output", self.path("rule-watch-1.json"), code=2)
        self.assertIn("already exists", refused)
        tampered = json.loads((self.work / "rule-watch-1.json").read_text(encoding="utf-8"))
        tampered["rules"]["minimum"] = "9"
        write(self.work / "rule-tampered.json", tampered)
        message = self.check("input-2.json", output="tampered.json", rule="rule-tampered.json", code=2)
        self.assertIn("saved rule fingerprint", message)
        self.save_rule(file_spec(commission_up("99")), name="watch", revision=1, filename="rule-fake-1.json")
        state_before = (self.work / "state.json").read_bytes()
        failed = self.check("input-2.json", output="fake.json", rule="rule-fake-1.json", code=3)
        self.assertEqual(failed["outcome"], "FAILED")
        self.assertEqual(failed["failure"], "saved rule changed without new revision")
        self.assertEqual((self.work / "state.json").read_bytes(), state_before)

    def test_rule_save_and_check_argument_validation(self):
        bad = self.call("rule-save", "--name", "bad", "--revision", "1",
                        "--input", self.path("missing.json"), "--output", self.path("rule-bad.json"), code=2)
        self.assertIn("unreadable check configuration", bad)
        write(self.work / "bad-spec.json", {"rules": {}, "collection": {"kind": "other", "scope": {"x": 1}}})
        bad = self.call("rule-save", "--name", "bad", "--revision", "1", "--input", self.path("bad-spec.json"),
                        "--output", self.path("rule-bad.json"), code=2)
        self.assertIn("check collection kind", bad)
        self.assertFalse((self.work / "rule-bad.json").exists())
        self.save_rule(file_spec())
        write(self.work / "input-1.json", [demo()[0]])
        missing_input = self.call("--db", self.path("work.sqlite3"), "check", "--rule", self.path("rule-watch-1.json"),
                                  "--state", self.path("state.json"), "--output", self.path("out.json"), code=2)
        self.assertIn("file rule requires input", missing_input)
        conflict = self.call("--db", self.path("work.sqlite3"), "check", "--rule", self.path("rule-watch-1.json"),
                             "--state", self.path("state.json"), "--output", self.path("state.json"),
                             "--input", self.path("input-1.json"), code=2)
        self.assertIn("report path conflicts", conflict)

    def test_klibon_rule_requires_online_and_offline_makes_no_request(self):
        spec = {"rules": {}, "collection": {"kind": "klibon", "scope": {"directory": "all"},
                                            "directory": True, "page_size": 10, "scope_revision": 1}}
        self.save_rule(spec, name="online", revision=1, filename="rule-online.json")
        refused = self.check(None, output="out-1.json", rule="rule-online.json", code=3)
        self.assertEqual(refused["outcome"], "FAILED")
        self.assertEqual(refused["failure"], "Klibon requires explicit --online for this check")
        self.assertFalse((self.work / "out-1.json").exists())

        offline = self.check(None, output="out-2.json", rule="rule-online.json", code=3, extra=("--online",))
        self.assertEqual(offline["outcome"], "FAILED")
        self.assertEqual(offline["collection_failures"][0]["failure"]["reason"], "offline mode")
        self.assertEqual(offline["collection_failures"][0]["requests"], 0)
        self.assertFalse((self.work / "out-2.json").exists())
        self.assertFalse((self.work / "state.json").exists())

        self.save_rule(file_spec())
        write(self.work / "input-1.json", [demo()[0]])
        misuse = self.check("input-1.json", output="out-3.json", rule="rule-watch-1.json", code=2,
                            extra=("--online",))
        self.assertIn("online requires Klibon rule", misuse)


class InputErrors(CheckCase):
    def test_extreme_decimal_is_reported_as_input_error(self):
        write(self.work / "bad.json", [demo()[0]])
        bad = self.work / "bad.json"
        bad.write_text(bad.read_text(encoding="utf-8").replace(
            '"amount": 20', '"amount": 1e999999999999999999999', 1), encoding="utf-8")
        imported = self.call("--db", self.path("numeric.sqlite3"), "import", self.path("bad.json"), code=2)
        self.assertIn("import:", imported)
        self.assertFalse((self.work / "numeric.sqlite3").exists())
        self.save_rule(file_spec())
        failed = self.check("bad.json", output="out.json", db="numeric.sqlite3", code=3)
        self.assertEqual(failed["outcome"], "FAILED")
        self.assertFalse((self.work / "out.json").exists())


class LegacyDatabase(CheckCase):
    def test_check_upgrades_legacy_database_with_backup_and_baselines(self):
        import sqlite3
        from affiliate_radar.model import canonical, normalize
        db_path = self.work / "legacy.sqlite3"
        row = normalize(demo()[0])
        body = canonical(row)
        with sqlite3.connect(db_path) as conn:
            conn.execute("CREATE TABLE plans(id TEXT PRIMARY KEY, merchant TEXT NOT NULL, channel TEXT, market TEXT)")
            conn.execute("CREATE TABLE observations(id TEXT REFERENCES plans(id), observed_at TEXT, body TEXT, "
                         "PRIMARY KEY(id,observed_at,body)) WITHOUT ROWID")
            conn.execute("INSERT INTO plans VALUES (?,?,?,?)", ("demo:A", "Pine", "N1", "US"))
            conn.execute("INSERT INTO observations VALUES (?,?,?)", ("demo:A", row["observed_at"], body))
        self.save_rule({"rules": {}, "collection": {"kind": "database"}})
        report = self.check(None, output="out-1.json", db="legacy.sqlite3")
        self.assertEqual(report["outcome"], "BASELINE")
        self.assertEqual(self.event_ids(report["baseline"]), [("demo:A", "first_observed", None)])
        backups = list(self.work.glob("legacy.sqlite3.check-backup-*"))
        self.assertEqual(len(backups), 1)
        with sqlite3.connect(backups[0]) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT body FROM observations").fetchone()[0], body)
        with sqlite3.connect(db_path) as conn:
            with self.subTest(check="stored schema"):
                self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 4)
            self.assertEqual(conn.execute("SELECT body FROM observations").fetchone()[0], body)
        second = self.check(None, output="out-2.json", db="legacy.sqlite3")
        self.assertEqual(second["outcome"], "EMPTY_WINDOW")
        self.assertEqual(second["new_events"], [])

    def test_already_v3_database_missing_revisions_is_healed_before_baseline(self):
        import sqlite3
        from affiliate_radar import store
        from affiliate_radar.model import normalize
        db_path = self.work / "oldv3.sqlite3"
        records = list(map(normalize, demo()))
        store.save(db_path, records)
        # Simulate an older build that upgraded a legacy database but only replayed one plan.
        with sqlite3.connect(db_path) as conn:
            legacy_layout(conn)
            conn.execute("DELETE FROM signal_revisions WHERE plan_id != ?", ("demo:A",))
            conn.execute("UPDATE sqlite_sequence SET seq=1 WHERE name='signal_revisions'")
        self.save_rule({"rules": {}, "collection": {"kind": "database"}})
        first = self.check(None, output="out-1.json", db="oldv3.sqlite3")
        self.assertEqual(first["outcome"], "BASELINE")
        self.assertEqual(sorted({r["event"]["plan_id"] for r in first["baseline"]}),
                         ["demo:A", "demo:B", "demo:C", "demo:D", "demo:E"])
        self.assertEqual(len(list(self.work.glob("oldv3.sqlite3.check-backup-*"))), 1)
        write(self.work / "all.json", demo())
        self.call("--db", self.path("oldv3.sqlite3"), "import", self.path("all.json"))
        second = self.check(None, output="out-2.json", db="oldv3.sqlite3")
        self.assertEqual(second["outcome"], "EMPTY_WINDOW")
        self.assertEqual(second["new_events"], [])
        self.assertEqual(second["historical_revisions"], [])
        self.assertEqual(len(list(self.work.glob("oldv3.sqlite3.check-backup-*"))), 1)

    def test_import_auto_upgrade_backfills_all_plans_before_check(self):
        from tests.test_history import legacy
        from affiliate_radar.model import normalize
        legacy(self.work / "legacy.sqlite3", list(map(normalize, demo())))
        changed_row = dict(demo()[0], observed_at=T2, commission={"mode": "percent", "amount": 30})
        write(self.work / "one.json", [changed_row])
        self.call("--db", self.path("legacy.sqlite3"), "import", self.path("one.json"))
        self.save_rule({"rules": {}, "collection": {"kind": "database"}})
        first = self.check(None, output="out-1.json", db="legacy.sqlite3")
        self.assertEqual(first["outcome"], "BASELINE")
        self.assertEqual(sorted({r["event"]["plan_id"] for r in first["baseline"]}),
                         ["demo:A", "demo:B", "demo:C", "demo:D", "demo:E"])
        # Replaying every legacy row must not turn backfilled history into new hits.
        write(self.work / "all.json", demo())
        self.call("--db", self.path("legacy.sqlite3"), "import", self.path("all.json"))
        second = self.check(None, output="out-2.json", db="legacy.sqlite3")
        self.assertEqual(second["outcome"], "EMPTY_WINDOW")
        self.assertEqual(second["new_events"], [])
        self.assertEqual(second["historical_revisions"], [])


class CronExample(CheckCase):
    def test_cron_script_runs_single_shot_offline_and_propagates_failure(self):
        script = ROOT / "examples" / "check-cron.sh"
        self.assertTrue(script.exists())
        self.assertTrue(os.access(script, os.X_OK))
        shim = self.work / "radar-shim"
        shim.write_text(
            "#!/bin/sh\n"
            f'exec "{sys.executable}" -c "from affiliate_radar.cli import main; raise SystemExit(main())" "$@"\n',
            encoding="utf-8")
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.save_rule(file_spec(commission_up("10")))
        write(self.work / "input-1.json", [demo()[0]])
        home = self.work / "cron-home"
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), RADAR_CMD=str(shim),
                   RADAR_HOME=str(home), RADAR_DB=str(self.work / "work.sqlite3"),
                   RADAR_RULE=self.path("rule-watch-1.json"), RADAR_STATE=self.path("state.json"),
                   RADAR_INPUT=self.path("input-1.json"))
        env.pop("RADAR_OFFLINE", None)
        first = subprocess.run([str(script)], env=env, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        first_report = Path(first.stdout.strip())
        self.assertTrue(first_report.exists())
        self.assertEqual(json.loads(first_report.read_text(encoding="utf-8"))["outcome"], "BASELINE")
        self.assertTrue((home / "logs" / "check.log").exists())

        write(self.work / "input-2.json", [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30})])
        env["RADAR_INPUT"] = self.path("input-2.json")
        second = subprocess.run([str(script)], env=env, capture_output=True, text=True)
        self.assertEqual(second.returncode, 0, second.stderr)
        second_report = Path(second.stdout.strip())
        self.assertNotEqual(second_report, first_report)
        report = json.loads(second_report.read_text(encoding="utf-8"))
        self.assertEqual(report["outcome"], "MATCH")
        self.assertEqual(len(report["new_events"]), 1)
        state = self.state()
        self.assertEqual(state["rules"]["watch:1"]["last_seq"], report["through_seq"])
        self.assertFalse((self.work / "state.json.pending").exists())
        self.assertEqual(sorted(p.name for p in (home / "reports").iterdir()),
                         sorted([first_report.name, second_report.name]))

        # Failure propagates as a nonzero exit and leaves the success position unchanged.
        state_before = (self.work / "state.json").read_bytes()
        (self.work / "broken.json").write_text("{broken", encoding="utf-8")
        env["RADAR_INPUT"] = self.path("broken.json")
        failed = subprocess.run([str(script)], env=env, capture_output=True, text=True)
        self.assertEqual(failed.returncode, 3)
        self.assertIn("check failed with exit 3", failed.stderr)
        log = (home / "logs" / "check.log").read_text(encoding="utf-8")
        self.assertIn('"outcome":"FAILED"', log)
        self.assertEqual((self.work / "state.json").read_bytes(), state_before)
        self.assertEqual(len(list((home / "reports").iterdir())), 2)
        self.assertEqual(sorted(p.name for p in home.iterdir()), ["logs", "reports"])

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores directory permissions")
    def test_cron_script_recovers_pending_report_after_write_failure(self):
        script = ROOT / "examples" / "check-cron.sh"
        shim = self.work / "radar-shim"
        shim.write_text(
            "#!/bin/sh\n"
            f'exec "{sys.executable}" -c "from affiliate_radar.cli import main; raise SystemExit(main())" "$@"\n',
            encoding="utf-8")
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.save_rule(file_spec(commission_up("10")))
        write(self.work / "input-1.json", [demo()[0]])
        home = self.work / "cron-home"
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), RADAR_CMD=str(shim),
                   RADAR_PYTHON=sys.executable,
                   RADAR_HOME=str(home), RADAR_DB=str(self.work / "work.sqlite3"),
                   RADAR_RULE=self.path("rule-watch-1.json"), RADAR_STATE=self.path("state.json"),
                   RADAR_INPUT=self.path("input-1.json"))
        env.pop("RADAR_OFFLINE", None)
        first = subprocess.run([str(script)], env=env, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        write(self.work / "input-2.json", [changed(demo()[0], T2, commission={"mode": "percent", "amount": 30})])
        env["RADAR_INPUT"] = self.path("input-2.json")
        reports = home / "reports"
        reports.chmod(0o555)
        try:
            failed = subprocess.run([str(script)], env=env, capture_output=True, text=True)
        finally:
            reports.chmod(0o755)
        self.assertEqual(failed.returncode, 3)
        pending_path = self.work / "state.json.pending"
        self.assertTrue(pending_path.exists())
        pending = json.loads(pending_path.read_text(encoding="utf-8"))
        self.assertTrue(pending["output"].startswith(str(reports.resolve())))
        state_before = (self.work / "state.json").read_bytes()
        recovered = subprocess.run([str(script)], env=env, capture_output=True, text=True)
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(Path(recovered.stdout.strip()), Path(pending["output"]))
        report = json.loads(Path(pending["output"]).read_text(encoding="utf-8"))
        self.assertEqual(report["outcome"], "MATCH")
        self.assertEqual(len(report["new_events"]), 1)
        self.assertFalse(pending_path.exists())
        self.assertEqual(len(list(reports.iterdir())), 2)
        self.assertNotEqual((self.work / "state.json").read_bytes(), state_before)
        self.assertEqual(self.state()["rules"]["watch:1"]["last_seq"], report["through_seq"])
