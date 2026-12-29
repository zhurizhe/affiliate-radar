"""AC-65–67: independently reconcile offline query, events, check and CSV."""
from collections import Counter

from tests import sync_v04_fixtures as f
from tests.sync_v04_support import SyncCase, csv_records, manifest


class Research(SyncCase):
    def assert_shortlist(self, s):
        select = s.cli("search", "--percent-min", "30", "--status", "all", offline=True)
        self.assertEqual(select["counts"], {"match": 1, "review": 1, "exclude": 1})
        actual = {plan["status"]: plan for plan in select["rows"]}
        self.assertEqual({status: row["id"] for status, row in actual.items()},
                         {"match": f.O_ID, "review": f.U_ID, "exclude": f.K_ID})
        stats = s.cli("stats", "--by", "category", offline=True)
        self.assertEqual(stats["total"], 3)
        for field in ("commission", "cookie_days"):
            self.assertEqual(tuple(stats["coverage"][field][key] for key in ("numerator", "denominator")), (2, 3))
        self.assertEqual(stats["distribution"], [{"state": "OBSERVED", "key": "backup", "count": 3}])
        grouped = s.cli("group", "--by", "category", offline=True)
        group, = grouped["groups"]
        self.assertEqual((group["key"], group["count"]), ("backup", 3))
        self.assertCountEqual([row["id"] for row in group["members"]], [f.K_ID, f.O_ID, f.U_ID])
        comparison = s.cli("compare", f.K_ID, f.O_ID, offline=True)
        self.assertEqual(comparison["ids"], [f.K_ID, f.O_ID])
        self.assertEqual([cell[0]["value"]["amount"] for cell in comparison["columns"]["commission"]], [15, 30])
        self.assertEqual(comparison["columns"]["source_url"], [["https://klibon.com/programs/A"], [f.O_URL + "/A"]])
        for status in ("match", "review"):
            output = s.work / (status + ".csv")
            extra = ("--status", "review") if status == "review" else ()
            result = s.cli("export-plans", "--percent-min", "30", *extra, "--output", output, offline=True)
            self.assertEqual(result["written"], 1)
            exported, = csv_records(output)
            query = actual[status]
            self.assertEqual((exported["id"], exported["status"], exported["observed_at"]), (query["id"], status, f.T1))
            reason, = query["reasons"]
            self.assertEqual(reason["reason"], "satisfied" if status == "match" else "UNKNOWN")
            self.assertEqual(exported["reasons"], "percent_min=30: match" if status == "match" else "percent_min=30: review (UNKNOWN)")
            self.assertEqual((exported["commission"], exported["commission_state"]),
                             ("30%", "OBSERVED") if status == "match" else ("", "UNKNOWN"))

    def test_ac65_search_stats_group_compare_and_exports_use_synced_data_offline(self):
        s = self.scenario()
        s.sync(grant="synthetic", wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)])
        before = manifest(s.work)
        self.assert_shortlist(s)
        after = manifest(s.work)
        self.assertEqual({name: after[name] for name in before}, before)
        self.assertEqual(after.keys() - before.keys(), {"match.csv", "review.csv"})

    def test_ac65_independent_normalized_rows_check_reporting_and_csv_on_old_cli(self):
        s = self.scenario()
        s.import_rows(
            f.full_row(source=f.K, source_url="https://klibon.com/programs/A",
                       commission={"mode": "percent", "amount": 15}, cookie_days=30),
            f.full_row(source="openaffiliate-api", source_url=f.O_URL + "/A", cookie_days=0),
            f.full_row(source="openaffiliate-api", slug="U", merchant="Elm", source_url=f.O_URL + "/U",
                       commission={"state": "UNKNOWN", "reason": "unverified"}, cookie_days=None),
        )
        self.assert_shortlist(s)

    def test_ac66_single_twenty_point_change_with_committed_evidence_and_saved_rule(self):
        self.check_rise(via_sync=True)

    def test_ac66_saved_rule_and_twenty_point_oracle_on_standard_import(self):
        self.check_rise(via_sync=False)

    def check_rise(self, *, via_sync):
        s = self.scenario()
        spec = s.input("commission-rule.json", f.UP_RULE)
        rule = s.work / "saved-rule.json"
        state = s.work / "check-state.json"
        s.cli("rule-save", "--name", "commission", "--revision", "1", "--input", spec, "--output", rule, offline=True)
        results = []
        for at, o_row, count, expected in [
            (f.T1, f.O_A, (2, 3, 3), "BASELINE"), (f.T2, f.open_fee(50), (4, 6, 4), "MATCH"),
            (f.T3, f.open_fee(50), (6, 9, 4), "EMPTY_WINDOW"),
        ]:
            if via_sync:
                s.sync(grant="synthetic", at=at, wire=[f.k(f.K_A), f.o(o_row, f.O_U)])
                self.assertEqual(s.counts(), count)
            else:
                s.import_rows(
                    f.full_row(at, source=f.K, commission={"mode": "percent", "amount": 15}),
                    f.full_row(at, source="openaffiliate-api", source_url=f.O_URL + "/A", version="api-v1",
                               commission={"mode": "percent", "amount": 30 if at == f.T1 else 50}),
                    f.full_row(at, source="openaffiliate-api", slug="U", merchant="Elm", commission=None),
                )
                self.assertEqual(s.counts(), (0, *count[1:]))
            record = s.cli("check", "--rule", rule, "--state", state, "--output", s.work / f"check-{at[8:10]}.json",
                           at=at, offline=True)
            self.assertEqual(record["outcome"], expected)
            results.append(record)
        self.assertEqual([len(r["new_events"]) for r in results], [0, 1, 0])
        self.assertEqual((results[0]["from_seq"], results[0]["through_seq"], results[1]["through_seq"], results[2]["through_seq"]),
                         (0, 3, 4, 4))
        change, = results[1]["new_events"]
        self.assertEqual(change["status"], "MATCH")
        history = s.cli("history", "--id", f.O_ID, offline=True)["rows"]
        self.assertEqual([(point["observed_at"], point["versions"][0]["observation"]["commission"]["value"]["amount"])
                          for point in history], [(f.T1, 30), (f.T2, 50), (f.T3, 50)])
        events = s.events()
        self.assertEqual(Counter(event["type"] for event in events), {"first_observed": 3, "field_changed": 1})
        rise, = [event for event in events if event["type"] == "field_changed"]
        self.assertEqual((rise["plan_id"], rise["observed_at"], rise["field"], rise["delta"], rise["direction"], rise["unit"]),
                         (f.O_ID, f.T2, "commission", "20", "up", "percentage_point"))
        self.assertEqual(change["event"], rise)
        for side, at, amount in [("before", f.T1, 30), ("after", f.T2, 50)]:
            point = rise[side]
            self.assertEqual((point["observed_at"], point["value"]["value"]["amount"]), (at, amount))
            self.assertEqual(point["basis"]["event"]["value"]["value"], "sale")
            self.assertEqual(point["basis"]["conditions"]["value"]["value"], "per sale")
            evidence, = point["evidence"]
            self.assertEqual((evidence["observed_at"], evidence["version"], evidence["source_url"]), (at, "api-v1", f.O_URL + "/A"))
        hits = s.cli("signals", *f.UP, offline=True)["rows"]
        self.assertEqual([row["event"] for row in hits], [rise])
        output = s.work / "signals.csv"
        summary = s.cli("export-signals", "--rule", rule, "--output", output, offline=True)
        self.assertEqual(summary["written"], 1)
        exported, = csv_records(output)
        self.assertEqual(tuple(exported[key] for key in ("plan_id", "event_type", "field", "observed_at", "delta", "direction", "unit",
                                                         "before_observed_at", "after_observed_at")),
                         (f.O_ID, "field_changed", "commission", f.T2, "20", "up", "percentage_point", f.T1, f.T2))
        up_21 = ("--field", "commission", "--direction", "up", "--minimum", "21", "--unit", "percentage_point")
        self.assertEqual(s.cli("signals", *up_21, offline=True)["rows"], [])
        out_21 = s.work / "signals-21.csv"
        self.assertEqual(s.cli("export-signals", *up_21, "--output", out_21, offline=True)["written"], 0)
        self.assertEqual(csv_records(out_21), [])

    def test_ac67_unresolved_unknown_middle_and_same_instant_conflict_never_emit_numeric_rises(self):
        self.check_incomparable(via_sync=True)

    def test_ac67_incomparable_oracle_on_standard_import(self):
        self.check_incomparable(via_sync=False)

    def check_incomparable(self, *, via_sync):
        cases = [
            ("no_event", [(f.T1, f.open_fee(30, conditions="")), (f.T2, f.open_fee(50, conditions=""))],
             [(f.T1, f.T2, "event_unresolved")]),
            ("no_duration", [(f.T1, f.open_fee(30, type="recurring")), (f.T2, f.open_fee(50, type="recurring"))],
             [(f.T1, f.T2, "duration_unresolved")]),
            ("unknown_middle", [(f.T1, f.O_A), (f.T2, f.open_fee(30, mode="unknown")), (f.T3, f.open_fee(50))],
             [(f.T1, f.T2, "unknown"), (f.T2, f.T3, "unknown")]),
            ("conflict", [(f.T1, f.O_A), (f.T2, f.O_A), (f.T2, f.open_fee(50))], [(f.T1, f.T2, "commission_conflict")]),
        ]
        for case, snapshots, expected in cases:
            with self.subTest(case=case):
                s = self.scenario()
                for at, item in snapshots:
                    if via_sync:
                        s.sync(f.O, at=at, grant="synthetic", wire=[f.o(item)])
                    else:
                        missing = case == "unknown_middle" and at == f.T2
                        s.import_rows(f.full_row(
                            at, source="openaffiliate-api", recurring=case == "no_duration",
                            event=None if case == "no_event" else "sale",
                            conditions=None if case == "no_event" else "per sale",
                            commission=None if missing else {"mode": "percent", "amount": item["commission"]["value"]},
                        ))
                self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])
                if case == "conflict":
                    versions = s.cli("history", "--id", f.O_ID, offline=True)["rows"][-1]
                    self.assertIn("commission", versions["conflicts"])
                    self.assertCountEqual([v["observation"]["commission"]["value"]["amount"] for v in versions["versions"]], [30, 50])
                    self.assertEqual(versions["observed_at"], f.T2)
                changes = [event for event in s.events("--id", f.O_ID) if event["field"] == "commission"]
                self.assertEqual([(event["before"]["observed_at"], event["after"]["observed_at"], event["reason"])
                                  for event in changes], expected)
                self.assertTrue(all((e["delta"], e["unit"], e["direction"], e["comparable"]) ==
                                    (None, None, None, False) for e in changes))
                out = s.work / "no-rises.csv"
                self.assertEqual(s.cli("export-signals", *f.UP, "--output", out, offline=True)["written"], 0)
                self.assertEqual(csv_records(out), [])

    def test_ac67a_free_text_conditions_change_is_queryable_but_numeric_rule_is_incomparable(self):
        s = self.scenario()
        for at, value in ((f.T1, 30), (f.T2, 50)):
            s.sync(f.O, at=at, grant="synthetic",
                   wire=[f.o(f.open_fee(value, conditions="For every completed sale"))])
        rows = s.cli("signals", "--event", "field_changed", offline=True)["rows"]
        self.assertEqual([(row["event"]["plan_id"], row["event"]["field"], row["status"]) for row in rows],
                         [(f.O_ID, "commission", "MATCH")])
        event = rows[0]["event"]
        self.assertEqual((event["comparable"], event["reason"], event["delta"], event["direction"], event["unit"]),
                         (False, "event_unresolved", None, None, None))
        self.assertEqual((event["before"]["observed_at"], event["after"]["observed_at"]), (f.T1, f.T2))
        self.assertEqual((event["before"]["value"]["value"]["amount"], event["after"]["value"]["value"]["amount"]),
                         (30, 50))
        output = s.work / "changes.csv"
        self.assertEqual(s.cli("export-signals", "--event", "field_changed", "--output", output, offline=True)["written"], 1)
        exported, = csv_records(output)
        self.assertEqual(tuple(exported[key] for key in ("plan_id", "event_type", "field", "before", "after",
                                                         "comparable", "delta", "direction", "unit", "reason")),
                         (f.O_ID, "field_changed", "commission", "30%", "50%", "false", "", "", "", "event_unresolved"))
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])
        candidates = s.cli("signals", *f.UP, "--status", "incomparable", offline=True)["rows"]
        self.assertEqual([(row["status"], row["event"]["reason"]) for row in candidates],
                         [("INCOMPARABLE", "event_unresolved")])
        self.assertEqual(s.cli("export-signals", *f.UP, "--output", s.work / "rises.csv", offline=True)["written"], 0)
        self.assertEqual(csv_records(s.work / "rises.csv"), [])

    def test_ac67b_duration_change_is_one_change_without_commission_numeric_change(self):
        s = self.scenario()
        base = f.O_A["commission"]
        for at, duration in ((f.T1, "12 months"), (f.T2, "6 months")):
            fee = dict(base, type="recurring", duration=duration)
            s.sync(f.O, at=at, grant="synthetic", wire=[f.o(dict(f.O_A, commission=fee))])
        changes = s.cli("signals", "--field", "duration", "--event", "field_changed", offline=True)["rows"]
        self.assertEqual([(row["event"]["field"], row["event"]["before"]["value"]["value"],
                           row["event"]["after"]["value"]["value"], row["event"]["comparable"],
                           row["event"]["reason"]) for row in changes],
                         [("duration", "12 months", "6 months", False, "text_only")])
        self.assertEqual(s.cli("signals", "--field", "commission", "--event", "field_changed", offline=True)["rows"], [])
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])
        output = s.work / "duration.csv"
        self.assertEqual(s.cli("export-signals", "--field", "duration", "--event", "field_changed",
                               "--output", output, offline=True)["written"], 1)
        exported, = csv_records(output)
        self.assertEqual((exported["field"], exported["before"], exported["after"], exported["comparable"],
                          exported["delta"]), ("duration", "12 months", "6 months", "false", ""))

    def test_ac67c_quote_text_only_changes_are_queryable_without_single_value_rises(self):
        verified = self.scenario()
        for at, rate in ((f.T1, "50% then 20%"), (f.T2, "50% then 10%")):
            verified.sync(f.O, at=at, grant="synthetic", wire=[f.o(f.open_fee(50, rate=rate))])
        history = verified.cli("history", "--id", f.O_ID, offline=True)["rows"]
        self.assertEqual([point["versions"][0]["observation"]["raw"]["commission"]["rate"] for point in history],
                         ["50% then 20%", "50% then 10%"])
        changes = verified.cli("signals", "--event", "field_changed", "--field", "commission",
                               "--id", f.O_ID, offline=True)["rows"]
        self.assertEqual(len(changes), 1)
        event = changes[0]["event"]
        self.assertEqual((event["field"], event["comparable"], event["reason"], event["delta"], event["direction"]),
                         ("commission", False, "composite_rate", None, None))
        self.assertEqual((event["before"]["value"]["value"], event["after"]["value"]["value"]),
                         ({"mode": "conditional", "rate": "50% then 20%"},
                          {"mode": "conditional", "rate": "50% then 10%"}))
        self.assertEqual((event["before"]["observed_at"], event["after"]["observed_at"]), (f.T1, f.T2))
        output = verified.work / "quote-verified.csv"
        self.assertEqual(verified.cli("export-signals", "--event", "field_changed", "--field", "commission",
                                      "--id", f.O_ID, "--output", output, offline=True)["written"], 1)
        exported, = csv_records(output)
        self.assertEqual((exported["before"], exported["after"], exported["comparable"], exported["delta"]),
                         ("50% then 20%", "50% then 10%", "false", ""))
        self.assertEqual(verified.cli("signals", *f.UP, offline=True)["rows"], [])
        self.assertEqual(verified.cli("export-signals", *f.UP, "--output", verified.work / "quote-rises.csv",
                                      offline=True)["written"], 0)

        unverified = self.scenario()
        for at, value in ((f.T1, 80), (f.T2, 70)):
            unverified.sync(f.O, at=at, grant="synthetic",
                            wire=[f.o(dict(f.O_U, commission=dict(f.O_U["commission"], value=value, rate=f"{value}%")))])
        latest = unverified.latest(f.U_ID)["observation"]
        self.assertEqual(latest["commission"], {"state": "UNKNOWN", "reason": "unverified"})
        self.assertEqual([point["versions"][0]["observation"]["raw"]["commission"]["value"]
                          for point in unverified.cli("history", "--id", f.U_ID, offline=True)["rows"]], [80, 70])
        rows = unverified.cli("signals", "--event", "field_changed", "--id", f.U_ID, offline=True)["rows"]
        self.assertEqual(len(rows), 1)
        event = rows[0]["event"]
        self.assertEqual((event["field"], event["comparable"], event["reason"], event["delta"], event["direction"]),
                         ("quote", False, "text_only", None, None))
        self.assertEqual((event["before"]["value"]["value"]["commission"]["value"],
                          event["after"]["value"]["value"]["commission"]["value"]), (80, 70))
        self.assertEqual((event["before"]["observed_at"], event["after"]["observed_at"]), (f.T1, f.T2))
        output = unverified.work / "quote-unverified.csv"
        self.assertEqual(unverified.cli("export-signals", "--event", "field_changed", "--id", f.U_ID,
                                        "--output", output, offline=True)["written"], 1)
        exported, = csv_records(output)
        self.assertEqual((exported["field"], exported["comparable"], exported["delta"], exported["direction"]),
                         ("quote", "false", "", ""))
        self.assertIn('"value":80', exported["before"])
        self.assertIn('"value":70', exported["after"])
        self.assertEqual(unverified.cli("signals", *f.UP, offline=True)["rows"], [])

    def test_ac67c_quote_conflict_never_becomes_a_numeric_direction_or_bridges_periods(self):
        s = self.scenario()

        def quote(value):
            return dict(f.O_U, commission=dict(f.O_U["commission"], value=value, rate=f"{value}%"))

        for at, value in ((f.T1, 80), (f.T2, 70), (f.T2, 75), (f.T3, 60), (f.T4, 65)):
            s.sync(f.O, at=at, grant="synthetic", wire=[f.o(quote(value))])
        changes = s.cli("signals", "--event", "field_changed", "--field", "quote", "--id", f.U_ID, offline=True)["rows"]
        self.assertEqual([(row["event"]["observed_at"], row["event"]["reason"], row["event"]["comparable"],
                           row["event"]["delta"], row["event"]["direction"]) for row in changes],
                         [(f.T2, "quote_conflict", False, None, None),
                          (f.T3, "quote_conflict", False, None, None),
                          (f.T4, "text_only", False, None, None)])
        self.assertEqual(changes[0]["event"]["after"]["value"]["state"], "CONFLICT")
        self.assertEqual(changes[1]["event"]["before"]["value"]["state"], "CONFLICT")
        self.assertEqual(changes[2]["event"]["before"]["value"]["value"]["commission"]["value"], 60)
        self.assertEqual(changes[2]["event"]["after"]["value"]["value"]["commission"]["value"], 65)
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])
        self.assertEqual(s.latest(f.U_ID)["observation"]["commission"], {"state": "UNKNOWN", "reason": "unverified"})

    def test_ac67d_quote_change_is_not_lost_when_another_field_also_changes(self):
        s = self.scenario()
        for at, value, category in ((f.T1, 80, "backup"), (f.T2, 70, "cloud")):
            item = dict(f.O_U, category=category,
                        commission=dict(f.O_U["commission"], value=value, rate=f"{value}%"))
            s.sync(f.O, at=at, grant="synthetic", wire=[f.o(item)])
        rows = s.cli("signals", "--event", "field_changed", "--id", f.U_ID, offline=True)["rows"]
        self.assertEqual(sorted((row["event"]["field"], row["event"]["reason"]) for row in rows),
                         [("category", "text_only"), ("quote", "text_only")])
        quote = next(row["event"] for row in rows if row["event"]["field"] == "quote")
        self.assertEqual((quote["before"]["value"]["value"]["commission"]["value"],
                          quote["after"]["value"]["value"]["commission"]["value"]), (80, 70))
        self.assertEqual((quote["before"]["observed_at"], quote["after"]["observed_at"]), (f.T1, f.T2))
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])

    def test_ac67e_same_instant_quote_conflict_blocks_the_next_numeric_change(self):
        s = self.scenario()
        s.sync(f.O, at=f.T1, grant="synthetic", wire=[f.o(f.O_A)])
        s.sync(f.O, at=f.T2, grant="synthetic", wire=[f.o(f.O_A)])
        s.sync(f.O, at=f.T2, grant="synthetic",
               wire=[f.o(dict(f.O_A, commission=dict(f.O_A["commission"], rate="30")))])
        s.sync(f.O, at=f.T3, grant="synthetic", wire=[f.o(f.open_fee(50))])
        changes = [event for event in s.events("--id", f.O_ID) if event["field"] == "commission"]
        self.assertEqual([(event["observed_at"], event["reason"], event["comparable"], event["delta"])
                          for event in changes], [(f.T3, "quote_conflict", False, None)])
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])

    def test_ac67_later_klibon_list_does_not_clear_historical_detail(self):
        s = self.scenario()
        # Start before T1 so the second request, after the 510 ms wait, lands at T1.
        s.cli("collect", f.K, "--slug", "A", entry="legacy", at="2026-01-09T23:59:59.490000Z",
              wire=[f.k(f.K_A), f.k_detail()])
        s.sync(f.K, at=f.T2, wire=[f.k(f.K_A)])
        first, last = s.cli("history", "--id", f.K_ID, offline=True)["rows"]
        self.assertEqual((first["observed_at"], last["observed_at"]), (f.T1, f.T2))
        v1, = first["versions"]
        v2, = last["versions"]
        self.assertEqual(v1["observation"]["payout"]["value"], {"amount": 23, "currency": "EUR"})
        self.assertIn("payout", v1["field_coverage"])
        self.assertNotIn("payout", v2["field_coverage"])
        self.assertEqual((v1["observation_kind"], v2["observation_kind"]), ("detail", "list"))
        self.assertEqual([event for event in s.events() if event["field"] in ("payout", "restrictions", "quote")], [])
        listing = s.cli("search", "--payout-max", "25", "EUR", "--status", "all", offline=True)
        result, = listing["rows"]
        self.assertEqual((result["id"], result["status"]), (f.K_ID, "review"))
