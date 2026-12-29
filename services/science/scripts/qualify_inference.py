"""Registered error-rate study of the advanced inference methods. See docs/lab/inference-protocol.md."""
import json
import sys

import numpy as np
import polars as pl
from scipy import stats

from dynamis_science.lab import experiment, inference
from dynamis_science.lab.response import Refusal
from scripts.qualify_general import ask

FIRST = dict(develop=2300000, confirm=2400000)


def held(row, truth):
    return bool(row[-2] <= truth <= row[-1])


def series(rng, rho):
    e = np.empty(40)
    e[0] = rng.normal()
    for i in range(1, 40):
        e[i] = rho * e[i - 1] + np.sqrt(1 - rho ** 2) * rng.normal()
    t = np.arange(40.)
    y = 5 + .02 * t + (t >= 20) * (1 + .05 * (t - 20)) + e
    rows = ask(pl.DataFrame(dict(t=t, y=y)), method="interrupted", outcome="y", time="t", change_at=20)[0]["rows"]
    return dict(jump=held(rows[0][:-1], 1), slope=held(rows[1][:-1], .05))


def calibration(rng):
    m0, s0, a, b = 100, 20, 10, 5
    mu, tau, sigma = rng.normal(m0, s0), abs(rng.normal(0, a)), abs(rng.normal(0, b))
    n = rng.integers(1, 6, 12)
    n[:3] = 3
    level = rng.normal(mu, tau, 12)
    data = [rng.normal(v, sigma, c) for v, c in zip(level, n)]
    mean = np.array([v.mean() for v in data])
    fit = inference.hierarchy(n.astype(float), mean, sum(((v - v.mean()) ** 2).sum() for v in data), m0, s0, a, b)
    w = fit["w"]
    c, e = inference.person_level(fit, n[-1], mean[-1])

    def below(x, truth):             # half the weight of the grid cell that holds the truth
        order = np.argsort(x)
        return float(np.interp(truth, x[order], np.cumsum(w[order]) - w[order] / 2, left=0, right=1))
    rank = dict(mean=float(w @ stats.norm.cdf((mu - fit["m"]) / np.sqrt(fit["v"]))), between=below(fit["tau"], tau), within=below(fit["sigma"], sigma),
                person=float(w @ stats.norm.cdf((level[-1] - c) / e)))
    return {f"rank_{k}": v for k, v in rank.items()} | {k: .025 <= v <= .975 for k, v in rank.items()} | {f"{k}_50": .25 <= v <= .75 for k, v in rank.items()}


def missing(rng):
    first, g = rng.normal(50, 5, 80), np.repeat(["A", "B"], 40)
    y = 10 + .8 * first + 2 * (g == "B") + rng.normal(0, 3, 80)
    gone = rng.random(80) < 1 / (1 + np.exp(1.3 + .25 * (first - 50)))
    if not (gone & (g == "B")).any():
        gone[np.flatnonzero(g == "B")[first[g == "B"].argmin()]] = True
    frame = pl.DataFrame(dict(who=np.arange(80).astype(str), g=g, x=first, y=[None if m else v for m, v in zip(gone, y)]))
    row = ask(frame, method="missing_outcomes", outcome="y", by="g", known_before=["x"], shifted_group="B", largest_shift=-3, seed=int(rng.integers(2**31)))[0]["rows"][0]
    return dict(difference=held(row[:-1], 2))


def spread(rng):
    y = np.r_[rng.normal(0, 2, 30), rng.normal(1, 2.5, 30)]
    row = ask(pl.DataFrame(dict(who=np.arange(60).astype(str), g=["A"] * 30 + ["B"] * 30, y=y)), method="response_spread", change="y", by="g", without="A", smallest=1)[0]["rows"][0]
    return dict(spread=held(row[:-1], 1.5))


def registered(rng, second):
    n, size = (32, 8) if second else (24, 6)
    people, blocks = [f"P{i}" for i in range(n)], [f"B{i // size}" for i in range(n)]
    request = dict(name="Study", question="Synthetic check", design="groups", conditions=["No", "Yes"], persons=people, blocks=blocks, second=["Low", "High"] if second else [],
                   outcome="y", unit="N", smallest=1, noise=2, between=1, seed=int(rng.integers(2**31)), masking="double")
    plan = dict(request=request) | experiment.register(experiment.RegisterExperiment(**request))
    level = dict(zip(sorted(set(blocks)), rng.normal(0, 3, 4)))
    effect = (1, 0, .5) if second else (1.5,)
    rows = []
    for person, _, given, *more in plan["tables"][0]["rows"]:
        a = given == "Yes"
        b = bool(more) and more[0] == "High"
        rows.append((person, given, more[0] if more else "", level[blocks[people.index(person)]] + effect[0] * a + (effect[2] * a * b if second else 0) + rng.normal(0, 2)))
    frame = pl.DataFrame(rows, schema=["who", "got", "also", "y"], orient="row")
    columns = {c: dict(type="category", role="subject" if c == "who" else None, unit=None) for c in ("who", "got", "also")} | dict(y=dict(type="number", role=None, unit="N"))
    out = experiment.analyse(plan, frame, columns, experiment.AnalyseExperiment(experiment="x", sheet="s", outcome="y", received="got", received_second="also" if second else None, masking_confirmed=True), "2020-01-01T00:00:00+00:00")
    main = out["tables"][0]["rows"][0]
    if not second:
        return dict(effect=held(main[2:4], 1.5))
    extra = next(t for t in out["tables"] if t["title"].startswith("Second"))["rows"]
    return dict(first=held(main[2:4], 1.25), second=held(extra[0][2:4], .25), interaction=held(extra[1][2:4], .5))


MECHANISMS = dict(series_0=lambda g: series(g, 0), series_4=lambda g: series(g, .4), series_7=lambda g: series(g, .7), calibration=calibration, missing=missing, spread=spread,
                  blocked=lambda g: registered(g, False), factorial=lambda g: registered(g, True))


def study(name, phase, start, count):
    out, refused = [], 0
    for i in range(start, start + count):
        try:
            out.append(MECHANISMS[name](np.random.Generator(np.random.PCG64(FIRST[phase] + i))))
        except Refusal:
            refused += 1
    return dict(mechanism=name, phase=phase, start=start, count=count, refused=refused, rows=out)


def summary(parts):
    rows, refused = [r for p in parts for r in p["rows"]], sum(p["refused"] for p in parts)
    n, out = len(rows) + refused, {}
    for k in rows[0]:
        v = np.array([r[k] for r in rows], float)
        out[k] = float(stats.kstest(v, "uniform").statistic) if k.startswith("rank_") else [round(float(v.sum() / n), 4), round(float(np.sqrt(v.sum() / n * (1 - v.sum() / n) / n)), 4)]
    return dict(mechanism=parts[0]["mechanism"], phase=parts[0]["phase"], n=n, refused=refused, **out)


def main(args):
    if args[0] == "summary":
        for name in args[1:]:
            print(json.dumps(summary([json.loads(line) for line in open(name, encoding="utf8")])))
    else:
        print(json.dumps(study(args[0], args[1], int(args[2]), int(args[3]))))


if __name__ == "__main__":
    main(sys.argv[1:])
