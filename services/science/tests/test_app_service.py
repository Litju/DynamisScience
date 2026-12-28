from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

from dynamis_science.app_service import DynamisAppService
from dynamis_science import qualification_real, realstore, researchstore


def test_parquet_preview_is_bounded_and_offset_correct(tmp_path, monkeypatch):
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(tmp_path / "private"))
    service = DynamisAppService()
    service.ensure_initialized()

    first = service.read_table_page("DS-SYNTH-001", "cmj_trials", offset=0, limit=5)
    later = service.read_table_page("DS-SYNTH-001", "cmj_trials", offset=5, limit=5)
    full = researchstore.read_snapshot_table("DS-SYNTH-001", "cmj_trials")

    assert first["total_rows"] == 884
    assert len(first["rows"]) == len(later["rows"]) == 5
    assert first["rows"][0]["trial_id"] == full.row(0, named=True)["trial_id"]
    assert later["rows"][0]["trial_id"] == full.row(5, named=True)["trial_id"]
    with pytest.raises(ValueError, match="limit"):
        service.read_table_page("DS-SYNTH-001", "cmj_trials", limit=501)
    with pytest.raises(researchstore.ResearchNotFound):
        service.read_table_page("DS-SYNTH-001", "..\\study.json")


def test_fixture_generator_build_override_preserves_repository_manifest(tmp_path):
    repository_manifest = Path(__file__).resolve().parents[3] / "data" / "synthetic" / "generator_manifest.json"

    def checksum(path: Path) -> str:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()

    before = checksum(repository_manifest)
    fixture_root = tmp_path / "packaged-synthetic-fixture"
    environment = os.environ.copy()
    environment["DYNAMISSCIENCE_FIXTURE_DIR"] = str(fixture_root)
    process = subprocess.run(
        [sys.executable, "-m", "dynamis_science.generate"],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert process.returncode == 0, process.stderr
    assert (fixture_root / "parquet" / "force_traces.parquet").is_file()
    assert (fixture_root / "artifacts" / "dataset_snapshot.json").is_file()
    after = checksum(repository_manifest)
    assert after == before


def test_the_app_opens_studio_and_nothing_else(monkeypatch, tmp_path):
    from dynamis_science.lab.studio import __main__ as studio
    from scripts import app_entry
    settings = tmp_path / "settings.json"
    monkeypatch.setenv("DYNAMISSCIENCE_SETTINGS_FILE", str(settings))
    monkeypatch.delenv("DYNAMISSCIENCE_DATA_ROOT")
    root = Path(os.environ["DYNAMISSCIENCE_TEST_ROOT"]) / "remembered"
    monkeypatch.setattr(studio, "main", lambda args: args)
    settings.write_text(json.dumps({"data_root": str(root)}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["DynamisScience.exe"])
    assert app_entry.main() == [str(root / "lab")]
    monkeypatch.setattr(sys, "argv", ["DynamisScience.exe", "--desktop"])
    assert app_entry.main() == []


def _isolated_real_root(tmp_path: Path) -> Path:
    source_root = Path(os.environ.get("DYNAMISSCIENCE_TEST_SOURCE_ROOT", r"D:\datasets\DynamisScience"))
    source_snapshots = source_root / "snapshots"
    snapshot_paths = sorted(source_snapshots.glob("DS-REAL-*")) if source_snapshots.is_dir() else []
    admissions = source_root / "manifests" / "admissions.json"
    source_database = source_root / "research" / "research.db"
    if len(snapshot_paths) < 2 or not admissions.is_file() or not source_database.is_file():
        pytest.skip("Verified private Mendeley and MoveSmart snapshots are not available")
    target_root = tmp_path / "isolated-real-data"
    (target_root / "snapshots").mkdir(parents=True)
    (target_root / "manifests").mkdir()
    (target_root / "research").mkdir()
    shutil.copy2(admissions, target_root / "manifests")
    for source in snapshot_paths:
        copied = target_root / "snapshots" / source.name
        shutil.copytree(source, copied)
        manifest = json.loads((copied / "snapshot.json").read_text(encoding="utf-8"))
        for filename, expected in manifest.get("checksums", {}).items():
            with (copied / filename).open("rb") as handle:
                assert hashlib.file_digest(handle, "sha256").hexdigest() == expected
    source_connection = sqlite3.connect(
        f"file:{source_database.as_posix()}?mode=ro", uri=True
    )
    target_connection = sqlite3.connect(target_root / "research" / "research.db")
    try:
        source_connection.backup(target_connection)
    finally:
        target_connection.close()
        source_connection.close()
    return target_root


def test_raw_archive_r_pipeline_reproduces_reliability_and_trial_selection(tmp_path, monkeypatch):
    rscript = os.environ.get("DYNAMISSCIENCE_RSCRIPT", "")
    raw = Path(r"D:\datasets\DynamisScience\extracted\zenodo-17376717\Dataset")
    if not (rscript and Path(rscript).is_file() and raw.is_dir()):
        pytest.skip("R and the extracted MoveSmart archive are required")
    root = _isolated_real_root(tmp_path)
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(root))
    from dynamis_science import realanalysis

    script = Path(__file__).resolve().parents[1] / "scripts" / "real_reliability_pipeline.R"
    output = tmp_path / "r"
    subprocess.run([rscript, str(script), str(raw), str(output), "walk", "8"], check=True, capture_output=True, timeout=600)
    reference = pl.read_csv(output / "icc.csv").row(0, named=True)
    selected = pl.read_csv(output / "selected_trials.csv")
    snapshot = next(path for path in (root / "snapshots").iterdir() if path.name.startswith("DS-REAL-MOVESMART"))
    trials = pl.read_parquet(snapshot / "signal_trials.parquet").filter(pl.col("activity") == "Walking")
    result = realanalysis.reliability(snapshot.name, sorted(set(trials["subject_id"])), "Walking", 8)
    assert reference["all_orders_match_trial_number"]  # acquisition timestamps agree with trial numbers
    assert sorted(set(selected["subject_id"])) == result["subject_ids"]
    for subject in result["subject_ids"]:
        expected = sorted(trials.filter(pl.col("subject_id") == subject)["trial_number"].to_list())[: result["trials_per_subject"]]
        assert selected.filter(pl.col("subject_id") == subject)["trial"].to_list() == expected
    pairs = {
        "icc_3_1": "icc_3_1", "icc_3_1_ci_low": "icc_3_1_ci_low", "icc_3_1_ci_high": "icc_3_1_ci_high",
        "icc_1_1_sensitivity": "icc_1_1", "icc_2_1_sensitivity": "icc_2_1", "typical_error": "typical_error_n",
        "minimal_detectable_change_95": "mdc95_n", "ms_between": "ms_subject", "ms_error": "ms_error", "ms_trials": "ms_trial",
    }
    for key, reference_key in pairs.items():
        assert result[key] == pytest.approx(reference[reference_key], rel=1e-9), key
    assert (reference["df_subject"], reference["df_trial"], reference["df_error"]) == (8, 4, 32)


def test_raw_source_r_pipeline_reproduces_mixedlm_fit_and_residuals(tmp_path, monkeypatch):
    rscript = os.environ.get("DYNAMISSCIENCE_RSCRIPT", "")
    workbook = Path(r"D:\datasets\DynamisScience\sources\mendeley-6p99569x66\DATA.xlsx")
    if not (rscript and Path(rscript).is_file() and workbook.is_file()):
        pytest.skip("R and the Mendeley source workbook are required")
    import csv

    import numpy as np
    import openpyxl

    root = _isolated_real_root(tmp_path)
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(root))
    from dynamis_science import realanalysis

    dump = tmp_path / "DATA.csv"  # verbatim sheet dump; all derivation happens in R
    sheet = openpyxl.load_workbook(workbook, read_only=True, data_only=True)["DATA"]
    with dump.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        for row in sheet.iter_rows(values_only=True):
            writer.writerow(["" if value is None else repr(value) if isinstance(value, float) else value for value in row])
    script = Path(__file__).resolve().parents[1] / "scripts" / "real_mixedlm_pipeline.R"
    output = tmp_path / "r"
    subprocess.run([rscript, str(script), str(dump), str(output)], check=True, capture_output=True, timeout=600)
    derived = pl.read_csv(output / "derived_rows.csv")
    summary = pl.read_csv(output / "summary.csv").row(0, named=True)
    snapshot = next(path for path in (root / "snapshots").iterdir() if path.name.startswith("DS-REAL-MENDELEY"))
    frame = pl.read_parquet(snapshot / "cmj_occasions.parquet")
    rows = frame.select(["subject_id", "occasion", "cmj_height_cm"]).drop_nulls().sort(["subject_id", "occasion"])
    assert derived.select(["subject_id", "occasion"]).rows() == rows.select(["subject_id", "occasion"]).rows()
    assert np.max(np.abs(derived["cmj_height_cm"].to_numpy() - rows["cmj_height_cm"].to_numpy())) < 1e-9
    result = realanalysis._fit_trend(frame, "cmj_height_cm", sorted(set(rows["subject_id"])), 1, 4)
    slope = result["coefficients"]["occasion_slope"]
    assert summary["converged"] and not summary["singular"]
    assert result["log_likelihood"] == pytest.approx(summary["logLik"], abs=1e-3)
    assert slope["estimate"] == pytest.approx(summary["slope"], abs=1e-4)
    assert slope["std_error"] == pytest.approx(summary["se_slope"], rel=5e-3)
    reference = pl.read_csv(output / "fitted_residuals.csv")
    current = {(item["subject_id"], item["occasion"]): item["residual"] for item in result["diagnostics"]["conditional_residuals"]}
    assert max(abs(current[(a, b)] - c) for a, b, c in reference.select(["subject_id", "occasion", "conditional_residual"]).iter_rows()) < 1e-4
    qq = pl.read_csv(output / "qq.csv")
    assert [round(point["theoretical"], 12) for point in result["diagnostics"]["residual_qq"]] == [round(value, 12) for value in qq["theoretical"]]
    assert max(abs(point["observed"] - value) for point, value in zip(result["diagnostics"]["residual_qq"], qq["observed"])) < 1e-4
    # Profile likelihood is wider than the reported Wald interval: the small-sample limitation is real.
    assert summary["slope_profile_high"] - summary["slope_profile_low"] > slope["ci_high"] - slope["ci_low"]


