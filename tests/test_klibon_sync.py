"""Frozen v0.4 Klibon requirements through the adapter, its wire and SQLite."""
from datetime import datetime
import json
from pathlib import Path

from tests import sync_v04_fixtures as f
from tests.sync_v04_support import SyncCase, manifest, read_json, rows
from tests.test_sync_v04_fields import observed

ENTRY = Path(__file__).with_name("klibon_sync_worker.py")
BASE_PAGE = f.k(f.K_A)
FIELDS = sorted(f.K_FIELDS + f.K_COMMISSION_FIELDS)
SECOND = dict(f.K_A, slug="U", name="Elm", url="https://klibon.com/programs/U")


class KlibonSync(SyncCase):
    def collect(self, s, wire=(), *, at=f.T1, operation="collect", failure=None, **options):
        out, err, trace = s.call(operation, at=at, wire=wire, entry=ENTRY, code=3 if failure else 0,
                                 expected_calls=[item["url"] for item in wire], **options)
        self.assertEqual(err, "")
        result = read_json(out)
        self.assertEqual(result["requests"], len(wire))
        self.assertEqual(result["bytes"], sum(call["read_bytes"] for call in trace["calls"]))
        for entry, call in zip(result["http"], trace["calls"], strict=True):
            for key in ("status", "requested_at", "received_at"):
                self.assertEqual(entry[key], call[key])
            self.assertEqual(entry["bytes"], call["read_bytes"] if call["status"] is not None else None)
        if failure:
            self.assertEqual(result["failure"]["stage"], failure)
            self.assertRegex(result["failure"]["code"], r"^[a-z0-9_]+$")
            self.assertNotIn("batch", result)
            for secret in ("guard-secret", "guard.invalid", "synthetic status"):
                self.assertNotIn(secret, out)
        return result

    def test_paginated_scope_and_observed_time_match_request_trace_and_sqlite(self):
        s = self.scenario()
        first, second = f.paging()
        page = json.loads(first["wire"])
        page["programs"].reverse()
        report = self.collect(s, [f.reply(first["url"], page), second])
        self.assertEqual(tuple(report[k] for k in ("total", "received", "unique", "inserted", "duplicates",
                                                  "conflicts", "detail_requested")), (101, 101, 101, 101, 0, 0, 0))
        self.assertEqual([entry["offset"] for entry in report["http"]], [0, 100])
        self.assertEqual([entry["requested_at"] for entry in report["http"]],
                         [f.T1, "2026-01-10T00:00:00.510000Z"])
        batch = report["batch"]
        self.assertEqual((batch["source"], batch["source_version"], batch["scope_revision"], batch["started_at"],
                          batch["completed_at"]), ("klibon", "v1", 1, f.T1, report["http"][-1]["received_at"]))
        self.assertNotEqual(batch["attempt_id"], batch["batch_id"])
        self.assertEqual(batch["list_coverage"]["pages"], [{"offset": 0, "count": 100}, {"offset": 100, "count": 1}])
        self.assertEqual(batch["list_coverage"]["ids"], [f"P{i:03}" for i in range(101)])
        self.assertEqual(batch["detail_coverage"]["ids"], [])
        self.assertEqual(batch["field_coverage"], {"list": FIELDS, "detail": []})
        [(body,)] = rows(s.db, "SELECT body FROM collection_batches")
        self.assertEqual(json.loads(body), batch)
        self.assertEqual(rows(s.db, "SELECT DISTINCT observed_at FROM observations"), [(batch["completed_at"],)])
        self.assertEqual(rows(s.db, "SELECT DISTINCT kind,field_coverage FROM observation_occurrences"),
                         [("list", f.encode(FIELDS))])

    def test_invalid_pages_and_page_cap_keep_only_confirmed_counts(self):
        first, second = f.paging()
        page = json.loads(second["wire"])
        duplicate = json.loads(first["wire"])["programs"][0]
        for change, counts, failure, code in (
            ({"offset": 0}, (101, 101, 101), "pagination", "invalid_page"),
            ({"offset": 101}, (101, 101, 101), "pagination", "invalid_page"),
            ({"total": 102}, (101, 101, 101), "pagination", "invalid_page"),
            ({"programs": []}, (101, 100, 100), "pagination", "invalid_page"),
            ({"programs": [duplicate]}, (101, 101, 100), "pagination", "invalid_page"),
            ({"limit": 99}, (101, 101, 101), "pagination", "unexpected_limit"),
            ({"license": dict(f.LICENSE, id="guard-secret")}, (101, 101, 101), "permission", "unexpected_license"),
        ):
            with self.subTest(change=change):
                s = self.scenario()
                result = self.collect(s, [first, f.reply(second["url"], page | change)], failure=failure)
                self.assertEqual(result["failure"], {"stage": failure, "code": code, "offset": 100})
                self.assertEqual(tuple(result[k] for k in ("total", "received", "unique")), counts)
                self.assertEqual(manifest(s.work), {})
        for reply, counts, code in (
            (f.k(f.K_A, total=2), (2, 1, 1), "invalid_page"),
            (f.k(f.K_A, total=True), (None, 1, 1), "invalid_page"),
            (f.k(f.K_A, total=10001), (10001, 1, 1), "too_many_pages"),
            (f.k(dict(f.K_A, slug="../guard-secret")), (1, 1, 0), "invalid_page"),
        ):
            with self.subTest(counts=counts):
                result = self.collect(self.scenario(), [reply], failure="pagination")
                self.assertEqual(result["failure"]["code"], code)
                self.assertEqual(tuple(result[k] for k in ("total", "received", "unique")), counts)

    def test_strict_sync_page_size_preserves_legacy_collection_behavior(self):
        first = f.k(f.K_A, total=2)
        second = f.reply(f.K_URL + "&offset=1", f.k_body(SECOND, offset=1, total=2))
        legacy = self.scenario()
        result = legacy.cli("collect", f.K, "--directory", entry="legacy", wire=[first, second])
        self.assertEqual((result["requests"], result["inserted"]), (2, 2))
        sync = self.scenario()
        result = self.collect(sync, [first], failure="pagination")
        self.assertEqual((result["total"], result["received"], result["unique"]), (2, 1, 1))
        self.assertFalse(sync.db.exists())

    def test_retry_after_headers_and_http_failures(self):
        for header, delay in (("3", 3), ("Sat, 10 Jan 2026 00:00:05 GMT", 5), (None, 1), ("60", 60)):
            with self.subTest(header=header):
                limit = f.reply(f.K_URL, status=429, headers={} if header is None else {"Retry-After": header})
                result = self.collect(self.scenario(), [limit, BASE_PAGE])
                earlier, later = result["http"]
                interval = datetime.fromisoformat(later["requested_at"]) - datetime.fromisoformat(earlier["requested_at"])
                self.assertEqual(interval.total_seconds(), delay)
                self.assertEqual((earlier["status"], later["status"], result["inserted"]), (429, 200, 1))
                self.assertEqual(result["batch"]["completed_at"], later["received_at"])
        limit = f.reply(f.K_URL, status=429)
        for wire, stage, code in (
            ([f.reply(f.K_URL, status=429, headers={"Retry-After": "61"})], "request", "retry_after_exceeds_limit"),
            ([f.reply(f.K_URL, status=429, headers={"Retry-After": "guard-secret"})], "request", "invalid_retry_after"),
            ([limit, limit], "response", "http_error"),
            ([f.timeout(f.K_URL)], "request", "timeout"),
            ([f.reply(f.K_URL, status=302, headers={"Location": "https://guard.invalid/"})], "response", "http_error"),
            ([f.reply(f.K_URL, status=304)], "response", "http_error"),
            ([f.reply(f.K_URL, status=500)], "response", "http_error"),
            ([f.reply(f.K_URL, f.k_body(f.K_A), headers={"Content-Length": "9000"})], "response", "length_mismatch"),
            ([f.reply(f.K_URL, wire=BASE_PAGE["wire"].replace('"total":1', '"total":1,"total":1'))],
             "response", "invalid_json"),
            ([f.reply(f.K_URL, wire="x" * 8_000_001)], "response", "body_too_large"),
        ):
            with self.subTest(stage=stage, code=code):
                result = self.collect(self.scenario(), wire, failure=stage)
                self.assertEqual(result["failure"]["code"], code)

    def test_cache_is_independent_from_observation_and_vendor_updated_at(self):
        s = self.scenario()
        headers = {"Date": "Fri, 09 Jan 2026 23:59:55 GMT", "Age": "3", "Cache-Control": "max-age=1,s-maxage=30"}
        result = self.collect(s, [f.reply(f.K_URL, f.k_body(f.K_A), headers=headers)])
        http, = result["http"]
        self.assertEqual((http["date"], http["age"], http["ttl"], http["freshness"]),
                         ("2026-01-09T23:59:55.000000Z", 5, 30, "FRESH"))
        row = s.latest(f.K_ID)["observation"]
        self.assertEqual(row["observed_at"], f.T1)
        observed(self, row, updated_at="2026-01-08T10:00:00.000000Z", verified_at=None)
        before = s.facts()
        for headers, code in (({"Age": "30", "Cache-Control": "s-maxage=30,stale-while-revalidate=60"}, "stale_response"),
                              ({"Cache-Control": "no-store"}, "no_store"),
                              ({"Cache-Control": "no-cache"}, "requires_revalidation")):
            result = self.collect(s, [f.reply(f.K_URL, f.k_body(f.K_A), headers=headers)], at=f.T2, failure="cache")
            self.assertEqual(result["failure"]["code"], code)
            self.assertEqual(s.facts(), before)

    def test_legacy_detail_and_later_directory_keep_distinct_fields(self):
        s = self.scenario()
        out, err, trace = s.call("collect", f.K, "--slug", "A", entry="legacy",
                                 wire=[f.k(f.K_A, SECOND), f.k_detail()], expected_calls=[f.K_URL, f.K_DETAIL])
        self.assertEqual(err, "")
        detail = read_json(out)
        self.assertEqual((detail["requests"], detail["list_received"], detail["detail_received"]), (2, 2, 1))
        batch = detail["batch"]
        self.assertEqual(batch["list_coverage"]["ids"], ["A", "U"])
        self.assertEqual(batch["detail_coverage"]["ids"], ["A"])
        listing_call, detail_call = trace["calls"]
        detail_at = "2026-01-10T00:00:00.510000Z"
        self.assertEqual((listing_call["requested_at"], detail_call["requested_at"]), (f.T1, detail_at))
        self.assertEqual(detail_call["received_at"], detail_at)
        self.assertEqual(datetime.fromisoformat(batch["started_at"]), datetime.fromisoformat(f.T1))
        self.assertEqual(datetime.fromisoformat(batch["completed_at"]), datetime.fromisoformat(detail_at))
        self.assertEqual(rows(s.db, "SELECT id, observed_at FROM observations"), [(f.K_ID, detail_at)])
        before = s.facts()
        result = s.cli("collect", f.K, "--slug", "A", entry="legacy", at=f.T2, code=3,
                       wire=[BASE_PAGE, f.k_detail(slug="different")])
        self.assertEqual((result["requests"], result["batch"]["outcome"]), (2, "FAILED"))
        self.assertEqual(s.facts(), before)
        result = s.cli("collect", f.K, "--slug", "A", entry="legacy", at=f.T2, code=3, wire=[f.k(SECOND)])
        self.assertEqual((result["requests"], result["detail_received"]), (1, 0))
        self.assertEqual(s.facts(), before)
        minimal = {name: value for name, value in f.K_A.items() if name not in ("commission", "terms")}
        report = self.collect(s, [f.k(minimal)], at=f.T2)
        self.assertEqual(report["batch"]["field_coverage"], {"list": sorted(f.K_FIELDS), "detail": []})
        points = s.cli("history", "--id", f.K_ID, offline=True)["rows"]
        first, second = [point["versions"][0] for point in points]
        self.assertEqual((first["observation_kind"], second["observation_kind"]), ("detail", "list"))
        observed(self, first["observation"], payout={"amount": 23, "currency": "EUR"}, approval="manual",
                 restrictions=["No ads"])
        self.assertEqual(first["observation"]["raw"]["products"],
                         [{"name": "Synthetic plan", "commission": {"type": "percent", "percent": 15}}])
        self.assertTrue(set(f.K_COMMISSION_FIELDS + ("payout",)).isdisjoint(second["field_coverage"]))
        self.assertFalse(any(event.get("field") == "payout" for event in s.events()))
        listing = s.cli("search", "--payout-max", "25", "EUR", "--status", "all", offline=True)
        result, = listing["rows"]
        self.assertEqual((result["id"], result["status"]), (f.K_ID, "review"))

    def test_commission_facts_and_mixed_terms_use_frozen_mapping(self):
        base = f.K_A["commission"]
        usd = dict(type="fixed", amount=4700, currency="USD", recurring=False)
        partial = "15% recurring on some products, one-time on the rest"
        cases = [
            ("O", "15% one-time", base, {"mode": "percent", "amount": 15}, False, None),
            ("D", "47 USD", usd, {"mode": "fixed", "amount": 47, "currency": "USD"}, False, None),
            ("J", "4700 JPY", dict(usd, currency="JPY"), {"mode": "fixed", "amount": 4700, "currency": "JPY"}, False, None),
            ("U", "Up to 15%", base, {"mode": "conditional", "rate": "Up to 15%"}, False, None),
            ("M", partial, dict(base, recurring=True), {"mode": "conditional", "rate": partial}, None, None),
            ("R", "15% recurring", dict(base, recurring=True, duration_months=12), {"mode": "percent", "amount": 15},
             True, "12 months"),
            ("L", "15% lifetime", dict(base, recurring=True), {"mode": "percent", "amount": 15}, True, "lifetime"),
        ]
        items = [dict(f.K_A, slug=slug, url="https://klibon.com/programs/" + slug, terms=terms, cookie_days=0,
                      commission=dict(raw, irrelevant="guard-secret"), earnings_per_sale=9900,
                      products=[{"forbidden": "guard-secret"}], agentPrompt="guard-secret",
                      logo="https://guard.invalid/logo", min_payout_amount=9500)
                 for slug, terms, raw, *_ in cases]
        s = self.scenario()
        report = self.collect(s, [f.k(*items)])
        self.assertEqual(report["batch"]["field_coverage"], {"list": FIELDS, "detail": []})
        for slug, terms, raw, charge, recurring, duration in cases:
            with self.subTest(slug=slug):
                record = s.latest("klibon:" + slug)["observation"]
                observed(self, record, commission=charge, conditions=terms, recurring=recurring, duration=duration,
                         event=None, cookie_days=0, channel="Klibon", payout=None)
                self.assertEqual(record["raw"]["commission"], raw)
                self.assertEqual(record["license"]["attribution"], f.LICENSE["attribution"])
        self.assertEqual(s.latest("klibon:M")["observation"]["recurring"]["reason"], "partial products")
        evidence = json.dumps(s.facts())
        for secret in ("irrelevant", "guard-secret", "guard.invalid", "earnings_per_sale", "agentPrompt", "min_payout"):
            self.assertNotIn(secret, evidence)

    def test_ac56a_negated_lifetime_without_months_keeps_duration_unknown_and_terms(self):
        s = self.scenario()
        terms = "15% recurring, not lifetime"
        item = dict(f.K_A, terms=terms, commission=dict(f.K_A["commission"], recurring=True))
        self.collect(s, [f.k(item)])
        record = s.latest(f.K_ID)["observation"]
        observed(self, record, commission={"mode": "percent", "amount": 15}, recurring=True,
                 duration=None, conditions=terms)
        self.assertEqual(record["raw"]["commission"], item["commission"])
        self.assertEqual(record["raw"]["kind"], None)

    def test_ac56b_ambiguous_lifetime_sentences_stay_unknown_with_original_terms(self):
        for index, terms in enumerate(("15% recurring, not a lifetime commission",
                                       "15% recurring, lifetime commissions are not available")):
            with self.subTest(terms=terms):
                s = self.scenario()
                item = dict(f.K_A, terms=terms, commission=dict(f.K_A["commission"], recurring=True))
                self.collect(s, [f.k(item)])
                record = s.latest(f.K_ID)["observation"]
                observed(self, record, commission={"mode": "percent", "amount": 15}, recurring=True,
                         duration=None, conditions=terms)
                self.assertEqual(record["raw"]["commission"], item["commission"])

    def test_partial_schema_and_invalid_known_values_abort_the_entire_source(self):
        s = self.scenario()
        self.collect(s, [BASE_PAGE])
        before = s.facts()
        without = {key: val for key, val in SECOND.items() if key not in ("commission", "terms")}
        for broken in (without, dict(SECOND, terms=None), dict(SECOND, terms="up to 10%",
                                                               commission=dict(SECOND["commission"], percent=-1)),
                       dict(SECOND, terms="10% on some products", commission=dict(SECOND["commission"], recurring=1)),
                       dict(SECOND, commission=dict(SECOND["commission"], duration_months=-1)),
                       dict(SECOND, cookie_days=-1), dict(SECOND, updated_at="2026-02-30"),
                       dict(SECOND, url="https://member:guard-secret@klibon.com/programs/U")):
            result = self.collect(s, [f.k(f.K_A, broken)], at=f.T2, failure="validation")
            self.assertEqual((result["total"], result["received"], result["unique"]), (2, 2, 2))
            self.assertEqual(s.facts(), before)

    def test_replay_and_empty_directory_keep_exact_batch_and_existing_observations(self):
        s = self.scenario()
        report = self.collect(s, [BASE_PAGE], operation="replay")
        self.assertEqual((report["batch"]["attempt_id"], report["batch"]["batch_id"]),
                         ("synthetic-attempt", "synthetic-batch"))
        self.assertEqual((report["first"]["inserted"], report["replay"]["inserted"], report["replay"]["duplicates"]),
                         (1, 0, 1))
        self.assertEqual(s.counts(), (1, 1, 1))
        self.assertEqual(rows(s.db, "SELECT count(*) FROM observation_occurrences"), [(1,)])
        empty = self.collect(s, [f.k()], at=f.T2)
        self.assertEqual(tuple(empty[key] for key in ("total", "received", "unique", "inserted", "duplicates")), (0,) * 5)
        self.assertEqual(empty["batch"]["list_coverage"]["pages"], [{"offset": 0, "count": 0}])
        self.assertEqual(empty["batch"]["field_coverage"], {"list": [], "detail": []})
        self.assertEqual(s.counts(), (2, 1, 1))
        self.assertEqual([event["type"] for event in s.events()], ["first_observed"])

    def test_legacy_identity_continuity_and_late_conflict_roll_back(self):
        s = self.scenario()
        s.cli("collect", f.K, "--directory", entry="legacy", wire=[f.k(SECOND)])
        before = s.facts()
        for conflict in ({"url": "https://klibon.com/programs/new-U"}, {"name": "Other merchant"}):
            report = self.collect(s, [f.k(f.K_A, dict(SECOND) | conflict)], at=f.T2, failure="identity")
            self.assertEqual(report["failure"]["code"], "identity_conflict")
            self.assertEqual(s.facts(), before)
        success = self.collect(s, [f.k(f.K_A, SECOND)], at=f.T2)
        self.assertEqual(success["inserted"], 2)
        self.assertEqual(s.counts(), (2, 3, 2))

    def test_grant_mismatch_expiry_or_offline_never_requests_or_creates_database(self):
        for command, code in (("revoke", "retain_unknown"), ("expired", "grant_denied"),
                              ("wrong_version", "grant_mismatch"), ("wrong_source", "grant_mismatch"),
                              ("wrong_license", "grant_mismatch"), ("not_online", "grant_mismatch"),
                              ("missing_research", "retain_unknown"), ("collect", "offline")):
            with self.subTest(command=command):
                s = self.scenario()
                report = self.collect(s, operation=command, offline=code == "offline", failure="permission")
                self.assertEqual(report["failure"]["code"], code)
                self.assertEqual(manifest(s.work), {})

    def test_recheck_wait_body_ingest_and_actual_sqlite_write(self):
        s = self.scenario()
        self.collect(s, [BASE_PAGE])
        before = s.facts()
        limited = f.reply(f.K_URL, status=429, headers={"Retry-After": "3"})
        for operation, page, stage, written in (("revoke_during_wait", limited, "permission", []),
                                               ("revoke_after_body", BASE_PAGE, "permission", []),
                                               ("revoke_before_persist", BASE_PAGE, "permission", []),
                                               ("revoke_after_write", BASE_PAGE, "permission", [1]),
                                               ("storage_failure", BASE_PAGE, "commit", [1])):
            with self.subTest(operation=operation):
                report = self.collect(s, [page], at=f.T2, operation=operation, failure=stage)
                self.assertEqual(report["written"], written)
                self.assertEqual(s.facts(), before)

    def test_second_page_timeout_leaves_first_page_counts_without_committing(self):
        s = self.scenario()
        self.collect(s, [BASE_PAGE])
        before = s.facts()
        first, second = f.paging()
        result = self.collect(s, [first, f.timeout(second["url"])], at=f.T2, failure="request")
        self.assertEqual(result["failure"], {"stage": "request", "code": "timeout", "offset": 100})
        self.assertEqual((result["requests"], result["total"], result["received"], result["unique"]), (2, 101, 100, 100))
        self.assertEqual(s.facts(), before)
