"""Forward simulation of dose scenarios from a calibrated response posterior.

Every scenario in one run shares the same parameter draws, drift path, adherence draws and test
noise (common random numbers), so a contrast between scenarios contains only what differs between them.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from scipy import stats
from scipy.linalg import solve_triangular

from .response import LOAD_FREE, TREND_DAYS, Posterior, Refusal, _noise_cholesky, component

VERSION = "simulate@1.2.0"


@dataclass(frozen=True)
class Draws:
    """Joint posterior draws of parameters and of the athlete's state on day ``now``."""
    now: int
    tau1: np.ndarray
    tau2: np.ndarray
    lam: np.ndarray
    sigma: np.ndarray
    level: np.ndarray   # mu + drift, on day now
    a: np.ndarray
    g: np.ndarray
    F: np.ndarray
    G: np.ndarray
    slope: np.ndarray   # per day, only for the load-free trend model

    def __len__(self):
        return len(self.a)

    def take(self, index) -> "Draws":
        return Draws(self.now, **{k: v[index] for k, v in self.__dict__.items() if k != "now"})

    @property
    def expected_now(self) -> np.ndarray:
        return self.level + self.a * self.F + self.g * self.G


def draw(posterior: Posterior, count: int, seed: int, known: tuple | None = None) -> Draws:
    """Exact independent draws (grid node, then sigma, coefficients and drift given the node).

    ``known`` (node, sigma, effects) comes from a squad model; only the level and drift are then drawn here.
    """
    if not 100 <= count <= 50_000:
        raise Refusal("Use between 100 and 50,000 draws.")
    rng = np.random.default_rng([seed, 1])
    p, s, now = posterior, posterior.series, len(posterior.series.dose)
    if known:
        node, sigma, effects = known
        away, first = effects - p.mean[node][:, 1:], p.prec[node][:, 0]
        level = p.mean[node, 0] - np.sum(first[:, 1:] * away, axis=1) / first[:, 0] + sigma / np.sqrt(first[:, 0]) * rng.standard_normal(count)
        beta = np.c_[level, effects]
    else:
        node = np.sort(rng.choice(len(p.weight), size=count, p=p.weight))
        sigma = np.sqrt(p.rate[node] / rng.gamma(p.shape, size=count))
        beta = p.mean[node] + sigma[:, None] * np.linalg.solve(
            np.linalg.cholesky(p.prec[node]).transpose(0, 2, 1), rng.standard_normal((count, p.mean.shape[1], 1)))[..., 0]
    t = (s.day - s.day[0]).astype(float)
    X = p.design(s.day)
    drift = np.empty(count)
    for lam in np.unique(p.lam[node]):
        at = np.flatnonzero(p.lam[node] == lam)
        chol = _noise_cholesky(t, lam)
        cross = solve_triangular(chol, lam * t, lower=True)  # last test: min(t_i, t_n) = t_i
        back = solve_triangular(chol.T, cross, lower=False)
        residual = s.y - np.einsum("knp,kp->kn", X[node[at]], beta[at])
        variance = max(0.0, lam * t[-1] - cross @ cross) + lam * (now - s.day[-1])
        drift[at] = residual @ back + sigma[at] * np.sqrt(variance) * rng.standard_normal(len(at))
    tau1 = p.tau1[node]
    trained, two, zero = p.family not in LOAD_FREE, p.family == "fitness_fatigue", np.zeros(count)
    final = p.design(np.array([now]))[:, 0]
    trend = beta[:, 1] / TREND_DAYS if p.family == "trend" else zero
    order = np.arange(count) if known else rng.permutation(count)  # draws are sorted by node; shuffle so any prefix is a valid sample
    return Draws(now, tau1 if trained else zero + 1, p.tau2[node] if two else zero + 1, p.lam[node], sigma,
                 beta[:, 0] + drift + trend * now, beta[:, 1] if trained else zero, beta[:, 2] if two else zero,
                 final[node, 1] if trained else zero, final[node, 2] if two else zero, trend).take(order)


