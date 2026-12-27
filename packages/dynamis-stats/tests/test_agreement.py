import math
from statistics import NormalDist

import pytest

from dynamis_stats.agreement import (
    deming, limits_of_agreement, ordered_errors, passing_bablok, prescription_errors, repeated_limits, window_statistics,
)


def pairing(n):
    return dict(pair_ids=list(range(n)), candidate_ids=list(range(n)), reference_unit="N", candidate_unit="N")


def test_signed_errors_and_limits():
    result = ordered_errors([1, 2, 3], [-1, 2, 4], **pairing(3))
    assert result["errors"] == (-2, 0, 1)
    assert result["bias"] == pytest.approx(-1/3)
    assert result["mae"] == 1
    assert result["rmse"] == pytest.approx(math.sqrt(5/3))
    limits = limits_of_agreement([1, 2, 3], [-1, 2, 4], **pairing(3))
    sd = math.sqrt(7/3)
    z = NormalDist().inv_cdf(.975)
    assert limits["limits"] == pytest.approx((-1/3-z*sd, -1/3+z*sd))
    assert limits["limit_se_core"] == pytest.approx(sd)
    assert limits["limit_se_normal"] == pytest.approx(sd*math.sqrt(1/3+z*z/4))


def test_prescription_errors_require_five_eligible_linked_sessions():
    with pytest.raises(ValueError, match="five eligible"):
        prescription_errors([8] * 4, [9] * 4, **pairing(4))
    result = prescription_errors([8] * 5, [9, 7, 8, 9, 7], **pairing(5))
    assert result["descriptive_limits"] == pytest.approx((-1.96, 1.96))


def test_time_window_keeps_sample_and_piecewise_linear_statistics_separate():
    # Values follow y=t, so integral is 8 and mean square is 16/3 on [0, 4].
    result = window_statistics([0, 1, 4], [0, 1, 4], maximum_gap=3)
    assert result["sample_mean"] == pytest.approx(5 / 3)
    assert result["time_mean"] == 2 and result["time_integral"] == 8
    assert result["time_rms"] == pytest.approx(math.sqrt(16 / 3))
    with pytest.raises(ValueError, match="gap"):
        window_statistics([0, 1, 4], [0, 1, 4], maximum_gap=2)


def test_repeated_unbalanced_anova_and_weighting():
    args = ([0]*6, [0, 2, 4, 6, 8, 10])
    options = pairing(6) | dict(subjects=["A", "A", "B", "B", "B", "C"])
    result = repeated_limits(*args, **options)
    assert result["bias"] == 5
    assert result["within_variance"] == pytest.approx(10/3)
    assert result["between_variance_raw"] == pytest.approx(160/11)
    assert repeated_limits(*args, **options, weighting="subject")["bias"] == pytest.approx(17/3)
    negative = repeated_limits([0]*6, [0, 2]*3, **(pairing(6) | dict(subjects=[1, 1, 2, 2, 3, 3])))
    assert negative["negative_component"]
    assert negative["difference_sd"] == pytest.approx(math.sqrt(2))


@pytest.mark.parametrize("method", [deming, passing_bablok])
def test_exact_linear_method_comparison(method):
    options = pairing(5)
    if method is deming:
        options["variance_ratio"] = 2
    result = method([1, 2, 3, 4, 5], [3, 5, 7, 9, 11], **options)
    assert result["slope"] == pytest.approx(2)
    assert result["intercept"] == pytest.approx(1)


def test_pair_identity_units_and_eligibility():
    options = pairing(3)
    with pytest.raises(ValueError):
        ordered_errors([1, 2, 3], [2, 3, 4], **(options | dict(candidate_ids=[1, 0, 2])))
    with pytest.raises(ValueError):
        ordered_errors([1, 2, 3], [2, 3, 4], **(options | dict(candidate_unit="kg")))
    with pytest.raises(ValueError):
        ordered_errors([1, 2, float("inf")], [2, 3, 4], **options)
    with pytest.raises(ValueError):
        ordered_errors([1, 2, 3], [2, 3, 4], **(options | dict(pair_ids=[0, 0, 1], candidate_ids=[0, 0, 1])))
    with pytest.raises(ValueError):
        deming([1, 2, 3], [1, 2, 3], **options, variance_ratio=0)
    with pytest.raises(ValueError):
        passing_bablok([1, 2, 3], [3, 2, 1], **options)
    with pytest.raises(ValueError):
        repeated_limits([1, 2, 3], [2, 3, 4], **options, subjects=[1, 2, 3])


def test_passing_bablok_ties_withhold_rank_interval():
    result = passing_bablok([1, 1, 2, 3], [3, 3, 5, 7], **pairing(4))
    assert result["slope"] == 2
    assert result["ties"] and result["slope_interval"] is None


def test_strict_and_bounded_inputs():
    from dynamis_stats.agreement import _numbers

    for bad in ("12", ["1", 2, 3], [True, 2, 3]):
        with pytest.raises(ValueError):
            _numbers(bad)
    with pytest.raises(ValueError):
        _numbers(iter(range(4)), limit=3)
    with pytest.raises(ValueError):
        passing_bablok(range(1001), range(1001), **pairing(1001))
