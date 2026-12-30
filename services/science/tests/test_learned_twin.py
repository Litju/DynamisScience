"""The learned twin against dense joint Gaussians, and against its own promise not to look ahead."""
import numpy as np
import polars as pl
import pytest
from scipy import integrate, stats

from dynamis_science.lab import learned
from dynamis_science.lab.response import Refusal
from scripts.qualify_learned import ask, squad


def small(kind, seed=1):
    rng = np.random.default_rng(seed)
    rows = [(i, float(t) + .5 * c, c, float(rng.normal())) for i in range(3) for t in range(1, 9, 2) for c in (0, 1) if rng.random() < .8]
    doses = rng.gamma(2, .5, (3, 12))
    model = learned.Model(kind, 2, learned.Panel(rows, doses, 2))
    return model, rows, doses, model.centre + .3 * rng.normal(size=len(model.centre))


def dense(model, p, rows, doses, extra=()):
    """Full covariance over every reading, written out from the definition, fixed effects included as random."""
    v = dict(zip(model.names, p))
    tau = [np.exp(v["tau"])] if model.kind else []
    if model.kind == 3:
        tau.append(tau[0] / (1 + np.exp(-v["share"])))
    k = np.exp(v["saturation"]) if model.kind == 2 else 0

    def load(i, t, rate):
        return sum(doses[i, d] / (1 + k * doses[i, d]) * np.exp(-(t - d) / rate) for d in range(doses.shape[1]) if d < t)
    every = [*rows, *extra]
    E = np.array([[load(i, t, rate) for rate in tau] for i, t, *_ in every]).reshape(len(every), len(tau))
    E = (E - E[:len(rows)].mean(0)) / E[:len(rows)].std(0) if tau else E
    l = np.array([1 if c == 0 else v["gain1"] for _, _, c, *_ in every])
    K = np.zeros((len(every),) * 2)
    for a, (i, t, c, *_) in enumerate(every):
        for b, (j, u, e, *_) in enumerate(every):
            same = i == j
            K[a, b] = l[a] * l[b] * (.25 * E[a] @ E[b] + same * (np.exp(2 * v["level"]) + np.exp(2 * v["state"]) * np.exp(-abs(t - u) / np.exp(v["memory"]))
                                                                 + (np.exp(2 * v["response"]) * E[a, 0] * E[b, 0] if tau else 0))) + (c == e)
            if a == b:
                K[a, b] += np.exp(2 * v[f"noise{c}"])
    return K


def test_a_draw_lost_to_rounding_gets_no_weight_and_changes_no_other():
    model, _, _, p = small(1)
    lost = p.copy()
    lost[model.names.index("level")], lost[model.names.index("state")] = 12, -60
    lost[[i for i, n in enumerate(model.names) if n.startswith("noise")]] = -60
    with pytest.raises(np.linalg.LinAlgError):
        model.evaluate(lost[None], parts=True)
    alone = model.evaluate(p[None])[0]
    together = model.evaluate(np.stack([p, lost, p]))
    assert together[0] == together[2] == pytest.approx(alone, abs=1e-12) and together[1] == -1e12


@pytest.mark.parametrize("kind", [0, 1, 2, 3])
def test_likelihood_and_forecast_match_the_full_joint_normal(kind):
    model, rows, doses, p = small(kind)
    y = np.array([q[3] for q in rows])
    want = stats.multivariate_normal(np.zeros(len(y)), dense(model, p, rows, doses)).logpdf(y) + stats.norm.logpdf(p, model.centre, model.width).sum()
    assert model.evaluate(p[None])[0] == pytest.approx(want, abs=1e-8)

    model.draws, model.weights = p[None], np.ones(1)
    model.thin(np.random.default_rng(0), 1)
    mine = [(t, c, v) for i, t, c, v in rows if i == 1]
    mean, var = model.predict(1, *zip(*mine), doses[1], 11., 1)
    K = dense(model, p, rows, doses, [(1, 11., 1)])
    w = np.linalg.solve(K[:-1, :-1], K[:-1, -1])
    assert mean[0] == pytest.approx(w @ y, abs=1e-8) and var[0] == pytest.approx(K[-1, -1] - w @ K[:-1, -1], abs=1e-8)

    if kind:            # the effect of other doses is the change in the forecast, with the state and noise cancelled
        other = doses[1].copy()
        other[9:] = 0
        shift, _ = model.predict(1, *zip(*mine), doses[1], 11., 1, other=other)
        assert shift[0] == pytest.approx(mean[0] - model.predict(1, *zip(*mine), other, 11., 1)[0][0], abs=1e-8)


