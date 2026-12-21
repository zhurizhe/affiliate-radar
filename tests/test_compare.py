from tests.test_cli import CLI, ROOT
from tests.test_query import ids


class Compare(CLI):
    def test_in_order(self):
        self.call("import", ROOT / "examples/demo.json")
        result = self.call("compare", "demo:B", "demo:A")
        self.assertEqual(ids(result), ["B", "A"])
        cells = result["columns"]
        self.assertEqual(cells["conditions"][0][0]["value"], "first order")
        self.assertEqual(cells["duration"][1][0]["value"], "first 12 months")
        self.assertEqual(cells["event"][1][0]["value"], "sale")
        self.assertIn("branded", cells["restrictions"][1][0]["value"][0])
        self.assertTrue(cells["signup_url"][1][0]["value"].endswith("apply/A"))
        self.assertTrue(cells["source_url"][0][0].endswith("/B"))
        self.assertTrue(cells["observed_at"][1][0].startswith("2026-01-10"))
        self.assertIn("commission", result["differences"])
        self.assertNotIn("merchant", result["differences"])
        self.assertNotIn("ranking", result)
        for extra in ([], ["demo:A"], ["bad"]):
            self.call("compare", "demo:A", *extra, code=2)
