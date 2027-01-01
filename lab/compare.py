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


if __name__ == "__main__":
    print("Cache | P95 TTFT ms | P95 TPOT ms | Output tokens/s")
    for row in compare(sys.argv[1] if len(sys.argv) > 1 else "results"):
        print(" | ".join("n/a" if x is None else str(round(x, 2))
                         if isinstance(x, float) else x for x in row))
