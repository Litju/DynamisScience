"""RES-1077 conditional Gaussian prior calibration. See docs/lab/random-slopes-protocol.md."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.special import ndtr

from dynamis_science.lab.response import Refusal
from dynamis_science.lab.slopes import fit


def draw(seed, multiplier, declared=1.):
    rng = np.random.Generator(np.random.PCG64(seed))
    intercept, slope = rng.normal([100., 0.], [5., .5])
    train, test = [], []
    for person in range(9):
        z, w = rng.normal(size=2)
        a, b = intercept+3*z, slope+.3*(-.3*z+math.sqrt(.91)*w)
        residual = rng.normal(0., 1.5)
        last = 0
        visits = [0, 2, 5, 9] if person < 8 else []
        if person in (0, 8):
            visits.append(12)
        for j, day in enumerate(visits):
            if j:
                rho = math.exp(-(day-last)/3)
                residual = rho*residual + 1.5*math.sqrt(1-rho*rho)*rng.normal()
            last = day
            sd = .5 if j % 2 == 0 else 1.
            y = a+b*day+residual+multiplier*sd*rng.normal()
            (train if day < 12 else test).append((str(person), day, y, sd*declared))
    estimates, scores, tails = fit(train, test, [100, 0], [5, .5], [3, .3], -.3, 1.5, 3.)
    pop = estimates[0]
    return dict(seed=seed, slope=slope, posterior=pop[3:7], cdf=float(ndtr((slope-pop[3])/pop[4])),
                covered=[bool(pop[5] <= slope <= pop[6]), *[bool(r[5] <= r[3] <= r[6]) for r in scores]],
                scores=scores, tails=tails)


def summarize(samples):
    good = [r for r in samples if "failure" not in r]
    n = len(samples)
    if not good:
        return dict(available=0, total=n, passed=False)
    cdf = np.array([r["cdf"] for r in good])
    counts = np.histogram(cdf, bins=10, range=(0, 1))[0]
    pearson = float(np.sum((counts-len(good)/10)**2)/(len(good)/10))
    coverage = np.sum([r["covered"] for r in good], axis=0)/n
    scores = np.array([[[s[7], s[11]] for s in r["scores"]] for r in good])
    difference = scores[:, :, 0]-scores[:, :, 1]
    flagged = np.sum([[not .005 <= v <= .995 for v in r["tails"]] for r in good], axis=0)
    accepted = [r["covered"] for r in good if all(.005 <= v <= .995 for v in r["tails"])]
    hits = np.sum(accepted, axis=0) if accepted else np.zeros(3, dtype=int)
    return dict(total=n, available=len(good), issued=len(accepted), withheld=n-len(accepted),
                accepted_misses=(len(accepted)-hits).tolist(),
                coverage_with_refusals_as_misses=(hits/n).tolist(),
                coverage_conditional=(hits/len(accepted)).tolist() if accepted else None, flags_prior_and_residual=flagged.tolist(),
                coverage_slope_returning_unseen=coverage.tolist(),
                coverage_mcse=np.sqrt(coverage*(1-coverage)/n).tolist(),
                cdf_mean=float(cdf.mean()), bins=counts.tolist(), pearson=pearson,
                mean_log_scores_by_group_individual_then_shared=scores.mean(axis=0).tolist(),
                mean_gain=difference.mean(axis=0).tolist(),
                gain_mcse=(difference.std(axis=0)/math.sqrt(len(good))).tolist(),
                passed=bool(len(good)==n and np.all((coverage >= .93) & (coverage <= .97))
                            and abs(cdf.mean()-.5) < .025 and pearson < 21.666))


def main(folder):
    folder.mkdir()
    report = {"head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()}
    designs = [("nominal", 1., 1., 107770000), ("triple_noise", 3., 1., 107770000),
               ("new_understated", 3., 1., 107780000), ("new_calibrated", 3., 3., 107780000)]
    for label, multiplier, declared, start in designs:
        rows = []
        path = folder/(label+".jsonl")
        with path.open("x", encoding="utf8", newline="\n") as out:
            for seed in range(start, start+2048):
                try:
                    row = draw(seed, multiplier, declared)
                except (Refusal, ArithmeticError, ValueError) as exc:
                    row = dict(seed=seed, failure=str(exc))
                rows.append(row)
                print(json.dumps(row, allow_nan=False), file=out)
        report[label] = dict(summarize(rows), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    result = json.dumps(report, indent=2, allow_nan=False)
    (folder/"summary.json").write_text(result+"\n", encoding="utf8")
    print(result)
    return int(not all(report[label]["passed"] for label, *_ in designs))


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
