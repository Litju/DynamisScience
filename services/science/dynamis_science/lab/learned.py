"""A twin that learns its own noise. Each person has a level, a slowly wandering state and a response to load, seen through one to three sensors.

Everything a calibrated twin takes as given is learned here from the squad's own history: the noise and gain of each sensor, how long a deviation
lasts, how long load works on, whether it saturates, and how much persons differ. Given those, the model is Gaussian and solved exactly; those
themselves are integrated by importance sampling around the best fit, so not knowing them widens every range. Four load models compete by evidence,
and the forecast is only called useful when it beat simple rules on later days that the fit had not seen.
"""
from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
from pydantic import Field, model_validator
from scipy import optimize, special, stats

from .response import Refusal
from .sheets import Ref
from .squad import Request

MODELS = {"No effect of load": 0, "Load adds up": 1, "Load saturates": 2, "Two speeds": 3}
Z = 1.959963984540054


class LearnedTwin(Request):
    """Learn a twin of one person from a group followed over time: sensor noise, memory, response to load and individual differences are all estimated, checked on later days, and carried into the forecast."""
    method: Literal["learned_twin"] = "learned_twin"
    participant: Annotated[str, Field(min_length=1, max_length=120)]
    outcomes: Annotated[list[Ref], Field(min_length=1, max_length=3)]        # sensors of one underlying state; the first is the reference
    daily_dose: Ref
    known_day: Ref
    check_from_day: Annotated[int, Field(ge=7, le=3650)]        # the check learns from what was known by this day and forecasts the days after it
    cutoff_day: Annotated[int, Field(ge=14, le=3650)]           # the forecast learns from what was known by this day
    forecast_day: Annotated[int, Field(ge=15, le=3700)]
    planned_daily_dose: Annotated[float, Field(ge=0, le=1e9)]
    seed: Annotated[int, Field(ge=0, le=2147483647)] = 1

    @model_validator(mode="after")
    def _ordered(self):
        if not self.check_from_day < self.cutoff_day < self.forecast_day <= self.cutoff_day + 28:
            raise ValueError("check_from_day comes before cutoff_day, and forecast_day is at most 28 days after it")
        if len(set(self.outcomes)) < len(self.outcomes):
            raise ValueError("name each outcome once")
        return self


class Panel:
    """Padded arrays of one training set. Rows: (person index, day, channel index, standardized value). Doses: person x day, scaled to an average training day of 1."""
    def __init__(self, rows, doses, channels):
        people = len(doses)
        size = np.bincount([q[0] for q in rows], minlength=people)
        n = max(1, size.max())
        self.t, self.y, self.on = np.zeros((people, n)), np.zeros((people, n)), np.zeros((people, n), bool)
        self.c, self.doses, self.channels = np.zeros((people, n), int), doses, channels
        at = np.zeros(people, int)
        for i, t, c, y in rows:
            j = at[i]
            self.t[i, j], self.c[i, j], self.y[i, j], self.on[i, j] = t, c, y, True
            at[i] += 1


def buildup(doses, t, tau, k):
    """Load still at work at times t: doses before t, each fading with tau, after saturation k. Shapes: people x days, people x n, m, m."""
    g = doses / (1 + k[:, None, None] * doses)                 # m x people x days
    fade = np.exp(-1 / tau)[:, None]
    days = doses.shape[1]
    F = np.zeros((*g.shape[:2], days + 1))
    for d in range(days):
        F[:, :, d + 1] = (F[:, :, d] + g[:, :, d]) * fade
    whole = np.ceil(t).astype(int)                              # every dose strictly before t counts
    out = np.take_along_axis(F, np.broadcast_to(whole, (len(tau), *whole.shape)), 2)
    return out * np.exp((whole - t)[None] / tau[:, None, None])


