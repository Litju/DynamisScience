"""Read only the synthetic catalogue and preserve historical availability labels."""
import json

import pytest

from dynamis_science import scientific_library
from dynamis_science.generate import _registry
from dynamis_science.lab.response import Refusal
from dynamis_science.lab.studio.__main__ import Studio


def test_historical_library(tmp_path, monkeypatch):
    monkeypatch.setattr(scientific_library, "ARTIFACT_DIR", tmp_path)
    studio = Studio(tmp_path / "workspace")
    request = {"do": "historical_library"}
    assert not any(studio.post("research", request).values())
    registry = _registry([])
    path = tmp_path / "registry.json"
    original = json.dumps(registry).encode()
    path.write_bytes(original)
    view = studio.post("research", request)
    assert path.read_bytes() == original
    assert view["protocols"] == registry["protocols"]
    assert view["algorithms"] == registry["algorithms"]
    assert view["models"] == registry["models"]
    assert {row["status"] for row in view["models"]} == {"PROTOTYPE", "UNAVAILABLE"}
    assert any(row["id"] == "MET-CMJ-IMPULSE" for row in view["metrics"])
    assert any(row["id"] == "METH-LONG" for row in view["methods"])
    for content in ("{", '{"models":[null]}', '{"metrics":[{}]}'):
        path.write_text(content)
        with pytest.raises(Refusal, match="synthetic definition library"):
            studio.post("research", request)
