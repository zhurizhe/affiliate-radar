import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CLI(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def call(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-c", "from affiliate_radar.cli import main; raise SystemExit(main())", *args],
            cwd=self.work, env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), RADAR_OFFLINE="1"),
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.stderr, "")
        return result.stdout if "--help" in args else json.loads(result.stdout)


class Help(CLI):
    def test_help(self):
        self.assertIn("radar", self.call("--help"))
        self.assertNotIn("secret", self.call("--bad=secret", code=2))
        self.assertFalse(list(self.work.iterdir()))


class Import(CLI):
    def test_replay(self):
        from tests.fixtures import variants, write, demo
        from affiliate_radar.store import history
        db = self.work / "radar.sqlite3"
        path = self.work / "data.json"
        write(path, dict(variants())["reverse"])
        example = ROOT / "examples/demo.csv"
        self.assertEqual(self.call("import", example),
                         dict(input=5, duplicates=0, inserted=5, conflicts=0))
        self.assertEqual(self.call("import", path),
                         dict(input=5, duplicates=5, inserted=0, conflicts=0))
        before = history(db)
        self.assertEqual(len(before), 5)
        write(path, [dict(demo()[0], source="new"), dict(demo()[0], market="GB")])
        self.assertIn("identity", self.call("import", path, code=2))
        self.assertEqual(before, history(db))
        write(path, [dict(demo()[0], cookie_days=60)])
        self.assertEqual(self.call("import", path)["conflicts"], 1)

    def test_bad_batch(self):
        from tests.fixtures import variants, write, demo
        path = self.work / "data.json"
        for name, rows in variants():
            if name.startswith("bad_"):
                write(path, rows)
                self.assertIn("index 2", self.call("import", path, code=2))
        path.write_text("[")
        self.assertIn("line 1", self.call("import", path, code=2))
        write(path, [dict(demo()[0], source_url="https://user:secret@example.org")])
        self.assertNotIn("secret", self.call("import", path, code=2))
        self.assertFalse((self.work / "radar.sqlite3").exists())
        write(path, demo())
        self.call("--db", "missing/db", "import", path, code=3)
        self.assertEqual(self.call("import", path)["inserted"], 5)
