"""Compare the same cold-reader workload across three cache configurations."""
import json
import sys
from pathlib import Path


def compare(folder):
    reference = None
    rows = []
    for mode in ("gpu", "shared", "elasticache"):
        report = json.loads((Path(folder) / f"{mode}-read.json").read_text())
        cfg = report["config"].copy()
        if cfg.pop("label") != mode + "-read":
            raise ValueError("Unexpected run label")
        identity = (report["workload"], cfg)
        if reference is not None and identity != reference:
            raise ValueError("Workload mismatch")
        reference = identity
        s = report["summary"]
        if s["errors"] or s["completed"] != cfg["requests"]:
            raise ValueError("Incomplete run: " + mode)
        rows.append((mode, s["p95_ttft_ms"], s["p95_tpot_ms"], s["output_tok_s"]))
    return rows


def improvement(base, value, lower=True):
    if base is None or base <= 0 or value is None:
        return "n/a"
    delta = (value - base) / base
    return f"{-delta if lower else delta:+.2%}" if delta else "0.00%"


def table(rows):
    yield "| Cache | P95 TTFT ms | TTFT reduction | P95 TPOT ms | TPOT reduction | Output tok/s | Throughput change |"
    yield "|---|---:|---:|---:|---:|---:|---:|"
    for mode, *values in rows:
        cells = [mode]
        for i, value in enumerate(values, 1):
            cells.append("n/a" if value is None else f"{value:.2f}")
            cells.append("baseline" if mode == "gpu" else
                         improvement(rows[0][i], value, lower=i != 3))
        yield "| " + " | ".join(cells) + " |"


if __name__ == "__main__":
    for line in table(compare(sys.argv[1] if len(sys.argv) > 1 else "results")):
        print(line)
