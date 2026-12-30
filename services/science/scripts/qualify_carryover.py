"""Prespecified balanced crossover sensitivity, docs/lab/residual-carryover-protocol.md."""
from itertools import product
import json
from math import fsum, sqrt
from statistics import NormalDist

import numpy as np
from dynamis_stats.research import provider

from dynamis_science.lab.experiment import shifted_posterior


def study(world, shifts, panels=512):
    kernel = provider("research.crossover", "normal-hierarchy/v1", "N")
    quantile = NormalDist().inv_cdf(.975)
    counts = [0, 0, 0]
    max_error = 0.
    first = 994100+1000*world

    def refit(data):
        return kernel(data, tau=3., prior_sd=5.)

    for seed in range(first, first+panels):
        rng = np.random.default_rng(seed)
        truth = rng.normal(0, 5)
        rows, diffs = [], []
        for i in range(12):
            effect = rng.normal(truth, 3)
            a, b = rng.normal(100, 2, 2)
            b += effect
            order = "AB" if i < 6 else "BA"
            x, y = (a, b+shifts[0]) if i < 6 else (b, a+shifts[1])
            rows.append([f"P{i}", order, order, float(x), float(y), sqrt(8)])
            diffs.append(y-x if i < 6 else x-y)

        def evaluate(u, v):
            _, _, mu, low, high = shifted_posterior(rows, refit, u, v)
            variance = 1/(12/17+1/25)
            expected = variance*(fsum(diffs)-6*u+6*v)/17
            half = quantile*sqrt(variance)
            nonlocal max_error
            max_error = max(max_error, abs(expected-mu), abs(low-expected+half), abs(high-expected-half))
            assert max_error < 1e-10 and low < mu < high
            return low, high

        corners = [evaluate(x, y) for x, y in product((-2, 2), repeat=2)]
        limits = min(lo for lo, _ in corners), max(hi for _, hi in corners)
        for i, (lo, hi) in enumerate((evaluate(0, 0), evaluate(*shifts), limits)):
            counts[i] += int(lo <= truth <= hi)
    return dict(first=first, shifts=shifts, completed=panels, nominal=counts[0], corrected=counts[1],
                envelope=counts[2], max_error=max_error)


if __name__ == "__main__":
    for index, pair in enumerate(((0, 0), (2, -2), (2, 2), (5, -5))):
        print(json.dumps(study(index, pair)), flush=True)
