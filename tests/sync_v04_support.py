"""Black-box CLI runner and independent SQLite/JSON checks for sync v0.4."""
from contextlib import closing
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from tests import sync_v04_fixtures as f

ROOT = Path(__file__).resolve().parents[1]
WORKER = Path(__file__).with_name("sync_v04_worker.py")
LAUNCH = "import runpy,sys; script=sys.argv.pop(1); runpy.run_path(script,run_name='__main__')"
CHANNELS = (f.K, f.O)
ATTEMPT_KEYS = frozenset("""run_id attempt_id batch_id source_version scope scope_revision started_at finished_at
observed_at outcome requests bytes total received unique inserted duplicates conflicts list_complete detail_requested
field_coverage absent_ids http failure""".split())


def rows(db, sql, args=()):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        return conn.execute(sql, args).fetchall()


def manifest(work):
    """Logical working paths and exact bytes, including sidecars and empty locks."""
    return {str(path.relative_to(work)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in work.rglob("*") if path.is_file()}


def read_json(text):
    return json.loads(text, parse_float=Decimal)


class Scenario:
    def __init__(self, test, path):
        self.test = test
        self.work = path / "work"
        self.work.mkdir(parents=True)
        self.control = path / "control"
        self.control.mkdir()
        self.db = self.work / "D"
        self.index = 0

    def input(self, name, data):
        path = self.work / name
        path.write_text(f.encode(data), encoding="utf-8")
        return path

    def start(self, *args, wire=(), at=f.T1, offline=False, grant="default", hook=None,
              entry="legacy", product=None, db=None):
        self.index += 1
        spec, trace = (self.control / f"{self.index}.{suffix}" for suffix in ("script", "trace"))
        spec.write_text(f.encode(dict(wire=list(wire), at=at, grant=grant, hook=hook or {})), encoding="utf-8")
        argv = args if entry in ("guard", "transport", "grant") else ("--db", db or self.db, *args)
        process = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", LAUNCH, str(WORKER), str(spec),
                                    str(trace), str(product or self.test.source), str(entry), *map(str, argv)],
                                   cwd=ROOT if entry == "module" else self.work,
                                   env={"PATH": os.defpath, "TZ": "UTC", "RADAR_OFFLINE": str(int(offline))},
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.test.addCleanup(self.reap, process)
        return process, trace

    @staticmethod
    def reap(process):
        if process.poll() is None:
            process.kill()
        process.communicate()

    def finish(self, handle, *, allow_guard=False):
        process, trace_path = handle
        stdout, stderr = process.communicate(timeout=25)
        if not trace_path.is_file():
            raise RuntimeError(f"worker produced no trace ({process.returncode}): {stderr}")
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        if trace["deviations"] or (trace["denials"] and not allow_guard) or "Traceback (most recent call last)" in stderr:
            raise RuntimeError(f"worker or isolation failure ({process.returncode}): {stderr}; {trace}")
        return process.returncode, stdout, stderr, trace

    def call(self, *args, code=0, expected_calls=None, allow_guard=False, **options):
        result = self.finish(self.start(*args, **options), allow_guard=allow_guard)
        rc, out, err, trace = result
        if rc != code:
            prefix = ""
            if rc == 1 and "No module named affiliate_radar.__main__" in err:
                prefix = "RED, module entry point is absent. "
            elif rc == 2 and "radar: invalid arguments" in err and args[:1] == ("sync",):
                prefix = "CLI rejected the proposed sync command. "
            self.test.fail(f"{prefix}{' '.join(map(str, args))}: expected exit {code}, got {rc}; {err.strip()}")
        if expected_calls is not None:
            self.requests(trace, expected_calls)
        return out, err, trace

    def requests(self, trace, expected):
        calls = trace["calls"]
        self.test.assertEqual([call["url"] for call in calls], list(expected))
        fora = {f.K: [], f.O: []}
        for call in calls:
            with self.test.subTest(url=call["url"], requested_at=call["requested_at"]):
                self.test.assertEqual((call["method"], call["timeout"]), ("GET", 15))
                self.test.assertLessEqual(call["read_bytes"], 8_000_001)
                ban = {"authorization", "cookie", "proxy-authorization"}
                self.test.assertFalse(ban.intersection(call["headers"]))
                if call["url"] == f.O_URL:
                    self.test.assertEqual(call["headers"].get("api-version"), "1")
                    fora[f.O].append(call)
                else:
                    fora[f.K].append(call)
        from datetime import datetime
        for source_calls in fora.values():
            times = [datetime.fromisoformat(call["requested_at"]) for call in source_calls]
            for left, right in zip(times, times[1:]):
                self.test.assertGreaterEqual((right - left).total_seconds(), 0.51)

    def cli(self, *args, code=0, wire=(), expected_calls=None, **options):
        expected = [entry["url"] for entry in wire] if expected_calls is None else expected_calls
        out, err, trace = self.call(*args, code=code, expected_calls=expected, wire=wire, **options)
        if code == 0:
            self.test.assertEqual(err, "")
        if not out:
            return None
        try:
            return read_json(out)
        except ValueError as exc:
            raise AssertionError(f"CLI did not output one JSON object for {args!r}") from exc

    def import_rows(self, *records, entry="legacy"):
        path = self.input("import.json", list(records))
        return self.cli("import", path, entry=entry, offline=True)

    def schema(self):
        return rows(self.db, "PRAGMA user_version"), rows(self.db, "SELECT value FROM schema_meta WHERE key='revision_rule'")

    def counts(self):
        return tuple(rows(self.db, "SELECT count(*) FROM " + table)[0][0]
                     for table in ("collection_batches", "observations", "signal_revisions"))

    def facts(self):
        return {table: rows(self.db, "SELECT * FROM " + table + " ORDER BY 1,2") for table in
                ("plans", "observations", "collection_batches", "batch_observations", "observation_occurrences",
                 "observation_evidence", "signal_revisions", "attribution_reviews")}

    def events(self, *args, **kwargs):
        return [row["event"] for row in self.cli("events", *args, offline=True, **kwargs)["rows"]]

    def latest(self, plan_id, **kwargs):
        point, = self.cli("history", "--id", plan_id, offline=True, **kwargs)["rows"][-1:]
        version, = point["versions"]
        return version

    def status(self, *, at=f.T1, grant="default", code=0, db=None):
        before = manifest(self.work)
        report = self.cli("sync", "--status", offline=True, at=at, grant=grant, code=code, db=db)
        self.test.assertEqual(manifest(self.work), before)
        if code == 0:
            self.report(report, "status", at)
        return report

    def sync(self, source=None, *, outcome="SUCCESS", at=f.T1, grant="default", wire=(), expected_calls=None,
             hook=None):
        code = 0 if outcome == "SUCCESS" else 3
        command = ["sync", "--source", source] if source else ["sync"]
        calls = [entry["url"] for entry in wire] if expected_calls is None else expected_calls
        out, err, trace = self.call(*command, code=code, expected_calls=calls,
                                    at=at, grant=grant, wire=wire, hook=hook)
        if code == 0:
            self.test.assertEqual(err, "")
        self.test.assertNotIn("synthetic status", err)
        self.test.assertNotIn("guard-secret", err)
        report = read_json(out)
        self.report(report, "sync")
        self.test.assertEqual(report["outcome"], outcome)
        if source:
            self.test.assertEqual(report["selected"], [source])
        if hook:
            self.test.assertEqual(trace["hits"], [hook["point"]])
        return report, trace

    def report(self, report, mode, at=None):
        self.test.assertIsInstance(report, dict)
        self.test.assertEqual((report["format_version"], report["mode"]), (1, mode))
        self.test.assertRegex(report["as_of"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$")
        if at:
            self.test.assertEqual(report["as_of"], at)
        self.test.assertEqual([source["source"] for source in report["sources"]], list(CHANNELS))
        self.test.assertEqual([source["plan_source"] for source in report["sources"]], [f.K, "openaffiliate-api"])
        if report["outcome"] != "NEVER":
            self.test.assertIsNotNone(report["run_id"])
        for source in report["sources"]:
            self.test.assertTrue({"enabled", "disabled_reason", "result", "skip_reason", "last_attempt",
                                  "last_success", "stale"} <= source.keys())
            self.test.assertIs(type(source["enabled"]), bool)
            for attempt in (source["last_attempt"], source["last_success"]):
                if attempt is not None:
                    self.test.assertTrue(ATTEMPT_KEYS <= attempt.keys(), ATTEMPT_KEYS - attempt.keys())
                    self.test.assertEqual((attempt["scope"], attempt["scope_revision"]), ("directory", 1))
                    self.test.assertTrue(attempt["attempt_id"])

    def success(self, report, channel, ids, at, *, trace=None, inserted=None, absent=None, pages=None):
        source = source_of(report, channel)
        attempt = source["last_success"]
        self.test.assertEqual(source["result"], "SUCCESS")
        self.test.assertEqual(source["last_attempt"], attempt)
        version = "api-v1" if channel == f.O else "v1"
        self.test.assertEqual(attempt["run_id"], report["run_id"])
        self.test.assertEqual(attempt["source_version"], version)
        self.test.assertEqual(attempt["observed_at"], at)
        self.test.assertEqual(attempt["outcome"], "SUCCESS")
        self.test.assertEqual([attempt[key] for key in ("total", "received", "unique")], [len(ids)] * 3)
        inserted = len(ids) if inserted is None else inserted
        self.test.assertEqual((attempt["inserted"], attempt["duplicates"], attempt["detail_requested"]),
                              (inserted, len(ids) - inserted, 0))
        self.test.assertIs(attempt["list_complete"], True)
        self.test.assertIsNone(attempt["failure"])
        self.test.assertEqual(attempt["absent_ids"], absent)
        batch_id = attempt["batch_id"]
        self.test.assertTrue(batch_id and attempt["attempt_id"] != batch_id)
        (record,), = rows(self.db, "SELECT body FROM collection_batches WHERE batch_id=?", (batch_id,))
        batch = json.loads(record)
        self.test.assertEqual((batch["batch_id"], batch["attempt_id"], batch["completed_at"], batch["source_version"]),
                              (batch_id, attempt["attempt_id"], at, version))
        self.test.assertEqual(batch["list_coverage"]["ids"], [plan_id.split(":", 1)[1] for plan_id in ids])
        self.test.assertEqual(batch["detail_coverage"]["ids"], [])
        self.test.assertEqual(batch["field_coverage"]["detail"], [])
        self.test.assertEqual(attempt["field_coverage"], batch["field_coverage"])
        if pages is not None:
            self.test.assertEqual(batch["list_coverage"]["pages"], pages)
        self.test.assertEqual(rows(self.db, "SELECT id,observed_at FROM batch_observations WHERE batch_id=? ORDER BY id",
                                   (batch_id,)), [(plan_id, at) for plan_id in ids])
        if trace is not None:
            self.http(attempt, trace, channel)
        return attempt, batch

    def http(self, attempt, trace, channel):
        calls = [call for call in trace["calls"] if (channel == f.O) == (call["url"] == f.O_URL)]
        self.test.assertEqual(attempt["requests"], len(calls))
        self.test.assertEqual(attempt["bytes"], sum(call["read_bytes"] for call in calls))
        self.test.assertEqual(len(attempt["http"]), len(calls))
        for evidence, call in zip(attempt["http"], calls):
            self.test.assertEqual(tuple(evidence[key] for key in ("requested_at", "received_at", "status")),
                                  tuple(call[key] for key in ("requested_at", "received_at", "status")))
            self.test.assertEqual(evidence["bytes"], call["read_bytes"] if call["status"] is not None else None)
            self.test.assertTrue({"offset", "api_version", "date", "age", "ttl", "freshness"} <= evidence.keys())

    def failed(self, report, channel, *, stage=None, counts=None, last_success=None, trace=None):
        source = source_of(report, channel)
        self.test.assertEqual(source["result"], "FAILED")
        self.test.assertEqual(source["last_success"], last_success)
        attempt = source["last_attempt"]
        self.test.assertEqual(attempt["outcome"], "FAILED")
        self.test.assertEqual(attempt["run_id"], report["run_id"])
        self.test.assertEqual((attempt["batch_id"], attempt["observed_at"], attempt["field_coverage"],
                               attempt["absent_ids"], attempt["conflicts"]), (None,) * 5)
        self.test.assertEqual((attempt["inserted"], attempt["duplicates"], attempt["list_complete"]), (0, 0, False))
        failure = attempt["failure"]
        self.test.assertEqual(set(failure), {"stage", "code", "offset"})
        self.test.assertRegex(failure["code"], r"^[a-zA-Z0-9_-]+$")
        if stage:
            self.test.assertEqual(failure["stage"], stage)
        if counts is not None:
            self.test.assertEqual(tuple(attempt[key] for key in ("total", "received", "unique")), counts)
        if trace is not None:
            self.http(attempt, trace, channel)
        return attempt

    def never(self, report):
        self.test.assertEqual((report["outcome"], report["run_id"], report["selected"]), ("NEVER", None, []))
        for source in report["sources"]:
            self.test.assertEqual((source["result"], source["last_attempt"], source["last_success"], source["stale"]),
                                  ("NEVER", None, None, None))


def source_of(report, channel):
    source, = [source for source in report["sources"] if source["source"] == channel]
    return source


def csv_records(path):
    import csv
    with path.open(encoding="utf-8", newline="") as inp:
        return list(csv.DictReader(inp))


class SyncCase(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="radar-sync-v04-")
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.num = 0
        self.source = self.folder / "src"
        self.source.mkdir()
        (self.source / "affiliate_radar").symlink_to(ROOT / "src" / "affiliate_radar", target_is_directory=True)

    def scenario(self):
        self.num += 1
        return Scenario(self, self.folder / str(self.num))

    def install(self):
        """Build from the same checkout with the local build tools and no index."""
        build = self.folder / "project"
        build.mkdir()
        for name in ("pyproject.toml", "LICENSE"):
            shutil.copyfile(ROOT / name, build / name)
        shutil.copytree(ROOT / "src" / "affiliate_radar", build / "src" / "affiliate_radar",
                        ignore=shutil.ignore_patterns("__pycache__"))
        install_root = self.folder / "site"
        run = subprocess.run([sys.executable, "-B", "-m", "pip", "--isolated", "--disable-pip-version-check",
                              "install", "--no-index", "--no-deps", "--no-build-isolation", "--no-compile",
                              "--no-cache-dir", "--target", str(install_root), str(build)],
                             env={"PATH": os.defpath, "TZ": "UTC"}, capture_output=True, text=True, timeout=45)
        if run.returncode or not (install_root / "bin" / "radar").is_file():
            raise RuntimeError(f"offline console install failed; local pip/setuptools>=77/wheel required: {run.stderr}")
        return dict(entry=install_root / "bin" / "radar", product=install_root)
