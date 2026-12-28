"""AC-49–55. CLI admission, HTTP transfer and the independent cache clocks."""
from datetime import datetime
import sqlite3

from tests import sync_v04_fixtures as f
from tests.sync_v04_support import SyncCase, manifest, source_of


class Harness(SyncCase):
    def test_audit_denies_socket_dns_and_subprocess(self):
        scenario = self.scenario()
        out, err, trace = scenario.call(entry="guard", expected_calls=[], allow_guard=True)
        self.assertEqual(out.strip(), '["blocked", "blocked", "blocked"]')
        self.assertEqual(err, "")
        self.assertEqual(trace["denials"], ["socket.__new__", "socket.getaddrinfo", "os.posix_spawn"])
        self.assertEqual(manifest(scenario.work), {})

    def test_urllib_transport_records_actual_request_and_read(self):
        scenario = self.scenario()
        response = f.reply(f.O_URL, {"synthetic": "é"}, headers={"API-Version": "1"})
        out, err, trace = scenario.call(f.O_URL, entry="transport", wire=[response], expected_calls=[f.O_URL])
        self.assertEqual(out.strip(), '{"synthetic":"é"}')
        self.assertEqual(err, "")
        call, = trace["calls"]
        self.assertEqual((call["status"], call["reads"], call["read_bytes"]), (200, [8_000_001], 18))
        self.assertEqual(call["requested_at"], f.T1)
        self.assertEqual(call["received_at"], f.T1)

    def test_synthetic_grant_accepts_only_api_v1_before_revocation_without_distribution(self):
        scenario = self.scenario()
        out, err, _ = scenario.call(entry="grant", grant="synthetic", expected_calls=[])
        self.assertEqual(err, "")
        from tests.sync_v04_support import read_json
        self.assertEqual(read_json(out), ["openaffiliate-api", True, ["read", "research", "retain"], [True, True, True]])

    def test_transport_aborts_before_any_out_of_script_request(self):
        scenario = self.scenario()
        with self.assertRaisesRegex(RuntimeError, "unexpected HTTPS request"):
            scenario.call("https://guard.invalid/", entry="transport", wire=[f.o(f.O_A)])

    def test_legacy_collect_independently_exercises_fake_http_retry_and_virtual_clock(self):
        s = self.scenario()
        wire = [f.reply(f.K_URL, status=429, headers={"Retry-After": "3"}), f.k(f.K_A)]
        out, err, trace = s.call("collect", f.K, "--directory", entry="legacy", wire=wire,
                                 expected_calls=[f.K_URL, f.K_URL])
        self.assertEqual(err, "")
        from tests.sync_v04_support import read_json
        self.assertEqual(read_json(out)["batch"]["completed_at"], "2026-01-10T00:00:03+00:00")
        self.assertEqual(trace["calls"][0]["status"], 429)
        self.assertEqual(trace["calls"][1]["requested_at"], "2026-01-10T00:00:03.000000Z")
        self.assertEqual(sum(wait["seconds"] for wait in trace["sleeps"]), 3)
        self.assertEqual(s.counts(), (1, 1, 1))


