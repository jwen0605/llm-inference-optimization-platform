"""Compare matching reader or Dynamo runs without mixing experiments."""
import argparse
import json
from pathlib import Path


def reports(folder, phase="read"):
    root = Path(folder)
    reference = None
    runs = {}
    for mode in ("gpu", "shared", "elasticache"):
        label = f"{mode}-{phase}"
        path = root / (label + ".json")
        if not path.exists() and mode != "gpu":
            continue
        report = json.loads(path.read_text())
        cfg = report["config"].copy()
        if cfg.pop("label") != label:
            raise ValueError("Unexpected run label")
        identity = (report["workload"], cfg)
        if reference is not None and identity != reference:
            raise ValueError("Workload mismatch")
        reference = identity
        s = report["summary"]
        if s["errors"] or s["completed"] != cfg["requests"]:
            raise ValueError("Incomplete run: " + mode)
        runs[mode] = report
    if len(runs) < 2:
        raise ValueError("Add a matching shared or elasticache run to the GPU baseline")
    return runs


def routing(folder, groups):
    runs = {}
    reference = None
    for mode in ("round-robin", "kv"):
        files = list(Path(folder).glob(f"dynamo-2-{mode}-{groups}-*/run.json"))
        if len(files) != 1:
            raise ValueError(f"Need exactly one two-worker {mode} run for groups={groups}. Use a fresh RESULTS directory.")
        r = json.loads(files[0].read_text())
        cfg = r["config"].copy()
        if cfg.pop("label") != mode + "-2" or cfg["groups"] != groups:
            raise ValueError("Unexpected routing configuration")
        if r["summary"]["errors"] or r["summary"]["completed"] != cfg["requests"]:
            raise ValueError("Incomplete routing run")
        identity = r["workload"], cfg
        if reference and reference != identity:
            raise ValueError("Workload mismatch")
        reference = identity
        runs[mode] = r
    return runs


def rows(runs):
    return [(name, s["p95_ttft_ms"], s["p95_tpot_ms"], s["output_tok_s"], s["requests_s"])
            for name, r in runs.items() for s in [r["summary"]]]


def improvement(base, value, lower=True):
    if base is None or base <= 0 or value is None:
        return "n/a"
    delta = (value - base) / base
    return f"{-delta if lower else delta:+.2%}" if delta else "0.00%"


def table(data, workers=1):
    yield "| Mode | P95 TTFT ms | Reduction | P95 TPOT ms | Reduction | Output tok/s | Change | Req/s | Change | Req/s per active GPU |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
    for n, (mode, *values) in enumerate(data):
        cells = [mode]
        for i, value in enumerate(values, 1):
            cells.append("n/a" if value is None else f"{value:.2f}")
            cells.append("baseline" if not n else improvement(data[0][i], value, lower=i <= 2))
        cells.append(f"{values[3]/workers:.2f}")
        yield "| " + " | ".join(cells) + " |"


def evidence_table(runs):
    yield "| Mode | L2 evidence | L2 token coverage | Hit tokens | Unserved tokens | NIC RX MiB | Est. USD / 1M output tokens |"
    yield "|---|---|---:|---:|---:|---:|---:|"
    for name, r in runs.items():
        e = r.get("l2", {})
        status = "off" if name == "gpu" else e.get("status", "unknown")
        share = f"{e['l2_token_rate']:.1%}" if "l2_token_rate" in e else "n/a"
        cost = r["summary"].get("usd_per_million")
        rx = r["summary"].get("interface_rx_mib")
        traffic = f"{rx:.2f}" if rx is not None else "n/a"
        price = f"{cost:.2f}" if cost is not None else "n/a"
        yield f"| {name} | {status} | {share} | {e.get('hit_tokens','n/a')} | {e.get('unserved_tokens','n/a')} | {traffic} | {price} |"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", default="results")
    parser.add_argument("--groups", type=int)
    parser.add_argument("--phase", choices=["read", "control"], default="read")
    args = parser.parse_args()
    try:
        is_router = args.groups is not None
        runs = routing(args.folder, args.groups) if is_router else reports(args.folder, args.phase)
        print(*table(rows(runs), 2 if is_router else 1), sep="\n")
        if not is_router:
            print()
            print(*evidence_table(runs), sep="\n")
    except (OSError, KeyError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
