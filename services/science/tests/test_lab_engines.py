"""The bounded Julia and R workers: exact exchange, limits, cancelling, failures, and agreement with independent references."""
import subprocess
import time

import numpy as np
import pytest
from scipy import optimize, stats

from dynamis_science.lab import engines, methods
from dynamis_science.lab.engines import Budget, WorkerFailed
from dynamis_science.lab.response import Refusal

ready = {s["engine"]: s["available"] for s in engines.status()}
julia, r = (pytest.mark.skipif(not ready[e], reason=f"{e} is not on this computer") for e in ("julia", "r"))


def series(seed=1, n=40, drift=0.02, effect=0.0):
    rng = np.random.default_rng(seed)
    t = np.sort(rng.choice(200, n, False)).astype(float)
    x = rng.normal(size=n)
    level = 40 + np.r_[0, np.cumsum(rng.normal(0, np.sqrt(drift * np.diff(t))))]
    return t, level + effect * x + rng.normal(0, 1, n), x


def dense(t, y, X, q, ahead, Xa, P0=1e4):
    """Reference: the same model as one multivariate normal, with no recursion."""
    everywhere = np.r_[t, ahead] - t[0]
    H = np.c_[np.ones(len(everywhere)), np.r_[X, Xa]]
    latent = q * np.minimum.outer(everywhere, everywhere) + P0 * H @ H.T
    n = len(t)
    S = latent[:n, :n] + np.eye(n)
    solve = np.linalg.solve(S, y)
    return latent[n:, :n] @ solve, np.diag(latent[n:, n:] - latent[n:, :n] @ np.linalg.solve(S, latent[:n, n:])), y @ solve, np.linalg.slogdet(S)[1]


@julia
@pytest.mark.parametrize("effect", [0.0, 2.0])
def test_state_space_agrees_with_one_dense_normal(effect):
    t, y, x = series(effect=effect)
    ahead, k = np.array([205.0, 230.0]), int(effect > 0)
    X, Xa = x[:, None][:, :k], np.zeros((2, k))
    out, _ = methods.state_space(t, y, ahead, *((X, Xa) if k else ()))
    s, c = y.std(ddof=1), y.mean()
    m, sd = X.mean(0), X.std(0, ddof=1)
    cells = [dense(t, (y - c) / s, (X - m) / sd, q, ahead, (Xa - m) / sd) for q in out["grid"]]
    shape = 1 + len(y) / 2
    rate = np.array([0.1 + c_[2] / 2 for c_ in cells])
    logp = np.array([-c_[3] / 2 for c_ in cells]) - shape * np.log(rate) + np.log(np.r_[0.25, np.full(60, 0.75 / 60)])
    assert np.allclose(out["log_posterior"] - out["log_posterior"].max(), logp - logp.max(), atol=1e-6)
    w = np.exp(logp - logp.max())
    w /= w.sum()
    means, var = np.array([c_[0] for c_ in cells]), np.array([c_[1] for c_ in cells])
    assert np.allclose(out["forecast_mean"], c + s * (w @ means), atol=1e-6)
    for extra, name in ((0, "forecast_latent"), (1, "forecast_test")):
        for a in range(2):
            scale = np.sqrt(rate / shape * (var[:, a] + extra))
            exact = [optimize.brentq(lambda v: w @ stats.t.cdf((v - means[:, a]) / scale, 2 * shape) - p, -50, 50) for p in (0.025, 0.1, 0.5, 0.9, 0.975)]  # noqa: B023
            assert np.allclose(out[name][a], c + s * np.array(exact), atol=0.05 * s)     # 40,000 draws


@r
def test_mixed_model_agrees_with_the_closed_form_and_statsmodels():
    import statsmodels.api as sm
    rng = np.random.default_rng(3)
    g, t = np.repeat(np.arange(12), 8), np.tile(np.arange(8.0), 12)
    y = 30 + 0.4 * t + rng.normal(0, 2, 12)[g] + rng.normal(0, 1, 96)
    X = np.c_[np.ones(96), t]
    out, proof = methods.mixed_model(y, X, g)
    table = y.reshape(12, 8)
    inside, tc = table - table.mean(1, keepdims=True), np.arange(8.0) - 3.5
    slope = (inside @ tc).sum() / (12 * tc @ tc)
    rest = ((inside - slope * tc) ** 2).sum() / (96 - 12 - 1)
    assert out["estimate"][1] == pytest.approx(slope, abs=1e-7) and out["residual_sd"] ** 2 == pytest.approx(rest, rel=1e-5)
    assert out["se"][1] == pytest.approx(np.sqrt(rest / (12 * tc @ tc)), rel=1e-5) and out["df"][1] == 83
    assert out["group_cov"][0, 0] == pytest.approx(table.mean(1).var(ddof=1) - rest / 8, rel=1e-4)
    # unbalanced, with random slopes: an independent optimiser
    keep = rng.random(96) > 0.25
    y2 = y + rng.normal(0, 0.5, 12)[g] * t
    fit = sm.MixedLM(y2[keep], X[keep], g[keep], exog_re=X[keep]).fit(reml=True)
    mine, _ = methods.mixed_model(y2[keep], X[keep], g[keep], random_slope=True)
    assert np.allclose(mine["estimate"], fit.fe_params, rtol=1e-3) and np.allclose(mine["se"], fit.bse_fe, rtol=1e-2) and mine["loglik"] == pytest.approx(fit.llf, abs=1e-2)
    assert proof["engine_version"][0] == "4" and proof["measured"]["seconds"] < 60


