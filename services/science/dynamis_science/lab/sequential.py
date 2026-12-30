"""Saturated two-decision g-computation with subject-level influence functions."""
from collections import Counter, defaultdict
from math import fsum, isfinite, sqrt

from .response import Refusal


def estimate(rows, missing_bound, bias_bound, tick=lambda _: None):
    """Rows contain person, X, A, L, B, R and Y. R=0 means Y is unavailable."""
    n = len(rows)
    if not 1 <= n <= 50000:
        raise Refusal("Use one to 50000 independent people.")
    if any(not isfinite(v) or not 0 <= v <= 1e12 for v in (missing_bound, bias_bound)):
        raise Refusal("Supply finite nonnegative sensitivity bounds in outcome units.")
    people = set()
    baseline, first, history, second = Counter(), Counter(), Counter(), Counter()
    observed = defaultdict(list)
    for person, x, a, l, b, r, y in rows:
        if any(not isinstance(v, str) or not v.strip() or v != v.strip() for v in (person, x, l)):
            raise Refusal("Identify each person and both strata without missing or padded labels.")
        if person in people:
            raise Refusal("Use exactly one record per person.")
        people.add(person)
        if any(type(v) is not int or v not in (0, 1) for v in (a, b, r)):
            raise Refusal("Code both decisions and retention as integers 0 or 1.")
        if (y is None) != (r == 0):
            raise Refusal("Retention must agree with outcome availability.")
        if r:
            if type(y) not in (int, float) or not isfinite(y) or abs(y) > 1e12:
                raise Refusal("Use finite outcomes within the supported numerical range.")
            observed[x, a, l, b].append(y)
        baseline[x] += 1
        first[x, a] += 1
        history[x, a, l] += 1
        second[x, a, l, b] += 1
    tick(.15)
    if len(history) > 256:
        raise Refusal("Use at most 256 distinct decision histories.")
    for x, count in baseline.items():
        if min(first[x, a] for a in (0, 1)) < .05 * count:
            raise Refusal(f"Insufficient first-decision overlap at baseline {x}.")
    conditional, weights, retention = {}, {}, {}
    overlap = []
    for h, size in sorted(history.items()):
        x, a, l = h
        p1 = first[x, a] / baseline[x]
        for b in (0, 1):
            key = (*h, b)
            total = second[key]
            sample = observed[key]
            p2 = total / size
            if p2 < .05 or len(sample) < 5 or len(sample) < .05 * total:
                raise Refusal(f"Insufficient support at history {h}, decision {b}. "
                              "Require 5 retained per cell and at least 5% treatment and retention.")
            pr = len(sample) / total
            weight = 1 / (p1*p2*pr)
            overlap.append([x, a, l, b, total, len(sample), p1, p2, pr, weight])
            if b == a:
                conditional[h] = fsum(sample) / len(sample)
                weights[h] = weight
                retention[h] = pr
    # Marginalize the post-treatment covariate separately under each first decision.
    means, missing = defaultdict(list), defaultdict(list)
    for h, size in sorted(history.items()):
        x, a, l = h
        prob = size / first[x, a]
        means[x, a].append(prob * conditional[h])
        missing[x, a].append(prob * (1 - retention[h]))
    q = {k: fsum(v) for k, v in means.items()}
    regimes, influence = [], []
    for d in (0, 1):
        tick(.3 + d*.3)
        mu = fsum(count*q[x, d] for x, count in baseline.items()) / n
        attrition = fsum(count*fsum(missing[x, d]) for x, count in baseline.items()) / n
        contributions, weighted, active = [], [], []
        for _, x, a, l, b, r, y in rows:
            v = q[x, d] - mu
            if a == d:
                h = (x, a, l)
                v += (conditional[h] - q[x, d]) * baseline[x] / first[x, d]
                if b == d and r:
                    w = weights[h]
                    v += w * (y - conditional[h])
                    active.append(w)
                    weighted.append(w*y)
            contributions.append(v)
        influence.append(contributions)
        regimes.append([d, mu, fsum(weighted)/n, attrition, len(active),
                        fsum(active)**2 / fsum(w*w for w in active), max(active)])
    delta = regimes[1][1] - regimes[0][1]
    se = sqrt(fsum((b-a)**2 for a, b in zip(*influence)) / (n*(n-1)))
    if not isfinite(se) or se <= 0:
        raise Refusal("No resolved participant-level variance for the difference.")
    # Each person's deletion changes baseline mass in both regimes, but the
    # intermediate distribution and response cell only in the observed first arm.
    from scipy.stats import t
    missing_q = {key: fsum(v) for key, v in missing.items()}
    deleted = [[], [], []]
    shift = missing_bound * fsum(row[3] for row in regimes)
    for i, (_, x, a, l, b, r, y) in enumerate(rows):
        if i % 1024 == 0:
            tick(.8 + .19*i/n)
        h = (x, a, l)
        m, u = conditional[h], 1 - retention[h]
        change_y = change_u = 0.
        if a == b:
            count = second[x, a, l, b]
            if r:
                change_y = (m-y)/(len(observed[x, a, l, b])-1)
            change_u = (u - (1-r))/(count-1)
        factor = (baseline[x]-1)/(first[x, a]-1)
        dq = factor * (q[x, a]-m + (history[h]-1)*change_y)
        du = factor * (missing_q[x, a]-u + (history[h]-1)*change_u)
        effect = (n*delta - (q[x, 1]-q[x, 0]) + (2*a-1)*dq)/(n-1)
        width = (n*shift + missing_bound*(du - missing_q[x, 1] - missing_q[x, 0]))/(n-1)
        deleted[0].append(effect)
        deleted[1].append(effect-width)
        deleted[2].append(effect+width)

    def jackknife(values):
        average = fsum(values)/n
        return sqrt((n-1)/n * fsum((value-average)**2 for value in values))

    corrected, lower_se, upper_se = map(jackknife, deleted)
    critical = float(t.ppf(.975, n-1))
    sensitivity = [delta-shift-bias_bound-critical*lower_se, delta+shift+bias_bound+critical*upper_se]
    tick(1.)
    return dict(estimate=delta, se=corrected, influence_se=se, interval=[delta-critical*corrected, delta+critical*corrected],
                endpoint_se=[lower_se, upper_se], sensitivity=sensitivity,
                regimes=regimes, overlap=overlap, n=n, missing=sum(1-r[5] for r in rows))