class Model:
    """One load model. Parameters are logs, except the gains of the second and third sensor."""
    def __init__(self, kind, channels, panel):
        self.kind, self.C, self.panel = kind, channels, panel
        names = ["level", "state", "memory"] + [f"noise{c}" for c in range(channels)] + [f"gain{c}" for c in range(1, channels)]
        centre = [np.log(.5), np.log(.5), np.log(7)] + [np.log(.5)] * channels + [0.] * (channels - 1)
        width = [.8, .8, 1.] + [.8] * channels + [1.] * (channels - 1)
        if kind:
            names, centre, width = names + ["response", "tau"], centre + [np.log(.15), np.log(15)], width + [1., .8]
        if kind == 2:
            names, centre, width = names + ["saturation"], centre + [np.log(.5)], width + [1.]
        if kind == 3:
            names, centre, width = names + ["share"], centre + [-1.4], width + [.7]          # logit of fast over slow time
        self.names, self.centre, self.width = names, np.array(centre), np.array(width)
        self.scales = None

    def get(self, P, name):
        return P[:, self.names.index(name)]

    def features(self, P, t, doses):
        """Load features, m x people x n x (0, 1 or 2), standardized over the training readings."""
        if not self.kind:
            return np.zeros((len(P), *t.shape, 0))
        tau, k = np.exp(self.get(P, "tau")), np.exp(self.get(P, "saturation")) if self.kind == 2 else np.zeros(len(P))
        rates = [tau] + ([tau * special.expit(self.get(P, "share"))] if self.kind == 3 else [])
        out = []
        for rate in rates:
            here = buildup(self.panel.doses, self.panel.t, rate, k)
            on = self.panel.on
            seen = here[:, on]
            mean, sd = seen.mean(1), np.maximum(seen.std(1), 1e-9)
            raw = here if t is self.panel.t and doses is self.panel.doses else buildup(doses, t, rate, k)
            out.append((raw - mean[:, None, None]) / sd[:, None, None])
        return np.stack(out, -1)

    def gains(self, P):
        return np.column_stack([np.ones(len(P)), *(self.get(P, f"gain{c}") for c in range(1, self.C))])

    def blocks(self, P, t, c, on, E):
        """Covariance and design of every person's readings."""
        l = self.gains(P)[:, c]                                 # m x people x n
        K = np.abs(t[:, :, None] - t[:, None, :])[None] * (-np.exp(-self.get(P, "memory")))[:, None, None, None]
        np.exp(K, out=K)
        K *= np.exp(2 * self.get(P, "state"))[:, None, None, None]
        K += np.exp(2 * self.get(P, "level"))[:, None, None, None]
        if self.kind:
            own = np.exp(self.get(P, "response"))[:, None, None] * E[..., 0]
            K += own[..., None] * own[..., None, :]
        l = l * on                                              # padded rows: no covariance, unit variance, so they add nothing
        K *= l[..., None] * l[..., None, :]
        noise = np.column_stack([np.exp(2 * self.get(P, f"noise{i}")) for i in range(self.C)])[:, c]
        i = np.arange(t.shape[1])
        K[..., i, i] += np.where(on, noise, 1.)
        X = np.concatenate([np.broadcast_to((c[..., None] == np.arange(self.C)), (len(P), *c.shape, self.C)).astype(float), l[..., None] * E], -1)
        return K, X * on[..., None]

    def prior(self):
        return np.r_[np.ones(self.C), np.full((0, 1, 1, 2)[self.kind], 4.)]           # precision of the offsets and of the average response

    def evaluate(self, P, parts=False):
        """Log posterior density of every row of P, with the linear effects integrated out."""
        q = self.panel
        step = max(1, int(2e5 // (q.t.shape[0] * q.t.shape[1] ** 2)))
        if len(P) > step and not parts:
            return np.concatenate([self.evaluate(P[i:i + step]) for i in range(0, len(P), step)])
        K, X = self.blocks(P, q.t, q.c, q.on, self.features(P, q.t, q.doses))
        try:
            half = np.linalg.cholesky(K)
        except np.linalg.LinAlgError:                           # a draw whose noise is lost to rounding: it gets no weight, the others are unchanged
            if parts:
                raise
            return np.concatenate([self.evaluate(p[None]) for p in P]) if len(P) > 1 else np.array([-1e12])
        rhs = np.concatenate([np.broadcast_to(q.y[None, :, :, None], (*X.shape[:3], 1)), X], -1)
        solved = np.linalg.solve(K, rhs)
        cross = np.einsum("mpni,mpnj->mpij", rhs, solved)       # person by person, so that one person's part can be replaced
        whole = cross.sum(1)
        S = self.prior()
        A = whole[:, 1:, 1:] + np.diag(S)
        b = whole[:, 1:, 0]
        fit = np.linalg.solve(A, b[..., None])[..., 0]
        value = (-np.log(np.diagonal(half, axis1=-2, axis2=-1)).sum((1, 2)) - .5 * whole[:, 0, 0] + .5 * (b * fit).sum(1)
                 - .5 * np.linalg.slogdet(A)[1] + .5 * np.log(S).sum() - .5 * q.on.sum() * np.log(2 * np.pi))
        value = value + stats.norm.logpdf(P, self.centre, self.width).sum(1)
        return (value, cross) if parts else value

    def fit(self, rng, draws):
        """Best fit, then draws from a wide t around it with importance weights."""
        d = len(self.centre)

        def slope(x):
            h = 1e-4 * self.width
            v = self.evaluate(np.concatenate([x[None], x + np.diag(h), x - np.diag(h)]))
            return -v[0], -(v[1:d + 1] - v[d + 1:]) / (2 * h)
        starts = np.repeat(self.centre[None], 2 ** (self.C - 1), 0)
        for c in range(1, self.C):
            starts[:, self.names.index(f"gain{c}")] = np.where(np.arange(len(starts)) >> (c - 1) & 1, -.8, .8)
        x = starts[self.evaluate(starts).argmax()]
        box = list(zip(self.centre - 5 * self.width, self.centre + 5 * self.width))
        x = optimize.minimize(slope, x, jac=True, method="L-BFGS-B", bounds=box, options=dict(maxiter=60, ftol=1e-7)).x
        h, eye = .02 * self.width, np.eye(d)
        pairs = [(i, j) for i in range(d) for j in range(i, d)]
        grid = np.concatenate([[x + a * h[i] * eye[i] + b * h[j] * eye[j] for a, b in ((1, 1), (1, -1), (-1, 1), (-1, -1))] for i, j in pairs])
        v = self.evaluate(grid).reshape(-1, 4)
        H = np.zeros((d, d))
        for (i, j), q in zip(pairs, v):
            H[i, j] = H[j, i] = -(q[0] - q[1] - q[2] + q[3]) / (4 * h[i] * h[j])
        value, turn = np.linalg.eigh(H * self.width * self.width[:, None])
        root = self.width[:, None] * turn / np.sqrt(np.maximum(value, .5))      # never wider than 1.4 prior SDs in a direction the data say nothing about
        t = stats.multivariate_t(np.zeros(d), np.eye(d), df=5, seed=rng)
        u = t.rvs(draws).reshape(draws, d)
        P = x + u @ root.T
        logs = self.evaluate(P) - t.logpdf(u) + np.linalg.slogdet(root)[1]
        w = np.exp(logs - logs.max())
        self.evidence = float(special.logsumexp(logs) - np.log(draws))
        self.effective = float(w.sum() ** 2 / (w ** 2).sum())
        self.draws, self.weights = P, w / w.sum()
        return self

    def thin(self, rng, size):
        """Equal-weight draws, with what the training squad says about the linear effects."""
        pick = np.searchsorted(np.cumsum(self.weights), (np.arange(size) + rng.random()) / size).clip(0, len(self.weights) - 1)
        self.P = self.draws[pick]
        chunks = [self.evaluate(self.P[i:i + 8], parts=True)[1] for i in range(0, size, 8)]
        self.cross = np.concatenate(chunks)
        return self

    def predict(self, person, t, c, y, doses, at, channel, other=None):
        """Mean and variance of a reading of person at time ``at``, per draw, from their readings so far. ``other``: a second dose history; then the difference it makes, without noise."""
        P, C = self.P, self.C
        t, c = np.asarray(t, float)[None], np.asarray(c, int)[None]
        on = np.ones_like(t, bool)
        E, ahead = self.features(P, t, doses[None]), self.features(P, np.array([[at]]), doses[None])[:, 0, 0]
        K, X = self.blocks(P, t, c, on, E)
        K, X, E = K[:, 0], X[:, 0], E[:, 0]
        l = self.gains(P)
        rhs = np.concatenate([np.broadcast_to(np.asarray(y)[None, :, None], (len(P), t.shape[1], 1)), X], -1)
        solved = np.linalg.solve(K, rhs)
        whole = self.cross.sum(1) - self.cross[:, person] + np.einsum("mni,mnj->mij", rhs, solved)
        cov = np.linalg.inv(whole[:, 1:, 1:] + np.diag(self.prior()))
        beta = (cov @ whole[:, 1:, :1])[..., 0]
        gain = l[:, channel]
        x = np.zeros((len(P), X.shape[-1]))
        if other is None:
            x[:, channel] = 1
            x[:, C:] = gain[:, None] * ahead
            k = np.exp(2 * self.get(P, "level"))[:, None] + np.exp(2 * self.get(P, "state"))[:, None] * np.exp(-np.abs(at - t) / np.exp(self.get(P, "memory"))[:, None])
            v = np.exp(2 * self.get(P, "level")) + np.exp(2 * self.get(P, "state"))
            step = ahead
        else:
            step = ahead - self.features(P, np.array([[at]]), other[None])[:, 0, 0]
            x[:, C:] = gain[:, None] * step
            k, v = np.zeros((len(P), t.shape[1])), np.zeros(len(P))
        if self.kind:
            sb = np.exp(2 * self.get(P, "response"))
            k, v = k + sb[:, None] * step[:, :1] * E[..., 0], v + sb * step[:, 0] ** 2
        k = k * gain[:, None] * l[:, c[0]]
        w = np.linalg.solve(K, k[..., None])[..., 0]
        u = x - np.einsum("mn,mni->mi", w, X)
        mean = (x * beta).sum(1) + (w * (np.asarray(y) - np.einsum("mni,mi->mn", X, beta))).sum(1)
        var = v * gain ** 2 - (k * w).sum(1) + np.einsum("mi,mij,mj->m", u, cov, u)
        if other is None:
            var = var + np.exp(2 * self.get(P, f"noise{channel}"))
        return mean, np.maximum(var, 1e-300)


class Twin:
    """The competing load models, fitted to one training panel and mixed by evidence."""
    def __init__(self, rows, doses, channels, seed, kinds=(0, 1, 2, 3), draws=400, keep=40, tick=lambda f: None):
        rng, panel = np.random.Generator(np.random.PCG64(seed)), Panel(rows, doses, channels)
        self.models = []
        for i, kind in enumerate(kinds):
            self.models.append(Model(kind, channels, panel).fit(rng, draws).thin(rng, keep))
            tick((i + 1) / len(kinds))
        logs = np.array([m.evidence for m in self.models])
        self.weights = special.softmax(logs)
        self.effective = float(sum(w * m.effective for w, m in zip(self.weights, self.models)))

    def predict(self, *args, **more):
        parts = [(w / len(m.P), *m.predict(*args, **more)) for w, m in zip(self.weights, self.models) if w > 1e-3]
        w = np.concatenate([np.full(len(a), q) for q, a, _ in parts])
        return w / w.sum(), np.concatenate([p[1] for p in parts]), np.concatenate([p[2] for p in parts])


def scores(w, mean, var, y):
    """CRPS, negative log score, 95% hit and probability below y, of a mixture of normals."""
    sd = np.sqrt(var)

    def size(m, s):
        return m * (2 * special.ndtr(m / s) - 1) + 2 * s * np.exp(-.5 * (m / s) ** 2) / np.sqrt(2 * np.pi)
    crps = float(w @ size(y - mean, sd) - .5 * w @ size(mean[:, None] - mean, np.sqrt(var[:, None] + var)) @ w)
    below = float(w @ special.ndtr((y - mean) / sd))
    return crps, float(-special.logsumexp(-.5 * ((y - mean) / sd) ** 2 - np.log(sd) - .5 * np.log(2 * np.pi), b=w)), .025 <= below <= .975, below


def limits(w, mean, var):
    from .inference import mixture
    if var.max() < 1e-200:                                 # no load effect in any model that counts
        return float(w @ mean), float(w @ mean)
    return tuple(mixture(w, mean, np.sqrt(var), special.ndtr, q) for q in (.025, .975))


def read(s, r):
    """Every reading and dose of the sheet, checked. Persons are numbered in order of name."""
    who = s.person()
    if not s.time or s.columns[s.time]["unit"] != "day" or s.columns[s.number(r.known_day)]["unit"] != "day":
        raise Refusal("The time column and the day a value was known must be numbers in days.")
    names = [who, s.time, r.known_day, s.number(r.daily_dose), *(s.number(c) for c in r.outcomes)]
    if len(set(names)) < len(names):
        raise Refusal("Use each column once.")
    if len(s.frame) > 100000:
        raise Refusal("At most 100,000 rows.")
    people = sorted({str(v) for v in s.frame[who].drop_nulls()})
    if r.participant not in people:
        raise Refusal(f"There is no {r.participant!r} in the sheet.")
    index, readings, doses = {p: i for i, p in enumerate(people)}, {}, {}
    for person, t, known, dose, *values in s.frame.select(names).iter_rows():
        if person is None or t is None or known is None or not np.isfinite([t, known]).all() or not 0 <= t <= known:
            raise Refusal("Every row needs a person, a day from 0 on, and a day known that is not earlier.")
        i = index[str(person)]
        if dose is not None:
            if t != int(t) or not np.isfinite(dose) or dose < 0 or (i, int(t)) in doses:
                raise Refusal("Give one dose of zero or more per person and whole day.")
            doses[i, int(t)] = float(dose), float(known)
        for c, y in enumerate(values):
            if y is not None:
                if not np.isfinite(y) or (i, t, c) in readings:
                    raise Refusal("Readings must be finite, one per person, time and outcome.")
                readings[i, t, c] = float(y), float(known)
    return people, readings, doses


def history(people, doses, until, known_by):
    """Dose of every person on days 0 to until-1. Refuse incomplete training histories."""
    out = np.zeros((len(people), max(1, until)))
    for i in range(len(people)):
        for d in range(until):
            dose = doses.get((i, d))
            if dose and dose[1] <= known_by:
                out[i, d] = dose[0]
            else:
                raise Refusal(f"{people[i]} has no dose for day {d} that was known by day {known_by:g}. Record rest as zero.")
    return out


def forecast_doses(person, doses, target, ahead, planned):
    """Only exposures available at the forecast origin can enter the conditional forecast."""
    origin = target-ahead
    series = np.empty(int(np.ceil(target)))
    replacements = 0
    for day in range(len(series)):
        dose = doses.get((person, day))
        if dose and dose[1] <= origin:
            series[day] = dose[0]
        elif day >= origin:
            series[day] = planned
            replacements += 1
        else:
            raise Refusal(f"No dose for day {day} was known at forecast origin {origin:g}.")
    return series, replacements


def training(readings, channels, by):
    rows = [(i, t, c, y) for (i, t, c), (y, known) in sorted(readings.items()) if known <= by]
    scale = []
    for c in range(channels):
        v = np.array([q[3] for q in rows if q[2] == c])
        if len(v) < 20 or v.std() <= 0:
            raise Refusal(f"Each outcome needs at least 20 varying readings known by day {by}.")
        scale.append((v.mean(), v.std()))
    return [(i, t, c, (y - scale[c][0]) / scale[c][1]) for i, t, c, y in rows], scale


def learned_twin(s, r, tick=lambda f: None):
    from .advanced import report

    people, readings, doses = read(s, r)
    C, me, ahead = len(r.outcomes), people.index(r.participant), r.forecast_day - r.cutoff_day
    if not 6 <= len(people) <= 60:
        raise Refusal("Between 6 and 60 persons are needed to learn how much persons differ.")
    early, early_scale = training(readings, C, r.check_from_day)
    late, scale = training(readings, C, r.cutoff_day)
    for rows, day in ((early, r.check_from_day), (late, r.cutoff_day)):
        size = np.bincount([q[0] for q in rows], minlength=len(people))
        if size.min() < 5:
            raise Refusal(f"{people[int(size.argmin())]} has fewer than 5 readings known by day {day}.")
        if size.max() > 200:
            raise Refusal("At most 200 readings per person.")
    first, whole = history(people, doses, r.check_from_day, r.check_from_day), history(people, doses, r.cutoff_day, r.cutoff_day)
    dose_scale = first[first > 0].mean() if (first > 0).any() else 0
    if not dose_scale or first.std() <= 1e-9 * dose_scale:
        raise Refusal("The dose must vary, or its effect cannot be learned.")

    # The check: learn once from the early days, then forecast every later reading from what was known ``ahead`` days before it.
    twin = Twin(early, first / dose_scale, C, r.seed, tick=lambda f: tick(.4 * f))
    rivals = {"No load": Twin(early, first / dose_scale, C, r.seed, kinds=(0,))}
    if C > 1:
        rivals["First sensor only"] = Twin([q for q in early if q[2] == 0], first / dose_scale, 1, r.seed)
    tick(.5)
    tests = [(i, t, c, y) for (i, t, c), (y, known) in sorted(readings.items()) if r.check_from_day + ahead <= t and known <= r.cutoff_day]
    if len(tests) < 20:
        raise Refusal(f"Only {len(tests)} readings lie in the days of the check; 20 are needed.")
    # A fixed stride through interleaved sensors can remove an entire outcome.
    if len(tests) > 300:
        selected = []
        for channel in range(C):
            group = [row for row in tests if row[2] == channel]
            selected.extend(group[j] for j in np.linspace(0, len(group)-1, min(len(group), 300//C), dtype=int))
        tests = sorted(selected)
    origins = []
    table, mine = {}, []
    for n, (i, t, c, y) in enumerate(tests):
        tick(.5 + .2 * n / len(tests))
        m, sd = early_scale[c]
        past = [(a, k, (v - early_scale[k][0]) / early_scale[k][1]) for (p, a, k), (v, known) in sorted(readings.items()) if p == i and known <= t - ahead]
        own = [v for a, k, v in past if k == c]
        z = (y - m) / sd
        available, replaced = forecast_doses(i, doses, t, ahead, r.planned_daily_dose)
        exposure = available / dose_scale
        origins.append([people[i], float(t-ahead), float(t), r.outcomes[c], replaced])
        found = {"Learned twin": twin.predict(i, *zip(*past), exposure, t, c)}
        found["No load"] = rivals["No load"].predict(i, *zip(*past), exposure, t, c)
        if c == 0 and C > 1 and own:
            only = [q for q in past if q[1] == 0]
            found["First sensor only"] = rivals["First sensor only"].predict(i, *zip(*only), exposure, t, 0)
        train = [[q[3] for q in early if q[0] == p and q[2] == c] for p in range(len(people))]
        train = [v for v in train if len(v) > 1]
        if own and train:
            within = np.sqrt(sum(np.var(v, ddof=1) * (len(v) - 1) for v in train) / sum(len(v) - 1 for v in train))
            jump = np.sqrt(np.mean(np.concatenate([np.diff(v) for v in train]) ** 2))
            found["Same as last time"] = np.ones(1), np.array([own[-1]]), np.array([jump ** 2])
            found["Own average"] = np.ones(1), np.array([np.mean(own)]), np.array([within ** 2 * (1 + 1 / len(own))])
        for name, f in found.items():
            crps, loss, hit, _ = scores(*f, z)
            table.setdefault((c, name), []).append((crps * sd, loss + np.log(sd), hit, abs(float(f[0] @ f[1]) - z) * sd))
            if name == "Learned twin":
                if i == me:
                    lo, hi = limits(*f)
                    mine.append([r.outcomes[c], float(t), y, float(m + sd * (f[0] @ f[1])), float(m + sd * lo), float(m + sd * hi)])
    check, useful = [], {}
    for (c, name), v in sorted(table.items(), key=lambda q: (q[0][0], np.mean([x[0] for x in q[1]]))):
        v = np.array(v, float)
        check.append([r.outcomes[c], name, len(v), *map(float, (v[:, 0].mean(), v[:, 1].mean(), 100 * v[:, 2].mean(), v[:, 3].mean()))])
    for c in range(C):
        if (c, "Learned twin") not in table:
            raise Refusal(f"No later forecasts for {r.outcomes[c]}.")
        ours = np.array(table[c, "Learned twin"], float)
        rivals = [table.get((c, label), []) for label in ("Same as last time", "Own average", "No load")]
        paired = all(len(rows) == len(ours) for rows in rivals)
        useful[c] = bool(len(ours) >= 20 and paired and ours[:, 2].mean() >= .85 and
                         all(ours[:, 0].mean() < np.mean([row[0] for row in rows]) for rows in rivals))

    # The forecast: learn again from everything known by the cutoff.
    twin = Twin(late, whole / dose_scale, C, r.seed, tick=lambda f: tick(.7 + .25 * f))
    plan = forecast_doses(me, doses, r.forecast_day, ahead, r.planned_daily_dose)[0] / dose_scale
    rest = forecast_doses(me, doses, r.forecast_day, ahead, 0.)[0] / dose_scale
    past = [(t, c, y) for i, t, c, y in late if i == me]
    forecast, change = [], []
    for c, name in enumerate(r.outcomes):
        m, sd = scale[c]
        f = twin.predict(me, *zip(*past), plan, float(r.forecast_day), c)
        lo, hi = limits(*f)
        forecast.append([s.label(name), float(m + sd * (f[0] @ f[1])), float(m + sd * lo), float(m + sd * hi), useful[c]])
        f = twin.predict(me, *zip(*past), plan, float(r.forecast_day), c, other=rest)
        lo, hi = limits(*f)
        change.append([s.label(name), float(sd * (f[0] @ f[1])), float(sd * lo), float(sd * hi)])
    learned = []

    def told(label, take, unit, kinds):
        w = np.concatenate([a * q.weights for a, q in zip(twin.weights, twin.models) if q.kind in kinds])
        v = np.concatenate([take(q) for q in twin.models if q.kind in kinds])
        if w.sum() > .05:
            o = np.argsort(v)
            cum = np.cumsum(w[o]) / w.sum()
            learned.append([label, unit, *(float(v[o][min(np.searchsorted(cum, p), len(v) - 1)]) for p in (.5, .025, .975))])
    every, load = (0, 1, 2, 3), (1, 2, 3)
    for c, name in enumerate(r.outcomes):
        told(f"Noise of one reading, {name}", lambda q: np.exp(q.get(q.draws, f"noise{c}")) * scale[c][1], s.columns[name]["unit"] or "units", every)     # noqa: B023
        if c:
            told(f"Gain of {name} on {r.outcomes[0]}", lambda q: q.get(q.draws, f"gain{c}") * scale[c][1] / scale[0][1], "ratio", every)     # noqa: B023
    unit = s.columns[r.outcomes[0]]["unit"] or "units"
    told("SD between persons", lambda q: np.exp(q.get(q.draws, "level")) * scale[0][1], unit, every)
    told("SD of the wandering state", lambda q: np.exp(q.get(q.draws, "state")) * scale[0][1], unit, every)
    told("Memory of the state", lambda q: np.exp(q.get(q.draws, "memory")), "days", every)
    told("Memory of load", lambda q: np.exp(q.get(q.draws, "tau")), "days", load)
    told("SD of persons' own response to load", lambda q: np.exp(q.get(q.draws, "response")) * scale[0][1], unit, load)
    tick(1)
    good = [r.outcomes[c] for c in range(C) if useful[c]]
    head = forecast[0]
    text = f"{r.participant} on day {r.forecast_day}: {head[1]:.4g} {unit}, 95% range {head[2]:.4g} to {head[3]:.4g}."
    text += f" On later days it had not seen, the twin beat simple rules for {', '.join(good)}." if good else " On later days it had not seen, the twin did not beat simple rules, so this forecast is not supported."
    cautions = ["Each historical forecast uses the stated plan for doses unavailable from its origin onward. "
                "These conditional scores require a plan specified independently of later results.",
                "The effect of load is what the model reads from these data. Load was not given by chance, so it is not proof of cause.",
                "Assumes normal errors, one shared memory, and readings that are not missing because of the state itself."]
    if len(good) < C:
        cautions.insert(0, f"Not supported: {', '.join(n for n in r.outcomes if n not in good)}. Requires 20 paired forecasts per outcome, lower CRPS than all three baselines and at least 85% coverage.")
    if twin.effective < 50:
        cautions.append("The learned quantities are poorly pinned down. Few independent draws support them.")
    high = max(whole.max(), 1e-12)
    if r.planned_daily_dose > high:
        cautions.insert(0, "The planned dose is higher than any dose in the data. The model has not seen this.")
    return report(text, [("Forecast", ["Outcome", "Estimate", "Low 95%", "High 95%", "Beat simple rules"], forecast),
                         ("Planned load against rest, by the model", ["Outcome", "Difference", "Low 95%", "High 95%"], change),
                         ("Check on later days", ["Outcome", "Method", "Forecasts", "CRPS", "Log score", "Inside 95% range, %", "Mean absolute error"], check),
                         ("What was learned", ["Quantity", "Unit", "Middle", "Low 95%", "High 95%"], learned),
                         ("Load models", ["Model", "Weight, %"], [[n, float(100 * twin.weights[k])] for n, k in MODELS.items()]),
                         (f"{r.participant} in the check", ["Outcome", "Day", "Measured", "Forecast", "Low 95%", "High 95%"], mine),
                         ("Forecast exposure audit", ["Person", "Origin", "Target", "Outcome", "Planned days"], origins)],
                  cautions, supported=bool(good), effective_draws=twin.effective, horizon_days=ahead, model_version="learned-state-space/2")


REQUESTS = LearnedTwin
METHODS = dict(learned_twin=learned_twin)
TITLES = dict(learned_twin="Twin that learns its own noise")
