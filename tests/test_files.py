from pathlib import Path
import tempfile
import unittest
from affiliate_radar.files import read_file, Invalid
from tests.fixtures import variants, write

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class Files(unittest.TestCase):
    def test_equivalent(self):
        for name in ("contract", "demo"):
            self.assertEqual(read_file(EXAMPLES / (name + ".csv")), read_file(EXAMPLES / (name + ".json")))

    def test_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, records in variants():
                for ext, loc in (("csv", "line 4"), ("json", "index 2")):
                    path = Path(tmp) / ("test." + ext)
                    write(path, records)
                    if name.startswith("bad_"):
                        with self.assertRaisesRegex(Invalid, loc):
                            read_file(path)
                    else:
                        self.assertEqual(len(read_file(path)), 5)
            for data, err in [(b'[{}', "line 1 column"), (b'[]', "empty"), (b'{}', "array"),
                              (b'[{"a":1,"a":2}]', "duplicate"), (b'\xff', "UTF-8")]:
                path.write_bytes(data)
                with self.assertRaisesRegex(Invalid, err):
                    read_file(path)
            path = path.with_suffix(".csv")
            header = "merchant,source,source_id,source_url,observed_at"
            for s in (header + ",merchant", header + "\nX,Y", header + '\n"broken'):
                path.write_text(s)
                with self.assertRaisesRegex(Invalid, "line"):
                    read_file(path)