class Admission(SyncCase):
    def test_ac49_no_install_source_help(self):
        s = self.scenario()
        root, _, _ = s.call("--help", expected_calls=[], entry="module")
        self.assertRegex(root, r"\bsync\b")
        help_text, _, _ = s.call("sync", "--help", expected_calls=[], entry="module")
        for word in ("--source", "--status", "klibon", "openaffiliate", "directory"):
            self.assertIn(word, help_text.lower())
        self.assertEqual(manifest(s.work), {})

    def test_ac49_both_entrypoints_reject_illegal_options_without_leaking_values(self):
        installed = self.install()
        errors = [("--source", "guard-secret"), ("--source", f.K, "--source", f.O),
                  ("--status", "--source", f.K), ("--sta",)]
        for name, options in (("module", {"entry": "module"}), ("installed", installed)):
            for flags in errors:
                with self.subTest(entry=name, flags=flags):
                    s = self.scenario()
                    out, err, _ = s.call("sync", *flags, code=2, expected_calls=[], **options)
                    self.assertEqual(out, "")
                    self.assertNotIn("guard-secret", err)
                    self.assertTrue(err.strip())
                    self.assertEqual(manifest(s.work), {})
                    # Unknown subcommand already exits 2 at the baseline. Verify that
                    # this entry really offers sync before crediting rejection of flags.
                    help_text, _, _ = s.call("sync", "--help", expected_calls=[], **options)
                    self.assertIn("--status", help_text)

    def test_ac50_read_only_status_does_not_infer_sync_from_other_commands(self):
        for state in ("absent", "import", "collect", "check", "unrelated"):
            with self.subTest(state=state):
                s = self.scenario()
                expected_id = "demo:A"
                code = 3 if state == "unrelated" else 0
                if state in {"import", "check"}:
                    self.assertEqual(s.import_rows(f.full_row())["inserted"], 1)
                if state == "collect":
                    expected_id = f.K_ID
                    self.assertEqual(s.cli("collect", f.K, "--directory", wire=[f.k(f.K_A)], entry="legacy")["inserted"], 1)
                if state == "check":
                    spec = s.input("rule-input.json", f.UP_RULE)
                    rule = s.work / "saved.json"
                    s.cli("rule-save", "--name", "rise", "--revision", "1", "--input", spec, "--output", rule,
                          entry="legacy", offline=True)
                    s.cli("check", "--rule", rule, "--state", s.work / "state.json", "--output", s.work / "first.json",
                          entry="legacy", offline=True)
                if state == "unrelated":
                    from contextlib import closing
                    with closing(sqlite3.connect(s.db)) as db, db:
                        db.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
                status = s.status(code=code)
                if code == 0:
                    s.never(status)
                if state not in {"absent", "unrelated"}:
                    self.assertEqual([row["id"] for row in s.cli("search", offline=True)["rows"]], [expected_id])

    def test_ac51_default_dual_and_explicit_permission_deny_without_starting(self):
        scenario = self.scenario()
        result, trace = scenario.sync(wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)])
        self.assertEqual(result["selected"], [f.K, f.O])
        scenario.success(result, f.K, [f.K_ID], f.T1, trace=trace)
        scenario.success(result, f.O, [f.O_ID, f.U_ID], f.T1, trace=trace)
        for flags, offline, grant, diagnosis in [
            (("--source", f.O), False, "none", "retain_unknown"),
            (("--source", f.K), True, "default", "offline"),
            ((), False, "none", "no_enabled_source"),
        ]:
            with self.subTest(flags=flags, offline=offline, grant=grant):
                before = manifest(scenario.work)
                out, err, _ = scenario.call("sync", *flags, code=2, offline=offline, grant=grant, expected_calls=[])
                self.assertEqual(out, "")
                self.assertIn(diagnosis, err.lower())
                self.assertEqual(manifest(scenario.work), before)
        self.assertEqual(scenario.status()["run_id"], result["run_id"])

    def test_ac51_synthetic_single_source_does_not_select_klibon(self):
        s = self.scenario()
        result, trace = s.sync(f.O, grant="synthetic", wire=[f.o(f.O_A, f.O_U)])
        s.success(result, f.O, [f.O_ID, f.U_ID], f.T1, trace=trace)
        self.assertEqual((source_of(result, f.K)["result"], source_of(result, f.K)["last_attempt"]), ("NOT_SELECTED", None))

    def test_ac51_offline_and_missing_grants_leave_empty_directory_empty(self):
        for flags, offline, grant, diagnosis in [(("--source", f.O), False, "none", "retain_unknown"),
                                                  (("--source", f.K), True, "default", "offline"),
                                                  ((), False, "none", "no_enabled_source")]:
            with self.subTest(flags=flags, offline=offline, grant=grant):
                s = self.scenario()
                out, err, _ = s.call("sync", *flags, code=2, offline=offline, grant=grant, expected_calls=[])
                self.assertEqual(out, "")
                self.assertIn(diagnosis, err.lower())
                self.assertEqual(manifest(s.work), {})

    def test_ac52_revocation_before_request_during_wait_after_body_and_before_reference(self):
        first = f.o(f.O_A, f.O_U)
        at_retry = f.reply(f.O_URL, status=429, headers={"Retry-After": "3"})
        for point, script, calls in [("running", [], []), ("wait", [at_retry], [f.O_URL]),
                                     ("after_body", [first], [f.O_URL]), ("o_reference", [first], [f.O_URL])]:
            with self.subTest(point=point):
                s = self.scenario()
                initial, _ = s.sync(f.O, grant="synthetic", wire=[first])
                previous = source_of(initial, f.O)["last_success"]
                before = s.facts()
                result, trace = s.sync(f.O, grant="synthetic", at=f.T2, wire=script, expected_calls=calls,
                                       outcome="FAILED", hook=dict(point=point, action="revoke", previous_batches=1))
                s.failed(result, f.O, stage="permission", last_success=previous, trace=trace)
                self.assertEqual(s.facts(), before)
                status = s.status(at=f.T2, grant="none")
                self.assertFalse(source_of(status, f.O)["enabled"])
                self.assertEqual(source_of(status, f.O)["last_success"], previous)

    def test_ac52_preselection_revocation_preserves_first_attempt(self):
        s = self.scenario()
        initial, _ = s.sync(f.O, grant="synthetic", wire=[f.o(f.O_A, f.O_U)])
        before = manifest(s.work)
        out, err, _ = s.call("sync", "--source", f.O, code=2, expected_calls=[], grant="none")
        self.assertEqual(out, "")
        self.assertIn("retain_unknown", err)
        self.assertEqual(manifest(s.work), before)
        status = s.status(grant="none")
        self.assertFalse(source_of(status, f.O)["enabled"])
        self.assertEqual(source_of(status, f.O)["last_attempt"], source_of(initial, f.O)["last_attempt"])


