"""Run the real client against an ephemeral, synthetic SSE server."""
import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import mkdtemp

from . import bench, compare


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        if self.headers.get("Authorization") != "Bearer fixture":
            return self.send_error(401)
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        count = min(6, payload["max_tokens"])
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def send(obj):
            self.wfile.write(("data: " + json.dumps(obj) + "\n\n").encode())

        send({"choices": [{"delta": {"role": "assistant"}}]})
        time.sleep(0.008)
        for _ in range(count):
            send({"choices": [{"delta": {"content": " test"}}]})
            time.sleep(0.003)
        send({"choices": [], "usage": {"prompt_tokens": 999, "completion_tokens": count}})
        self.wfile.write(b"data: [DONE]\n\n")


@contextmanager
def fixture():
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def main():
    Path("results").mkdir(exist_ok=True)
    output = Path(mkdtemp(prefix="demo-", dir="results"))
    reports = []
    with fixture() as url:
        for c in (1, 4, 8):
            a = bench.options(["--url", url, "--label", f"mock-c{c}", "--requests", "16",
                               "--concurrency", str(c), "--warmup", "1"])
            r = bench.run(a, "fixture", "synthetic")
            if r["summary"]["completed"] != 16:
                raise RuntimeError(r["summary"]["errors"])
            (output / f"c{c}.json").write_text(json.dumps(r, indent=2))
            reports.append(r)
    report = output / "report.html"
    report.write_text(compare.render(reports), encoding="utf-8")
    print("SYNTHETIC | 48/48 streaming requests completed. No GPU used.")
    print("Open", report.resolve())


if __name__ == "__main__":
    main()
