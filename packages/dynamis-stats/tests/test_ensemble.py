"""Independent analytic fixtures for ensemble and uncertainty kernels."""
from dataclasses import replace
import math

import pytest

from dynamis_stats.ensemble import (
    RefinementLevel, RunSummary, additive_sobol, compare_designs, linear_covariance,
    precision_replicates, propagate_normal, refinement_order, summarize_ensemble,
)


def runs(design='A', sampling='iid'):
    return tuple(RunSummary(design, 'model-v1', str(i), i, value, sampling)
                 for i, value in enumerate((1., 2., 3.), 1))


def test_iid_summary_and_student_interval():
    pytest.importorskip('scipy.stats')
    s = summarize_ensemble(runs(), quantiles=(0, .25, .5, 1))
    assert (s.count, s.successful, s.failed_replicates) == (3, 3, ())
    assert s.mean == 2 and s.sd == 1
    assert s.mcse == pytest.approx(1 / math.sqrt(3))
    # t(2) two-sided 95% critical value from the analytic t(2) CDF.
    critical = math.sqrt(2 * .95**2 / (1 - .95**2))
    assert s.mean_interval == pytest.approx((2-critical/math.sqrt(3), 2+critical/math.sqrt(3)))
    assert dict(s.quantiles) == {0: 1, .25: 1.5, .5: 2, 1: 3}


def test_iid_precision_remains_available_without_optional_interval_runtime(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, 'scipy.stats', None)
    result = summarize_ensemble(runs())
    assert result.mcse == pytest.approx(1 / math.sqrt(3))
    assert result.mean_interval is None and 'optional' in result.interval_reason


def test_precision_selects_the_smallest_feasible_replicate_count():
    pytest.importorskip('scipy.stats')
    # Two-sided t critical values: n=4 yields 1.591, n=5 yields 1.242.
    assert precision_replicates(1, 1.4, maximum=6)['replicates'] == 5
    with pytest.raises(ValueError, match='cannot achieve'):
        precision_replicates(1, 1.4, maximum=4)


@pytest.mark.parametrize('sampling', ['fixed', 'dependent'])
def test_non_iid_never_claims_mcse(sampling):
    s = summarize_ensemble(runs(sampling=sampling))
    assert s.mean == 2 and s.sd == 1
    assert s.mcse is None and s.mean_interval is None


def test_failed_runs_retained_and_paired_without_imputation():
    a = runs()
    b = tuple(replace(r, design_id='B', value=r.value+2) for r in a)
    b = (b[0], replace(b[1], value=None, status='failed'), b[2])
    s = summarize_ensemble(b)
    assert s.failed_replicates == ('2',) and s.mean == 4
    assert s.mcse is None and s.mean_interval is None
    c = compare_designs(a, reversed(b))
    assert c.pairs == (('1', 1, 2), ('2', 2, None), ('3', 3, 2))
    assert c.summary.mean == 2 and c.summary.failed_replicates == ('2',)
    assert c.summary.mcse is None


def test_all_failed_and_single_iid_are_not_precision_estimates():
    r = runs()[0]
    assert summarize_ensemble([r]).mcse is None
    s = summarize_ensemble([replace(r, value=None, status='failed')])
    assert s.mean is None and s.sd is None and not s.quantiles


@pytest.mark.parametrize('change', [
    dict(seed=1), dict(replicate_id='1'), dict(model_revision='other'),
    dict(sampling='unknown'), dict(value=float('nan')), dict(status='failed'),
    dict(seed=None),
])
def test_invalid_replicates_refuse(change):
    a = runs()
    with pytest.raises(ValueError):
        summarize_ensemble((a[0], replace(a[1], **change), a[2]))


def test_pairing_requires_same_revision_seeds_and_complete_identities():
    a, b = runs(), runs('B')
    for bad in (b[:2], (replace(b[0], seed=9), *b[1:]),
                tuple(replace(r, model_revision='v2') for r in b)):
        with pytest.raises(ValueError):
            compare_designs(a, bad)


def test_correlated_linear_covariance_by_expansion():
    # y1=2*x1-x2, y2=x1+x2; var=(4,9), cov=3.
    result = linear_covariance(((2, -1), (1, 1)), ((4, 3), (3, 9)))
    assert result == ((13, 2), (2, 19))
    assert linear_covariance(((1, -1),), ((1, 1), (1, 1))) == ((0,),)


@pytest.mark.parametrize('cov', [
    ((1, 2), (2, 1)), ((1, 0), (1, 1)), ((-1,),),
    ((0, 1), (1, 0)), ((1, float('nan')), (0, 1)), ((1, 2), (1,)),
])
def test_invalid_covariance_refuses(cov):
    with pytest.raises(ValueError):
        linear_covariance(((1, 1),), cov)


def test_additive_independent_uniform_sensitivity():
    # Independent uniform widths 2, 4 and slopes 3, 1 give variances 3, 4/3.
    s = additive_sobol((3, 1), ((-1, 1), (2, 6)))
    assert s['variance'] == pytest.approx(13/3)
    assert s['first'] == pytest.approx((9/13, 4/13))
    assert s['total'] == s['first']
    with pytest.raises(ValueError):
        additive_sobol((0,), ((0, 1),))
    with pytest.raises(ValueError):
        additive_sobol((1,), ((1, 0),))


def test_seeded_nonlinear_propagation_and_replay():
    # X~N(0, 2), E[X²]=2, Var[X²]=8.
    args = (lambda x: x[0]**2, (0,), ((2,),))
    a = propagate_normal(*args, seed=181, draws=12000)
    assert a == propagate_normal(*args, seed=181, draws=12000)
    assert a['mean'][0] == pytest.approx(2, abs=.08)
    assert a['covariance'][0][0] == pytest.approx(8, abs=.7)
    assert a['quantiles'][0][1][0] >= 0
    with pytest.raises(ValueError):
        propagate_normal(lambda x: float('inf'), (0,), ((1,),), seed=1, draws=2)


def test_refinement_manufactured_quadratic_and_refusals():
    levels = tuple(RefinementLevel(h, 2 + 3*h*h, 'peak', 'v1') for h in (1, .5, .25))
    s = refinement_order(levels)
    assert s['order'] == pytest.approx(2) and s['ratio'] == 2
    for bad in (levels[:2], (levels[0], levels[1], replace(levels[2], event='other')),
                (levels[0], levels[1], replace(levels[2], model_revision='v2')),
                (levels[0], levels[1], replace(levels[2], step=.2)),
                (levels[0], levels[1], replace(levels[2], value=4)),
                tuple(replace(v, value=1) for v in levels)):
        with pytest.raises(ValueError):
            refinement_order(bad)
