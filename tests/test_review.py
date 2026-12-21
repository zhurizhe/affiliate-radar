import csv
import json

from tests.fixtures import demo, write
from tests.test_cli import CLI
from tests.test_query import ids


class Review(CLI):
    def test_terms_disagree_with_flag(self):
        rows = demo()
        rows[0]["conditions"] = "Commission on the first payment from each customer."
        rows[1]["conditions"] = "15 USD recurring commission for the first year"
        rows[2]["conditions"] = "Recurring from the first payment for six months"
        rows[3]["conditions"] = "No recurring commission"
        rows[4]["conditions"] = "Non-recurring payment"
        path = self.work / "data.json"
        write(path, rows)
        self.call("import", path)
        review = self.call("search", "--recurring", "--status", "review")
        self.assertEqual(ids(review), ["A", "B"])
        self.assertEqual(review["counts"], dict(match=1, review=2, exclude=2))
        self.assertTrue(review["rows"][0]["versions"][0]["recurring"]["value"])
        self.assertEqual(ids(self.call("search", "--tag", "backup")), ["A", "B", "E"])
        self.assertEqual(ids(self.call("search", "--recurring", "--market", "FR", "--status", "exclude")),
                         list("ABCDE"))
        self.assertEqual(ids(self.call("search", "--missing", "recurring")), [])
        self.assertEqual(self.call("stats")["coverage"]["recurring"]["flagged"], 2)
        self.assertEqual(self.call("compare", "demo:A", "demo:B")["rows"], [
            {k: v for k, v in item.items() if k not in ("status", "reasons")} for item in review["rows"]])
        members = self.call("group", "--by", "tag", "--key", "backup")["groups"][0]["members"]
        self.assertEqual(members[0]["warnings"], review["rows"][0]["warnings"])
        for ext in ("json", "csv"):
            out = self.work / ("review." + ext)
            self.call("export", "--recurring", "--status", "review", "--format", ext, "--output", out)
            with out.open(newline="") as f:
                result = json.load(f) if ext == "json" else list(csv.DictReader(f))
            flags = result[0]["warnings"]
            self.assertEqual(flags if ext == "json" else json.loads(flags), review["rows"][0]["warnings"])

    def test_credential_in_metadata(self):
        for key, val in [("raw", {"info": [" https://user:demo_secret@example.org"]}),
                         ("raw", {"info": "apply https://example.org/?token=demo_secret"}),
                         ("conditions", "Refer to https://user:demo_secret@example.org")]:
            path = self.work / "bad.json"
            write(path, [demo()[0], dict(demo()[1], **{key: val})])
            self.assertNotIn("demo_secret", self.call("import", path, code=2))
            self.assertFalse((self.work / "radar.sqlite3").exists())
