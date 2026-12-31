"""Keeps the loaded recordings, the register of checked spots, and prepares what the screens show."""
import json
import threading
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import config as C
from .engine import _nearest, analyse, recorded_defects
from .recording import key_name, parse
from .simulate import World, make

MARKS = ("Flaw", "Harmless", "Could not check")
PROBE_WORDS = {"0": "Straight down", "70C-F": "70° centre, forward", "70C-B": "70° centre, backward", "70G-F": "70° gauge side, forward", "70G-B": "70° gauge side, backward"}


def pct(db):
    return float(min(100.0, 10 ** (db / 20)))


class Service:
    def __init__(self, data_dir="data"):
        self.path = Path(data_dir) / "register.json"
        self.lock = threading.RLock()
        self.level = C.ACTION_PCT
        self.register = {"demo": [], "loaded": []}
        if self.path.exists():
            try:
                self.register.update(json.loads(self.path.read_text("utf-8")))
            except (ValueError, OSError):
                self.path.rename(self.path.with_suffix(".damaged.json"))
        self.demo()

    # ---- loading ----
    def demo(self, seed=48):
        runs, _ = make(replace(World(), km=100.0), seed)
        r0 = runs[0]                                              # one stretch missed in the first run, as happens in practice
        k, l = ~((r0.pos > 61000) & (r0.pos < 64000)), ~((r0.lm_pos > 61000) & (r0.lm_pos < 64000))
        runs[0] = replace(r0, block=r0.block[k], pos=r0.pos[k], key=r0.key[k], depth=r0.depth[k], db=r0.db[k], lm_block=r0.lm_block[l], lm_pos=r0.lm_pos[l], lm_db=r0.lm_db[l], truth=r0.truth[k])
        self._use(runs, "demo")

    def load(self, files):
        self._use([parse(f["text"], str(f["name"])[:80]) for f in files], "loaded")

    def _use(self, runs, kind):
        res = analyse(runs, level_db=20 * np.log10(self.level))
        with self.lock:
            self.res, self.kind = res, kind
            self._apply()

    # ---- register: remembers a spot by its distance from the nearest weld, so it survives position drift ----
    def _anchor(self, x):
        lm = self.res.runs[-1].lm_pos
        j = int(_nearest(lm, np.array([x]))[0])
        return float(lm[j]), float(x - lm[j])

    def _apply(self):
        new = self.res.runs[-1]
        self.mark = {}
        for e in self.register[self.kind]:
            lm = new.lm_pos[int(_nearest(new.lm_pos, np.array([e["weld"]]))[0])]
            if abs(lm - e["weld"]) > C.LANDMARK_WINDOW_M:
                continue
            m = (np.abs(new.pos - (lm + e["offset"])) < 1.0) & (new.key == e["key"]) & (np.abs(new.depth - e["depth"]) < C.MATCH_DEPTH_MM)
            for i in np.flatnonzero(m):
                louder = self.res.M[i, -1] > e["db"] + 6 and new.date != e["date"]
                self.mark[int(i)] = {"mark": e["mark"], "date": e["date"], "changed": bool(louder)}
        hide = [i for i, v in self.mark.items() if v["mark"] == "Harmless" and not v["changed"]]
        self.list = self.res.order[~np.isin(self.res.order, hide)]
        self.hidden = len(hide)

    def set_mark(self, i, mark):
        if mark not in MARKS + ("",):
            raise ValueError("Unknown result.")
        with self.lock:
            new = self.res.runs[-1]
            if not 0 <= i < len(new.pos):
                raise ValueError("That spot is not in the current recordings.")
            weld, off = self._anchor(new.pos[i])
            same = lambda e: e["key"] == int(new.key[i]) and abs(e["weld"] + e["offset"] - new.pos[i]) < 1.0 and abs(e["depth"] - new.depth[i]) < C.MATCH_DEPTH_MM
            reg = [e for e in self.register[self.kind] if not same(e)]
            if mark:
                reg.append({"mark": mark, "weld": weld, "offset": off, "key": int(new.key[i]), "depth": float(new.depth[i]), "db": float(self.res.M[i, -1]), "date": new.date})
            self.register[self.kind] = reg
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp"); tmp.write_text(json.dumps(self.register, indent=1), "utf-8"); tmp.replace(self.path)
            self._apply()

    # ---- what the screens show ----
    def _row(self, i, rank=None):
        r = self.res; new = r.runs[-1]; rail, probe = key_name(new.key[i])
        w = float(r.s["worsens"][i])
        return {"id": int(i), "rank": rank, "m": round(float(new.pos[i]), 2), "km": f"{new.pos[i] / 1000:.3f}", "rail": "Left" if rail == "LH" else "Right",
                "probe": PROBE_WORDS[probe], "depth": round(float(new.depth[i])),
                "echo": [None if np.isnan(v) else round(pct(v)) for v in r.M[i]], "covered": r.cov[i].tolist(),
                "status": str(r.status[i]), "score": round(w, 3), "priority": "High" if w >= .3 else "Medium" if w >= .12 else "Low", "mark": self.mark.get(int(i))}

    def report(self, length=25):
        with self.lock:
            r = self.res; ab = np.abs(r.after)
            hist = lambda v: np.histogram(np.abs(v).clip(0, 5.999), bins=np.linspace(0, 6, 25))[0].tolist()
            return {"kind": self.kind, "runs": [{"name": q.name, "date": q.date, "gmt": q.gmt, "echoes": len(q.pos), "welds": len(q.lm_pos), "gain": round(float(g), 1)} for q, g in zip(r.runs, r.gain)],
                    "km": round(float(r.runs[-1].pos.max() - r.runs[-1].pos.min()) / 1000, 1), "start": float(r.runs[-1].pos.min()), "end": float(r.runs[-1].pos.max()),
                    "spots": [self._row(i, n + 1) for n, i in enumerate(self.list[:length])], "followed": int(len(r.order)), "hidden": self.hidden, "at_action": int(r.action.sum()),
                    "action_pct": self.level, "record_pct": C.RECORD_PCT, "gap": r.gap,
                    "lineup": {"before": hist(r.before), "after": hist(r.after), "p95_before": round(float(np.percentile(np.abs(r.before), 95)), 2), "p95_after": round(float(np.percentile(ab, 95)), 2) if len(ab) else None,
                               "within": round(float((ab <= .3).mean()), 3) if len(ab) else None, "checked": len(ab)}}

    def set_level(self, v):
        if not C.RECORD_PCT <= v <= 100:
            raise ValueError(f"The defect level must be between {C.RECORD_PCT:.0f} and 100%.")
        self.level = v; self._use(self.res.runs, self.kind)

    def defects(self):
        """Every defect-level echo the tester recorded. Always complete: no length limit and no hiding."""
        with self.lock:
            r, lv = self.res, 20 * np.log10(self.level); out, shown = [], 0
            for w in recorded_defects(r, lv):
                rail, probe = key_name(w["key"]); v = w["readings"]
                shown += sum(e is not None and e >= lv for e in v)
                peak = [q.date for q, e in zip(r.runs, v) if e is not None and e >= lv]
                state = "now" if v[-1] is not None and v[-1] >= lv else "lower" if v[-1] is not None else "gone"
                out.append({"id": w["id"], "km": f"{w['pos'] / 1000:.3f}", "rail": "Left" if rail == "LH" else "Right", "probe": PROBE_WORDS[probe], "depth": round(w["depth"]),
                            "echo": [None if e is None else int(pct(e) + 1e-9) for e in v], "state": state, "last": peak[-1]})
            total = sum(len(q.pos) for q in r.runs); high = int(sum((q.db >= lv).sum() for q in r.runs))
            return {"rows": out, "level": self.level, "dates": [q.date for q in r.runs], "echoes": total, "high": high, "shown": int(shown)}

    def defects_csv(self):
        d = self.defects(); words = {"now": "Defect level now", "lower": "Lower on newest run", "gone": "Not recorded on newest run"}
        return "\n".join(["km,rail,probe,depth_mm,state," + ",".join(f"echo_pct_{x}" for x in d["dates"])] + [",".join(map(str, [o["km"], o["rail"], '"' + o["probe"] + '"', o["depth"], words[o["state"]], *["" if e is None else e for e in o["echo"]]])) for o in d["rows"]]) + "\n"

    def spot(self, i):
        with self.lock:
            r = self.res; new = r.runs[-1]
            if not 0 <= i < len(new.pos):
                raise ValueError("That spot is not in the current recordings.")
            row = self._row(i); x = new.pos[i]; rail = new.key[i] // len(C.PROBES); strips = []
            for n, (q, mv) in enumerate(zip(r.runs, r.moved)):
                m = (np.abs(mv - x) <= 6) & (q.key // len(C.PROBES) == rail)
                near = np.flatnonzero(np.abs(q.lm_pos + 0 - (x if n == len(r.runs) - 1 else np.interp(x, mv, q.pos))) <= 6)
                base = x if n == len(r.runs) - 1 else float(np.interp(x, mv, q.pos))
                strips.append({"date": q.date, "covered": bool(r.cov[i, n]), "echoes": [{"dx": round(float(mv[k] - x), 2), "depth": round(float(q.depth[k]), 1), "pct": round(pct(q.db[k] - r.gain[n])), "this": bool(k == r.src[i, n])} for k in np.flatnonzero(m)],
                               "welds": [round(float(q.lm_pos[k] - base), 2) for k in near]})
            seen = [(q.gmt, e) for q, e in zip(r.runs, row["echo"]) if e is not None]
            s = r.s; rate, lvl = float(s["rate"][i]), float(s["level"][i]); g0 = new.gmt
            fit = [[round(g, 1), round(pct(lvl + rate * (g - g0)), 1)] for g in np.linspace(r.runs[0].gmt, g0 + 2 * r.gap, 40)]
            lo, hi = float(s["lo"][i]), float(s["hi"][i])
            why = f"Recorded on {len(seen)} of {len(r.runs)} runs."
            if len(seen) > 1:
                a, b_ = seen[0], seen[-1]
                word = "rose" if b_[1] > a[1] + 2 else "fell" if b_[1] < a[1] - 2 else "stayed level"
                why += f" The echo {word} from {a[1]}% to {b_[1]}% of screen height over {b_[0] - a[0]:g} GMT." if word != "stayed level" else f" The echo stayed near {b_[1]}% of screen height."
            else:
                why += " It was not there before, or was too weak to record."
            missed = int((~r.cov[i]).sum())
            if missed:
                why += f" {missed} earlier run{'s' if missed > 1 else ''} did not test this piece of track."
            enough = len(seen) >= 3 and row["status"] == "Growing"
            return {**row, "strips": strips, "gmt": [q.gmt for q in r.runs], "fit": fit if row["status"] == "Growing" else None, "why": why, "next_gmt": g0 + r.gap,
                    "left": [round(lo), round(hi)] if enough else None}

    def csv(self, length):
        rows = ["rank,km,rail,probe,depth_mm,status,priority," + ",".join(f"echo_pct_{q.date}" for q in self.res.runs) + ",result"]
        for s in self.report(length)["spots"]:
            rows.append(",".join(str(v) for v in [s["rank"], s["km"], s["rail"], '"' + s["probe"] + '"', s["depth"], s["status"], s["priority"], *["" if e is None else e for e in s["echo"]], (s["mark"] or {}).get("mark", "")]))
        return "\n".join(rows) + "\n"
