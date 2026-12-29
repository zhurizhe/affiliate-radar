"""Frozen v0.4 OpenAffiliate examples through the adapter and a real SQLite database."""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path

from tests import sync_v04_fixtures as f
from tests import test_sync_v04_research as research
from tests.sync_v04_support import SyncCase, manifest, read_json, rows
from tests.test_sync_v04_fields import observed

ENTRY = Path(__file__).with_name("openaffiliate_api_worker.py")
SUCCESS = f.o(f.O_A, f.O_U)


class OpenAffiliateAPI(SyncCase):
    def collect(self, scenario, wire=(), *, at=f.T1, grant="synthetic", hook=None, offline=False,
                operation="collect", failure=None):
        out, err, trace = scenario.call(operation, wire=wire, at=at, entry=ENTRY, grant=grant,
                                        hook=hook, offline=offline, code=3 if failure else 0,
                                        expected_calls=[item["url"] for item in wire])
        self.assertEqual(err, "")
        self.assertEqual(trace["hits"], [hook["point"]] if hook else [])
        record = read_json(out)
        self.assertEqual(record["requests"], len(wire))
        self.assertEqual(record["bytes"], sum(call["read_bytes"] for call in trace["calls"]))
        self.assertEqual(len(record["http"]), len(trace["calls"]))
        for entry, call in zip(record["http"], trace["calls"]):
            self.assertEqual(entry["offset"], 0)
            for key in ("status", "received_at", "requested_at"):
                self.assertEqual(entry[key], call[key])
            self.assertEqual(entry["bytes"], call["read_bytes"] if call["status"] is not None else None)
        if failure:
            self.assertEqual(record["failure"]["stage"], failure)
            self.assertRegex(record["failure"]["code"], r"^[a-z0-9_]+$")
            for secret in ("guard-secret", "guard.invalid", "synthetic status"):
                self.assertNotIn(secret, out)
        return record

    def test_missing_grant_and_offline_fail_before_network_or_storage(self):
        for grant, offline, code in (("none", False, "retain_unknown"), ("synthetic", True, "offline")):
            with self.subTest(code=code, grant=grant):
                s = self.scenario()
                result = self.collect(s, grant=grant, offline=offline, failure="permission")
                self.assertEqual(result["failure"]["code"], code)
                self.assertEqual(manifest(s.work), {})

    def test_default_grant_collects_with_mit_license(self):
        s = self.scenario()
        report = self.collect(s, [SUCCESS], grant="default")
        self.assertEqual(report["total"], 2)
        version = s.latest(f.O_ID)
        self.assertEqual(version["observation"]["license"]["name"], "MIT")

    def test_permission_is_rechecked_after_wait_after_body_and_inside_sqlite(self):
        limit = f.reply(f.O_URL, status=429, headers={"Retry-After": "3"})
        for point, wire in (("wait", [limit]), ("after_body", [SUCCESS]), ("o_observation", [SUCCESS])):
            with self.subTest(point=point):
                s = self.scenario()
                self.collect(s, [SUCCESS])
                before = s.facts()
                self.collect(s, wire, at=f.T2, hook=dict(point=point, action="revoke"), failure="permission")
                self.assertEqual(s.facts(), before)

    def test_prior_permission_does_not_authorize_expired_wrong_scope_or_revoked_grants(self):
        s = self.scenario()
        self.collect(s, [SUCCESS])
        before = s.facts()
        for command, expected in (("revoke", "retain_unknown"), ("expired", "grant_denied"),
                                  ("wrong_version", "grant_mismatch"), ("wrong_source", "grant_mismatch"),
                                  ("not_online", "grant_mismatch"), ("missing_research", "retain_unknown")):
            with self.subTest(command=command):
                result = self.collect(s, at=f.T2, operation=command, failure="permission")
                self.assertEqual(result["failure"]["code"], expected)
                self.assertEqual(s.facts(), before)

    def test_success_metadata_raw_allowlist_known_fields_and_unverified(self):
        s = self.scenario()
        a = dict(f.O_A, newField="guard-secret", agentPrompt="guard-secret",
                 logo="https://guard.invalid/logo.png",
                 commission=dict(f.O_A["commission"], display="guard-secret"))
        u = dict(f.O_U, cookieDays=90, lastVerifiedAt="2026-01-07", payout={"minimum": 700, "currency": "USD"})
        report = self.collect(s, [f.o(u, a)])
        self.assertEqual(tuple(report[key] for key in ("total", "received", "unique", "inserted", "duplicates",
                                                       "conflicts", "detail_requested")), (2, 2, 2, 2, 0, 0, 0))
        batch = report["batch"]
        self.assertEqual((batch["source"], batch["source_version"], batch["scope_revision"], batch["started_at"],
                          batch["completed_at"]), ("openaffiliate-api", "api-v1", 1, f.T1, f.T1))
        self.assertNotEqual(batch["attempt_id"], batch["batch_id"])
        self.assertEqual(batch["list_coverage"]["ids"], ["A", "U"])
        self.assertEqual(batch["list_coverage"]["pages"], [{"offset": 0, "count": 2}])
        self.assertEqual(batch["detail_coverage"]["ids"], [])
        self.assertEqual(batch["field_coverage"], {"list": list(f.O_FIELDS), "detail": []})
        [(body,)] = rows(s.db, "SELECT body FROM collection_batches WHERE batch_id=?", (batch["batch_id"],))
        self.assertEqual(json.loads(body), batch)
        version = s.latest(f.O_ID)
        self.assertEqual(version["observation_kind"], "list")
        self.assertEqual(version["field_coverage"], list(f.O_FIELDS))
        a = version["observation"]
        self.assertEqual((a["source"], a["source_id"], a["version"], a["source_url"], a["observed_at"]),
                         ("openaffiliate-api", "A", "api-v1", f.O_URL + "/A", f.T1))
        self.assertEqual(a["license"]["name"], "SYNTHETIC")
        self.assertTrue({"url", "attribution", "changes"} <= a["license"].keys())
        observed(self, a, website="https://example.org/A", signup_url="https://example.org/join/A", channel="N1",
                 category="backup", tags=["backup"], verified=True, commission={"mode": "percent", "amount": 30},
                 conditions="per sale", recurring=False, event="sale", cookie_days=0, approval="manual",
                 payout={"amount": 25, "currency": "USD"}, restrictions=None, verified_at="2026-01-07", updated_at="2026-01-08")
        self.assertEqual(a["raw"]["createdAt"], "2025-12-01")
        unverified = s.latest(f.U_ID)["observation"]
        observed(self, unverified, verified=False, verified_at="2026-01-07")
        self.assertEqual(unverified["raw"]["commission"]["value"], 80)
        self.assertEqual(unverified["raw"]["cookieDays"], 90)
        self.assertEqual(unverified["raw"]["payout"]["minimum"], 700)
        for field in ("commission", "recurring", "duration", "conditions", "event", "cookie_days", "approval",
                      "payout", "restrictions"):
            self.assertEqual(unverified[field], {"state": "UNKNOWN", "reason": "unverified"})
        for term in ("newField", "display", "agentPrompt", "guard-secret", "guard.invalid"):
            self.assertNotIn(term, json.dumps(s.facts()))

    def test_empty_directory_retains_complete_batch_and_no_closed_event(self):
        s = self.scenario()
        self.collect(s, [SUCCESS])
        result = self.collect(s, [f.o()], at=f.T2)
        batch = result["batch"]
        self.assertEqual([result[key] for key in ("total", "received", "unique", "inserted", "duplicates")], [0] * 5)
        self.assertEqual((batch["list_coverage"]["complete"], batch["list_coverage"]["ids"],
                          batch["list_coverage"]["pages"]), (True, [], [{"offset": 0, "count": 0}]))
        self.assertEqual(batch["field_coverage"], {"list": [], "detail": []})
        self.assertEqual(s.counts(), (2, 2, 2))
        self.assertEqual([x["type"] for x in s.events()], ["first_observed", "first_observed"])

    def test_rejects_malformed_members_filters_and_partial_directories(self):
        no_filters = f.reply(f.O_URL, {"total": 0, "programs": []}, headers=f.O_HEADERS)
        for reply, expected in [
            (no_filters, (0, 0, 0)), (f.o(f.O_A, total=True), (None, 1, 1)),
            (f.o(f.O_A, total=-1), (None, 1, 1)), (f.o(f.O_A, f.O_U, total=3), (3, 2, 2)),
            (f.o(f.O_A, f.O_A), (2, 2, 1)), (f.o(f.O_A, dict(f.O_U, slug="../guard-secret")), (2, 2, 1)),
            (f.o({}, f.O_U), (2, 2, 1)), (f.o(f.O_A, filters={"category": "backup"}), (1, 1, 1)),
            (f.o(f.O_A, filters={"verified": False}), (1, 1, 1)), (f.o(f.O_A, filters={"sort": "az"}), (1, 1, 1)),
            (f.o(f.O_A, offset=1), (1, 1, 1)),
            (f.o(f.O_A, limit=100), (1, 1, 1)), (f.o(f.O_A, offset=False), (1, 1, 1)),
            (f.o(f.O_A, nextPage="https://guard.invalid/next"), (1, 1, 1)),
            (f.o(f.O_A, pagination={"offset": 4}), (1, 1, 1)), (f.o(f.O_A, truncated=True), (1, 1, 1)),
            (f.o(total=2), (2, 0, 0)),
        ]:
            with self.subTest(index=self.num):
                s = self.scenario()
                r = self.collect(s, [reply], failure="pagination")
                self.assertEqual(tuple(r[key] for key in ("total", "received", "unique")), expected)
                self.assertFalse(s.db.exists())

    def test_accepts_no_effective_filters_or_paging(self):
        s = self.scenario()
        self.collect(s, [f.o(f.O_A, offset=0, limit=0, nextPage=None, hasMore=False,
                             filters={"category": [], "network": None, "search": "", "empty": {}})])
        self.assertEqual(s.counts(), (1, 1, 1))
        live = self.scenario()
        self.collect(live, [f.o(f.O_A, filters={"q": None, "category": None, "type": None, "sort": "relevance"})])
        self.assertEqual(live.counts(), (1, 1, 1))

    def test_retries_once_after_valid_integer_date_or_default(self):
        for header, delay in (("3", 3), ("Sat, 10 Jan 2026 00:00:05 GMT", 5), (None, 1), ("60", 60),
                              ("Fri, 09 Jan 2026 23:59:59 GMT", 1), ("0", 1)):
            with self.subTest(retry_after=header):
                s = self.scenario()
                limit = f.reply(f.O_URL, status=429, headers={} if header is None else {"Retry-After": header})
                result = self.collect(s, [limit, SUCCESS])
                a, b = result["http"]
                self.assertEqual((a["status"], b["status"]), (429, 200))
                self.assertEqual((datetime.fromisoformat(b["requested_at"]) -
                                  datetime.fromisoformat(a["requested_at"])).total_seconds(), delay)
                self.assertEqual(b["api_version"], "1")
                self.assertEqual(result["batch"]["completed_at"], b["received_at"])
                self.assertEqual(s.counts(), (1, 2, 2))

    def test_never_follows_redirect_or_retries_other_errors_and_bounds_body(self):
        limited = f.reply(f.O_URL, status=429, headers={"Retry-After": "1"})
        cases = [
            ([f.reply(f.O_URL, status=429, headers={"Retry-After": value})], "request")
            for value in ("61", "guard-secret", "-1", "1.5", "Sat, 10 Jan 2026 00:00:05 GMT guard-secret")
        ] + [
            ([limited, limited], "response"),
            ([f.reply(f.O_URL, status=302, headers={"Location": "https://guard.invalid/"})], "response"),
            ([f.reply(f.O_URL, status=304)], "response"),
            ([f.reply(f.O_URL, status=404, wire="guard-secret")], "response"),
            ([f.reply(f.O_URL, status=500, wire="guard-secret")], "response"),
            ([f.timeout(f.O_URL)], "request"),
            ([f.o(f.O_A, headers={})], "response"),
            ([f.o(f.O_A, headers={"API-Version": "2"})], "response"),
            ([f.o(f.O_A, headers=f.O_HEADERS | {"Content-Length": "7"})], "response"),
            ([f.o(f.O_A, headers=f.O_HEADERS | {"Content-Encoding": "gzip"})], "response"),
            ([dict(SUCCESS, wire=SUCCESS["wire"][:-1])], "response"),
            ([dict(SUCCESS, wire=SUCCESS["wire"].replace('"total":', '"total":0,"total":', 1))], "response"),
            ([dict(SUCCESS, wire=SUCCESS["wire"].replace('"filters":{}', '"filters":{},"extra":NaN'))], "response"),
            ([dict(SUCCESS, wire=SUCCESS["wire"].ljust(8_000_002))], "response"),
        ]
        for index, (wire, stage) in enumerate(cases):
            with self.subTest(index=index):
                s = self.scenario()
                r = self.collect(s, wire, failure=stage)
                self.assertEqual((r["total"], r["received"], r["unique"]), (None, 0, 0))
                self.assertFalse(s.db.exists())
                if index == len(cases) - 1:
                    self.assertEqual(r["bytes"], 8_000_001)

    def test_rejects_invalid_utf8_before_creating_database(self):
        s = self.scenario()
        result = self.collect(s, [SUCCESS], operation="invalid_utf8", failure="response")
        self.assertEqual(result["failure"]["code"], "invalid_json")
        self.assertFalse(s.db.exists())

    def test_cache_uses_greater_age_shared_ttl_and_refuses_retention_or_stale(self):
        cases = [
            (f.O_HEADERS | {"Age": "3599"}, ("FRESH", 3599, 3600), None),
            (f.O_HEADERS | {"Age": "3600"}, ("STALE", 3600, 3600), "cache"),
            (f.O_HEADERS | {"Date": "Fri, 09 Jan 2026 22:59:59 GMT"}, ("STALE", 3601, 3600), "cache"),
            ({"API-Version": "1"}, ("UNKNOWN", None, None), None),
            ({"API-Version": "1", "Cache-Control": "max-age=7200, s-maxage=3600", "Age": "4000"},
             ("STALE", 4000, 3600), "cache"),
            ({"API-Version": "1", "Cache-Control": "max-age=120", "Date": "Fri, 09 Jan 2026 23:59:00 GMT"},
             ("FRESH", 60, 120), None),
            (f.O_HEADERS | {"Cache-Control": "no-store"}, None, "cache"),
            (f.O_HEADERS | {"Cache-Control": "no-cache"}, None, "cache"),
            (f.O_HEADERS | {"Cache-Control": "s-maxage=3, s-maxage=4"}, None, "cache"),
            (f.O_HEADERS | {"Age": "-1"}, None, "cache"),
            (f.O_HEADERS | {"Date": "guard-secret"}, None, "cache"),
        ]
        for headers, expected, failure in cases:
            with self.subTest(index=self.num):
                s = self.scenario()
                r = self.collect(s, [f.o(f.O_A, headers=headers)], failure=failure)
                if expected:
                    item, = r["http"]
                    self.assertEqual(tuple(item[key] for key in ("freshness", "age", "ttl")), expected)
                if failure:
                    self.assertFalse(s.db.exists())
                else:
                    a = s.latest(f.O_ID)["observation"]
                    observed(self, a, verified_at="2026-01-07", updated_at="2026-01-08")
                    self.assertEqual(a["observed_at"], f.T1)

    def test_rejects_invalid_known_fields_and_disallowed_embedded_links(self):
        for extra in (
            {"name": "Pine https://synthetic:guard-secret@example.org"},
            {"verified": "guard-secret"}, {"updatedAt": "2026-02-30"}, {"createdAt": "2026-02-30"},
            {"lastVerifiedAt": 7}, {"statusCheckedAt": "2026-02-30"}, {"statusNote": []},
            {"url": "https://synthetic:guard-secret@example.org/A"},
            {"signupUrl": "https://example.org/join/A?token=guard-secret"}, {"cookieDays": -1},
            {"commission": {"mode": "percentage", "value": -1}},
            {"commission": {"mode": "percentage", "value": True}},
            {"commission": {"mode": "percentage", "type": "guard-secret"}},
            {"commission": {"mode": "guard-secret"}},
            {"commission": {"conditions": "Apply at https://example.org/?token=guard-secret"}},
            {"payout": {"minimum": -9, "currency": "USD"}}, {"payout": {"methods": "bank"}},
        ):
            with self.subTest(field=tuple(extra)):
                s = self.scenario()
                self.collect(s, [f.o(f.O_A, dict(f.O_U) | extra)], failure="validation")
                self.assertFalse(s.db.exists())

    def test_fee_variants_keep_conditions_and_do_not_extrapolate_rates(self):
        percent = {"mode": "percent", "amount": 30}
        terms = [
            ({"mode": "flat", "value": 15, "currency": "USD", "rate": "$15"},
             {"mode": "fixed", "amount": 15, "currency": "USD"}),
            ({"mode": "flat", "value": 15}, None),
            ({"mode": "tiered", "rate": "10–30%", "type": "tiered"}, {"mode": "tiered", "rate": "10–30%"}),
            ({"mode": "hybrid", "rate": "10%+5 USD", "type": "hybrid"}, {"mode": "hybrid", "rate": "10%+5 USD"}),
            ({"mode": "hybrid", "rate": None}, None),
            ({"mode": "unknown", "value": 30, "rate": "30%"}, None),
            ({"rate": "up to 30%", "value": None}, None),
            ({"type": "recurring"}, percent),
            ({"type": "hybrid", "rate": ""}, None),
            ({"conditions": "  PER SALE  "}, percent),
            ({"mode": "percentage", "value": 50, "rate": 50}, {"mode": "percent", "amount": 50}),
            ({"mode": "tiered", "type": "recurring", "rate": 20}, {"mode": "tiered", "rate": "20"}),
        ] + [
            ({"rate": rate}, {"mode": "conditional", "rate": rate})
            for rate in ("up to 30%", "15–30%", "30% for 10+ sales", "30% (sales >= 10)", "30% + $5")
        ]
        terms += [({"conditions": "at least 10 sales"}, {"mode": "conditional", "rate": "30%"})]
        for change, expected in terms:
            with self.subTest(change=change):
                s = self.scenario()
                a = dict(f.O_A, commission=f.O_A["commission"] | change)
                self.collect(s, [f.o(a)])
                actual = s.latest(f.O_ID)["observation"]
                observed(self, actual, commission=expected)
                if change.get("type") == "recurring":
                    observed(self, actual, recurring=True, duration=None)
                if change.get("type") in ("tiered", "hybrid"):
                    observed(self, actual, recurring=None, event=None)
                if change.get("conditions") == "  PER SALE  ":
                    observed(self, actual, event="sale", conditions="  PER SALE  ")
                if expected and expected["mode"] in ("tiered", "hybrid", "conditional"):
                    shortlist = s.cli("search", "--percent-min", "20", "--status", "all", offline=True)
                    self.assertEqual(shortlist["counts"], {"match": 0, "review": 1, "exclude": 0})

    def test_exact_decimal_payout_conditions_zero_and_ordered_restrictions(self):
        for payout, expected in (
            ({"minimum": 0, "currency": "USD"}, {"amount": 0, "currency": "USD"}),
            ({"minimum": 25}, None),
            ({"minimum": 25, "currency": "USD", "conditions": "USD bank transfers only"}, None),
        ):
            with self.subTest(payout=payout):
                s = self.scenario()
                item = dict(f.O_A, payout=payout, approvalTime="2 days", restrictions=["Rule B", "Rule A"])
                reply = f.o(item)
                reply["wire"] = (reply["wire"].replace('"value":30', '"value":30.1234567890123456789')
                                 .replace('"rate":"30%"', '"rate":"30.1234567890123456789%"'))
                self.collect(s, [reply])
                a = s.latest(f.O_ID)["observation"]
                observed(self, a, payout=expected, restrictions=["Rule B", "Rule A"],
                         commission={"mode": "percent", "amount": Decimal("30.1234567890123456789")})
                self.assertEqual(a["raw"]["payout"], payout)
                self.assertEqual(a["raw"]["approvalTime"], "2 days")

    def test_aliases_preserve_fallback_and_reject_conflicting_or_explicit_null_primary(self):
        for container, key, alias, value, other in (
            ("commission", "duration", "commissionDuration", "12 months", "13 months"),
            ("commission", "conditions", "commissionConditions", " Per Sale ", "per signup"),
            ("payout", "methods", "payoutMethods", ["bank"], ["voucher"]),
        ):
            for case in ("equal", "fallback", "conflict", "null_primary"):
                with self.subTest(alias=alias, case=case):
                    a = deepcopy(f.O_A)
                    a[alias] = other if case == "conflict" else value
                    if case == "fallback":
                        a[container].pop(key, None)
                    else:
                        a[container][key] = None if case == "null_primary" else value
                    s = self.scenario()
                    failure = "validation" if case in ("conflict", "null_primary") else None
                    self.collect(s, [f.o(a)], failure=failure)
                    if failure:
                        self.assertFalse(s.db.exists())
                        continue
                    obs = s.latest(f.O_ID)["observation"]
                    self.assertNotIn(alias, obs["raw"])
                    self.assertEqual(obs["raw"][container][key], value)
                    if container == "commission":
                        observed(self, obs, **{key: value})
                        if key == "conditions":
                            observed(self, obs, event="sale")

    def test_status_evidence_note_checked_time_missing_and_nonactive(self):
        for state in ("active", "missing", "paused"):
            with self.subTest(state=state):
                s = self.scenario()
                a = dict(f.O_A, status=state, statusNote="Synthetic closure wording is just a note",
                         statusCheckedAt="2026-01-08T03:00:00+03:00")
                if state == "missing":
                    del a["status"]
                self.collect(s, [f.o(a)], failure="validation" if state == "paused" else None)
                if state == "paused":
                    self.assertFalse(s.db.exists())
                    continue
                version = s.latest(f.O_ID)
                raw = version["observation"]["raw"]
                self.assertEqual((raw["statusNote"], raw["statusCheckedAt"]), (a["statusNote"], a["statusCheckedAt"]))
                if state == "active":
                    self.assertEqual(version["program_status"], {"state": "OBSERVED", "value": "ACTIVE"})
                    self.assertEqual(version["status_evidence"], dict(quote="active", url=f.O_URL + "/A",
                                                                      observed_at=f.T1, version="api-v1"))
                else:
                    self.assertEqual(version["program_status"], {"state": "UNKNOWN"})
                    self.assertIsNone(version["status_evidence"])
                self.assertFalse(any(event["type"] == "closed" for event in s.events()))

    def test_historical_namespace_exact_replay_and_second_row_identity_rollback(self):
        s = self.scenario()
        s.import_rows(f.full_row(source="openaffiliate", source_url="https://example.org/legacy"))
        s.cli("collect", f.K, "--directory", wire=[f.k(f.K_A)])
        result = self.collect(s, [SUCCESS], operation="replay")
        self.assertEqual(result["first"], {"input": 2, "inserted": 2, "duplicates": 0, "conflicts": 0})
        self.assertEqual(result["replay"], {"input": 2, "inserted": 0, "duplicates": 2, "conflicts": 0})
        self.assertEqual(s.counts(), (2, 4, 4))
        self.assertEqual(rows(s.db, "SELECT id FROM plans ORDER BY id"), [(i,) for i in (f.K_ID, f.O_ID, f.U_ID, f.OLD_ID)])
        self.assertEqual(rows(s.db, "SELECT count(*) FROM observation_occurrences WHERE id LIKE 'openaffiliate-api:%'"), [(2,)])
        self.assertEqual(rows(s.db, "SELECT count(*) FROM batch_observations WHERE batch_id=?",
                              (result["batch"]["batch_id"],)), [(2,)])
        same = self.collect(s, [SUCCESS], at=f.T2)
        self.assertEqual((same["inserted"], same["duplicates"]), (2, 0))
        self.assertEqual(s.counts(), (3, 6, 4))
        before = s.facts()
        for bad in (dict(f.O_U, name="Different merchant"), dict(f.O_U, network="N2")):
            self.collect(s, [f.o(f.open_fee(50), bad)], at=f.T3, failure="identity")
            self.assertEqual(s.facts(), before)

    def test_existing_research_shortlist_stats_comparison_and_csv(self):
        s = self.scenario()
        s.cli("collect", f.K, "--directory", wire=[f.k(f.K_A)])
        self.collect(s, [SUCCESS])
        research.Research.assert_shortlist(self, s)

    def test_ac58a_multi_tier_quote_is_kept_in_full_and_never_hits_single_value_rules(self):
        s = self.scenario()
        quote = dict(f.O_A["commission"], value=50, rate="50% then 20%")
        for at, commission in ((f.T1, f.O_A["commission"]), (f.T2, quote)):
            s.sync(f.O, at=at, grant="synthetic", wire=[f.o(dict(f.O_A, commission=commission))])
        latest = s.latest(f.O_ID)["observation"]
        self.assertEqual(latest["raw"]["commission"], quote)
        self.assertEqual(latest["commission"], {"state": "OBSERVED", "value": {"mode": "conditional", "rate": "50% then 20%"}})
        shortlist = s.cli("search", "--percent-min", "50", "--status", "all", offline=True)
        self.assertEqual(shortlist["counts"], {"match": 0, "review": 1, "exclude": 0})
        row, = shortlist["rows"]
        self.assertEqual((row["id"], row["status"]), (f.O_ID, "review"))
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])
        changes = [event for event in s.events("--id", f.O_ID) if event["field"] == "commission"]
        self.assertEqual([(event["comparable"], event["reason"], event["delta"], event["direction"]) for event in changes],
                         [(False, "composite_rate", None, None)])
        self.assertEqual(s.cli("export-signals", *f.UP, "--output", s.work / "rises.csv", offline=True)["written"], 0)

    def test_ac58b_rate_text_must_match_structured_value_before_trusting_it(self):
        s = self.scenario()
        for at, item in ((f.T1, f.O_A),
                         (f.T2, dict(f.O_A, commission=dict(f.O_A["commission"], value=50, rate="30%")))):
            s.sync(f.O, at=at, grant="synthetic", wire=[f.o(item)])
        latest = s.latest(f.O_ID)["observation"]
        self.assertEqual(latest["commission"], {"state": "OBSERVED", "value": {"mode": "conditional", "rate": "30%"}})
        self.assertEqual(latest["raw"]["commission"]["value"], 50)
        shortlist = s.cli("search", "--percent-min", "50", "--status", "all", offline=True)
        self.assertEqual(shortlist["counts"], {"match": 0, "review": 1, "exclude": 0})
        changes = [event for event in s.events("--id", f.O_ID) if event["field"] == "commission"]
        self.assertEqual([(event["comparable"], event["reason"], event["delta"], event["direction"])
                          for event in changes], [(False, "composite_rate", None, None)])
        self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])

    def test_price_changes_use_corroborated_event_without_inventing_new_rises(self):
        s = self.scenario()
        for at, a in ((f.T1, f.O_A), (f.T2, f.open_fee(50)), (f.T3, f.open_fee(50))):
            self.collect(s, [f.o(a, f.O_U)], at=at)
        self.assertEqual(s.counts(), (3, 6, 3))
        rise, = [event for event in s.events("--id", f.O_ID) if event["field"] == "commission"]
        self.assertEqual((rise["plan_id"], rise["delta"], rise["direction"], rise["unit"], rise["observed_at"]),
                         (f.O_ID, "20", "up", "percentage_point", f.T2))
        for side, at, amount in (("before", f.T1, 30), ("after", f.T2, 50)):
            snapshot = rise[side]
            self.assertEqual(snapshot["value"]["value"]["amount"], amount)
            self.assertEqual(snapshot["basis"]["event"]["value"]["value"], "sale")
            evidence, = snapshot["evidence"]
            self.assertEqual((evidence["observed_at"], evidence["source_url"]), (at, f.O_URL + "/A"))
        hits = s.cli("signals", *f.UP, offline=True)["rows"]
        self.assertEqual([row["event"] for row in hits], [rise])

    def test_unresolved_events_durations_unknown_middle_and_same_time_conflict(self):
        cases = [
            ([(f.T1, f.open_fee(30, conditions="")), (f.T2, f.open_fee(50, conditions=""))], ["event_unresolved"]),
            ([(f.T1, f.open_fee(30, type="recurring")), (f.T2, f.open_fee(50, type="recurring"))], ["duration_unresolved"]),
            ([(f.T1, f.O_A), (f.T2, f.open_fee(30, mode="unknown")), (f.T3, f.open_fee(50))], ["unknown", "unknown"]),
            ([(f.T1, f.O_A), (f.T2, f.O_A), (f.T2, f.open_fee(50))], ["commission_conflict"]),
        ]
        for snapshots, expected in cases:
            with self.subTest(reasons=expected):
                s = self.scenario()
                for at, item in snapshots:
                    self.collect(s, [f.o(item)], at=at)
                changes = [event for event in s.events("--id", f.O_ID) if event["field"] == "commission"]
                self.assertEqual([event["reason"] for event in changes], expected)
                self.assertTrue(all((e["delta"], e["unit"], e["direction"], e["comparable"]) ==
                                    (None, None, None, False) for e in changes))
                self.assertEqual(s.cli("signals", *f.UP, offline=True)["rows"], [])
