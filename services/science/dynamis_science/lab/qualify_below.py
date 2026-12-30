"""Can the chance of being below usual be repaired? ``python -m dynamis_science.lab.qualify_below develop|holdout out.json [squads]``

Two estimands, both on one future day under one plan, for each athlete of a squad:

``level``  the athlete's underlying level is more than m% under the mean of their recorded tests;
``test``   one new measured test is. Only this one can ever be checked on real athletes.

Methods: ``current`` is the squad model as shipped. ``shared drift`` lets the squad estimate one drift ratio together.
References that need no model, fixed on development seeds: ``own past``, the share of the athlete's own tests under
the same line, shrunk to the development rate; ``base rate``, that rate alone.

The data come from a simulator that is not the one that showed the failure, with cases outside the model's assumptions.
RULE was fixed before the holdout seeds were run. Development and holdout seeds never overlap.
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

from . import pool, response, simulate
from .response import Series, component, fit

SEEDS = dict(develop=50_000, holdout=90_000)
ATHLETES, WEEKS, AHEAD, DRAWS, NODES = 12, 28, 14, 1500, 120   # nodes per athlete: a third of the product's 400, for speed; chances move by about 0.01
MARGINS = (1, 2, 5)
PLANS = dict(usual=dict(), more=dict(volume=1.2), heavy=dict(volume=1.5), lighter=dict(taper_days=10, taper_cut=0.5))
CASES = {   # what is true; drift is variance per day relative to noise variance
    "as assumed, no drift": {}, "as assumed, drift 0.01": dict(drift=0.01), "as assumed, drift 0.05": dict(drift=0.05),
    "nobody responds": dict(respond=0.0), "nobody responds, drift 0.02": dict(respond=0.0, drift=0.02),
    "heavy-tailed tests": dict(noise="t"), "good and bad spells": dict(noise="ar"), "saturating response": dict(shape="saturating"),
    "a lasting drop": dict(drop=0.04), "drift differs by athlete": dict(drift="mixed"), "weekly tests": dict(every=7), "large fatigue": dict(fatigue=-0.45),
}
RULE = dict(events=50, gap=0.02, gap_case=0.05, ratio=(0.8, 1.25), brier="lower than both references, 95% interval by squad excludes zero")


def squad(rng, drift=0.0, respond=0.8, noise="normal", shape="linear", drop=0.0, every=4, fatigue=-0.20):
    """Training, tests and the noise-free truth for twelve athletes."""
    out, days = [], WEEKS * 7
    for _ in range(ATHLETES):
        wave = np.repeat(np.clip(1 + 0.35 * np.sin(np.arange(WEEKS) * 2 * np.pi / rng.integers(4, 9) + rng.uniform(0, 6)) + rng.normal(0, 0.12, WEEKS), 0.3, 2), 7)
        on = np.tile(rng.permutation([1.3, 1.0, 1.6, 0.8, 1.2, 0, 0]), WEEKS)
        dose = 300 * wave * on * np.clip(rng.normal(1, 0.1, days), 0, 2) * (rng.random(days) > 0.05)
        level, cv, tau = rng.normal(38, 4), rng.uniform(0.02, 0.045), np.array([rng.lognormal(np.log(40), 0.25), rng.lognormal(np.log(8), 0.25)])
        effect = np.array([rng.normal(0.2, 0.06), rng.normal(fatigue, 0.06)]) if rng.random() < respond else np.zeros(2)
        lam = rng.choice([0, 0, 0.01, 0.05]) if drift == "mixed" else drift
        walk = np.cumsum(rng.normal(0, 1, days + AHEAD + 1)) * cv * np.sqrt(lam)
        if drop and rng.random() < 0.4:
            walk[rng.integers(days - 56, days):] -= drop
        day = np.arange(rng.integers(3, 7), days, every)
        if noise == "t":
            e = rng.standard_t(3, len(day) + 1) / np.sqrt(3)
        elif noise == "ar":
            e = rng.standard_normal(len(day) + 1)
            for k in range(1, len(e)):
                e[k] = 0.6 * e[k - 1] + 0.8 * e[k]
        else:
            e = rng.standard_normal(len(day) + 1)
        habit = dose[:28].mean()

        def truth(path, at, level=level, habit=habit, effect=effect, tau=tau, walk=walk):   # bound now: called after the loop has moved on
            x = path / habit - 1
            if shape == "saturating":
                x = np.tanh(1.2 * x) / 1.2
            return level * (1 + component(x, tau)[at] @ effect + walk[at])
        out.append(dict(dose=dose, habit=habit, day=day, y=truth(dose, day) + level * cv * e[:-1], truth=truth, slip=level * cv * e[-1]))
    return out


def shared_drift(posteriors):
    """One drift ratio for the squad: each athlete's grid is reweighted by what the others' tests say about it."""
    lams = np.unique(posteriors[0].lam)
    each = np.array([[np.log(p.weight[p.lam == v].sum() + 1e-300) for v in lams] for p in posteriors])   # flat prior over the grid
    total = each.sum(axis=0)
    out = []
    for p, own in zip(posteriors, each):
        bonus = total - own
        q = replace(p, log_prior=p.log_prior + (bonus - bonus.max())[np.searchsorted(lams, p.lam)])
        out.append(q)
    return out


def one(job) -> list[dict]:
    case, seed = job
    people = squad(np.random.default_rng([seed, list(CASES).index(case)]), **CASES[case])
    fits = [fit(Series(a["dose"] / a["habit"] - 1, a["day"], a["y"])) for a in people]
    usual, rows = np.array([a["y"].mean() for a in people]), []
    now, ways = WEEKS * 7, dict(current=fits, **{"shared drift": shared_drift(fits)})
    joined = {name: pool.join(ps, usual, DRAWS, seed, nodes=NODES) for name, ps in ways.items()}
    thin = [name for name, (found, _) in joined.items() if found["effective"] < pool.MIN_EFFECTIVE]
    if thin:   # the product refuses these squads, so they give no chances to check; both methods are scored on the same squads
        return [dict(case=case, squad=seed, refused=thin, effective=[found["effective"] for found, _ in joined.values()])]
    drawn = {name: d for name, (_, d) in joined.items()}
    for i, a in enumerate(people):
        week = simulate.usual_week(a["dose"], 0)
        plans = [simulate.block(n, week, AHEAD, 0, **k) for n, k in PLANS.items()]
        paths = {name: simulate.run(d[i], plans, a["habit"], seed + i) for name, d in drawn.items()}
        for p in plans:
            real = float(a["truth"](np.r_[a["dose"], p.dose], np.array([now + AHEAD]))[0])
            row = dict(case=case, squad=seed, plan=p.name, z={}, chance={}, fell={}, own={})
            for m in MARGINS:
                line = usual[i] * (1 - m / 100)
                row["fell"][f"level {m}"], row["fell"][f"test {m}"] = real < line, real + a["slip"] < line
                row["own"][str(m)] = [int((a["y"] < line).sum()), len(a["y"])]
                for name, x in paths.items():
                    row["chance"][f"{name}|level {m}"] = float((x[p.name][-1] < line).mean())
                    row["chance"][f"{name}|test {m}"] = float((x[p.name][-1] + x["noise"][-1] < line).mean())
            for name, x in paths.items():
                v = x[p.name][-1]
                row["z"][name] = [float((real - v.mean()) / v.std()), float((real - v.mean()) / usual[i]), float(v.std() / usual[i])]
            rows.append(row)
    return rows


def _by_squad(rows, value) -> tuple[float, float, float]:
    """Mean and a 95% interval that treats the squad, not the athlete or the plan, as the independent unit."""
    ids = np.array([f"{r['case']}{r['squad']}" for r in rows])
    means = np.array([value[ids == k].mean() for k in np.unique(ids)])
    reach = 1.96 * means.std(ddof=1) / np.sqrt(len(means)) if len(means) > 1 else np.inf
    return float(means.mean()), float(means.mean() - reach), float(means.mean() + reach)


def score(rows, rates) -> dict:
    out = {}
    for kind in ("level", "test"):
        for m in MARGINS:
            key, fell = f"{kind} {m}", np.array([r["fell"][f"{kind} {m}"] for r in rows], float)
            rate = rates.get(key, fell.mean())
            own = np.array([(r["own"][str(m)][0] + 5 * rate) / (r["own"][str(m)][1] + 5) for r in rows])
            cell = dict(events=int(fell.sum()), happened=fell.mean(), methods={})
            for name in ("current", "shared drift", "own past", "base rate"):
                p = own if name == "own past" else np.full(len(rows), rate) if name == "base rate" else np.array([r["chance"][f"{name}|{key}"] for r in rows])
                gap = _by_squad(rows, p - fell)
                cell["methods"][name] = dict(stated=p.mean(), gap=gap, brier=np.mean((p - fell) ** 2),
                    reliability=[[float(p[b].mean()), float(fell[b].mean()), int(b.sum())] for lo, hi in ((0, .05), (.05, .2), (.2, .4), (.4, .7), (.7, 1.01)) if (b := (p >= lo) & (p < hi)).any()],
                    **{f"beats {ref}": _by_squad(rows, (q - fell) ** 2 - (p - fell) ** 2) for ref, q in (("own past", own), ("base rate", np.full(len(rows), rate))) if name in ("current", "shared drift")})
            out[key] = cell
    return out


def verdict(total, cases) -> dict:
    """RULE applied to every method and estimand; ``passes`` needs all of it."""
    out = {}
    for key, cell in total.items():
        for name in ("current", "shared drift"):
            m = cell["methods"][name]
            fails = []
            if cell["events"] < RULE["events"]:
                fails.append(f"only {cell['events']} events")
            if abs(m["gap"][0]) > RULE["gap"]:
                fails.append(f"stated minus happened {m['gap'][0]:+.3f}")
            if not RULE["ratio"][0] <= m["stated"] / max(cell["happened"], 1e-9) <= RULE["ratio"][1]:
                fails.append(f"stated/happened {m['stated'] / max(cell['happened'], 1e-9):.2f}")
            fails += [f"not better than {r}" for r in ("own past", "base rate") if m[f"beats {r}"][1] <= 0]
            fails += [f"{c}: {g:+.3f}" for c, t in cases.items() if abs(g := t[key]["methods"][name]["gap"][0]) > RULE["gap_case"]]
            out[f"{name}|{key}"] = dict(passes=not fails, fails=fails)
    return out


def main(argv: list[str]) -> int:
    stage, path, count = argv[0], argv[1], int(argv[2]) if len(argv) > 2 else 8
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    began, jobs = time.time(), [(c, SEEDS[stage] + s) for c in CASES for s in range(count)]
    with ProcessPoolExecutor(min(3, os.cpu_count() or 1)) as workers:
        rows = [r for part in workers.map(one, jobs) for r in part]
    refused, rows = [r for r in rows if "refused" in r], [r for r in rows if "refused" not in r]
    rates = json.loads(open(argv[3], encoding="utf-8").read())["rates"] if stage == "holdout" else {
        f"{k} {m}": float(np.mean([r["fell"][f"{k} {m}"] for r in rows])) for k in ("level", "test") for m in MARGINS}
    total, cases = score(rows, rates), {c: score(part, rates) for c in CASES if (part := [r for r in rows if r["case"] == c])}
    spread = {c: {n: dict(z_mean=float(np.mean([r["z"][n][0] for r in part])), z_sd=float(np.std([r["z"][n][0] for r in part])), error_percent=100 * float(np.sqrt(np.mean([r["z"][n][1] ** 2 for r in part]))),
                          stated_sd_percent=100 * float(np.mean([r["z"][n][2] for r in part]))) for n in ("current", "shared drift")} for c in CASES if (part := [r for r in rows if r["case"] == c])}
    report = dict(stage=stage, seeds=[SEEDS[stage], SEEDS[stage] + count - 1], squads_per_case=count, athletes=ATHLETES, days_ahead=AHEAD, squads_refused=len(refused), refused=refused, rule=RULE, rates=rates, model=response.VERSION,
                  squad_model=pool.VERSION, simulator=simulate.VERSION, seconds=round(time.time() - began), verdict=verdict(total, cases), spread=spread, total=total, cases=cases)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(json.loads(json.dumps(report, default=float), parse_float=lambda x: float(f"{float(x):.5g}")), handle, indent=1)
    print(stage, count, "squads a case,", report["seconds"], "s, refused:", [(r["case"], r["refused"], [round(e) for e in r["effective"]]) for r in refused])
    for c, s in spread.items():
        print(f"{c:30s}", *(f"| {n}: z {v['z_mean']:+.2f} sd {v['z_sd']:.2f} rmse {v['error_percent']:.2f}% stated {v['stated_sd_percent']:.2f}%" for n, v in s.items()))
    for key, cell in total.items():
        print(key, "events", cell["events"], f"happened {cell['happened']:.3f}", *(f"| {n} {m['stated']:.3f} brier {m['brier']:.4f}" for n, m in cell["methods"].items()))
    for key, v in report["verdict"].items():
        print("PASS" if v["passes"] else "FAIL", key, "; ".join(v["fails"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
