"""Finding a plan: exactness against brute force, limits, held-back draws, and what the model cannot know."""
import itertools

import numpy as np
import pytest

from dynamis_science.lab import models, search
from dynamis_science.lab.response import Limit, Refusal
from test_lab_models import kept, pytestmark  # noqa: F401

FREE = dict(accept_exploratory=True)


@pytest.mark.parametrize("share,expected", [(0.2, 0), (1 / 3, 0), (0.5, 10 / 3), (1, 10)])
def test_expected_shortfall_integrates_fractional_draw_mass(share, expected):
    assert search.shortfall(np.array([20.0, 0.0, 10.0]), share) == pytest.approx(expected)


def test_fractional_tail_floor_and_empty_constraints():
    # At x=1 the worst half has mass 1.5 and mean (-10 + 0/2)/1.5.
    A = np.array([[-10.], [0.], [100.]])
    bounds = [(0., 1.)]
    assert search._solve(A, .5, [], bounds) == pytest.approx([0])
    solve = search._range_problem(A, .5, [], bounds, -1.)
    assert solve(np.array([-1.])) == pytest.approx([0])
    assert solve(np.array([1.])) == pytest.approx([.15])
    assert search._solve(np.c_[A, A], .5, [], bounds * 2, np.array([[1., -1.]])) == pytest.approx([0, 0])


