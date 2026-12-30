"""Reference values from R 4.6.2 stats, using the vectors below.

Paired: t.test(b,a,paired=TRUE), wilcox.test(b,a,paired=TRUE,exact=FALSE).
Groups: t.test(y,x), oneway.test and kruskal.test on x/y/z. Games–Howell
uses R ptukey/qtukey with Welch–Satterthwaite df. Repeated: friedman.test.
Holm: p.adjust(p, "holm"). Tolerances allow numerical integration differences
in the studentized range and do not establish empirical validity.
"""
import math
from json import loads

import pytest

from dynamis_stats.contrasts import MAX_CELLS, MAX_FAMILY, MAX_ROWS, compare_groups, holm, paired_change, repeated_measures


def test_holm_matches_r_and_preserves_family_order():
    assert holm([.01, .04, .03, .2], family=["a", "b", "c", "d"]) == pytest.approx([.04, .09, .09, .2])
    assert holm([.04, .01, .01], family=["a", "b", "c"]) == pytest.approx([.04, .03, .03])
    with pytest.raises(ValueError):
        holm([.1, .2], family=["a", "a"])
    with pytest.raises(ValueError):
        holm([float("nan")], family=["a"])


def test_paired_change_matches_r_and_keeps_effect_definitions_distinct():
    pytest.importorskip("scipy")
    a, b = [10, 12, 9, 13, 11, 15], [12, 13, 12, 14, 14, 17]
    out = paired_change(a, b, subjects=list("abcdef"))
    assert out["difference"] == 2
    assert out["df"] == 5
    assert out["ci"] == pytest.approx([1.061356228472636, 2.938643771527364])
    assert out["p"] == pytest.approx(.002764960301305)
    assert out["signed_rank_p"] == pytest.approx(.03450965708275)
    assert out["g_difference"] == pytest.approx(out["correction"] * 2 / math.sqrt(.8))
    assert out["g_rms"] != pytest.approx(out["g_difference"])
    assert paired_change(b, a, subjects=list("abcdef"))["g_difference"] == pytest.approx(-out["g_difference"])


def test_paired_missing_and_repeated_cells_are_person_weighted():
    pytest.importorskip("scipy")
    out = paired_change([1, 3, 5, 7, 8, None], [3, 7, 8, 8, None, 4],
                        subjects=["a", "a", "b", "c", "d", "e"])
    assert out["subjects"] == ["a", "b", "c"]
    assert out["excluded"] == ["d", "e"]
    assert out["difference"] == pytest.approx((3 + 3 + 1) / 3)
    assert out["g_rms"] is None
    with pytest.raises(ValueError):
        paired_change([1, 2, 3], [2, 3, 4], subjects=["a", "b", "c"])
    with pytest.raises(ValueError):
        paired_change([1, 2, 3], [2, 4, 6], subjects=["a", None, "c"])


def test_independent_welch_multiple_groups_and_games_howell_match_r():
    pytest.importorskip("scipy")
    x, y, z = [1, 2, 4, 5], [2, 4, 6, 8, 10], [4, 5, 7, 9, 12, 14]
    out = compare_groups(x + y + z, ["x"] * 4 + ["y"] * 5 + ["z"] * 6,
                         subjects=[str(i) for i in range(15)])
    pair = out["pairs"][0]
    assert pair["difference"] == 3
    assert pair["df"] == pytest.approx(6.518796992481203)
    assert pair["ci"] == pytest.approx([-1.040598782641846, 7.040598782641845])
    assert pair["p"] == pytest.approx(.1210462041921102)
    assert pair["games_howell_p"] == pytest.approx(.2477377729967225, abs=2e-6)
    assert pair["games_howell_ci"][1] == pytest.approx(3 + 5.04757548602885, abs=2e-5)
    assert out["omnibus"]["welch"]["statistic"] == pytest.approx(4.564653854412271)
    assert out["omnibus"]["welch"]["df"][1] == pytest.approx(7.901816472649093)
    assert out["omnibus"]["welch"]["p"] == pytest.approx(.0481179812971823)
    assert out["omnibus"]["kruskal"]["statistic"] == pytest.approx(5.260950661853188)
    assert out["omnibus"]["kruskal"]["p"] == pytest.approx(.07204420925791817)
    assert len(out["rank_holm"]) == len(out["rank_family"]) == 3


