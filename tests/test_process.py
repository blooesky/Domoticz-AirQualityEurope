"""Actual POSIX process lifecycle tests, no network required."""
import pathlib
import tempfile
import time
import unittest
from unittest.mock import patch
from test_plugin import p

class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.exe = pathlib.Path(self.tmp.name) / "fake-curl"
    def start(self, body):
        self.exe.write_text("#!/bin/sh\n" + body + "\n")
        self.exe.chmod(0o700)
        with patch.object(p, "CURL", str(self.exe)):
            job = p.HttpJob("https://example.invalid/")
        self.addCleanup(job.close)
        return job
    def collect(self, job):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = job.poll()
            if result is not None:
                return result
            time.sleep(.01)
        self.fail("child did not finish")
    def test_real_success(self):
        job = self.start("printf '{}'")
        self.assertEqual(self.collect(job), b"{}")
        self.assertIsNone(job.pid)
    def test_real_failure(self):
        job = self.start("exit 22")
        with self.assertRaisesRegex(RuntimeError, "22"):
            self.collect(job)
    def test_real_pending_and_cancel(self):
        job = self.start("exec sleep 25")
        start = time.monotonic()
        self.assertIsNone(job.poll())
        job.close()
        self.assertLess(time.monotonic() - start, 1)
        self.assertIsNone(job.pid)
        self.assertTrue(job.output.closed)
    def test_real_size_limit(self):
        job = self.start("head -c 1048577 /dev/zero")
        with self.assertRaisesRegex(ValueError, "too large"):
            self.collect(job)
