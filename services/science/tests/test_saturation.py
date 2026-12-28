"""Independent dense Gaussian checks for the leave-one-participant-out mixture."""
from copy import deepcopy

import numpy as np
import pytest
from scipy.stats import multivariate_normal, norm

from dynamis_science.lab.saturation import compare
from scripts.qualify_saturation import generate


def estimate(panel):
    return compare(panel, "0", 12, 4., .3, .7)


def test_saturation_dense_reference_and_participant_exclusion():
    panel, _, _ = generate(107923001)
    components, scores = estimate(panel)
    y = np.array([r[3] for p in range(1, 9) for r in panel[str(p)][12:]])
    t = np.tile(np.arange(12)+.5, 8)
    person = np.repeat(np.arange(8), 12)
    within = person[:, None] == person
    evidence, means, variances = [], [], []
    for k in (0., .25, 1.):
        def load(p, at):
            return sum(x*np.exp((day-at)/4)/(1+k*x) for day, _, _, x, _ in panel[str(p)][:12] if day < at)
        x = np.array([load(i+1, at) for i, at in zip(person, t)])
        q = load(0, 12)
        covariance = within*np.exp(-abs(t[:, None]-t)/4) + np.eye(len(t))*.04
        covariance += (.49+within*.09)*np.outer(x, x)
        evidence.append(multivariate_normal.logpdf(y, cov=covariance))
        cross = q*.49*x
        w = np.linalg.solve(covariance, cross)
        means.append(w@y)
        variances.append(1+q*q*.58-w@cross)
    weights = np.exp(np.array(evidence)-max(evidence))
    weights /= weights.sum()
    np.testing.assert_allclose(np.array(components)[:, [1,4,5,6]],
                               np.array([evidence,means,variances,weights]).T, rtol=0, atol=1e-8)
    obs = panel["0"][-1][3]
    var = np.array(variances)+.04
    loss = -np.log(weights@norm.pdf(obs, means, np.sqrt(var)))
    np.testing.assert_allclose([scores[0][3], scores[0][4], scores[0][6]],
                               [weights@means, weights@(var+np.square(means))-(weights@means)**2, loss],
                               atol=1e-8, rtol=0)
    changed = deepcopy(panel)
    changed["0"].append((4, 4, "force", 50., .2))
    changed["1"].append((3, 12, "force", 90., .2))
    assert estimate(changed) == (components, scores)
    changed["0"][-2] = (12, 12, "force", obs+1, .2)
    assert estimate(changed)[0] == components


def test_saturation_refuses_missing_and_unsupported_doses():
    panel, _, _ = generate(107923002)
    panel["0"].pop(0)
    with pytest.raises(ValueError, match="daily exposure"):
        estimate(panel)
    panel["0"].append((0, 0, "dose", 3., None))
    with pytest.raises(ValueError, match="range"):
        estimate(panel)


@pytest.mark.parametrize("module", ["saturation.py", "dynamic.py", "observations.py"])
def test_peer_model_implementation_is_fingerprinted(monkeypatch, module):
    from pathlib import Path
    from dynamis_science.lab import lab

    original = lab.environment()
    read = Path.read_bytes
    target = Path(lab.__file__).with_name(module)

    def changed(path):
        return read(path) + (b"\n# simulated revision\n" if path == target else b"")

    monkeypatch.setattr(Path, "read_bytes", changed)
    revised = lab.environment()
    assert revised["code"] != original["code"]
    assert revised["dynamis_stats"] == original["dynamis_stats"]
    assert not lab._same_code(original, revised)
