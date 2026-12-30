"""Several outcomes and groups in one model: agreement with one dense normal distribution, known truth, missing outcomes, refusals."""
import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import analyse, engines, joint
from dynamis_science.lab.engines import Budget
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.qualify_joint import BASE, study
from dynamis_science.lab.response import Refusal

pytestmark = pytest.mark.skipif(not next(s for s in engines.status() if s["engine"] == "julia")["available"], reason="Julia is not on this computer")
KINDS = {"who": dict(type="category", role="subject", unit=None), "day": dict(type="date", role="time", unit=None), "role": dict(type="category", role=None, unit=None), "weight": dict(type="number", role=None, unit="kg"),
         "x": dict(type="number", role=None, unit="min"), "jump": dict(type="number", role=None, unit="cm"), "sprint": dict(type="number", role=None, unit="s")}
ASK = dict(method="respond", outcomes=["jump", "sprint"], exposures=["x"], moderators=["role"], fades_from=5, fades_to=80)


def go(frame, **more):
    return analyse.run(frame, {k: v for k, v in KINDS.items() if k in frame.columns}, analyse.Analyse(sheet="x", run=ASK | more).run)


@pytest.mark.parametrize("candidate,baseline,people,reason", [
    ([1, 2, 3], [2, 3, 4], ["A", "A", "A"], "three held-out people"),
    ([1, 2, 3], [2, 3, 4], ["A", "B", "C"], "no variation"),
    ([0, 0, 0], [0, 0, 0], ["A", "B", "C"], "no variation"),
])
def test_held_out_inference_refuses_unsupported_intervals(candidate, baseline, people, reason):
    reported = joint._score_difference(np.array(candidate), np.array(baseline), np.array(people))
    assert reported["difference"][1:] == [None, None]
    assert reported["verdict"] == "no clear difference" and reason in reported["reason"]
    assert reported["gain_percent"] is None or np.isfinite(reported["gain_percent"])


def test_held_out_inference_uses_people_as_the_independent_units():
    from scipy.stats import t

    reported = joint._score_difference(np.array([1, 2, 3, 4]), np.array([2, 6, 5, 7]), np.array(["A", "A", "B", "C"]))
    gaps = np.array([-2.5, -2.0, -3.0])
    expected = t.interval(.95, 2, loc=gaps.mean(), scale=gaps.std(ddof=1) / np.sqrt(3))
    assert reported["difference"] == pytest.approx([gaps.mean(), *expected])
    assert reported["verdict"] == "better"


