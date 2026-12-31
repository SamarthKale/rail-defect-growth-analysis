"""Accuracy test on simulated track: how many worsening flaws does each kind of list catch?"""
import json
import sys
import time

import numpy as np

from .engine import analyse, simple_rankings
from .simulate import CONDITIONS, condition, make

NAMES = ["Latest echo only", "Change since last run", "Comparing all runs"]


def one(world, seed, lengths):
    runs, truth = make(world, seed)
    res = analyse(runs)
    ids = res.runs[-1].truth
    hit = np.where(ids >= 0, truth["worsens"][ids.clip(0)], False)
    handled = np.unique(ids[res.action & (ids >= 0)])                 # already at the action level: found by today's rules
    total = int(truth["worsens"].sum() - truth["worsens"][handled].sum())
    lists = {**simple_rankings(res), "Comparing all runs": res.order}
    return total, {n: [int(hit[lists[n][:k]].sum()) for k in lengths] for n in NAMES}, np.abs(res.after)


def run(worlds=40, lengths=(25, 50, 100, 200), base_seed=5000, conditions=CONDITIONS, progress=None):
    out = []
    for c, (name, ch) in enumerate(conditions):
        w = condition(ch); tot = 0; got = {n: np.zeros(len(lengths)) for n in NAMES}; per = []; gaps = []
        for i in range(worlds):
            n, h, g = one(w, base_seed + i, lengths)
            tot += n; gaps.append(g)
            for k in NAMES:
                got[k] += h[k]
            per.append((n, h["Comparing all runs"], h["Latest echo only"]))
        out.append({"name": name, "flaws": tot / worlds, "caught": {k: (v / max(tot, 1)).round(4).tolist() for k, v in got.items()},
                    "real_in_list": (got["Comparing all runs"] / worlds / np.array(lengths)).round(4).tolist(),
                    "lined_up_p95_m": round(float(np.percentile(np.concatenate(gaps), 95)), 3)})
        if progress:
            progress(c + 1, len(conditions), name)
    return {"worlds": worlds, "km": 200, "lengths": list(lengths), "conditions": out}


if __name__ == "__main__":
    t0 = time.time()
    r = run(int(sys.argv[1]) if len(sys.argv) > 1 else 40, progress=lambda a, b, n: print(f"{a}/{b} {n}", flush=True))
    json.dump(r, open("defect_growth/web/benchmark.json", "w"), indent=1)
    for c in r["conditions"]:
        print(f"{c['name']:28s} flaws {c['flaws']:5.1f}  p95 {c['lined_up_p95_m']:.2f} m  " + "  ".join(f"{k}: " + "/".join(f"{v:.0%}" for v in c["caught"][k]) for k in NAMES))
    print(f"{time.time() - t0:.0f} s")