def test_performance_direct_service_preserves_records_and_science(tmp_path, monkeypatch):
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(tmp_path / "private"))
    service = DynamisAppService()
    overview = service.performance_page_data("today")
    assert overview["today"]["pulse"]["readiness"] == pytest.approx(7.091, abs=0.001)
    assert overview["today"]["data_quality"]["valid_trials"] == 883
    assert len(overview["athletes"]) == 28

    athlete = service.performance_athlete("ATH-003")
    assert len(athlete["weeks"]) == 16
    assert athlete["availability"]["status"] == "ROSTER_ONLY"
    assert athlete["force_trial_id"] == "CMJ-003-16-1"

    plan = service.performance_page_data("plan")["plan"]
    next_week = plan["current_week"] + 1
    next_microcycle = next(row for row in plan["microcycles"] if row["week"] == next_week)
    updated = service.performance_update_plan(
        {
            "week": next_week,
            "focus": "Native editor persistence check",
            "testing_window": next_microcycle.get("testing_window", ""),
            "sessions": next_microcycle["sessions"],
        }
    )
    assert updated["microcycles"][1]["focus"] == "Native editor persistence check"
    assert service.performance_log_session(
        {
            "date": "2026-11-07",
            "session_type": "Field",
            "duration_min": 60,
            "session_rpe": 5,
            "attendance": 27,
        }
    )["srpe_load_au"] == 300

    assessment = service.performance_run_reliability()
    assert assessment["status"] == "COMPUTED"
    assert assessment["provenance"]["snapshot_id"] == "DS-SYNTH-001"
    report = service.performance_create_report({"audience": "coach", "role": "Test coach"})
    frozen = service.performance_freeze_report(report["id"])
    assert frozen["status"] == "FROZEN"
    exported = service.performance_export_report(report["id"], tmp_path / "coach-report.html")
    assert "DS-SYNTH-001" in exported.read_text(encoding="utf-8")

    match = service.performance_page_data("match")
    assert match["movement"]["scope"] == "SEGMENT_ONLY"
    frame = service.performance_match_frame(900, "PLAYER-14")
    assert len(frame["tracking"]) >= 20
    assert len(frame["pose"]) > 0
    assert len(service.performance_tracking("PLAYER-14")["rows"]) == 1800
    assert len(service.performance_page_data("research")["metrics"]) >= 1
    with pytest.raises(ValueError, match="Unknown Performance OS workspace"):
        service.performance_page_data("unknown")


def test_performance_domain_imports_without_http_or_webengine():
    service_root = Path(__file__).resolve().parents[1]
    process = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from dynamis_science import performance; "
            "assert 'fastapi' not in sys.modules; "
            "assert 'uvicorn' not in sys.modules; "
            "assert not any(name.startswith('PySide6') for name in sys.modules)",
        ],
        cwd=service_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr


