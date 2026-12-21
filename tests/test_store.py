from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from affiliate_radar import store
from affiliate_radar.model import Invalid, normalize
from tests.fixtures import demo


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "work.sqlite3"
        self.rows = list(map(normalize, demo()))

    def test_reopen(self):
        self.assertEqual(store.history(self.db), [])
        self.assertFalse(self.db.exists())
        self.assertEqual(store.save(self.db, self.rows)["inserted"], 5)
        self.assertEqual(store.save(self.db, self.rows[::-1])["duplicates"], 5)
        self.assertEqual(store.history(self.db), self.rows)
        store.save(self.db, [normalize(dict(demo()[0], source="other"))])
        self.assertEqual(len(store.history(self.db)), 6)

    def test_conflict(self):
        a = demo()[0]
        blank = normalize(dict(a, market=None, channel=None, observed_at="2026-01-11T00:00:00Z"))
        store.save(self.db, [blank, self.rows[0]])
        for field in ("market", "channel", "merchant"):
            changed = normalize(dict(a, **{field: "GB"}))
            with self.assertRaisesRegex(Invalid, "record 2"):
                store.save(self.db, [self.rows[1], changed])
            self.assertEqual(store.history(self.db), [self.rows[0], blank])
        store.save(self.db, self.rows)
        self.assertEqual(len(store.history(self.db)), 6)

    def test_failure_mid_write(self):
        original = store.add
        def fail(db, row):
            if row["source_id"] == "C":
                raise sqlite3.OperationalError("full")
            return original(db, row)
        for before in ([], self.rows[:1]):
            if before:
                store.save(self.db, before)
            with patch.object(store, "add", fail), self.assertRaises(sqlite3.OperationalError):
                store.save(self.db, self.rows)
            self.assertEqual(self.db.exists(), bool(before))
            self.assertEqual(store.history(self.db), before)
        self.assertEqual(store.save(self.db, self.rows)["inserted"], 4)
        self.assertEqual(store.history(self.db), self.rows)
