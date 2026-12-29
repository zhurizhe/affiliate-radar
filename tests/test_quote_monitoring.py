"""AC-72–76. Synthetic source inputs, saved rules and offline CLI results."""
from contextlib import closing
import json
import sqlite3

from tests import sync_v04_fixtures as f
from tests.sync_v04_support import SyncCase, csv_records, rows


class QuoteMonitoring(SyncCase):
    def directory(self, *items):
        s = self.scenario()
        for at, item in zip((f.T1, f.T2, f.T3, f.T4)[:len(items)], items, strict=True):
            s.sync(f.O, at=at, grant="synthetic", wire=[f.o(item)])
        return s

    def changes(self, s, *fields):
        return [e for e in s.events() if e["field"] in fields and e["type"] == "field_changed"]

    def assert_incomparable(self, event, reason):
        self.assertEqual((event["reason"], event["comparable"], event["delta"],
                          event["direction"], event["unit"]), (reason, False, None, None, None))

    def test_ac72_conflicting_currency_cannot_match_fixed_min_or_generate_a_rise(self):
        first = f.open_fee(10, mode="flat", currency="USD", rate="$10")
        for rate in ("50 EUR", "€50", "£50"):
            with self.subTest(rate=rate):
                s = self.directory(first, f.open_fee(50, mode="flat", currency="USD", rate=rate))
                row = s.latest(f.O_ID)["observation"]
                self.assertEqual((row["raw"]["commission"]["currency"], row["raw"]["commission"]["rate"]),
                                 ("USD", rate))
                result = s.cli("search", "--fixed-min", "50", "USD", "--status", "all", offline=True)
                self.assertEqual(result["counts"], {"match": 0, "review": 1, "exclude": 0})
                self.assertEqual(row["commission"]["value"], {"mode": "conditional", "rate": rate})
                changes = self.changes(s, "commission")
                self.assertEqual(len(changes), 1)
                self.assert_incomparable(changes[0], "composite_rate")

    def test_ac72_consistent_currency_keeps_decimal_values_comparable(self):
        s = self.directory(f.open_fee(10, mode="flat", currency="EUR", rate="€10"),
                           f.open_fee(50, mode="flat", currency="EUR", rate="50.00 EUR"))
        result = s.cli("search", "--fixed-min", "50", "EUR", offline=True)
        self.assertEqual(result["counts"]["match"], 1)
        self.assertEqual([(e["field"], e["delta"], e["unit"]) for e in self.changes(s, "commission", "quote")],
                         [("commission", "40", "EUR")])

    def klibon_currency_change(self):
        s = self.scenario()
        for start, currency in (("2026-01-09T23:59:59.490000Z", "EUR"),
                                ("2026-01-10T23:59:59.490000Z", "USD")):
            s.cli("collect", f.K, "--slug", "A", at=start,
                  wire=[f.k(f.K_A), f.k_detail(min_payout_amount=2300, payout_currency=currency)])
        return s

    def test_ac73_same_minor_amount_different_currency_is_a_payout_change(self):
        s = self.klibon_currency_change()
        changes = self.changes(s, "payout", "quote")
        self.assertEqual([e["field"] for e in changes], ["payout"])
        event = changes[0]
        self.assert_incomparable(event, "currency_changed")
        self.assertEqual([event[side]["value"]["value"] for side in ("before", "after")],
                         [{"amount": 23, "currency": "EUR"}, {"amount": 23, "currency": "USD"}])

    def test_ac73_verification_loss_and_recovery_are_not_mapping_changes(self):
        # Absent conditions keep the raw quote and comparison conditions identical.
        item = f.open_fee(30, conditions=None)
        s = self.directory(item, dict(item, verified=False), item)
        for field in ("commission", "payout"):
            with self.subTest(field=field):
                events = self.changes(s, field)
                self.assertEqual([(e["observed_at"], e["before"]["value"]["state"],
                                   e["after"]["value"]["state"]) for e in events],
                                 [(f.T2, "OBSERVED", "UNKNOWN"), (f.T3, "UNKNOWN", "OBSERVED")])
                for event in events:
                    self.assert_incomparable(event, "unknown")

    def old_percent(self, rate):
        # The step-52 mapping took value=50 even when rate contained multiple tiers.
        s = self.scenario()
        s.import_rows(f.full_row(source="openaffiliate-api", source_url=f.O_URL + "/A",
                                 channel="N1", version="api-v1", verified=True,
                                 commission={"mode": "percent", "amount": 50},
                                 raw={"commission": f.open_fee(50, rate=rate)["commission"]}))
        return s

    def test_ac74_old_single_value_remains_comparable(self):
        s = self.old_percent("50%")
        s.sync(f.O, at=f.T2, grant="synthetic", wire=[f.o(f.open_fee(70))])
        matches = s.cli("signals", *f.UP, offline=True)["rows"]
        self.assertEqual([(r["event"]["delta"], r["event"]["unit"]) for r in matches],
                         [("20", "percentage_point")])

    def test_ac74_old_and_current_multirate_quotes_give_the_same_threshold_decision(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                rate = "50% then 20%"
                s = self.old_percent(rate) if legacy else self.directory(f.open_fee(50, rate=rate))
                original = rows(s.db, "SELECT body FROM observations WHERE observed_at=?", (f.T1,))
                self.assertEqual(len(original), 1)
                rule = s.work / "rule.json"
                s.cli("rule-save", "--name", "rise", "--revision", "1", "--input", s.input("spec", f.UP_RULE),
                      "--output", rule, offline=True)
                check = ("check", "--rule", rule, "--state", s.work / "state", "--output")
                self.assertEqual(s.cli(*check, s.work / "first", at=f.T1, offline=True)["outcome"], "BASELINE")
                s.sync(f.O, at=f.T2, grant="synthetic", wire=[f.o(f.open_fee(70))])
                result = s.cli(*check, s.work / "second", at=f.T2, offline=True)
                self.assertEqual(rows(s.db, "SELECT body FROM observations WHERE observed_at=?", (f.T1,)), original)
                self.assertEqual([r["status"] for r in result["new_events"]
                                  if r["event"]["field"] == "commission"], ["INCOMPARABLE"])
                changes = self.changes(s, "commission")
                self.assertEqual(len(changes), 1)
                self.assert_incomparable(changes[0], "composite_rate")
                self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])
                self.assertEqual(s.cli("export-signals", *f.UP, "--output", s.work / "up.csv",
                                       offline=True)["written"], 0)

    def test_ac74_rule6_upgrade_recovers_missing_event_once_without_rewriting_history(self):
        s = self.klibon_currency_change()
        # Simulate the rule-6 log with the payout event missing and a consistent count.
        with closing(sqlite3.connect(s.db)) as db, db:
            db.execute("DELETE FROM signal_revisions WHERE content LIKE '%\"field\":\"payout\"%'")
            db.execute("UPDATE schema_meta SET value='6' WHERE key='revision_rule'")
            db.execute("UPDATE schema_meta SET value=(SELECT count(*) FROM signal_revisions) "
                       "WHERE key='revision_count'")
        original = rows(s.db, "SELECT body FROM observations ORDER BY observed_at")
        log = "SELECT * FROM signal_revisions ORDER BY seq"
        prior = rows(s.db, log)
        self.assertEqual(len(original), 2)
        self.assertEqual(len(prior), 1)
        backup = s.work / "rule6.bak"
        upgraded = s.cli("upgrade", "--backup", backup, offline=True)
        self.assertEqual(upgraded, {"schema_version": 4, "upgraded": True})
        self.assertEqual(s.schema(), ([(4,)], [(f.TARGET_RULE,)]))
        self.assertEqual(rows(backup, log), prior)
        self.assertEqual(rows(s.db, "SELECT body FROM observations ORDER BY observed_at"), original)
        revised = rows(s.db, log)
        self.assertEqual(revised[:-1], prior)
        self.assertEqual(rows(s.db, "SELECT historical FROM signal_revisions ORDER BY seq DESC LIMIT 1"), [(1,)])
        events = self.changes(s, "payout")
        self.assertEqual(len(events), 1)
        self.assert_incomparable(events[0], "currency_changed")
        self.assertFalse(s.cli("upgrade", "--backup", s.work / "again.bak", offline=True)["upgraded"])
        self.assertEqual(rows(s.db, log), revised)

    def test_ac75_commission_does_not_hide_an_independent_payout_condition(self):
        a = dict(f.O_A, payout=dict(f.O_A["payout"], conditions="US only"))
        b = dict(f.open_fee(50), payout=dict(f.O_A["payout"], conditions="EU only"))
        s = self.directory(a, b, b)
        self.assertEqual([(e["field"], e["delta"]) for e in self.changes(s, "commission", "payout")],
                         [("commission", "20")])
        found = s.cli("signals", "--field", "quote", offline=True)["rows"]
        self.assertEqual(len(found), 1)
        event = found[0]["event"]
        self.assert_incomparable(event, "text_only")
        out = s.work / "quote.csv"
        self.assertEqual(s.cli("export-signals", "--field", "quote", "--output", out, offline=True)["written"], 1)
        exported, = csv_records(out)
        for side, at, item in (("before", f.T1, a), ("after", f.T2, b)):
            self.assertEqual(event[side]["observed_at"], at)
            self.assertEqual(event[side]["value"]["value"], {"payout": item["payout"]})
            self.assertEqual(json.loads(exported[side]), {"payout": item["payout"]})

    def test_ac75_payout_amount_does_not_hide_a_payment_method_change(self):
        a = dict(f.O_A, payout=dict(f.O_A["payout"], methods=["Wire"]))
        b = dict(f.O_A, payout=dict(f.O_A["payout"], minimum=35, methods=["PayPal"]))
        s = self.directory(a, b)
        self.assertEqual([e["delta"] for e in self.changes(s, "payout")], ["10"])
        quotes = self.changes(s, "quote")
        self.assertEqual(len(quotes), 1)
        self.assert_incomparable(quotes[0], "text_only")
        self.assertEqual([quotes[0][side]["value"]["value"]["payout"]["methods"]
                          for side in ("before", "after")], [["Wire"], ["PayPal"]])

    def test_ac76_covered_null_is_a_clear_and_a_new_baseline_for_restoration(self):
        clear = dict(f.O_U, commission=None)
        restored = dict(f.O_U, commission=dict(f.O_U["commission"], value=70, rate="70%"))
        s = self.directory(f.O_U, clear, clear, restored)
        for point in s.cli("history", "--id", f.U_ID, offline=True)["rows"]:
            version, = point["versions"]
            self.assertIn("commission", version["field_coverage"])
            self.assertEqual(version["observation"]["commission"]["state"], "UNKNOWN")
        self.assertEqual(self.changes(s, "commission"), [])
        quotes = self.changes(s, "quote")
        self.assertEqual([(e["before"]["observed_at"], e["after"]["observed_at"]) for e in quotes],
                         [(f.T1, f.T2), (f.T3, f.T4)])
        for event, old, new in ((quotes[0], f.O_U, clear), (quotes[1], clear, restored)):
            self.assert_incomparable(event, "text_only")
            for side, item in (("before", old), ("after", new)):
                self.assertEqual(event[side]["value"]["value"]["commission"], item["commission"])
                self.assertTrue(event[side]["evidence"])
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])

    def test_ac76_absent_raw_key_is_not_an_explicit_clear(self):
        missing = dict(f.O_U)
        del missing["commission"]
        restored = dict(f.O_U, commission=dict(f.O_U["commission"], value=70, rate="70%"))
        s = self.directory(f.O_U, missing, restored)
        quotes = self.changes(s, "quote")
        self.assertEqual([(e["before"]["observed_at"], e["after"]["observed_at"]) for e in quotes],
                         [(f.T1, f.T3)])
        self.assert_incomparable(quotes[0], "text_only")
        self.assertEqual([quotes[0][side]["value"]["value"]["commission"]["rate"]
                          for side in ("before", "after")], ["80%", "70%"])
