import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy.lmcache import server
from lab import bench, compare, routing
from lab.demo import fixture


class Streaming(unittest.TestCase):
    def test_stream_and_time_boundaries(self):
        events = [
            {"choices": [{"delta": {"role": "assistant", "content": ""}}]},
            {"choices": [{"delta": {"content": "abc"}}]},
            {"choices": [{"delta": {"content": "d"}}]},
            {"usage": {"completion_tokens": 4, "prompt_tokens": 31}},
        ]
        lines = [b": ping"] + [b"data: " + json.dumps(o).encode() for o in events] + [b"data: [DONE]"]
        r = bench.parse_sse(lines, 0, iter([1, 4, 5]).__next__)
        self.assertEqual((r["ttft_ms"], r["tpot_ms"], r["e2e_ms"]), (1000, 1000, 5000))

    def test_truncated_and_empty(self):
        for lines in ([b'data: {"choices":[]}'], [b"data: [DONE]"], [b'data: {"error":1}']):
            with self.assertRaises(ValueError):
                bench.parse_sse(lines, 0)

    def test_unknown_usage(self):
        lines = [b'data: {"choices":[{"delta":{"content":"hi"}}]}', b"data: [DONE]"]
        r = bench.parse_sse(lines, 0)
        self.assertIsNone(r["tpot_ms"])
        self.assertIsNone(bench.summarize([r], 1, 100, 12)["output_tok_s"])

    def test_failure_cost_and_slo(self):
        good = dict(ttft_ms=50, e2e_ms=120, tpot_ms=7, output_tokens=11, input_tokens=8)
        s = bench.summarize([good, dict(good, ttft_ms=300), {"error": "timeout"}], 2, 100, 3.6)
        self.assertEqual((s["requests_s"], s["goodput_s"], s["output_tok_s"]), (1, .5, 11))
        self.assertAlmostEqual(s["usd_per_million_output"], 1000/11)
        self.assertEqual(s["errors"], {"timeout": 1})

    def test_no_success(self):
        s = bench.summarize([{"error": "HTTP 401"}], 1, 1000, 1)
        self.assertIsNone(s["p95_ttft_ms"])
        self.assertIsNone(s["usd_per_million_output"])

    def test_rank(self):
        self.assertEqual(bench.percentile(range(1, 101), 95), 95)
        self.assertIsNone(bench.percentile([], 95))

    def test_prefix(self):
        def prefix(i, groups):
            return bench.workload(i, groups, 10, 42).split("Ticket")[0]
        self.assertEqual(prefix(0, 4), prefix(4, 4))
        self.assertNotEqual(prefix(0, 0), prefix(4, 0))

    def test_handbook_questions(self):
        prompts = [bench.workload(i, 1, 4, 42) for i in range(3)]
        self.assertEqual(len({p.split("Ticket")[0] for p in prompts}), 1)
        for prompt, question in zip(prompts, bench.QUESTIONS):
            self.assertTrue(prompt.endswith(question))

    def test_cost_excludes_late_and_failed_replies(self):
        row = dict(ttft_ms=20, tpot_ms=None, e2e_ms=24, input_tokens=8, output_tokens=1)
        rows = [row, dict(row, ttft_ms=22), {"error": "timeout"}]
        result = bench.summarize(rows, 2, 20, 3.6)
        self.assertEqual(result["on_time"], 1)
        self.assertAlmostEqual(result["usd_per_on_time_request"], 0.002)
        self.assertIsNone(bench.summarize(rows, 2, 10, 3.6)["usd_per_on_time_request"])

    def test_target(self):
        for u in ["http://example.org", "http://user@localhost", "http://localhost?secret",
                  "http://127.0.0.1/v1/chat", "https://localhost:bad"]:
            with self.assertRaises(ValueError):
                bench.endpoint(u)

    def test_unauthorized(self):
        with fixture() as url:
            a = bench.options(["--url", url])
            with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
                bench.run(a, "wrong")

    def test_real_http_and_report(self):
        with fixture() as url:
            a = bench.options(["--url", url, "--requests", "4", "--warmup", "1", "--label", "<test>"])
            r = bench.run(a, "fixture", "synthetic")
        self.assertEqual(r["summary"]["output_tokens"], 24)
        for forbidden in ("fixture", url, "Team 0"):
            self.assertNotIn(forbidden, json.dumps(r))
        self.assertIn("&lt;test&gt;", compare.render([r]))
        with self.assertRaisesRegex(ValueError, "workload version"):
            compare.render([r, dict(r, workload="legacy")])
        with self.assertRaises(ValueError):
            compare.render([r, dict(r, source="endpoint")])
        with self.assertRaises(ValueError):
            compare.render([r, dict(r, config=dict(r["config"], seed=5))])


class Routing(unittest.TestCase):
    def test_pending_fill_and_lru(self):
        w = routing.Worker(2)
        w.submit("a", 0)
        self.assertFalse(w.hit("a", 64))
        self.assertTrue(w.hit("a", 65))
        w.submit("b", 200)
        w.submit("a", 400)
        w.submit("c", 600)
        self.assertFalse(w.hit("b", 800))

    def test_hotspot(self):
        trace = [(0, 0)] + [(150+28*i, 0) for i in range(199)]
        cached = routing.replay(trace, "affinity")
        balanced = routing.replay(trace, "cost")
        self.assertGreater(cached["hits"], balanced["hits"])
        self.assertGreater(cached["p95_ttft"], balanced["p95_ttft"])

    def test_eviction(self):
        self.assertEqual(routing.replay([(i*150, 0) for i in range(10)], "cost", 0)["hits"], 0)


class Integration(unittest.TestCase):
    @patch.dict(os.environ, {"LMCACHE_API_KEY_FILE": "/tmp/test"}, clear=True)
    def test_off_by_default(self):
        self.assertNotIn("--l2-adapter", server.arguments("local"))
        with self.assertRaises(ValueError):
            server.arguments("elasticache")

    @patch.dict(os.environ, {"LMCACHE_API_KEY_FILE": "/tmp/test",
                            "CACHE_ENDPOINT": "demo.example.cache.amazonaws.com",
                            "CACHE_NAMESPACE": "tenant-model-1"}, clear=True)
    def test_adapter(self):
        c = json.loads(server.arguments("elasticache")[-1])
        self.assertTrue(c["tls_enable"] and c["cluster_mode"])
        self.assertNotIn("password", c)
        self.assertGreater(c["ttl_seconds"], 0)
        self.assertEqual(c["transport"], "blob-tcp")

    def test_connector_matches_server(self):
        c = json.loads(Path("deploy/lmcache/connector.json").read_text())
        with patch.dict(os.environ, {"LMCACHE_API_KEY_FILE": "example"}):
            args = server.arguments("local")
        self.assertEqual(str(c["kv_connector_extra_config"]["lmcache.mp.port"]),
                         args[args.index("--port")+1])
