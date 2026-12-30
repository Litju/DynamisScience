"""The Model Lab: agreement with one dense normal distribution, known truth, judging on later dates, revisions and refusals."""
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import engines, lab as lab_module, methods, models
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Limit, Refusal

pytestmark = pytest.mark.skipif(not next(s for s in engines.status() if s["engine"] == "julia")["available"], reason="Julia is not on this computer")
FADE = 25.


def riders(seed=1, persons=16, days=200, effect=.12, spread=.04, noise=.9, tests=14):
    """Cyclists: minutes per day, fading over 25 days, move VO2max. (tests, minutes, the true fading average per rider and day)."""
    rng, a, b, truth = np.random.default_rng(seed), [], [], {}
    for i in range(persons):
        x = rng.gamma(2, 20, days) * (1 + .6 * np.sin(np.arange(days) / 20 + rng.uniform(0, 6))) * (rng.random(days) < .7)
        usual, F, dev = x.mean(), 0., np.zeros(days)
        for d in range(days):
            dev[d] = F - usual * (1 - np.exp(-d / FADE))
            F = (F + x[d] * np.expm1(1 / FADE)) * np.exp(-1 / FADE)
        own, level = rng.normal(effect, spread), rng.normal(55, 5)
        for d in np.sort(rng.choice(np.arange(4, days), tests, False)):
            a.append(dict(rider=f"C{i:02}", day=date(2026, 1, 1) + timedelta(int(d)), vo2=float(level + own * dev[d] + rng.normal(0, noise))))
        b += [dict(rider=f"C{i:02}", day=date(2026, 1, 1) + timedelta(d), minutes=float(x[d])) for d in range(days)]
        truth[f"C{i:02}"] = (own, usual, dev)
    return pl.DataFrame(a), pl.DataFrame(b), truth


def columns(outcome, unit):
    return {"rider": dict(type="category", role="subject"), "day": dict(type="date", role="time"), outcome: dict(type="number", unit=unit)}


def bring(lab, folder, frame, name, outcome, unit):
    path = folder / f"{name}-{len(list(folder.iterdir()))}.csv"
    frame.write_csv(path)
    return lab.call("add_sheet", dict(path=str(path), name=name, columns=columns(outcome, unit), origin="SYNTHETIC"))["digest"]


ASK = dict(name="VO2 and minutes", outcome="vo2", exposures=[dict(column="minutes", fades_from=5, fades_to=80)])


@pytest.fixture(scope="module")
def kept(tmp_path_factory):
    folder = tmp_path_factory.mktemp("models")
    lab, (a, b, truth) = Lab(folder / "ws"), riders()
    early = date(2026, 1, 1) + timedelta(150)
    old = {k: bring(lab, folder, f.filter(pl.col("day") <= early), n, k, u) for f, n, k, u in ((a, "Tests", "vo2", "mL/kg/min"), (b, "Minutes", "minutes", "min"))}
    first = lab.call("fit_model", dict(sheet=old["vo2"], exposure_sheet=old["minutes"], **ASK))
    return dict(lab=lab, folder=folder, tests=a, minutes=b, truth=truth, first=first, old=old)


def test_the_worker_agrees_with_one_dense_normal():
    """Log posterior and own effects, from the full covariance matrix with the shared effects inside it."""
    rng = np.random.default_rng(3)
    n, P, person = 40, 5, np.repeat(np.arange(1., 6), 8)
    t = np.concatenate([np.sort(rng.choice(np.arange(3., 90), 8, False)) for _ in range(P)])
    z, y, group = (t - 45) / 90, rng.normal(size=n) + person, (person > 2).astype(float)
    who, when = np.repeat(np.arange(1., 6), 90), np.tile(np.arange(90.), P)
    amount = rng.gamma(2, 1, 450)
    usual, X, prior = amount.reshape(P, 90).mean(1)[:, None], np.c_[np.ones(n), group], np.array([10., 5, 5])
    out, _ = methods.call("panel", dict(draws=400, warm=400, thin=2, span=90, own_trend=1, drift=1), dict(outcome=y, time=t, person=person, shared=X, trend=z, event_person=who, event_term=np.ones(450), event_time=when, event_amount=amount,
                          usual=usual, begins=np.zeros((P, 1)), fade_low=np.array([3.]), fade_high=np.array([40.]), scale=np.array([2.]), own_response=np.array([1.]), prior=prior))
    lp, centre, spread = [], [], []
    same = person[:, None] == person
    first = np.array([t[person == p].min() for p in person])
    for th in out["theta"]:
        level, slope, resp, walk, tau = np.exp(th)
        F = np.array([(np.expm1(1 / tau) * sum(x * np.exp(-(a - s) / tau) for s, x in zip(range(90), amount[90 * int(p - 1):90 * int(p)]) if s < a) - usual[int(p - 1), 0] * (1 - np.exp(-a / tau))) / 2 for a, p in zip(t, person)])
        V = same * (level ** 2 + slope ** 2 * np.outer(z, z) + resp ** 2 * np.outer(F, F) + walk ** 2 / 90 * (np.minimum.outer(t, t) - first)) + np.eye(n)
        full = V + np.c_[X, F] @ np.diag(prior ** 2) @ np.c_[X, F].T
        rate = .1 + y @ np.linalg.solve(full, y) / 2
        half = lambda x, s: np.log1p(x) - np.log1p((x / s) ** 2)
        lp.append(-np.linalg.slogdet(full)[1] / 2 - 21 * np.log(rate) + half(level, 5) + half(slope, 1) + half(resp, 1) + half(walk, 1))
        cross = resp ** 2 * F * (person == 2)
        centre.append(cross @ np.linalg.solve(full, y))
        spread.append(rate / 20 * (resp ** 2 - cross @ np.linalg.solve(full, cross)))
    gap = out["log_posterior"] - np.array(lp)
    assert np.ptp(gap) < 1e-6      # equal up to a constant
    drawn, exact = out["own"].reshape(400, P, 4)[:, 1, 2], np.array(centre)
    assert abs((drawn - exact).mean()) < 4 * np.sqrt(np.mean(spread) / 400) and np.var(drawn - exact) == pytest.approx(np.mean(spread), rel=.35)


