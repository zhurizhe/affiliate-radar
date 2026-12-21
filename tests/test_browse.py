"""Step 32: objective group metrics, sorting, drill-down and scope review."""
import unittest
from pathlib import Path

from affiliate_radar.model import normalize
from tests.fixtures import demo, write
from tests.test_cli import CLI
from tests.test_history import legacy, version

T1 = "2026-01-10T00:00:00Z"
T2 = "2026-01-11T00:00:00Z"
T3 = "2026-01-12T00:00:00Z"
T4 = "2026-01-13T00:00:00Z"


def window(start, end):
    return {"start": start[:10] + "T00:00:00.000000Z", "end": end[:10] + "T00:00:00.000000Z"}


def closed_evidence(time):
    return {"quote": "The Elm program is closed.", "url": "https://example.org/status/E",
            "observed_at": time, "version": "synthetic-1"}


def ids(rows):
    return [row["id"] for row in rows]


class BrowseCase(CLI):
    def assert_drill_matches(self, row, drill, metric, field=None):
        value = drill["value"]
        if metric == "plan_count":
            self.assertEqual(value["plan_count"], row["plan_count"])
        elif metric == "first_observed":
            self.assertEqual(value["plan_count"], row["first_observed_plans"])
            self.assertEqual(value["event_count"], row["first_observed_events"])
        elif metric == "changed_plans":
            self.assertEqual(value["plan_count"], row["changed_plans"])
            self.assertEqual(value["event_count"], row["change_events"])
        elif metric == "closed_plans":
            self.assertEqual(value["plan_count"], row["closed_plans"])
            self.assertEqual(value["event_count"], row["close_events"])
        elif metric == "coverage":
            self.assertEqual(value, row["coverage"][field])
        expected_members = value["numerator"] if metric == "coverage" else value["plan_count"]
        self.assertEqual(len(drill["members"]), expected_members)
        self.assertEqual(len(drill["events"]), value.get("event_count", 0))


