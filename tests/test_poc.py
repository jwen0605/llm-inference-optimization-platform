import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy.lmcache import server
from lab import bench, compare


class CacheTrial(unittest.TestCase):
    def test_reader_prefixes(self):
        for ticket in range(32):
            a = bench.workload(ticket, 32, 64, 42)
            b = bench.workload(ticket + 32, 32, 64, 42)
            self.assertEqual(a.partition("Ticket")[0], b.partition("Ticket")[0])
            self.assertNotEqual(a.split(": ")[-1], b.split(": ")[-1])
            self.assertNotEqual(b[:40], bench.workload(ticket + 32, 32, 64, 43)[:40])

    def test_shared_config(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                os.environ, CACHE_DIR=folder, LMCACHE_API_KEY_FILE="test"):
            adapter = json.loads(server.arguments("shared")[-1])
            self.assertEqual(adapter["type"], "fs")
            self.assertEqual(adapter["base_path"], folder)

    def test_compare(self):
        with tempfile.TemporaryDirectory() as folder:
            for mode in ("gpu", "shared", "elasticache"):
                label = mode + "-read"
                path = Path(folder) / (label + ".json")
                report = dict(workload="test", config=dict(requests=32, label=label),
                              summary=dict(completed=32, errors={}, p95_ttft_ms=1,
                                           p95_tpot_ms=None, output_tok_s=None))
                path.write_text(json.dumps(report))
            self.assertEqual(len(compare.reports(folder)), 3)
            report["config"]["requests"] = 16
            path.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "mismatch"):
                compare.reports(folder)

    def test_relative_changes(self):
        rows = [("gpu", 200, 20, 50, 5), ("shared", 150, 22, 60, 6)]
        line = list(compare.table(rows))[-1]
        self.assertIn("+25.00%", line)
        self.assertIn("-10.00%", line)
        self.assertIn("+20.00%", line)

    def test_missing_change(self):
        for base, value in [(0, 1), (None, 1), (1, None)]:
            self.assertEqual(compare.improvement(base, value), "n/a")