@julia
@r
def test_the_same_request_gives_the_same_bytes():
    t, y, _ = series(4)
    a, b = (methods.state_space(t, y, [210.0]) for _ in range(2))
    assert all(np.array_equal(a[0][k], b[0][k]) for k in a[0]) and a[1]["inputs"] == b[1]["inputs"]
    g = np.repeat(np.arange(8), 6)
    X = np.c_[np.ones(48), np.tile(np.arange(6.0), 8)]
    c, d = (methods.mixed_model(np.sin(np.arange(48.0) * 3), X, g) for _ in range(2))
    assert all(np.array_equal(c[0][k], d[0][k]) for k in c[0])


@julia
@r
@pytest.mark.parametrize("call, words", [
    (lambda: methods.state_space(np.arange(5.0), np.arange(5.0)), "at least 8"),
    (lambda: methods.state_space(np.zeros(20), np.arange(20.0)), "must rise"),
    (lambda: methods.state_space(np.arange(20.0), np.ones(20)), "never changes"),
    (lambda: methods.state_space(np.arange(20.0), np.arange(20.0), [3.0]), "not come before"),
    (lambda: methods.state_space(np.arange(20.0), np.r_[np.nan, np.arange(19.0)]), "missing or infinite"),
    (lambda: methods.mixed_model(np.arange(30.0), np.ones((30, 1)), np.repeat([0, 1, 2], 10)), "at least 5 groups"),
    (lambda: methods.mixed_model(np.random.default_rng(1).normal(size=60), np.ones((60, 2)), np.repeat(np.arange(6), 10)), "same information"),
    (lambda: methods.mixed_model(np.ones(60_000), np.ones((60_000, 1)), np.arange(60_000)), "at most 50,000"),
])
def test_unsuitable_data_is_refused_in_plain_words(call, words):
    with pytest.raises(Refusal, match=words):
        call()


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """The real process machinery with a small R script in place of the worker."""
    def use(body):
        (tmp_path / "worker.R").write_text('job <- commandArgs(TRUE)[1]\n' + body, "utf-8")
        monkeypatch.setattr(engines, "HERE", tmp_path)
        return lambda **k: engines.run("r", "m", {}, dict(outcome=np.arange(3.0)), outputs=("x",), folder=tmp_path, **k)
    return use


def alive(word):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-CimInstance Win32_Process | Where-Object {{ $_.CommandLine -like '*{word}*' -and $_.Name -like 'R*' }}).Count"], capture_output=True, text=True).stdout
    return int(out.strip() or 0)


@r
def test_a_job_can_be_cancelled_and_leaves_nothing_behind(fake, tmp_path):
    job, began = fake("Sys.sleep(60)"), time.perf_counter()

    def stop(_):
        if time.perf_counter() - began > 1:
            raise InterruptedError
    with pytest.raises(InterruptedError):
        job(tick=stop)
    assert time.perf_counter() - began < 10 and not list(tmp_path.glob("job-*")) and alive(tmp_path.name) == 0


@r
@pytest.mark.parametrize("body, budget, error, words", [
    ("Sys.sleep(60)", Budget(1.5), Refusal, "Stopped after 1.5 seconds"),
    ("x <- lapply(1:100, function(i) rnorm(1e7))", Budget(60, 400), Refusal, "more than 400 MB"),
    ("stop('broken')", Budget(), WorkerFailed, "broken"),
    ("", Budget(), WorkerFailed, "failed"),
    ("writeBin(c(1,NaN), file.path(job,'x.buffer')); writeLines('[\"x\",2]', file.path(job,'done.jsonl'))", Budget(), WorkerFailed, "not finite"),
    ("writeBin(1, file.path(job,'x.buffer')); writeLines('[\"x\",2]', file.path(job,'done.jsonl'))", Budget(), WorkerFailed, "wrong size"),
    ("writeBin(1, file.path(job,'y.buffer')); writeLines('[\"y\",1]', file.path(job,'done.jsonl'))", Budget(), WorkerFailed, "not asked for"),
    ("writeLines('', file.path(job,'done.jsonl'))", Budget(), WorkerFailed, "did not return x"),
])
def test_limits_and_faults_never_yield_a_number(fake, body, budget, error, words):
    with pytest.raises(error, match=words):
        fake(body)(budget=budget)