class GroupMetrics(BrowseCase):
    def test_ac37_two_changes_per_group_cross_group_closed_missing_and_drill(self):
        rows = demo()
        write(self.work / "t1.json", rows)
        self.call("import", "t1.json")
        second = [dict(rows[0], observed_at=T2, commission={"mode": "percent", "amount": 30}),
                  dict(rows[4], observed_at=T2, program_status="CLOSED",
                       status_evidence=closed_evidence(T2))]
        write(self.work / "t2.json", second)
        self.call("import", "t2.json")
        third = [dict(rows[0], observed_at=T3, commission={"mode": "percent", "amount": 25})]
        write(self.work / "t3.json", third)
        self.call("import", "t3.json")

        result = self.call("browse", "--by", "tag", "--start", T1, "--end", T4, "--sort", "changed_plans")
        self.assertEqual(result["window"], window(T1, T4))
        self.assertEqual(result["counts"], {"match": 5, "review": 0, "exclude": 0})
        self.assertEqual(result["total"], 5)
        self.assertEqual(result["sort"], {"metric": "changed_plans", "order": "desc", "field": None})
        groups = {g["key"]: g for g in result["groups"]}
        self.assertEqual([g["key"] for g in result["groups"]], ["backup", "storage"])
        backup, storage = groups["backup"], groups["storage"]
        self.assertEqual(backup["plan_count"], 3)
        self.assertEqual(backup["first_observed_plans"], 3)
        self.assertEqual(backup["first_observed_events"], 3)
        self.assertEqual(backup["changed_plans"], 1)
        self.assertEqual(backup["change_events"], 2)
        self.assertEqual(backup["closed_plans"], 1)
        self.assertEqual(backup["close_events"], 1)
        self.assertEqual(backup["incomparable_events"], 0)
        self.assertEqual(backup["conflict_plans"], 0)
        self.assertEqual(storage["plan_count"], 2)
        self.assertEqual(storage["first_observed_plans"], 2)
        self.assertEqual(storage["changed_plans"], 1)
        self.assertEqual(storage["change_events"], 2)
        self.assertEqual(storage["closed_plans"], 0)
        self.assertEqual(storage["close_events"], 0)
        self.assertEqual(backup["coverage"]["cookie_days"], {
            "counts": {"OBSERVED": 3, "UNKNOWN": 0, "ESTIMATED": 0, "NA": 0, "CONFLICT": 0},
            "numerator": 3, "denominator": 3, "ratio": 1.0})
        unassigned = result["unassigned"]
        self.assertEqual(unassigned["plan_count"], 1)
        self.assertEqual(unassigned["reasons"], {"UNKNOWN": 1})
        self.assertEqual(unassigned["first_observed_plans"], 1)
        self.assertEqual(unassigned["changed_plans"], 0)
        self.assertEqual(unassigned["closed_plans"], 0)
        self.assertEqual(unassigned["coverage"]["cookie_days"]["numerator"], 0)
        self.assertEqual(unassigned["coverage"]["cookie_days"]["denominator"], 1)
        self.assertEqual(unassigned["coverage"]["cookie_days"]["ratio"], 0.0)
        self.assertEqual(unassigned["coverage"]["cookie_days"]["counts"]["UNKNOWN"], 1)
        overall = result["overall"]
        self.assertEqual(overall["plan_count"], 5)
        self.assertEqual(overall["first_observed_plans"], 5)
        self.assertEqual(overall["first_observed_events"], 5)
        self.assertEqual(overall["changed_plans"], 1)
        self.assertEqual(overall["change_events"], 2)
        self.assertEqual(overall["closed_plans"], 1)
        self.assertEqual(overall["close_events"], 1)
        self.assertEqual(result["pending"]["topic"]["members"], [])
        self.assertEqual(result["pending"]["scope"]["members"], [])

        common = ("browse", "--by", "tag", "--start", T1, "--end", T4)
        overall_drill = self.call(*common, "--metric", "changed_plans")
        self.assertEqual(overall_drill["target"], {"kind": "overall", "key": None})
        self.assertEqual(overall_drill["value"], {"plan_count": 1, "event_count": 2})
        self.assertEqual(ids(overall_drill["members"]), ["demo:A"])
        self.assertEqual([e["event"]["delta"] for e in overall_drill["events"]], ["10", "-5"])
        self.assertEqual([e["event"]["field"] for e in overall_drill["events"]], ["commission", "commission"])
        self.assertTrue(all(e["event"]["type"] == "field_changed" for e in overall_drill["events"]))
        self.assertTrue(all(e["event"]["before"]["evidence"][0]["url"] for e in overall_drill["events"]))

        for key in ("backup", "storage"):
            drill = self.call(*common, "--group", key, "--metric", "changed_plans")
            self.assertEqual(drill["target"], {"kind": "group", "key": key})
            self.assertEqual(drill["value"], {"plan_count": 1, "event_count": 2})
            self.assertEqual(ids(drill["members"]), ["demo:A"])
            self.assertEqual([e["event"]["delta"] for e in drill["events"]], ["10", "-5"])
            for metric in ("plan_count", "first_observed", "changed_plans", "closed_plans"):
                self.assert_drill_matches(groups[key], self.call(*common, "--group", key, "--metric", metric),
                                          metric)
        self.assert_drill_matches(overall, overall_drill, "changed_plans")

        closed = self.call(*common, "--group", "backup", "--metric", "closed_plans")
        self.assertEqual(closed["value"], {"plan_count": 1, "event_count": 1})
        self.assertEqual(ids(closed["members"]), ["demo:E"])
        self.assertEqual(closed["events"][0]["event"]["type"], "closed")
        self.assertEqual(closed["events"][0]["event"]["after"]["evidence"][0]["status_evidence"]["quote"],
                         "The Elm program is closed.")
        missing = self.call(*common, "--unassigned", "--metric", "plan_count")
        self.assertEqual(missing["target"], {"kind": "unassigned", "key": None})
        self.assertEqual(missing["value"], {"plan_count": 1})
        self.assertEqual(ids(missing["members"]), ["demo:D"])
        self.assertEqual(missing["events"], [])
        covered = self.call(*common, "--group", "backup", "--metric", "coverage", "--field", "cookie_days")
        self.assertEqual(covered["value"], backup["coverage"]["cookie_days"])
        self.assertEqual(ids(covered["members"]), ["demo:A", "demo:B", "demo:E"])
        self.assertEqual(covered["non_observed"], [])
        uncovered = self.call(*common, "--unassigned", "--metric", "coverage", "--field", "cookie_days")
        self.assertEqual(uncovered["value"], unassigned["coverage"]["cookie_days"])
        self.assertEqual(uncovered["members"], [])
        self.assertEqual(uncovered["non_observed"], [{"id": "demo:D", "state": "UNKNOWN"}])

    def test_category_groups_and_ac17_members(self):
        self.call("import", str(Path(__file__).resolve().parents[1] / "examples/demo.json"))
        full = self.call("browse", "--by", "category")
        self.assertEqual([(g["key"], g["plan_count"]) for g in full["groups"]], [("backup", 5)])
        self.assertEqual(full["unassigned"]["plan_count"], 0)
        self.assertEqual(full["overall"]["plan_count"], 5)
        selected = self.call("browse", "--by", "category", "--market", "US", "--category", "backup")
        self.assertEqual(selected["counts"], {"match": 4, "review": 0, "exclude": 1})
        self.assertEqual(selected["groups"][0]["key"], "backup")
        self.assertEqual(selected["groups"][0]["plan_count"], 4)
        cookie = selected["groups"][0]["coverage"]["cookie_days"]
        self.assertEqual((cookie["numerator"], cookie["denominator"], cookie["ratio"]), (3, 4, 0.75))
        drill = self.call("browse", "--by", "category", "--market", "US", "--category", "backup",
                          "--group", "backup", "--metric", "coverage", "--field", "cookie_days")
        self.assertEqual(drill["value"], cookie)
        self.assertEqual(ids(drill["members"]), ["demo:A", "demo:B", "demo:E"])
        self.assertEqual(drill["non_observed"], [{"id": "demo:D", "state": "UNKNOWN"}])

    def test_sorting_orders_empty_group_zero_denominator_and_arguments(self):
        self.call("import", str(Path(__file__).resolve().parents[1] / "examples/demo.json"))
        for order, expected in (("desc", ["backup", "storage"]), ("asc", ["storage", "backup"])):
            for metric in ("plan_count", "first_observed"):
                result = self.call("browse", "--by", "tag", "--sort", metric, "--order", order)
                self.assertEqual([g["key"] for g in result["groups"]], expected)
        for metric in ("changed_plans", "closed_plans"):
            result = self.call("browse", "--by", "tag", "--sort", metric)
            self.assertEqual([g["key"] for g in result["groups"]], ["backup", "storage"])
        desc = self.call("browse", "--by", "tag", "--sort", "coverage", "--field", "signup_url", "--order", "desc")
        self.assertEqual([(g["key"], g["coverage"]["signup_url"]["ratio"]) for g in desc["groups"]],
                         [("storage", 0.5), ("backup", 1 / 3)])
        asc = self.call("browse", "--by", "tag", "--sort", "coverage", "--field", "signup_url", "--order", "asc")
        self.assertEqual([g["key"] for g in asc["groups"]], ["backup", "storage"])
        tie = self.call("browse", "--by", "tag", "--sort", "coverage", "--field", "cookie_days")
        self.assertEqual([(g["key"], g["coverage"]["cookie_days"]["ratio"]) for g in tie["groups"]],
                         [("backup", 1.0), ("storage", 1.0)])

        empty = self.call("browse", "--by", "tag", "--key", "Absent", "--sort", "coverage", "--field", "cookie_days")
        self.assertEqual([g["key"] for g in empty["groups"]], ["backup", "storage", "absent"])
        absent = empty["groups"][-1]
        self.assertEqual(absent["plan_count"], 0)
        self.assertEqual(absent["first_observed_plans"], 0)
        self.assertEqual(absent["changed_plans"], 0)
        self.assertEqual(absent["closed_plans"], 0)
        self.assertTrue(all(entry["ratio"] is None and entry["denominator"] == 0
                            and set(entry["counts"].values()) == {0} for entry in absent["coverage"].values()))
        empty_drill = self.call("browse", "--by", "tag", "--group", "absent", "--metric", "coverage",
                                "--field", "cookie_days")
        self.assertEqual(empty_drill["value"], absent["coverage"]["cookie_days"])
        self.assertEqual(empty_drill["members"], [])
        self.assertEqual(empty_drill["non_observed"], [])
        self.assertEqual(empty_drill["events"], [])

        nothing = self.call("browse", "--by", "tag", "--market", "FR", "--key", "backup")
        self.assertEqual(nothing["total"], 0)
        self.assertEqual(nothing["counts"], {"match": 0, "review": 0, "exclude": 5})
        self.assertEqual(nothing["overall"]["plan_count"], 0)
        self.assertIsNone(nothing["overall"]["coverage"]["cookie_days"]["ratio"])
        self.assertEqual(nothing["overall"]["coverage"]["cookie_days"]["denominator"], 0)
        self.assertEqual([g["key"] for g in nothing["groups"]], ["backup"])
        self.assertEqual(nothing["groups"][0]["plan_count"], 0)
        self.assertEqual(nothing["coverage"]["state"], "UNKNOWN")
        self.assertEqual(nothing["coverage"]["batches"], [])

        missing_db = self.work / "never.sqlite3"
        fresh = self.call("--db", str(missing_db), "browse", "--by", "tag")
        self.assertEqual(fresh["total"], 0)
        self.assertEqual(fresh["groups"], [])
        self.assertFalse(missing_db.exists())

        bad = [
            ("browse", "--by", "tag", "--sort", "coverage"),
            ("browse", "--by", "tag", "--field", "cookie_days"),
            ("browse", "--by", "tag", "--group", "backup"),
            ("browse", "--by", "tag", "--unassigned"),
            ("browse", "--by", "tag", "--group", "backup", "--unassigned", "--metric", "plan_count"),
            ("browse", "--by", "tag", "--metric", "coverage"),
            ("browse", "--by", "tag", "--metric", "plan_count", "--field", "cookie_days"),
            ("browse", "--by", "tag", "--metric", "plan_count", "--sort", "plan_count"),
            ("browse", "--by", "tag", "--metric", "plan_count", "--key", "backup"),
            ("browse", "--by", "tag", "--group", "", "--metric", "plan_count"),
            ("browse", "--by", "tag", "--start", T3, "--end", T2),
            ("browse", "--by", "tag", "--sort", "unknown"),
        ]
        for args in bad:
            with self.subTest(args=args):
                self.call(*args, code=2)


