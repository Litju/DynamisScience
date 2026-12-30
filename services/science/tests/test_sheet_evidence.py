"""Result-3 adoption across existing scientific entry points on the same sheet revision."""
import json
import subprocess
import sys

import pytest

from dynamis_science.lab.lab import Lab
from dynamis_science.lab.studio import research


@pytest.mark.parametrize("method", ["describe", "compare", "relate", "reliability"])
def test_sheet_evidence_across_routes(tmp_path, method):
    path = tmp_path / "visits.csv"
    records = ["person,visit,mass,power"]
    for i in range(10):
        for v in range(2):
            records.append(f"P{i},{v},{55 + i + v * (i % 3)},{190 + i * 3 + v * (i % 4)}")
    path.write_text("\n".join(records), encoding="utf8")
    folder = tmp_path / "workspace"
    lab = Lab(folder)
    columns = dict(person=dict(type="category", role="subject"), visit=dict(type="category"),
                   mass=dict(type="number", unit="kg"), power=dict(type="number", unit="W"))
    sheet = lab.call("add_sheet", dict(path=str(path), name="Visits", origin="SYNTHETIC", columns=columns))
    arguments = dict(describe=dict(columns=["mass"]), compare=dict(outcome="mass", by="visit"),
                     relate=dict(columns=["mass", "power"]), reliability=dict(outcome="mass", trials="visit"))
    request = dict(sheet=sheet["digest"], run=dict(method=method, **arguments[method]))
    manual = lab.call("analyse", request)
    body = dict(capability="analyse", request=request)
    preview = research.ask(lab, body)
    saved = research.ask(lab, dict(body, keep=True, preview=preview["preview"]))
    reopened = research.result(Lab(folder), saved["digest"])
    review = lab.review_workflow(dict(question="Compare the recorded visits", steps=[request]))
    reviewed = lab.execute_workflow_review(review)
    cli = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "dynamis_science.lab", str(folder), "analyse",
                          json.dumps(request)], capture_output=True, check=True, timeout=60)
    for output in (preview, saved, reopened, json.loads(cli.stdout)):
        assert output["tables"] == manual["tables"]
        assert output["providers"] == manual["providers"]
    from dynamis_stats.canonical import digest
    for receipt in (reviewed, Lab(folder).store.get(reviewed["digest"], "workflow")):
        assert receipt["nodes"][0]["providers"] == manual["providers"]
        for provider in receipt["nodes"][0]["providers"]:
            envelope = provider["envelope"]
            assert digest(envelope["value"]) == envelope["result_sha256"]
            assert digest({k: v for k, v in envelope.items() if k != "evidence_sha256"}) == envelope["evidence_sha256"]
    assert reviewed["tables"] == [dict(t, title="1. " + t["title"]) for t in manual["tables"]]
    assert lab.call("replay", dict(digest=saved["digest"]))["matches"]
    for provider in manual["providers"]:
        assert provider["version"] == "0.3.1"
        assert provider["envelope"]["schema_version"] == "dynamis-stats/result-3"
        assert provider["envelope"]["qualification"]["empirical"] == "not_established"