@pytest.mark.parametrize('worlds', [.1, 1.0])
def test_plan_ranges_preserve_the_selected_objective(monkeypatch, worlds):
    from types import SimpleNamespace as N

    # A unit increase loses 10 in bad worlds and gains 100 in good ones.
    # The worst tenth therefore permits only a 0.1 increase for a loss of 1.
    A = np.array([[-10.], [100.], [100.]] * 4)
    monkeypatch.setattr(search, 'coefficients', lambda *args: A)
    monkeypatch.setattr(search, 'project', lambda *args: dict(tables=[], cautions=[]))
    fitted = N(exposures=[N(column='load')], cut=dict(persons=['P']))
    panel = N(r=N(outcome='test'), end=0)
    request = search.SearchPlans(model='synthetic', phases=[1], worlds=worlds, smallest=1,
        limits=[dict(lowest=100, highest=200)], accept_exploratory=True)
    ticks = []
    result = search.search(fitted, panel, dict(usable=True, unit='u'), request, tick=ticks.append)
    assert ticks == sorted(ticks) and .5 in ticks
    row = result['tables'][0]['rows'][0]
    selected = A[np.random.default_rng(request.seed).permutation(len(A))[:len(A)//2], 0]
    if worlds < 1:
        assert selected.min() == -10 and np.sum(selected == -10) >= worlds * len(selected)
        assert row[4:] == pytest.approx([100, 110])
    else:
        assert row[4:] == pytest.approx([200 - 100 / selected.mean(), 200])

    def cancel(progress):
        if progress > .3:
            raise InterruptedError

    with pytest.raises(InterruptedError):
        search.search(fitted, panel, dict(usable=True, unit='u'), request, tick=cancel)


def test_weights_are_the_sum_over_days():
    tau, lengths = np.array([4., 30.]), [3, 5, 2]
    for at in (2, 8, 10):
        days = [range(1, 4), range(4, 9), range(9, 11)]
        slow = [[sum(np.expm1(1 / t) * np.exp(-(at + 1 - d) / t) for d in g if d <= at) for g in days] for t in tau]
        assert np.allclose(search.weights(tau, lengths, at), slow)


def test_the_program_finds_what_brute_force_finds():
    A = np.random.default_rng(5).normal([.3, -.1, .2], .4, (60, 3))
    grid = [g for g in itertools.product(np.linspace(-.5, .5, 21), repeat=3) if abs(sum(g)) < 1e-9 or sum(g) < 0]
    for share in (1, .25):
        x = search._solve(A, share, [(np.ones(3), 0.)], [(-.5, .5)] * 3)
        score = lambda v: search.shortfall(A @ np.array(v), share)      # noqa: B023,E731
        assert max(map(score, grid)) <= score(x) + 1e-9 and x.sum() <= 1e-9


def test_a_plan_keeps_every_limit_and_agrees_with_the_projection(kept):      # noqa: F811
    lab, ask = kept["lab"], dict(model=kept["first"]["digest"], phases=[10, 10, 8], no_short_tiredness=True, limits=[dict(lowest=70, highest=125, average_from=95, average_to=100, step=30)], worlds=.25, smallest=.05)
    out = lab.call("search_plans", ask)
    v = np.array(out["plan"]["percent"]["minutes"])
    assert v.min() >= 70 - 1e-6 and v.max() <= 125 + 1e-6 and 95 - 1e-6 <= v @ [10, 10, 8] / 28 <= 100 + 1e-6 and np.abs(np.diff(np.r_[100, v])).max() <= 30 + 1e-6
    assert v[2] > v[0]       # what is done last has faded least
    plans = [dict(name="As usual", phases=[dict(days=28)]), dict(name="x", phases=[dict(days=d, percent=p) for d, p in zip((10, 10, 8), v)])]
    shown = lab.look("project_model", dict(model=ask["model"], days=28, plans=plans))
    assert shown["tables"][0]["rows"][0][1] == pytest.approx(out["gain"][0], abs=.02)       # all draws against the half that judged
    for row in out["tables"][0]["rows"]:
        assert row[4] - 1e-6 <= row[3] <= row[5] + 1e-6
    front = [r[1] for r in out["tables"][2]["rows"]]
    assert front == sorted(front) and any("short tiredness" in c for c in out["cautions"]) and any("limit you set" in c for c in out["cautions"])
    assert lab.call("replay", dict(digest=out["digest"]))["matches"]
    assert lab.call("export", dict(digest=out["digest"], path=str(kept["folder"] / "search.zip")))["objects"] == 4


def test_limits_that_cannot_be_met_are_named(kept):      # noqa: F811
    lab, model = kept["lab"], kept["first"]["digest"]
    with pytest.raises(Refusal, match="Without the highest average of minutes there would be one"):
        lab.look("search_plans", dict(model=model, no_short_tiredness=True, limits=[dict(lowest=110, highest=130, average_to=100)]))
    with pytest.raises(Refusal, match="not an exposure"):
        lab.look("search_plans", dict(model=model, no_short_tiredness=True, limits=[dict(exposure="sleep")]))
    with pytest.raises(Refusal, match="the limit on"):
        lab.look("search_plans", dict(model=model, no_short_tiredness=True, limits=[dict(lowest=100, highest=120)], guards=[dict(model=model, most=-1)]))


def test_another_model_is_protected_and_the_recorded_range_holds(kept):      # noqa: F811
    lab, model = kept["lab"], kept["first"]["digest"]
    free = lab.look("search_plans", dict(model=model, no_short_tiredness=True, limits=[dict(lowest=80, highest=120)]))
    held = lab.look("search_plans", dict(model=model, no_short_tiredness=True, limits=[dict(lowest=80, highest=120)], guards=[dict(model=model, most=.1)]))
    assert free["gain"][0] > .3 and held["gain"][0] == pytest.approx(.1, abs=.02) and held["tables"][3]["title"].startswith("The other models")
    far = dict(model=model, no_short_tiredness=True, phases=[60, 60], limits=[dict(lowest=0, highest=300)])
    assert max(lab.look("search_plans", far)["plan"]["percent"]["minutes"]) < 299       # the records end the search, not the limit
    assert max(lab.look("search_plans", far | FREE)["plan"]["percent"]["minutes"]) == pytest.approx(300)


def test_a_model_that_lost_to_a_simple_forecast_makes_no_plans(kept):      # noqa: F811
    f, panel, body = kept["lab"].fitted(kept["first"]["digest"])
    with pytest.raises(Limit, match="simple forecast"):
        search.search(f, panel, body | dict(usable=False), search.SearchPlans(model="x", no_short_tiredness=True))


def test_a_short_tiredness_makes_a_taper():
    """Known draws: one lasting gain and one short loss from the same exposure. The best plan must end with less."""
    from types import SimpleNamespace as N
    n = 200
    f = N(tau=np.c_[np.full(n, 40.), np.full(n, 6.)], beta=np.c_[np.zeros(n), np.full(n, 1.), np.full(n, -1.6)], own=np.zeros((n, 1, 5)), sigma=np.ones(n), shared_n=1, scale=np.ones(2),
          exposures=[models.Exposure(column="load"), models.Exposure(column="load")], cut=dict(usual=np.ones((1, 2)), within=1.))
    A = search.coefficients(f, [0], ["load"], [14, 14, 7, 7], 42)
    x = search._solve(A, .2, [(np.array([1, 1, .5, .5]) / 3, 0.)], [(-.5, .3)] * 4)
    assert x[3] == pytest.approx(-.5) and x[0] > x[3]


def test_no_plan_unless_the_model_was_asked_about_short_tiredness(kept):      # noqa: F811
    lab = kept["lab"]
    body = lab.store.get(kept["first"]["digest"], "fit_model")
    f, panel, _ = lab.fitted(kept["first"]["digest"])
    ask = dict(model="x", phases=[14, 14], limits=[dict(lowest=80, highest=120)])
    for more in ({}, FREE):       # accepting what lies outside the records is not the same statement
        with pytest.raises(Limit, match="never asked whether minutes"):
            search.search(f, panel, body, search.SearchPlans(**ask, **more))
    assert "rests on your statement" in search.search(f, panel, body, search.SearchPlans(**ask, no_short_tiredness=True))["cautions"][0]


def test_pareto_sweep_honours_average_limits_and_joint_slopes(monkeypatch):
    from types import SimpleNamespace as N

    monkeypatch.setattr(search, "coefficients", lambda *args: np.full((20, 1), 4.))
    monkeypatch.setattr(search, "project", lambda *args: dict(tables=[], cautions=[]))
    model = N(exposures=[N(column="load")], cut=dict(persons=["P"]))
    request = search.SearchPlans(model="synthetic", phases=[1], limits=[dict(average_from=90, average_to=110)], **FREE)
    result = search.search(model, N(r=N(outcome="test"), end=0), dict(usable=True, unit="u"), request)
    assert result["status"] == "EXPLORATORY"
    assert any("Coverage failed" in c for c in result["cautions"])
    front = next(t for t in result["tables"] if t["title"].startswith("Sampled Pareto"))
    assert len(front["rows"]) == 7
    for total, mean, low, high, tail, dose in front["rows"]:
        assert 89.99999 <= dose <= 110.00001
        assert dose == pytest.approx(total)
        assert [mean, low, high, tail] == pytest.approx([4 * (dose / 100 - 1)] * 4, abs=1e-8)
    slopes = next(t for t in result["tables"] if t["title"].startswith("Model sensitivity"))
    assert slopes["rows"][0][2:] == pytest.approx([.04] * 3)


def test_study_oracle_is_independent_and_bounds_sampled_plans(monkeypatch):
    from dynamis_science.lab import qualify_search as q

    monkeypatch.setattr(search, "weights", lambda *a: pytest.fail("oracle used candidate"))
    assert q.oracle_plan(np.array([-1., 3., 4., 2.])) == pytest.approx([-.4, .3, .3, -.2])
    assert q.oracle_plan(np.array([-1., -3., 4., -2.])) == pytest.approx([-.4, -.4, .3, -.4])
    plans = np.random.default_rng(1).uniform(-.4, .3, size=(50, 4))
    for case in q.CASES.values():
        _, _, gain, best = q.study(1, case)
        assert best >= -1e-12
        assert all(gain(plan) <= best + 1e-10 for plan in plans if plan.sum() <= 0)
