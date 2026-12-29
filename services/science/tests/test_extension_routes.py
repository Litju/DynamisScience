"""Every added method gives the same numbers in the engine, the Studio, a reviewed workflow, the command line and a replay."""
import csv
import json
import subprocess
import sys

import numpy as np
import pytest

from dynamis_science.lab import extensions
from dynamis_science.lab.lab import Lab
from dynamis_science.lab.studio import research

rng = np.random.default_rng(11)
WHO, N, CAT = dict(type="category", role="subject"), dict(type="number", unit="N"), dict(type="category")


def generalized():
    x = rng.normal(size=60)
    return dict(who=WHO, y=dict(type="number"), x=N), [(f"P{i}", int(rng.poisson(np.exp(1 + .2 * v))), v) for i, v in enumerate(x)], dict(outcome="y", terms=["x"], family="count")


def repeated_conditions():
    return dict(who=WHO, g=CAT, y=N), [(f"P{i}", g, rng.normal()) for i in range(12) for g in "ABC"], dict(outcome="y", condition="g")


def resample():
    return dict(who=WHO, g=CAT, y=N), [(f"P{i}", "AB"[i % 2], rng.normal()) for i in range(30)], dict(outcome="y", by="g", draws=1999)


def random_effects():
    return dict(study=CAT, y=N, se=N), [(f"S{i}", rng.normal(1, .5), .2 + i / 50) for i in range(8)], dict(study="study", estimate="y", standard_error="se", independent_studies=True)


@pytest.mark.parametrize("method", list(extensions.METHODS))
def test_every_interface_gives_the_same_numbers(tmp_path, method):
    fields, rows, options = globals()[method]()
    path = tmp_path / "source.csv"
    with path.open("w", encoding="utf8", newline="") as stream:
        csv.writer(stream).writerows([list(fields), *rows])
    folder = tmp_path / "workspace"
    lab = Lab(folder)
    sheet = lab.call("add_sheet", dict(path=str(path), name="Samples", origin="SYNTHETIC", columns=fields))
    request = dict(sheet=sheet["digest"], run=dict(method=method, **options))
    manual = lab.call("analyse", request)
    body = dict(capability="analyse", request=request)
    preview = research.ask(lab, body)
    saved = research.ask(lab, dict(body, keep=True, preview=preview["preview"]))
    reviewed = lab.execute_workflow_review(lab.review_workflow(dict(question="Check one method", steps=[request])))
    cli = subprocess.check_output([sys.executable, "-B", "-X", "utf8", "-m", "dynamis_science.lab", str(folder), "analyse", json.dumps(request)], timeout=60)
    assert json.loads(cli)["tables"] == manual["tables"] == saved["tables"] == preview["tables"]
    assert reviewed["tables"] == [dict(t, title="1. " + t["title"]) for t in manual["tables"]]
    assert Lab(folder).call("replay", dict(digest=saved["digest"]))["matches"]


def test_every_method_is_named_in_the_studio():
    assert set(extensions.TITLES) == set(extensions.METHODS)