def test_the_worker_agrees_with_one_dense_normal():
    """Log posterior, shared effects and own effects from the full covariance matrix over persons, outcomes and days."""
    rng, P, span = np.random.default_rng(4), 5, 60.
    rows = []       # person, outcome, time; some outcomes missing on some days
    for p in range(P):
        for d in np.sort(rng.choice(np.arange(3., 60), 6, False)):
            rows += [(p, o, d) for o in range(2) if rng.random() < .8]
    p, o, t = np.array(sorted(rows)).T
    p, o, n = p.astype(int), o.astype(int), len(rows)
    y, day = rng.normal(size=n) + p, np.unique(np.c_[p, t], axis=0, return_inverse=True)[1].reshape(-1)
    amount = rng.gamma(2, 1, (P, 60))
    usual, M, pool = amount.mean(1), np.c_[np.ones(P), np.arange(P) < 2, np.arange(P) >= 2].astype(float), np.array([0., 1, 1])
    tau, walk, pull, A, B = np.array([[8.], [20.]]), np.array([.7, .4]), np.array([.5, .3]), rng.normal(size=(4, 6)), rng.normal(size=(2, 4))
    G, R, X, prior = A @ A.T / 6, B @ B.T / 4, np.c_[np.ones(n), t / 60], np.array([10., 5])
    out, _ = engines.run("julia", "joint", dict(outcomes=2, span=span, drift=1, draws=4, warm=1, thin=1), dict(outcome=y, time=t, person=p + 1., which=o + 1., day=day + 1., shared=X, moderators=M[p], pool=pool, event_person=np.repeat(np.arange(1., 6), 60),
                         event_term=np.ones(300), event_time=np.tile(np.arange(60.), P), event_amount=amount.reshape(-1), usual=usual[:, None], begins=np.zeros((P, 1)), fade_low=np.array([3.]), fade_high=np.array([50.]), scale=np.array([2.]), prior=prior,
                         check_tau=tau, check_walk=walk, check_pull=pull, check_own=G, check_scatter=R), outputs=("log_posterior", "beta", "own"), budget=Budget(120, 1536))
    F = np.array([(np.expm1(1 / tau[k, 0]) * sum(amount[i, s] * np.exp(-(a - s) / tau[k, 0]) for s in range(60) if s < a) - usual[i] * (1 - np.exp(-a / tau[k, 0]))) / 2 for i, k, a in zip(p, o, t)])
    Z = np.zeros((n, 4))
    Z[np.arange(n), 2 * o], Z[np.arange(n), 2 * o + 1] = 1, F
    same, first = p[:, None] == p, np.array([t[(p == i) & (o == k)].min() for i, k in zip(p, o)])
    V = same * (Z @ G @ Z.T) + same * (o[:, None] == o) * (walk[o] ** 2 / span)[:, None] * (np.minimum.outer(t, t) - first) + (day[:, None] == day) * R[np.ix_(o, o)]
    W, sd = np.zeros((n, 10)), np.concatenate([np.r_[prior, 5, pull[k], pull[k]] for k in range(2)])
    for k in range(2):
        W[:, 5 * k:5 * k + 5] = (o == k)[:, None] * np.c_[X, F[:, None] * M[p]]
    full = V + W @ np.diag(sd ** 2) @ W.T
    half = lambda x: np.log1p(x) - np.log1p(x ** 2)       # noqa: E731

    def spreads(S, a):
        k, inverse = len(S), np.linalg.inv(S)
        return -(2 + 2 * k) / 2 * np.linalg.slogdet(S)[1] - (2 + k) / 2 * np.log(2 * np.diag(inverse) + 1 / a ** 2).sum() + (k + 1) / 2 * np.log(np.diag(S)).sum()

    exact = -np.linalg.slogdet(full)[1] / 2 - y @ np.linalg.solve(full, y) / 2 + half(walk).sum() + (np.log1p(pull) - pull ** 2 / 8).sum() + spreads(G, np.array([5., 1, 5, 1])) + spreads(R, np.ones(2))
    assert out["log_posterior"] == pytest.approx(exact, abs=1e-6)
    beta = sd ** 2 * (W.T @ np.linalg.solve(full, y))
    assert out["beta"].reshape(-1) == pytest.approx(beta, abs=1e-7)
    e = np.linalg.solve(V, y - W @ beta)
    centre = np.array([G @ (Z[p == i].T @ e[p == i]) for i in range(P)])
    spread = np.array([np.sqrt(np.diag(G - G @ Z[p == i].T @ np.linalg.solve(V[np.ix_(p == i, p == i)], Z[p == i] @ G))) for i in range(P)])
    mean, sd = (out["own"][:, c].reshape(6, P).T[:, :4] for c in (0, 1))
    assert np.abs((mean - centre) / spread).max() < 5 / np.sqrt(4000) and sd == pytest.approx(spread, rel=.08)


@pytest.fixture(scope="module")
def kept(tmp_path_factory):
    folder = tmp_path_factory.mktemp("joint")
    frame, truth = study(41, BASE | dict(gap=.12))
    frame.write_csv(folder / "squad.csv")
    lab = Lab(folder / "ws")
    sheet = lab.call("add_sheet", dict(path=str(folder / "squad.csv"), name="Squad", columns={k: {a: b for a, b in v.items() if b} for k, v in KINDS.items()}, origin="SYNTHETIC"))["digest"]
    return dict(lab=lab, truth=truth, out=lab.call("analyse", dict(sheet=sheet, run=ASK)))


