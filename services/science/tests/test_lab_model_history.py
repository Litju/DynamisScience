from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

from dynamis_science.lab import models


def test_frozen_evaluation_keeps_original_exposure_history():
    def events(times, amounts):
        return pl.DataFrame({"_who": ["a"] * len(times), "_t": times, "x": amounts})

    cut = dict(persons=["a"], usual=np.array([[1.]]), begins=np.array([[0.]]),
               tests=pl.DataFrame({"_who": ["a"], "_t": [2.]}), X=np.ones((1, 1)),
               coding=[], until=2., middle=1., span=2., mean=0., within=1.,
               events=[events([1., 4.], [1., 7.])])
    f = models.Fitted(cut, [models.Exposure(column="dose")], False, False,
                      dict(theta=np.zeros((2, 1)), beta=np.array([[0., 1.], [0., 1.]]),
                           sigma=np.ones(2), own=np.zeros((2, 1, 4))))
    tests = pl.DataFrame({"_who": ["a"], "_t": [3.], "y": [1.]})
    panel = lambda history, later: SimpleNamespace(
        tests=tests, events=[events([1., 2.5], [history, later])], r=SimpleNamespace(outcome="y"))
    original, corrected, changed_future = panel(1., 3.), panel(10., 3.), panel(10., 4.)

    # Independent sum of the two decaying impulses, with unit scatter.
    mean = np.expm1(1) * (np.exp(-1.5) + 3) * np.exp(-.5) + np.expm1(-3)
    expected = mean + np.random.default_rng(5).standard_normal((2, 1))
    draws = models.later(f, corrected, np.random.default_rng(5), frozen_history=True)["draws"]
    np.testing.assert_allclose(draws, expected)
    a, b = models.tested(f, original, 2.), models.tested(f, corrected, 2.)
    assert a["exposure_changes"] == 0 and b["exposure_changes"] == 1
    for key in ("score", "miss", "inside"):
        assert a[key] == pytest.approx(b[key])
    expected_crps = np.abs(expected[:, 0] - 1).mean() - abs(expected[0, 0] - expected[1, 0]) / 4
    assert b["score"] == pytest.approx(expected_crps)
    assert models.tested(f, changed_future, 2.)["score"] != pytest.approx(b["score"])
    assert cut["events"][0]["x"].to_list() == [1., 7.]


def test_study_matches_people_even_with_decomposition_or_reordered_tables():
    import numpy as np
    import pytest
    from dynamis_science.lab.qualify_models import personal_coverage

    rows = [["P01", "b", 6., 5., 7.], ["P00", "b", 2., 1., 3.]]
    personal = dict(head=["Person", "Plan", "Difference", "Low 95%", "High 95%"], rows=rows)
    shares = dict(head=["Unknown", "Share, %"], rows=[["Fading", 100.]])
    assert personal_coverage([shares, personal], np.array([2., 6.])) == 1.
    assert personal_coverage([personal, shares], np.array([2., 9.])) == .5
    for bad in [rows[:1], [rows[0], rows[0]], [rows[0], ["P00", "a", 2., 1., 3.]]]:
        with pytest.raises(ValueError, match="one contrast"):
            personal_coverage([personal | dict(rows=bad)], np.array([2., 6.]))


def test_draw_frequency_is_not_clipped_into_a_forecast_probability():
    import numpy as np
    from dynamis_science.lab.models import _chance

    assert [_chance(np.arange(4) < n) for n in range(5)] == [0, 25, 50, 75, 100]
