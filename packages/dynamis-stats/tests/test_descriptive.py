import math

import pytest

from dynamis_stats.descriptive import coefficient_of_variation, correlation_interval, describe, paired_correlation, quantile, standing, trend


def test_reductions_use_sample_spread_and_explicit_additivity():
    data = [1, 2, 2, 5, None]
    out = describe(data, additive=True, omit_missing=True)
    assert out == pytest.approx({"n": 4, "excluded": 1, "total": 10, "minimum": 1, "maximum": 5,
                                "mean": 2.5, "median": 2, "variance": 3, "sd": math.sqrt(3),
                                "quartiles": [1.75, 2.75], "iqr": 1, "mad": 0.5})
    assert describe([8])["sd"] is None
    assert describe([8])["total"] is None
    assert describe([1e12 + 1, 1e12 + 2, 1e12 + 3])["variance"] == 1
    assert quantile([1, 2, 2, 5], 0.85) == pytest.approx(3.65)
    for data in ([None], [math.inf], [float("nan")]):
        with pytest.raises(ValueError):
            describe(data, omit_missing=True)


def test_rank_ties_keep_raw_z_direction_and_standing_policies_distinct():
    data = [1, 2, 2, 5]
    high = standing(2, data)
    low = standing(2, data, higher_is_better=False)
    assert high["rank"] == low["rank"] == 2
    assert high["percentile"] == 50
    assert high["z"] == low["z"] == pytest.approx(-0.5 / math.sqrt(3))
    assert high["t_score"] == pytest.approx(50 + 10 * high["z"])
    assert standing(5, data, mad_policy="workoutpal/v1")["robust_z"] == pytest.approx(3 / (1.4826 * 0.5))
    assert standing(3, [2, 2, 2])["z"] is None
    assert standing(3, [2, 2, 2])["robust_z"] is None


def test_cv_keeps_ratio_eligibility_and_signed_mean_policies():
    assert coefficient_of_variation([8, 10, 12], ratio_scale=True) == 20
    assert coefficient_of_variation([-12, -10, -8], ratio_scale=True, policy="absolute-mean/v1") == 20
    with pytest.raises(ValueError, match="ratio scale"):
        coefficient_of_variation([8, 10, 12], ratio_scale=False)
    with pytest.raises(ValueError, match="every value"):
        coefficient_of_variation([-1, 10], ratio_scale=True, policy="positive-values/v1")


def test_ordered_trend_and_correlations_against_fixed_references():
    reference = pytest.importorskip("scipy.stats")
    t, y = [0, 1, 4, 8, 12], [1, 3, 3, 5, 14]
    scored = trend(t, y)
    assert scored["sen_slope"] == pytest.approx(reference.theilslopes(y, t).slope)
    assert scored["kendall_tau_b"] == pytest.approx(reference.kendalltau(t, y).statistic)
    compared = paired_correlation(t, y)
    assert compared["pearson"] == pytest.approx(reference.pearsonr(t, y).statistic)
    assert compared["spearman"] == pytest.approx(reference.spearmanr(t, y).statistic)
    r = reference.pearsonr(t, y)
    assert correlation_interval(r.statistic, len(t), policy="pearson-fisher/v1") == pytest.approx(r.confidence_interval())
    assert correlation_interval(1, 8, policy="spearman-workoutpal/v1") is None
    with pytest.raises(ValueError, match="increasing"):
        trend([1, 1, 2], [1, 2, 1])
    with pytest.raises(ValueError, match="variation"):
        paired_correlation([1, 2, 3], [5, 5, 5])
