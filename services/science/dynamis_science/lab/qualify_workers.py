"""How often are the Julia and R methods right when the truth is known? ``python -m dynamis_science.lab.qualify_workers out.json [repeats]``

Cases were fixed before the run, and include data the model does not assume.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import engines, methods
from .response import Refusal

SEED = 700_000
SERIES = {  # drift variance per day (test variance is 1), and what breaks the model
    "no drift": dict(drift=0), "slow drift": dict(drift=0.02), "fast drift": dict(drift=0.1), "heavy-tailed tests": dict(drift=0.02, tails=True),
    "a step halfway": dict(drift=0, step=4), "steady trend": dict(drift=0, trend=0.03),
}
GROUPS = {  # athletes, tests each, SD of individual slopes, whether the fitted model has them, share missing
    "no effect, 8 athletes": dict(m=8, slope=0), "effect, 8 athletes": dict(m=8, slope=0.3), "effect, 20 athletes, 30% missing": dict(m=20, slope=0.3, missing=0.3),
    "individual slopes, fitted": dict(m=20, slope=0.3, varies=0.3, fit=True), "individual slopes, ignored": dict(m=20, slope=0.3, varies=0.3),
    "serially related tests, ignored": dict(m=20, slope=0, serial=0.7), "serially related tests, fitted": dict(m=20, slope=0, serial=0.7, fit_serial=True),
}


def one(job) -> dict:
    kind, case, seed = job
    rng = np.random.default_rng([SEED, seed, len(case)])
    try:
        if kind == "state_space":
            c = SERIES[case]
            days = np.arange(228)
            level = 40 + np.r_[0, np.cumsum(rng.normal(0, np.sqrt(c["drift"]), 227))] + c.get("step", 0) * (days > 100) + c.get("trend", 0) * days
            e = rng.standard_t(3, 228) / np.sqrt(3) if c.get("tails") else rng.normal(size=228)
            t = np.sort(np.r_[0, 199, rng.choice(np.arange(1, 199), 38, False)])
            ahead = np.array([206, 227])
            out, proof = methods.state_space(t, (level + e)[t], ahead)
            inside = lambda q, y: ((q[:, 0] <= y) & (y <= q[:, 4])).tolist()  # noqa: E731
            return dict(kind=kind, case=case, latent95=inside(out["forecast_latent"], level[ahead]), test95=inside(out["forecast_test"], (level + e)[ahead]),
                        width=(out["forecast_test"][:, 4] - out["forecast_test"][:, 0]).tolist(), **proof["measured"])
        c = GROUPS[case]
        g, t = np.repeat(np.arange(c["m"]), 8), np.tile(np.arange(8.0), c["m"])
        e = rng.normal(size=(c["m"], 8))
        if rho := c.get("serial", 0):
            for i in range(1, 8):
                e[:, i] = rho * e[:, i - 1] + np.sqrt(1 - rho**2) * e[:, i]
        y = 30 + (c["slope"] + rng.normal(0, c.get("varies", 0), c["m"]))[g] * t + rng.normal(0, 2, c["m"])[g] + e.ravel()
        keep = rng.random(len(y)) >= c.get("missing", 0)
        out, proof = methods.mixed_model(y[keep], np.c_[np.ones(len(y)), t][keep], g[keep], t[keep], random_slope=c.get("fit", False), serial=c.get("fit_serial", False))
        return dict(kind=kind, case=case, slope95=[bool(out["low"][1] <= c["slope"] <= out["high"][1])], bias=[out["estimate"][1] - c["slope"]], **proof["measured"])
    except Refusal as error:
        return dict(kind=kind, case=case, refused=str(error))


if __name__ == "__main__":
    repeats = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    jobs = [(k, c, s) for k, cases in (("state_space", SERIES), ("mixed_model", GROUPS)) for c in cases for s in range(repeats)]
    with ProcessPoolExecutor(3) as pool:
        rows = list(pool.map(one, jobs, chunksize=4))
    report = dict(repeats=repeats, engines=engines.status(), cases=[])
    for kind, case in dict.fromkeys(j[:2] for j in jobs):
        mine = [r for r in rows if (r["kind"], r["case"]) == (kind, case)]
        done = [r for r in mine if "refused" not in r]
        cell = dict(method=kind, case=case, refused=len(mine) - len(done), seconds_median=float(np.median([r["seconds"] for r in done])), peak_mb=max(r["peak_mb"] for r in done))
        cell |= {k: float(np.mean([v for r in done for v in r[k]])) for k in ("latent95", "test95", "width", "slope95", "bias") if k in done[0]}
        report["cases"].append(cell)
        print({k: round(v, 3) if isinstance(v, float) else v for k, v in cell.items()})
    for s in report["engines"]:
        s.pop("path", None)
    with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, indent=1)
