"""Compare two fleets at equivalent throughput and latency. All costs are USD."""
import argparse
import math
import sys


def calculate(before, after, gpu, cache, network, ops, setup):
    if min(before, after, gpu) <= 0 or not all(
            math.isfinite(x) and x >= 0 for x in (gpu, cache, network, ops, setup)):
        raise ValueError("Use positive GPU counts and price, and finite nonnegative costs")
    base = before * gpu
    extra = cache + network + ops
    target = after * gpu + extra
    net = base - target
    investment = setup + 12 * extra
    return {
        "Baseline / month": base,
        "Proposed / month": target,
        "Savings / month": net,
        "Recurring annual savings": 12 * net,
        "Year-one savings after setup": 12 * net - setup,
        "Break-even cache budget / month": (before - after) * gpu - network - ops,
        "Year-one ROI (%)": 100 * (12 * net - setup) / investment if investment else None,
        "Payback (months)": setup / net if net > 0 else None,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--sensitivity"]:
        print("Illustrative | Gain per GPU | GPUs needed | Monthly savings (USD)")
        for gain in (0, 10, 20, 30):
            count = math.ceil(10000 / (100 + gain))
            savings = calculate(100, count, 2000, 12000, 3000, 0, 0)["Savings / month"]
            print(f"{gain:>3}% | {count:>3} | {savings:,.0f}")
        sys.exit()
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument("--" + key, type=int, required=True, help="GPU count")
    for key in ("gpu", "cache", "network", "ops", "setup"):
        parser.add_argument("--" + key, type=float, default=0, required=key == "gpu",
                            help={"gpu": "Monthly cost per GPU", "setup": "One-time setup cost"}
                            .get(key, "Additional monthly fleet cost"))
    try:
        result = calculate(**vars(parser.parse_args()))
    except ValueError as exc:
        parser.error(str(exc))
    print("Scenario estimate | assumes equal service levels | USD")
    for key, value in result.items():
        print(key, "n/a" if value is None else f"{value:,.2f}")
