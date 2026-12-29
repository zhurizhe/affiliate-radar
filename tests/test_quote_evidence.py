"""AC-77–81. Evidence states, independent changes and per-key provenance."""
import json

from tests import sync_v04_fixtures as f
from tests.sync_v04_support import SyncCase, csv_records


def percent(amount):
    return {"mode": "percent", "amount": amount}


def imported(at, amount, commission, version="api-v1"):
    record = f.full_row(at, source="openaffiliate-api", source_url=f.O_URL + "/A",
                        version=version, verified=True, commission=commission,
                        raw={"commission": f.open_fee(amount)["commission"]})
    if version is None:
        del record["version"]
    return record


class QuoteEvidence(SyncCase):
    def directory(self, *observations):
        s = self.scenario()
        for at, item in observations:
            s.sync(f.O, at=at, grant="synthetic", wire=[f.o(item)])
        return s

    def changes(self, s, field):
        return [event for event in s.events() if event["field"] == field and event["type"] == "field_changed"]

    def assert_blocked(self, event, reason):
        self.assertEqual((event["reason"], event["comparable"], event["delta"], event["direction"], event["unit"]),
                         (reason, False, None, None, None))

    def test_ac77_verified_source_cannot_promote_nonobserved_commission(self):
        for state, reason in (("ESTIMATED", "estimated"), ("UNKNOWN", "unknown"), ("NA", "not_applicable")):
            with self.subTest(state=state):
                box = {"state": state, "reason": "standard import"}
                if state == "ESTIMATED":
                    box["value"] = percent(50)
                s = self.scenario()
                s.import_rows(imported(f.T1, 30, percent(30)), imported(f.T2, 50, box),
                              imported(f.T3, 70, percent(70)))
                changes = self.changes(s, "commission")
                self.assertEqual([e["observed_at"] for e in changes], [f.T2, f.T3])
                self.assertEqual(len(s.cli("signals", *f.UP, offline=True)["rows"]), 0)
                for event, side in zip(changes, ("after", "before"), strict=True):
                    self.assert_blocked(event, reason)
                    self.assertEqual(event[side]["value"]["state"], state)
                    self.assertEqual(event[side]["evidence"][0]["field_evidence"], box)
                self.assertEqual(s.cli("export-signals", *f.UP, "--output", s.work / "up.csv",
                                       offline=True)["written"], 0)

    def test_ac77_saved_rule_respects_unknown_despite_raw_numeric_amount(self):
        s = self.scenario()
        s.import_rows(imported(f.T1, 30, percent(30)))
        rule = s.work / "rise.json"
        s.cli("rule-save", "--name", "rise", "--revision", "1", "--input", s.input("spec.json", f.UP_RULE),
              "--output", rule, offline=True)
        check = ("check", "--rule", rule, "--state", s.work / "state.json", "--output")
        self.assertEqual(s.cli(*check, s.work / "first.json", at=f.T1, offline=True)["outcome"], "BASELINE")
        s.import_rows(imported(f.T2, 50, {"state": "UNKNOWN"}))
        self.assertEqual(s.cli("search", "--percent-min", "50", "--status", "all", offline=True)["counts"],
                         {"match": 0, "review": 1, "exclude": 0})
        report = s.cli(*check, s.work / "next.json", at=f.T2, offline=True)
        self.assertEqual(report["outcome"], "INCOMPARABLE")
        self.assertEqual([r["status"] for r in report["new_events"]], ["INCOMPARABLE"])
        self.assert_blocked(report["new_events"][0]["event"], "unknown")

    def test_ac77_missing_or_unknown_version_uses_the_standard_amount(self):
        for version in (None, "independent-v2"):
            with self.subTest(version=version):
                s = self.scenario()
                s.import_rows(imported(f.T1, 30, percent(30), version), imported(f.T2, 50, percent(45), version))
                changes = self.changes(s, "commission")
                self.assertEqual([(e["delta"], e["unit"]) for e in changes], [("15", "percentage_point")])
                self.assertEqual(changes[0]["after"]["value"]["value"], percent(45))
                self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])

    def test_ac77_unknown_duration_cannot_be_promoted_by_klibon_raw_months(self):
        s = self.scenario()
        for at, amount, duration in ((f.T1, 30, "12 months"), (f.T2, 50, {"state": "UNKNOWN"})):
            s.import_rows(f.full_row(at, source=f.K, version="v1", recurring=True, duration=duration,
                                     commission=percent(amount), raw={"commission": {
                                         "type": "percent", "percent": amount, "duration_months": 12,
                                         "recurring": True}}))
        events = self.changes(s, "commission")
        self.assertEqual(len(events), 1)
        self.assert_blocked(events[0], "duration_unresolved")
        self.assertEqual(events[0]["after"]["basis"]["duration"]["value"]["state"], "UNKNOWN")

    def test_ac78_dollar_symbol_cannot_confirm_a_euro_amount(self):
        for rate in ("$50", "$50 EUR"):
            with self.subTest(rate=rate):
                s = self.directory((f.T1, f.open_fee(10, mode="flat", currency="EUR", rate="€10")),
                                   (f.T2, f.open_fee(50, mode="flat", currency="EUR", rate=rate)))
                row = s.latest(f.O_ID)["observation"]
                self.assertEqual((row["raw"]["commission"]["rate"], row["raw"]["commission"]["currency"]),
                                 (rate, "EUR"))
                self.assertEqual(s.cli("search", "--fixed-min", "50", "EUR", "--status", "all",
                                       offline=True)["counts"], {"match": 0, "review": 1, "exclude": 0})
                self.assertEqual(row["commission"]["value"], {"mode": "conditional", "rate": rate})
                events = self.changes(s, "commission")
                self.assertEqual(len(events), 1)
                self.assert_blocked(events[0], "composite_rate")

    def test_ac78_dollar_sign_preserves_compatible_codes_and_never_supplies_one(self):
        for code in ("USD", "CAD", "AUD", "NZD", "HKD", "SGD"):
            with self.subTest(code=code):
                s = self.directory((f.T1, f.open_fee(10, mode="flat", currency=code, rate="$10")),
                                   (f.T2, f.open_fee(50, mode="flat", currency=code, rate=f"$50 {code}")))
                self.assertEqual([(e["delta"], e["unit"]) for e in self.changes(s, "commission")], [("40", code)])
        s = self.directory((f.T1, f.open_fee(50, mode="flat", rate="$50")))
        self.assertEqual(s.latest(f.O_ID)["observation"]["commission"]["state"], "UNKNOWN")

    def test_ac78_old_dollar_quote_is_not_a_euro_baseline(self):
        old = imported(f.T1, 10, {"mode": "fixed", "amount": 10, "currency": "EUR"})
        old["raw"]["commission"] = f.open_fee(10, mode="flat", currency="EUR", rate="$10")["commission"]
        s = self.scenario()
        s.import_rows(old)
        s.sync(f.O, at=f.T2, grant="synthetic",
               wire=[f.o(f.open_fee(50, mode="flat", currency="EUR", rate="€50"))])
        changes = self.changes(s, "commission")
        self.assertEqual(len(changes), 1)
        self.assert_blocked(changes[0], "composite_rate")
        history = s.cli("history", "--id", f.O_ID, offline=True)["rows"]
        self.assertEqual(history[0]["versions"][0]["observation"]["commission"]["value"], old["commission"])

    def test_ac79_rate_text_stays_visible_when_conditions_also_change(self):
        first = f.open_fee(30, mode="unknown", rate="Invite only")
        for conditions in ("per sale", "New customers only"):
            with self.subTest(conditions=conditions):
                last = f.open_fee(30, mode="unknown", rate="Contact partner", conditions=conditions)
                s = self.directory((f.T1, first), (f.T2, last), (f.T3, last))
                self.assertEqual(len(self.changes(s, "conditions")), int(conditions != "per sale"))
                self.assertEqual(self.changes(s, "commission"), [])
                found = s.cli("signals", "--field", "quote", offline=True)["rows"]
                self.assertEqual(len(found), 1)
                event = found[0]["event"]
                self.assert_blocked(event, "text_only")
                output = s.work / "quote.csv"
                self.assertEqual(s.cli("export-signals", "--field", "quote", "--output", output,
                                       offline=True)["written"], 1)
                exported, = csv_records(output)
                for side, item in (("before", first), ("after", last)):
                    expected = {"commission": item["commission"]}
                    self.assertEqual(event[side]["value"]["value"], expected)
                    self.assertEqual(json.loads(exported[side]), expected)

    def test_ac79_a_condition_change_alone_is_not_a_second_quote_change(self):
        first = f.open_fee(30, mode="unknown", rate="Invite only")
        last = f.open_fee(30, mode="unknown", rate="Invite only", conditions="New customers only")
        s = self.directory((f.T1, first), (f.T2, last))
        self.assertEqual(len(self.changes(s, "conditions")), 1)
        self.assertEqual(self.changes(s, "quote"), [])

    def test_ac80_only_related_raw_conflicts_block_each_numeric_field(self):
        variants = [
            ("restrictions", dict(f.O_A, restrictions=["No ads"]), None),
            ("payout", dict(f.O_A, payout=dict(f.O_A["payout"], methods=["Wire"])), "payout"),
            ("commission", f.open_fee(30, rate="30"), "commission"),
        ]
        for name, other, blocked in variants:
            with self.subTest(conflict=name):
                third = dict(f.open_fee(50), payout={"minimum": 35, "currency": "USD"})
                fourth = dict(f.open_fee(70), payout={"minimum": 45, "currency": "USD"})
                s = self.directory((f.T1, f.O_A), (f.T2, f.O_A), (f.T2, other), (f.T3, third), (f.T4, fourth))
                self.assertEqual([(e["observed_at"], e["reason"]) for e in self.changes(s, "quote")],
                                 [(f.T2, "quote_conflict"), (f.T3, "quote_conflict")])
                for field, delta, unit in (("commission", "20", "percentage_point"), ("payout", "10", "USD")):
                    changes = self.changes(s, field)
                    self.assertEqual([e["observed_at"] for e in changes], [f.T3, f.T4])
                    if field == blocked:
                        self.assert_blocked(changes[0], "quote_conflict")
                    comparable = changes[1:] if field == blocked else changes
                    for event in comparable:
                        self.assertEqual((event["comparable"], event["delta"], event["unit"]), (True, delta, unit))
                hits = s.cli("signals", *f.UP, offline=True)["rows"]
                self.assertEqual([r["event"]["observed_at"] for r in hits],
                                 [f.T4] if blocked == "commission" else [f.T3, f.T4])

    def test_ac80_same_key_conflict_blocks_both_edges_and_then_recovers(self):
        s = self.directory((f.T1, f.O_A), (f.T2, f.open_fee(50)), (f.T2, f.open_fee(50, rate="50")),
                           (f.T3, f.open_fee(70)), (f.T4, f.open_fee(90)))
        changes = self.changes(s, "commission")
        self.assertEqual([e["observed_at"] for e in changes], [f.T2, f.T3, f.T4])
        for event in changes[:2]:
            self.assert_blocked(event, "quote_conflict")
        hits = s.cli("signals", *f.UP, offline=True)["rows"]
        self.assertEqual([(r["event"]["observed_at"], r["event"]["delta"]) for r in hits], [(f.T4, "20")])

    def test_ac81_merged_quote_uses_each_keys_actual_previous_observation(self):
        first = dict(f.O_U, payout={"minimum": 20, "currency": "USD"})
        last = dict(f.O_U, commission=dict(f.O_U["commission"], rate="70%", value=70),
                    payout={"minimum": 30, "currency": "USD"})
        s = self.directory((f.T1, first), (f.T2, f.O_U), (f.T3, last))
        quotes = self.changes(s, "quote")
        self.assertEqual(len(quotes), 1)
        event = quotes[0]
        self.assertEqual(event["observed_at"], f.T3)
        self.assert_blocked(event, "text_only")
        before = event["before"]
        self.assertEqual(before["value"]["value"], {"commission": f.O_U["commission"], "payout": first["payout"]})
        self.assertEqual(event["after"]["observed_at"], f.T3)
        output = s.work / "merged.csv"
        self.assertEqual(s.cli("export-signals", "--field", "quote", "--output", output, offline=True)["written"], 1)
        exported, = csv_records(output)
        with self.subTest(channel="JSON"):
            self.assertIsNone(before["observed_at"])
            self.assertIn("evidence_by_key", before)
            self.assertEqual(set(before["evidence_by_key"]), {"commission", "payout"})
            for key, at in (("commission", f.T2), ("payout", f.T1)):
                refs = before["evidence_by_key"][key]
                self.assertEqual([(r["observed_at"], r["source_url"]) for r in refs], [(at, f.O_URL + "/U")])
                self.assertTrue(refs[0]["observation_id"])
                self.assertIn(refs[0], before["evidence"])
        with self.subTest(channel="CSV"):
            self.assertEqual((exported["before_observed_at"], exported["after_observed_at"]), ("", f.T3))
            prior = json.loads(exported["before"])
            self.assertIn("_evidence_by_key", prior)
            self.assertIn("evidence_by_key", before)
            self.assertEqual(prior.pop("_evidence_by_key"), before["evidence_by_key"])
            self.assertEqual(prior, before["value"]["value"])
            self.assertEqual(json.loads(exported["after"]), event["after"]["value"]["value"])

    def test_ac81_same_time_keeps_one_timestamp_and_plain_quote_values(self):
        first = dict(f.O_U, payout={"minimum": 20, "currency": "USD"})
        last = dict(f.O_U, commission=dict(f.O_U["commission"], rate="70%", value=70),
                    payout={"minimum": 30, "currency": "USD"})
        s = self.directory((f.T1, first), (f.T2, last))
        output = s.work / "simple.csv"
        self.assertEqual(s.cli("export-signals", "--field", "quote", "--output", output, offline=True)["written"], 1)
        exported, = csv_records(output)
        for side, at, item in (("before", f.T1, first), ("after", f.T2, last)):
            self.assertEqual(exported[side + "_observed_at"], at)
            self.assertEqual(json.loads(exported[side]), {"commission": item["commission"], "payout": item["payout"]})

    def test_ac77_unrecognized_raw_structure_keeps_imported_observed_state(self):
        for raw in ("not-an-object", {}, {"unrelated": 1}):
            with self.subTest(raw=raw):
                s = self.scenario()
                s.import_rows(f.full_row(f.T1, source="openaffiliate-api", source_url=f.O_URL + "/A",
                                         version="api-v1", verified=True, commission=percent(30),
                                         raw={"commission": raw}))
                self.assertEqual(s.latest(f.O_ID)["observation"]["commission"],
                                 {"state": "OBSERVED", "value": percent(30)})
                s.sync(f.O, at=f.T2, grant="synthetic", wire=[f.o(f.open_fee(50))])
                changes = self.changes(s, "commission")
                self.assertEqual([(e["delta"], e["unit"]) for e in changes], [("20", "percentage_point")])
                self.assertEqual(changes[0]["before"]["evidence"][0]["field_evidence"],
                                 {"state": "OBSERVED", "value": percent(30)})

    def test_ac77_reinterpreted_evidence_reports_effective_field_state(self):
        s = self.scenario()
        s.import_rows(f.full_row(f.T1, source="openaffiliate-api", source_url=f.O_URL + "/A",
                                 version="api-v1", verified=True, commission={"mode": "percent", "amount": 50},
                                 raw={"commission": f.open_fee(50, rate="50% then 20%")["commission"]}))
        s.sync(f.O, at=f.T2, grant="synthetic", wire=[f.o(f.open_fee(70))])
        changes = self.changes(s, "commission")
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["before"]["value"]["value"], {"mode": "conditional", "rate": "50% then 20%"})
        self.assertEqual(changes[0]["before"]["evidence"][0]["field_evidence"],
                         {"state": "OBSERVED", "value": {"mode": "conditional", "rate": "50% then 20%"}})

    def test_ac78_historical_dollar_conflict_is_reviewed_in_search(self):
        old = imported(f.T1, 10, {"mode": "fixed", "amount": 10, "currency": "EUR"})
        old["raw"]["commission"] = f.open_fee(10, mode="flat", currency="EUR", rate="$10")["commission"]
        s = self.scenario()
        s.import_rows(old)
        self.assertEqual(s.cli("search", "--fixed-min", "10", "EUR", "--status", "all",
                               offline=True)["counts"], {"match": 0, "review": 1, "exclude": 0})
        s.sync(f.O, at=f.T2, grant="synthetic",
               wire=[f.o(f.open_fee(50, mode="flat", currency="EUR", rate="€50"))])
        self.assertEqual(s.cli("search", "--fixed-min", "50", "EUR", "--status", "all",
                               offline=True)["counts"], {"match": 1, "review": 0, "exclude": 0})

    def test_ac78_historical_multirate_is_reviewed_in_search(self):
        s = self.scenario()
        s.import_rows(f.full_row(f.T1, source="openaffiliate-api", source_url=f.O_URL + "/A",
                                 version="api-v1", verified=True, commission={"mode": "percent", "amount": 50},
                                 raw={"commission": f.open_fee(50, rate="50% then 20%")["commission"]}))
        self.assertEqual(s.cli("search", "--percent-min", "50", "--status", "all",
                               offline=True)["counts"], {"match": 0, "review": 1, "exclude": 0})

    def test_ac79_klibon_partial_terms_do_not_hide_a_percent_change(self):
        s = self.scenario()
        for at, amount in ((f.T1, 15), (f.T2, 50)):
            terms = f"{amount}% on some products"
            s.sync(f.K, at=at, grant="synthetic", wire=[f.k(dict(
                f.K_A, terms=terms, commission=dict(f.K_A["commission"], percent=amount)))])
        quotes = self.changes(s, "quote")
        self.assertEqual(len(quotes), 1)
        self.assert_blocked(quotes[0], "text_only")
        self.assertEqual([quotes[0][side]["value"]["value"]["commission"]["percent"]
                          for side in ("before", "after")], [15, 50])

    def test_ac79_conditional_value_does_not_hide_an_independent_raw_change(self):
        first = dict(f.O_A, commission=dict(f.O_A["commission"], value=30, rate="30%", conditions="per sale"))
        last = dict(f.O_A, commission=dict(f.O_A["commission"], value=50, rate="30%", conditions="per sale only"))
        s = self.directory((f.T1, first), (f.T2, last))
        quotes = self.changes(s, "quote")
        self.assertEqual(len(quotes), 1)
        self.assert_blocked(quotes[0], "text_only")
        self.assertEqual([quotes[0][side]["value"]["value"]["commission"]["value"]
                          for side in ("before", "after")], [30, 50])

    def test_ac81_conflict_side_keeps_per_key_evidence_in_json_and_csv(self):
        no_payout = dict(f.O_A)
        del no_payout["payout"]
        conflict = dict(no_payout, commission=dict(f.O_A["commission"], rate="30"))
        last = dict(f.open_fee(50), payout=dict(f.O_A["payout"], minimum=35, methods=["PayPal"]))
        s = self.directory((f.T1, f.O_A), (f.T2, no_payout), (f.T2, conflict), (f.T3, last))
        quotes = [e for e in s.events() if e["field"] == "quote" and e["observed_at"] == f.T3]
        self.assertEqual(len(quotes), 1)
        event = quotes[0]
        before = event["before"]
        self.assertIsNone(before["observed_at"])
        self.assertEqual(before["value"]["state"], "CONFLICT")
        self.assertEqual(set(before["evidence_by_key"]), {"commission", "payout"})
        self.assertEqual([r["observed_at"] for r in before["evidence_by_key"]["commission"]], [f.T2, f.T2])
        self.assertEqual([r["observed_at"] for r in before["evidence_by_key"]["payout"]], [f.T1])
        output = s.work / "conflict.csv"
        self.assertEqual(s.cli("export-signals", "--field", "quote", "--output", output,
                               offline=True)["written"], 2)
        exported, = [row for row in csv_records(output) if row["observed_at"] == f.T3]
        self.assertEqual(exported["before_observed_at"], "")
        payload = json.loads(exported["before"])
        self.assertEqual(payload.pop("_evidence_by_key"), before["evidence_by_key"])
        self.assertEqual(payload, before["value"])

    def test_ac77_historical_numeric_rate_uses_the_same_validation_as_new_sync(self):
        s = self.scenario()
        s.sync(f.O, at=f.T1, grant="synthetic", wire=[f.o(f.open_fee(30))])
        raw = {"mode": "percentage", "value": 70, "rate": 50, "type": "one-time", "conditions": "per sale"}
        s.import_rows(f.full_row(f.T2, source="openaffiliate-api", source_url=f.O_URL + "/A",
                                 version="api-v1", verified=True, commission=percent(70),
                                 raw={"commission": raw}))
        changes = self.changes(s, "commission")
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["after"]["value"]["value"], {"mode": "conditional", "rate": "50"})
        self.assert_blocked(changes[0], "composite_rate")
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])

    def test_ac77_illegal_raw_values_do_not_raise_or_promote_evidence(self):
        illegal = [
            {"mode": "percentage", "value": "oops", "rate": "50%"},
            {"mode": "percentage", "value": -1, "rate": "50%"},
            {"mode": "flat", "value": 70, "currency": "USD", "rate": ["x"]},
            {"mode": "bogus", "value": 70},
        ]
        for raw in illegal:
            with self.subTest(raw=raw):
                s = self.scenario()
                s.import_rows(f.full_row(f.T1, source="openaffiliate-api", source_url=f.O_URL + "/A",
                                         version="api-v1", verified=True, commission=percent(70),
                                         raw={"commission": raw}))
                s.sync(f.O, at=f.T2, grant="synthetic", wire=[f.o(f.open_fee(30))])
                changes = self.changes(s, "commission")
                self.assertEqual(len(changes), 1)
                self.assert_blocked(changes[0], "unknown")
                self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])

    def test_ac79_conditional_quote_restored_to_normal_keeps_both_raw_amounts(self):
        first = dict(f.open_fee(50, mode="flat", currency="USD", rate="up to $50"))
        last = dict(f.open_fee(30, mode="flat", currency="USD", rate="$30"))
        s = self.directory((f.T1, first), (f.T2, last))
        quotes = self.changes(s, "quote")
        self.assertEqual(len(quotes), 1)
        self.assert_blocked(quotes[0], "text_only")
        self.assertEqual([quotes[0][side]["value"]["value"]["commission"]["value"]
                          for side in ("before", "after")], [50, 30])

    def test_ac81_same_instant_conflict_keeps_real_observation_combinations(self):
        first = dict(f.O_A, commission=dict(f.O_A["commission"], rate="30%"),
                     payout={"minimum": 25, "currency": "USD", "methods": ["Wire"]})
        second = dict(f.O_A, commission=dict(f.O_A["commission"], rate="31%"),
                      payout={"minimum": 30, "currency": "USD", "methods": ["PayPal"]})
        s = self.directory((f.T1, f.O_A), (f.T2, first), (f.T2, second), (f.T3, f.open_fee(50)))
        quotes = [e for e in self.changes(s, "quote") if e["observed_at"] == f.T2]
        self.assertEqual(len(quotes), 1)
        event = quotes[0]
        self.assertEqual(event["after"]["value"]["state"], "CONFLICT")
        expected = {(item["commission"]["rate"], tuple(item["payout"]["methods"]))
                    for item in ({"commission": first["commission"], "payout": first["payout"]},
                                 {"commission": second["commission"], "payout": second["payout"]})}
        self.assertEqual(len(event["after"]["value"]["versions"]), 2)
        self.assertEqual({(item["value"]["commission"]["rate"], tuple(item["value"]["payout"]["methods"]))
                          for item in event["after"]["value"]["versions"]}, expected)
        output = s.work / "pairs.csv"
        self.assertEqual(s.cli("export-signals", "--field", "quote", "--output", output,
                               offline=True)["written"], 2)
        exported, = [row for row in csv_records(output) if row["observed_at"] == f.T2]
        rendered = [json.loads(piece) for piece in exported["after"].split(" | ")]
        self.assertEqual(len(rendered), 2)
        self.assertEqual({(item["commission"]["rate"], tuple(item["payout"]["methods"])) for item in rendered}, expected)
