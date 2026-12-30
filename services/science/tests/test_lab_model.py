"""Response model and simulator against independent calculations and synthetic truth."""
import itertools

import numpy as np
import pytest
from scipy import stats

from dynamis_science.lab import response, simulate
from dynamis_science.lab.simulate import even_week
from dynamis_science.lab.response import Priors, Refusal, Series, component, fit


def athlete(seed=0, effect=(9.0, -7.5), weeks=20, every=5, sd=1.0, tau=(38.0, 8.0)):
    rng = np.random.default_rng(seed)
    dose = np.zeros(weeks * 7)
    for d in range(len(dose)):
        if d % 7 in (0, 2, 4):
            dose[d] = [1, 1, 1, 1, 1.2, 1.5, 1.7, 0.4][(d // 7) % 8] * rng.normal(1, 0.1)
    x = dose / dose[:28].mean() - 1
    F, G = component(x, np.array(tau)).T
    day = np.arange(3, len(dose), every)
    return Series(x, day, 40 + effect[0] * F[day] + effect[1] * G[day] + rng.normal(0, sd, len(day)))


@pytest.fixture(scope="module")
def series():
    return athlete()


@pytest.fixture(scope="module")
def draws(series):
    return simulate.draw(fit(series), 20_000, 5)


def test_component_is_the_exponentially_weighted_sum():
    dose = np.random.default_rng(1).normal(size=40)
    k = 1 - np.exp(-1 / 11.0)
    direct = [sum(k * np.exp(-(t - 1 - s) / 11.0) * dose[s] for s in range(t)) for t in range(41)]
    assert np.allclose(component(dose, np.array([11.0]))[:, 0], direct)
    assert component(np.full(2000, 0.7), np.array([11.0]))[-1, 0] == pytest.approx(0.7)


@pytest.mark.parametrize("family", list(response.FAMILIES))
def test_evidence_and_forecast_match_multivariate_t(series, family):
    """Oracle: the marginal of a normal-inverse-gamma regression is a multivariate t (scipy)."""
    priors, train = Priors(), series.head(14)
    model = fit(train, family, priors)
    level = train.y.mean()
    b0 = priors.noise_df / 2 * (priors.noise_cv * level) ** 2
    prior_sd = np.r_[priors.level_fraction, np.full(model.mean.shape[1] - 1, priors.effect_fraction)] * level
    nodes = np.linspace(0, len(model.lam) - 1, 60).astype(int)

    def marginal(n):
        X, t = model.design(series.day[:n]), series.day[:n] - series.day[0]
        out = []
        for k in nodes:
            V = np.eye(n) + model.lam[k] * np.minimum.outer(t, t) + (X[k] * (prior_sd / (priors.noise_cv * level)) ** 2) @ X[k].T
            center = X[k] @ np.r_[level, np.zeros(X.shape[2] - 1)]
            out.append(stats.multivariate_t(center, b0 / (priors.noise_df / 2) * V, df=priors.noise_df).logpdf(series.y[:n]))
        return np.array(out)

    before = marginal(14)
    assert np.allclose(model.log_ml[nodes], before, atol=1e-7)
    # predictive density of the next test = ratio of joint densities, node by node
    single = [response.Mixture(np.ones(1), m[:, None], s[:, None], 2 * model.shape).logpdf(series.y[14:15])[0]
              for m, s in _per_node(model, series.day[14:15], nodes)]
    assert np.allclose(single, marginal(15) - before, atol=1e-7)


def _per_node(model, days, nodes):
    for k in nodes:
        one = response.Posterior(model.family, model.priors, model.series, *(getattr(model, f)[[k]] for f in ("tau1", "tau2", "lam")),
                                 np.zeros(1), np.zeros(1), model.mean[[k]], model.prec[[k]], model.shape, model.rate[[k]])
        p = one.predict(days)
        yield p.loc[:, 0], p.scale[:, 0]


def test_drift_covariance_matches_a_kalman_filter(series):
    """Oracle: statsmodels' state-space likelihood of a daily local-level model with gaps."""
    from statsmodels.tsa.statespace.structural import UnobservedComponents
    lam, sigma, t = 0.05, 1.3, series.day - series.day[0]
    residual = series.y - 40
    daily = np.full(t[-1] + 1, np.nan)
    daily[t] = residual
    kalman = UnobservedComponents(daily, "llevel")
    kalman.ssm.initialize_known(np.zeros(1), np.zeros((1, 1)))
    kalman.ssm.loglikelihood_burn = 0  # the start is known, so the first test counts
    chol = response._noise_cholesky(t.astype(float), lam)
    ours = stats.multivariate_normal(np.zeros(len(t)), sigma**2 * chol @ chol.T).logpdf(residual)
    assert ours == pytest.approx(kalman.loglike([sigma**2, lam * sigma**2]), abs=1e-6)


def test_mixture_quantile_inverts_the_cdf(series):
    forecast = fit(series).predict([120, 140])
    for q in (0.025, 0.5, 0.9):
        assert np.allclose(forecast.cdf(forecast.quantile(q)), q)


def test_simulated_tests_have_the_exact_predictive_distribution(series, draws):
    """Monte Carlo from the state draws against the closed-form predictive mixture."""
    model, H = fit(series), 42
    plan = simulate.block("Plan", even_week(7), 42, taper_days=10, taper_cut=0.5)
    paths = simulate.run(draws, [plan], 1.0, 9)
    exact = model.predict([len(series.dose) + 7, len(series.dose) + H], np.r_[series.dose, np.array(plan.dose) - 1])
    for row, day in enumerate((7, H)):
        test = paths["Plan"][day] + paths["noise"][day]
        assert test.mean() == pytest.approx(exact.mean[row], abs=5 * test.std() / np.sqrt(len(test)))
        assert stats.kstest(exact_cdf(exact, row, test), "uniform").pvalue > 1e-3


def exact_cdf(mixture, row, values):
    one = response.Mixture(mixture.weight, np.repeat(mixture.loc[[row]], 500, 0), np.repeat(mixture.scale[[row]], 500, 0), mixture.df)
    return one.cdf(values[:500])


def test_recovers_response_and_ranks_scenarios_by_known_truth():
    series = athlete(3, weeks=40, every=3)
    draws = simulate.draw(fit(series), 4000, 1)
    plans = [simulate.block("Hold", even_week(7), 42), simulate.block("Taper", even_week(7), 42, taper_days=14, taper_cut=0.5),
             simulate.block("Overreach", even_week(11), 42)]
    end = {p.name: component(np.r_[series.dose, np.array(p.dose) - 1], np.array([38.0, 8.0]))[-1] @ [9.0, -7.5] for p in plans}
    rows = {r["scenario"]: r for r in simulate.summarise(simulate.run(draws, plans, 1.0, 1), 42, "Hold")["rows"]}
    for name in ("Taper", "Overreach"):
        assert rows[name]["delta_low95"] < end[name] - end["Hold"] < rows[name]["delta_high95"]
    assert rows["Hold"]["delta_mean"] == 0 and rows["Hold"]["mcse_delta"] == 0


def test_influence_reproduces_a_path_difference(draws):
    few = draws.take(slice(0, 50))
    plan = np.ones(20)
    other = plan.copy()
    other[6] = 0
    paths = simulate.run(few, [simulate.Plan("a", tuple(plan)), simulate.Plan("b", tuple(other))], 1.0, 1)
    assert np.allclose(paths["a"][20] - paths["b"][20], simulate.influence(few, np.array([14]))[0])


def test_worst_case_equals_exhaustive_search(draws):
    few, dose = draws.take(slice(0, 200)), np.zeros(21)
    dose[[0, 3, 7, 10, 14, 18, 20]] = [2, 3, 1, 4, 2, 3, 2]
    plan, session = simulate.Plan("p", tuple(dose)), np.flatnonzero(dose)

    def loss(change):
        paths = simulate.run(few, [plan, simulate.Plan("q", tuple(dose * change))], 1.0, 1)
        return (paths["p"][21] - paths["q"][21]).mean()

    best = max(loss(_change(21, session, missed, signs)) for k in range(3) for missed in itertools.combinations(session, k)
               for signs in itertools.product((0.8, 1.2), repeat=len(session)))
    assert simulate.worst_case(few, plan, 1.0, 21, missed=2, deviation=0.2)["loss"] == pytest.approx(best)


def _change(days, session, missed, signs):
    change = np.ones(days)
    change[session] = signs
    change[list(missed)] = 0
    return change


def test_sensitivity_assigns_variance_where_it_arises(draws):
    certain = draws.take(np.zeros(500, int))
    ranges = {"volume": (5 / 7, 9 / 7), "adherence": (0.7, 1.0)}
    only_design = {i["name"]: i for i in simulate.sensitivity(certain, 1.0, even_week(7), 28, 0, ranges, 1)["inputs"]}
    assert only_design["model uncertainty"]["total"] == pytest.approx(0, abs=1e-9)
    # y is proportional to weekly x adherence: first-order indices have a closed form
    vw, va = 16 / 12, 0.09 / 12
    total = 49 * va + 0.85**2 * vw + vw * va
    assert only_design["volume"]["first"] == pytest.approx(0.85**2 * vw / total, abs=0.03)
    assert only_design["adherence"]["first"] == pytest.approx(49 * va / total, abs=0.03)
    swapped = simulate.sensitivity(certain, 1.0, even_week(7), 28, 0, dict(reversed(ranges.items())), 1)
    assert swapped["inputs"][0]["name"] == "adherence" and swapped["inputs"][1] == only_design["volume"]


def test_adherence_and_dose_variation_keep_their_stated_meaning(draws):
    hold = simulate.Plan("Hold", (1.0,) * 28)
    paths = simulate.run(draws, [hold, simulate.Plan("Half", (1.0,) * 28, adherence=0.5), simulate.Plan("Planned half", (0.5,) * 28),
                                 simulate.Plan("Noisy", (1.0,) * 28, dose_cv=0.3)], 1.0, 2)
    se = 5 * paths["Half"][28].std() / np.sqrt(len(draws))
    assert paths["Half"][28].mean() == pytest.approx(paths["Planned half"][28].mean(), abs=se)
    assert paths["Noisy"][28].mean() == pytest.approx(paths["Hold"][28].mean(), abs=se)


def test_forecasts_use_only_the_past(series):
    whole = response.validate(series, ("fitness_fatigue",), steps=1)["fitness_fatigue"]["forecasts"]
    changed = Series(series.dose, series.day, np.r_[series.y[:-3], series.y[-3:] + 50])
    again = response.validate(changed, ("fitness_fatigue",), steps=1)["fitness_fatigue"]["forecasts"]
    assert [r["mean"] for r in whole[:-2]] == [r["mean"] for r in again[:-2]]
    assert whole[-1]["mean"] != again[-1]["mean"]


def test_gate_accepts_a_clear_response_and_rejects_none():
    gate = lambda s: response.support(response.validate(s, ("fitness_fatigue", *response.LOAD_FREE), steps=1), "fitness_fatigue")  # noqa: E731
    assert gate(athlete(3, weeks=30, every=4))["supported"]
    assert not gate(athlete(3, effect=(0, 0), weeks=30, every=4))["supported"]


def test_validated_horizon_stops_at_the_first_unproven_bin():
    row = lambda a, b, origins=9, cover=0.9, longest=None: dict(from_day=a, to_day=b, origins=origins, coverage80=cover, longest=longest or b)  # noqa: E731
    assert response.validated_horizon([row(1, 7), row(8, 14), row(15, 28, longest=25)]) == 25
    assert response.validated_horizon([row(1, 7), row(8, 14, cover=0.4), row(15, 28)]) == 7
    assert response.validated_horizon([row(1, 7), row(15, 28)]) == 7
    assert response.validated_horizon([row(8, 14)]) == 14
    assert response.validated_horizon([row(1, 7, origins=4)]) == 0


@pytest.mark.parametrize("make", [
    lambda: Series(np.array([1, np.nan]), np.array([1]), np.array([1.0])), lambda: Series(np.ones(5), np.array([3, 3]), np.ones(2)),
    lambda: Series(np.ones(5), np.array([9]), np.ones(1)), lambda: fit(Series(np.ones(9), np.arange(3), -np.ones(3))),
    lambda: fit(athlete(), "magic"), lambda: simulate.block("x", even_week(-1), 28),
])
def test_refuses_invalid_input(make):
    with pytest.raises(Refusal):
        make()


def test_simulation_refuses_ambiguous_runs(draws):
    for plans in ([simulate.Plan("a", (1,)), simulate.Plan("a", (2,))], [simulate.Plan("a", (1,)), simulate.Plan("b", (1, 2))],
                  [simulate.Plan("noise", (1,))], [simulate.Plan("a", (-1,))], [simulate.Plan("a", (1,), adherence=1.4)]):
        with pytest.raises(Refusal):
            simulate.run(draws, plans, 1.0, 1)
