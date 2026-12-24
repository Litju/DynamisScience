"""How often is the lab right when the truth is known? Run ``python -m dynamis_science.lab.qualify out.json``.

Each case simulates many athletes, calibrates them exactly as the product does and checks two things:
how often the training-signal gate opens, and how often scenario contrasts cover the true contrast.
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import response, simulate
from .response import LOAD_FREE, Series, component, fit
from .synthetic import WAVE

SD, LEVEL, HORIZON = 1.1, 38.0, 42
CASES = {  # effect (fitness, fatigue) in cm per doubling of dose; tau in days; drift variance per day relative to noise variance
    "no effect": dict(effect=(0, 0)), "no effect, slow drift": dict(effect=(0, 0), drift=0.02),
    "no effect, fast drift": dict(effect=(0, 0), drift=0.1), "small effect": dict(effect=(3, -2.5)),
    "moderate effect": dict(effect=(6, -5)), "large effect": dict(effect=(9, -7.5)),
    "large effect, drift": dict(effect=(9, -7.5), drift=0.02), "large effect, weekly tests": dict(effect=(9, -7.5), every=7),
    "large effect, 16 weeks": dict(effect=(9, -7.5), weeks=16), "large effect, slower athlete": dict(effect=(9, -7.5), tau=(60, 14)),
    "large effect, faster athlete": dict(effect=(9, -7.5), tau=(25, 5)),
}


def athlete(rng, effect, tau=(38, 8), drift=0.0, every=4, weeks=30) -> Series:
    days = weeks * 7
    dose = np.zeros(days)
    for d in range(days):
        if d % 7 in (0, 2, 4) and rng.random() > 0.04:
            dose[d] = WAVE[(d // 7) % len(WAVE)] * rng.normal(1, 0.08)
    x = dose / dose[:28].mean() - 1
    F, G = component(x, np.array(tau, float)).T
    walk = np.cumsum(rng.normal(0, SD * np.sqrt(drift), days + 1))
    day = np.arange(3, days, every)
    return Series(x, day, LEVEL + effect[0] * F[day] + effect[1] * G[day] + walk[day] + rng.normal(0, SD, len(day)))


def one(job) -> dict:
    case, seed = job
    spec = CASES[case]
    series = athlete(np.random.default_rng([seed, 77]), **spec)
    gate = response.support(response.validate(series, ("fitness_fatigue", *LOAD_FREE), steps=1), "fitness_fatigue")
    draws = simulate.draw(fit(series), 2000, seed)
    week = simulate.even_week(7)
    plans = [simulate.block("Hold", week, HORIZON), simulate.block("Taper", week, HORIZON, taper_days=14, taper_cut=0.5),
             simulate.block("Build", week, HORIZON, volume=1.3)]
    paths = simulate.run(draws, plans, 1.0, seed)
    at = [component(np.r_[series.dose, np.array(p.dose) - 1], np.array(spec.get("tau", (38, 8)), float))[-1] @ spec["effect"] for p in plans]
    out = dict(case=case, seed=seed, supported=gate["supported"], coverage80=gate["coverage80"])
    for plan, value in zip(plans[1:], at[1:]):
        delta, truth = paths[plan.name][-1] - paths["Hold"][-1], value - at[0]
        q = np.quantile(delta, [0.025, 0.1, 0.9, 0.975])
        out[plan.name] = dict(truth=truth, mean=delta.mean(), in95=bool(q[0] <= truth <= q[3]), in80=bool(q[1] <= truth <= q[2]))
    return out


def study(athletes: int, workers: int) -> dict:
    jobs = [(c, s) for c in CASES for s in range(athletes)]
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(one, jobs, chunksize=4))
    out = {}
    for case in CASES:
        mine = [r for r in rows if r["case"] == case]
        passed = [r for r in mine if r["supported"]]
        cell = dict(gate_opens=np.mean([r["supported"] for r in mine]), forecast_coverage80=np.mean([r["coverage80"] for r in mine]))
        for name in ("Taper", "Build"):
            for label, group in (("all", mine), ("gate_open", passed)):
                if group:
                    get = lambda k: np.array([r[name][k] for r in group])  # noqa: E731
                    cell[f"{name}_{label}"] = dict(athletes=len(group), truth=get("truth").mean(), bias=(get("mean") - get("truth")).mean(),
                                                   coverage95=get("in95").mean(), coverage80=get("in80").mean())
        out[case] = json.loads(json.dumps(cell, default=float))
    return out


if __name__ == "__main__":
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    began = time.time()
    found = study(count, min(3, os.cpu_count() or 1))
    report = dict(model=response.VERSION, simulator=simulate.VERSION, athletes_per_case=count, noise_sd=SD, cases=CASES, results=found,
                  seconds=round(time.time() - began))
    with open(sys.argv[1], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    for case, cell in found.items():
        print(f"{case:32s} gate {cell['gate_opens']:.2f} cov80 {cell['forecast_coverage80']:.2f}", *(
            f"| {k} n{v['athletes']} truth {v['truth']:+.2f} bias {v['bias']:+.2f} c95 {v['coverage95']:.2f} c80 {v['coverage80']:.2f}"
            for k, v in cell.items() if isinstance(v, dict)))
