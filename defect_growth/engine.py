"""Line up the runs, follow each echo back in time, and score it."""
from dataclasses import dataclass

import numpy as np

from . import config as C
from .recording import check_set, key_name


def _nearest(ref, x):
    """Index of the nearest value in sorted ref for each x."""
    j = np.clip(np.searchsorted(ref, x), 1, len(ref) - 1)
    return np.where(np.abs(ref[j - 1] - x) <= np.abs(ref[j] - x), j - 1, j)


# ---------- 1. line up ----------
def line_up(run, new):
    """Maps a run's positions onto the newest run's, using landmarks both runs saw.

    Returns (moved echo positions, landmark gaps before, landmark gaps after). 'After' is measured
    by leaving each landmark out and predicting it from its neighbours, so it is a fair check.
    """
    j = _nearest(new.lm_pos, run.lm_pos)
    back = _nearest(run.lm_pos, new.lm_pos)
    gap = new.lm_pos[j] - run.lm_pos
    ok = (np.abs(gap) <= C.LANDMARK_WINDOW_M) & (back[j] == np.arange(len(run.lm_pos)))
    if ok.sum() < 2:
        return run.pos.copy(), gap[ok], gap[ok]
    p, d = run.lm_pos[ok], gap[ok]
    seg = run.lm_block[ok] * 100000 + new.lm_block[j[ok]]        # position jumps where either run starts a new block
    moved, after = run.pos.copy(), np.full(len(p), np.nan)
    new_block = new.lm_block[_nearest(new.lm_pos, run.pos)]
    want = run.block * 100000 + new_block
    fallback = np.interp(run.pos, p, d)
    shift = fallback.copy()
    for s in np.unique(seg):
        m = seg == s
        e = want == s
        shift[e] = np.interp(run.pos[e], p[m], d[m])
        if m.sum() >= 3:
            q, v = p[m], d[m]
            f = (q[1:-1] - q[:-2]) / (q[2:] - q[:-2])
            after[np.flatnonzero(m)[1:-1]] = v[1:-1] - (v[:-2] + f * (v[2:] - v[:-2]))
    moved += shift
    return moved, d, after[~np.isnan(after)]


def gain_shift(runs):
    """How much higher or lower each run reads on the same welds, compared with the newest run."""
    new, out = runs[-1], []
    for r in runs[:-1]:
        j = _nearest(new.lm_pos, r.lm_pos)
        ok = np.abs(new.lm_pos[j] - r.lm_pos) <= C.LANDMARK_WINDOW_M
        out.append(float(np.median(r.lm_db[ok] - new.lm_db[j[ok]])) if ok.any() else 0.0)
    return np.array(out + [0.0])


# ---------- 2. follow ----------
def follow(runs, moved):
    """For every echo in the newest run, its reading in each earlier run. NaN means nothing was recorded there."""
    new, R = runs[-1], len(runs)
    M = np.full((len(new.pos), R), np.nan); M[:, -1] = new.db
    src = np.full((len(new.pos), R), -1); src[:, -1] = np.arange(len(new.pos))
    span = 1e8
    for r in range(R - 1):
        a = moved[r] + runs[r].key * span
        o = np.argsort(a, kind="stable"); a = a[o]
        want = new.pos + new.key * span
        c0 = np.searchsorted(a, want)
        cost, pick = np.full(len(want), np.inf), np.full(len(want), -1)
        for k in range(-3, 3):
            i = np.clip(c0 + k, 0, len(a) - 1)
            dx, dd = np.abs(a[i] - want), np.abs(runs[r].depth[o[i]] - new.depth)
            c = np.where((dx <= C.MATCH_WINDOW_M) & (dd <= C.MATCH_DEPTH_MM), dx / .2 + dd / 3, np.inf)
            better = c < cost
            cost, pick = np.where(better, c, cost), np.where(better, o[i], pick)
        # one earlier echo can belong to only one spot: the closest keeps it
        order = np.argsort(cost, kind="stable"); order = order[np.isfinite(cost[order])]
        _, first = np.unique(pick[order], return_index=True)
        win = order[first]
        M[win, r], src[win, r] = runs[r].db[pick[win]], pick[win]
    return M, src


