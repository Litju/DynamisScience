"""Run with python -m scripts.qualify_sequential NEW_DIRECTORY. See docs/lab/sequential-protocol.md."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from dynamis_science.lab.response import Refusal
from dynamis_science.lab.sequential import estimate


def sample(seed, n=800):
    rng = np.random.Generator(np.random.PCG64(seed))
    x = rng.binomial(1, .5, n)
    a = rng.binomial(1, .3 + .4*x)
    l = rng.binomial(1, .2 + .2*x + .3*a)
    b = rng.binomial(1, .3 + .4*l)
    r = rng.binomial(1, .9 - .1*l)
    y = 2*x + a + 2*l + 1.5*b + a*b + rng.standard_normal(n)
    return [(str(i), str(x[i]), int(a[i]), str(l[i]), int(b[i]), int(r[i]), float(y[i]) if r[i] else None)
            for i in range(n)]


def summarize(records, truth, field):
    valid = [row for row in records if "estimate" in row]
    count = len(records)
    hits = sum(row[field][0] <= truth <= row[field][1] for row in valid)
    coverage = hits/count
    errors = np.array([row.get(field+"_estimate", row["estimate"])-truth for row in valid])
    bias = float(errors.mean()) if valid else None
    return dict(total=count, available=len(valid), hits=hits, truth=truth,
                coverage=coverage, mcse=(coverage*(1-coverage)/count)**.5,
                conditional_bias=bias, conditional_rmse=float(np.mean(errors**2)**.5) if valid else None,
                mean_width=float(np.mean([row[field][1]-row[field][0] for row in valid])) if valid else None,
                original_coverage_screen=.90 <= coverage <= .99,
                coverage_screen=.93 <= coverage <= .97, availability_screen=len(valid)/count >= .99,
                bias_screen=bias is not None and abs(bias) < .15)


def study(root, first, n):
    from scipy.stats import t
    critical = float(t.ppf(.975, n-1))
    root.mkdir(exist_ok=False)
    panels = root/"samples.jsonl"
    records = []
    with panels.open("x", encoding="utf8", newline="\n") as out:
        for seed in range(first, first+2048):
            try:
                row = estimate(sample(seed, n), 4., 0.)
                width = 4 * sum(regime[3] for regime in row["regimes"])
                for label, sign, se in zip(("lower", "upper"), (-1, 1), row["endpoint_se"]):
                    centre = row["estimate"] + sign*width
                    row[label] = [centre-critical*se, centre+critical*se]
                    row[label+"_estimate"] = centre
            except Refusal as error:
                row = dict(refusal=str(error))
            row["seed"] = seed
            records.append(row)
            out.write(json.dumps(row, allow_nan=False)+"\n")
    nominal = summarize(records, 4.1, "interval")
    result = dict(head=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                  samples_sha256=hashlib.sha256(panels.read_bytes()).hexdigest(),
                  n=n, first_seed=first, lower=summarize(records, 2.94, "lower"),
                  upper=summarize(records, 5.26, "upper"), nominal=nominal, stress=summarize(records, 5.26, "interval"),
                  stress_expanded=summarize(records, 5.26, "sensitivity"))
    (root/"summary.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf8")
    return all(result[arm][k] for arm in ("nominal", "lower", "upper")
               for k in ("coverage_screen", "availability_screen", "bias_screen"))


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    destination.mkdir(exist_ok=False)
    passed = [study(destination/str(n), seed, n) for seed, n in [(107750000, 800), (107760000, 1600)]]
    if not all(passed):
        raise SystemExit(1)