def test_known_truth_comes_back(kept):
    out, usual = kept["first"], np.mean([v[1] for v in kept["truth"].values()])
    est = {r[0]: r[1:] for r in out["tables"][0]["rows"]}
    effect, fade, scatter = est["minutes, 10% above usual for a long time"], est["minutes, fading time in days"], est["Scatter of one test (SD)"]
    assert effect[1] < .012 * usual < effect[2] and fade[1] < FADE < fade[2] and scatter[1] < .9 < scatter[2]
    assert out["usable"] and out["evaluation"]["gain_percent"] > 0
    own = [r[6] < .1 * kept["truth"][r[0]][0] * kept["truth"][r[0]][1] < r[7] for r in out["tables"][-1]["rows"]]
    assert np.mean(own) >= .75 and any("association" in c for c in out["cautions"])


def test_a_plan_is_the_arithmetic_of_the_model_and_stays_inside_the_records(kept):
    lab, plan = kept["lab"], lambda name, days, percent: dict(name=name, phases=[dict(days=days, percent=percent)])
    ask = dict(model=kept["first"]["digest"], days=42, smallest=.5, plans=[plan("As usual", 1, 100), plan("A fifth more", 42, 120)])
    out = lab.call("project_model", ask)
    fitted, panel, _ = lab.fitted(kept["first"]["digest"])
    steady = sum(20 * np.expm1(1 / fitted.tau[:, 0]) * np.exp(-(43 - d) / fitted.tau[:, 0]) for d in range(1, 43)) / 100        # a fifth more, faded to the morning after
    expected = np.mean([steady * fitted.cut["usual"][i, 0] / fitted.scale[0] * (fitted.beta[:, 1] + fitted.own[:, i, 2]) for i in range(16)], 0) * fitted.cut["within"]
    assert out["tables"][0]["rows"][0][1] == pytest.approx(np.median(expected), rel=1e-6)
    true = np.mean([own * usual for own, usual, _ in kept["truth"].values()]) * .2 * sum(np.expm1(1 / FADE) * np.exp(-(43 - d) / FADE) for d in range(1, 43))
    assert out["tables"][0]["rows"][0][2] < true < out["tables"][0]["rows"][0][3] and out["status"] == "MODELLED"
    with pytest.raises(Limit, match="the records hold"):
        lab.call("project_model", ask | dict(plans=[plan("As usual", 1, 100), plan("Stop", 42, 0)]))
    stop = lab.call("project_model", ask | dict(plans=[plan("As usual", 1, 100), plan("Stop", 42, 0)], accept_exploratory=True))
    assert stop["status"] == "EXPLORATORY" and stop["cautions"][0].startswith("Exploratory") and stop["tables"][0]["rows"][0][1] < 0
    with pytest.raises(Refusal, match="is not an exposure"):
        lab.call("project_model", ask | dict(plans=[dict(name="x", phases=[dict(days=2, percent=90, only="sleep")])]))
    with pytest.raises(Refusal, match="phases last"):
        lab.call("project_model", ask | dict(plans=[plan("x", 60, 110)]))
    assert lab.call("replay", dict(digest=out["digest"]))["matches"]
    record = lab.call("export", dict(digest=out["digest"], path=str(kept["folder"] / "plan.zip")))
    assert record["objects"] == 4      # the projection, its model and both sheets


