"""Sensitivity checks for the failed designs. Never substitutes for coverage.py."""
import json
from pathlib import Path
from random import Random
import sys

import numpy as np
from scipy.stats import chi2, t

REPS = 4000


def report(lo, hi, truth):
    hits = int(((lo <= truth) & (truth <= hi)).sum())
    return dict(hits=hits, coverage=hits / REPS, within_target=.93 <= hits / REPS <= .97)


def projected_icc(name, shift):
    # Independent balanced-normal mean-square pivots: E+2S, E+20O, E.
    # Simultaneous 1-alpha/3 limits project onto S/(S+O+E). Substitution
    # gives (A-E)/(A + B/10 + .9E), increasing in A for nonnegative S.
    rng = np.random.default_rng(1058)
    df = np.array([19, 1, 19])
    ms = rng.chisquare(df, (REPS, 3)) / df * [9, 1 + 20 * shift**2, 1]
    al, bl, el = (ms * df / chi2.ppf(1 - .025 / 3, df)).T
    ah, bh, eh = (ms * df / chi2.ppf(.025 / 3, df)).T
    lo = np.maximum(0, al - eh) / (al + bh / 10 + .9 * eh)
    hi = np.maximum(0, ah - el) / (ah + bl / 10 + .9 * el)
    return report(lo, hi, 4 / (5 + shift**2))


def rms(name, rho, d):
    # Same five-pair samples as coverage.py. A t critical value does not
    # make the plug-in RMS standard error a t pivot.
    data = []
    for part in range(4):
        rng = Random(f"dynamis-stats {name} {part}")
        for _ in range(REPS // 4):
            x = [rng.gauss(0, 1) for _ in range(5)]
            y = [rho * a + (1-rho**2)**.5 * rng.gauss(0, 1) + d for a in x]
            data.append([x, y])
    a, b = np.array(data).transpose(1, 0, 2)
    va, vb = [x.var(axis=1, ddof=1) for x in (a,b)]
    v = (va+vb)/2
    cov = ((a-a.mean(1)[:,None])*(b-b.mean(1)[:,None])).sum(1)/4
    m = (b-a).mean(1)
    point = .8*m/np.sqrt(v)
    half = t.ppf(.975, 4)*.8*np.sqrt((b-a).var(1,ddof=1)/(5*v)+m*m*(va**2+vb**2+2*cov**2)/(32*v**3))
    return report(point-half, point+half, d)


if __name__ == "__main__":
    cases = list(json.loads(Path(__file__).with_name("coverage-0.2.0.json").read_text())["cases"])
    result = {cases[i]: projected_icc(cases[i], i-7) for i in (8, 9)}
    result.update({cases[15]: rms(cases[15], .5, .5), cases[16]: rms(cases[16], .9, 1)})
    Path(sys.argv[1]).write_text(json.dumps(dict(replicates=REPS, target=[.93,.97], cases=result), indent=2)+"\n")
