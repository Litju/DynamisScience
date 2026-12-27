"""Numerical checks of the experimental methods against direct calculations."""
from math import exp, log, pi, sqrt
import random

import pytest

from dynamis_stats import _checks, research


def test_synthesis_is_inverse_variance_weighting():
    result = research.synthesis([("a", 1, 1), ("b", 4, .5)])
    assert (result["estimate"], result["se"]) == pytest.approx((3.4, sqrt(.2)))
    assert result["residual_q"] == pytest.approx(2.4 ** 2 + .6 ** 2 * 4)
    with pytest.raises(_checks.Refusal):
        research.synthesis([("a", 1, 1), ("a", 4, .5)])


def test_log_score_is_the_gaussian_density():
    assert research.normal_score(3, 1, 4) == pytest.approx(-log(exp(-.5) / sqrt(2 * pi * 4)))


def test_crossover_matches_the_joint_gaussian_posterior():
    numpy = pytest.importorskip("numpy")
    rows = [("p1", "AB", "AB", 1, 3, .5), ("p2", "BA", "BA", 4, 1, .8), ("p3", "AB", "AB", 2, 2.5, .6), ("p4", "BA", "BA", 5, 3, .9)]
    result = research.crossover(rows, tau=.7, prior_sd=2)
    y, se = numpy.array([2, 3, .5, 2]), numpy.array([.5, .8, .6, .9])
    # State: mean effect, then each person's effect. Condition its joint normal prior on y.
    prior = numpy.full((5, 5), 4.) + numpy.diag([0, *[.49] * 4])
    gain = prior[:, 1:] @ numpy.linalg.inv(prior[1:, 1:] + numpy.diag(se ** 2))
    mean, sd = gain @ y, numpy.sqrt(numpy.diag(prior - gain @ prior[1:]))
    assert (result["posterior_mean"], result["posterior_sd"]) == pytest.approx((mean[0], sd[0]))
    for i, person in enumerate(result["people"].values(), 1):
        assert (person["mean"], person["sd"]) == pytest.approx((mean[i], sd[i]))


def test_paired_agreement_matches_the_balanced_anova():
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(2)
    table = [[1 + p + rng.gauss(0, 1) for _ in range(3)] for p in (rng.gauss(0, 2) for _ in range(9))]
    result = research.paired_agreement([(f"p{i}", f"v{j}", 0, d) for i, row in enumerate(table) for j, d in enumerate(row)])
    f = stats.f_oneway(*table).statistic
    assert 1 + 3 * result["between"] / result["within"] == pytest.approx(f)
    assert result["bias"] == pytest.approx(sum(map(sum, table)) / 27)


def test_stratified_estimates_recover_a_known_effect():
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(3)
    rows = [(f"p{i}", "ab"[i % 2], i // 2 % 2, 5 * (i % 2) + 2 * (i // 2 % 2) + rng.gauss(0, 1)) for i in range(400)]
    direct = research.standardize(rows, bias_bound=0)
    cells = [[y for _, g, arm, y in rows if (g, arm) == cell] for cell in (("a", 0), ("a", 1), ("b", 0), ("b", 1))]
    tests = [stats.ttest_ind(cells[i + 1], cells[i], equal_var=False) for i in (0, 2)]
    differences = [sum(cells[i + 1]) / 100 - sum(cells[i]) / 100 for i in (0, 2)]
    assert direct["estimate"] == pytest.approx(sum(differences) / 2)
    assert direct["se"] == pytest.approx(sqrt(sum((d / t.statistic) ** 2 for d, t in zip(differences, tests))) / 2)
    robust = research.aipw(rows, bias_bound=0, seed=1)
    assert robust["interval"][0] < 2 < robust["interval"][1] and abs(robust["estimate"] - direct["estimate"]) < .1