def test_an_update_is_a_new_revision_and_says_what_changed(kept, monkeypatch):
    lab, first = kept["lab"], kept["first"]
    assert lab.call("check_model", dict(model=first["digest"]))["current"]
    before = lab.store.get(first["digest"], "fit_model")
    catalogue, source = lab_module._statistics_identity()
    with monkeypatch.context() as changed:
        assert source != "0" * 64
        changed.setattr(lab_module, "_statistics_identity", lambda: (catalogue, "0" * 64))
        stale = lab.call("check_model", dict(model=first["digest"]))
        assert not stale["current"] and {w["reason"] for w in stale["why"]} == {"program"}
    new = {k: bring(lab, kept["folder"], f, n, k, u) for f, n, k, u in ((kept["tests"], "Tests", "vo2", "mL/kg/min"), (kept["minutes"], "Minutes", "minutes", "min"))}
    stale = lab.call("check_model", dict(model=first["digest"]))
    assert not stale["current"] and {w["reason"] for w in stale["why"]} == {"data"} and len(stale["why"]) == 2
    second = lab.call("fit_model", dict(sheet=new["vo2"], exposure_sheet=new["minutes"], **ASK))
    assert second["evaluation"]["verdict"] == "better" and "better than the best simple forecast" in second["reading"]
    assert lab.store.get(first["digest"], "fit_model") == before and len(lab.store.history("model/VO2 and minutes")) == 2
    told = lab.call("compare_models", dict(older=first["digest"], newer=second["digest"]))
    later = kept["tests"].filter(pl.col("day") > date(2026, 1, 1) + timedelta(150))
    assert told["tables"][1]["rows"][0][0] == len(later) and told["tables"][1]["rows"][0][4] > 85 and "different revision" in told["reading"]
    assert lab.call("replay", dict(digest=first["digest"]))["matches"]


def test_an_effect_that_is_not_there_is_not_claimed(tmp_path):
    lab, (a, b, _) = Lab(tmp_path / "ws"), riders(seed=8, effect=0, spread=0)
    ids = [bring(lab, tmp_path, a, "Tests", "vo2", "mL/kg/min"), bring(lab, tmp_path, b, "Minutes", "minutes", "min")]
    out = lab.look("fit_model", dict(sheet=ids[0], exposure_sheet=ids[1], **ASK))
    assert out["reading"].startswith("No clear effect") and out["evaluation"]["verdict"] != "better" and not lab.store.history("model/")


@pytest.mark.parametrize("change, words", [
    (dict(outcome="day"), "not a number column"), (dict(exposures=[dict(column="vo2")]), "cannot be a|not a number column|has no values"),
    (dict(exposures=[dict(column="minutes", fades_from=5, fades_to=5.5)]), "range of fading times"),
    (dict(exposures=[dict(column="minutes", fades_to=20), dict(column="minutes", fades_from=10)]), "do not overlap"),
    (dict(shared=["rider"]), "cannot be a shared effect"),
])
def test_a_model_that_makes_no_sense_is_refused(kept, change, words):
    with pytest.raises(Refusal, match=words):
        kept["lab"].call("fit_model", dict(sheet=kept["old"]["vo2"], exposure_sheet=kept["old"]["minutes"], **ASK) | change)


def test_too_few_persons_and_negative_or_missing_exposure_are_refused(kept, tmp_path):
    lab, a, b = Lab(tmp_path / "ws"), kept["tests"], kept["minutes"]
    fit = lambda x, y: lab.call("fit_model", dict(sheet=bring(lab, tmp_path, x, "a", "vo2", None), exposure_sheet=bring(lab, tmp_path, y, "b", "minutes", None), **ASK))
    with pytest.raises(Refusal, match="at least 5 persons"):
        fit(a.filter(pl.col("rider") < "C04"), b)
    with pytest.raises(Refusal, match="negative"):
        fit(a, b.with_columns(pl.col("minutes") - 5))
    with pytest.raises(Refusal, match="not zero"):
        fit(a, b.with_columns(minutes=pl.when(pl.int_range(0, len(b)) % 3 == 0).then(None).otherwise(pl.col("minutes"))))


def test_the_score_of_a_forecast_is_the_known_one():
    from scipy import stats
    x = np.random.default_rng(0).normal(size=(40000, 1))
    z = 1.2
    assert models.crps(x, np.array([z]))[0] == pytest.approx(z * (2 * stats.norm.cdf(z) - 1) + 2 * stats.norm.pdf(z) - 1 / np.sqrt(np.pi), abs=.01)


def test_one_exposure_never_silently_ignores_other_phase_changes():
    import pytest
    from dynamis_science.lab.models import Phase,daily
    from dynamis_science.lab.response import Refusal
    phase = Phase(days=1,only="run",each={"lift":125})
    with pytest.raises(Refusal,match="only one exposure"):
        daily([phase],1,["run","lift"])
    assert daily([Phase(days=1,each={"run":90,"lift":110})],1,["run","lift"]).tolist()==[[.9],[1.1]]
