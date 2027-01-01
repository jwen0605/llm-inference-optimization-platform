"""Generate a standalone experiment report without including prompts or endpoints."""
import argparse
import html
import json
from pathlib import Path


def render(reports):
    if len({r["source"] for r in reports}) != 1:
        raise ValueError("Keep synthetic runs separate from endpoint measurements")
    if len({r.get("workload", "legacy") for r in reports}) != 1:
        raise ValueError("Choose reports from the same workload version")
    keys = ("model", "groups", "lines", "seed", "max_tokens", "requests", "warmup", "slo_ms")
    if len({tuple(r["config"][k] for k in keys) for r in reports}) != 1:
        raise ValueError("Incompatible workloads or SLOs. Compare like with like.")
    cfg = reports[0]["config"]
    title = "Synthetic loopback demo" if reports[0]["source"] == "synthetic" else "Endpoint measurements"
    def esc(s):
        return html.escape(str(s))

    def number(n):
        return f"{n:,.2f}" if n is not None else "—"

    rows = []
    for r in reports:
        s, c = r["summary"], r["config"]
        measures = ["p95_ttft_ms", "p95_e2e_ms", "p50_tpot_ms", "output_tok_s",
                    "goodput_s", "usd_per_million_output"]
        cells = "".join(f"<td>{number(s[m])}</td>" for m in measures)
        if reports[0]["source"] != "synthetic":
            cost = s.get("usd_per_on_time_request")
            cells += "<td>—</td>" if cost is None else f"<td>{cost:.4g}</td>"
        state = "fail" if s["errors"] else "ok"
        rows.append(f"<tr><th>{esc(c['label'])}</th><td>{c['concurrency']}</td>"
                    f"<td class='{state}'>{s['completed']}/{s['requests']}</td>{cells}</tr>")
    cost_header = "" if reports[0]["source"] == "synthetic" else "<th>USD per<br>on-time reply</th>"
    description = " · ".join(f"{k.replace('_',' ')} {esc(cfg[k])}" for k in keys)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
body{{margin:6vw auto;padding:0 4vw;max-width:1150px;color:#142d41;background:#f4f7fa;
font:16px/1.6 system-ui,sans-serif}}h1{{font-size:clamp(30px,5vw,54px);letter-spacing:-.045em;
line-height:1.12;margin:16px 0}}header{{font:bold 13px monospace;letter-spacing:.12em;color:#087662}}
div{{overflow:auto;margin:30px 0}}table{{background:white;border-collapse:collapse;width:100%;
font-variant-numeric:tabular-nums}}td,th{{text-align:right;border-bottom:1px solid #dbe4ea;
padding:16px 12px;white-space:nowrap}}th:first-child{{text-align:left}}thead{{background:#142d41;
color:white;font-size:13px}}.ok{{color:#087662}}.fail{{color:#a42a15;background:#ffe6dc}}
p{{color:#486070;max-width:80ch}}small{{font-size:12px;font-weight:400}}</style>
<header>INFERENCE LAB</header><h1>{title}</h1><p>{esc(reports[0].get("workload", "legacy"))} · {description}</p>
<div><table><thead><tr><th>Run</th><th>Clients</th><th>Success</th><th>P95 TTFT<br>ms</th>
<th>P95 E2E<br>ms</th><th>P50 TPOT<br>ms</th><th>Output<br>tok/s</th><th>Goodput<br>req/s</th>
<th>USD / 1M<br>output tokens</th>{cost_header}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<h3>Read the success count first</h3><p>Latency excludes failed requests. Goodput counts successful
requests meeting the first-token target per wall second. Cost per on-time reply divides the batch cost by that successful count. Compare at equal concurrency to isolate
a change. A dash means unavailable. Small samples give unstable tail estimates.</p>
<p>{"This fixture emits canned text and synthetic token counts. No model or GPU ran." if title.startswith("Synthetic") else "Client timings include transport. Inspect JSON for usage coverage and failure categories."}</p></html>"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--out", type=Path, default=Path("results/report.html"))
    a = p.parse_args()
    try:
        report = render([json.loads(path.read_text()) for path in a.files])
    except (KeyError, ValueError) as exc:
        p.error(str(exc))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.out.suffix != ".html" or a.out.exists():
        p.error("Choose a new .html file for the report")
    with a.out.open("x", encoding="utf8") as f:
        f.write(report)
    print(a.out)


if __name__ == "__main__":
    main()
