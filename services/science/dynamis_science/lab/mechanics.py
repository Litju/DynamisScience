"""Synthetic replicated pulse study. No adaptation model or prescription."""
from math import pi
from random import Random
from statistics import fmean, stdev

from .observations import finite, trace


def evaluate(mean, sd, seed, n, repetitions, rho):
    # Exchangeable peaks via a shared session shock, using common draws across designs.
    rng = Random(seed)
    scale = .4/pi  # exact integral of a 0.2 s half-sine per N
    samples = []
    for _ in range(n):
        shared = rng.gauss(0, 1)
        shocks = [rho**.5*shared+(1-rho)**.5*rng.gauss(0, 1) for _ in range(6)]
        samples.append(scale*sum(mean+sd*z for z in shocks[:repetitions]))
    samples.sort()
    return dict(mean_ns=fmean(samples), mcse_ns=stdev(samples)/n**.5,
                lower_tail_ns=fmean(samples[:n//10]), draws=n)


def compare(twin, budget, seed, *, rho=.5, n=500):
    if (twin.get("model") != "synthetic-ou/1" or type(budget) is not int or not 1 <= budget <= 6
            or not finite(rho) or not 0 <= rho <= 1 or type(n) is not int or not 100 <= n <= 10000 or n%10):
        raise ValueError("Require a compatible twin, feasible pulse count, correlation and draw budget.")
    p = twin["forecast"]["force"]
    if p["unit"] != "N" or not finite(p["mean"]) or not finite(p["variance"]) or p["variance"] <= 0:
        raise ValueError("Require a finite peak force prediction in N.")
    mean, sd = p["mean"], p["variance"]**.5
    if mean < 8*sd:
        raise ValueError("Peak force outside synthetic pulse support.")
    designs = [dict(repetitions=k, **evaluate(mean, sd, seed, n, k, rho)) for k in range(1, budget+1)]
    for d in designs:
        d["pareto"] = not any(o["repetitions"] < d["repetitions"] and
                              o["lower_tail_ns"] >= d["lower_tail_ns"] for o in designs)
    best = max(designs, key=lambda d: d["lower_tail_ns"])["repetitions"]
    return dict(origin="SIMULATED", model="half-sine/1", pulse=trace(mean), correlation=rho,
                designs=designs, seed=seed, max_tail_count=best, confirmation_seed=seed+1,
                confirmation=evaluate(mean, sd, seed+1, n, best, rho),
                limits="Lowest decile of signed impulse under assumed session correlation. No adaptation or training advice.")
