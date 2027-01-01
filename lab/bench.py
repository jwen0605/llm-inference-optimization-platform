"""Small, closed-loop streaming benchmark for local OpenAI-compatible endpoints."""
import argparse
import http.client
import json
import math
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


def percentile(values, p):
    """Nearest rank, including the slowest observation for small samples."""
    values = sorted(values)
    return values[math.ceil(p * len(values) / 100) - 1] if values else None


WORKLOAD = "employee-handbook-v1"
QUESTIONS = (
    "How many vacation days do I get?",
    "How do I request sick leave?",
    "What is the parental leave policy?",
)


def workload(index, groups, lines, seed):
    """Give related questions an identical fictional handbook prefix."""
    group = index % groups if groups else index
    policy = f"Handbook {seed}/{group}. Fictional employee benefits.\n" + "".join(
        f"Team {i}: 15 vacation days a year, sick leave via the HR portal, "
        "and 12 weeks of parental leave.\n"
        for i in range(lines)
    )
    return policy + f"Ticket {index}. For team {index % lines}: {QUESTIONS[index % len(QUESTIONS)]}"


def parse_sse(stream, start, clock=time.perf_counter):
    first = last = None
    usage = {}
    for raw in stream:
        if not raw.startswith(b"data:"):
            continue
        data = raw[5:].strip()
        if data == b"[DONE]":
            break
        obj = json.loads(data)
        if obj.get("error"):
            raise ValueError("server event")
        if obj.get("usage"):
            usage = obj["usage"]
        choices = obj.get("choices")
        if choices and choices[0].get("delta", {}).get("content"):
            last = clock()
            if first is None:
                first = last
    else:
        raise ValueError("truncated stream")
    if first is None:
        raise ValueError("missing content")
    tokens = usage.get("completion_tokens")
    prompt = usage.get("prompt_tokens")
    if type(tokens) is not int or tokens <= 0:
        tokens = None
    if type(prompt) is not int or prompt <= 0:
        prompt = None
    return dict(ttft_ms=(first-start)*1000, e2e_ms=(clock()-start)*1000,
                tpot_ms=(last-first)*1000/(tokens-1) if tokens and tokens > 1 and last > first else None,
                output_tokens=tokens, input_tokens=prompt)


def endpoint(url):
    target = urlsplit(url)
    if (target.scheme not in ("http", "https") or not target.hostname or
            target.netloc not in (target.hostname, f"{target.hostname}:{target.port}")
            or target.query or target.fragment or target.path.rstrip("/") not in ("", "/v1")):
        raise ValueError("use a server URL without credentials, query or custom path")
    if target.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("use a local port or SSH tunnel to 127.0.0.1")
    if target.port == 0:
        raise ValueError("invalid port")
    return target


def measure(args, index, key):
    target = endpoint(args.url)
    client = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
    conn = client(target.hostname, target.port, timeout=args.timeout)
    body = json.dumps(dict(model=args.model, temperature=0, stream=True,
                           stream_options={"include_usage": True}, max_tokens=args.max_tokens,
                           messages=[dict(role="user", content=workload(
                               index, args.groups, args.lines, args.seed))]))
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    try:
        start = time.perf_counter()
        conn.request("POST", "/v1/chat/completions", body, headers)
        with conn.getresponse() as resp:
            if resp.status != 200:
                return {"index": index, "error": f"HTTP {resp.status}"}
            return {"index": index, **parse_sse(resp, start)}
    except (OSError, http.client.HTTPException, ValueError, KeyError, AttributeError, TypeError) as exc:
        return {"index": index, "error": type(exc).__name__}
    finally:
        conn.close()


def summarize(rows, duration, slo, hourly):
    ok = [r for r in rows if "error" not in r]
    tokens = [r["output_tokens"] for r in ok]
    total = sum(tokens) if tokens and None not in tokens else None
    on_time = sum(r["ttft_ms"] <= slo for r in ok)
    info = dict(requests=len(rows), completed=len(ok), seconds=duration,
                errors=dict(Counter(r["error"] for r in rows if "error" in r)),
                requests_s=len(ok)/duration,
                on_time=on_time, goodput_s=on_time/duration,
                usd_per_on_time_request=hourly*duration/3600/on_time if on_time and hourly else None,
                output_tokens=total, output_tok_s=total/duration if total else None,
                usd_per_million_output=hourly*duration/3600*1e6/total if total and hourly else None)
    for metric in ("ttft_ms", "e2e_ms", "tpot_ms", "input_tokens", "output_tokens"):
        samples = [r[metric] for r in ok if r[metric] is not None]
        info[metric + "_samples"] = len(samples)
        for p in (50, 95, 99):
            info[f"p{p}_{metric}"] = percentile(samples, p)
    return info


def run(args, key, source="endpoint"):
    for i in range(-args.warmup, 0):
        result = measure(args, i, key)
        if "error" in result:
            raise RuntimeError("warm-up failed with " + result["error"])
    started = datetime.now(timezone.utc).isoformat()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        start = time.perf_counter()
        rows = list(pool.map(lambda i: measure(args, i, key), range(args.requests)))
        duration = time.perf_counter() - start
    return {"schema": 2, "workload": WORKLOAD, "source": source, "started": started,
            "config": {k: v for k, v in vars(args).items() if k not in ("url", "out", "key_env")},
            "summary": summarize(rows, duration, args.slo_ms, args.hourly_usd), "samples": rows}


def options(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--key-env", default="VLLM_API_KEY", help="Name of an environment variable to read, never a key value")
    p.add_argument("--model", default="qwen-3b")
    p.add_argument("--label", default="baseline")
    p.add_argument("--out", type=Path, default=Path("results/baseline.json"))
    p.add_argument("--hourly-usd", type=float, help="Total hourly cost of this configuration")
    p.add_argument("--slo-ms", type=float, default=1000, help="TTFT target")
    p.add_argument("--timeout", type=float, default=90, help="Socket timeout in seconds")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--groups", type=int, default=4, help="Number of prefixes, 0 for unique")
    p.add_argument("--lines", type=int, default=64, help="Policy rows per prompt")
    p.add_argument("--max-tokens", type=int, default=64)
    p.add_argument("--warmup", type=int, default=4)
    p.add_argument("--requests", type=int, default=32)
    p.add_argument("--concurrency", type=int, default=4)
    a = p.parse_args(argv)
    try:
        endpoint(a.url)
    except ValueError as e:
        p.error(str(e))
    if not 1 <= a.concurrency <= min(a.requests, 128) or min(a.groups, a.warmup) < 0:
        p.error("require 1 <= concurrency <= min(requests, 128), groups and warmup >= 0")
    for n in (a.max_tokens, a.lines, a.timeout, a.slo_ms, a.hourly_usd):
        if n is not None and (n <= 0 or not math.isfinite(n)):
            p.error("lengths, deadlines and price must be positive finite numbers")
    return a


def save(report, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    print(path, json.dumps(report["summary"], indent=2))


def main():
    args = options()
    if args.out.exists():
        raise SystemExit("Choose a new --out file to preserve the previous experiment.")
    key = os.getenv(args.key_env)
    try:
        result = run(args, key)
    except RuntimeError as e:
        raise SystemExit(str(e)) from None
    save(result, args.out)
    return int(bool(result["summary"]["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
