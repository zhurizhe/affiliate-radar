import csv
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from affiliate_radar import cli
from tests.test_cli import CLI
from tests.fixtures import demo, write
from tests.test_group import members


class Export(CLI):
    def setUp(self):
        super().setUp()
        self.terms = '一项,"test"\nnew line'
        rows = demo()
        rows[0]["conditions"] = self.terms
        rows[3]["conditions"] = "=1+1"
        rows[4]["merchant"] = " @unsafe"
        file = self.work / "data.json"
        write(file, rows)
        self.call("import", file)

    def export(self, name, *flags, code=0):
        path = self.work / name
        result = self.call("export", "--format", path.suffix[1:], "--output", path, *flags, code=code)
        if code:
            return result
        if name.endswith(".json"):
            rows = json.loads(path.read_text())
        else:
            with path.open(newline="") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                self.assertIn("versions", reader.fieldnames)
                for r in rows:
                    for k in ("versions", "groups", "selection", "reasons", "conflicts", "warnings"):
                        r[k] = json.loads(r[k])
        self.assertEqual(result["written"], len(rows))
        return rows

    def test_read_back(self):
        flags = ("--ids", "demo:D,demo:A")
        js = self.export("data-out.json", *flags)
        table = self.export("out.csv", *flags)
        self.assertEqual([r["id"] for r in js], ["demo:A", "demo:D"])
        self.assertEqual(js[0]["conditions"], self.terms)
        self.assertEqual(js[1]["conditions"], "=1+1")
        self.assertEqual(table[1]["conditions"], "'=1+1")
        self.assertEqual(table[1]["versions"][0]["conditions"]["value"], "=1+1")
        table[1]["conditions"] = "=1+1"
        self.assertEqual(table, js)
        d = js[1]["versions"][0]
        self.assertEqual(d["cookie_days"]["state"], "UNKNOWN")
        self.assertEqual(d["commission"]["value"], dict(mode="percent", amount=0))
        self.assertTrue(d["source_url"].endswith("/D"))
        self.assertEqual(self.export("unsafe.csv", "--ids", "demo:E")[0]["merchant"], "' @unsafe")
        self.export("bad.csv", *flags, "--market", "US", code=2)
        self.assertFalse((self.work / "bad.csv").exists())

    def test_groups(self):
        expected = members(self.call("group", "--by", "tag"))
        for ext in ["json", "csv"]:
            rows = self.export("all." + ext, "--by", "tag", "--category", "backup")
            self.assertEqual(len(set(r["id"] for r in rows)), 5)
            actual = {}
            for row in rows:
                self.assertEqual(row["reasons"][0]["rule"], "category")
                for tag in row["groups"]:
                    actual.setdefault(tag, []).append(row["id"].split(":")[1])
            self.assertEqual(expected, actual)
            self.assertEqual(rows[3]["group_state"], "UNKNOWN")

    def test_atomic(self):
        for ext in ["json", "csv"]:
            name = "empty." + ext
            self.assertEqual(self.export(name, "--market", "FR"), [])
            file = self.work / name
            digest = hashlib.sha256(file.read_bytes()).digest()
            self.export(name, code=2)
            self.assertEqual(digest, hashlib.sha256(file.read_bytes()).digest())
        before = set(self.work.iterdir())
        with patch("sys.argv", ["radar", "--db", str(self.work / "radar.sqlite3"), "export",
                                "--format", "csv", "--output", str(self.work / "full.csv")]), \
                patch("affiliate_radar.export.os.fsync", side_effect=OSError(28, "disk full")), \
                patch("sys.stderr"), patch("builtins.print"):
            self.assertEqual(cli.main(), 3)
        self.assertEqual(before, set(self.work.iterdir()))