def test_rank_sum_exact_and_independent_refusals():
    pytest.importorskip("scipy")
    out = compare_groups([1, 2, 3, 5, 4, 6, 7, 8], ["a"] * 4 + ["b"] * 4,
                         subjects=list("abcdefgh"))
    assert out["pairs"][0]["rank_p"] == pytest.approx(4 / 70)
    with pytest.raises(ValueError, match="share subjects"):
        compare_groups([1, 2, 3, 4], ["a", "a", "b", "b"], subjects=["x", "y", "x", "z"])
    with pytest.raises(ValueError):
        compare_groups([1, 1, 1, 2, 3, 4], ["a"] * 3 + ["b"] * 3, subjects=list("abcdef"))
    with pytest.raises(ValueError, match="Every declared group"):
        compare_groups([1, 2, 3, None], ["a", "a", "a", "b"], subjects=list("abcd"))
    with pytest.raises(ValueError, match="share subjects"):
        compare_groups([1, 2, 3, None], ["a", "a", "a", "b"], subjects=["a", "b", "c", "a"])


def test_repeated_friedman_matches_r_and_uses_complete_people():
    pytest.importorskip("scipy")
    a, b, c = [10, 12, 9, 13, 11, 15], [12, 13, 12, 14, 14, 17], [13, 15, 11, 16, 14, 18]
    values = list(zip(a, b, c)) + [(2, None, 5)]
    out = repeated_measures(values, subjects=list("abcdefg"), conditions=["a", "b", "c"])
    assert out["n"] == 6 and out["excluded"] == ["g"]
    assert out["omnibus"]["friedman"]["statistic"] == pytest.approx(10.173913043478)
    assert out["omnibus"]["friedman"]["p"] == pytest.approx(.006176790235911)
    assert len(out["p_holm"]) == len(out["rank_holm"]) == len(out["family"]) == 3
    assert 1 / 2 <= out["omnibus"]["gg"]["epsilon"] <= 1
    with pytest.raises(ValueError):
        repeated_measures([[1, 2], [2, 3], [3, 4]], subjects=list("abc"), conditions=["a", "b"])


def test_family_identifies_pairs_when_contrast_display_labels_collide():
    pytest.importorskip("scipy")
    conditions = ["a", "c minus a", "z", "z minus c"]
    values = [[1, 3, 5, 8], [2, 6, 7, 11], [4, 7, 12, 14], [3, 8, 9, 17], [6, 8, 14, 19]]
    repeated = repeated_measures(values, subjects=list("abcde"), conditions=conditions)
    assert [loads(pair) for pair in repeated["family"]] == [pair["conditions"] for pair in repeated["pairs"]]
    assert len(set(repeated["family"])) == len(repeated["p_holm"]) == 6

    flat = [value for row in values for value in row]
    independent = compare_groups(flat, conditions * len(values), subjects=[str(i) for i in range(len(flat))])
    assert [loads(pair) for pair in independent["rank_family"]] == [pair["groups"] for pair in independent["pairs"]]
    assert len(set(independent["rank_family"])) == len(independent["rank_holm"]) == 6


def test_input_bounds_and_nonfinite_results_are_refused():
    pytest.importorskip("scipy")
    with pytest.raises(ValueError, match="paired rows"):
        paired_change(range(MAX_ROWS + 1), [], subjects=[])
    with pytest.raises(ValueError, match="group rows"):
        compare_groups(range(MAX_ROWS + 1), [], subjects=[])
    with pytest.raises(ValueError, match="cells"):
        repeated_measures([()] * (MAX_CELLS // 12 + 1), subjects=[], conditions=list("abcdefghijkl"))
    with pytest.raises(ValueError, match="Holm family"):
        holm([.1] * (MAX_FAMILY + 1), family=[])
    with pytest.raises(ValueError, match="between 2 and 12"):
        compare_groups(list(range(13)), [str(i) for i in range(13)], subjects=[str(i) for i in range(13)])
    # The unsupported five-pair RMS interval used to overflow in v**3.
    # Its removal must leave the dimensionless point estimate scale invariant.
    large = paired_change([0, 1, 2, 3, 4], [1e90, 2e90, 3e90, 4e90, 6e90], subjects=list("abcde"))
    small = paired_change([i * 1e-90 for i in range(5)], [1, 2, 3, 4, 6], subjects=list("abcde"))
    assert large["g_rms_ci"] is None and large["g_rms"] == pytest.approx(small["g_rms"])
    with pytest.raises(ValueError):
        paired_change([0, 1, 2, 3, 4], [1e101, 2e101, 3e101, 4e101, 6e101], subjects=list("abcde"))
    with pytest.raises(ValueError):
        paired_change([0, 1, 2], [1, float("inf"), 4], subjects=list("abc"))
    with pytest.raises(ValueError):
        paired_change([0, 1, 2], [1, 1, 4], subjects=[None, "b", "c"])
