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

from dynamis_science.figures import export_figure, run_figure
from dynamis_science.service import DynamisAppService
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


def test_entry_point_checks_backs_up_and_reopens_its_private_store(tmp_path):
    root, answer = tmp_path / "private", tmp_path / "answer.json"
    process = subprocess.run(
        [sys.executable, "scripts/desktop_entry.py", "--database-smoke", str(root), str(answer)],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "PYTHONPATH": "."},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert process.returncode == 0, process.stderr or answer.read_text("utf-8")
    result = json.loads(answer.read_text("utf-8"))
    assert result["restore"]["restored"]["logical_sha256"] == result["verification"]["logical_sha256"]
    with sqlite3.connect(root / "research" / "research.db") as database:
        assert database.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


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


def _restore_pre_res619_citations(study_id: str) -> list[str]:
    """Recreate, in an isolated copy only, a draft that still cites method 1.0.0 evidence.

    The operational store was reconciled (RES-619), so this pre-reconciliation state is
    written directly; normal citation of superseded evidence is refused by design.
    """
    legacy = [item["id"] for item in researchstore.study_detail(study_id)["evidence"] if item["method_status"]["state"] == "SUPERSEDED"]
    with researchstore._tx() as connection:
        report = researchstore._ensure_report_row(connection, researchstore.get_entity(study_id))
        report["evidence_ids"] = sorted(set(report.get("evidence_ids", [])) | set(legacy))
        report["version"] = int(report["version"]) + 1
        report["status"] = "DRAFT"
        connection.execute("UPDATE reports SET version = ?, status = 'DRAFT', document = ? WHERE entity_id = ?", (report["version"], researchstore._canonical(report), study_id))
    return legacy