class ScopeAndTerms(BrowseCase):
    def build(self):
        rows = demo()
        rows[3]["tags"] = None
        rows[3]["cookie_days"] = 30
        rows[4]["cookie_days"] = None
        write(self.work / "rows.json", rows)
        self.call("import", "rows.json")

    def test_ac38_confirmed_scope_terms_full_database_review_and_missing(self):
        self.build()
        full = self.call("browse", "--by", "tag")
        self.assertEqual(full["total"], 5)
        self.assertEqual(full["counts"], {"match": 5, "review": 0, "exclude": 0})
        groups = {g["key"]: g for g in full["groups"]}
        self.assertEqual(groups["backup"]["plan_count"], 3)
        self.assertEqual(groups["storage"]["plan_count"], 2)
        self.assertEqual(full["unassigned"]["plan_count"], 1)
        self.assertEqual(full["unassigned"]["reasons"], {"UNKNOWN": 1})
        self.assertEqual(full["pending"]["topic"]["members"], [])
        self.assertEqual(full["pending"]["scope"]["members"], [])
        existing_group = self.call("group", "--by", "tag")
        self.assertEqual({g["key"]: g["plan_count"] for g in full["groups"]},
                         {g["key"]: g["count"] for g in existing_group["groups"]})
        self.assertEqual(ids(existing_group["unassigned"]), ["demo:D"])
        existing_stats = self.call("stats", "--by", "category")
        self.assertEqual(full["overall"]["plan_count"], existing_stats["total"])
        self.assertEqual({k: v for k, v in full["overall"]["coverage"]["cookie_days"].items() if k != "flagged"},
                         {k: v for k, v in existing_stats["coverage"]["cookie_days"].items() if k != "flagged"})
        self.assertEqual(len(self.call("search")["rows"]), full["total"])

        filtered = self.call("browse", "--by", "tag", "--tag", "backup", "--cookie-min-days", "30")
        self.assertEqual(filtered["counts"], {"match": 2, "review": 2, "exclude": 1})
        self.assertEqual(filtered["total"], 2)
        self.assertEqual([(g["key"], g["plan_count"]) for g in filtered["groups"]],
                         [("backup", 2), ("storage", 1)])
        self.assertEqual(filtered["unassigned"]["plan_count"], 0)
        self.assertEqual(filtered["pending"]["topic"], {"plan_count": 1, "members": ["demo:D"]})
        self.assertEqual(filtered["pending"]["scope"], {"plan_count": 1, "members": ["demo:E"]})
        self.assertEqual(self.call("browse", "--by", "tag", "--tag", "backup")["total"], 3)

        review = self.call("browse", "--by", "tag", "--tag", "backup", "--cookie-min-days", "30", "--status", "review")
        self.assertEqual(review["total"], 2)
        self.assertEqual([(g["key"], g["plan_count"]) for g in review["groups"]], [("backup", 1)])
        self.assertEqual(review["unassigned"]["plan_count"], 1)
        topic = self.call("browse", "--by", "tag", "--tag", "backup", "--cookie-min-days", "30", "--status", "review",
                          "--unassigned", "--metric", "plan_count")
        self.assertEqual(ids(topic["members"]), ["demo:D"])
        self.assertEqual(topic["members"][0]["reasons"][0]["rule"], "tag")
        scope = self.call("browse", "--by", "tag", "--tag", "backup", "--cookie-min-days", "30", "--status", "review",
                          "--group", "backup", "--metric", "plan_count")
        self.assertEqual(ids(scope["members"]), ["demo:E"])
        self.assertEqual([r["rule"] for r in scope["members"][0]["reasons"] if r["result"] == "review"],
                         ["cookie_min_days"])

        unknown_cookie = self.call("browse", "--by", "tag", "--missing", "cookie_days")
        self.assertEqual(unknown_cookie["total"], 1)
        self.assertEqual([(g["key"], g["plan_count"]) for g in unknown_cookie["groups"]], [("backup", 1)])
        unknown_tag = self.call("browse", "--by", "tag", "--missing", "tags")
        self.assertEqual(unknown_tag["total"], 1)
        self.assertEqual(unknown_tag["groups"], [])
        self.assertEqual(unknown_tag["unassigned"]["plan_count"], 1)
        self.assertEqual(unknown_tag["unassigned"]["reasons"], {"UNKNOWN": 1})

    def test_ac38_coverage_changes_between_periods_and_source_expansion(self):
        base = demo()
        b1 = {"batch_id": "b1", "attempt_id": "a1", "source": "demo", "source_version": "v1",
              "scope": {"catalog": "all", "detail_ids": ["A"]}, "scope_revision": 1,
              "started_at": T1, "completed_at": T1, "outcome": "SUCCESS",
              "list_coverage": {"ids": ["A", "B"], "complete": True},
              "detail_coverage": {"ids": ["A"], "complete": True},
              "field_coverage": {"list": ["category", "tags", "cookie_days"], "detail": ["commission"]}}
        b2 = dict(b1, batch_id="b2", attempt_id="a2", scope={"catalog": "all", "detail_ids": ["A", "C"]},
                  scope_revision=2, started_at=T2, completed_at=T2,
                  list_coverage={"ids": ["A", "B", "C"], "complete": True},
                  detail_coverage={"ids": ["A", "C"], "complete": True})
        b3 = {"batch_id": "b3", "attempt_id": "a3", "source": "other", "source_version": "v1",
              "scope": {"catalog": "all"}, "scope_revision": 1, "started_at": T3, "completed_at": T3,
              "outcome": "SUCCESS", "list_coverage": {"ids": ["D"], "complete": True},
              "field_coverage": {"list": ["category", "tags", "cookie_days"]}}
        write(self.work / "b1.json", [base[0], base[1]])
        write(self.work / "b1-meta.json", b1)
        self.call("import", "b1.json", "--batch", str(self.work / "b1-meta.json"))
        write(self.work / "b2.json", [dict(base[2], observed_at=T2)])
        write(self.work / "b2-meta.json", b2)
        self.call("import", "b2.json", "--batch", str(self.work / "b2-meta.json"))
        write(self.work / "b3.json", [dict(base[3], source="other", observed_at=T3)])
        write(self.work / "b3-meta.json", b3)
        self.call("import", "b3.json", "--batch", str(self.work / "b3-meta.json"))

        first = self.call("browse", "--by", "tag", "--start", T1, "--end", T2, "--sort", "first_observed")
        self.assertEqual(first["window"], window(T1, T2))
        self.assertEqual(first["overall"]["plan_count"], 4)
        self.assertEqual(first["overall"]["first_observed_plans"], 2)
        self.assertEqual(first["overall"]["first_observed_events"], 2)
        groups = {g["key"]: g for g in first["groups"]}
        self.assertEqual([g["key"] for g in first["groups"]], ["backup", "storage"])
        self.assertEqual(groups["backup"]["plan_count"], 2)
        self.assertEqual(groups["backup"]["first_observed_plans"], 2)
        self.assertEqual(groups["storage"]["plan_count"], 2)
        self.assertEqual(groups["storage"]["first_observed_plans"], 1)
        self.assertEqual(first["unassigned"]["plan_count"], 1)
        self.assertEqual(first["unassigned"]["first_observed_plans"], 0)
        coverage = first["coverage"]
        self.assertEqual(coverage["state"], "OBSERVED")
        self.assertEqual(coverage["sources"], ["demo", "other"])
        self.assertTrue(coverage["changed"])
        self.assertEqual(len(coverage["batches"]), 3)
        self.assertEqual(coverage["batches"][0]["list"], {"count": 2, "complete": True})
        self.assertEqual(coverage["batches"][1]["detail"], {"count": 2, "complete": True})
        kinds = {(c["kind"], c["source"]) for c in coverage["changes"]}
        self.assertIn(("scope_revision_changed", "demo"), kinds)
        self.assertIn(("scope_changed", "demo"), kinds)
        self.assertIn(("list_coverage_changed", "demo"), kinds)
        self.assertIn(("detail_coverage_changed", "demo"), kinds)
        self.assertIn(("source_added", "other"), kinds)
        revision = next(c for c in coverage["changes"] if c["kind"] == "scope_revision_changed")
        self.assertEqual((revision["from_batch_id"], revision["to_batch_id"]), ("b1", "b2"))
        self.assertEqual((revision["from_scope_revision"], revision["to_scope_revision"]), (1, 2))
        added = next(c for c in coverage["changes"] if c["kind"] == "list_coverage_changed")
        self.assertEqual((added["added"], added["removed"]), (["C"], []))
        source = next(c for c in coverage["changes"] if c["kind"] == "source_added")
        self.assertEqual((source["source"], source["batch_id"]), ("other", "b3"))
        self.assertIn("not a market launch", first["notes"]["first_observed"])
        self.assertIn("first_observed growth", coverage["note"])

        second = self.call("browse", "--by", "tag", "--start", T2, "--end", T3, "--sort", "first_observed")
        self.assertEqual(second["window"], window(T2, T3))
        self.assertEqual(second["overall"]["first_observed_plans"], 1)
        second_groups = {g["key"]: g for g in second["groups"]}
        self.assertEqual(second_groups["storage"]["first_observed_plans"], 1)
        self.assertEqual(second_groups["backup"]["first_observed_plans"], 0)
        drill = self.call("browse", "--by", "tag", "--start", T2, "--end", T3, "--group", "storage",
                          "--metric", "first_observed")
        self.assertEqual(drill["value"], {"plan_count": 1, "event_count": 1})
        self.assertEqual(ids(drill["members"]), ["demo:C"])
        self.assertEqual(drill["events"][0]["event"]["type"], "first_observed")


