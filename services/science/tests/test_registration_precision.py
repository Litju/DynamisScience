"""A registration must not change when it is read back from the workspace."""
import math

from dynamis_science.lab.lab import Lab


def test_precision_of_frozen_registration(tmp_path):
    lab = Lab(tmp_path/"workspace")
    request = dict(name="Precision", question="Does B increase force?", design="one person",
                   persons=["P"], conditions=["A","B"], pairs=8, unit="N", outcome="force",
                   smallest=math.pi, noise=math.sqrt(2))
    plan = lab.call("register_experiment", request)
    digest = plan["digest"]
    stored = Lab(tmp_path/"workspace").store.get(digest)
    for k in ("noise", "smallest"):
        assert stored["request"][k] == plan["request"][k] == request[k]
    assert lab.call("register_experiment", request)["digest"] == digest
    assert lab.call("replay", dict(digest=digest))["matches"]


def test_two_sided_power_against_conditional_normal_integral():
    from scipy.integrate import quad
    from scipy.stats import chi2, norm, t
    from dynamis_science.lab.experiment import power

    for df in (7, 19):
        critical = t.ppf(.975, df)
        for shift in (0., 1., 4., math.pi*math.sqrt(8), 11.):
            def integrand(v):
                threshold = critical*math.sqrt(v/df)
                return (norm.sf(threshold-shift)+norm.cdf(-threshold-shift))*chi2.pdf(v, df)
            answer, _ = quad(integrand, 0, math.inf, epsabs=1e-12, epsrel=1e-12)
            assert abs(power(shift, 1., df) - answer) < 1e-11