def test_real_mendeley_movesmart_runs_evidence_waveforms_and_exports(tmp_path, monkeypatch):
    root = _isolated_real_root(tmp_path)
    monkeypatch.setenv("DYNAMISSCIENCE_DATA_ROOT", str(root))
    service = DynamisAppService()
    service.ensure_initialized()
    mendeley_dataset = service.get_dataset_detail("DS-REAL-MENDELEY-2C44490E08AD")
    assert mendeley_dataset["source"]["license"]["id"]

    mendeley = service.execute_analysis_run(
        realstore.STUDY_MENDELEY,
        {
            "method_id": "METH-REAL-TREND",
            "outcome_metric_id": "MET-REAL-CMJ-HEIGHT",
            "parameters": {"reference_occasion": 1, "contrast_occasion": 4},
        },
    )
    assert mendeley["status"] == "COMPLETED"
    assert mendeley["method_id"] == "METH-REAL-TREND"
    assert mendeley["result_digest"]
    background_mendeley = service.execute_analysis_isolated(
        realstore.STUDY_MENDELEY,
        {
            "method_id": "METH-REAL-TREND",
            "outcome_metric_id": "MET-REAL-CMJ-HEIGHT",
            "parameters": {"reference_occasion": 1, "contrast_occasion": 4},
        },
    )
    assert background_mendeley["result_digest"] == mendeley["result_digest"]
    assert background_mendeley["result"] == mendeley["result"]
    promoted = service.promote_run_to_evidence(mendeley["id"])
    assert promoted["evidence_artifact"]["analysis_run_id"] == mendeley["id"]
    evidence_id = promoted["evidence_artifact"]["id"]
    service.cite_report_artifact(realstore.STUDY_MENDELEY, evidence_id)
    assert evidence_id in service.get_report(realstore.STUDY_MENDELEY)["evidence_ids"]
    service.uncite_report_artifact(realstore.STUDY_MENDELEY, evidence_id)
    assert evidence_id not in service.get_report(realstore.STUDY_MENDELEY)["evidence_ids"]
    with pytest.raises(researchstore.ResearchNotFound):
        service.cite_report_artifact(realstore.STUDY_MENDELEY, "EVID-REAL-MISSING")
    graph = service.get_lineage_graph(promoted["evidence_artifact"]["id"])
    assert any(node["id"] == mendeley["snapshot_id"] for node in graph["nodes"])
    figure = run_figure(mendeley)
    assert len(figure.axes) == 2
    qq = mendeley["diagnostics"]["residual_qq"]
    assert list(figure.axes[1].collections[0].get_offsets()[:, 0]) == [point["theoretical"] for point in qq]
    assert mendeley["diagnostics"]["residual_qq_type"] == "CONDITIONAL_PEARSON"
    assert figure.axes[1].get_title().startswith("Conditional residual Q–Q")
    assert figure.axes[0].get_title() == "Model-implied slope · 95% Wald CI"
    assert figure.axes[1].get_ylabel() == "(y − Xβ̂ − Zb̂) / σ̂"
    assert len(figure.axes[1].lines) == 1  # N(0, 1) identity reference
    # Conditional Pearson residuals are on the sigma scale; marginal/sigma was ~5x wider.
    assert 0.5 < mendeley["diagnostics"]["conditional_residual_summary"]["sd_over_sigma"] < 1.0
    legacy = {**mendeley, "diagnostics": {key: value for key, value in mendeley["diagnostics"].items() if key != "residual_qq_type"}}
    assert "not recorded" in run_figure(legacy).axes[1].get_title()
    assert "result_digest" in figure._dynamis_metadata["DynamisScience provenance"]
    for extension in ("png", "pdf", "svg"):
        output = export_figure(figure, tmp_path / f"result.{extension}")
        assert output.is_file() and output.stat().st_size > 0
    assert b"result_digest" in (tmp_path / "result.svg").read_bytes()

    movesmart = service.execute_analysis_run(
        realstore.STUDY_MOVESMART,
        {
            "method_id": "METH-REAL-RELIABILITY",
            "outcome_metric_id": "MET-REAL-FZ-PEAK",
            "parameters": {"activity": "Walking", "max_trials": 8},
        },
    )
    assert movesmart["status"] == "COMPLETED"
    assert movesmart["result_digest"]
    isolated_movesmart = service.execute_analysis_isolated(
        realstore.STUDY_MOVESMART,
        {
            "method_id": "METH-REAL-RELIABILITY",
            "outcome_metric_id": "MET-REAL-FZ-PEAK",
            "parameters": {"activity": "Walking", "max_trials": 8},
        },
    )
    assert isolated_movesmart["result_digest"] == movesmart["result_digest"]
    assert isolated_movesmart["result"] == movesmart["result"]

    rscript = os.environ.get("DYNAMISSCIENCE_RSCRIPT", "")
    if not (rscript and Path(rscript).is_file()) and shutil.which("Rscript") is None:
        pytest.skip("Independent R/lme4 MixedLM qualification is unavailable")
    raw_source = Path(r"D:\datasets\DynamisScience\extracted\zenodo-17376717\Dataset")
    if not raw_source.is_dir():
        pytest.skip("Verified MoveSmart raw signal copies are unavailable")
    raw_target = root / "extracted" / "zenodo-17376717" / "Dataset"
    signal_rows = realstore.read_table(movesmart["snapshot_id"], "signal_trials")
    prefixes = {"Walking": "walk", "Running": "run", "Heel drop": "heel", "Step drop": "drop"}
    for activity, prefix in prefixes.items():
        row = (
            signal_rows.filter(pl.col("activity") == activity)
            .sort(["subject_id", "trial_number"])
            .row(0, named=True)
        )
        files = sorted(
            raw_source.glob(
                f"{row['participant_folder']}/{prefix}{int(row['trial_number']):04d}_f_*.csv"
            )
        )
        if not files:
            pytest.skip(f"MoveSmart raw force files for {activity} are unavailable")
        destination = raw_target / row["participant_folder"]
        destination.mkdir(parents=True, exist_ok=True)
        for source_file in files:
            shutil.copy2(source_file, destination / source_file.name)

    signal_qa = service.execute_analysis_run(
        realstore.STUDY_MOVESMART,
        {
            "method_id": "METH-REAL-SIGNAL-QA",
            "outcome_metric_id": "MET-REAL-FZ-PEAK",
            "parameters": {},
        },
    )
    assert signal_qa["status"] == "COMPLETED"
    isolated_signal_qa = service.execute_analysis_isolated(
        realstore.STUDY_MOVESMART,
        {
            "method_id": "METH-REAL-SIGNAL-QA",
            "outcome_metric_id": "MET-REAL-FZ-PEAK",
            "parameters": {},
        },
    )
    assert isolated_signal_qa["result_digest"] == signal_qa["result_digest"]
    qualifications = {
        item["id"]: item for item in qualification_real.run()
    }
    for qualification_id in (
        "QUAL-REAL-MIXEDLM",
        "QUAL-REAL-RELIABILITY",
        "QUAL-REAL-SIGNAL",
    ):
        qualification = qualifications[qualification_id]
        assert qualification["status"] == "QUALIFIED", qualification
        comparisons = qualification.get("comparisons", {})
        checks = comparisons.values() if isinstance(comparisons, dict) else comparisons
        assert all(
            comparison["pass"]
            for comparison in checks
        )
    # A pre-RES-619 ledger record (no implementation version, spec 1.0.0) stays readable but superseded.
    from dynamis_science import realanalysis

    ledger = realanalysis.artifact_dir() / "real_runs.json"
    records = json.loads(ledger.read_text(encoding="utf-8"))
    current_reliability = max((record for record in records if record["method_id"] == "METH-REAL-RELIABILITY"), key=lambda record: record["created_at"])
    assert current_reliability["method_version"] == "1.1.0"
    limitations = current_reliability["result"]["limitations"]
    assert "Participants with fewer than two trials are excluded: MS-06." in limitations
    assert any("force plates differs between selected trials for MS-03, MS-04, MS-07" in item for item in limitations)
    assert any("not between-day reliability" in item for item in limitations)
    legacy = {key: value for key, value in current_reliability.items() if key != "method_version"}
    legacy.update({"id": "RUN-REAL-9001", "created_at": "2026-11-06T14:48:32+00:00", "result": {**legacy["result"], "icc_3_1": 0.9511167659496643}})
    legacy["execution"] = {**legacy["execution"], "analysis_spec": {**legacy["execution"]["analysis_spec"], "method_version": "1.0.0"}}
    ledger.write_text(json.dumps(records + [legacy], indent=2, sort_keys=True), encoding="utf-8")
    listed = realanalysis.get_run("RUN-REAL-9001")
    assert listed["result"]["icc_3_1"] == 0.9511167659496643  # original value preserved
    assert listed["method_status"] == {**researchstore.SUPERSEDED_METHOD_VERSIONS[("METH-REAL-RELIABILITY", "1.0.0")], "state": "SUPERSEDED", "computed_with": "1.0.0", "current_version": "1.1.0"}
    with pytest.raises(researchstore.ResearchValidation, match="cannot be used to promote new evidence"):
        service.promote_run_to_evidence("RUN-REAL-9001")
    legacy_figure = run_figure(listed)
    assert legacy_figure._suptitle.get_text().startswith("SUPERSEDED · METH-REAL-RELIABILITY 1.0.0")
    assert json.loads(legacy_figure._dynamis_metadata["DynamisScience provenance"])["method_status"]["state"] == "SUPERSEDED"
    current_figure = run_figure(realanalysis.get_run(current_reliability["id"]))
    assert current_figure._suptitle is None
    assert current_figure.axes[0].get_title() == "ICC(3,1) · Walking · within-session"
    assert current_figure.axes[0].texts[0].get_text() == f"{current_reliability['result']['icc_3_1']:.3f} (95% CI {current_reliability['result']['icc_3_1_ci_low']:.3f} to {current_reliability['result']['icc_3_1_ci_high']:.3f})"
    assert all(line.get_linestyle() == "None" for line in current_figure.axes[1].lines)
    current_provenance = json.loads(current_figure._dynamis_metadata["DynamisScience provenance"])
    assert current_provenance["source_license"] == "CC0-1.0" and current_provenance["source_doi"] == "10.5281/zenodo.17376717"
    # The newest reliability run is now legacy; qualification must still bind to the current one.
    requalified = {item["id"]: item for item in qualification_real.run()}
    assert requalified["QUAL-REAL-RELIABILITY"]["dynamis_run"] == current_reliability["id"]
    assert requalified["QUAL-REAL-RELIABILITY"]["status"] == "QUALIFIED"
    assert list((realanalysis.artifact_dir().parent / "qualification" / "history").glob("real_qualification-*.json"))
    # Typical error from change SD / sqrt(2) only between same-session trials, never across occasions.
    from dynamis_science import researchanalysis

    def metric_for(snapshot_id, column):
        return next(item for item in researchstore.dataset_metrics(snapshot_id) if item["column"] == column)

    mendeley_id = mendeley["snapshot_id"]
    across = researchanalysis._individual_change(mendeley_id, metric_for(mendeley_id, "cmj_height_cm"), sorted({row["subject_id"] for row in realstore.read_table(mendeley_id, "cmj_occasions").iter_rows(named=True)}), {}, 1, 4)
    assert across["typical_error"] is None and all(item["exceeds_typical_error"] is None for item in across["athletes"])
    assert across["typical_error_note"].startswith("Not estimable")
    movesmart_id = movesmart["snapshot_id"]
    walking_ids = sorted({row["subject_id"] for row in service.list_signal_trials(movesmart_id, activity="Walking")})
    within = researchanalysis._individual_change(movesmart_id, metric_for(movesmart_id, "fz_peak_n"), walking_ids, {"activity": "Walking"}, 1, 2)
    assert within["axis"] == "trial_number" and within["typical_error"] == pytest.approx(within["change_sd"] / 2**0.5)
    # Repeated trials are averaged within athlete: the interval's n is athletes, never trials.
    activity_summary = realanalysis.explore(realstore.STUDY_MOVESMART, "MET-REAL-FZ-PEAK", None)["summary"]
    walking = next(item for item in activity_summary if item["activity"] == "Walking")
    assert walking["n"] == walking["n_athletes"] == 10 and walking["n_trials"] == 82
    athlete_means = realanalysis.subject_means(
        [(row["subject_id"], row["fz_peak_n"]) for row in service.list_signal_trials(movesmart["snapshot_id"], activity="Walking")]
    )
    assert walking["mean"] == pytest.approx(float(athlete_means.mean()), rel=1e-12)
    assert walking["ci_high"] - walking["mean"] == pytest.approx(realanalysis.mean_ci_half_width(float(athlete_means.std(ddof=1)), 10), rel=1e-12)
    trial = service.list_signal_trials(movesmart["snapshot_id"], activity="Walking")[0]
    waveform = service.get_signal_waveform(movesmart["snapshot_id"], trial["trial_id"])
    assert waveform["source_rows"] > waveform["sample_count"]
    assert waveform["sample_count"] <= 3 * 2500
    assert waveform["series"][0]["value_column"] == "fz_n"

    study_id = next(
        study["id"]
        for study in service.list_all_studies()
        if study["id"].startswith("STUDY-U-")
        and study.get("dataset_snapshot_id") == mendeley["snapshot_id"]
    )
    authored_study = service.get_study_detail(study_id)
    plan = authored_study["plan"]
    authored_run = service.execute_analysis_run(
        study_id,
        {
            "method_id": plan["method_id"],
            "outcome_metric_id": plan["outcome_metric_id"],
            "parameters": plan.get("parameters", {}),
        },
    )
    assert authored_run["plan_alignment"] == "PLANNED"
    authored_evidence = service.promote_run_to_evidence(authored_run["id"])
    assert authored_evidence["evidence_artifact"]["analysis_run_id"] == authored_run["id"]
    service.cite_report_artifact(study_id, authored_evidence["evidence_artifact"]["id"])
    assert authored_run["method_version"] == "1.2.0"
    assert authored_run["method_status"]["state"] == "CURRENT"
    authored_figure = run_figure(authored_run)
    assert authored_figure.axes[0].get_title() == "Observed means by occasion"
    assert authored_figure.axes[0].get_legend().get_texts()[1].get_text() == "95% CI of the mean (between-athlete)"
    assert list(authored_figure.axes[0].get_xticks()) == [1, 2, 3, 4]
    # The isolated copy of the operational store holds pre-RES-619 evidence (method 1.0.0).
    assert _restore_pre_res619_citations(study_id), "expected historical 1.0.0 evidence in the isolated copy"
    legacy = [item for item in service.get_report(study_id)["evidence"] if item["method_status"]["state"] == "SUPERSEDED"]
    assert legacy
    legacy_html = service.render_report_html(study_id)
    assert "Superseded evidence." in legacy_html and legacy[0]["id"] in legacy_html
    with pytest.raises(researchstore.ResearchValidation, match=r"superseded by 1\.2\.0"):
        service.freeze_report(study_id)
    with pytest.raises(researchstore.ResearchValidation, match="cannot be used to add a new report citation"):
        service.cite_report_artifact(study_id, legacy[0]["id"])
    historical_versions = service.report_versions(study_id)
    for item in legacy:
        service.uncite_report_artifact(study_id, item["id"])
    frozen = service.freeze_report(study_id)
    assert "Superseded evidence." not in service.render_report_html(study_id, frozen["version"])
    # Earlier frozen versions stay exportable and are flagged, never rewritten.
    for version in historical_versions:
        historical = service.render_report_html(study_id, version["version"])
        assert ("Superseded evidence." in historical) == any(item["id"] in historical for item in legacy)
    report_path = service.export_report_html(
        study_id, tmp_path / "frozen-report.html", frozen["version"]
    )
    report = report_path.read_text(encoding="utf-8")
    assert "frozen_content" not in report
    assert authored_run["id"] in report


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
            "assert not any(name.startswith('PySide6.QtWebEngine') for name in sys.modules)",
        ],
        cwd=service_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr


