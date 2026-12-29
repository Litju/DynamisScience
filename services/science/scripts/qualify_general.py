"""Registered error-rate study of the general inference methods. See docs/lab/general-protocol.md."""
import json
import sys

import numpy as np
import polars as pl

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal

COLUMNS = dict(who=dict(type="category", role="subject", unit=None), y=dict(type="number", role=None, unit="N"), x=dict(type="number", role=None, unit=None),
               t=dict(type="number", role=None, unit="h"), g=dict(type="category", role=None, unit=None), se=dict(type="number", role=None, unit="N"))
FIRST = dict(develop=2100000, confirm=2200000)


def ask(frame, **run):
    return analyse.run(frame, {c: COLUMNS[c] for c in frame.columns}, analyse.Analyse(sheet="s", run=run).run)["tables"]


def binary(rng):
    x, u = np.repeat(rng.normal(size=60), 3), np.repeat(rng.normal(0, .8, 60), 3)
    y = (rng.random(180) < 1 / (1 + np.exp(-u))).astype(float)
    row = ask(pl.DataFrame(dict(who=np.repeat(np.arange(60), 3).astype(str), y=y, x=x)), method="generalized", outcome="y", terms=["x"], family="yes or no")[0]["rows"][0]
    return np.log(row[1:4]), 0.


def count(rng):
    x, t = rng.normal(size=60), rng.uniform(5, 20, 60)
    y = rng.poisson(t * np.exp(-1 + .3 * x) * rng.gamma(1 / .3, .3, 60)).astype(float)
    row = ask(pl.DataFrame(dict(who=np.arange(60).astype(str), y=y, x=x, t=t)), method="generalized", outcome="y", terms=["x"], family="count", observed_for="t")[0]["rows"][0]
    return np.log(row[1:4]), .3


def conditions(rng):
    y = rng.normal(0, 2, (14, 1)) + rng.normal(size=(14, 4)) * [1, 1.5, 2, 3]
    p = ask(pl.DataFrame(dict(who=np.repeat(np.arange(14), 4).astype(str), g=np.tile(list("ABCD"), 14), y=y.ravel())), method="repeated_conditions", outcome="y", condition="g")[0]["rows"][0][-1]
    return p


def skewed(rng):
    y = np.concatenate([rng.exponential(2, 16), 1 + rng.exponential(1, 24)])
    row = ask(pl.DataFrame(dict(who=np.arange(40).astype(str), g=["A"] * 16 + ["B"] * 24, y=y)), method="resample", outcome="y", by="g", draws=1999, seed=int(rng.integers(2**31)))[0]["rows"][0]
    return np.array(row[1:4]), 0., row[4]


def studies(rng):
    se = rng.uniform(.1, .5, 12)
    y = rng.normal(.4, .3, 12) + rng.normal(size=12) * se
    out = ask(pl.DataFrame(dict(who=np.arange(12).astype(str), y=y, se=se)), method="random_effects", study="who", estimate="y", standard_error="se", independent_studies=True)
    row = out[0]["rows"][0]
    return np.array([row[0], row[2], row[3]]), .4, None, out[2]["rows"][0][1] <= .3 <= out[2]["rows"][0][2]


def study(name, phase, count_):
    cover, reject, spread, errors, widths, refused = [], [], [], [], [], 0
    for i in range(count_):
        try:
            out = globals()[name](np.random.Generator(np.random.PCG64(FIRST[phase] + i)))
        except Refusal:
            refused += 1
            cover.append(False)
            continue
        if isinstance(out, float):
            reject.append(out < .05)
            continue
        (estimate, low, high), truth, *more = out
        cover.append(low <= truth <= high)
        errors.append(estimate - truth)
        widths.append(high - low)
        if more and more[0] is not None:
            reject.append(more[0] < .05)
        if len(more) > 1:
            spread.append(more[1])
    share = lambda v: dict(share=float(np.mean(v)), mcse=float(np.std(v) / np.sqrt(len(v))), n=len(v))
    return dict(mechanism=name, phase=phase, refused=refused, bias=float(np.mean(errors)) if errors else None, width=float(np.mean(widths)) if widths else None,
                **{k: share(v) for k, v in dict(coverage=cover, rejection=reject, spread_coverage=spread).items() if v})


if __name__ == "__main__":
    print(json.dumps(study(sys.argv[1], sys.argv[2], int(sys.argv[3]))))