@dataclass(frozen=True)
class Plan:
    """A future dose path in the dataset's own dose units, one value per day from ``now``."""
    name: str
    dose: tuple[float, ...]
    adherence: float = 1.0   # probability each session is performed
    dose_cv: float = 0.0     # session-to-session deviation from the planned dose
    begins: int = 0          # days before this one are already decided: adherence and deviation do not apply


def even_week(weekly: float, weekdays: tuple[int, ...] = (0, 2, 4)) -> tuple[float, ...]:
    return tuple(weekly / len(weekdays) if d in weekdays else 0.0 for d in range(7))


def usual_week(dose, now_weekday: int, days: int = 28) -> tuple[float, ...]:
    """Mean dose on each weekday, Monday first, over the last ``days`` days before ``now``."""
    recent = np.asarray(dose, float)[-days:]
    weekday = (now_weekday - len(recent) + np.arange(len(recent))) % 7
    return tuple(float(recent[weekday == d].mean()) for d in range(7))


def block(name: str, week, days: int, start_weekday: int = 0, volume: float = 1.0, taper_days: int = 0,
          taper_cut: float = 0.0, **kwargs) -> Plan:
    """Repeat a week (seven daily doses, Monday first) at a given volume, ending in a step taper."""
    if len(week) != 7 or min(week) < 0 or volume < 0 or not 1 <= days <= 364 or not 0 <= taper_cut <= 1 or taper_days < 0:
        raise Refusal("Check the weekly pattern, volume, length and taper settings.")
    dose = [week[(start_weekday + d) % 7] * volume * ((1 - taper_cut) if d >= days - taper_days else 1) for d in range(days)]
    return Plan(name, tuple(dose), **kwargs)


def run(draws: Draws, plans: list[Plan], habitual: float, seed: int) -> dict[str, np.ndarray]:
    """name -> expected performance (day, draw), plus ``noise`` to add for a simulated test."""
    horizons = {len(p.dose) for p in plans}
    if len(horizons) != 1:
        raise Refusal("Scenarios compared together must share one horizon.")
    if len({p.name for p in plans} | {"noise"}) != len(plans) + 1:
        raise Refusal("Scenario names must be unique, and none may be called noise.")
    H, S = horizons.pop(), len(draws)
    rng = np.random.default_rng([seed, 2])
    drift = np.zeros((H + 1, S))
    drift[1:] = np.cumsum(rng.standard_normal((H, S)), axis=0) * draws.sigma * np.sqrt(draws.lam)
    done, wobble, noise = rng.random((H, S)), rng.standard_normal((H, S)), rng.standard_normal((H + 1, S)) * draws.sigma
    out = {}
    for plan in plans:
        dose = np.asarray(plan.dose, float)
        if not np.all(np.isfinite(dose)) or np.any(dose < 0) or not 0 <= plan.adherence <= 1 or not 0 <= plan.dose_cv <= 1:
            raise Refusal(f"{plan.name}: doses must be finite and non-negative, adherence and dose CV within 0 to 1.")
        spread = np.sqrt(np.log1p(plan.dose_cv**2))
        planned = (np.arange(H) >= plan.begins)[:, None]
        actual = dose[:, None] * np.where(planned, (done < plan.adherence) * np.exp(spread * wobble - spread**2 / 2), 1)
        out[plan.name] = draws.level + draws.slope * np.arange(H + 1)[:, None] + drift + _response(draws, actual / habitual - 1)
    out["noise"] = noise
    return out


def _response(draws: Draws, relative: np.ndarray) -> np.ndarray:
    return (draws.a * component(relative, draws.tau1, draws.F) + draws.g * component(relative, draws.tau2, draws.G))


