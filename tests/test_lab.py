import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy.lmcache import server
from lab import bench
from deploy.dynamo import check, serve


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
        self.assertIsNone(bench.summarize([r], 1)["output_tok_s"])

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

    def test_target(self):
        for u in ["http://example.org", "http://user@localhost", "http://localhost?secret",
                  "http://127.0.0.1/v1/chat", "https://localhost:bad"]:
            with self.assertRaises(ValueError):
                bench.endpoint(u)

class Dynamo(unittest.TestCase):
    def test_kv_workers(self):
        front, a, b = serve.commands(2, "kv", "example")
        self.assertIn("dynamo.frontend", front[0])
        self.assertEqual(front[0][front[0].index("--router-min-initial-workers")+1], "2")
        for i, (cmd, env) in enumerate([a, b]):
            self.assertIn("dynamo.vllm", cmd)
            self.assertEqual(env["CUDA_VISIBLE_DEVICES"], str(i))
            self.assertEqual(env["DYN_SYSTEM_PORT"], str(8081+i))
            events = json.loads(cmd[cmd.index("--kv-events-config")+1])
            self.assertTrue(events["enable_kv_cache_events"])
            self.assertEqual(events["endpoint"], f"tcp://*:{20080+i}")

    def test_single_and_control(self):
        front, worker = serve.commands(1, "round-robin", "example")
        self.assertIn("round-robin", front[0])
        self.assertEqual(worker, serve.commands(1, "kv", "example")[1])
        for n, mode in [(0, "kv"), (3, "kv"), (1, "fake")]:
            with self.assertRaises(ValueError):
                serve.commands(n, mode, "example")

    def test_probe_requires_text(self):
        for answer in ["", "15 days"]:
            replies = [json.dumps({"data": [{"id": "model"}]}), "metric 1", "metric 1",
                       json.dumps({"choices": [{"message": {"content": answer}}]})]
            with patch.object(check, "get", side_effect=replies) as call:
                if answer:
                    self.assertEqual(check.probe("model", 2), answer)
                else:
                    with self.assertRaises(ValueError):
                        check.probe("model", 2)
                self.assertEqual(call.call_count, 4)

    def test_missing_worker(self):
        with patch.object(check, "get", side_effect=['{"data":[{"id":"model"}]}', "metric 1", ""]):
            with self.assertRaisesRegex(ValueError, "Worker 1"):
                check.probe("model", 2)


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
