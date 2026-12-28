"""Run from services/science with python -m scripts.qualify_cohort OUTPUT_DIRECTORY."""
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist
import subprocess
import sys

import numpy as np
from dynamis_stats.research import provider

from dynamis_science.lab.dynamic import cohort_forecast

FIRST = 107910000
N = 2048
NORMAL = NormalDist()
Z = NORMAL.inv_cdf(.975)
LOG_LOSS = provider("research.logscore", "normal/v1", "1")


def generate(seed):
    rng = np.random.default_rng(seed)
    population = rng.normal(0, .7)
    panel = {}
    for i in range(9):
        slope = population + rng.normal(0, .3)
        x = rng.normal()
        records = []
        for day in range(12):
            dose = rng.uniform(.1, 2.5)
            records.append((day, day, "dose", dose, None))
            offset = .25 if day % 2 else .5
            a = math.exp(-offset / 4)
            x = (x + slope*dose)*a + math.sqrt(1-a*a)*rng.normal()
            t = day + offset
            records.append((t, t+.1, "force" if day % 2 else "velocity", x+rng.normal(0, .2), .2))
            a = math.exp(-(1-offset) / 4)
            x = x*a + math.sqrt(1-a*a)*rng.normal()
        if i == 0:
            error = rng.normal(0, .2)
            records.append((12, 12, "force", x+error, .2))
            stress = x + 3*error
        panel[str(i)] = records
    return panel, stress


def study(seed):
    panel, stress = generate(seed)
    try:
        fit = cohort_forecast(panel, "0", 12, 4., .3, .7)
    except ValueError as error:
        return dict(seed=seed, refusal=str(error))
    scores = {}
    for _, name, observed, mean, variance, _, _ in fit["scores"]:
        scores[name] = dict(mean=mean, variance=variance)
    return dict(seed=seed, nominal=observed, stress=stress, estimates=scores)


def summarize(records, arm):
    eligible = [row for row in records if "refusal" not in row]
    if not eligible:
        return dict(available=0, passed=False)
    observed = np.array([row[arm] for row in eligible])
    estimates = {}
    errors, losses = {}, {}
    for name in eligible[0]["estimates"]:
        fits = [row["estimates"][name] for row in eligible]
        mean = np.array([fit["mean"] for fit in fits])
        residual = mean - observed
        errors[name] = residual**2
        stats = dict(bias=float(residual.mean()), rmse=float(np.sqrt(errors[name].mean())))
        estimates[name] = stats
        if fits[0]["variance"] is None:
            continue
        variance = np.array([fit["variance"] for fit in fits])
        sd = np.sqrt(variance)
        hits = int(np.sum(np.abs(residual) <= Z*sd))
        p = hits / N
        centre = (p + Z**2/(2*N))/(1 + Z**2/N)
        half = Z*math.sqrt(p*(1-p)/N + Z**2/(4*N*N))/(1+Z**2/N)
        losses[name] = np.array([LOG_LOSS(float(y), float(m), float(v))
                                 for y, m, v in zip(observed, mean, variance, strict=True)])
        pit = [NORMAL.cdf(float(z)) for z in -residual/sd]
        stats.update(hits=hits, coverage=p, mcse=math.sqrt(p*(1-p)/N), wilson=[centre-half, centre+half],
                     mean_width=float(2*Z*sd.mean()), log_loss=float(losses[name].mean()),
                     pit_deciles=np.histogram(pit, bins=10, range=(0, 1))[0].tolist())
    key = "Partial pooling"
    for metric, values in [("squared_error", errors), ("log_loss", losses)]:
        for name, series in values.items():
            if name == key:
                continue
            diff = values[key] - series
            estimates[name]["partial_minus_" + metric] = dict(mean=float(diff.mean()),
                se=float(diff.std(ddof=1)/math.sqrt(len(diff))) if len(diff)>1 else None)
    return dict(available=len(eligible), total=N, estimates=estimates,
                passed=len(eligible) == N and .93 <= estimates[key]["coverage"] <= .97)


def main(root):
    root.mkdir(exist_ok=False)
    records = []
    path = root / "panels.jsonl"
    with path.open("x", encoding="utf8", newline="\n") as output:
        for seed in range(FIRST, FIRST+N):
            result = study(seed)
            output.write(json.dumps(result, allow_nan=False)+"\n")
            records.append(result)
    summary = dict(head=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                   panels_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                   replay=study(FIRST) == records[0], nominal=summarize(records, "nominal"),
                   stress=summarize(records, "stress"))
    (root / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    if not summary["nominal"]["passed"] or not summary["replay"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
