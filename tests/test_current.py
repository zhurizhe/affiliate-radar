from itertools import permutations
from pathlib import Path
import tempfile
import unittest
from affiliate_radar.current import current
from affiliate_radar.model import normalize
from affiliate_radar.store import history, save
from tests.fixtures import demo


def dated(time, rate, suffix=""):
    a = demo()[0]
    fee = None if rate is None else dict(mode="percent", amount=rate)
    return normalize(dict(a, observed_at="2026-01-" + time, commission=fee,
                          source_url=a["source_url"] + suffix))


class Current(unittest.TestCase):
    def test_late_and_conflict(self):
        a = dated("10T00:00:00Z", 20)
        b = dated("12T00:00:00Z", None)
        c = dated("11T20:00:00Z", 25)
        d = dated("12T08:00:00+08:00", 20, "/terms")
        self.assertEqual(current([a, b, c])[0]["versions"], [b])
        expected = current([b, d])
        self.assertEqual(expected[0]["conflicts"], ["commission"])
        self.assertCountEqual(expected[0]["versions"], [b, d])
        for rows in permutations([a, b, c, d]):
            self.assertEqual(current(rows), expected)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "work"
            self.assertEqual(save(db, [a, b, c, d])["conflicts"], 1)
            self.assertEqual(history(db, latest=True), expected)
            later = dated("12T00:00:00.000001Z", 10)
            self.assertEqual(save(db, [later])["conflicts"], 0)
            self.assertEqual(history(db, latest=True)[0]["versions"], [later])
            self.assertEqual(len(history(db)), 5)

    def test_distinct_sources(self):
        a = dated("10T00:00:00Z", 20)
        b = dated("10T00:00:00Z", 20, "/more")
        plan, = current([a, b])
        self.assertEqual(plan["conflicts"], [])
        self.assertEqual(len(plan["versions"]), 2)
