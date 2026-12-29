"""Rates and yes/no outcomes, repeated conditions, resampling of persons, and synthesis with estimated heterogeneity."""
from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field
from scipy import optimize, stats

from .response import Refusal
from .sheets import Ref
from .squad import Request


class Generalized(Request):
    """Yes/no outcomes as odds ratios, or counts as rate ratios. Intervals treat the person as the independent unit, also when a person has several rows."""
    method: Literal["generalized"] = "generalized"
    outcome: Ref
    terms: Annotated[list[Ref], Field(min_length=1, max_length=10)]
    family: Literal["yes or no", "count"]
    observed_for: Ref | None = None       # time or amount at risk behind each count


class RepeatedConditions(Request):
    """Difference between three or more conditions measured in the same persons, corrected for unequal spread of the differences (Greenhouse-Geisser)."""
    method: Literal["repeated_conditions"] = "repeated_conditions"
    outcome: Ref
    condition: Ref


class Resample(Request):
    """Two groups of persons compared without assuming a normal shape: a studentized permutation test and a bootstrap-t interval."""
    method: Literal["resample"] = "resample"
    outcome: Ref
    by: Ref
    draws: int = Field(default=9999, ge=1999, le=49999)
    seed: int = Field(default=1, ge=0, le=2147483647)


class RandomEffects(Request):
    """Combine independent studies whose true effects differ. The spread between studies is estimated (Paule-Mandel) and carried into the interval (Hartung-Knapp)."""
    method: Literal["random_effects"] = "random_effects"
    study: Ref
    estimate: Ref
    standard_error: Ref
    independent_studies: bool = False


def _table(title, head, rows):
    return dict(title=title, head=head, rows=rows)


def generalized(s, r, **_):
    import statsmodels.api as sm
    from .analyse import NOT_CAUSAL, _done, _fair, _terms, design

    used, lost = _terms(s, r)
    if r.observed_for:
        if r.family != "count":
            raise Refusal("Time at risk belongs to counts.")
        if r.observed_for in (r.outcome, s.subject, *r.terms):
            raise Refusal("Time at risk must be its own column.")
        used, lost = s.complete(r.outcome, s.subject, *r.terms, s.number(r.observed_for))
        at_risk = used[r.observed_for].to_numpy().astype(float)
        if (at_risk <= 0).any() or not np.isfinite(at_risk).all():
            raise Refusal("Time at risk must be above zero in every row.")
    y = used[r.outcome].to_numpy().astype(float)
    if (y < 0).any() or (y != np.round(y)).any() or (r.family == "yes or no" and y.max() > 1):
        raise Refusal("Code yes or no as 1 and 0." if r.family == "yes or no" else "Counts must be whole numbers of zero or more.")
    X, names, places = design(s, used, r.terms, False)
    n, p = X.shape
    persons = used[s.subject].n_unique()
    events = min(y.sum(), (1 - y).sum()) if r.family == "yes or no" else y.sum()
    if persons < max(30, 10 * p) or events < 10 * (p - 1):
        raise Refusal(f"{p - 1} effects need at least {max(30, 10 * p)} persons and {10 * (p - 1)} events; there are {persons} and {int(events)}.")
    if np.linalg.matrix_rank(X) < p:
        raise Refusal("Some terms carry the same information, so their effects cannot be told apart.")
    fair = _fair(s, used.unique(subset=[s.subject], keep="first", maintain_order=True), r.terms)
    family = sm.families.Binomial() if r.family == "yes or no" else sm.families.Poisson()
    offset = np.log(at_risk) if r.observed_for else None
    who = used[s.subject].rank("dense").to_numpy()
    try:
        fit = sm.GLM(y, X, family=family, offset=offset).fit(maxiter=100, tol=1e-12)
    except Exception as error:        # separation reaches statsmodels as several exception types
        raise Refusal("The model has no finite solution. A term may separate the outcomes completely.") from error
    mean = fit.mu
    if not fit.converged or np.abs(fit.params[1:] * X[:, 1:].std(0)).max() > 8 or (r.family == "yes or no" and min(mean.min(), 1 - mean.max()) < 1e-8):
        raise Refusal("The model has no finite solution. A term may separate the outcomes completely.")
    # Person-clustered sandwich with the leverage correction of Mancl and DeRouen (2001).
    weight = mean * (1 - mean) if r.family == "yes or no" else mean
    bread = np.linalg.inv(X.T @ (X * weight[:, None]))
    meat = np.zeros((p, p))
    for g in np.unique(who):
        i = who == g
        hat = (X[i] * weight[i, None]) @ bread @ X[i].T
        u = X[i].T @ np.linalg.solve(np.eye(i.sum()) - hat, y[i] - mean[i])
        meat += np.outer(u, u)
    cov, df = bread @ meat @ bread, persons - p
    se, q = np.sqrt(np.diag(cov)), stats.t.ppf(.975, df)
    ratio = "Odds ratio" if r.family == "yes or no" else "Rate ratio"
    rows = [[names[i], *map(float, np.exp([fit.params[i], fit.params[i] - q * se[i], fit.params[i] + q * se[i]])),
             float(2 * stats.t.sf(abs(fit.params[i] / se[i]), df))] for i in range(1, p)]
    base = float(fit.params[0])
    ends = np.array([base, base - q * se[0], base + q * se[0]])
    level = [[persons, *map(float, 1 / (1 + np.exp(-ends)) if r.family == "yes or no" else np.exp(ends))]]
    spread = float(((y - mean) ** 2 / weight).sum() / (n - p))
    cautions = [*fair, NOT_CAUSAL]
    if r.family == "yes or no":
        cautions.append("An odds ratio is further from 1 than the ratio of probabilities when the outcome is common.")
    elif spread > 1.5:
        cautions.append(f"Counts vary {spread:.1f} times as much as a Poisson law. The interval allows for it; single forecasts would not.")
    if persons < 40:
        cautions.append("Under 40 persons. The large-sample interval is approximate.")
    first = rows[0]
    unit = f" per {s.columns[r.observed_for]['unit'] or 'unit'}" if r.observed_for else ""
    return _done(f"{first[0]}: {ratio.lower()} {first[1]:.3g}, 95% interval {first[2]:.3g} to {first[3]:.3g}.",
                 [_table(ratio + f" for {r.outcome}", ["Effect", ratio, "Low 95%", "High 95%", "p"], rows),
                  _table("Probability at the average of all numbers" if r.family == "yes or no" else f"Rate at the average of all numbers{unit}", ["Persons", "Estimate", "Low 95%", "High 95%"], level)],
                 lost, cautions, [dict(name="Spread against the assumed law (Pearson)", rows=[[spread]])],
                 persons=persons, events=int(events), intervals="person-clustered, Mancl-DeRouen", model_version="glm-person/1")


