"""Planning against every possible plan, permutations and closed forms."""
from itertools import permutations

import numpy as np
import polars as pl
import pytest
from scipy.stats import norm

from dynamis_science.lab import planning
from dynamis_science.lab.response import Refusal
from scripts.qualify_planning import PLAN, ask, exact, options


def test_solver_equals_every_possible_plan_under_random_rules():
    assert all(exact(np.random.default_rng(seed))["agrees"] for seed in range(12))


@pytest.mark.parametrize("seed", range(108000,108016))
def test_shared_resources_and_recovery_against_exhaustive_constraints(seed):
    from scripts.qualify_planning import brute
    rng = np.random.default_rng(seed)
    options = [(f"P{p}", day, name, 1.) for p in range(2) for day in range(3) for name in ("easy","hard")]
    gains = rng.normal(.5, 2, (10, len(options)))
    request = planning.Timetable(**PLAN, shared_places_per_day=1+seed%2,
                                 complete_rest_after_hard=bool(seed%4<2), hard_sessions=["hard"],
                                 closed_days=[1] if seed%3==0 else [], fewest_per_person=1+seed%3,
                                 caution=float(rng.uniform()), bad_share=.25)
    target, count = brute(gains, options, request)
    found = planning.solve(gains, planning.rules(options, request)[0], request)
    if not count:
        assert found is None
        return
    selected, proven = found
    values = gains @ selected
    assert proven
    goal = (1-request.caution)*values.mean()+request.caution*planning.tail(values, request.bad_share)
    assert goal == pytest.approx(target, abs=1e-6)


def test_timetable_keeps_rules_and_names_the_ones_that_clash():
    frame = options(np.random.default_rng(1), people=3, days=5, worlds=40)
    run = PLAN | dict(hard_sessions=["hard"], rest_days_after_hard=2, places_per_day=1, most_per_person=3, load_limit=8, everyone_needs=["hard"])
    out = ask(frame, **run)
    plan = pl.DataFrame(out["tables"][0]["rows"], schema=["who", "day", "session", "load", "mean", "bad"], orient="row")
    assert out["proven_optimal"] and not plan.select("day", "session").is_duplicated().any() and plan.group_by("who").agg(pl.col("load").sum())["load"].max() <= 8
    assert set(plan.filter(pl.col("session") == "hard")["who"]) == {"P0", "P1", "P2"}
    front = out["tables"][2]["rows"]
    assert [q[0] for q in front] == sorted(q[0] for q in front)
    assert out == ask(frame.sample(fraction=1, shuffle=True, seed=3), **run)
    with pytest.raises(Refusal, match="load limit"):
        ask(frame, **run | dict(load_limit=2))
    with pytest.raises(Refusal, match="passed its check"):
        ask(frame, **run | dict(gains_come_from_a_supported_model=False))
    with pytest.raises(Refusal, match="once in every scenario"):
        ask(frame.head(len(frame) - 1), **run)


def test_tail_counts_the_last_scenario_in_part():
    assert planning.tail(np.array([5., 1, 3, 9]), .5) == 2 and planning.tail(np.array([5., 1, 3, 9]), .375) == pytest.approx((1 + 1.5) / 1.5)


def test_shares_equal_the_average_over_every_order():
    rng = np.random.default_rng(2)
    X = rng.normal(size=(80, 4)) @ rng.normal(size=(4, 4))
    y = X @ [1, -1, .5, 0] + rng.normal(size=80)

    def r2(part):
        if not part:
            return 0
        A = np.column_stack([np.ones(80), X[:, list(part)]])
        return 1 - ((y - A @ np.linalg.lstsq(A, y, rcond=None)[0]) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    want = np.zeros(4)
    for order in permutations(range(4)):
        for i, j in enumerate(order):
            want[j] += (r2(order[:i + 1]) - r2(order[:i])) / 24
    found, total = planning.shares(np.corrcoef(np.column_stack([X, y]).T))
    assert found == pytest.approx(want, abs=1e-9) and found.sum() == pytest.approx(total)
    y = X[:, 0] ** 2
    out = ask(pl.DataFrame(dict(y=y, a=X[:, 0], b=X[:, 1])), method="input_shares", outcome="y", inputs=["a", "b"])
    assert "Curves" in out["cautions"][0]


def test_cheap_runs_are_used_only_as_far_as_they_follow():
    rng = np.random.default_rng(3)
    z = rng.normal(size=500)
    y = np.where(np.arange(500) < 50, 2 + 3 * z + rng.normal(0, .5, 500), np.nan)
    run = dict(method="multifidelity", cheap="cheap", accurate="accurate", inputs=["z"], independent_runs=True)
    make = lambda cheap: pl.DataFrame(dict(z=z, cheap=cheap, accurate=y)).with_columns(pl.col("accurate").fill_nan(None))      # noqa: E731
    (_, both, low, high), (_, plain, l0, h0), _ = ask(make(z), **run)["tables"][0]["rows"]
    b = np.polyfit(z[:50], y[:50], 1)
    assert both == pytest.approx(np.polyval(b, z.mean())) and plain == pytest.approx(np.nanmean(y)) and high - low < .5 * (h0 - l0)
    useless = ask(make(rng.normal(size=500)), **run)
    assert useless["tables"][1]["rows"][0][4] < 15
    narrow = ask(make(z).with_columns(z=pl.Series(np.where(np.arange(500) < 50, z / 100, z))), **run)
    assert narrow["outside_share"] > .5 and "not checked" in " ".join(narrow["cautions"][:2])


def test_information_value_matches_the_normal_loss_formula():
    rng = np.random.default_rng(4)
    q, z = rng.normal(size=20000), rng.normal(size=20000)
    rows = {k[0]: k[1] for k in ask(pl.DataFrame(dict(stay=np.zeros(20000), go=.3 + q + .5 * z, q=q, z=z)), method="information_value", options=["stay", "go"], quantities=["q", "z"])["tables"][0]["rows"]}
    for name, sd in (("Everything", np.sqrt(1.25)), ("q", 1.), ("z", .5)):
        assert rows[name] == pytest.approx(.3 * norm.cdf(.3 / sd) + sd * norm.pdf(.3 / sd) - .3, abs=.02)
