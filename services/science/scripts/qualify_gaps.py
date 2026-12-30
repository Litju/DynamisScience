"""Registered error-rate study of the sport and estimation methods. See docs/lab/gaps-protocol.md."""
import json
import sys

import numpy as np
import polars as pl

from dynamis_science.lab import analyse
from dynamis_science.lab.response import Refusal
from scripts.qualify_inference import held, summary

FIRST = dict(develop=3100000, confirm=3200000)
N = dict(type="number", role=None, unit="N")
COLUMNS = dict(who=dict(type="category", role="subject", unit=None), g=dict(type="category", role=None, unit=None), t=dict(type="number", role="time", unit="day"), s=dict(type="number", role=None, unit="s"),
               load=dict(type="number", role=None, unit="kg"), v=dict(type="number", role=None, unit="m/s"), p=dict(type="number", role=None, unit="W"), rr=dict(type="number", role=None, unit="ms"),
               day=dict(type="integer", role=None, unit=None), beat=dict(type="integer", role=None, unit=None), y=N, c=N, se=N, x=N, z=N)


def ask(frame, **run):
    return analyse.run(frame, {c: COLUMNS[c] for c in frame.columns}, analyse.Analyse(sheet="s", run=run).run)


def lifts(rng, persons=15):
    rows, truth = [], []
    for i in range(persons):
        top, end = rng.normal(120, 20), rng.normal(.3, .04)
        start = rng.normal(1.4, .1)
        truth.append(top)
        for share in (.4, .5, .6, .7, .8):
            load = round(share * top / 2.5) * 2.5
            rows.append((f"P{i:02}", load, start + (end - start) * load / top + rng.normal(0, .03)))
    return pl.DataFrame(rows, schema=["who", "load", "v"], orient="row"), truth


LIFT = dict(method="load_velocity", load="load", velocity="v", velocity_at_max=.3, velocity_at_max_sd=.04)


def lift(rng):
    frame, truth = lifts(rng)
    rows = {r[0]: r for r in ask(frame, **LIFT)["tables"][0]["rows"]}
    if "P00" not in rows:
        raise Refusal("left out")
    return dict(maximum=held(rows["P00"][:5], truth[0]))


def session(rng, seconds=1200):
    p, i = np.empty(seconds), 0
    while i < seconds:
        n = int(rng.integers(20, 120))
        p[i:i + n] = rng.uniform(300, 420) if rng.random() < .4 else rng.uniform(100, 230)
        i += n
    p[:30] = 350
    return pl.DataFrame(dict(s=np.arange(seconds, dtype=float), p=p))


def slow(p, cp, w, parts=50):
    """The same balance by brute force: tiny steps of the differential equation."""
    left, low = w, w
    for v in p[:-1]:
        for _ in range(parts):
            left += ((cp - v) * (1 if v > cp else (w - left) / w)) / parts
        low = min(low, left)
    return low, left


def work(rng):
    frame, cp, w, rho = session(rng), 260., 20000., -.7
    a, b = rng.normal(size=2)
    seen = dict(critical=cp + 5 * a, capacity=w + 1500 * (rho * a + np.sqrt(1 - rho ** 2) * b))
    rows = ask(frame, method="work_balance", intensity="p", time="s", critical_se=5, capacity_se=1500, correlation=rho, draws=1000, seed=int(rng.integers(2**31)), **seen)["tables"][0]["rows"]
    low, end = slow(frame["p"].to_numpy(), cp, w, 10)
    return dict(lowest=held(rows[0], low), end=held(rows[1], end))


def recording(rng, beats=400, lost=0):
    e, x = rng.normal(size=beats + 200), np.zeros(beats + 200)
    for i in range(1, len(x)):
        x[i] = .7 * x[i - 1] + 30 * np.sqrt(1 - .49) * e[i]
    rr = 900 + x[200:] + 20 * np.sin(np.arange(beats) / 4 + rng.uniform(0, 6))
    if lost:
        at = rng.choice(np.arange(5, beats - 5), lost, replace=False)
        rr[at] *= rng.choice([.6, 1.6], lost)
    return rr


def heart(rng, lost=0):
    rr = recording(rng, lost=lost)
    row = ask(pl.DataFrame(dict(who=["P"] * len(rr), day=[1] * len(rr), beat=np.arange(len(rr)), rr=rr)), method="heart_variability", interval="rr", recording="day", beat="beat")["tables"][0]["rows"][0]
    true = np.sqrt(2 * 900 * .3 + 20 ** 2 * (1 - np.cos(.25)))
    return dict(rmssd=held(row[:8], true))


