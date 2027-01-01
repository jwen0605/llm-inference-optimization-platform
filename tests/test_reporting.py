import json
import tempfile
import unittest
from pathlib import Path

from lab import compare, evidence, bench


class Evidence(unittest.TestCase):
    def sample(self, hit, total=110):
        return evidence.parse(
            f'lmcache_mp_lookup_hit_l2_total{{model="q"}} {hit}\n'
            f'lmcache_mp_lookup_requested_total{{model="q"}} {total}\n'
            'lmcache_mp_lookup_hit_l1_total{model="q"} 10\n'
            'vllm:prefix_cache_hits_total 500\n')

    def test_hit(self):
        data = evidence.delta(self.sample(0, 10), self.sample(75))
        self.assertEqual(data["l2_token_rate"], .75)
        self.assertEqual(data["unserved_tokens"], 25)
        self.assertEqual(data["status"], "observed")

    def test_zero(self):
        self.assertEqual(evidence.delta(self.sample(0, 10), self.sample(0))["status"], "no hits")

    def test_no_data_and_reset(self):
        for before in [{}, self.sample(99), self.sample(1)]:
            self.assertEqual(evidence.delta(before, self.sample(1))["status"], "unknown")

    def test_profiles(self):
        for kind in ("hr", "tech", "mixed", "chat"):
            a, b, c = [bench.workload(i, 32, 5, 42, kind).split("Ticket")[0]
                       for i in (0, 32, 1)]
            self.assertEqual(a, b)
            self.assertNotEqual(a.splitlines()[1:], c.splitlines()[1:])


class Comparisons(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, label, filename):
        path = self.root / filename
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict(workload="w", config=dict(label=label, groups=3, requests=4),
             summary=dict(errors={}, completed=4, requests_s=6, output_tok_s=30,
                          p95_ttft_ms=200, p95_tpot_ms=10))))

    def test_two_backends(self):
        self.put("gpu-read", "gpu-read.json")
        for backend in ("shared", "elasticache"):
            name = backend + "-read.json"
            self.put(backend + "-read", name)
            runs = compare.reports(self.root)
            self.assertEqual(list(runs), ["gpu", backend])
            self.assertIn("unknown", list(compare.evidence_table(runs))[-1])
            (self.root / name).unlink()

    def test_control(self):
        for label in ("gpu", "shared"):
            self.put(label + "-control", label + "-control.json")
        self.assertEqual(len(compare.reports(self.root, "control")), 2)

    def test_no_candidate(self):
        self.put("gpu-read", "gpu-read.json")
        with self.assertRaises(ValueError):
            compare.reports(self.root)

    def test_router(self):
        for mode in ("round-robin", "kv"):
            self.put(mode + "-2", f"dynamo-2-{mode}-3-one/run.json")
        data = compare.rows(compare.routing(self.root, 3))
        self.assertTrue(list(compare.table(data, 2))[-1].endswith("3.00 |"))
        self.put("kv-2", "dynamo-2-kv-3-two/run.json")
        with self.assertRaises(ValueError):
            compare.routing(self.root, 3)
