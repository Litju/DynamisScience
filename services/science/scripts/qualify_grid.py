"""RES-1078 conditional-grid-protocol.md. Print one compact receipt per world."""
import json

import numpy as np
from scipy.stats import binomtest

from dynamis_science.lab.multimodal import band, gaussian_band


def panel(world, seed):
    rng = np.random.default_rng(seed)
    phase = np.linspace(0, 2*np.pi, 101)
    if world == 0:
        groups = [rng.normal(size=(10, 3)) @ np.stack([np.ones(101), np.sin(phase), np.cos(phase)])]
    else:
        groups = [rng.normal(size=(10, 101))]
        if world == 2:
            groups.append(2*rng.normal(size=(16, 101)))
        if world == 3:
            groups = [np.exp(groups[0])-np.exp(.5)]
    for fit in (band(groups, 1000, np.random.default_rng(seed+100000)), gaussian_band(groups)):
        _, lo, hi = fit[:3]
        yield bool(((lo <= 0) & (hi >= 0)).all()), float((hi-lo).mean())


if __name__ == "__main__":
    for i, name in enumerate(("smooth", "independent", "two_group", "skew")):
        first = 378200 + 1000*i
        results = [list(panel(i, first+j)) for j in range(256)]
        counts = {}
        for k, method in enumerate(("multiplier", "gaussian")):
            hits = sum(row[k][0] for row in results)
            counts[method] = dict(covered=hits, wilson=list(binomtest(hits, 256).proportion_ci(method="wilson")),
                                  median_width=float(np.median([row[k][1] for row in results])))
        counts["misses"] = [sum((not a[0], not b[0]) == pair for a, b in results)
                            for pair in ((True, False), (False, True), (True, True))]
        print(json.dumps(dict(world=name, first=first, completed=len(results), **counts)), flush=True)
