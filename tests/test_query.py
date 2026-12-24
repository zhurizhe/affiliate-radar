from affiliate_radar.query import select
from affiliate_radar.current import current
from affiliate_radar.model import normalize
from tests.fixtures import demo, variants, write
from tests.test_cli import CLI

STRICT = ["--market", "US", "--promotion", "content", "--cookie-min-days", "30"]


def ids(result):
    return [r["id"].split(":")[1] for r in result["rows"]]


class Search(CLI):
    def load(self, rows, name="case"):
        file = self.work / "data.json"
        write(file, rows)
        self.db = ["--db", name]
        self.call(*self.db, "import", file)

    def query(self, *flags, **kwargs):
        return self.call(*self.db, "search", *flags, **kwargs)

    def test_strict(self):
        self.load(demo())
        result = self.query(*STRICT)
        self.assertEqual(ids(result), ["A", "B"])
        self.assertEqual(result["counts"], dict(match=2, review=1, exclude=2))
        self.assertEqual(ids(self.query(*STRICT, "--status", "review")), ["D"])
        self.assertEqual(ids(self.query("--name", "PiNE")), list("ABC"))
        flags = ["--name", "pine", "--category", "backup", "--channel", "N1", "--market", "US",
                 "--mode", "percent", "--recurring", "--payout-max"]
        self.assertEqual(ids(self.query(*flags, "50", "USD")), ["A"])
        self.assertEqual(ids(self.query(*flags, "49", "USD")), [])
        self.assertEqual(ids(self.query("--fixed-min", "15", "USD")), ["B"])
        self.query("--cookie-min-days", "-1", code=2)
        self.query("--payout-max", "nan", "USD", code=2)
        self.query("--percent-min", "inf", code=2)

    def test_evidence(self):
        rows = demo()
        rows[0]["cookie_days"] = {"state": "ESTIMATED", "value": 30}
        rows[1]["cookie_days"] = {"state": "NA"}
        self.load(rows)
        self.assertEqual(ids(self.query(*STRICT)), [])
        self.assertEqual(ids(self.query(*STRICT, "--status", "review")), ["A", "D"])
        self.assertEqual(ids(self.query(*STRICT, "--status", "exclude")), ["B", "C", "E"])
        self.load(dict(variants())["unknown"], "unknown")
        self.assertEqual(ids(self.query("--category", "backup")), list("ABCDE"))
        self.assertEqual(ids(self.query(*STRICT, "--status", "review")), list("ABD"))
        self.assertEqual(ids(self.query(*STRICT, "--status", "exclude")), list("CE"))

    def test_tag(self):
        self.load(demo())
        self.assertEqual(ids(self.query("--tag", "backup")), list("ABE"))
        self.assertEqual(ids(self.query("--tag", "backup", "--status", "review")), ["D"])
        self.assertEqual(ids(self.query("--tag", "backup", "--recurring")), ["A"])
        for k in ("tags", "cookie_days"):
            self.assertEqual(ids(self.query("--missing", k)), ["D"])

    def test_conflict(self):
        a = demo()[0]
        rows = [dict(a, observed_at="2026-01-12T00:00:00Z", commission=None),
                dict(a, observed_at="2026-01-11T00:00:00Z", commission=dict(mode="percent", amount=25)),
                dict(a, observed_at="2026-01-12T00:00:00Z", source_url="https://example.org/more")]
        self.load([a, *rows])
        for result in (self.query("--percent-min", "20", "--status", "review"), self.query("--tag", "backup")):
            self.assertEqual(ids(result), ["A"])
            self.assertEqual(result["rows"][0]["conflicts"], ["commission"])
            self.assertEqual(len(result["rows"][0]["versions"]), 2)

    def test_explicit_exclusion_wins(self):
        rows = current([normalize(dict(demo()[0], cookie_days=None, market="GB"))])
        for rules in (dict(market="US", cookie_min_days=30), dict(cookie_min_days=30, market="US")):
            item, = select(rows, rules, "all")["rows"]
            self.assertEqual(item["status"], "exclude")
            self.assertEqual(len(item["reasons"]), 2)

    def test_decimal_filter_thresholds_are_exact(self):
        raw = ('[{"source":"demo","source_id":"A","merchant":"Pine","source_url":"https://example.org/A",'
               '"observed_at":"2026-01-10T00:00:00Z","commission":{"mode":"percent","amount":29.999999999999999},'
               '"payout":{"amount":29.999999999999999,"currency":"USD"}},'
               '{"source":"demo","source_id":"B","merchant":"Pine","source_url":"https://example.org/B",'
               '"observed_at":"2026-01-10T00:00:00Z","commission":{"mode":"fixed","amount":29.999999999999999,"currency":"USD"},'
               '"payout":{"amount":50,"currency":"USD"}}]')
        path = self.work / "decimal.json"
        path.write_text(raw, encoding="utf-8")
        self.call("import", path)
        self.assertEqual(ids(self.call("search", "--percent-min", "30")), [])
        self.assertEqual(ids(self.call("search", "--percent-min", "29.999999999999999")), ["A"])
        self.assertEqual(ids(self.call("search", "--percent-min", "30.000000000000001")), [])
        self.assertEqual(ids(self.call("search", "--fixed-min", "30", "USD")), [])
        self.assertEqual(ids(self.call("search", "--fixed-min", "29.999999999999999", "USD")), ["B"])
        self.assertEqual(ids(self.call("search", "--payout-max", "29.999999999999999", "USD")), ["A"])
        self.assertEqual(ids(self.call("search", "--payout-max", "29.999999999999998", "USD")), [])