def test_known_truth_comes_back_with_a_third_of_one_outcome_missing():
    frame, truth = study(41, BASE | dict(groups=(12, 4, 12), gap=.12, missing=.33))
    out = joint._compute(analyse.Sheet(frame, KINDS), analyse.Analyse(sheet="x", run=ASK).run, study_only=True)
    T = {t["title"].split(" (")[0]: t["rows"] for t in out["tables"]}
    response = {(r[0].split()[0], r[2]): r[5:] for r in T["Response to 10% more for a long time"]}
    for j, outcome in enumerate(("jump", "sprint")):
        for g in (0, 2):
            low, high = response[outcome, f"role: R{g}"]
            assert low < truth["response"][j][g] < high
    assert not any("R1" in r[2] for r in T["Response to 10% more for a long time"] + T["Differences in response"])        # four persons: counted, never reported
    assert any("fewer than 8 persons: role: R1 (4)" in c for c in out["cautions"]) and any("not assigned at random" in c for c in out["cautions"])
    assert any("sprint is missing on" in c and "6 of 10" in c for c in out["cautions"]) and not any("jump is missing on" in c for c in out["cautions"])
    low, high = next(r[4:] for r in T["What moves together"] if r[1].startswith("Scatter"))
    assert low < truth["linked"] < high < 0
    assert out["evaluation"]["against"]["Own usual level"]["verdict"] == "better" and set(out["evaluation"]["against"]) == {"Same model, no groups", "Each outcome by itself", "Own usual level"}


@pytest.mark.parametrize("settings, reason", [
    (dict(groups=(10, 10, 10, 10)), "more than two groups"),
    (dict(chosen_missing=True), "unmatched test dates"),
    (dict(missing=.33), "unmatched test dates"),
])
def test_unsupported_joint_intervals_never_reach_the_worker(settings, reason, monkeypatch):
    monkeypatch.setattr(joint, "_fit", lambda *a: pytest.fail("ineligible fit"))
    with pytest.raises(Refusal, match=reason):
        go(study(41, BASE | settings)[0])


def test_a_stored_result_can_be_made_again(kept):
    assert not any(t["title"].startswith("What moves together") for t in kept["out"]["tables"])
    assert any("correlations withheld" in c for c in kept["out"]["cautions"])
    assert kept["lab"].call("replay", dict(digest=kept["out"]["digest"]))["matches"]


def test_what_cannot_be_told_is_refused():
    frame, _ = study(5, BASE)
    also = frame.with_columns(pl.col("role").alias("cohort"), (pl.col("who") + pl.col("day").dt.month().cast(pl.String)).alias("moving"))
    kinds = KINDS | {k: KINDS["role"] for k in ("cohort", "moving")}

    def why(f=frame, **more):
        with pytest.raises(Refusal) as e:
            analyse.run(f, {k: v for k, v in kinds.items() if k in f.columns}, analyse.Analyse(sheet="x", run=ASK | more).run)
        return str(e.value)

    assert "at least two groups of 8" in why(study(5, BASE | dict(groups=(16, 7)))[0])
    assert "changes within a person" in why(also, moderators=["moving"])
    assert "same information" in why(also, moderators=["role", "cohort"])
    assert "at least 20 persons" in why(study(5, BASE | dict(groups=(8, 8)))[0], moderators=["weight"])
    assert "use Models" in why(outcomes=["jump"], moderators=[])
    assert "Use every column once" in why(outcomes=["jump", "x"])
    assert "cannot change the response" in why(moderators=["jump"])
    three = study(5, BASE | dict(groups=(8, 8, 8)))[0]
    assert "no tests of one of the outcomes" in why(three.with_columns(pl.when(pl.col("role") != "R2").then(pl.col("sprint")).alias("sprint")))
    assert "at least 12 persons" in why(frame.filter(pl.col("who") < "P10"), moderators=[])
