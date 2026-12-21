"""Synthetic batch acceptance; no network calls."""
import copy
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from affiliate_radar import klibon as k
from affiliate_radar.store import history, save, timeline
from affiliate_radar.events import query as read_events


class Collect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "db"
        env = patch.dict(os.environ, RADAR_OFFLINE="0")
        env.start()
        self.addCleanup(env.stop)
        self.lic = dict(id="CC-BY-4.0", attribution="Klibon https://klibon.com/programs", url=k.BY)
        self.items = [dict(name=s, slug=s, url="https://example.org/" + s,
                           updated_at="2026-01-01T00:00:00Z", cookie_days=30) for s in "abc"]
        self.pages = [dict(offset=0, total=3, license=self.lic, programs=self.items[:2]),
                      dict(offset=2, total=3, license=self.lic, programs=self.items[2:])]
        self.details = [dict(p, license=self.lic, terms="$5 flat", promotion_rules="No ads",
                             commission=dict(type="fixed", amount=500, currency="USD", recurring=False),
                             min_payout_amount=1000, payout_currency="USD") for p in self.items[:2]]

    def fake(self, *values):
        client = Mock(calls=0)
        def get(suffix):
            client.calls += 1
            value = values[client.calls - 1]
            if isinstance(value, Exception):
                raise value
            return copy.deepcopy(value)
        client.get.side_effect = get
        return client

    def run_batch(self, client=None):
        return k.collect(self.db, directory=True, slugs=["b", "a"], page_size=2,
                         client=client or self.fake(*self.pages, *self.details))

    def test_two_pages_three_lists_two_details_and_replay(self):
        client = self.fake(*self.pages, *self.details)
        report = self.run_batch(client)
        self.assertEqual(report["input"], 3)
        self.assertEqual(report["requests"], 4)
        self.assertEqual([c.args[0] for c in client.get.call_args_list],
                         ["?limit=2", "?limit=2&offset=2", "/a", "/b"])
        meta = report["batch"]
        self.assertEqual(meta["list_coverage"]["ids"], list("abc"))
        self.assertEqual(meta["detail_coverage"]["ids"], list("ab"))
        self.assertNotIn("commission", meta["field_coverage"]["list"])
        self.assertIn("payout", meta["field_coverage"]["detail"])
        rows = [dict(v["observation"], observation_kind=v["observation_kind"])
                for row in timeline(self.db)["rows"] for v in row["versions"]]
        before = history(self.db)
        self.assertEqual(len(before), 3)
        self.assertTrue(all(not r["conflicts"] for r in history(self.db, latest=True)))
        self.assertEqual(save(self.db, rows, batch=meta)["inserted"], 0)
        self.assertEqual(history(self.db), before)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM collection_batches").fetchone()[0], 1)
        # A later list-only pass cannot erase previously covered detail terms.
        k.collect(self.db, directory=True, page_size=2, client=self.fake(*self.pages))
        self.assertFalse([e for e in read_events(self.db)["rows"] if e["event"]["type"] in ("field_changed", "closed")])

    def test_detail_only_and_successful_empty(self):
        result = k.collect(self.db, slugs=["a"], page_size=2, client=self.fake(*self.pages, self.details[0]))
        self.assertEqual(result["input"], 1)
        self.assertEqual(history(self.db)[0]["payout"]["value"]["amount"], 10)
        empty = dict(offset=0, total=0, license=self.lic, programs=[])
        report = k.collect(self.db, directory=True, client=self.fake(empty))
        self.assertEqual(report["batch"]["outcome"], "SUCCESS")
        self.assertEqual(report["input"], 0)
        self.assertEqual(report["list_received"], 0)
        self.assertEqual(len(history(self.db)), 1)
        other = Path(self.tmp.name) / "empty"
        self.assertEqual(k.collect(other, directory=True, client=self.fake(empty))["input"], 0)
        self.assertTrue(other.exists())

    def test_failures_preserve_database_and_restore(self):
        self.run_batch()
        before = self.db.read_bytes()
        variants = [
            [self.pages[0], self.pages[0]],
            [self.pages[0], dict(self.pages[1], programs=[])],
            [self.pages[0], dict(self.pages[1], offset=3)],
            [self.pages[0], k.Unavailable("Klibon HTTP 429")],
            [self.pages[0], k.Unavailable("Klibon connection failed")],
            [*self.pages, dict(self.details[0], slug="b")],
            [*self.pages, k.Unavailable("Klibon HTTP 404")],
            [*self.pages, dict(self.details[0], license=dict(self.lic, id="other"))],
        ]
        for values in variants:
            with self.subTest(values=len(values)):
                with self.assertRaises(k.CollectionFailure) as error:
                    self.run_batch(self.fake(*values))
                self.assertEqual(error.exception.report["batch"]["outcome"], "FAILED")
                self.assertEqual(self.db.read_bytes(), before)
        # A late identity failure must roll back even valid rows and batch metadata.
        wrong = copy.deepcopy(self.details)
        wrong[1]["name"] = "conflicting name"
        pages = copy.deepcopy(self.pages)
        pages[0]["programs"][1]["name"] = "conflicting name"
        with self.assertRaises(k.CollectionFailure):
            self.run_batch(self.fake(*pages, *wrong))
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(self.run_batch()["batch"]["outcome"], "SUCCESS")
        self.assertFalse([e for e in read_events(self.db)["rows"] if e["event"]["type"] == "closed"])

    def test_offline_expired_and_revoked(self):
        client = self.fake(*self.pages)
        with patch.dict(os.environ, RADAR_OFFLINE="1"):
            with self.assertRaises(k.CollectionFailure):
                self.run_batch(client)
        client.get.assert_not_called()
        from datetime import date
        from dataclasses import replace
        for grant in (replace(k.LIVE, expires=date(2000, 1, 1)), replace(k.LIVE, actions=frozenset())):
            with patch.object(k, "LIVE", grant), self.assertRaises(k.CollectionFailure):
                self.run_batch(client)
        client.get.assert_not_called()
        self.assertFalse(self.db.exists())
        # Permission can expire/revoke between pages; stop before another GET.
        client = self.fake(*self.pages)
        grant = Mock(wraps=k.LIVE)
        grant.check.side_effect = [None, None, k.Invalid("source action not permitted")]
        with patch.object(k, "LIVE", grant), self.assertRaises(k.CollectionFailure):
            self.run_batch(client)
        self.assertEqual(client.get.call_count, 1)
        self.assertFalse(self.db.exists())

    def test_bad_scope_no_requests(self):
        client = self.fake()
        for kwargs in ({}, {"directory": True, "page_size": 101}, {"slugs": ["../bad"]}):
            with self.assertRaises(k.Invalid):
                k.collect(self.db, client=client, **kwargs)
        client.get.assert_not_called()

    def test_mixed_schema_and_commit_failure(self):
        pages = copy.deepcopy(self.pages)
        pages[0]["programs"][0].update(commission=self.details[0]["commission"], terms="$5 flat")
        with self.assertRaises(k.CollectionFailure):
            self.run_batch(self.fake(*pages, *self.details))
        self.assertFalse(self.db.exists())
        # Rollback happens after insertion begins, not just validation-before-write.
        with patch("affiliate_radar.events.revise", side_effect=sqlite3.OperationalError("private")):
            with self.assertRaises(k.CollectionFailure) as error:
                self.run_batch()
        self.assertNotIn("private", str(error.exception.report))
        self.assertFalse(self.db.exists())
        self.run_batch()
        before = self.db.read_bytes()
        with patch("affiliate_radar.events.revise", side_effect=sqlite3.OperationalError("private")):
            with self.assertRaises(k.CollectionFailure):
                self.run_batch()
        self.assertEqual(self.db.read_bytes(), before)

    def test_cli_offline_and_arguments(self):
        import contextlib
        import io
        import sys
        from affiliate_radar.cli import main
        args = ["radar", "--db", str(self.db), "collect", "klibon", "--directory", "--slug", "a"]
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", args), patch.dict(os.environ, RADAR_OFFLINE="1"), \
                patch.object(k.Client, "get") as network, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(main(), 3)
        network.assert_not_called()
        import json
        report = json.loads(out.getvalue())
        self.assertEqual(report["failure"]["reason"], "offline mode")
        self.assertEqual(report["requests"], 0)
        self.assertEqual(report["batch"]["outcome"], "FAILED")
        self.assertFalse(self.db.exists())

    @patch("affiliate_radar.klibon.time.sleep")
    def test_exhausted_retry_and_serial_pacing(self, sleep):
        from urllib.error import HTTPError
        client = k.Client()
        client.open = Mock(side_effect=[HTTPError(k.API, 429, "private", {"Retry-After": "1"}, None),
                                        HTTPError(k.API, 429, "private", {"Retry-After": "1"}, None)])
        with self.assertRaises(k.CollectionFailure) as error:
            k.collect(self.db, directory=True, client=client)
        self.assertEqual(client.calls, 2)
        self.assertEqual(error.exception.report["requests"], 2)
        self.assertIn("429", error.exception.report["failure"]["reason"])
        self.assertNotIn("private", str(error.exception.report))
        sleep.assert_any_call(1)
        self.assertTrue(any(0 < c.args[0] <= 0.51 for c in sleep.call_args_list))
        self.assertFalse(self.db.exists())
