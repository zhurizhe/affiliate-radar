"""CLI boundary checks beyond the frozen synchronization suite."""
import os
import subprocess
from unittest.mock import patch

from tests import sync_v04_fixtures as f
from tests.sync_v04_support import SyncCase, manifest


class SyncCli(SyncCase):
    def test_module_rejects_repeated_options_before_startup(self):
        for flags in (("--status", "--status"), ("--source=klibon", "--source", "klibon")):
            with self.subTest(flags=flags):
                s = self.scenario()
                out, err, _ = s.call("sync", *flags, entry="module", code=2, expected_calls=[])
                self.assertEqual(out, "")
                self.assertIn("invalid arguments", err)
                self.assertEqual(manifest(s.work), {})

    def test_module_closed_stdout_exits_three_and_preserves_commit(self):
        s = self.scenario()
        popen = subprocess.Popen

        def without_reader(*args, **kwargs):
            read_fd, write_fd = os.pipe()
            os.close(read_fd)
            with os.fdopen(write_fd, "wb") as closed_pipe:
                return popen(*args, **dict(kwargs, stdout=closed_pipe))

        with patch.object(subprocess, "Popen", without_reader):
            code, _, err, trace = s.finish(s.start("sync", entry="module", wire=[f.k(f.K_A), f.o(f.O_A, f.O_U)]))
        self.assertEqual((code, err), (3, "sync: storage or output failure\n"))
        s.requests(trace, [f.K_URL, f.O_URL])
        self.assertEqual(s.counts(), (2, 3, 3))
        self.assertEqual(s.status()["outcome"], "SUCCESS")

    def test_installed_script_dispatches_partial_sync_and_read_only_status(self):
        s = self.scenario()
        installed = self.install()
        sync = s.cli("sync", **installed, grant="synthetic", code=3, wire=[f.k(f.K_A), f.timeout(f.O_URL)])
        self.assertEqual(sync["outcome"], "PARTIAL")
        self.assertEqual(s.counts(), (1, 1, 1))
        before = manifest(s.work)
        status = s.cli("sync", "--status", **installed, offline=True, grant="synthetic")
        self.assertEqual(status, dict(sync, mode="status"))
        self.assertEqual(manifest(s.work), before)