def summarise(paths: dict[str, np.ndarray], day: int, reference: str, difference: float | None = None) -> dict:
    """Outcome and paired contrast on one day. ``difference`` is the researcher's smallest difference of interest."""
    noise = paths["noise"]
    names = [n for n in paths if n != "noise"]
    if reference not in names:
        raise Refusal(f"Reference scenario {reference!r} is not in this run.")
    if not 0 <= day < len(noise):
        raise Refusal("The comparison day lies outside the simulated horizon.")
    best = np.max([paths[n][day] for n in names], axis=0)
    rows = []
    for name in names:
        value, delta = paths[name][day], paths[name][day] - paths[reference][day]
        row = dict(scenario=name, mean=value.mean(), **_interval(value, "expected"),
                   **_interval(value + noise[day], "test"), delta_mean=delta.mean(), **_interval(delta, "delta"),
                   mcse_delta=delta.std(ddof=1) / np.sqrt(len(delta)), expected_regret=(best - value).mean(),
                   probability_above_reference=None if name == reference else float((delta > 0).mean()))
        if difference is not None and name != reference:
            row |= dict(probability_gain_of_interest=float((delta > difference).mean()),
                        probability_loss_of_interest=float((delta < -difference).mean()))
        rows.append({k: float(v) if isinstance(v, np.floating) else v for k, v in row.items()})
    return dict(day=day, reference=reference, difference_of_interest=difference, draws=noise.shape[1], rows=rows)


def _interval(x, label):
    q = np.quantile(x, [0.025, 0.1, 0.5, 0.9, 0.975])
    return {f"{label}_{k}": float(v) for k, v in zip(("low95", "low80", "median", "high80", "high95"), q)}


def bands(path: np.ndarray, levels=(0.025, 0.1, 0.25, 0.5, 0.75, 0.9, 0.975)) -> np.ndarray:
    return np.quantile(path, levels, axis=1).T


def influence(draws: Draws, lags: np.ndarray) -> np.ndarray:
    """(lag, draw) change in expected performance per unit of relative daily dose given ``lag`` days earlier."""
    lags = np.asarray(lags, float)[:, None]
    if np.any(lags < 1):
        raise Refusal("A dose cannot influence performance on or before its own day.")
    def kernel(tau):
        return (1 - np.exp(-1 / tau)) * np.exp(-(lags - 1) / tau)
    return draws.a * kernel(draws.tau1) + draws.g * kernel(draws.tau2)


def worst_case(draws: Draws, plan: Plan, habitual: float, day: int, missed: int = 0, deviation: float = 0.0) -> dict:
    """Largest possible loss in posterior-mean performance on ``day`` within the stated plan failures.

    The model is linear in dose, so the worst set of missed sessions and the worst dose deviations
    are exact, not found by search.
    """
    dose = np.asarray(plan.dose, float)[:day]
    if not 1 <= day <= len(plan.dose) or missed < 0 or not 0 <= deviation <= 1:
        raise Refusal("Check the comparison day, missed-session count and dose deviation.")
    effect = dose / habitual * influence(draws, day - np.arange(day)).mean(axis=1)
    session = np.flatnonzero(dose > 0)
    session = session[session >= plan.begins]
    worst = session[np.argsort(-effect[session])][:missed]
    worst = worst[effect[worst] > 0]  # missing a session that costs performance would help
    kept = np.setdiff1d(session, worst)
    swing = deviation * np.abs(effect[kept])
    return dict(missed_days=sorted(int(d) for d in worst), loss_from_missed=float(effect[worst].sum()),
                loss_from_deviation=float(swing.sum()), loss=float(effect[worst].sum() + swing.sum()),
                overdose_days=[int(d) for d in kept if deviation and effect[d] < 0],
                session_effects=[dict(day=int(d), effect=float(effect[d])) for d in session])


