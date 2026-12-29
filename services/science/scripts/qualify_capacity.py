"""Known-truth recovery of critical power and W′. See docs/lab/capacity-protocol.md."""
import sys

import numpy as np
import polars as pl

from dynamis_science.lab import analyse
from scripts import qualify_inference

FIRST = dict(develop=3100000, confirm=3200000)
COLUMNS = dict(who=dict(type="category", role="subject", unit=None), power=dict(type="number", role=None, unit="W"), time=dict(type="number", role=None, unit="s"))


def recover(rng, persons=8, efforts=(150., 300., 480., 780.), scatter=.03, short=0.):
    """Maximal efforts of set length at P = CP + W′/t with the same relative scatter. ``short``: share of power missing from one effort that was not maximal."""
    rows, truth = [], {}
    for i in range(persons):
        cp, w = rng.normal(250, 30), rng.normal(18000, 3000)
        truth[f"P{i}"] = cp, w / 1000, cp + w / 600
        spoiled = rng.integers(len(efforts)) if short else -1
        rows += [(f"P{i}", (cp + w / t) * (1 + rng.normal(0, scatter)) * (1 - short * (j == spoiled)), t) for j, t in enumerate(efforts)]
    out = analyse.run(pl.DataFrame(rows, schema=list(COLUMNS), orient="row"), COLUMNS, analyse.Analyse(sheet="s", run=dict(method="capacity", intensity="power", duration="time", at=[600])).run)
    row = next((r for r in out["tables"][0]["rows"] if r[0] == "P0"), None)
    if row is None:
        return dict(critical=False, reserve=False, ten_minutes=False, warned=True)
    cp, w, ten = truth["P0"]
    return dict(critical=bool(row[3] <= cp <= row[4]), reserve=bool(row[6] <= w <= row[7]), ten_minutes=bool(row[9] <= ten <= row[10]), warned=any("disagree" in c or "includes zero" in c for c in out["cautions"]))


MECHANISMS = dict(squad=recover, one_person=lambda g: recover(g, 1, (150., 240., 420., 600., 780.)), three_efforts=lambda g: recover(g, 8, (150., 360., 780.)), not_maximal=lambda g: recover(g, short=.1))

if __name__ == "__main__":
    qualify_inference.MECHANISMS, qualify_inference.FIRST = MECHANISMS, FIRST
    qualify_inference.main(sys.argv[1:])