@r
def test_a_worker_sees_no_secrets_and_no_text_from_the_data(fake, monkeypatch):
    monkeypatch.setenv("SOME_API_TOKEN", "hunter2")
    with pytest.raises(WorkerFailed) as error:
        fake("cat(names(Sys.getenv()), readLines(file.path(job,'job.jsonl'))); stop('end')")()
    assert "SOME_API_TOKEN" not in str(error.value)
    with pytest.raises(Refusal, match="cannot be sent"):
        engines.package("m", {}, {"../escape": np.ones(2)}, 1)


def test_a_missing_runtime_is_a_refusal_not_an_install(monkeypatch):
    monkeypatch.setenv("DYNAMIS_JULIA", "D:/nowhere/julia.exe")
    with pytest.raises(Refusal, match="was not found. Set DYNAMIS_JULIA"):
        engines.find("julia")
    assert [s["available"] for s in engines.status() if s["engine"] == "julia"] == [False]


def test_registry_rejects_malformed_jobs_before_starting_a_worker(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("A malformed job reached the worker")

    monkeypatch.setattr(engines, "run", unexpected)
    arrays = dict(time=np.arange(10.0), outcome=np.arange(10.0), ahead=np.array([11.0]))
    for name, numbers, data, seed in (
        ("unknown", {}, arrays, 1),
        ("state_space", {"extra": 1}, arrays, 1),
        ("state_space", {}, arrays | {"extra": np.ones(1)}, 1),
        ("state_space", {}, {k: v for k, v in arrays.items() if k != "time"}, 1),
        ("state_space", {}, arrays | {"outcome": np.array([np.nan])}, 1),
        ("state_space", {}, arrays | {"outcome": np.ones((10, 1))}, 1),
        ("state_space", {}, arrays | {"covariates": np.ones((10, 1))}, 1),
        ("state_space", {}, arrays | {"covariates": np.ones((10, 1)), "covariates_ahead": np.ones((2, 1))}, 1),
        ("mixed_model", dict(random_slope=1, serial=0), dict(outcome=np.ones(10), design=np.ones((10, 1)), group=np.ones(10)), 1),
        ("state_space", {}, arrays, -1),
    ):
        with pytest.raises(Refusal):
            methods.call(name, numbers, data, seed=seed)


def test_worker_proof_identifies_the_registered_method_and_exact_inputs(monkeypatch):
    def worker(engine, name, numbers, arrays, **options):
        assert engine == "julia" and name == "state_space"
        assert options["budget"] == methods.METHODS[name].budget
        return {"forecast_mean": np.array([1.0])}, dict(inputs="input-hash", script="script-hash", engine_version="1.13.5")

    monkeypatch.setattr(engines, "run", worker)
    _, proof = methods.state_space(np.arange(10.0), np.arange(10.0), [11.0], seed=7)
    envelope = proof["envelope"]
    assert envelope == dict(schema="scientific-worker@1", method="state_space", revision="1.0.0", engine="julia", seed=7,
                            budget=dict(seconds=60, memory_mb=1536), inputs="input-hash", script="script-hash", runtime_version="1.13.5")
    assert proof["version"] == envelope["revision"]


def test_column_major_arrow_tensor_and_json_controls():
    import json

    import pyarrow as pa

    matrix = np.arange(12.).reshape(3, 4)[:, ::-1]
    files = engines.package("mixed_model", {"serial": False}, {"design": matrix}, 123)
    rows = [json.loads(line) for line in files["job.jsonl"].splitlines()]
    assert rows[:3] == [["schema", 2], ["method", "mixed_model"], ["seed", 123]]
    _, name, offset, *shape = rows[-1]
    raw = files[name + ".arrow"]
    assert np.array_equal(pa.ipc.read_tensor(pa.BufferReader(raw)).to_numpy(), matrix)
    assert np.array_equal(np.frombuffer(raw[offset:], "<f8").reshape(shape, order="F"), matrix)


def test_response_limits_are_aggregate_and_shape_arithmetic_cannot_wrap(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "MAX_VALUES", 3)
    (tmp_path / "x.buffer").write_bytes(bytes(16))
    for control in ('["x",2]\n["y",2]', '["x",-1]', '["x",true]', '["x",2,2,2,2]', '["x",2]\n["x",2]'):
        (tmp_path / "done.jsonl").write_text(control, encoding="ascii")
        with pytest.raises(WorkerFailed):
            engines._read(tmp_path, ("x", "y"), "test")


def test_runtime_pin_mismatch_refuses(monkeypatch, tmp_path):
    program = tmp_path / "runtime"
    program.touch()
    monkeypatch.setenv("DYNAMIS_JULIA", str(program))
    monkeypatch.setattr(engines, "_version", lambda *args: "0.1")
    with pytest.raises(Refusal, match="requires Julia"):
        engines.find("julia")