def repeated_conditions(s, r, **_):
    from .analyse import _done, holm

    y, by, who = s.number(r.outcome), s.category(r.condition, 12), s.person()
    if len({y, by, who}) < 3:
        raise Refusal("Choose different columns for the outcome, condition and person.")
    used, lost = s.complete(y, by, who)
    wide = used.group_by(who, by).agg(pl.col(y).cast(pl.Float64).mean()).sort(by, who).pivot(by, index=who, values=y).sort(who)
    whole = wide.drop_nulls()
    levels, Y = whole.columns[1:], whole.select(whole.columns[1:]).to_numpy()
    n, k = Y.shape
    if k < 3:
        raise Refusal("With two conditions, use the paired comparison.")
    if n < max(8, k + 2):
        raise Refusal(f"At least {max(8, k + 2)} persons need every condition; there are {n}.")
    centred = Y - Y.mean(1, keepdims=True) - Y.mean(0) + Y.mean()
    within = float((centred ** 2).sum())
    if within <= 1e-20 * max(1., float((Y ** 2).sum())):
        raise Refusal("The differences between conditions do not vary, so there is no error to judge against.")
    between = float(n * ((Y.mean(0) - Y.mean()) ** 2).sum())
    F = between / (k - 1) / (within / ((k - 1) * (n - 1)))
    C = centred.T @ centred
    eps = float(np.trace(C) ** 2 / ((k - 1) * (C ** 2).sum()))
    d1, d2 = eps * (k - 1), eps * (k - 1) * (n - 1)
    p = float(stats.f.sf(F, d1, d2))
    pairs, q = [], stats.t.ppf(1 - .025 / (k * (k - 1) / 2), n - 1)
    for i in range(k):
        for j in range(i + 1, k):
            d = Y[:, j] - Y[:, i]
            se = d.std(ddof=1) / np.sqrt(n)
            pairs.append([f"{levels[j]} minus {levels[i]}", float(d.mean()), float(d.mean() - q * se), float(d.mean() + q * se),
                          float(2 * stats.t.sf(abs(d.mean()) / se, n - 1)) if se > 0 else None])
    if any(row[-1] is None for row in pairs):
        raise Refusal("Two conditions differ by the same amount in everybody, so that difference has no error to judge against.")
    pairs = [[*row, a] for row, a in zip(pairs, holm(s, [row[-1] for row in pairs]))]
    dropped = len(wide) - n
    cautions = ["Order, learning and carry-over are not separated from the condition unless the order was drawn at random."]
    if dropped:
        cautions.append(f"{dropped} persons without every condition were left out. That assumes their missing values are unrelated to the outcome.")
    return _done(f"{'The conditions differ' if p < .05 else 'No clear difference between the conditions'} in {n} persons (F {F:.2f}, corrected p {p:.3g}).",
                 [_table("Overall test", ["F", "df 1, corrected", "df 2, corrected", "Epsilon", "p"], [[float(F), d1, d2, eps, p]]),
                  _table(f"Pairs of conditions, {s.label(y)}", ["Comparison", "Difference", "Low, simultaneous 95%", "High, simultaneous 95%", "p", "p, adjusted"], pairs),
                  _table("Conditions", [by, "Mean", "SD"], [[str(v), float(Y[:, i].mean()), float(Y[:, i].std(ddof=1))] for i, v in enumerate(levels)])],
                 lost, cautions, [dict(name="Equal spread of differences (Greenhouse-Geisser epsilon, 1 is equal)", rows=[[eps]])],
                 persons=n, model_version="repeated-gg/1")


