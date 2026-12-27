import math
from statistics import NormalDist

import pytest

from dynamis_stats.reliability import (
    between_person_share, detectable_change, empirical_shrink_changes, error_cv, log_error, meaningful_change, personal_variation,
    rater_reliability, repeatability, scoped_change, shrink_change,
)


ROWS = [[1, 2], [2, 1], [4, 5], [5, 4]]


@pytest.mark.parametrize("model,expected", [
    ("one_way", 11/13), ("consistency", 4/5), ("agreement", 16/19),
])
def test_single_measure_icc(model, expected):
    result = repeatability(ROWS, model=model, interval=False)
    assert result["icc"] == pytest.approx(expected)
    assert result["ms_subject"] == pytest.approx(6)
    assert result["typical_error"] == pytest.approx(math.sqrt(2/3))


def test_shift_distinguishes_consistency_and_agreement():
    shifted = [[a, b+10] for a, b in ROWS]
    assert repeatability(shifted, interval=False)["icc"] == pytest.approx(0.8)
    assert repeatability(shifted, model="agreement", interval=False)["icc"] < 0.2
    negative = [[1, 3], [3, 1], [1, 3], [3, 1]]
    assert repeatability(negative, interval=False)["icc"] < 0


def test_intervals_against_independent_distribution_formula():
    stats = pytest.importorskip("scipy.stats")
    result = repeatability(ROWS, model="consistency")
    q = stats.f.ppf(.975, 3, 3)
    low_ratio, high_ratio = 9/q, 9*q
    assert result["interval"] == pytest.approx(((low_ratio-1)/(low_ratio+1), (high_ratio-1)/(high_ratio+1)))
    assert result["error_interval"] == pytest.approx((
        math.sqrt(2/3)*math.sqrt(3/stats.chi2.ppf(.975, 3)),
        math.sqrt(2/3)*math.sqrt(3/stats.chi2.ppf(.025, 3)),
    ))
    absolute = repeatability(ROWS, model="agreement")
    # Here the occasion mean square is zero and the approximate denominator df is 3.
    assert absolute["df"] == pytest.approx((3, 3))
    assert absolute["interval"] == pytest.approx((
        4*(6-q*2/3)/(q*4/3+24),
        4*(q*6-2/3)/(4/3+24*q),
    ))


@pytest.mark.parametrize("rows", [[], [[1, 2], [2, 3]], [[1, 2], [2], [3, 4]],
                                    [[1, 2], [2, float("nan")], [3, 4]], [[1, 1]]*3])
def test_invalid_matrices(rows):
    with pytest.raises(ValueError):
        repeatability(rows, interval=False)


def test_rater_design_is_explicit():
    result = rater_reliability(ROWS, rater_ids=["A", "B"], occasion_ids=[1, 1], design="inter", interval=False)
    assert result["design"] == "inter"
    with pytest.raises(ValueError):
        rater_reliability(ROWS, rater_ids=["A", "B"], occasion_ids=[1, 2], design="inter")
    with pytest.raises(ValueError):
        rater_reliability(ROWS, rater_ids=["A", "A"], occasion_ids=[1, 1], design="intra")


def test_change_thresholds_and_scope():
    z = NormalDist().inv_cdf(.975)
    assert detectable_change(2) == pytest.approx(z*math.sqrt(8))
    assert detectable_change(2, second_sem=3) == pytest.approx(z*math.sqrt(13))
    assert error_cv(2, 20, ratio_scale=True) == 10
    with pytest.raises(ValueError):
        error_cv(2, 0, ratio_scale=True)
    assert meaningful_change(between_sd=10, sesoi=3) == dict(swc=2, sesoi=3)
    result = scoped_change(-4, sem=1, reference_scope="same", comparison_scope="same", sesoi=5)
    assert result["exceeds_noise"] and not result["exceeds_practical"]
    with pytest.raises(ValueError):
        scoped_change(4, sem=1, reference_scope="A", comparison_scope="B")


def test_log_and_personal_scoped_estimates():
    result = log_error([[1, 2], [2, 4], [4, 8]])
    assert result["ratio_limits"] == pytest.approx((2, 2))
    with pytest.raises(ValueError):
        log_error([[0, 1], [2, 4], [4, 8]])
    assert personal_variation([1, 3, 6], scope="A")["half_mean_squared_difference"] == 3.25
    result = shrink_change(8, measurement_variance=3, prior_mean=0, prior_variance=1, scope="A")
    assert result["unshrunk"] == 8 and result["shrunk"] == 2
    with pytest.raises(ValueError):
        shrink_change(8, measurement_variance=0, prior_mean=0, prior_variance=0, scope="A")
    assert personal_variation([1, 3, 6], scope="A")["effective_df"] == pytest.approx(8/5)
    eb = empirical_shrink_changes([0, 2, 4], measurement_variances=[1, 1, 1], scope="A")
    assert eb["prior_variance"] == pytest.approx(3)
    assert [r["shrunk"] for r in eb["estimates"]] == pytest.approx([.5, 2, 3.5])


def test_log_error_constant_absolute_residuals_have_no_correlation():
    result = log_error([[1, 2], [2, 1], [2, 4], [4, 2]])
    assert result["log_bias"] == pytest.approx(0)
    assert result["magnitude_error_correlation"] is None


def test_unbalanced_between_person_share():
    result = between_person_share([[0, 1, 2], [2, 3, 4, 5], [5, 6, 7], [8, 9, 10, 11, 12]])
    assert result["k0"] == pytest.approx(166/45)
    assert result["ms_within"] == pytest.approx(19/11)
    assert result["ms_between"] == pytest.approx(535/9)
    assert result["between_variance_raw"] == pytest.approx(14285/913)
    negative = between_person_share([[0, 1, 2]]*4)
    assert negative["between_share"] == pytest.approx(-.5)
    assert negative["negative_component"]
    with pytest.raises(ValueError):
        between_person_share([[0, 1, 2]]*3)


def test_bounded_strict_numeric_input(monkeypatch):
    import dynamis_stats.reliability as reliability

    monkeypatch.setattr(reliability, "MAX_VALUES", 5)
    with pytest.raises(ValueError):
        repeatability(([1, 2] for _ in range(100)), interval=False)
    for bad in ("1", True):
        with pytest.raises(ValueError):
            repeatability([[bad, 2], [2, 3], [3, 4]], interval=False)
