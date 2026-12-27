"""Synthetic replicated pulse study. No adaptation model or prescription."""
from math import pi
from random import Random
from statistics import NormalDist, fmean, stdev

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


def tail_sensitivity(mean, sd, repetitions, rho):
    """Exact bottom-decile mean of an exchangeable Gaussian sum, at fixed design."""
    law = NormalDist()
    penalty = law.pdf(law.inv_cdf(.1)) / .1
    return [dict(correlation=r, lower_tail_ns=.4/pi * (
        repetitions*mean - penalty*sd*(repetitions*(1+(repetitions-1)*r))**.5))
        for r in sorted({0., rho, 1.})]


def compare(twin, budget, seed, *, rho=.5, n=500, sensitivity=False, impulse_cap=None):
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
    result = dict(origin="SIMULATED", model="half-sine/1", pulse=trace(mean), correlation=rho,
                designs=designs, seed=seed, max_tail_count=best, confirmation_seed=seed+1,
                confirmation=evaluate(mean, sd, seed+1, n, best, rho),
                limits="Lowest decile of signed impulse under assumed session correlation. No adaptation or training advice.")
    if sensitivity:
        result["fixed_design_sensitivity"] = tail_sensitivity(mean, sd, best, rho)
    if impulse_cap is not None:
        if not finite(impulse_cap) or impulse_cap <= 0:
            raise ValueError("Specify a positive upper impulse limit in N·s.")
        # Exchangeable Gaussian sum variance grows monotonically in correlation.
        # Both the upper quantile and the adverse lower-tail loss peak at rho=1.
        options = []
        for count in range(1,budget+1):
            high = count*.4/pi*(mean + NormalDist().inv_cdf(.95)*sd)
            worst = tail_sensitivity(mean,sd,count,rho)[-1]["lower_tail_ns"]
            options.append(dict(count=count, upper95_ns=high, feasible=high <= impulse_cap,
                                worst_lower_tail_ns=worst))
        eligible = [option for option in options if option["feasible"]]
        if not eligible:
            raise ValueError("No count satisfies the 95th percentile impulse cap across correlations 0 to 1.")
        chosen = max(eligible,key=lambda item:item["worst_lower_tail_ns"])["count"]
        result["robust"] = dict(cap_ns=impulse_cap, options=options, count=chosen, correlation_range=[0,1],
                                confirmation_seed=seed+5, confirmation=evaluate(mean,sd,seed+5,n,chosen,1.),
                                interpretation="Modelled 95th percentile constraint, not a hard maximum.")
    return result
