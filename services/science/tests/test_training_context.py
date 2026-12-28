"""Executable source admission checks for the native training context workflow."""

import csv
from pathlib import Path

import pytest

from dynamis_science import admission, context_import, context_timeline as timeline, training_context as context
from test_reconciliation import setup  # noqa: F401

SOURCE = "CONTEXT-STUDY"
FIELDS = (*context.REQUIRED, *context.OPTIONAL)


def export(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def training(**changes):
    return {"participant": "A01", "record_id": "session-1", "kind": "TRAINING", "status": "OBSERVED",
            "occurred_at": "2026-08-01T18:00:00-03:00", "scheduled_at": "2026-08-01T17:30:00-03:00",
            "duration": "2400", "duration_unit": "s", "rpe": "5.5", "rpe_scale": "CR10", **changes}


def wellness(**changes):
    return {"participant": "A01", "record_id": "wellness-1", "kind": "WELLNESS", "status": "MISSING",
            "scheduled_at": "2026-08-02T09:00:00-03:00", "measure": "sleep_duration", "unit": "h",
            "questionnaire": "Morning check-in", "questionnaire_version": "1", "reason": "No response", **changes}


@pytest.fixture
def workspace(setup):
    service, identity, _, detail = setup
    admission.register_source({
        "id": SOURCE, "name": "Synthetic training log", "publisher": "Test lab",
        "dataset_identity": "Context fixture", "version": "1", "acquisition_method": "Fixture",
        "license_or_agreement": "Internal fixture only", "redistribution_restrictions": "Internal",
        "permitted_uses": ["research"], "privacy_status": "TEST_FIXTURE", "rights_status": "FIXTURE_ONLY",
    })
    return service, identity, detail["active_data_revision_id"]


@pytest.mark.parametrize(("rows", "mappings", "error"), [
    ([training(participant="A07")], {"A07": "A08"}, "Participant mapping conflict"),
    ([training(participant="unknown")], {}, "Participant mapping conflict"),
    ([training(), training()], {}, "unique within the source"),
    ([training(), training(record_id="duplicate")], {}, "Duplicate observation"),
    ([training(duration_unit="m")], {}, "min or s"),
    ([training(rpe_scale="CR20")], {}, "CR10"),
    ([training(occurred_at="2026-08-01T18:00:00")], {}, "explicit UTC offset"),
    ([training(occurred_at="2026-02-30T18:00:00-03:00")], {}, "explicit UTC offset"),
    ([training(occurred_at="2026-08-01T18:00:00-03:70")], {}, "explicit UTC offset"),
    ([training(occurred_at="2026-08-01T18:00:00-00:00")], {}, "explicit UTC offset"),
    ([wellness(value="8")], {}, "explicitly missing"),
    ([wellness(), wellness(participant="A02", record_id="wellness-2", unit="s")], {}, "one explicit measurement unit"),
])
def test_source_rejections(workspace, tmp_path, rows, mappings, error):
    _, identity, revision = workspace
    file = export(tmp_path / "invalid.csv", rows)
    with pytest.raises(ValueError, match=error):
        context.preview(identity, revision, SOURCE, file, context.SourceMapping(participants=mappings))
    assert context.source_history(identity, revision) == []


def test_context_version_integrity_rights_and_repeat_file(workspace, tmp_path):
    _, identity, revision = workspace
    mapping = context.SourceMapping()
    source = export(tmp_path / "source.csv", [training()])
    preview, _ = context.preview(identity, revision, SOURCE, source, mapping)
    first = context.attach(identity, revision, SOURCE, source, mapping, preview, "Researcher")
    assert context.attach(identity, revision, SOURCE, source, mapping, preview, "Researcher") == first
    view = timeline.build(identity, revision, timeline.TimelineQuery(subject_id="A01"))
    frozen = timeline.freeze(view, "First recorded load")
    updated = export(tmp_path / "source-v2.csv", [training(rpe="6")])
    preview, _ = context.preview(identity, revision, SOURCE, updated, mapping)
    new = context.attach(identity, revision, SOURCE, updated, mapping, preview, "Researcher")
    assert new["version"] == 2 and new["changes"] == {"changed": 1}
    assert timeline.reopen(identity, frozen["id"]) == frozen
    with pytest.raises(RuntimeError, match="changed"):
        timeline.freeze(view, "Stale view")
    active = context.observations(identity, revision, ["A01"])[1][0]
    previous = context.observations(identity, revision, ["A01"], [first["id"]])[1][0]
    assert (active["session_load_au"], previous["session_load_au"]) == (240, 220)
    artefact = admission.get_source_artifact(new["artifact_id"])
    Path(artefact["stored_path"]).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        context.observations(identity, revision, ["A01"])
    assert timeline.reopen(identity, frozen["id"]) == frozen
    registry = admission._artifact_path("admission_sources.json")
    rows = admission.list_sources()
    admission._save_list(registry, [{**row, "permitted_uses": []} if row["id"] == SOURCE else row for row in rows])
    with pytest.raises(ValueError, match="research permission"):
        timeline.reopen(identity, frozen["id"])


def test_context_attachment_rolls_back_parquet_when_catalogue_commit_fails(workspace, tmp_path, monkeypatch):
    from dynamis_science import researchstore as store
    from dynamis_science.data_root import paths

    _, identity, revision = workspace
    file = export(tmp_path / "attachment.csv", [training()])
    mapping = context.SourceMapping()
    preview, _ = context.preview(identity, revision, SOURCE, file, mapping)
    with monkeypatch.context() as patch:
        def fault(*args, **kwargs):
            raise RuntimeError("injected catalogue failure")

        patch.setattr(store, "_audit", fault)
        with pytest.raises(RuntimeError, match="injected catalogue failure"):
            context.attach(identity, revision, SOURCE, file, mapping, preview, "Independent reviewer")
    assert context.source_history(identity, revision) == []
    assert not list((paths()["research"] / "context").glob("*.parquet"))
    assert context.attach(identity, revision, SOURCE, file, mapping, preview, "Independent reviewer")["version"] == 1


def test_mapping_suggests_unambiguous_headers_and_does_not_guess_athletes(workspace, tmp_path):
    _, identity, revision = workspace
    file = tmp_path / "export.csv"
    file.write_text("Athlete ID,Observation ID,Record Type,Status,Timestamp,Duration unit,RPE Scale\n"
                    "ATH-01,session1,TRAINING,OBSERVED,2026-08-01T18:00:00-03:00,s,CR10\n",
                    encoding="utf-8")
    preview = context_import.mapping_preview(identity, revision, file)
    assert preview["columns"]["participant"] == "Athlete ID"
    assert preview["columns"]["record_id"] == "Observation ID"
    assert preview["columns"]["occurred_at"] == "Timestamp"
    assert preview["identities"] == {"ATH-01": None}
    assert preview["units"]["duration_unit"] == ["s"]
    assert preview["source_id"] is None and preview["problems"] == []

    file.write_text("Athlete ID,Subject ID,Observation ID,Record Type,Status\nA01,A02,record1,TRAINING,OBSERVED\n",
                    encoding="utf-8")
    ambiguous = context_import.mapping_preview(identity, revision, file)
    assert "participant" not in ambiguous["columns"]
    assert ambiguous["problems"] == ["Choose columns for Athlete."]


