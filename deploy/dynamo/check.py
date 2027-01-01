"""Require worker metrics, model registration and actual generated text."""
import json
import os
import sys
import time
import urllib.request
import urllib.error


def get(path, data=None, timeout=5):
    req = urllib.request.Request("http://127.0.0.1:" + path,
        data=json.dumps(data).encode() if data else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read().decode()


def probe(model, count):
    models = json.loads(get("8000/v1/models"))["data"]
    if model not in [item["id"] for item in models]:
        raise ValueError(f"Waiting for {model} to register")
    for i in range(count):
        if not get(f"{8081+i}/metrics").strip():
            raise ValueError(f"Worker {i} has no metrics")
    prompt = ("The fictional handbook grants 15 vacation days each year. "
              "How many vacation days are available? Answer in one sentence.")
    payload = dict(model=model, messages=[dict(role="user", content=prompt)],
                   max_tokens=64, temperature=0)
    answer = json.loads(get("8000/v1/chat/completions", payload, 90))["choices"][0]["message"]["content"]
    if not answer or not answer.strip():
        raise ValueError("Model returned no text")
    return answer


if __name__ == "__main__":
    until = time.monotonic() + int(os.getenv("STARTUP_SECONDS", "900"))
    while True:
        try:
            print("Model response:", probe(os.environ["MODEL"], int(os.environ["WORKERS"])))
            break
        except (OSError, ValueError, KeyError, IndexError) as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 401, 403, 422):
                sys.exit(f"Request rejected: {exc}")
            if time.monotonic() >= until:
                sys.exit(f"Startup timed out: {exc}")
            print("Waiting:", exc, flush=True)
            time.sleep(5)
