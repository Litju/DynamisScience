from dataclasses import replace

import pytest

from dynamis_stats import registry


def request(**overrides):
    return {"schema_version": "dynamis-stats/local-1", "method": "descriptive.sample",
            "method_version": "1.0.0", "policy": "default/v1", "units": ["cm", "cm"]} | overrides


def test_positive_and_incompatible_method_references():
    method = registry.REGISTRY.resolve(request())
    assert method.kernel == "descriptive.describe"
    assert registry.REGISTRY.capability(request())["status"] == "available"
    for override in ({"schema_version": "local-2"}, {"method_version": "2.0.0"}, {"policy": "other"},
                     {"units": ["cm", "s"]}, {"units": []}, {"unknown": True}):
        with pytest.raises(ValueError):
            registry.REGISTRY.resolve(request(**override))


def test_registry_rejects_duplicate_authority_and_is_order_independent():
    methods = list(registry.REGISTRY.methods.values())
    with pytest.raises(ValueError, match="Duplicate provider"):
        registry.Registry([methods[0], replace(methods[0], runtime="scipy")])
    assert registry.Registry(reversed(methods)).catalogue() == registry.REGISTRY.catalogue()


def test_absent_optional_runtime_is_explicit(monkeypatch):
    method = registry.REGISTRY.resolve(request())
    fake = registry.Registry([replace(method, runtime="scipy")])
    monkeypatch.setattr(registry, "find_spec", lambda _: None)
    assert fake.capability(request())["status"] == "unavailable"


def test_binding_keeps_a_named_policy_fixed():
    registered = request(method="descriptive.cv.absolute_mean", policy="absolute-mean/v1")
    kernel = registry.REGISTRY.bind(registered)
    assert kernel([-12, -10, -8], ratio_scale=True) == 20
    with pytest.raises(ValueError, match="already fixes"):
        kernel([-12, -10, -8], ratio_scale=True, policy="positive-mean/v1")


def test_mismatched_provider_refuses_without_disabling_the_core(monkeypatch):
    np = pytest.importorskip("numpy")
    monkeypatch.setattr(np, "__version__", "0.0")
    ref = request(method="contrast.paired")
    assert "Expected numpy" in registry.REGISTRY.capability(ref)["reason"]
    with pytest.raises(ImportError, match="Expected numpy"):
        registry.REGISTRY.bind(ref)
    assert registry.REGISTRY.bind(request())([1, 2, 3])["mean"] == 2


def test_inference_requirements_match_build_and_offline_lock():
    import tomllib
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    dependencies = tomllib.loads((root / "pyproject.toml").read_text())["project"]["optional-dependencies"]
    lock = (root / "inference.lock.txt").read_text()
    assert dependencies["inference"] == [f"{name}=={pin}" for name, pin in registry.INFERENCE.items()]
    assert all(item in lock for item in dependencies["inference"])