def covered(runs, moved):
    """False where an earlier run did not test that piece of track (no recording within 500 m either side)."""
    new = runs[-1]
    out = np.ones((len(new.pos), len(runs)), bool)
    for r in range(len(runs) - 1):
        a = np.sort(np.r_[moved[r], runs[r].lm_pos])
        out[:, r] = np.abs(a[_nearest(a, new.pos)] - new.pos) < 500
    return out


# ---------- 3. score ----------
_LV = np.linspace(10, 38, 29)
_DB = np.array([4, 6, 9, 13, 18, 26, 38, 60, 100.0])
_W = np.exp(-.5 * (np.log(_DB / C.TYPICAL_DOUBLING_GMT) / .9) ** 2); _W /= _W.sum()


def _logcdf(z):
    """log of the normal distribution function, without needing SciPy (Abramowitz and Stegun 26.2.17)."""
    a = np.abs(z); k = 1 / (1 + .2316419 * a)
    tail = np.exp(-a * a / 2) / 2.5066282746 * k * (.31938153 + k * (-.356563782 + k * (1.781477937 + k * (-1.821255978 + k * 1.330274429))))
    return np.log(np.where(z > 0, 1 - tail, tail) + 1e-300)


def score(M, cov, t, gap, level_db=C.ACTION_DB):
    """Weighs three explanations for each spot: a stray echo, a steady harmless mark, a growing crack."""
    S, n, R = C.NOISE_DB, len(M), M.shape[1]
    seen = ~np.isnan(M); Z = np.where(seen, M, 0)

    def ll(level, rate):
        out = np.zeros(n)
        for r in range(R):
            mu = level + rate * t[r]
            v = np.where(seen[:, r], -.5 * ((Z[:, r] - mu) / S) ** 2 - np.log(S * 2.5066), _logcdf(np.full(n, (C.RECORD_DB - mu) / S)))
            out += np.where(cov[:, r], v, 0)
        return np.exp(out)
    steady = sum(ll(L, 0) for L in _LV) / len(_LV) * C.STEADY_PER_CRACK
    grid = np.zeros((n, len(_DB), len(_LV)))
    for i, d in enumerate(_DB):
        for j, L in enumerate(_LV):
            grid[:, i, j] = ll(L, 6.02 / d) * _W[i] / len(_LV)
    crack = grid.sum((1, 2))
    earlier = (seen[:, :-1]).any(1)
    stray = np.where(earlier, 0, np.exp(-(M[:, -1] - C.RECORD_DB).clip(0) / 3) / 3) * C.ONEOFF_PER_CRACK / 7
    total = steady + crack + stray + 1e-300
    rate = 6.02 / _DB[:, None]
    hits = (_LV[None, :] + rate * gap) >= level_db
    worsens = (grid * hits).sum((1, 2)) / total
    left = np.clip((level_db - _LV[None, :]) / rate, 0, None).ravel()       # traffic left before the action level
    o = np.argsort(left); cw = np.cumsum(grid.reshape(n, -1)[:, o], 1); cw /= cw[:, -1:] + 1e-300
    lo, hi = left[o][(cw >= .1).argmax(1)], left[o][(cw >= .9).argmax(1)]
    mean_rate = (grid * rate).sum((1, 2)) / (crack + 1e-300)
    mean_lvl = (grid * _LV).sum((1, 2)) / (crack + 1e-300)
    return dict(worsens=worsens, crack=crack / total, steady=steady / total, stray=stray / total, lo=lo, hi=hi, rate=mean_rate, level=mean_lvl)


def rising(M, cov, t):
    """True where the readings climb by more than their scatter explains. A description of the echo, not a verdict on the rail."""
    Y = np.where(np.isnan(M), C.RECORD_DB - 2, M); w = cov.astype(float)
    n = w.sum(1); tm = (w * t).sum(1) / n; ym = (w * Y).sum(1) / n
    sxx = (w * (t - tm[:, None]) ** 2).sum(1)
    slope = (w * (t - tm[:, None]) * (Y - ym[:, None])).sum(1) / np.maximum(sxx, 1e-9)
    return slope * np.sqrt(sxx) > 1.3 * C.NOISE_DB