def precision(rng):
    n, g = 60, np.repeat(["A", "B"], 30)
    se, x = np.exp(rng.uniform(np.log(.5), np.log(4), n)), rng.normal(size=n)
    y = 10 + 1.5 * (g == "B") + .8 * x + rng.normal(0, 1, n) + rng.normal(0, se)
    rows = ask(pl.DataFrame(dict(who=np.arange(n).astype(str), y=y, se=se, g=g, x=x)), method="weighted", outcome="y", standard_error="se", terms=["g", "x"])["tables"][0]["rows"]
    return dict(group=held(rows[0][:4], 1.5), slope=held(rows[1][:4], .8))


def holes(rng):
    n = 120
    z = rng.normal(size=n)
    x = .5 * z + rng.normal(0, .9, n)
    y = 1 + .6 * x + .4 * z + rng.normal(size=n)
    gone = rng.random(n) < 1 / (1 + np.exp(2.4 - 1.2 * y))
    frame = pl.DataFrame(dict(who=np.arange(n).astype(str), y=y, x=[None if m else v for m, v in zip(gone, x)], z=z))
    out = ask(frame, method="imputed", outcome="y", terms=["x", "z"], seed=int(rng.integers(2**31)))["tables"]
    return dict(x=held(out[0]["rows"][0][:4], .6), z=held(out[0]["rows"][1][:4], .4))


def wander(rng, rho, jump, trend=False, n=60):
    e = rng.normal(size=n)
    for i in range(1, n):
        e[i] = rho * e[i - 1] + np.sqrt(1 - rho ** 2) * e[i]
    at = int(rng.integers(15, 46))
    y = 5 + e + jump * (np.arange(n) >= at)
    out = ask(pl.DataFrame(dict(t=np.arange(n, dtype=float), y=y)), method="change_point", outcome="y", time="t", draws=999, steady_trend=trend, seed=int(rng.integers(2**31)))["tables"]
    claimed = out[0]["rows"][0][0] < .05
    if not jump:
        return dict(false_alarm=claimed)
    # The set is only shown when a change is claimed, so its coverage is counted there; a miss of the change counts against `found` alone.
    return dict(found=claimed, set_wrong=claimed and not out[1]["rows"][0][1] <= at <= out[1]["rows"][0][2])


def control(rng, hidden):
    n = 80
    u = rng.normal(size=n)
    x = hidden * u + rng.normal(size=n)
    y, c = 2 + .5 * x + hidden * u + rng.normal(size=n), 1 + hidden * u + rng.normal(size=n)
    out = ask(pl.DataFrame(dict(who=np.arange(n).astype(str), y=y, c=c, x=x)), method="negative_control", outcome="y", control_outcome="c", exposure="x", control_cannot_be_affected=True, same_hidden_bias=True)["tables"]
    row = out[0]["rows"][1]
    return dict(corrected=held(out[1]["rows"][0][:3], .5), flagged=row[2] > 0 or row[3] < 0)


MECHANISMS = dict(lift=lift, work=work, heart=heart, heart_lost=lambda g: heart(g, 8), precision=precision, holes=holes, still_0=lambda g: wander(g, 0, 0), still_4=lambda g: wander(g, .4, 0),
                  still_7=lambda g: wander(g, .7, 0), still_trend=lambda g: wander(g, .4, 0, True), jump=lambda g: wander(g, .3, 2.5), control_clean=lambda g: control(g, 0), control_hidden=lambda g: control(g, 1))


def study(name, phase, start, count):
    out, refused = [], 0
    for i in range(start, start + count):
        try:
            out.append(MECHANISMS[name](np.random.Generator(np.random.PCG64(FIRST[phase] + i))))
        except Refusal:
            refused += 1
    return dict(mechanism=name, phase=phase, start=start, count=count, refused=refused, rows=out)


if __name__ == "__main__":
    if sys.argv[1] == "summary":
        parts = [json.loads(line) for name in sys.argv[2:] for line in open(name, encoding="utf8")]
        for m in dict.fromkeys(p["mechanism"] for p in parts):
            print(json.dumps(summary([p for p in parts if p["mechanism"] == m])))
    else:
        print(json.dumps(study(sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))))
