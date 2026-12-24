"""The squad model against direct numerical integration, and on squads with known truth."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np
import pytest

from dynamis_science.lab import pool, simulate, synthetic
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.response import Refusal


def evidence_from(b, v, wide):
    """Two independent effects with a N(b, v) likelihood, as a single-athlete fit under a N(0, wide^2) prior reports them."""
    precision = 1 / v + 1 / wide**2
    return pool.Evidence((b / v / precision)[:, None], np.array([np.diag(1 / p) for p in precision])[:, None], np.full((len(b), 1), wide))


def test_matches_direct_integration():
    b = np.array([[0.32, -0.1], [0.05, -0.3], [0.18, -0.2], [0.40, 0.0], [0.11, -0.25], [-0.02, -0.15]])
    v, wide = np.array([[0.01, 0.02], [0.002, 0.01], [0.03, 0.01], [0.02, 0.03], [0.004, 0.02], [0.01, 0.002]]), 0.6
    found = pool.fit(evidence_from(b, v, wide), 4000, 1, points=8000)
    for k in range(2):  # oracle: integrate squad mean and spread on a grid with athlete effects removed analytically
        m, w = np.meshgrid(np.linspace(-1, 1, 401), np.linspace(0.002, 1.2, 600), indexing="ij")
        total = v[:, k, None, None] + w**2
        logp = -0.5 * (m / 0.6) ** 2 - 0.5 * (w / 0.3) ** 2 + np.sum(-0.5 * np.log(total) - 0.5 * (b[:, k, None, None] - m) ** 2 / total, axis=0)
        p = np.exp(logp - logp.max())
        p /= p.sum()
        assert found["mean"][:, k].mean() == pytest.approx((p * m).sum(), abs=0.005)
        assert found["omega"][:, k].mean() == pytest.approx((p * w).sum(), abs=0.005)
        shrunk = [(p * ((b[i, k] * w**2 + m * v[i, k]) / (v[i, k] + w**2))).sum() for i in range(6)]
        assert found["theta"][..., k].mean(axis=1) == pytest.approx(shrunk, abs=0.006)
        spread = [(p * (v[i, k] * w**2 / (v[i, k] + w**2) + ((b[i, k] * w**2 + m * v[i, k]) / (v[i, k] + w**2)) ** 2)).sum() - s**2 for i, s in enumerate(shrunk)]
        assert found["theta"][..., k].std(axis=1) == pytest.approx(np.sqrt(spread), rel=0.05)
    assert found["effective"] > 2000


def test_correlated_effects_match_the_matrix_formula():
    rng = np.random.default_rng(5)
    root = rng.normal(size=(7, 3, 2, 2)) * 0.2
    cov, mean, prior = root @ root.transpose(0, 1, 3, 2) + 0.002 * np.eye(2), rng.normal(0, 0.2, (7, 3, 2)), np.full((7, 3), 0.9)
    m, omega = np.array([[0.1, -0.2]]), np.array([[0.2, 0.05]])
    log, mean0, mean1, a, b, c, det = pool.Evidence(mean, cov, prior).update(m, omega)
    i, s = 4, 1
    Q = np.linalg.inv(cov[i, s]) - np.eye(2) / 0.81
    A = Q + np.diag(omega[0] ** -2)
    r = np.linalg.inv(cov[i, s]) @ mean[i, s] + m[0] / omega[0] ** 2
    assert (mean0[i, s, 0], mean1[i, s, 0]) == pytest.approx(tuple(np.linalg.solve(A, r)))
    # ratio of the two marginal likelihoods by brute-force integration over both effects
    x, y = np.meshgrid(np.linspace(-6, 6, 2401), np.linspace(-6, 6, 2401), indexing="ij")
    e = np.stack([x, y], axis=-1)
    like = np.exp(-0.5 * np.einsum("...j,jk,...k->...", e - mean[i, s], np.linalg.inv(cov[i, s]), e - mean[i, s])) / np.sqrt(np.linalg.det(cov[i, s])) / (2 * np.pi)
    ratio = like * np.exp(-0.5 * np.sum(((e - m[0]) / omega[0]) ** 2, axis=-1)) / omega[0].prod() / (np.exp(-0.5 * np.sum(e**2, axis=-1) / 0.81) / 0.81)
    assert log[i, s, 0] == pytest.approx(np.log(ratio.sum() * 0.005**2), abs=1e-3)


def test_similar_athletes_are_pulled_together_and_estimates_improve():
    rng = np.random.default_rng(4)
    truth = rng.normal(0.2, 0.05, (20, 2))
    b = truth + rng.normal(0, 0.2, (20, 2))
    found = pool.fit(evidence_from(b, np.full((20, 2), 0.04), 0.6), 2000, 1)
    assert np.sqrt(np.mean((found["theta"].mean(axis=1) - truth) ** 2)) < 0.6 * np.sqrt(np.mean((b - truth) ** 2))


def test_shared_uncertainty_widens_a_group_average():
    """When the squad mean is poorly known, athletes are wrong together, so averaging them does not cancel the error."""
    found = pool.fit(evidence_from(np.full((12, 2), 0.2), np.full((12, 2), 0.3), 0.6), 4000, 1)
    theta = found["theta"][..., 0]
    assert theta.mean(axis=0).std() > 1.5 * np.sqrt(np.mean(theta.var(axis=1)) / 12)


def test_squad_evidence_adds_up_but_noise_does_not_open_the_gate():
    assert pool.gate([1.5] * 8, [1.0] * 8)["supported"] and not pool.gate([1.5], [1.0])["supported"]
    assert not pool.gate([-0.5] * 20, [1.0] * 20)["supported"]
    with pytest.raises(Refusal, match="at least 5"):
        pool.fit(evidence_from(np.zeros((4, 2)), np.ones((4, 2)), 0.6), 100, 1)


def test_squad_model_end_to_end(squad):
    lab, twins, dataset = squad
    found = lab.call("pool", dict(twins=[t["digest"] for t in twins], draws=1000))
    assert found["status"] == "SUPPORTED"
    width = lambda e: e["high95"] - e["low95"]  # noqa: E731
    assert np.mean([width(r["effects"]["slow"]["squad"]) / width(r["effects"]["slow"]["alone"]) for r in found["athletes"]]) < 0.9
    assert lab.call("replay", dict(digest=found["digest"]))["matches"]
    weak = next(t for t in twins if t["status"] != "SUPPORTED")
    start = date.fromisoformat(weak["now"]).weekday()
    plans = [dict(name=n, dose=list(simulate.block(n, weak["usual_week"], 14, start, **k).dose)) for n, k in (("Hold", {}), ("Taper", dict(taper_days=7, taper_cut=0.3)))]
    request = dict(twin=weak["digest"], scenarios=plans, reference="Hold")
    with pytest.raises(Refusal, match="Held-out tests do not show"):
        lab.call("simulate", request)
    helped = lab.call("simulate", dict(**request, pool=found["digest"]))
    assert helped["status"] == "WITHIN VALIDATED LIMITS" and lab.call("replay", dict(digest=helped["digest"]))["matches"]
    on = (date.fromisoformat(weak["now"]) + timedelta(14)).isoformat()
    names = [dict(name="Hold"), dict(name="Taper", plan=dict(taper_days=7, taper_cut=0.3))]
    both = lab.call("squad", dict(twins=found["twins"], pools=[found["digest"]], scenarios=names, reference="Hold", on=on, group_by="position"))
    mine = next(r for r in both["result"]["athletes"] if r["athlete"] == weak["athlete"])
    assert mine["basis"] == "squad"
    alone = next(r for r in helped["summary"]["rows"] if r["scenario"] == "Taper")
    assert mine["scenarios"][1]["difference"]["mean"] == pytest.approx(alone["delta_mean"], abs=1e-3)
    path = lab.store.folder / "out.zip"
    assert lab.call("export", dict(digest=both["digest"], path=str(path)))["objects"] == 1 + 1 + len(twins) + 1


@pytest.fixture(scope="module")
def squad(tmp_path_factory):
    files = synthetic.generate_squad(tmp_path_factory.mktemp("source"), positions={"Winger": (4, 70, 43.0), "Midfielder": (6, 72, 40.0)})
    lab = Lab(tmp_path_factory.mktemp("lab") / "workspace")
    dataset = lab.call("import_data", dict(name="Squad", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster")}))["digest"]
    jobs = [dict(dataset=dataset, athlete=f"P{i:02d}", metric="CMJ_HEIGHT", dose="session_rpe") for i in range(1, 11)]
    with ThreadPoolExecutor(3) as threads:
        return lab, list(threads.map(lambda job: Lab(lab.store.folder).call("calibrate", job), jobs)), dataset
