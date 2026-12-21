from pathlib import Path
import tempfile
import unittest
from affiliate_radar.openaffiliate import COMMIT, Invalid, load, fee


class Archive(unittest.TestCase):
    def test_read_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            db = folder / "db"
            with self.assertRaisesRegex(Invalid, "version"):
                load(db, folder, "main")
            with self.assertRaisesRegex(Invalid, "count"):
                load(db, folder, COMMIT)
            for i in range(350):
                (folder / f"{i}.yaml").write_text("!!python/object:bogus {}")
            with self.assertRaisesRegex(Invalid, "tree mismatch"):
                load(db, folder, COMMIT)
            self.assertFalse(db.exists())

    def test_rate(self):
        self.assertEqual(fee(dict(type="one-time", rate="$2,100", currency="USD"))["amount"], 2100)
        self.assertEqual(fee(dict(type="recurring", rate="20-30%"))["mode"], "conditional")
        self.assertEqual(fee(dict(type="hybrid", rate="$5 + 10%"))["mode"], "hybrid")
