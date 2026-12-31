"""Discrete-event teaching model. All costs are fictional, in milliseconds."""
import argparse
import random
from collections import OrderedDict
from dataclasses import dataclass, field
from .bench import percentile


@dataclass
class Worker:
    capacity: int
    free: float = 0
    cache: OrderedDict = field(default_factory=OrderedDict)

    def hit(self, key, now):
        # A fill is invisible until prefill finishes.
        return self.cache.get(key, float("inf")) <= now

    def submit(self, key, now):
        hit = self.hit(key, now)
        wait = max(0, self.free-now)
        first = wait + (5 if hit else 65)
        self.free = now + first + 40
        if key not in self.cache:
            self.cache[key] = now + first
        self.cache.move_to_end(key)
        if len(self.cache) > self.capacity:
            self.cache.popitem(last=False)
        return hit, wait, first


def replay(trace, policy, capacity=4):
    pool = [Worker(capacity), Worker(capacity)]
    rows = []
    for i, (now, key) in enumerate(trace):
        def score(j):
            w = pool[j]
            wait = max(0, w.free-now)
            miss = int(not w.hit(key, now))
            if policy == "affinity":
                return miss, wait, w.free
            return wait + 60*miss, w.free

        j = i % 2 if policy == "round-robin" else min(range(2), key=score)
        hit, wait, first = pool[j].submit(key, now)
        rows.append((j, hit, wait, first))
    return {"hits": sum(r[1] for r in rows), "p95_wait": percentile([r[2] for r in rows], 95),
            "p95_ttft": percentile([r[3] for r in rows], 95),
            "to_worker_0": sum(r[0] == 0 for r in rows)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capacity", type=int, default=4)
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()
    if a.capacity < 0:
        p.error("capacity must be non-negative")
    rng = random.Random(a.seed)
    scenarios = {"reused": [(100*i, rng.randrange(7)) for i in range(200)],
                 "unique": [(100*i, i) for i in range(200)],
                 "burst": [(0, 0)] + [(150+28*i, 0) for i in range(199)]}
    print("SIMULATION | 2 workers | invented times in ms")
    print("P95 TTFT = time until 95% of requests receive their first token.")
    names = {"reused": "Seven repeating policies", "unique": "A new policy every time",
             "burst": "Many requests for one policy"}
    policies = {"round-robin": "Take turns", "affinity": "Prefer cache hits",
                "cost": "Weigh queue + cache"}
    for name, trace in scenarios.items():
        print(f"\n{name} | {names[name]} | {len(trace)} requests")
        print("Strategy               Hits   Worker 0 / 1   P95 queue   P95 TTFT")
        for policy, label in policies.items():
            r = replay(trace, policy, a.capacity)
            left = r["to_worker_0"]
            split = f"{left} / {len(trace) - left}"
            print(f"{label:22} {r['hits']:4} {split:14} {r['p95_wait']:10} {r['p95_ttft']:10}")
    print("\nCompare the burst rows. Does the highest hit count give the shortest wait?")


if __name__ == "__main__":
    main()
