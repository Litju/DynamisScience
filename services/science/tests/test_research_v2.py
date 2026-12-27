import math

import pytest

from dynamis_stats.research import provider


def test_independent_precision_and_density():
    pool = provider("research.synthesis", "known-tau/v1", "kg")
    result = pool([("A", 0, 1), ("B", 10, 2)])
    assert result["estimate"] == 2 and result["residual_q"] == 20
    assert result["se"] == pytest.approx(math.sqrt(.8))
    with pytest.raises(ValueError):
        pool([("A", 0, 1), ("A", 2, 1)])
    score = provider("research.logscore", "normal/v1", "kg")
    assert score(0, 0, 1) == pytest.approx(.9189385332046727)
    with pytest.raises(ValueError):
        score(0, 0, 0)
    with pytest.raises(ValueError):
        provider("research.synthesis", "estimated-tau", "kg")


def test_randomized_crossover_posterior():
    from dynamis_science.lab.trial import conduct, register
    fit = provider("research.crossover", "normal-hierarchy/v1", "N")
    rows = [[str(i), s, s, *([1, 3] if s == "AB" else [3, 1]), 1]
            for i, s in enumerate(["AB", "BA"]*2)]
    result = fit(rows, tau=1, prior_sd=1)
    assert result["posterior_mean"] == pytest.approx(4/3)
    assert result["people"]["0"]["mean"] == pytest.approx(5/3)
    assert result["people"]["0"]["sd"]**2 == pytest.approx(7/12)
    rows[0][2] = "BA"
    with pytest.raises(ValueError):
        fit(rows, tau=1, prior_sd=1)
    assert conduct(register(2), 3) == conduct(register(2), 3)