def resample(s, r, tick=lambda f: None):
    from .analyse import NOT_CAUSAL, _done

    y, by, who = s.number(r.outcome), s.category(r.by, 2), s.person()
    if len({y, by, who}) < 3:
        raise Refusal("Choose different columns for the outcome, group and person.")
    used, lost = s.complete(y, by, who)
    if used.group_by(who).agg(pl.col(by).n_unique())[by].max() > 1:
        raise Refusal("Some persons are in both groups. Use the paired comparison.")
    persons = used.group_by(who, by).agg(pl.col(y).cast(pl.Float64).mean()).sort(by, who)
    levels = persons[by].unique().sort().to_list()
    if len(levels) != 2:
        raise Refusal("Exactly two groups are needed.")
    a, b = (persons.filter(pl.col(by) == v)[y].to_numpy() for v in levels)
    if min(len(a), len(b)) < 8:
        raise Refusal(f"Each group needs at least 8 persons; there are {len(a)} and {len(b)}.")

    def welch(u, v):
        var = u.var(-1, ddof=1) / u.shape[-1] + v.var(-1, ddof=1) / v.shape[-1]
        return v.mean(-1) - u.mean(-1), np.sqrt(var)
    gap, se = welch(a, b)
    if not se > 0:
        raise Refusal("The values do not vary, so there is no error to judge against.")
    t, pooled, rng, na = gap / se, np.concatenate([a, b]), np.random.Generator(np.random.PCG64(r.seed)), len(a)
    hits, boot, done = 0, [], 0
    while done < r.draws:
        size = min(2000, r.draws - done)
        mixed = rng.permuted(np.broadcast_to(pooled, (size, len(pooled))), axis=1)
        g, e = welch(mixed[:, :na], mixed[:, na:])
        hits += int((np.abs(g) >= abs(t) * e * (1 - 1e-12)).sum())
        g, e = welch(rng.choice(a, (size, na)), rng.choice(b, (size, len(b))))
        boot.append(np.where(e > 0, (g - gap) / np.where(e > 0, e, 1), np.sign(g - gap) * np.inf))
        done += size
        tick(done / r.draws)
    p = (hits + 1) / (r.draws + 1)
    lo, hi = np.quantile(np.concatenate(boot), [.975, .025], method="inverted_cdf")
    if not np.isfinite([lo, hi]).all():
        raise Refusal("Too few different values to resample.")
    low, high = float(gap - lo * se), float(gap - hi * se)
    unit = s.columns[y]["unit"] or ""
    cautions = [NOT_CAUSAL, "Persons are resampled, never rows. The test asks whether the means differ, also when the spreads do."]
    if len(persons) < len(used):
        cautions.append("Several rows of one person were averaged first.")
    if min(len(a), len(b)) < 50:       # registered miss, docs/lab/general-protocol.md
        cautions.append("Small groups: with strongly skewed values in groups of 16 and 24, this test gave 8% false alarms at the 5% limit and its interval held the true difference 92.7% of the time. Read a borderline result as unclear.")
    if (p < .05) != (low > 0 or high < 0):
        cautions.insert(0, "The test and the interval disagree at the 5% limit. Treat the result as unclear.")
    return _done(f"{levels[1]} minus {levels[0]}: {gap:.4g} {unit}, 95% interval {low:.4g} to {high:.4g}, p {p:.3g}.",
                 [_table(f"Difference in {s.label(y)}", ["Comparison", "Difference", "Low 95%", "High 95%", "p", "Monte Carlo SE of p"],
                         [[f"{levels[1]} minus {levels[0]}", float(gap), low, high, float(p), float(np.sqrt(p * (1 - p) / r.draws))]]),
                  _table("Groups", [by, "Persons", "Mean", "SD"], [[str(v), len(x), float(x.mean()), float(x.std(ddof=1))] for v, x in zip(levels, (a, b))])],
                 lost, cautions, [dict(name="Draws and seed", rows=[[r.draws, r.seed]])], persons=len(persons), model_version="person-resample/1")


