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


def test_observation_cutoffs_and_impulse():
    from dataclasses import replace
    from dynamis_science.lab.observations import as_of, fixture, impulse
    rows = fixture(8)
    assert as_of(rows, "P00", 1) == rows[:1]
    assert as_of(rows, "P00", 1.25) == rows[:2]
    assert as_of(rows, "P01", 10) == []
    for change in [dict(unit="kg"), dict(known=-1), dict(origin="EMPIRICAL"), dict(value=math.nan)]:
        with pytest.raises(ValueError):
            as_of([replace(rows[0], **change)], "P00", 2)
    with pytest.raises(ValueError):
        as_of(rows*2, "P00", 3)
    assert impulse([0, .001, .003], [0, 1, 3]) == pytest.approx(.0045)
    with pytest.raises(ValueError):
        impulse([0, .011], [1, 2])


def test_filter_against_batch_gaussian_conditioning():
    import numpy as np
    from dynamis_science.lab.observations import fixture
    from dynamis_science.lab.dynamic import filter_twin
    rows = fixture(44)
    fit = filter_twin(rows, "P00", 2)
    assert fit == filter_twin(rows[:3], "P00", 2)
    t = np.array([0, .25, 1])
    h = np.array([20, .1, 20])
    covariance = np.outer(h,h)*np.exp(-abs(t[:,None]-t)/5) + np.diag([100,.0064,100])
    cross = h*np.exp((t-2)/5)
    weights = np.linalg.solve(covariance, cross)
    delta = np.array([r.value for r in rows[:3]])-[600,1,600]
    assert fit["latent"]["mean"] == pytest.approx(weights@delta)
    assert fit["latent"]["variance"] == pytest.approx(1-weights@cross)
    assert fit["forecast"]["force"]["variance"] > 100
    for cutoff in (0, 7):
        with pytest.raises(ValueError):
            filter_twin(rows[:1], "P00", cutoff)


def test_pulse_tail_against_exact_normal_law():
    from dynamis_science.lab.mechanics import compare
    from dynamis_science.lab.dynamic import filter_twin
    from dynamis_science.lab.observations import fixture
    twin = filter_twin(fixture(45), "P00", 15)
    result = compare(twin, 3, 20, n=5000)
    p = twin["forecast"]["force"]
    assert result["pulse"]["impulse_ns"] == pytest.approx(p["mean"]*.4/math.pi, rel=.0001)
    assert result["max_tail_count"] == 3
    # Var(sum) = 3v + 6 rho v. Standard normal lowest decile mean is -1.75498.
    exact = .4/math.pi*(3*p["mean"] - 1.754983319*(6*p["variance"])**.5)
    assert abs(result["confirmation"]["lower_tail_ns"] - exact) < .6
    with pytest.raises(ValueError):
        compare(twin, 0, 2)


def test_shared_study_replay_and_export(tmp_path, capsys):
    import json
    import zipfile
    from dynamis_science.lab.lab import Lab
    from dynamis_science.lab.response import Refusal
    lab = Lab(tmp_path/"study")
    preview = lab.look("research", {})
    assert not lab.store.history()
    from dynamis_science.lab import guide
    proposal = guide.Proposal("Fixture", "Synthetic study", (guide.Step("research", {}, "Test replay"),))
    assert not lab.store.events()
    saved, = guide.approve(lab, proposal)
    assert lab.store.events()[0]["actor"] == guide.ACTOR
    assert saved == lab.call("research", {})
    assert lab.store.events()[0]["actor"] == "researcher"
    from dynamis_science.lab.__main__ import main
    assert main([str(tmp_path/"study"), "research", "{}"]) == 0
    assert json.loads(capsys.readouterr().out) == saved
    assert lab.store.events()[0]["actor"] == "command line"
    assert preview["result"] == saved["result"]
    assert lab.call("replay", {"digest": saved["digest"]})["matches"]
    package = tmp_path/"study.zip"
    lab.call("export", dict(digest=saved["digest"], path=str(package)))
    with zipfile.ZipFile(package) as z:
        assert json.loads(z.read(f"objects/research-{saved['digest']}.json"))["result"] == saved["result"]
        assert any("pulse_protocol" in name for name in z.namelist())
    with pytest.raises(Refusal):
        lab.call("research", {"cutoff": 50})


def test_existing_lab_navigation_with_saved_research(qtbot, tmp_path):
    from dynamis_science.lab.lab import Lab
    from dynamis_science.lab.ui.window import Window

    folder = tmp_path / "ui"
    lab = Lab(folder)
    saved = lab.call("research", {})
    window = Window(str(folder))
    qtbot.addWidget(window)
    window.resize(1024, 720)
    window.show()
    assert window.here == "data"
    assert list(window.navigation) == ["data", "questions", "twin", "scenario", "sim", "evidence"]
    assert [button.text() for button in window.navigation.values()] == [
        "Data", "Questions", "Twin lab", "Scenario lab", "Simulation lab", "Evidence"
    ]
    window.go("evidence")
    assert window.book.currentWidget() is window.pages["evidence"].view
    assert lab.store.get(saved["digest"])["result"] == saved["result"]


def test_prespecified_reference_study():
    from scripts.qualify_research import evaluate
    report = evaluate()
    assert report == evaluate()
    assert all(report["checks"].values()), report


def test_tail_sensitivity_fixed_design_and_independent_quadrature():
    from scipy.integrate import quad
    from scipy.stats import norm
    from dynamis_science.lab.mechanics import tail_sensitivity

    values = tail_sensitivity(600., 12., 4, .25)
    assert [v["correlation"] for v in values] == [0., .25, 1.]
    for row, variance in zip(values, [4, 7, 16], strict=True):
        integral = quad(lambda z: (2400 + 12*math.sqrt(variance)*z)*norm.pdf(z),
                        -math.inf, norm.ppf(.1))[0]
        assert row["lower_tail_ns"] == pytest.approx(4*integral/math.pi, rel=1e-10)
    assert len(tail_sensitivity(600., 12., 1, 1.)) == 2
