import unittest
from affiliate_radar.model import Invalid, normalize
from tests.fixtures import demo, variants


class Validation(unittest.TestCase):
    def test_fields(self):
        a, b, c, d, e = map(normalize, dict(variants())["states"])
        self.assertEqual(a["commission"]["value"], {"mode": "percent", "amount": 20})
        self.assertEqual(a["duration"]["value"], "first 12 months")
        self.assertEqual(d["commission"]["value"]["amount"], 0)
        self.assertEqual(b["cookie_days"], {"state": "NA"})
        self.assertEqual(c["cookie_days"], {"state": "ESTIMATED", "value": 30})
        self.assertEqual(d["cookie_days"], {"state": "UNKNOWN"})
        self.assertEqual(e["cookie_days"], {"state": "OBSERVED", "value": 0})
        self.assertEqual(e["tags"]["value"], ["backup", "backup"])
        self.assertEqual(b["recurring"]["value"], False)
        self.assertEqual(a, normalize(dict(variants())["reverse"][-1]))

    def test_provenance(self):
        terms = dict(mode="hybrid", rate="per signup and upgrade", parts=[
            dict(mode="fixed", amount=1, currency="USD", event="signup"),
            dict(mode="percent", amount=15, event="upgrade", duration="12 months")])
        box = dict(state="UNKNOWN", reason="not disclosed", url="https://example.org/terms")
        a = normalize(dict(demo()[0], commission=terms, approval=box))
        self.assertEqual(a["approval"], box)
        self.assertEqual(a["commission"]["value"], terms)

    def test_decimal_text_reuses_lossless_legacy_float_format(self):
        from decimal import Decimal
        from affiliate_radar.files import decode
        from affiliate_radar.model import canonical
        for value, expected in (("0.00001", "1e-05"), ("1.0", "1.0"), ("0.0", "0.0"), ("-0.0", "-0.0"),
                                ("0.0001", "0.0001"), ("1e16", "1e+16"), ("30.000", "30.0"),
                                ("29.999999999999999", "29.999999999999999"), ("1e400", "1E+400"),
                                ("1e-400", "1E-400")):
            with self.subTest(value=value):
                self.assertEqual(canonical(Decimal(value)), expected)
                self.assertEqual(decode(expected), Decimal(value))

    def test_reject(self):
        for name, rows in variants():
            if name.startswith("bad_"):
                with self.assertRaises(Invalid):
                    normalize(rows[2])
        for key, value in [
            ("observed_at", "2026-01-01T00:00:00"), ("observed_at", "2026-01-01T00:00:00+05:60"),
            ("cookie_days", False), ("cookie_days", {"state": "NA", "value": 0}),
            ("payout", {"amount": -1, "currency": "USD"}), ("payout", {"amount": True, "currency": "USD"}),
            ("commission", {"mode": "percent", "amount": 10, "currency": "GBP"}),
            ("commission", {"mode": "hybrid", "rate": "mixed", "parts": [{"mode": "fixed", "amount": 2}]}),
            ("website", "file:///abc"), ("source_url", "https://a:secret@example.org"),
            ("signup_url", "https://example.org/?access_token=secret"),
            ("tags", {"state": "UNKNOWN", "url": "https://example.org/#password=secret"}),
        ]:
            with self.subTest(key=key), self.assertRaises(Invalid) as err:
                normalize(dict(demo()[0], **{key: value}))
            self.assertNotIn("secret", str(err.exception))