def paule_mandel(y, v):
    """Between-study variance that makes the weighted squared error equal its expectation, and its Q-profile interval."""
    k = len(y)

    def q(tau2):
        w = 1 / (v + tau2)
        return float((w * (y - (w @ y) / w.sum()) ** 2).sum())
    top = 1000 * (y.var(ddof=1) + v.max())

    def root(target):
        return 0. if q(0.) <= target else top if q(top) >= target else float(optimize.brentq(lambda x: q(x) - target, 0, top, xtol=1e-14 * top, rtol=1e-14))
    return root(k - 1), root(stats.chi2.ppf(.975, k - 1)), root(stats.chi2.ppf(.025, k - 1)), q(0.)


def random_effects(s, r, **_):
    from .advanced import inputs, report

    if not r.independent_studies:
        raise Refusal("Confirm independent studies after checking samples for overlap.")
    data, unit = inputs(s, [r.study], [r.estimate, r.standard_error], 4096)
    y, se = data[r.estimate].to_numpy().astype(float), data[r.standard_error].to_numpy().astype(float)
    if data[r.study].is_duplicated().any():
        raise Refusal("Enter each study once.")
    k = len(y)
    if k < 5:
        raise Refusal(f"Heterogeneity cannot be estimated usefully from {k} studies. At least 5 are needed.")
    if not np.isfinite(y).all() or not np.isfinite(se).all() or (se <= 0).any() or np.ptp(y) == 0:
        raise Refusal("Require finite, differing estimates and positive standard errors.")
    v = se ** 2
    tau2, low2, high2, q0 = paule_mandel(y, v)
    w = 1 / (v + tau2)
    mean = float(w @ y / w.sum())
    # The factor is not allowed below 1, so the interval is never narrower than the normal-theory one (Knapp and Hartung 2003).
    factor = max(1., float((w * (y - mean) ** 2).sum() / (k - 1)))
    error, t = np.sqrt(factor / w.sum()), stats.t.ppf(.975, k - 1)
    p = float(2 * stats.t.sf(abs(mean) / error, k - 1))
    reach = t * np.sqrt(tau2 + error ** 2)
    i2 = max(0., 100 * (q0 - (k - 1)) / q0) if q0 > 0 else 0.
    leave = []
    for i, name in enumerate(data[r.study].to_list()):
        keep = np.arange(k) != i
        part, *_rest = paule_mandel(y[keep], v[keep])
        u = 1 / (v[keep] + part)
        leave.append([str(name), float(y[i]), float(se[i]), float(100 * w[i] / w.sum()), float(u @ y[keep] / u.sum())])
    cautions = ["Assumes independent estimates and studies that sample one population of effects.",
                "Small-study and publication bias are not corrected. Inspect the studies before pooling."]
    if k < 10:
        cautions.insert(0, f"Only {k} studies: the spread between studies is poorly known. Read its interval.")
    if low2 == 0:
        cautions.append("The interval for the spread includes zero. That does not show the studies agree.")
    return report(f"Average effect {mean:.4g} {unit}, 95% interval {mean - t * error:.4g} to {mean + t * error:.4g}, across {k} studies.",
                  [(f"Average effect ({unit})", ["Estimate", "SE", "Low 95%", "High 95%", "p"], [[mean, float(error), float(mean - t * error), float(mean + t * error), p]]),
                   (f"True effect in a new study ({unit})", ["Low 95%", "High 95%"], [[float(mean - reach), float(mean + reach)]]),
                   ("Spread between studies", ["SD", "Low 95%", "High 95%", "Q", "Degrees of freedom", "I², %"],
                    [[float(tau2 ** .5), float(low2 ** .5), float(high2 ** .5), q0, k - 1, i2]]),
                   ("Studies", ["Study", f"Estimate ({unit})", "SE", "Weight, %", "Average without it"], leave)],
                  cautions, model_version="paule-mandel-hksj/1")


REQUESTS = Generalized | RepeatedConditions | Resample | RandomEffects
METHODS = dict(generalized=generalized, repeated_conditions=repeated_conditions, resample=resample, random_effects=random_effects)
TITLES = dict(generalized="Yes/no outcomes and rates", repeated_conditions="Three or more conditions, same persons",
              resample="Two groups, resampled", random_effects="Combine studies that differ")