class SeparateSamples(BrowseCase):
    def test_incomparable_changes_and_conflicts_are_separate(self):
        rows = demo()
        write(self.work / "t1.json", [rows[0]])
        self.call("import", "t1.json")
        write(self.work / "t2.json", [dict(rows[0], observed_at=T2,
                                           commission={"mode": "percent", "amount": 30}, event="registration")])
        self.call("import", "t2.json")
        summary = self.call("browse", "--by", "tag")
        group = summary["groups"][0]
        self.assertEqual((group["key"], group["changed_plans"], group["change_events"]),
                         ("backup", 1, 2))
        self.assertEqual(group["incomparable_events"], 1)
        self.assertEqual(group["conflict_plans"], 0)
        incomparable = self.call("browse", "--by", "tag", "--group", "backup", "--metric", "incomparable_events")
        self.assertEqual(incomparable["value"], {"plan_count": 1, "event_count": 1})
        event = incomparable["events"][0]["event"]
        self.assertEqual((event["field"], event["comparable"], event["reason"]),
                         ("commission", False, "event_changed"))
        self.assertEqual(incomparable["members"][0]["id"], "demo:A")

        write(self.work / "conflict-t1.json", [rows[1]])
        self.call("--db", "conflict.sqlite3", "import", "conflict-t1.json")
        conflict_rows = [dict(rows[1], observed_at=T2, cookie_days=30),
                         dict(rows[1], observed_at=T2, cookie_days=60, source_url="https://example.org/B/alternate")]
        write(self.work / "conflict.json", conflict_rows)
        self.call("--db", "conflict.sqlite3", "import", "conflict.json")
        conflict = self.call("--db", "conflict.sqlite3", "browse", "--by", "tag")
        group = conflict["groups"][0]
        self.assertEqual((group["changed_plans"], group["change_events"], group["incomparable_events"],
                          group["conflict_plans"]), (1, 1, 1, 1))
        self.assertEqual(group["coverage"]["cookie_days"]["counts"]["CONFLICT"], 1)
        drill = self.call("--db", "conflict.sqlite3", "browse", "--by", "tag", "--group", "backup",
                          "--metric", "conflict_plans")
        self.assertEqual(drill["value"], {"plan_count": 1})
        self.assertEqual(ids(drill["members"]), ["demo:B"])
        self.assertEqual(drill["members"][0]["conflicts"], ["cookie_days"])
        self.assertEqual(drill["events"], [])

    def test_legacy_database_read_only(self):
        records = list(map(normalize, demo()))
        legacy(self.work / "legacy.sqlite3", records)
        original = (self.work / "legacy.sqlite3").read_bytes()
        result = self.call("--db", "legacy.sqlite3", "browse", "--by", "tag")
        self.assertEqual(result["total"], 5)
        self.assertEqual(result["overall"]["first_observed_plans"], 5)
        self.assertEqual((self.work / "legacy.sqlite3").read_bytes(), original)
        self.assertEqual(version(self.work / "legacy.sqlite3"), 0)


if __name__ == "__main__":
    unittest.main()