def sensitivity(draws: Draws, habitual: float, week, days: int, start_weekday: int,
                ranges: dict[str, tuple[float, float]], seed: int, base: int = 512, replicates: int = 8) -> dict:
    """Sobol indices of expected performance on the last day.

    Inputs are the independent design ranges plus the whole posterior as *one* input: its parameters
    are strongly correlated with each other, so splitting them would break the method's assumption.
    """
    allowed = ("volume", "adherence", "taper_days", "taper_cut")
    if not ranges or set(ranges) - set(allowed):
        raise Refusal(f"Design inputs must be among {', '.join(allowed)}.")
    if any(not low < high for low, high in ranges.values()):
        raise Refusal("Every design range needs a lower bound below its upper bound.")
    ranges = dict(sorted(ranges.items()))  # Sobol points depend on column order; stored requests have sorted keys
    names = list(ranges)
    H = days
    planned = np.array(block("", week, days, start_weekday).dose)[:, None]
    fixed = dict(volume=1.0, adherence=1.0, taper_days=0.0, taper_cut=0.0)

    def outcome(x):
        value = {**{k: np.full(x.shape[1], v) for k, v in fixed.items()}, **dict(zip(names, x))}
        index = np.minimum((x[-1] * len(draws)).astype(int), len(draws) - 1)
        tapering = np.arange(H)[:, None] >= H - np.round(value["taper_days"])
        dose = planned * value["volume"] * value["adherence"] * np.where(tapering, 1 - value["taper_cut"], 1)
        d = draws.take(index)
        return d.level + _response(d, dose / habitual - 1)[-1]

    # Independently scrambled replicates give a reproducible error estimate; scipy's bootstrap cannot be seeded.
    dists = [stats.uniform(low, high - low) for low, high in ranges.values()] + [stats.uniform(0, 1)]
    found = [stats.sobol_indices(func=outcome, n=base, dists=dists, rng=np.random.default_rng([seed, 3, r])) for r in range(replicates)]
    first, total = (np.array([getattr(f, k) for f in found]) for k in ("first_order", "total_order"))
    reach = stats.t.ppf(0.975, replicates - 1) / np.sqrt(replicates)
    label = names + ["model uncertainty"]
    sample = outcome(np.vstack([*(np.full(len(draws), sum(r) / 2) for r in ranges.values()), (np.arange(len(draws)) + .5) / len(draws)]))
    return dict(base_samples=base, replicates=replicates, inputs=[
        dict(name=n, **{f"{key}{end}": float(values[:, i].mean() + sign * reach * values[:, i].std(ddof=1))
                        for key, values in (("first", first), ("total", total)) for end, sign in (("", 0), ("_low", -1), ("_high", 1))})
        for i, n in enumerate(label)],
        sd=dict(model=float(sample.std(ddof=1)), drift=float(np.sqrt(np.mean(draws.sigma**2 * draws.lam) * H)),
                single_test=float(np.sqrt(np.mean(draws.sigma**2)))))


def sweep(draws: Draws, make, xs, ys, habitual: float, seed: int, reference: Plan) -> dict:
    """Mean contrast and probability of improvement over a two-factor grid; ``make(x, y)`` returns a Plan."""
    plans = [replace(make(x, y), name=f"{i},{j}") for i, y in enumerate(ys) for j, x in enumerate(xs)]
    if len(plans) > 400:
        raise Refusal("A sweep is limited to 400 cells.")
    mean, probability = [], []
    for plan in plans:  # one pair at a time keeps memory flat; the shared seed keeps draws common
        paths = run(draws, [plan, replace(reference, name="reference")], habitual, seed)
        delta = paths[plan.name][-1] - paths["reference"][-1]
        mean.append(float(delta.mean()))
        probability.append(float((delta > 0).mean()))
    shape = (len(ys), len(xs))
    return dict(x=[float(v) for v in xs], y=[float(v) for v in ys], delta=np.reshape(mean, shape).tolist(),
                probability=np.reshape(probability, shape).tolist())
