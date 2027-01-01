"""Supervise a real Dynamo frontend and isolated vLLM workers on one host."""
import json
import os
import signal
import subprocess
import sys
import time


def commands(count, mode, model):
    if count not in (1, 2) or mode not in ("kv", "round-robin") or not model:
        raise ValueError("Select one or two workers, kv or round-robin, and a model")
    common = ["--discovery-backend", "file"]
    front = [sys.executable, "-m", "dynamo.frontend", *common,
             "--http-host", "0.0.0.0", "--http-port", "8000", "--router-mode", mode]
    if mode == "kv":
        front.extend(["--router-min-initial-workers", str(count)])
    result = [(front, {})]
    for i in range(count):
        events = {"publisher": "zmq", "topic": "kv-events",
                  "endpoint": f"tcp://*:{20080+i}", "enable_kv_cache_events": True}
        worker = [sys.executable, "-m", "dynamo.vllm", *common, "--model", model,
                  "--max-model-len", "4096", "--dtype", "half", "--enforce-eager",
                  "--gpu-memory-utilization", "0.80", "--enable-prefix-caching",
                  "--kv-events-config", json.dumps(events)]
        result.append((worker, {"CUDA_VISIBLE_DEVICES": str(i), "DYN_SYSTEM_PORT": str(8081+i)}))
    return result


def main():
    import torch
    count = int(os.environ["WORKERS"])
    services = commands(count, os.environ["ROUTER_MODE"], os.environ["MODEL"])
    if torch.cuda.device_count() < count:
        raise SystemExit(f"Need {count} visible CUDA devices. Check the NVIDIA container runtime.")
    children = []

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    try:
        for cmd, env in services:
            print("Starting", cmd[2], env, flush=True)
            children.append(subprocess.Popen(cmd, env={**os.environ, **env}, start_new_session=True))
        while all(child.poll() is None for child in children):
            time.sleep(1)
        raise SystemExit("A Dynamo service exited. Inspect the preceding logs.")
    finally:
        for child in children:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 40
        for child in children:
            try:
                child.wait(timeout=max(0, deadline-time.monotonic()))
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()


if __name__ == "__main__":
    main()
