from tests.test_cli import CLI, ROOT
from tests.fixtures import demo, variants, write


class Stats(CLI):
    def test_baseline(self):
        self.call("import", ROOT / "examples/demo.csv")
        self.call("import", ROOT / "examples/demo.json")
        result = self.call("stats")
        self.assertEqual(result["distribution"], [dict(state="OBSERVED", key="backup", count=5)])
        cookie = result["coverage"]["cookie_days"]
        self.assertEqual([cookie[k] for k in ("numerator", "denominator", "ratio")], [4, 5, 0.8])
        fees = self.call("stats", "--by", "commission")["distribution"]
        self.assertEqual({d["key"]: d["count"] for d in fees}, dict(fixed=1, percent=4))
        empty = self.call("stats", "--market", "FR")
        self.assertEqual(empty["total"], 0)
        self.assertTrue(all(v["ratio"] is None for v in empty["coverage"].values()))

    def test_states(self):
        file = self.work / "case.json"
        for name, rows, expected in [
            ("states", dict(variants())["states"], [2, 1, 1, 1, 0]),
            ("conflict", [*demo(), dict(demo()[0], cookie_days=20)], [3, 1, 0, 0, 1]),
        ]:
            write(file, rows)
            self.call("--db", name, "import", file)
            cookie = self.call("--db", name, "stats")["coverage"]["cookie_days"]
            self.assertEqual(cookie["denominator"], 5)
            self.assertEqual([cookie["counts"][s] for s in
                              ("OBSERVED", "UNKNOWN", "NA", "ESTIMATED", "CONFLICT")], expected)