@dataclass
class Result:
    runs: list
    moved: list
    M: np.ndarray            # readings corrected for machine setting, dB
    src: np.ndarray
    cov: np.ndarray
    s: dict
    status: np.ndarray
    action: np.ndarray       # already at or above the action level: the normal rules apply today
    order: np.ndarray
    before: np.ndarray
    after: np.ndarray
    gain: np.ndarray
    gap: float


def analyse(runs, gap=None, level_db=C.ACTION_DB):
    runs = check_set(runs)
    new = runs[-1]
    t = np.array([r.gmt - new.gmt for r in runs])
    gap = gap or float(np.median(np.diff([r.gmt for r in runs])))
    moved, before, after = [], [], []
    for r in runs[:-1]:
        m, b, a = line_up(r, new); moved.append(m); before.append(b); after.append(a)
    moved.append(new.pos)
    M, src = follow(runs, moved)
    gain = gain_shift(runs)
    M = M - gain
    cov = covered(runs, moved)
    s = score(M, cov, t, gap, level_db)
    seen = (~np.isnan(M)).sum(1)
    action = M[:, -1] >= level_db
    status = np.where(cov.sum(1) < 2, "Not enough data", np.where(seen == 1, "New", np.where(rising(M, cov, t), "Growing", "Steady")))
    rank = np.where(action, -1, s["worsens"])
    order = np.argsort(-rank, kind="stable"); order = order[~action[order]]
    return Result(runs, moved, M, src, cov, s, status, action, order, np.concatenate(before), np.concatenate(after), gain, gap)


def recorded_defects(res, level_db=C.ACTION_DB):
    """Every echo at or above the defect level, on any run, exactly as the tester recorded it.

    Nothing is filtered, scored or capped here. Echoes linked to the same spot are shown as one row.
    Returns rows of {readings: raw dB per run, id: newest-run echo or None, members: [(run, echo), ...]}.
    """
    R, rows, used = len(res.runs), [], [set() for _ in res.runs]
    for i in range(len(res.M)):
        mem = [(r, int(res.src[i, r])) for r in range(R) if res.src[i, r] >= 0]
        if any(res.runs[r].db[e] >= level_db for r, e in mem):
            rows.append({"id": i, "members": mem})
            for r, e in mem:
                used[r].add(e)
    for r in range(R - 2, -1, -1):                       # defects on earlier runs that the newest run did not record
        q = res.runs[r]
        for e in np.flatnonzero(q.db >= level_db):
            if int(e) in used[r]:
                continue
            for w in rows:
                if w["id"] is None and w["key"] == q.key[e] and abs(w["pos"] - res.moved[r][e]) <= C.MATCH_WINDOW_M and abs(w["depth"] - q.depth[e]) <= C.MATCH_DEPTH_MM and all(m[0] != r for m in w["members"]):
                    w["members"].append((r, int(e))); break
            else:
                rows.append({"id": None, "members": [(r, int(e))], "key": int(q.key[e]), "pos": float(res.moved[r][e]), "depth": float(q.depth[e])})
            used[r].add(int(e))
    for w in rows:
        w["readings"] = [None] * R
        for r, e in w["members"]:
            w["readings"][r] = float(res.runs[r].db[e])
        if w["id"] is not None:
            n = res.runs[-1]; w.update(key=int(n.key[w["id"]]), pos=float(n.pos[w["id"]]), depth=float(n.depth[w["id"]]))
    now = lambda w: w["readings"][-1] if w["readings"][-1] is not None else -1
    return sorted(rows, key=lambda w: (not now(w) >= level_db, w["id"] is None, -max(v for v in w["readings"] if v is not None), w["pos"]))


def simple_rankings(res):
    """The two rankings the method has to beat."""
    ok = np.flatnonzero(~res.action)
    raw = res.M + res.gain
    prev = np.where(np.isnan(raw[:, -2]), C.RECORD_DB - 3, raw[:, -2])
    return {"Latest echo only": ok[np.argsort(-raw[ok, -1], kind="stable")],
            "Change since last run": ok[np.argsort(-(raw[:, -1] - prev)[ok], kind="stable")]}
