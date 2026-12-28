"""RES-716 linked native selector → existing engine → immutable result journeys."""

import pytest

from dynamis_science import researchstore
from test_longitudinal_research import service, study, value  # noqa: F401


def test_planning_is_read_only_and_exclusions_match_execution(service, study, monkeypatch):  # noqa: F811
    identity, revision = study["id"], study["rev1"]
    original = researchstore.get_entity(identity)
    methods = service.analysis_methods(identity, "MET-CMJ-HEIGHT", revision_id=revision,
                                       excluded_subject_ids=["P01"])
    summary = next(m for m in methods if m["method_id"] == "METH-U-DESC")
    assert summary["status"] == "ELIGIBLE"
    assert summary["population"]["subjects"] == 11
    assert researchstore.get_entity(identity) == original
    with pytest.raises(researchstore.ResearchConflict):
        service.analysis_methods(identity, "MET-CMJ-HEIGHT", revision_id="stale")

    # Authored studies use their saved cohort rules, just as their execution path does.
    metric = researchstore.dataset_metrics(original["dataset_snapshot_id"])[0]
    cohort = researchstore.create_cohort(identity, "Two athletes", {**researchstore._default_cohort_definition(metric, original["dataset_snapshot_id"]),
                                                                 "include_subject_ids": ["P01", "P02"]})
    authored = {**researchstore.get_entity(identity), "workspace": False, "cohort_id": cohort["id"]}
    monkeypatch.setattr(researchstore, "get_entity", lambda _: authored)
    methods = service.analysis_methods(identity, metric["id"])
    assert next(m for m in methods if m["method_id"] == "METH-U-DESC")["population"]["subjects"] == 2
