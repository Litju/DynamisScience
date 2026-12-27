"""Disjoint synthetic recovery and stress studies. See RES-1077 and RES-1079 for prior screens."""
from __future__ import annotations

import json
from math import exp, sqrt
from statistics import fmean, stdev

import numpy as np

from dynamis_stats.research import provider
from dynamis_science.lab.dynamic import exposure_filter

N = 256


def trajectory(seed, stress, *, screen=False):
    rng = np.random.Generator(np.random.PCG64(seed))
    beta, x = rng.normal(size=2)
    a = exp(-1/3)
    noise = 3 if stress else 1
    data = []
    for day in range(24):
        dose = day % 3
        data.append((day, day, "force", float(x+rng.normal(0,noise*.5)), .5))
        data.append((day, day, "velocity", float(x+rng.normal(0,noise*.8)), .8))
        data.append((day, day, "dose", dose, None))
        x = a*(x+beta*dose) + rng.normal(0,sqrt(1-a*a))
    future = float(x + rng.normal(0,noise*.5))
    score = provider("research.logscore", "normal/v1", "1")
    results = {}
    for variant in ("force", "combined"):
        observed = [row for row in data if variant == "combined" or row[2] != "velocity"]
        fit = exposure_filter(observed,24,3,1)
        b, state = fit["coefficient"], fit["latent"]
        var = state["variance"] + .25
        radius = 1.959963984540054*sqrt(var)
        error = state["mean"]-future
        results[variant] = dict(bias=float(b["mean"]-beta), coefficient=bool(b["low"] <= beta <= b["high"]),
                                forecast=abs(error)<=radius, width=2*radius, squared_error=error**2,
                                nll=score(future,state["mean"],var))
        if screen:
            from dynamis_science.lab.dynamic import innovation_check
            check = innovation_check(fit["history"])
            results[variant].update(compatible=check["compatible"], nis=check["nis"],
                                    lag_one=check["lag_one"], pit_mean=fmean(check["pit"]))
    return results


def contrast(seed, stress):
    rng = np.random.Generator(np.random.PCG64(seed))
    rows = []
    for group, count in enumerate((10,30)):
        for treatment, size in enumerate((40-count,count)):
            cause = np.zeros(size)
            if stress:
                cause[:round(size*(.8 if treatment else .2))] = 1
                rng.shuffle(cause)
            y = group*5+2*treatment+3*cause+rng.normal(0,2,size)
            for value in y:
                rows.append((str(len(rows)),str(group),treatment,float(value)))
    fit = provider("research.standardize","fixed-strata/v1","N")(rows,bias_bound=1.8)
    control, treated = [fmean(y for _,_,arm,y in rows if arm==j) for j in (0,1)]
    return dict(bias=fit["estimate"]-2, unadjusted_bias=treated-control-2,
                coverage=fit["interval"][0]<=2<=fit["interval"][1],
                sensitivity=fit["sensitivity"][0]<=2<=fit["sensitivity"][1])


def summarize(rows, keys):
    out = {key:fmean(row[key] for row in rows) for key in rows[0]}
    if "squared_error" in out:
        out["rmse"] = sqrt(out.pop("squared_error"))
    out["passed"] = len(rows) == N and abs(out["bias"])<.15 and all(.90<=out[key]<=.99 for key in keys)
    return out


def evaluate():
    summary, results = {}, {}
    for method, first in ((trajectory,712000),(contrast,714000)):
        for stress in (False,True):
            name = method.__name__ + ("_stress" if stress else "_reference")
            complete = []
            results[name] = {}
            for seed in range(first+1000*stress,first+1000*stress+N):
                try:
                    record = method(seed, stress)
                    complete.append(record)
                except (ValueError, ArithmeticError, ImportError) as error:
                    record = dict(refused=str(error))
                results[name][str(seed)] = record
            report = summary[name] = dict(complete=len(complete),refused=N-len(complete))
            if not complete:
                continue
            if method is trajectory:
                for variant in ("force","combined"):
                    report[variant] = summarize([row[variant] for row in complete], ("coefficient","forecast"))
                paired = [row["combined"]["nll"]-row["force"]["nll"] for row in complete]
                report["delta_nll"] = fmean(paired)
                report["paired_se"] = stdev(paired)/sqrt(len(paired)) if len(paired)>1 else None
            else:
                report.update(summarize(complete, ("coverage",)))
    return dict(summary=summary, records=results)


if __name__ == "__main__":
    print(json.dumps(evaluate(), allow_nan=False, sort_keys=True))
