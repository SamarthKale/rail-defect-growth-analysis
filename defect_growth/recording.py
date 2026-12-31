"""Reads and checks recordings.

One CSV file per run. This is the software's own neutral format: readers for each tester's
native file must be added once Railways shares samples, because no common format is published.

Lines starting with # hold the run's details:
    # date=2026-03-12
    # gmt=24          (traffic carried since the first run, gross million tonnes)
Columns: block, chainage_m, kind, rail, probe, depth_mm, echo_pct
    kind is 'echo' for an ordinary echo, or 'weld' / 'joint' / 'hole' for a fixed landmark.
    block is one continuous stretch of testing; position drifts within it and jumps between blocks.
"""
import csv
import io
from dataclasses import dataclass, field

import numpy as np

from .config import PROBES, RAILS

COLUMNS = ["block", "chainage_m", "kind", "rail", "probe", "depth_mm", "echo_pct"]
LANDMARKS = ("weld", "joint", "hole")


class RecordingError(ValueError):
    """A recording that cannot be used. The message is shown to the user as it stands."""


@dataclass
class Run:
    name: str
    date: str
    gmt: float
    block: np.ndarray          # echoes
    pos: np.ndarray
    key: np.ndarray            # rail and probe as one number
    depth: np.ndarray
    db: np.ndarray
    lm_block: np.ndarray       # landmarks
    lm_pos: np.ndarray
    lm_db: np.ndarray
    truth: np.ndarray = field(default=None, repr=False)   # simulator only


def key_of(rail, probe):
    return RAILS.index(rail) * len(PROBES) + PROBES.index(probe)


def key_name(k):
    return RAILS[int(k) // len(PROBES)], PROBES[int(k) % len(PROBES)]


def parse(text, name="recording"):
    meta, body = {}, []
    for line in text.splitlines():
        if line.startswith("#"):
            k, _, v = line[1:].partition("=")
            meta[k.strip().lower()] = v.strip()
        elif line.strip():
            body.append(line)
    if "date" not in meta or "gmt" not in meta:
        raise RecordingError(f"{name}: add '# date=' and '# gmt=' lines at the top of the file.")
    try:
        gmt = float(meta["gmt"])
    except ValueError:
        raise RecordingError(f"{name}: '# gmt=' must be a number, not '{meta['gmt']}'.") from None
    rd = csv.DictReader(io.StringIO("\n".join(body)))
    missing = [c for c in COLUMNS if c not in (rd.fieldnames or [])]
    if missing:
        raise RecordingError(f"{name}: missing column(s) {', '.join(missing)}.")
    e, lm = [], []
    for n, r in enumerate(rd, 2):
        try:
            b, x, pct = int(r["block"]), float(r["chainage_m"]), float(r["echo_pct"])
            if not (0 < pct <= 100) or not np.isfinite(x):
                raise ValueError
            if r["kind"] in LANDMARKS:
                lm.append((b, x, pct))
            elif r["kind"] == "echo":
                e.append((b, x, key_of(r["rail"], r["probe"]), float(r["depth_mm"]), pct))
            else:
                raise ValueError
        except (ValueError, TypeError):
            raise RecordingError(f"{name}: data row {n - 1} is not valid. Check its position, rail, probe and echo height.") from None
    if not e:
        raise RecordingError(f"{name}: no echoes found.")
    if len(lm) < 2:
        raise RecordingError(f"{name}: at least two welds, joints or bolt holes are needed to line up runs.")
    e, lm = np.array(sorted(e, key=lambda t: t[1]), float), np.array(sorted(lm, key=lambda t: t[1]), float)
    return Run(name, meta["date"], gmt, e[:, 0].astype(int), e[:, 1], e[:, 2].astype(int), e[:, 3],
               20 * np.log10(e[:, 4]), lm[:, 0].astype(int), lm[:, 1], 20 * np.log10(lm[:, 2]))


def dump(run):
    out = [f"# date={run.date}", f"# gmt={run.gmt:g}", ",".join(COLUMNS)]
    rows = [(x, f"{b},{x:.3f},echo,{key_name(k)[0]},{key_name(k)[1]},{d:.1f},{min(100, 10 ** (v / 20)):.1f}")
            for b, x, k, d, v in zip(run.block, run.pos, run.key, run.depth, run.db)]
    rows += [(x, f"{b},{x:.3f},weld,,,,{min(100, 10 ** (v / 20)):.1f}") for b, x, v in zip(run.lm_block, run.lm_pos, run.lm_db)]
    return "\n".join(out + [r for _, r in sorted(rows)]) + "\n"


def check_set(runs):
    if len(runs) < 2:
        raise RecordingError("Load at least two runs of the same track.")
    runs = sorted(runs, key=lambda r: r.gmt)
    if any(b.gmt <= a.gmt for a, b in zip(runs, runs[1:])):
        raise RecordingError("Two runs have the same GMT value. Each run needs the traffic carried up to its own date.")
    return runs
