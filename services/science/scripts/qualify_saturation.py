"""Preregistered peer dose-shape study. Run with --confirmation for the untouched panels."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.special import ndtr

from dynamis_science.lab.saturation import compare


def generate(seed):
    rng = np.random.default_rng(seed)
    shape = rng.choice([0., .25, 1.])
    population = rng.normal(0, .7)
    panel = {}
    times = np.arange(12)+.5
    ou = np.linalg.cholesky(np.exp(-abs(times[:, None]-times)/4))
    response = np.tril(np.exp((np.arange(12)-times[:, None])/4))
    for i in range(9):
        dose = rng.permutation(np.arange(12)*.25)
        rows = [(d, d, "dose", float(x), None) for d, x in enumerate(dose)]
        effect = rng.normal(population, .3)*dose/(1+shape*dose)
        if i:
            y = response@effect + ou@rng.normal(size=12) + rng.normal(0, .2, 12)
            rows.extend((float(t), float(t+.1), "force", float(v), .2) for t, v in zip(times, y))
        else:
            latent = np.exp((np.arange(12)-12)/4)@effect + rng.normal()
            error = rng.normal(0, .2)
            rows.append((12, 12, "force", float(latent+error), .2))
        panel[str(i)] = rows
    return panel, float(shape), float(latent+3*error)


def run(seed):
    panel, truth, stress = generate(seed)
    result = dict(seed=seed, truth=truth, refusal="")
    try:
        components, scores = compare(panel, "0", 12, 4., .3, .7)
    except ValueError as exc:
        return dict(result, refusal=str(exc))
    k, _, _, _, means, variances, weights = np.array(components).T
    for name, value in (("nominal", scores[0][2]), ("stress", stress)):
        pit = float(weights@ndtr((value-means)/np.sqrt(variances+.04)))
        result[name] = int(.025 <= pit <= .975)
        result[name+"_pit"] = pit
    return dict(result, brier=float(sum((weights-(k==truth))**2)),
                loss=scores[0][-1], linear_loss=scores[1][-1], difference=scores[0][-1]-scores[1][-1],
                squared=scores[0][-2], linear_squared=scores[1][-2], peer_squared=scores[2][-2])


def summarize(rows):
    valid = [r for r in rows if not r["refusal"]]
    out = dict(n=len(rows), used=len(valid), availability=len(valid)/len(rows))
    if not valid:
        return dict(out, passed=False)
    for key in ("brier", "difference", "loss", "linear_loss", "squared", "linear_squared", "peer_squared",
                "nominal", "stress"):
        a = np.array([v[key] for v in valid])
        out[key] = float(a.mean())
        out[key+"_mcse"] = float(a.std(ddof=1)/len(a)**.5) if len(a)>1 else None
        if key in ("nominal", "stress"):
            p = out[key+"_conservative"] = float(a.sum()/len(rows))
            out[key+"_conservative_mcse"] = (p*(1-p)/len(rows))**.5
    out["superiority"] = len(valid)>1 and out["difference"]+2*out["difference_mcse"] < 0
    for name in ("nominal","stress"):
        out[name+"_passes_coverage"] = out["availability"] >= .99 and all(
            abs(out[name+suffix]-.95) <= .02 for suffix in ("","_conservative"))
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--confirmation", action="store_true")
    args = parser.parse_args()
    args.out.mkdir()
    start, n = (107924001, 2048) if args.confirmation else (107923001, 32)
    rows = []
    with (args.out/"panels.csv").open("x", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f,fieldnames=("seed truth refusal nominal nominal_pit stress stress_pit "
            "brier loss linear_loss difference squared linear_squared peer_squared").split())
        writer.writeheader()
        for seed in range(start, start+n):
            row = run(seed)
            rows.append(row)
            writer.writerow(row)
            f.flush()
    summary = summarize(rows)
    summary["groups"] = {str(k):summarize([r for r in rows if r["truth"]==k])
                         for k in sorted(set(r["truth"] for r in rows))}
    data = json.dumps(summary, indent=2, allow_nan=False)
    (args.out/"summary.json").write_text(data, encoding="utf8")
    print(data)
    if args.confirmation and not all(summary.get(k) for k in
                                     ["superiority","nominal_passes_coverage","stress_passes_coverage"]):
        raise SystemExit(1)
