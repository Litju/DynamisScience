"""Run docs/lab/res1083-protocol.md. JSON on stdout includes every panel and study."""
import json
from math import sqrt
from statistics import fmean, stdev

import numpy as np
from scipy.integrate import quad
from scipy.stats import binomtest, norm

from dynamis_science.lab.mechanics import compare
if __package__:
    from .qualify_extensions import contrast, trajectory, summarize
else:
    from qualify_extensions import contrast, trajectory, summarize

SCALE = .4 / np.pi
TAIL = quad(lambda z: z*norm.pdf(z), -np.inf, norm.ppf(.1))[0]/.1
GRID = np.linspace(0, 1, 101)
Q = norm.ppf(.95)


def mcse(p, n):
    return sqrt(p*(1-p)/n)


def panel(seed, holdout, index, multiple):
    rng = np.random.Generator(np.random.PCG64(seed))
    mean, sd = float(rng.uniform(450, 800)), float(rng.uniform(12, 42))
    cap = float((index % 7 + .45)*SCALE*(mean+1.64485362695147*sd))
    twin = dict(model="synthetic-ou/1", forecast=dict(force=dict(mean=mean, variance=sd**2, unit="N")))
    refs = {}
    for k in range(1, 7):
        sigma = multiple*sd*SCALE*np.sqrt(k+k*(k-1)*GRID)
        refs[k] = (float(max(k*SCALE*mean+Q*sigma)), float(min(k*SCALE*mean+TAIL*sigma)))
    expected = max((k for k in refs if refs[k][0] <= cap), key=lambda k: refs[k][1], default=None)
    row = dict(seed=seed, confirmation=holdout, mean=mean, sd=sd, cap=cap, expected=expected)
    try:
        result = compare(twin, 6, seed, impulse_cap=cap, triple_stress=multiple == 3)["robust"]
    except ValueError as exc:
        return dict(row, refused=str(exc), matches=expected is None and "No count" in str(exc))
    k = result["count"]
    error = max(abs(option[name]-refs[option["count"]][i]) for option in result["options"]
                for i, name in enumerate(("upper95_ns", "worst_lower_tail_ns")))
    row.update(selected=k, max_error=error, matches=k == expected and error < 1e-8)
    z = np.random.Generator(np.random.PCG64(holdout)).normal(size=4096)
    for multiplier in (1, 3):
        samples = np.sort(k*SCALE*(mean+multiplier*sd*z))
        tail = (samples[:409].sum()+.6*samples[409])/409.6
        hits = int((samples > cap).sum())
        p = hits/4096
        ci = binomtest(hits, 4096).proportion_ci(method="wilson")
        risk = float(norm.sf(cap, loc=k*SCALE*mean, scale=k*SCALE*multiplier*sd))
        row[str(multiplier)] = dict(risk=risk, observed=p, mcse=mcse(p,4096),
                                     interval=list(ci), tail_error=float(tail-refs[k][1]))
    if multiple == 3:
        row["risk_error"] = abs(result["options"][k-1]["max_exceedance"]-row["3"]["risk"])
    return row


def panels(first, holdout, n, multiple):
    rows = [panel(first+i, holdout+i, i, multiple) for i in range(n)]
    eligible = [r for r in rows if "selected" in r]
    report = dict(n=n, available=len(eligible), matched=sum(r["matches"] for r in rows))
    for name in ("1", "3"):
        risks = [r[name]["risk"] for r in eligible]
        rate = fmean(r[name]["observed"] for r in eligible)
        loss = fmean(r[name]["tail_error"] for r in eligible)
        report[name] = dict(maximum=max(risks), violations=sum(x > .05 for x in risks),
                            analytical=fmean(risks), observed=rate, mean_tail_error=loss,
                            aggregate_passed=abs(loss) < 1 and rate <= .055)
    report["passed"] = (report["matched"] == n and report[str(multiple)]["aggregate_passed"]
                        and not report[str(multiple)]["violations"]
                        and max(r.get("risk_error", 0) for r in eligible) < 1e-12)
    return report, rows


def recovery(first, stress, twin):
    rows, completed = {}, []
    for seed in range(first, first+256):
        try:
            row = trajectory(seed, stress, screen=True) if twin else contrast(seed, stress)
            completed.append(row)
        except (ArithmeticError, ValueError, ImportError) as exc:
            row = dict(refused=str(exc))
        rows[seed] = row
    report = dict(complete=len(completed), refused=256-len(completed))
    if not completed:
        return report, rows
    if not twin:
        report.update(summarize(completed, ("coverage",)))
        for name in ("coverage", "sensitivity"):
            report[name+"_mcse"] = mcse(report[name], len(completed))
    else:
        for name in ("force", "combined"):
            raw = [r[name] for r in completed]
            kept = [r for r in raw if r["compatible"]]
            info = report[name] = summarize(raw, ("coefficient", "forecast"))
            for metric in ("forecast", "coefficient", "compatible"):
                info[metric+"_mcse"] = mcse(info[metric], len(raw))
            info["retained"] = len(kept)
            if kept:
                info["screened_coverage"] = fmean(r["forecast"] for r in kept)
                info["screened_mcse"] = mcse(info["screened_coverage"],len(kept))
        delta = [r["combined"]["nll"]-r["force"]["nll"] for r in completed]
        report.update(delta_nll=fmean(delta), paired_se=stdev(delta)/sqrt(len(delta)) if len(delta)>1 else None)
    return report, rows


if __name__ == "__main__":
    summary, records = {}, {}
    for first, holdout, n in ((731000,732000,128),(10830000,10840000,256)):
        for multiple in (1,3):
            key = f"pulse_{first}_{multiple}"
            summary[key], records[key] = panels(first,holdout,n,multiple)
    for first in (10850000,10851000,10852000,10853000):
        key = f"study_{first}"
        summary[key], records[key] = recovery(first, first % 2000 == 1000, first < 10852000)
    print(json.dumps(dict(summary=summary,records=records), allow_nan=False))