class Requests(SyncCase):
    def test_ac53_klibon_two_pages_and_openaffiliate_reversed_array(self):
        k = self.scenario()
        r, trace = k.sync(f.K, wire=f.paging())
        k.success(r, f.K, [f"klibon:P{i:03}" for i in range(101)], trace["calls"][-1]["received_at"],
                  trace=trace, pages=[{"offset": 0, "count": 100}, {"offset": 100, "count": 1}])
        self.assertEqual(k.counts(), (1, 101, 101))
        self.assertEqual([item["offset"] for item in source_of(r, f.K)["last_attempt"]["http"]], [0, 100])
        results = []
        for source_rows in ((f.O_A, f.O_U), (f.O_U, f.O_A)):
            o = self.scenario()
            r, trace = o.sync(f.O, grant="synthetic", wire=[f.o(*source_rows)])
            a, b = o.success(r, f.O, [f.O_ID, f.U_ID], f.T1, trace=trace)
            self.assertEqual(a["http"][0]["api_version"], "1")
            results.append(b["list_coverage"])
        self.assertEqual(results[0], results[1])

    def test_ac53_rejects_incomplete_or_ambiguous_pages(self):
        first, second = f.paging()
        import json
        page = json.loads(second["wire"])
        cases = [(f.K, [first, f.reply(second["url"], page | change)], None) for change in (
            {"offset": 0}, {"offset": 101}, {"total": 102}, {"programs": []},
            {"programs": [json.loads(first["wire"])["programs"][0]]},
            {"license": dict(f.LICENSE, id="synthetic-wrong-license")}, {"limit": 99})]
        wrong_o = [(f.o(f.O_A, f.O_U, headers={}), None),
                   (f.o(f.O_A, f.O_U, headers=dict(f.O_HEADERS) | {"API-Version": "2"}), None),
                   (f.reply(f.O_URL, {"total": 2, "programs": [f.O_A, f.O_U]}, headers=f.O_HEADERS), None),
                   (f.o(f.O_A, f.O_U, offset=1), None), (f.o(f.O_A, f.O_U, total=3), (3, 2, 2)),
                   (f.o(f.O_A, f.O_A), (2, 2, 1)), (f.o(f.O_A, total=True), None),
                   (f.o(f.O_A, f.O_U, filters={"category": "backup"}), None),
                   (f.o(f.O_A, f.O_U, nextPage="https://guard.invalid/next"), None)]
        cases += [(f.O, [response], counts) for response, counts in wrong_o]
        for index, (channel, wire, counts) in enumerate(cases):
            with self.subTest(index=index, channel=channel):
                s = self.scenario()
                r, trace = s.sync(channel, grant="synthetic", wire=wire, outcome="FAILED")
                s.failed(r, channel, counts=counts, trace=trace)
                self.assertEqual(s.counts(), (0, 0, 0))

    def test_ac54_429_retries_once_at_each_allowed_wait(self):
        for channel, url, ok, ids in ((f.K, f.K_URL, f.k(f.K_A), [f.K_ID]),
                                     (f.O, f.O_URL, f.o(f.O_A, f.O_U), [f.O_ID, f.U_ID])):
            for header, seconds in [("3", 3), ("Sat, 10 Jan 2026 00:00:05 GMT", 5), (None, 1), ("60", 60)]:
                with self.subTest(source=channel, retry_after=header):
                    s = self.scenario()
                    limit = f.reply(url, status=429, headers={"Retry-After": header} if header is not None else {})
                    r, trace = s.sync(channel, grant="synthetic", wire=[limit, ok])
                    s.success(r, channel, ids, trace["calls"][-1]["received_at"], trace=trace)
                    self.assertEqual(s.counts(), (1, len(ids), len(ids)))
                    self.assertEqual([x["status"] for x in trace["calls"]], [429, 200])
                    self.assertGreaterEqual(sum(x["seconds"] for x in trace["sleeps"]), seconds)
                    requested, retried = (datetime.fromisoformat(call["requested_at"]) for call in trace["calls"])
                    self.assertGreaterEqual((retried - requested).total_seconds(), seconds)

    def test_ac54_wire_failure_never_follows_redirect_or_reads_past_limit(self):
        for channel, url in ((f.K, f.K_URL), (f.O, f.O_URL)):
            headers = f.O_HEADERS if channel == f.O else {}
            limited = f.reply(url, status=429, headers={"Retry-After": "1"})
            valid = f.k(f.K_A) if channel == f.K else f.o(f.O_A, f.O_U)
            duplicate = valid["wire"].replace('"total":', '"total":0,"total":', 1)
            oversized = valid["wire"].ljust(8_000_001)
            cases = [
                ("retry_above_max", [f.reply(url, status=429, headers={"Retry-After": "61"})]),
                ("invalid_retry", [f.reply(url, status=429, headers={"Retry-After": "guard-secret"})]),
                ("limited_twice", [limited, limited]), ("redirect", [f.reply(url, status=302, headers={"Location": "https://guard.invalid/"})]),
                ("not_modified", [f.reply(url, status=304)]), ("server_error", [f.reply(url, status=500, wire="guard-secret")]),
                ("timeout", [f.timeout(url)]), ("truncated", [f.reply(url, wire=valid["wire"][:-1], headers=headers)]),
                ("wrong_length", [valid | {"headers": dict(headers, **{"Content-Length": "7"})}]),
                ("encoding", [valid | {"headers": dict(headers, **{"Content-Encoding": "gzip"})}]),
                ("repeated_key", [f.reply(url, wire=duplicate, headers=headers)]),
                ("oversize", [f.reply(url, wire=oversized, headers=headers)]),
            ]
            if channel == f.K:
                first, _ = f.paging()
                import json
                cases.append(("over_page_budget", [f.reply(url, json.loads(first["wire"]) | {"total": 10001})]))
            for name, wire in cases:
                with self.subTest(source=channel, name=name):
                    s = self.scenario()
                    r, trace = s.sync(channel, grant="synthetic", wire=wire, outcome="FAILED")
                    s.failed(r, channel, stage="request" if name == "timeout" else None,
                             counts=(None, 0, 0) if name == "timeout" else None, trace=trace)
                    self.assertEqual(s.counts(), (0, 0, 0))
                    if name == "oversize":
                        self.assertEqual(trace["calls"][0]["read_bytes"], 8_000_001)
                    if name == "limited_twice":
                        self.assertGreaterEqual(sum(item["seconds"] for item in trace["sleeps"]), 1)

    def test_ac55_http_freshness_and_local_stale_clock_are_independent(self):
        s = self.scenario()
        r, trace = s.sync(f.O, grant="synthetic", wire=[f.o(f.O_A, f.O_U, headers=f.O_HEADERS | {"Age": "3599"})])
        a, _ = s.success(r, f.O, [f.O_ID, f.U_ID], f.T1, trace=trace)
        self.assertEqual((a["http"][0]["freshness"], a["http"][0]["age"], a["http"][0]["ttl"]), ("FRESH", 3599, 3600))
        for at, expected in [("2026-01-10T23:59:59.000000Z", False), (f.T2, True), ("2026-01-09T23:59:59.000000Z", None)]:
            status = source_of(s.status(at=at, grant="synthetic"), f.O)
            self.assertIs(status["stale"], expected)
            self.assertEqual(status["last_success"], a)
        point = s.latest(f.O_ID)["observation"]
        self.assertEqual((point["observed_at"], point["updated_at"]["value"], point["verified_at"]["value"]),
                         (f.T1, "2026-01-08", "2026-01-07"))

    def test_ac55_cache_errors_last_page_rollback_and_no_evidence(self):
        first, last = f.paging()
        cases = [(f.O, [f.o(f.O_A, f.O_U, headers=f.O_HEADERS | extra)], freshness) for extra, freshness in [
            ({"Age": "3600"}, "STALE"), ({"Date": "Fri, 09 Jan 2026 22:59:59 GMT"}, "STALE"),
            ({"Cache-Control": "no-store"}, None), ({"Cache-Control": "no-cache"}, None),
            ({"Cache-Control": "s-maxage=3, s-maxage=4"}, None), ({"Age": "-1"}, None)]]
        cases.append((f.K, [first, last | {"headers": {"Age": "3600", "Cache-Control": "max-age=3600"}}], "STALE"))
        for channel, wire, freshness in cases:
            with self.subTest(source=channel, headers=wire[-1]["headers"]):
                s = self.scenario()
                r, trace = s.sync(channel, grant="synthetic", wire=wire, outcome="FAILED")
                a = s.failed(r, channel, stage="cache", trace=trace)
                if freshness:
                    self.assertEqual(a["http"][-1]["freshness"], freshness)
                self.assertEqual(s.counts(), (0, 0, 0))
        s = self.scenario()
        r, trace = s.sync(f.O, grant="synthetic", wire=[f.o(f.O_A, f.O_U, headers={"API-Version": "1"})])
        a, _ = s.success(r, f.O, [f.O_ID, f.U_ID], f.T1, trace=trace)
        self.assertEqual(a["http"][0]["freshness"], "UNKNOWN")
