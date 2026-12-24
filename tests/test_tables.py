"""Step 33: readable plan and signal tables, scope filters and export regressions."""
import csv
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from affiliate_radar import cli, tables
from affiliate_radar.model import normalize
from tests.fixtures import demo, write
from tests.test_cli import CLI
from tests.test_history import legacy, version

T1 = "2026-01-10T00:00:00Z"
T2 = "2026-01-11T00:00:00Z"
T3 = "2026-01-12T00:00:00Z"
ROOT = Path(__file__).resolve().parents[1]


def close(row, time, quote="The Elm program is closed."):
    return dict(row, observed_at=time, program_status="CLOSED",
                status_evidence={"quote": quote, "url": "https://example.org/status/E",
                                 "observed_at": time, "version": "synthetic-1"})


class Tables(CLI):
    def read(self, name):
        path = self.work / name
        with path.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            return reader.fieldnames, list(reader)

    def test_ac39_multi_change_plan_signal_and_full_json(self):
        terms = 'line one, "quoted"\n第二行'
        rows = demo()
        rows[0]["conditions"] = terms
        rows[3]["conditions"] = "=1+1"
        rows[4]["merchant"] = " @unsafe"
        write(self.work / "t1.json", rows)
        self.call("import", "t1.json")
        write(self.work / "t2.json", [dict(rows[0], observed_at=T2, commission={"mode": "percent", "amount": 30}),
                                      close(rows[4], T2)])
        self.call("import", "t2.json")
        write(self.work / "t3.json", [dict(rows[0], observed_at=T3, commission={"mode": "percent", "amount": 25})])
        self.call("import", "t3.json")

        full = self.call("export", "--format", "json", "--output", "full.json")
        self.assertEqual(full["written"], 5)
        legacy = json.loads((self.work / "full.json").read_text())
        self.assertEqual([row["id"] for row in legacy], ["demo:A", "demo:B", "demo:C", "demo:D", "demo:E"])
        self.assertEqual(legacy[0]["versions"][0]["conditions"]["value"], terms)
        self.assertEqual(legacy[3]["conditions"], "=1+1")

        summary = self.call("export-plans", "--output", "plans.csv")
        self.assertEqual(summary["written"], 5)
        self.assertEqual(summary["table"], "plans")
        self.assertEqual(summary["counts"], {"match": 5, "review": 0, "exclude": 0})
        header, plans = self.read("plans.csv")
        self.assertEqual(header, list(tables.PLAN_COLUMNS))
        self.assertEqual([row["id"] for row in plans], ["demo:A", "demo:B", "demo:C", "demo:D", "demo:E"])
        a, b, c, d, e = plans
        self.assertEqual((a["commission"], a["commission_unit"], a["commission_mode"], a["commission_state"]),
                         ("25%", "%", "percent", "OBSERVED"))
        self.assertEqual((b["commission"], b["commission_unit"], b["commission_mode"], b["commission_state"]),
                         ("15 USD", "USD", "fixed", "OBSERVED"))
        self.assertEqual((d["commission"], d["commission_state"], d["cookie_days"], d["cookie_days_state"]),
                         ("0%", "OBSERVED", "", "UNKNOWN"))
        self.assertEqual((e["cookie_days"], e["cookie_days_state"]), ("0", "OBSERVED"))
        self.assertEqual(a["observed_at"], "2026-01-12T00:00:00.000000Z")
        self.assertEqual(a["source_url"], "https://example.org/A")
        self.assertEqual(a["merchant"], "Pine")
        self.assertEqual(a["conditions"], terms)
        self.assertEqual(d["conditions"], "'=1+1")
        self.assertEqual(e["merchant"], "' @unsafe")
        self.assertEqual(a["status"], "match")
        self.assertEqual(a["rules"], "{}")
        self.assertEqual(a["scope"], '{"by":"tag","group":null,"unassigned":false}')
        self.assertEqual(a["selection_status"], "match")
        self.assertEqual(a["pending"], "")
        self.assertIn("cookie_days=UNKNOWN", d["gaps"])
        self.assertIn("signup_url=UNKNOWN", b["gaps"])
        self.assertEqual(a["groups"], "backup; storage")
        self.assertEqual(d["groups"], "")
        self.assertEqual(d["group_state"], "UNKNOWN")
        self.assertEqual(a["reasons"], "")

        summary = self.call("export-signals", "--event", "field_changed", "--field", "commission",
                            "--output", "signals.csv")
        self.assertEqual(summary["written"], 2)
        self.assertEqual(summary["outcome"], "MATCH")
        self.assertEqual(summary["event_counts"]["match"], 2)
        self.assertEqual(summary["plan_counts"]["match"], 1)
        header, signals = self.read("signals.csv")
        self.assertEqual(header, list(tables.SIGNAL_COLUMNS))
        first, second = signals
        self.assertEqual((first["plan_id"], first["event_type"], first["field"], first["status"]),
                         ("demo:A", "field_changed", "commission", "MATCH"))
        self.assertEqual((first["before"], first["after"], first["delta"], first["unit"], first["direction"]),
                         ("20%", "30%", "10", "percentage_point", "up"))
        self.assertEqual((second["before"], second["after"], second["delta"], second["direction"]),
                         ("30%", "25%", "-5", "down"))
        self.assertEqual(first["observed_at"], "2026-01-11T00:00:00.000000Z")
        self.assertEqual(first["before_observed_at"], "2026-01-10T00:00:00.000000Z")
        self.assertEqual(first["after_urls"], "https://example.org/A")
        self.assertEqual(first["before_urls"], "https://example.org/A")
        self.assertEqual(first["comparable"], "true")
        self.assertEqual(first["reason"], "comparable")
        self.assertEqual(first["merchant"], "Pine")
        self.assertEqual(first["scope_category"], "backup")
        self.assertEqual(first["scope_tags"], "backup; storage")
        self.assertIn("event_types: MATCH", first["reasons"])
        self.assertIn("fields: MATCH", first["reasons"])
        self.assertIn('"fields":["commission"]', first["rules"])
        self.assertEqual(first["collection"], "")
        self.assertEqual(first["rule_source"], "inline")
        raw = (self.work / "signals.csv").read_text(encoding="utf-8")
        self.assertIn('"-5"', raw)
        self.assertNotIn("'-5", raw)
        summary = self.call("export-signals", "--event", "field_changed", "--field", "commission",
                            "--tag", "backup", "--tag", "storage", "--output", "tags.csv")
        self.assertEqual(summary["written"], 2)
        self.assertEqual([row["delta"] for row in self.read("tags.csv")[1]], ["10", "-5"])

        summary = self.call("export-signals", "--event", "field_changed", "--field", "commission",
                            "--status", "all", "--output", "evaluated.csv")
        self.assertEqual(summary["written"], 8)
        self.assertEqual(summary["event_counts"], {"match": 2, "no_match": 6, "incomparable": 0,
                                                   "scope_review": 0, "total": 8})
        _, evaluated = self.read("evaluated.csv")
        changed = [row for row in evaluated if row["status"] == "MATCH"]
        self.assertEqual([(row["plan_id"], row["delta"]) for row in changed], [("demo:A", "10"), ("demo:A", "-5")])
        others = [row for row in evaluated if row["status"] == "NO_MATCH"]
        self.assertEqual(len(others), 6)
        self.assertTrue(all("event_types: NO_MATCH" in row["reasons"] for row in others))

        legacy_csv = self.call("export", "--format", "csv", "--ids", "demo:D,demo:A", "--output", "legacy.csv")
        self.assertEqual(legacy_csv["written"], 2)
        with (self.work / "legacy.csv").open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            legacy_rows = list(reader)
        self.assertIn("versions", reader.fieldnames)
        self.assertEqual([row["id"] for row in legacy_rows], ["demo:A", "demo:D"])
        self.assertEqual(legacy_rows[1]["conditions"], "'=1+1")

    def test_ac39_closed_event_conflict_estimated_na_and_empty(self):
        rows = demo()
        rows[1]["cookie_days"] = {"state": "NA"}
        rows[2]["cookie_days"] = {"state": "ESTIMATED", "value": 30}
        write(self.work / "base.json", rows)
        self.call("import", "base.json")
        write(self.work / "conflict.json", [dict(rows[0], commission={"mode": "percent", "amount": 30})])
        self.call("import", "conflict.json")
        write(self.work / "closed.json", [close(rows[4], T2)])
        self.call("import", "closed.json")

        self.call("export-plans", "--output", "plans.csv")
        _, plans = self.read("plans.csv")
        a, b, c, d, e = plans
        self.assertEqual((a["commission"], a["commission_state"], a["conflicts"]),
                         ("20% | 30%", "CONFLICT", "commission"))
        self.assertIn("commission=CONFLICT", a["gaps"])
        self.assertEqual((b["cookie_days"], b["cookie_days_state"]), ("", "NA"))
        self.assertEqual((c["cookie_days"], c["cookie_days_state"]), ("30", "ESTIMATED"))
        self.assertEqual((d["commission"], d["commission_state"]), ("0%", "OBSERVED"))

        summary = self.call("export-signals", "--event", "closed", "--output", "closed.csv")
        self.assertEqual(summary["written"], 1)
        _, closed = self.read("closed.csv")
        self.assertEqual((closed[0]["plan_id"], closed[0]["event_type"], closed[0]["before"], closed[0]["after"]),
                         ("demo:E", "closed", "", "CLOSED"))
        self.assertEqual(closed[0]["status_quote"], "The Elm program is closed.")
        self.assertIn("https://example.org/status/E", closed[0]["after_urls"])
        self.assertEqual(closed[0]["status"], "MATCH")

        summary = self.call("export-plans", "--market", "FR", "--output", "empty.csv")
        self.assertEqual(summary["written"], 0)
        self.assertEqual(summary["counts"], {"match": 0, "review": 0, "exclude": 5})
        header, empty = self.read("empty.csv")
        self.assertEqual(header, list(tables.PLAN_COLUMNS))
        self.assertEqual(empty, [])

        summary = self.call("export-signals", "--field", "commission", "--start", "2026-02-01T00:00:00Z",
                            "--end", "2026-02-02T00:00:00Z", "--output", "empty-signals.csv")
        self.assertEqual(summary["written"], 0)
        self.assertEqual(summary["outcome"], "EMPTY_WINDOW")
        header, empty = self.read("empty-signals.csv")
        self.assertEqual(header, list(tables.SIGNAL_COLUMNS))
        self.assertEqual(empty, [])

    def test_conflict_keeps_estimated_and_observed_same_value_distinct(self):
        rows = demo()
        rows[0]["commission"] = {"state": "ESTIMATED", "value": {"mode": "percent", "amount": 30}}
        write(self.work / "estimated.json", rows)
        self.call("import", "estimated.json")
        write(self.work / "observed.json", [dict(demo()[0], commission={"mode": "percent", "amount": 30})])
        self.call("import", "observed.json")
        self.call("export-plans", "--output", "plans.csv")
        _, plans = self.read("plans.csv")
        a = plans[0]
        self.assertEqual(a["commission_state"], "CONFLICT")
        self.assertEqual(set(a["commission"].split(" | ")), {"30%", "ESTIMATED: 30%"})
        self.assertEqual(a["conflicts"], "commission")

        write(self.work / "later.json", [dict(demo()[0], observed_at=T2, commission={"mode": "percent", "amount": 40})])
        self.call("import", "later.json")
        self.call("export-signals", "--field", "commission", "--status", "all", "--output", "conflict.csv")
        _, signals = self.read("conflict.csv")
        change = next(row for row in signals if row["event_type"] == "field_changed")
        self.assertEqual(set(change["before"].split(" | ")), {"30%", "ESTIMATED: 30%"})
        self.assertEqual(change["reason"], "commission_conflict")

    def test_conflict_keeps_different_structures_with_same_display_text(self):
        rows = demo()
        write(self.work / "tags.json", [
            dict(rows[0], tags=["a"]),
            dict(rows[0], observed_at=T2, tags=["alpha; beta"]),
            dict(rows[0], observed_at=T2, tags=["alpha", "beta"])])
        self.call("import", "tags.json")
        self.call("export-signals", "--field", "tags", "--status", "all", "--output", "tags.csv")
        _, signals = self.read("tags.csv")
        change = next(row for row in signals if row["event_type"] == "field_changed")
        parts = change["after"].split(" | ")
        self.assertEqual(len(parts), 2)
        self.assertEqual(set(parts), {'alpha; beta ["alpha; beta"]', 'alpha; beta ["alpha","beta"]'})
        self.assertIn('["alpha; beta"]', change["scope_tags"])
        self.assertIn('["alpha","beta"]', change["scope_tags"])
        self.call("export-plans", "--output", "plans.csv")
        _, plans = self.read("plans.csv")
        self.assertEqual(len(plans[0]["tags"].split(" | ")), 2)

    def test_incomparable_and_scope_review_signal_rows(self):
        rows = demo()
        write(self.work / "t1.json", rows)
        self.call("import", "t1.json")
        write(self.work / "t2.json", [dict(rows[0], observed_at=T2, event="registration",
                                           commission={"mode": "percent", "amount": 30})])
        self.call("import", "t2.json")
        summary = self.call("export-signals", "--field", "commission", "--direction", "up", "--minimum", "10",
                            "--unit", "percentage_point", "--status", "incomparable", "--output", "inc.csv")
        self.assertEqual(summary["written"], 1)
        self.assertEqual(summary["outcome"], "INCOMPARABLE")
        _, rows = self.read("inc.csv")
        self.assertEqual((rows[0]["status"], rows[0]["before"], rows[0]["after"], rows[0]["comparable"],
                          rows[0]["reason"], rows[0]["delta"], rows[0]["unit"], rows[0]["direction"]),
                         ("INCOMPARABLE", "20%", "30%", "false", "event_changed", "", "", ""))
        self.assertIn("comparison: INCOMPARABLE", rows[0]["reasons"])
        self.assertIn("event_changed", rows[0]["reasons"])

        rows = demo()
        write(self.work / "scope1.json", rows)
        self.call("--db", "scope.sqlite3", "import", "scope1.json")
        write(self.work / "scope2.json", [dict(rows[0], observed_at=T2, tags=None,
                                               commission={"mode": "percent", "amount": 30})])
        self.call("--db", "scope.sqlite3", "import", "scope2.json")
        summary = self.call("--db", "scope.sqlite3", "export-signals", "--field", "commission", "--direction", "up",
                            "--minimum", "10", "--unit", "percentage_point", "--tag", "backup",
                            "--status", "scope_review", "--output", "review.csv")
        self.assertEqual(summary["written"], 1)
        _, rows = self.read("review.csv")
        self.assertEqual(rows[0]["status"], "SCOPE_REVIEW")
        self.assertEqual(rows[0]["scope_tags"], "UNKNOWN")
        self.assertIn("tags: SCOPE_REVIEW", rows[0]["reasons"])
        self.assertIn("scope_unknown", rows[0]["reasons"])

    def test_ac38_confirmed_group_scope_pending_topic_and_scope(self):
        rows = demo()
        rows[1]["cookie_days"] = None
        write(self.work / "base.json", rows)
        self.call("import", "base.json")

        summary = self.call("export-plans", "--by", "tag", "--group", "backup", "--output", "confirmed.csv")
        self.assertEqual(summary["written"], 3)
        self.assertEqual(summary["counts"], {"match": 3, "review": 0, "exclude": 0})
        self.assertEqual(summary["pending"]["topic"]["members"], [])
        self.assertEqual(summary["pending"]["scope"]["members"], [])
        _, confirmed = self.read("confirmed.csv")
        self.assertEqual([row["id"] for row in confirmed], ["demo:A", "demo:B", "demo:E"])
        self.assertTrue(all("backup" in row["groups"].split("; ") and row["group_state"] == "OBSERVED"
                            for row in confirmed))
        self.assertTrue(all(row["scope"] == '{"by":"tag","group":"backup","unassigned":false}'
                            for row in confirmed))

        summary = self.call("export-plans", "--by", "tag", "--group", "backup", "--cookie-min-days", "30",
                            "--output", "scoped-match.csv")
        self.assertEqual(summary["written"], 1)
        self.assertEqual(summary["counts"], {"match": 1, "review": 1, "exclude": 1})
        _, matched = self.read("scoped-match.csv")
        self.assertEqual([row["id"] for row in matched], ["demo:A"])
        self.assertIn("cookie_min_days=30: match", matched[0]["reasons"])
        self.assertIn('"cookie_min_days":30', matched[0]["rules"])

        summary = self.call("export-plans", "--by", "tag", "--group", "backup", "--cookie-min-days", "30",
                            "--status", "review", "--output", "scope-review.csv")
        self.assertEqual(summary["written"], 1)
        self.assertEqual(summary["pending"]["scope"]["members"], ["demo:B"])
        _, pending = self.read("scope-review.csv")
        self.assertEqual((pending[0]["id"], pending[0]["pending"]), ("demo:B", "scope"))
        self.assertIn("cookie_min_days=30: review (UNKNOWN)", pending[0]["reasons"])

        summary = self.call("export-plans", "--by", "tag", "--tag", "backup", "--status", "review",
                            "--output", "topic-review.csv")
        self.assertEqual(summary["written"], 1)
        self.assertEqual(summary["pending"]["topic"]["members"], ["demo:D"])
        _, pending = self.read("topic-review.csv")
        self.assertEqual((pending[0]["id"], pending[0]["pending"], pending[0]["group_state"]),
                         ("demo:D", "topic", "UNKNOWN"))
        self.assertIn("tag=backup: review (UNKNOWN)", pending[0]["reasons"])

        summary = self.call("export-plans", "--by", "tag", "--tag", "backup", "--cookie-min-days", "30",
                            "--status", "review", "--output", "both-review.csv")
        self.assertEqual(summary["written"], 2)
        self.assertEqual(summary["pending"]["topic"]["members"], ["demo:D"])
        self.assertEqual(summary["pending"]["scope"]["members"], ["demo:B", "demo:D"])
        _, pending = self.read("both-review.csv")
        self.assertEqual({row["id"]: row["pending"] for row in pending},
                         {"demo:B": "scope", "demo:D": "topic;scope"})

        summary = self.call("export-plans", "--by", "tag", "--group", "backup", "--cookie-min-days", "30",
                            "--pending", "scope", "--output", "only-scope.csv")
        self.assertEqual(summary["written"], 1)
        _, only = self.read("only-scope.csv")
        self.assertEqual([row["id"] for row in only], ["demo:B"])
        summary = self.call("export-plans", "--by", "tag", "--group", "backup", "--cookie-min-days", "30",
                            "--pending", "topic", "--output", "only-topic.csv")
        self.assertEqual(summary["written"], 0)
        self.assertEqual(self.read("only-topic.csv")[1], [])

        summary = self.call("export-plans", "--by", "tag", "--unassigned", "--output", "unassigned.csv")
        self.assertEqual(summary["written"], 1)
        _, unassigned = self.read("unassigned.csv")
        self.assertEqual([row["id"] for row in unassigned], ["demo:D"])
        self.assertEqual(unassigned[0]["groups"], "")
        self.assertEqual(unassigned[0]["scope"], '{"by":"tag","group":null,"unassigned":true}')

        summary = self.call("export-plans", "--by", "tag", "--cookie-min-days", "30", "--status", "all",
                            "--output", "full.csv")
        self.assertEqual(summary["written"], 5)
        self.assertEqual(summary["counts"], {"match": 2, "review": 2, "exclude": 1})
        _, full = self.read("full.csv")
        self.assertEqual({row["id"]: row["status"] for row in full},
                         {"demo:A": "match", "demo:B": "review", "demo:C": "match", "demo:D": "review", "demo:E": "exclude"})

        summary = self.call("export-plans", "--by", "tag", "--group", "backup", "--missing", "cookie_days",
                            "--output", "unknown-only.csv")
        self.assertEqual(summary["written"], 1)
        self.assertEqual(summary["counts"], {"match": 1, "review": 0, "exclude": 2})
        _, unknown = self.read("unknown-only.csv")
        self.assertEqual([row["id"] for row in unknown], ["demo:B"])
        self.assertEqual(unknown[0]["cookie_days_state"], "UNKNOWN")
        self.assertIn("missing=cookie_days: match (UNKNOWN)", unknown[0]["reasons"])

        summary = self.call("export-plans", "--by", "tag", "--group", "missing", "--output", "empty-group.csv")
        self.assertEqual(summary["written"], 0)
        self.assertEqual(summary["counts"], {"match": 0, "review": 0, "exclude": 0})
        self.assertEqual(self.read("empty-group.csv")[1], [])

        summary = self.call("export-plans", "--ids", "demo:D,demo:A", "--output", "ids.csv")
        self.assertEqual(summary["written"], 2)
        self.assertEqual(summary["counts"], {"match": 2, "review": 0, "exclude": 0})
        _, chosen = self.read("ids.csv")
        self.assertEqual([row["id"] for row in chosen], ["demo:A", "demo:D"])
        self.assertEqual(chosen[0]["reasons"], "id=demo:A: match (explicit ID)")
        self.assertEqual(chosen[0]["rules"], '{"ids":["demo:A","demo:D"]}')
        self.assertEqual(chosen[1]["group_state"], "UNKNOWN")

        self.call("export-plans", "--by", "tag", "--group", "backup", "--unassigned", "--output", "bad.csv", code=2)
        self.call("export-plans", "--by", "tag", "--pending", "scope", "--status", "match",
                  "--output", "bad.csv", code=2)
        self.call("export-plans", "--ids", "demo:A", "--group", "backup", "--output", "bad.csv", code=2)
        self.call("export-plans", "--ids", "demo:A", "--market", "US", "--output", "bad.csv", code=2)
        self.assertFalse((self.work / "bad.csv").exists())

        summary = self.call("export-plans", "--by", "tag", "--group", "BACKUP", "--output", "case.csv")
        self.assertEqual(summary["written"], 3)
        self.assertEqual([row["id"] for row in self.read("case.csv")[1]], ["demo:A", "demo:B", "demo:E"])

    def test_composite_commission_and_mixed_conflict_keep_original_text(self):
        rows = demo()
        rows[0]["commission"] = {"mode": "tiered", "rate": "10% first month, 20% after"}
        write(self.work / "tiered.json", rows)
        self.call("import", "tiered.json")
        self.call("export-plans", "--ids", "demo:A", "--output", "tiered.csv")
        _, table = self.read("tiered.csv")
        self.assertEqual((table[0]["commission"], table[0]["commission_mode"], table[0]["commission_unit"],
                          table[0]["commission_state"]),
                         ("10% first month, 20% after", "tiered", "", "OBSERVED"))

        rows = demo()
        write(self.work / "mixed1.json", rows)
        self.call("--db", "mixed.sqlite3", "import", "mixed1.json")
        write(self.work / "mixed2.json", [dict(rows[0], commission={"mode": "fixed", "amount": 15, "currency": "USD"})])
        self.call("--db", "mixed.sqlite3", "import", "mixed2.json")
        self.call("--db", "mixed.sqlite3", "export-plans", "--ids", "demo:A", "--output", "mixed.csv")
        _, table = self.read("mixed.csv")
        self.assertEqual(table[0]["commission_state"], "CONFLICT")
        self.assertEqual(table[0]["conflicts"], "commission")
        self.assertEqual(set(table[0]["commission"].split(" | ")), {"20%", "15 USD"})
        self.assertEqual(set(table[0]["commission_mode"].split(" | ")), {"percent", "fixed"})
        self.assertEqual(set(table[0]["commission_unit"].split(" | ")), {"%", "USD"})

    def test_signal_text_change_guard_and_legacy_read_only(self):
        rows = demo()
        rows[0]["conditions"] = "=1+1"
        write(self.work / "text1.json", rows)
        self.call("import", "text1.json")
        write(self.work / "text2.json", [dict(rows[0], observed_at=T2, conditions="=2+2")])
        self.call("import", "text2.json")
        summary = self.call("export-signals", "--event", "field_changed", "--field", "conditions",
                            "--output", "text.csv")
        self.assertEqual(summary["written"], 1)
        _, table = self.read("text.csv")
        self.assertEqual((table[0]["before"], table[0]["after"], table[0]["delta"], table[0]["comparable"],
                          table[0]["reason"]),
                         ("'=1+1", "'=2+2", "", "false", "text_only"))
        self.assertIn("fields: MATCH", table[0]["reasons"])

        old = self.work / "old.sqlite3"
        legacy(old, list(map(normalize, demo())))
        before = old.read_bytes()
        summary = self.call("--db", "old.sqlite3", "export-plans", "--output", "old-plans.csv")
        self.assertEqual(summary["written"], 5)
        summary = self.call("--db", "old.sqlite3", "export-signals", "--field", "commission",
                            "--status", "all", "--output", "old-signals.csv")
        self.assertEqual(summary["written"], 5)
        self.assertEqual(version(old), 0)
        self.assertEqual(before, old.read_bytes())
        _, rows = self.read("old-signals.csv")
        self.assertEqual({row["event_type"] for row in rows}, {"first_observed"})
        self.assertTrue(all(row["revision"] == "" and row["seq"] == "" for row in rows))

    def test_formula_guard_newlines_and_safe_numbers(self):
        rows = demo()
        rows[0]["conditions"] = "\t=1+1"
        rows[1]["merchant"] = "+cmd"
        rows[2]["restrictions"] = ["@evil", "ok"]
        rows[3]["channel"] = "-danger"
        write(self.work / "unsafe.json", rows)
        self.call("import", "unsafe.json")
        self.call("export-plans", "--output", "plans.csv")
        _, plans = self.read("plans.csv")
        a, b, c, d, _ = plans
        self.assertEqual(a["conditions"], "'\t=1+1")
        self.assertEqual(b["merchant"], "'+cmd")
        self.assertEqual(c["restrictions"], "'@evil; ok")
        self.assertEqual(d["channel"], "'-danger")

        self.call("export", "--format", "csv", "--ids", "demo:A", "--output", "legacy.csv")
        with (self.work / "legacy.csv").open(newline="", encoding="utf-8") as stream:
            legacy = next(csv.DictReader(stream))
        self.assertEqual(legacy["conditions"], "'\t=1+1")

    def test_overwrite_disk_failure_and_output_checks(self):
        write(self.work / "base.json", demo())
        self.call("import", "base.json")
        for command, extra in (("export-plans", ()), ("export-signals", ("--field", "commission", "--status", "all"))):
            name = command + ".csv"
            self.call(command, *extra, "--output", name)
            path = self.work / name
            digest = hashlib.sha256(path.read_bytes()).digest()
            error = self.call(command, *extra, "--output", name, code=2)
            self.assertIn("already exists", error)
            self.assertEqual(digest, hashlib.sha256(path.read_bytes()).digest())
            before = set(self.work.iterdir())
            with patch("sys.argv", ["radar", "--db", str(self.work / "radar.sqlite3"), command, *extra,
                                    "--output", str(self.work / "full.csv")]), \
                    patch("affiliate_radar.export.os.fsync", side_effect=OSError(28, "disk full")), \
                    patch("sys.stderr"), patch("builtins.print"):
                self.assertEqual(cli.main(), 3)
            self.assertEqual(before, set(self.work.iterdir()))
            self.call(command, *extra, "--output", "missing/out.csv", code=3)
            self.call("--db", "base.json", command, *extra, "--output", "base.json", code=2)
            self.call(command, *extra, "--output", "radar.sqlite3", code=2)
        self.assertFalse((self.work / "full.csv").exists())

    def test_saved_rule_export_respects_collection_scope(self):
        spec = json.loads((ROOT / "examples" / "watch.json").read_text(encoding="utf-8"))
        write(self.work / "spec.json", spec)
        self.call("rule-save", "--name", "demo", "--revision", "1", "--input", "spec.json", "--output", "rule.json")
        rows = demo()
        write(self.work / "demo.json", [
            rows[0],
            dict(rows[0], observed_at=T2, commission={"mode": "percent", "amount": 30})])
        self.call("import", "demo.json")
        write(self.work / "other.json", [
            dict(rows[0], source="other", source_id="X", source_url="https://example.org/X", observed_at=T1),
            dict(rows[0], source="other", source_id="X", source_url="https://example.org/X", observed_at=T2,
                 commission={"mode": "percent", "amount": 40})])
        self.call("import", "other.json")
        summary = self.call("export-signals", "--rule", "rule.json", "--output", "scoped.csv")
        self.assertEqual(summary["written"], 1)
        _, exported = self.read("scoped.csv")
        self.assertEqual([row["plan_id"] for row in exported], ["demo:A"])
        self.assertEqual((exported[0]["delta"], exported[0]["rule_source"]), ("10", "demo:1"))
        self.call("export-signals", "--rule", "rule.json", "--status", "all", "--output", "all.csv")
        _, all_rows = self.read("all.csv")
        self.assertTrue(all(row["plan_id"].startswith("demo:") for row in all_rows))
        self.assertNotIn("other:X", json.dumps(all_rows))

    def test_saved_rule_threshold_and_inline_conflicts(self):
        write(self.work / "spec.json", {"rules": {"fields": ["commission"], "direction": "up", "minimum": "10",
                                                   "unit": "percentage_point"}, "collection": {"kind": "database"}})
        saved = self.call("rule-save", "--name", "watch", "--revision", "1", "--input", "spec.json",
                          "--output", "rule.json")
        self.assertEqual(saved["name"], "watch")
        self.call("import", ROOT / "tests/data/monitoring/period-1.json")
        self.call("import", ROOT / "tests/data/monitoring/period-2.json")
        summary = self.call("export-signals", "--rule", "rule.json", "--output", "saved.csv")
        self.assertEqual(summary["written"], 1)
        self.assertEqual(summary["outcome"], "MATCH")
        _, rows = self.read("saved.csv")
        self.assertEqual((rows[0]["plan_id"], rows[0]["before"], rows[0]["after"], rows[0]["delta"],
                          rows[0]["unit"], rows[0]["direction"], rows[0]["status"]),
                         ("demo:A", "20%", "30%", "10", "percentage_point", "up", "MATCH"))
        self.assertEqual(rows[0]["rule_source"], "watch:1")
        self.assertEqual(json.loads(rows[0]["rules"])["minimum"], "10")
        self.assertEqual(json.loads(rows[0]["collection"]),
                         {"kind": "database", "scope": {"database": "all_local_observations"}})
        self.assertIn("minimum: MATCH", rows[0]["reasons"])

        summary = self.call("export-signals", "--field", "commission", "--direction", "up", "--minimum", "10",
                            "--unit", "percentage_point", "--status", "all", "--output", "ten.csv")
        self.assertEqual(summary["written"], 2)
        _, rows = self.read("ten.csv")
        self.assertEqual([row["status"] for row in rows], ["NO_MATCH", "MATCH"])
        self.assertEqual((rows[1]["before"], rows[1]["after"], rows[1]["delta"]), ("20%", "30%", "10"))
        self.assertIn("direction: MATCH", rows[1]["reasons"])
        self.assertIn("minimum: MATCH", rows[1]["reasons"])
        self.assertIn("unit: MATCH", rows[1]["reasons"])
        self.assertIn("fields: NO_MATCH", rows[0]["reasons"])

        summary = self.call("export-signals", "--field", "commission", "--direction", "up", "--minimum", "11",
                            "--unit", "percentage_point", "--output", "none.csv")
        self.assertEqual(summary["written"], 0)
        self.assertEqual(summary["outcome"], "NO_MATCH")
        self.assertEqual(summary["event_counts"]["match"], 0)
        self.assertEqual(self.read("none.csv")[1], [])
        summary = self.call("export-signals", "--field", "commission", "--direction", "up", "--minimum", "11",
                            "--unit", "percentage_point", "--status", "all", "--output", "evaluated.csv")
        self.assertEqual(summary["written"], 2)
        _, rows = self.read("evaluated.csv")
        self.assertEqual([row["status"] for row in rows], ["NO_MATCH", "NO_MATCH"])
        self.assertIn("minimum: NO_MATCH", rows[1]["reasons"])

        self.call("export-signals", "--rule", "rule.json", "--field", "commission", "--output", "bad.csv", code=2)
        self.call("export-signals", "--rule", "rule.json", "--output", "rule.json", code=2)
        self.call("export-signals", "--rule", "missing.json", "--output", "bad.csv", code=2)
        rule = json.loads((self.work / "rule.json").read_text())
        rule["rules"]["minimum"] = "1"
        (self.work / "tampered.json").write_text(json.dumps(rule))
        self.call("export-signals", "--rule", "tampered.json", "--output", "bad.csv", code=2)
        self.assertFalse((self.work / "bad.csv").exists())
