"""Makes pretend recordings with known answers. Every density and rate here is an assumption."""
from dataclasses import dataclass, replace

import numpy as np

from .config import ACTION_DB, PROBES, RAILS, RECORD_DB
from .recording import Run

DATES = ["2026-01-14", "2026-04-09", "2026-07-06", "2026-10-02", "2026-12-28"]


@dataclass
class World:
    km: float = 200.0
    runs: int = 4
    gmt_step: float = 8.0          # traffic between runs
    noise_db: float = 3.0          # scatter from water, contact, surface
    gain_db: float = 2.0           # whole-run shift from machine setting
    cracks_per_km: float = 0.5
    doubling_gmt: float = 16.0     # typical traffic for a crack echo to double
    steady_per_km: float = 3.0     # harmless repeating marks
    stray_per_km: float = 10.0     # one-off echoes
    odometer: float = 0.001        # 0.1 %, the specified limit
    gps_m: float = 2.0             # block start error
    landmark_seen: float = 0.95


def make(world=World(), seed=0):
    """Returns (runs, truth). truth says which marks are cracks and which will reach the action level by the next run."""
    w, g = world, np.random.default_rng(seed)
    L = w.km * 1000
    nc, ns = g.poisson(w.cracks_per_km * w.km), g.poisson(w.steady_per_km * w.km)
    n = nc + ns
    level = np.r_[g.uniform(20 * np.log10(5), 20 * np.log10(58), nc), g.uniform(20 * np.log10(8), 20 * np.log10(55), ns)]
    rate = np.r_[6.02 / (w.doubling_gmt * g.lognormal(0, .6, nc)), np.zeros(ns)]     # dB per GMT
    x, key, depth = g.uniform(0, L, n), g.integers(0, len(RAILS) * len(PROBES), n), g.uniform(6, 40, n)
    lm = np.cumsum(g.uniform(130, 260, int(L / 130) + 2)); lm = lm[lm < L]
    lm_true = g.normal(20 * np.log10(60), 1.0, len(lm))
    t = (np.arange(w.runs) - (w.runs - 1)) * w.gmt_step
    out = []
    for r in range(w.runs):
        starts = np.r_[0, np.cumsum(g.uniform(2500, 4000, int(L / 2500) + 2))]; starts = starts[starts < L]
        off, drift = g.normal(0, w.gps_m, len(starts)), g.uniform(-w.odometer, w.odometer, len(starts))
        wob = g.uniform(0, 6.28, len(starts))

        def measured(p):
            b = np.searchsorted(starts, p, side="right") - 1
            s = p - starts[b]
            slow = w.odometer * 160 * (np.sin(s / 320 + wob[b]) - np.sin(wob[b]))    # drift that wanders inside a block
            return b, p + off[b] + drift[b] * s * .5 + slow
        gain = g.normal(0, w.gain_db)
        y = level + rate * t[r] + gain + g.normal(0, w.noise_db, n)
        k = y >= RECORD_DB
        m = g.poisson(w.stray_per_km * w.km)
        P = np.r_[x[k] + g.normal(0, .08, k.sum()), g.uniform(0, L, m)]
        b, mp = measured(P)
        db = np.minimum(40, np.r_[y[k], RECORD_DB + g.exponential(3, m)])
        ky = np.r_[key[k], g.integers(0, len(RAILS) * len(PROBES), m)]
        dp = np.r_[depth[k] + g.normal(0, 1.5, k.sum()), g.uniform(6, 40, m)].clip(2, 60)
        idx = np.r_[np.flatnonzero(k), -np.ones(m, int)]
        o = np.argsort(mp, kind="stable")
        s = g.random(len(lm)) < w.landmark_seen
        lb, lp = measured(lm[s] + g.normal(0, .05, s.sum()))
        lo = np.argsort(lp, kind="stable")
        out.append(Run(f"run-{r + 1}", DATES[r % len(DATES)], float(t[r] - t[0]), b[o], mp[o], ky[o], dp[o], db[o],
                       lb[lo], lp[lo], np.minimum(40, lm_true[s] + gain + g.normal(0, w.noise_db, s.sum()))[lo], idx[o]))
    future = level + rate * w.gmt_step
    return out, {"crack": rate > 0, "worsens": (rate > 0) & (future >= ACTION_DB), "level": level}


CONDITIONS = [
    ("Base case", {}), ("Quiet readings", {"noise_db": 1.5}), ("Noisy readings", {"noise_db": 5.0}),
    ("Machine settings vary more", {"gain_db": 4.0}), ("Slow cracks", {"doubling_gmt": 40.0}), ("Fast cracks", {"doubling_gmt": 8.0}),
    ("Only 3 runs", {"runs": 3}), ("Only 2 runs", {"runs": 2}), ("Many harmless marks", {"steady_per_km": 8.0}),
    ("Many stray echoes", {"stray_per_km": 40.0}), ("Position drift doubled", {"odometer": .002, "gps_m": 4.0}), ("Cracks are rare", {"cracks_per_km": .1}),
]


def condition(changes):
    return replace(World(), **changes)
