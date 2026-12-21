"""Step 34: packaged synthetic monitoring examples and the offline tutorial flow."""
import csv
import json
from pathlib import Path

from tests.test_cli import CLI

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class Examples(CLI):
    def read_csv(self, name):
        with (self.work / name).open(newline="", encoding="utf-8") as stream:
            return list(csv.DictReader(stream))

    def test_periods_history_events_signals_browse_and_exports(self):
        for index in (1, 2, 3):
            self.assertEqual(self.call("--db", "monitor.sqlite3", "import", str(EXAMPLES / f"period-{index}.json")),
                             {"input": 4, "duplicates": 0, "inserted": 4, "conflicts": 0})

        history = self.call("--db", "monitor.sqlite3", "history", "--id", "demo:A")
        self.assertEqual([row["observed_at"] for row in history["rows"]],
                         ["2026-01-10T00:00:00.000000Z", "2026-01-11T00:00:00.000000Z", "2026-01-12T00:00:00.000000Z"])
        events = self.call("--db", "monitor.sqlite3", "events", "--id", "demo:A")
        self.assertEqual([(row["event"]["type"], row["event"]["field"], row["event"]["delta"]) for row in events["rows"]],
                         [("first_observed", None, None), ("field_changed", "commission", "10"),
                          ("field_changed", "commission", "-5")])

        hit = self.call("--db", "monitor.sqlite3", "signals", "--field", "commission", "--direction", "up",
                        "--minimum", "10", "--unit", "percentage_point")
        self.assertEqual(hit["outcome"], "MATCH")
        self.assertEqual(hit["event_counts"], {"match": 1, "no_match": 7, "incomparable": 0, "scope_review": 0, "total": 8})
        self.assertEqual([(row["event"]["plan_id"], row["event"]["delta"], row["status"]) for row in hit["rows"]],
                         [("demo:A", "10", "MATCH")])
        miss = self.call("--db", "monitor.sqlite3", "signals", "--field", "commission", "--direction", "up",
                         "--minimum", "11", "--unit", "percentage_point")
        self.assertEqual((miss["outcome"], miss["event_counts"]["match"], miss["rows"]), ("NO_MATCH", 0, []))

        summary = self.call("--db", "monitor.sqlite3", "browse", "--by", "tag", "--start", "2026-01-10T00:00:00Z",
                            "--end", "2026-01-13T00:00:00Z", "--sort", "changed_plans")
        groups = {row["key"]: row for row in summary["groups"]}
        self.assertEqual([row["key"] for row in summary["groups"]], ["backup", "storage"])
        self.assertEqual((groups["backup"]["plan_count"], groups["backup"]["changed_plans"],
                          groups["backup"]["change_events"], groups["backup"]["closed_plans"]), (3, 1, 2, 1))
        self.assertEqual((groups["storage"]["plan_count"], groups["storage"]["changed_plans"],
                          groups["storage"]["closed_plans"]), (2, 1, 0))
        self.assertEqual((summary["unassigned"]["plan_count"], summary["unassigned"]["reasons"]), (1, {"UNKNOWN": 1}))
        drill = self.call("--db", "monitor.sqlite3", "browse", "--by", "tag", "--group", "backup", "--metric", "changed_plans")
        self.assertEqual(drill["value"], {"plan_count": 1, "event_count": 2})
        self.assertEqual([row["id"] for row in drill["members"]], ["demo:A"])
        self.assertEqual([row["event"]["delta"] for row in drill["events"]], ["10", "-5"])

        self.assertEqual(self.call("--db", "monitor.sqlite3", "export-plans", "--by", "tag", "--group", "backup",
                                   "--output", "plans.csv")["written"], 3)
        self.assertEqual([row["id"] for row in self.read_csv("plans.csv")], ["demo:A", "demo:B", "demo:E"])
        self.assertEqual(self.call("--db", "monitor.sqlite3", "export-signals", "--field", "commission", "--direction", "up",
                                   "--minimum", "10", "--unit", "percentage_point", "--output", "signals.csv")["written"], 1)
        rows = self.read_csv("signals.csv")
        self.assertEqual([(row["plan_id"], row["delta"], row["unit"]) for row in rows],
                         [("demo:A", "10", "percentage_point")])
        self.assertEqual(self.call("--db", "monitor.sqlite3", "export", "--format", "json", "--output", "full.json")["written"], 5)
        self.assertEqual(len(json.loads((self.work / "full.json").read_text(encoding="utf-8"))), 5)

    def test_watch_rule_rounds_and_saved_rule_export(self):
        saved = self.call("--db", "watch.sqlite3", "rule-save", "--name", "watch", "--revision", "1",
                          "--input", str(EXAMPLES / "watch.json"), "--output", "rule-watch-1.json")
        self.assertEqual((saved["name"], saved["revision"], saved["collection"]["kind"]), ("watch", 1, "file"))
        outcomes = []
        for index, period in ((1, 1), (2, 2), (3, 3), (4, 3)):
            report = self.call("--db", "watch.sqlite3", "check", "--rule", "rule-watch-1.json",
                               "--state", "watch-state.json", "--output", f"check-{index}.json",
                               "--input", str(EXAMPLES / f"period-{period}.json"))
            outcomes.append((report["outcome"], len(report["baseline"]), len(report["new_events"]),
                             report["event_counts"]["match"], report["absence"]["ids"]))
        self.assertEqual(outcomes, [("BASELINE", 4, 0, 0, []), ("MATCH", 0, 3, 1, ["demo:B"]),
                                    ("NO_MATCH", 0, 1, 0, []), ("EMPTY_WINDOW", 0, 0, 0, [])])
        exported = self.call("--db", "watch.sqlite3", "export-signals", "--rule", "rule-watch-1.json",
                             "--status", "all", "--output", "rule-signals.csv")
        self.assertEqual((exported["written"], exported["outcome"]), (8, "MATCH"))
        rows = self.read_csv("rule-signals.csv")
        self.assertEqual(len(rows), 8)
        self.assertEqual({row["rule_source"] for row in rows}, {"watch:1"})
