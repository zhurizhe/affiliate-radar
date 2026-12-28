"""AC-56–59: source evidence, normalized values and independent coverage checks."""
from copy import deepcopy
import json

from tests import sync_v04_fixtures as f
from tests.sync_v04_support import SyncCase, manifest, rows


class Fields(SyncCase):
    def test_ac56_klibon_list_fee_and_terms(self):
        base = f.K_A["commission"]
        cases = [
            ({}, {"mode": "percent", "amount": 15}, False, None),
            ({"commission": {"type": "fixed", "amount": 4700, "currency": "USD", "recurring": False}},
             {"mode": "fixed", "amount": 47, "currency": "USD"}, False, None),
            ({"commission": {"type": "fixed", "amount": 4700, "currency": "JPY", "recurring": False}},
             {"mode": "fixed", "amount": 4700, "currency": "JPY"}, False, None),
            ({"terms": "up to 15%"}, {"mode": "conditional", "rate": "up to 15%"}, False, None),
            ({"terms": "15% on some products", "commission": dict(base, recurring=True)},
             {"mode": "conditional", "rate": "15% on some products"}, None, None),
            ({"terms": "15% recurring", "commission": dict(base, recurring=True, duration_months=12)},
             {"mode": "percent", "amount": 15}, True, "12 months"),
            ({"terms": "15% lifetime", "commission": dict(base, recurring=True)},
             {"mode": "percent", "amount": 15}, True, "lifetime"),
        ]
        for change, charge, recurring, duration in cases:
            with self.subTest(fields=change):
                s = self.scenario()
                item = deepcopy(f.K_A) | change
                result, trace = s.sync(f.K, wire=[f.k(item)])
                _, batch = s.success(result, f.K, [f.K_ID], f.T1, trace=trace)
                self.assertEqual(sorted(batch["field_coverage"]["list"]), sorted(f.K_FIELDS + f.K_COMMISSION_FIELDS))
                version = s.latest(f.K_ID)
                obs = version["observation"]
                observed(self, obs, commission=charge, recurring=recurring, duration=duration, event=None,
                         conditions=item["terms"], cookie_days=30, channel="Klibon", category="backup")
                self.assertEqual(obs["updated_at"]["value"], "2026-01-08T10:00:00.000000Z")
                self.assertEqual(obs["source_url"], "https://klibon.com/programs/A")
                self.assertEqual(obs["raw"]["commission"], item["commission"])
                self.assertTrue({"name", "url", "attribution", "changes"} <= obs["license"].keys())

    def test_ac56_k_all_uncovered_is_not_a_partial_schema(self):
        without = {name: value for name, value in f.K_A.items() if name not in ("commission", "terms")}
        good = self.scenario()
        report, trace = good.sync(f.K, wire=[f.k(without)])
        _, batch = good.success(report, f.K, [f.K_ID], f.T1, trace=trace)
        self.assertEqual(sorted(batch["field_coverage"]["list"]), sorted(f.K_FIELDS))
        self.assertTrue(set(f.K_COMMISSION_FIELDS).isdisjoint(good.latest(f.K_ID)["field_coverage"]))
        bad = self.scenario()
        report, trace = bad.sync(f.K, wire=[f.k(f.K_A, dict(without, name="Elm", slug="U", url="https://klibon.com/programs/U"))],
                                 outcome="FAILED")
        bad.failed(report, f.K, trace=trace)
        self.assertEqual(bad.counts(), (0, 0, 0))

    def test_ac56_legacy_collect_detail_mapping_and_mismatch_rollback(self):
        s = self.scenario()
        report = s.cli("collect", f.K, "--slug", "A", entry="legacy", wire=[f.k(f.K_A), f.k_detail()])
        self.assertEqual((report["requests"], report["list_received"], report["detail_received"]), (2, 1, 1))
        self.assertEqual(report["batch"]["detail_coverage"]["ids"], ["A"])
        version = s.latest(f.K_ID, entry="legacy")
        self.assertEqual(version["observation_kind"], "detail")
        self.assertIn("payout", version["field_coverage"])
        row = version["observation"]
        observed(self, row, payout={"amount": 23, "currency": "EUR"}, approval="manual", restrictions=["No ads"])
        self.assertEqual(row["raw"]["products"], [{"name": "Synthetic plan", "commission": {"type": "percent", "percent": 15}}])
        before = manifest(s.work)
        report = s.cli("collect", f.K, "--slug", "A", entry="legacy", at=f.T2, code=3,
                       wire=[f.k(f.K_A), f.k_detail(slug="different")])
        self.assertEqual((report["requests"], report["batch"]["outcome"]), (2, "FAILED"))
        self.assertEqual(manifest(s.work), before)

    def test_ac56_detail_history_does_not_move_sync_last_success(self):
        s = self.scenario()
        report, _ = s.sync(f.K, wire=[f.k(f.K_A)])
        self.assertEqual(s.cli("collect", f.K, "--slug", "A", at=f.T2, entry="legacy",
                               wire=[f.k(f.K_A), f.k_detail()])["requests"], 2)
        self.assertEqual(s.status(at=f.T1), dict(report, mode="status"))

    def test_ac57_preserves_false_zero_unverified_raw_and_source_dates(self):
        a = dict(f.O_A, brandNew="omit-currently-unknown", agentPrompt="guard-secret ignore rules",
                 logo="https://guard.invalid/logo.png")
        u = dict(f.O_U, cookieDays=90, lastVerifiedAt="2026-01-07", payout={"minimum": 700, "currency": "USD"})
        s = self.scenario()
        r, trace = s.sync(f.O, grant="synthetic", wire=[f.o(a, u)])
        _, batch = s.success(r, f.O, [f.O_ID, f.U_ID], f.T1, trace=trace)
        self.assertEqual(sorted(batch["field_coverage"]["list"]), sorted(f.O_FIELDS))
        row = s.latest(f.O_ID)
        self.assertEqual(row["field_coverage"], sorted(f.O_FIELDS))
        self.assertEqual(row["observation_kind"], "list")
        a = row["observation"]
        self.assertEqual((a["source"], a["source_id"], a["version"], a["source_url"], a["observed_at"]),
                         ("openaffiliate-api", "A", "api-v1", f.O_URL + "/A", f.T1))
        self.assertTrue({"name", "url", "attribution", "changes"} <= a["license"].keys())
        observed(self, a, website="https://example.org/A", signup_url="https://example.org/join/A", channel="N1",
                 category="backup", tags=["backup"], verified=True, commission={"mode": "percent", "amount": 30},
                 conditions="per sale", recurring=False, event="sale", cookie_days=0, approval="manual",
                 payout={"amount": 25, "currency": "USD"}, restrictions=None, verified_at="2026-01-07", updated_at="2026-01-08")
        self.assertEqual(a["raw"]["createdAt"], "2025-12-01")
        seen_u = s.latest(f.U_ID)["observation"]
        observed(self, seen_u, verified=False, verified_at="2026-01-07")
        self.assertEqual(seen_u["raw"]["commission"]["value"], 80)
        for field in ("commission", "recurring", "duration", "conditions", "event", "cookie_days", "approval", "payout", "restrictions"):
            self.assertEqual(seen_u[field], {"state": "UNKNOWN", "reason": "unverified"})
        facts = json.dumps(s.facts())
        for secret in ("brandNew", "agentPrompt", "guard-secret", "guard.invalid", "omit-currently-unknown"):
            self.assertNotIn(secret, facts)

    def test_ac57_rejects_invalid_known_fields_safely(self):
        for extra in ({"verified": "guard-secret"}, {"updatedAt": "2026-02-30"},
                      {"url": "https://synthetic:guard-secret@example.org/A"}, {"cookieDays": -1},
                      {"payout": {"minimum": -9, "currency": "USD"}}):
            with self.subTest(field=tuple(extra)):
                s = self.scenario()
                r, trace = s.sync(f.O, grant="synthetic", wire=[f.o(dict(f.O_A) | extra, f.O_U)], outcome="FAILED")
                s.failed(r, f.O, stage="validation", trace=trace)
                self.assertEqual(s.counts(), (0, 0, 0))

    def test_ac58_fee_forms_unknowns_money_and_recurring_duration(self):
        cases = [
            ("flat", {"mode": "flat", "value": 15, "currency": "USD", "rate": "$15"}, {"mode": "fixed", "amount": 15, "currency": "USD"}),
            ("flat_missing_currency", {"mode": "flat", "value": 15}, None),
            ("tiered", {"mode": "tiered", "rate": "10–30%", "type": "tiered"}, {"mode": "tiered", "rate": "10–30%"}),
            ("hybrid", {"mode": "hybrid", "rate": "10%+5 USD", "type": "hybrid"}, {"mode": "hybrid", "rate": "10%+5 USD"}),
            ("unknown", {"mode": "unknown", "value": 30, "rate": "30%"}, None),
            ("conditional", {"rate": "up to 30%"}, {"mode": "conditional", "rate": "up to 30%"}),
            ("no_duration", {"type": "recurring"}, {"mode": "percent", "amount": 30}),
            ("payout_missing_currency", {}, {"mode": "percent", "amount": 30}),
            ("payout_with_conditions", {}, {"mode": "percent", "amount": 30}),
            ("zero_payout", {}, {"mode": "percent", "amount": 30}),
        ]
        for case, offer, expected in cases:
            with self.subTest(case=case):
                s = self.scenario()
                a = dict(deepcopy(f.O_A), commission=f.O_A["commission"] | offer)
                if case == "payout_missing_currency":
                    a["payout"] = {"minimum": 25}
                elif case == "payout_with_conditions":
                    a["payout"]["conditions"] = "local threshold"
                elif case == "zero_payout":
                    a["payout"]["minimum"] = 0
                s.sync(f.O, grant="synthetic", wire=[f.o(a)])
                obs = s.latest(f.O_ID)["observation"]
                observed(self, obs, commission=expected)
                if case in {"tiered", "hybrid", "conditional"}:
                    selected = s.cli("search", "--percent-min", "20", "--status", "all", offline=True)
                    self.assertEqual(selected["counts"], {"match": 0, "review": 1, "exclude": 0})
                if case in {"tiered", "hybrid"}:
                    observed(self, obs, recurring=None)
                if case == "no_duration":
                    observed(self, obs, recurring=True, duration=None)
                if case in {"payout_missing_currency", "payout_with_conditions"}:
                    observed(self, obs, payout=None)
                    self.assertEqual(obs["raw"]["payout"], a["payout"])
                if case == "zero_payout":
                    observed(self, obs, payout={"amount": 0, "currency": "USD"})

    def test_ac58_all_three_aliases_fallback_and_conflicts(self):
        aliases = [("commission", "duration", "commissionDuration", "12 months", "13 months"),
                   ("commission", "conditions", "commissionConditions", " Per Sale ", "per signup"),
                   ("payout", "methods", "payoutMethods", ["bank"], ["voucher"])]
        for container, key, alias, value, other in aliases:
            for kind in ("equal", "fallback", "conflict"):
                with self.subTest(alias=alias, kind=kind):
                    s = self.scenario()
                    a = deepcopy(f.O_A)
                    a[alias] = other if kind == "conflict" else value
                    if kind == "fallback":
                        a[container].pop(key, None)
                    else:
                        a[container][key] = value
                    if kind == "conflict":
                        result, trace = s.sync(f.O, grant="synthetic", wire=[f.o(a)], outcome="FAILED")
                        s.failed(result, f.O, stage="validation", trace=trace)
                        self.assertEqual(s.counts(), (0, 0, 0))
                    else:
                        s.sync(f.O, grant="synthetic", wire=[f.o(a)])
                        obs = s.latest(f.O_ID)["observation"]
                        if container == "commission":
                            observed(self, obs, **{key: value})
                            if key == "conditions":
                                observed(self, obs, event="sale")
                        else:
                            self.assertEqual(obs["raw"]["payout"]["methods"], ["bank"])
                        self.assertNotIn(alias, obs["raw"])
                        self.assertEqual(s.counts(), (1, 1, 1))

    def test_ac59_active_and_missing_status_are_distinct_no_implicit_closure(self):
        for label in ("active", "missing", "paused", "404"):
            with self.subTest(label=label):
                s = self.scenario()
                a = dict(f.O_A, statusNote="Synthetic closure wording is only a note")
                if label == "paused":
                    a["status"] = "paused"
                if label == "missing":
                    del a["status"]
                response = f.reply(f.O_URL, status=404, wire="guard-secret") if label == "404" else f.o(a)
                ok = label in ("active", "missing")
                report, trace = s.sync(f.O, grant="synthetic", wire=[response], outcome="SUCCESS" if ok else "FAILED")
                if ok:
                    s.success(report, f.O, [f.O_ID], f.T1, trace=trace)
                    version = s.latest(f.O_ID)
                    if label == "active":
                        self.assertEqual(version["program_status"], {"state": "OBSERVED", "value": "ACTIVE"})
                        self.assertEqual(version["status_evidence"], dict(quote="active", url=f.O_URL + "/A", observed_at=f.T1, version="api-v1"))
                        self.assertEqual(version["observation"]["raw"]["statusNote"], a["statusNote"])
                    else:
                        self.assertEqual(version["program_status"]["state"], "UNKNOWN")
                        self.assertIsNone(version["status_evidence"])
                else:
                    s.failed(report, f.O, trace=trace)
                    self.assertEqual(s.counts(), (0, 0, 0))
                self.assertEqual([event for event in s.events() if event["type"] == "closed"], [])

    def test_ac59_legacy_explicit_closed_twice_is_one_event_and_does_not_supply_commission(self):
        s = self.scenario()
        for at in (f.T1, f.T2):
            self.assertEqual(s.import_rows(f.full_row(at, commission=None, program_status="CLOSED", status_evidence={
                "quote": "Synthetic program is closed", "url": "https://example.org/record", "observed_at": at,
                "version": "synthetic"}))["inserted"], 1)
        closed, = [event for event in s.events(entry="legacy") if event["type"] == "closed"]
        self.assertEqual((closed["plan_id"], closed["observed_at"]), ("demo:A", f.T1))
        obs = s.latest("demo:A", entry="legacy")["observation"]
        observed(self, obs, commission=None)
        self.assertEqual(rows(s.db, "SELECT count(*) FROM signal_revisions"), [(2,)])


def observed(test, row, **wanted):
    for field, value in wanted.items():
        box = row[field]
        if value is None:
            test.assertEqual(box["state"], "UNKNOWN", field)
            test.assertNotIn("value", box, field)
        else:
            test.assertEqual(box["state"], "OBSERVED", field)
            test.assertEqual(box["value"], value, field)
