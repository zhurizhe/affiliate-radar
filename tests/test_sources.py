from dataclasses import replace
from datetime import date
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from affiliate_radar.model import Invalid
from affiliate_radar.sources import Grant, Unavailable, ingest
from affiliate_radar.store import history
from tests.fixtures import demo

GRANT = Grant("demo", "1", "test", frozenset({"read", "retain"}))
LICENSE = dict(name="test", url="https://example.org/terms", attribution="demo", changes="test")


class Permissions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db"
        self.rows = [dict(x, license=LICENSE, version="1") for x in demo()]

    def test_refuse_before_access(self):
        read = Mock()
        with patch.dict(os.environ, RADAR_OFFLINE="1"):
            for grant in (replace(GRANT, actions=frozenset()),
                          replace(GRANT, actions=frozenset({"read"})),
                          replace(GRANT, expires=date(2020, 1, 1)),
                          replace(GRANT, version="2"), replace(GRANT, online=True)):
                with self.assertRaises(Invalid):
                    ingest(self.path, grant, "1", read)
            read.assert_not_called()
            self.assertFalse(self.path.exists())
            with self.assertRaises(Invalid):
                GRANT.check("1", distribute=True)
            self.assertFalse(self.path.exists())

    def test_interrupt_and_retry(self):
        def broken():
            yield self.rows[0]
            raise Unavailable("interrupted")
        with self.assertRaises(Unavailable):
            ingest(self.path, GRANT, "1", broken)
        for failure in (dict(license={}), dict(version="other"), dict(cookie_days=-1)):
            with self.assertRaises(Invalid):
                ingest(self.path, GRANT, "1", lambda: [*self.rows, dict(self.rows[0], **failure)])
        self.assertFalse(self.path.exists())
        self.assertEqual(ingest(self.path, GRANT, "1", lambda: self.rows)["inserted"], 5)
        self.assertEqual(ingest(self.path, GRANT, "1", lambda: self.rows)["duplicates"], 5)
        with patch.dict(os.environ, RADAR_OFFLINE="1"):
            self.assertEqual(len(history(self.path, latest=True)), 5)
