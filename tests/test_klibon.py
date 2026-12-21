from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from affiliate_radar import klibon as k
from affiliate_radar.store import history


class Klibon(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "db"
        env = patch.dict(os.environ, RADAR_OFFLINE="0")
        env.start()
        self.addCleanup(env.stop)
        self.lic = dict(id="CC-BY-4.0", attribution="Klibon https://klibon.com/programs", url=k.BY)
        self.p = dict(name="Example", slug="x", url="https://example.org/x",
                      updated_at="2026-01-01T00:00:00Z", cookie_days=30, terms="$5 flat",
                      commission=dict(type="fixed", amount=500, currency="USD", recurring=False))
        self.listing = dict(offset=0, total=1, license=self.lic, programs=[self.p])
        self.detail = dict(self.p, license=self.lic, products=[dict(name="X", commission=self.p["commission"])],
                           min_payout_amount=2300, payout_currency="EUR", promotion_rules="")

    def fake(self, *pages):
        return Mock(get=Mock(side_effect=pages), calls=len(pages))

    def test_success_then_failure(self):
        k.fetch(self.db, "x", self.fake(self.listing, self.detail))
        row, = history(self.db)
        self.assertEqual(row["payout"]["value"]["amount"], 23)
        self.assertEqual(row["commission"]["value"]["amount"], 5)
        self.assertEqual(row["promotion"]["state"], "UNKNOWN")
        self.assertEqual(row["restrictions"]["state"], "UNKNOWN")
        self.assertEqual(row["raw"]["products"][0]["name"], "X")
        for bad in (dict(slug="other"), dict(license=dict(self.lic, id="other")), dict(cookie_days=5)):
            with self.assertRaises(k.Invalid):
                k.fetch(self.db, "x", self.fake(self.listing, dict(self.detail, **bad)))
        with self.assertRaises(k.Unavailable):
            k.fetch(self.db, "x", self.fake(dict(self.listing, total=2), k.Unavailable("offline")))
        self.assertEqual(history(self.db), [row])

    def test_pages(self):
        pages = [dict(self.listing, total=2),
                 dict(self.listing, total=2, offset=1, programs=[dict(self.p, slug="y")]),
                 dict(self.detail, promotion_rules="No branded ads")]
        self.assertEqual(k.fetch(self.db, "x", self.fake(*pages))["total"], 2)
        self.assertEqual(history(self.db)[0]["restrictions"]["value"], ["No branded ads"])

    @patch("affiliate_radar.klibon.time.sleep")
    def test_rate_limit(self, sleep):
        client = k.Client()
        def limited(delay):
            return HTTPError(k.API, 429, "secret", {"Retry-After": delay}, None)
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{}'
        client.open = Mock(side_effect=[limited("3"), response, limited("90")])
        self.assertEqual(client.get(""), {})
        sleep.assert_any_call(3)
        with self.assertRaisesRegex(k.Unavailable, "429"):
            client.get("")
        self.assertEqual(client.calls, 3)