def test_scores_match_numerical_integration():
    w, m, v = np.array([.3, .7]), np.array([0., 2.]), np.array([1., .25])
    law = lambda x: float(w @ stats.norm.cdf((x - m) / np.sqrt(v)))      # noqa: E731
    crps, loss, hit, below = learned.scores(w, m, v, 1.2)
    assert crps == pytest.approx(integrate.quad(lambda x: law(x) ** 2, -12, 1.2)[0] + integrate.quad(lambda x: (1 - law(x)) ** 2, 1.2, 12)[0], abs=1e-7)
    assert loss == pytest.approx(-np.log(w @ stats.norm.pdf(1.2, m, np.sqrt(v)))) and below == pytest.approx(law(1.2)) and hit


@pytest.fixture(scope="module")
def frame():
    return squad(np.random.default_rng(5), persons=6, days=36)


RUN = dict(outcomes=["force"], check_from_day=18, cutoff_day=30, forecast_day=32)


def test_the_twin_learns_noise_and_never_looks_ahead(frame):
    out = ask(frame, **RUN)
    late = pl.col("known") > 30
    changed = frame.with_columns(force=pl.when(late).then(pl.col("force") + 5000).otherwise(pl.col("force")), dose=pl.when(late).then(pl.col("dose") * 9).otherwise(pl.col("dose")))
    assert ask(changed, **RUN)["tables"] == out["tables"]
    noise = out["tables"][3]["rows"][0]
    assert noise[3] < 12 < noise[4]
    assert sum(q[1] for q in out["tables"][4]["rows"]) == pytest.approx(100)


def test_doses_are_bound_to_each_forecast_origin():
    doses = {(0, d): (float(d), d) for d in range(6)}
    values, replaced = learned.forecast_doses(0, doses, 5.5, 2, 100)
    assert values.tolist() == [0, 1, 2, 3, 100, 100] and replaced == 2
    doses[0, 4] = 999, 4
    assert learned.forecast_doses(0, doses, 5.5, 2, 100)[0].tolist() == values.tolist()
    doses[0, 1] = 1, 4
    with pytest.raises(Refusal, match="forecast origin"):
        learned.forecast_doses(0, doses, 5.5, 2, 100)


def test_later_exposure_cannot_change_an_earlier_prediction(frame):
    out = ask(frame, **RUN)
    first = out["tables"][5]["rows"][0]
    hidden = (pl.col("known") > first[1]-2) & (pl.col("known") < first[1])
    changed = frame.with_columns(dose=pl.when(hidden & pl.col("dose").is_not_null())
                                 .then(450.).otherwise(pl.col("dose")))
    assert not frame.equals(changed)
    assert ask(changed, **RUN)["tables"][5]["rows"][0] == first


def test_unsupported_data_are_refused(frame):
    with pytest.raises(Refusal, match="no dose for day 3"):
        ask(frame.filter(~((pl.col("who") == "P02") & (pl.col("day") == 3) & pl.col("dose").is_not_null())), **RUN)
    with pytest.raises(Refusal, match="must vary"):
        ask(frame.with_columns(dose=pl.when(pl.col("dose").is_not_null()).then(100.)), **RUN)
    with pytest.raises(Refusal, match="6 and 60 persons"):
        ask(frame.filter(pl.col("who") != "P05"), **RUN)
    with pytest.raises(Refusal, match="not earlier"):
        ask(frame.with_columns(known=pl.col("day") - 1), **RUN)
