"""AC-68: the single-shot daily sync script in a scheduler-like environment."""
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys
import time

from tests import sync_v04_fixtures as f
from tests.sync_v04_support import LAUNCH, ROOT, WORKER, Scenario, SyncCase, manifest, source_of

SCRIPT = ROOT / "examples" / "sync-daily.sh"
CRON = ROOT / "examples" / "affiliate-radar-sync.cron"
PLIST = ROOT / "examples" / "com.affiliateradar.daily-sync.plist"
CONFIG = ("RADAR_PYTHON", "RADAR_SRC", "RADAR_DB", "RADAR_LOG_DIR")


class Daily(Scenario):
    """Scenario whose RADAR_PYTHON is the sealed synthetic worker behind a shim."""

    def __init__(self, test, path):
        super().__init__(test, path)
        self.elsewhere = path / "elsewhere"
        self.elsewhere.mkdir()
        self.logs = self.control / "logs"
        self.shim = self.control / "python-shim"
        launch = LAUNCH.replace('"', '\\"')
        self.shim.write_text(
            "#!/bin/sh\n"
            "shift 3\n"
            f'exec "{sys.executable}" -I -S -B -c "{launch}" '
            f'"{WORKER}" "$RADAR_TEST_SPEC" "$RADAR_TEST_TRACE" "$RADAR_TEST_PRODUCT" module "$@"\n',
            encoding="utf-8")
        self.shim.chmod(self.shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def prepare(self, wire=(), at=f.T1, hook=None, grant="default"):
        self.index += 1
        spec, trace = (self.control / f"{self.index}.{suffix}" for suffix in ("script", "trace"))
        spec.write_text(f.encode(dict(wire=list(wire), at=at, grant=grant, hook=hook or {})), encoding="utf-8")
        return spec, trace

    def env(self, spec, trace):
        # Minimal, non-interactive environment: no HOME, no inherited RADAR_*, fixed PATH.
        return {"PATH": "/usr/bin:/bin", "TZ": "UTC", "RADAR_PYTHON": str(self.shim),
                "RADAR_SRC": str(self.test.source), "RADAR_DB": str(self.db),
                "RADAR_LOG_DIR": str(self.logs), "RADAR_TEST_SPEC": str(spec),
                "RADAR_TEST_TRACE": str(trace), "RADAR_TEST_PRODUCT": str(self.test.source)}

    def popen(self, spec, trace, env=None):
        process = subprocess.Popen(["/bin/sh", str(SCRIPT)], cwd=self.elsewhere, env=env or self.env(spec, trace),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.test.addCleanup(self.reap, process)
        return process

    def run(self, spec, trace, env=None, ran=True):
        process = self.popen(spec, trace, env=env)
        stdout, stderr = process.communicate(timeout=25)
        self.test.assertNotIn("Traceback (most recent call last)", stderr)
        self.test.assertEqual(stdout, "")
        return process.returncode, stderr, (self.read_trace(trace) if ran else None)

    def log_count(self):
        return len(self.log_files())

    def read_trace(self, trace):
        self.test.assertTrue(trace.is_file(), "worker produced no trace")
        data = json.loads(trace.read_text(encoding="utf-8"))
        self.test.assertEqual((data["deviations"], data["denials"]), ([], []))
        return data

    def log_files(self):
        return sorted(self.logs.glob("sync-*.log")) if self.logs.exists() else []

    def read_log(self, path):
        lines = path.read_text(encoding="utf-8").splitlines()
        self.test.assertTrue(lines[0].startswith("started_at=") and lines[-2].startswith("finished_at=")
                             and lines[-1].startswith("exit_code="), lines)
        # The script stamps its own wall clock; only the report follows the frozen clock.
        stamp = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        started, finished = lines[0].split("=", 1)[1], lines[-2].split("=", 1)[1]
        self.test.assertRegex(started, stamp)
        self.test.assertRegex(finished, stamp)
        self.test.assertLessEqual(started, finished)
        middle = lines[1:-2]
        reports = [json.loads(row) for row in middle if row.startswith("{")]
        self.test.assertLessEqual(len(reports), 1)
        diagnostics = [row for row in middle if not row.startswith("{")]
        return dict(started_at=started, finished_at=finished, exit_code=int(lines[-1].split("=", 1)[1]),
                    report=reports[0] if reports else None, diagnostics=diagnostics, lines=lines)


class SyncDaily(SyncCase):
    def scenario(self):
        self.num += 1
        return Daily(self, self.folder / str(self.num))

    def saved_rule(self, s, at):
        """A saved database rule and its state that the sync entry must never touch."""
        rule_input = s.input("rule-input.json", f.UP_RULE)
        rule, state = s.work / "rule.json", s.work / "rule-state.json"
        s.cli("rule-save", "--name", "commission", "--revision", "1", "--input", rule_input, "--output", rule,
              offline=True, at=at, wire=[], expected_calls=[])
        s.cli("check", "--rule", rule, "--state", state, "--output", s.work / "rule-report.json", offline=True,
              at=at, wire=[], expected_calls=[])
        return rule, state

    def test_examples_are_absolute_single_shot_and_not_installed(self):
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        body = SCRIPT.read_text(encoding="utf-8").split("set -u", 1)[1]
        for forbidden in ("launchctl", "crontab", "nohup", "disown"):
            self.assertNotIn(forbidden, body)
        self.assertIsNone(re.search(r"&\s*(#.*)?$", body), "no background job in the script")
        cron = CRON.read_text(encoding="utf-8")
        line, = [row for row in cron.splitlines() if row[:1].isdigit()]
        fields = line.split()
        self.assertEqual(fields[:5], ["30", "7", "*", "*", "*"])
        env = " ".join(fields[5:-1])
        for name in CONFIG:
            self.assertRegex(env, rf"{name}=/[A-Za-z]")
        self.assertTrue(fields[-1].startswith("/") and fields[-1].endswith("/examples/sync-daily.sh"))
        self.assertNotIn(" check ", line)
        with PLIST.open("rb") as handle:
            plist = plistlib.load(handle)
        self.assertEqual(plist["Label"], "com.affiliateradar.daily-sync")
        self.assertEqual(plist["ProgramArguments"][1], "/ABSOLUTE/PATH/affiliate-radar/examples/sync-daily.sh")
        self.assertEqual(plist["StartCalendarInterval"], {"Hour": 7, "Minute": 30})
        self.assertEqual(plist["WorkingDirectory"], "/")
        values = plist["EnvironmentVariables"]
        self.assertEqual(values["PATH"], "/usr/bin:/bin")
        for name in CONFIG:
            self.assertTrue(values[name].startswith("/"), name)
        self.assertNotIn("KeepAlive", plist)

    def test_ac68_daily_success_failure_recovery_keeps_logs_and_rule_state(self):
        s = self.scenario()

        # T1: both enabled sources succeed.
        spec, trace = s.prepare(wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], at=f.T1)
        code, err, data = s.run(spec, trace)
        self.assertEqual((code, err), (0, ""))
        s.requests(data, [f.K_URL, f.O_URL])
        status = s.status(at=f.T1)
        first = source_of(status, f.K)["last_success"]
        self.assertEqual((status["outcome"], first["observed_at"]), ("SUCCESS", f.T1))
        self.assertEqual(source_of(status, f.O)["last_success"]["observed_at"], f.T1)
        first_log, = s.log_files()
        entry = s.read_log(first_log)
        self.assertEqual((entry["exit_code"], entry["report"]["outcome"], entry["report"]["run_id"]),
                         (0, "SUCCESS", 1))
        self.assertEqual(entry["report"]["sources"][0]["last_success"]["observed_at"], f.T1)
        self.assertEqual(entry["diagnostics"], [])
        first_bytes = first_log.read_bytes()
        rule, state = self.saved_rule(s, f.T1)
        rule_before = (rule.read_bytes(), state.read_bytes())

        # T2: requests time out. Exit 3, failure recorded, T1 stays the last success.
        spec, trace = s.prepare(wire=[f.timeout(f.K_URL), f.timeout(f.O_URL)], at=f.T2)
        code, err, data = s.run(spec, trace)
        self.assertEqual(code, 3)
        self.assertIn(str(s.logs), err)
        s.requests(data, [f.K_URL, f.O_URL])
        status = s.status(at=f.T2)
        failed = source_of(status, f.K)
        self.assertEqual((status["outcome"], failed["last_attempt"]["failure"]["stage"],
                          failed["last_attempt"]["failure"]["code"]), ("FAILED", "request", "timeout"))
        self.assertEqual(failed["last_success"]["observed_at"], f.T1)
        logs = s.log_files()
        self.assertEqual(len(logs), 2)
        second_log, = set(logs) - {first_log}
        entry = s.read_log(second_log)
        self.assertEqual((entry["exit_code"], entry["report"]["outcome"], entry["report"]["run_id"]), (3, "FAILED", 2))
        self.assertEqual(entry["report"]["sources"][0]["last_attempt"]["failure"],
                         {"stage": "request", "code": "timeout", "offset": 0})
        self.assertEqual(first_log.read_bytes(), first_bytes)

        # T3: recovery. Last success moves to T3; the T2 failure log is still there.
        spec, trace = s.prepare(wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], at=f.T3)
        code, err, data = s.run(spec, trace)
        self.assertEqual((code, err), (0, ""))
        status = s.status(at=f.T3)
        recovered = source_of(status, f.K)
        self.assertEqual((status["outcome"], recovered["last_success"]["observed_at"],
                          recovered["last_attempt"]["observed_at"], status["run_id"]), ("SUCCESS", f.T3, f.T3, 3))
        logs = s.log_files()
        self.assertEqual(len(logs), 3)
        third_log, = set(logs) - {first_log, second_log}
        entry = s.read_log(third_log)
        self.assertEqual((entry["exit_code"], entry["report"]["outcome"], entry["report"]["run_id"]), (0, "SUCCESS", 3))
        self.assertEqual(s.read_log(second_log)["exit_code"], 3)
        self.assertEqual(first_log.read_bytes(), first_bytes)

        # The saved rule, its state and the working directory are untouched by sync.
        self.assertEqual(manifest(s.elsewhere), {})
        self.assertEqual((rule.read_bytes(), state.read_bytes()), rule_before)
        # T1 inserted three observations; T3 is a new observation time with the same values.
        self.assertEqual(s.counts(), (4, 6, 3))

    def test_ac68_overlap_exits_three_with_no_request_and_keeps_first_round(self):
        s = self.scenario()
        spec0, trace0 = s.prepare(wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], at=f.T1)
        code, err, data = s.run(spec0, trace0)
        self.assertEqual((code, err), (0, ""))
        rule, state = self.saved_rule(s, f.T1)
        rule_before = (rule.read_bytes(), state.read_bytes())

        ready, release = s.control / "ready", s.control / "release"
        os.mkfifo(release)
        descriptor = os.open(release, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, descriptor)
        hook = dict(point="request", action="pause", ready=str(ready), release=str(release))
        spec, trace = s.prepare(wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], at=f.T2, hook=hook)
        holder = s.popen(spec, trace)
        deadline = time.monotonic() + 8
        try:
            while not ready.exists() and holder.poll() is None and time.monotonic() < deadline:
                time.sleep(0.015)
            if not ready.exists():
                _, err = holder.communicate(timeout=5)
                self.fail(f"first run failed before the request barrier: {holder.returncode} {err}")

            before = manifest(s.work)
            self.assertEqual(len(s.log_files()), 2)
            spec2, trace2 = s.prepare(wire=[], at=f.T3)
            code, err, data = s.run(spec2, trace2)
            self.assertEqual(code, 3)
            self.assertIn("sync exited 3", err)
            self.assertIn(str(s.logs), err)
            self.assertEqual(data["calls"], [])
            self.assertEqual(manifest(s.work), before)
            logs = s.log_files()
            self.assertEqual(len(logs), 3)
            late_logs = [p for p in logs if "sync_busy" in p.read_text(encoding="utf-8")]
            self.assertEqual(len(late_logs), 1)
            entry = s.read_log(late_logs[0])
            self.assertEqual((entry["exit_code"], entry["report"]), (3, None))
            self.assertEqual(entry["diagnostics"], ["sync: sync_busy"])
            self.assertIn("sync: sync_busy", late_logs[0].read_text(encoding="utf-8"))
            self.assertEqual(source_of(s.status(at=f.T2), f.K)["last_attempt"]["outcome"], "RUNNING")
        finally:
            os.write(descriptor, b"x")
        stdout, stderr = holder.communicate(timeout=25)
        self.assertEqual((holder.returncode, stdout, stderr), (0, "", ""))
        data = s.read_trace(trace)
        s.requests(data, [f.K_URL, f.O_URL])
        status = s.status(at=f.T2)
        self.assertEqual((status["run_id"], status["outcome"]), (2, "SUCCESS"))
        self.assertEqual(source_of(status, f.K)["last_success"]["observed_at"], f.T2)
        self.assertEqual((rule.read_bytes(), state.read_bytes()), rule_before)
        self.assertEqual(manifest(s.elsewhere), {})

    def test_ac68a_daily_script_inherits_offline_setting_without_requests_or_database(self):
        s = self.scenario()
        spec, trace = s.prepare(wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], at=f.T1)
        env = dict(s.env(spec, trace), RADAR_OFFLINE="1")
        code, err, data = s.run(spec, trace, env=env)
        self.assertEqual(code, 2)
        self.assertIn("sync exited 2", err)
        self.assertEqual(data["calls"], [])
        self.assertFalse(s.db.exists())
        self.assertEqual(manifest(s.work), {})
        logs = s.log_files()
        self.assertEqual(len(logs), 1)
        entry = s.read_log(logs[0])
        self.assertEqual((entry["exit_code"], entry["report"]), (2, None))
        self.assertEqual(entry["diagnostics"], ["sync: offline"])
        direct = self.scenario()
        spec, trace = direct.prepare(wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], at=f.T1)
        out, err, trace = direct.call("sync", code=2, expected_calls=[], offline=True, at=f.T1)
        self.assertEqual(out, "")
        self.assertEqual(err.strip(), "sync: offline")
        self.assertEqual(trace["calls"], [])
        self.assertFalse(direct.db.exists())

    def test_relative_configuration_is_rejected_before_running(self):
        s = self.scenario()
        spec, trace = s.prepare(wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)], at=f.T1)
        env = dict(s.env(spec, trace), RADAR_DB="radar.sqlite3")
        code, err, data = s.run(spec, trace, env=env, ran=False)
        self.assertEqual(code, 2)
        self.assertIn("absolute path", err)
        self.assertFalse(trace.exists())
        self.assertEqual(manifest(s.work), {})
        self.assertFalse(s.logs.exists())
