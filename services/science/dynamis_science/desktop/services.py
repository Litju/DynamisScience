"""In-process application facade shared by native workspaces and tests."""

from __future__ import annotations

import json
import math
import os
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl
import pyarrow.parquet as pq

from .. import admission, dataworkspace, importer, longitudinal, realanalysis, realstore, researchanalysis, researchstore, squad
from ..data_root import DataRootConfigurationError, data_root, ensure_layout, paths
from ..generate import ARTIFACT_DIR, PARQUET_DIR, SNAPSHOT_ID


class DynamisAppService:
    def experiment_series(self, workspace_id: str) -> dict:
        from .. import experiment_series
        self.ensure_initialized()
        return {'roster': experiment_series.roster(workspace_id), 'history': experiment_series.history(workspace_id)}

    def capture_experiment_series(self, workspace_id: str, bindings: dict, revision: str) -> dict:
        from .. import experiment_series
        self.ensure_initialized()
        return experiment_series.capture(workspace_id, bindings, revision)

    def create_workspace(self, title: str) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.create_workspace(title)

    def export_workspace_report(self, workspace_id: str, run_id: str | list[str], target_path: str) -> Path:
        """Freeze and export one report; several runs (cohort and individual) become separate labeled sections."""
        self.ensure_initialized()
        run_ids = [run_id] if isinstance(run_id, str) else list(run_id)
        with researchstore._tx():
            entity = researchstore.get_entity(workspace_id)
            runs = [researchstore.get_run(identity) for identity in run_ids]
            if not entity or not entity.get("workspace") or not runs or any(not run or run.get("study_id") != workspace_id for run in runs):
                raise researchstore.ResearchValidation("Select a saved workspace analysis to export")
            for run in runs:
                if run.get("data_revision_id") != entity.get("active_data_revision_id"):
                    raise researchstore.ResearchConflict("This result belongs to an earlier data revision; select that revision in History")
                researchstore.ensure_current(run, "export evidence")
                if run.get("plan_alignment") != "PLANNED":
                    raise researchstore.ResearchValidation("Exploratory results cannot be automatically promoted to report evidence")
            binding = {"cohort_id": entity.get("cohort_id"), "analysis_plan_id": entity.get("analysis_plan_id")}
            researchstore.update_entity(workspace_id, {"cohort_id": runs[0]["cohort_id"], "analysis_plan_id": runs[0]["plan_id"]})
            researchstore.update_report(workspace_id, {})
            report = researchstore.get_report_document(workspace_id)
            for artifact in [*report.get("evidence_ids", []), *report.get("figure_ids", [])]:
                researchstore.uncite_artifact(workspace_id, artifact)
            for run in runs:
                promoted = researchanalysis.promote(run["id"])
                section = researchstore.report_section_label(run)
                researchstore.cite_artifact(workspace_id, promoted["evidence_artifact"]["id"], section)
                if promoted.get("figure_artifact"):
                    researchstore.cite_artifact(workspace_id, promoted["figure_artifact"]["id"], section)
            frozen = researchstore.freeze_report(workspace_id)
            if (runs[0].get("scope") or {}).get("kind") == "INDIVIDUAL":
                # An individual report does not replace the workspace's cohort selection.
                researchstore.update_entity(workspace_id, binding)
        return self.export_report_html(workspace_id, target_path, frozen["version"])

    def attach_workspace_data(self, workspace_id: str, snapshot_id: str, **options) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.attach_workspace_data(workspace_id, snapshot_id, **options)

    @staticmethod
    def _analysis_scope(workspace_id: str, scope: dict[str, Any] | None) -> dict[str, Any]:
        if not scope or scope.get("kind", "COHORT") == "COHORT":
            return {"kind": "COHORT"}
        investigation = longitudinal.get_individual_investigation(scope.get("investigation_id") or "")
        if investigation["study_id"] != workspace_id:
            raise researchstore.ResearchValidation("The investigation belongs to another workspace")
        subject_id = investigation["scope"]["subject_id"]
        if scope.get('investigation_version') not in (None, investigation['version']):
            raise researchstore.ResearchConflict('The investigation changed; refresh before running analysis')
        if scope.get("subject_id") not in (None, subject_id):
            raise researchstore.ResearchConflict("The selected participant changed; select the investigation again")
        return {"kind": "INDIVIDUAL", "subject_id": subject_id, "investigation_id": investigation["id"],
                "investigation_version": investigation["version"]}

    # RES-647 longitudinal research: thin delegation keeps the native UI and tests on one contract.
    def participant_catalogue(self, workspace_id: str, query: str = "") -> dict[str, Any]:
        self.ensure_initialized()
        return longitudinal.participant_catalogue(workspace_id, query)

    def individual_investigations(self, workspace_id: str, subject_id: str | None = None) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return longitudinal.individual_investigations(workspace_id, subject_id)

    def create_individual_investigation(self, workspace_id: str, subject_id: str, title: str, question: str = "") -> dict[str, Any]:
        self.ensure_initialized()
        return longitudinal.create_individual_investigation(workspace_id, subject_id, title, question)

    def select_research_scope(self, workspace_id: str, kind: str, investigation_id: str | None = None) -> dict[str, Any]:
        self.ensure_initialized()
        return longitudinal.select_research_scope(workspace_id, kind, investigation_id)

    def individual_research(self, investigation_id: str) -> dict[str, Any]:
        """Everything the Individual Research screen shows, read against the active revision."""
        self.ensure_initialized()
        investigation = longitudinal.get_individual_investigation(investigation_id)
        entity, snapshot_id, metric = longitudinal._context(investigation["study_id"])
        axis, points = longitudinal.individual_points(snapshot_id, metric, investigation["scope"]["subject_id"])
        revision = researchstore.get_data_revision(entity.get("active_data_revision_id") or "") or {}
        from .. import experiments
        from .. import measurement_trust as trust
        from ..method_catalogue import eligibility, method_spec
        history = []
        scope = {'kind':'INDIVIDUAL', 'subject_id':investigation['scope']['subject_id'],
                 'investigation_id':investigation_id, 'investigation_version':investigation['version']}
        for p in investigation.get('experiment_protocols', []):
            params = {'protocol_version':p['version']}
            context = experiments.analysis_context(entity, scope, params)
            item = experiments.timeline(investigation_id, p['version'], investigation=investigation)
            item['eligibility'] = eligibility(method_spec('METH-EXPERIMENT-DESC'), metric, [],
                [scope['subject_id']], scope, p['design'], params, experiment=context)
            item['onset_eligibility'] = eligibility(method_spec('METH-ONSET-EXACT'), metric, [],
                [scope['subject_id']], scope, p['design'], params, experiment=context)
            history.append(item)
        revisions = researchstore.data_revisions(investigation["study_id"])
        methods = longitudinal.individual_eligibility(investigation_id)
        height = next((item for item in researchstore.dataset_metrics(snapshot_id) if item["id"] == trust.METRIC), None)
        trust_options = trust.options(revisions) if height and revision.get("snapshot", {}).get("admitted_source") else []
        if height and metric["id"] != trust.METRIC:
            trust_method = eligibility(method_spec(trust.METHOD), height, [], [scope["subject_id"]], scope,
                                       entity["design"], admitted_workspace=bool(trust_options))
            methods = [trust_method if item["method_id"] == trust.METHOD else item for item in methods]
        return {"experiment": experiments.timeline(investigation_id),
                "experiment_history": history,
                "data_revisions": revisions, "measurement_trust_sessions": trust_options,
                "investigation": investigation, "data_revision_id": entity.get("active_data_revision_id"),
                "data_revision_number": revision.get("number"),
                "snapshot_id": snapshot_id, "metric": metric, "axis": axis, "points": points,
                "runs": longitudinal.investigation_runs(investigation_id),
                "periods": longitudinal.protocol_observations(investigation_id),
                "scenarios": longitudinal.current_scenarios(investigation),
                "eligibility": methods,
                "versions": researchstore.investigation_versions(investigation_id)}

    def locate_measurement_trace(self, run_id: str, revision_id: str, session_id: str, trial_id: str) -> str | None:
        from ..measurement_trust import locate_trace

        run = researchstore.get_run(run_id)
        if not run:
            raise researchstore.ResearchNotFound("The saved assessment is unavailable.")
        return locate_trace(run, revision_id, session_id, trial_id)

    def save_protocol(self, investigation_id: str, protocol: dict[str, Any], base_version: int | None) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import experiments
        if protocol.get('prospective') or protocol.get('design') == 'RANDOMIZED_ONSET':
            return experiments.save_protocol(investigation_id, protocol, base_version)
        if longitudinal.get_individual_investigation(investigation_id).get('experiment_protocols'):
            raise researchstore.ResearchValidation('Use a prospective protocol amendment for this experiment')
        return longitudinal.save_protocol(investigation_id, protocol, base_version)

    def record_experimental_visit(self, investigation_id: str, visit: dict, base_version: int) -> dict:
        self.ensure_initialized()
        from .. import experiments
        return experiments.record_visit(investigation_id, visit, base_version)

    def save_scenario(self, investigation_id: str, scenario: dict[str, Any], base_version: int | None) -> dict[str, Any]:
        self.ensure_initialized()
        return longitudinal.save_scenario(investigation_id, scenario, base_version)

    def squad_board(self, workspace_id: str, group_by: str = "category", metric_id: str | None = None) -> dict[str, Any]:
        self.ensure_initialized()
        return squad.squad_board(workspace_id, group_by, metric_id)

    def workspace_events(self, workspace_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        return squad.events(workspace_id)

    def save_flag_rules(self, workspace_id: str, rules: list[dict[str, Any]]) -> dict[str, Any]:
        self.ensure_initialized()
        return squad.save_rules(workspace_id, rules)

    def simulate(self, workspace_id: str, scenario: dict[str, Any], subject_ids: list[str] | None = None) -> dict[str, Any]:
        self.ensure_initialized()
        return squad.simulate(workspace_id, scenario, subject_ids)

    def save_simulation(self, workspace_id: str, scenario: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        return squad.save_simulation(workspace_id, scenario)

    def compare_with_cohort(self, workspace_id: str, subject_id: str, metric_id: str | None = None) -> dict[str, Any]:
        self.ensure_initialized()
        return longitudinal.compare_with_cohort(workspace_id, subject_id, metric_id)

    """Direct Python access to the existing scientific and persistence modules."""

    def __init__(self, root: str | os.PathLike[str] | None = None) -> None:
        configured = data_root(root)
        active = data_root()
        if configured != active:
            raise DataRootConfigurationError(
                "The service root must match DYNAMISSCIENCE_DATA_ROOT"
            )
        self.root = configured
        self._initialized = False
        self.synthetic_available = False

    def ensure_initialized(self) -> dict[str, Any]:
        ensure_layout(self.root)
        if not self._initialized:
            required = (
                ARTIFACT_DIR / "dataset_snapshot.json",
                ARTIFACT_DIR / "investigations.json",
                PARQUET_DIR / "cmj_trials.parquet",
            )
            self.synthetic_available = all(path.is_file() for path in required)
            researchstore.list_projects()  # initializes the versioned SQLite schema
            database = self.root / "research" / "research.db"
            connection = sqlite3.connect(
                f"{database.as_uri()}?mode=ro", uri=True, timeout=5
            )
            try:
                connection.execute("PRAGMA foreign_keys=ON")
                integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
                foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
                journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
            finally:
                connection.close()
            if integrity != "ok" or foreign_keys or journal_mode.lower() != "wal":
                raise DataRootConfigurationError(
                    "Research database failed startup integrity checks "
                    f"(integrity={integrity}, foreign_key_violations={len(foreign_keys)}, "
                    f"journal_mode={journal_mode}). Use the Tools backup and restore workflow."
                )
            self._initialized = True
        return self.verify_environment()

    def verify_environment(self) -> dict[str, Any]:
        root = data_root(self.root)
        return {
            "data_root": str(root),
            "exists": root.is_dir(),
            "writable": os.access(root, os.W_OK),
            "database": str(root / "research" / "research.db"),
            "real_snapshot_count": len(realstore.list_snapshots()),
        }

    def list_projects(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.list_projects(include_archived=True)

    def get_project(self, project_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        project = researchstore.get_project(project_id)
        if project is None:
            raise researchstore.ResearchNotFound(f"Project {project_id} not found")
        return project

    def create_project(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.create_project(
            payload["title"],
            payload.get("description", ""),
            payload.get("objectives", []),
            payload.get("dataset_snapshot_ids", []),
        )

    def update_project(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        patch = {key: value for key, value in payload.items() if key != "base_version"}
        return researchstore.update_project(project_id, patch, payload.get("base_version"))

    def archive_project(self, project_id: str, archived: bool = True) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.set_project_archived(project_id, archived)

    def project_history(self, project_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.project_history(project_id)

    def create_study(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.create_study(project_id, payload)

    def create_monitoring_program(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.create_monitoring_program(project_id, payload)

    def update_study(
        self, study_id: str, payload: dict[str, Any], base_version: int | None = None
    ) -> dict[str, Any]:
        self.ensure_initialized()
        entity = researchstore.get_entity(study_id)
        if entity is None:
            raise researchstore.ResearchNotFound(f"Research object {study_id} not found")
        if entity.get("kind") == "MONITORING":
            return self.update_monitoring_program(study_id, payload, base_version)
        patch = {key: value for key, value in payload.items() if key != "base_version"}
        question = dict(patch.get("question", {}))
        if "research_question" in patch:
            question["statement"] = patch["research_question"]
        for key in ("estimand", "population"):
            if key in patch:
                question[key] = patch[key]
        if question:
            patch["question"] = question
        if isinstance(patch.get("hypotheses"), list) and patch["hypotheses"]:
            patch["hypotheses"] = researchstore._normalise_hypotheses(
                patch["hypotheses"], entity["question"]["id"],
                patch.get("research_question", entity.get("research_question", "")),
            )
        return researchstore.update_entity(study_id, patch, base_version)

    def update_monitoring_program(
        self, program_id: str, payload: dict[str, Any], base_version: int | None = None
    ) -> dict[str, Any]:
        self.ensure_initialized()
        entity = researchstore.get_entity(program_id)
        if entity is None or entity.get("kind") != "MONITORING":
            raise researchstore.ResearchNotFound(f"Monitoring program {program_id} not found")
        schedule = dict(entity.get("schedule", {}))
        start_week = int(payload.get("start_week", schedule.get("start_week", 1)))
        weeks = int(payload.get("weeks", schedule.get("weeks", 1)))
        if start_week < 1 or weeks < 1 or weeks > 104:
            raise researchstore.ResearchValidation("start_week must be ≥ 1 and weeks between 1 and 104")
        points = [
            {"index": index + 1, "week": start_week + index, "label": f"Week {start_week + index}", "planned": True}
            for index in range(weeks)
        ]
        schedule.update(start_week=start_week, weeks=weeks, points=points, future_measurements=points)
        patch = {
            key: payload[key]
            for key in ("title", "short_title", "research_question", "population", "eligibility", "exclusions")
            if key in payload
        }
        question = dict(entity.get("question", {}))
        if "research_question" in payload:
            question["statement"] = str(payload["research_question"]).strip()
            question["time_horizon"] = f"{weeks} planned weekly measurements starting at week {start_week}."
        if "population" in payload:
            question["population"] = payload["population"]
        patch.update(question=question, schedule=schedule)
        return researchstore.update_entity(program_id, patch, base_version)

    def transition_study(self, study_id: str, state: str) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.transition_entity(study_id, state)

    def study_history(self, study_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.entity_history(study_id)

    def create_cohort(self, study_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        definition = {
            key: payload[key]
            for key in (
                "include_subject_ids", "exclude_subject_ids", "rules",
                "min_metric_observations", "activity", "snapshot_id",
            )
            if key in payload
        }
        return researchstore.create_cohort(
            study_id,
            payload["name"],
            definition,
            bool(payload.get("freeze", False)),
            payload.get("base_version"),
            payload.get("parent_id"),
        )

    def update_cohort(self, cohort_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        patch = {key: value for key, value in payload.items() if key != "base_version"}
        return researchstore.update_cohort(cohort_id, patch, payload.get("base_version"))

    def freeze_cohort(self, cohort_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.freeze_cohort(cohort_id)

    def fork_cohort(self, cohort_id: str, name: str | None = None) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.fork_cohort(cohort_id, name)

    def cohort_history(self, cohort_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.cohort_history(cohort_id)

    def list_cohorts(self, study_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.list_cohorts(study_id)

    def get_cohort(self, cohort_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        cohort = researchstore.get_cohort(cohort_id)
        if cohort is None:
            raise researchstore.ResearchNotFound(f"Cohort {cohort_id} not found")
        return cohort

    def create_plan(self, study_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.create_plan(study_id, payload)

    def update_plan(self, plan_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        patch = {key: value for key, value in payload.items() if key != "base_version"}
        return researchstore.update_plan(plan_id, patch, payload.get("base_version"))

    def freeze_plan(self, plan_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.freeze_plan(plan_id)

    def fork_plan(self, plan_id: str, name: str | None = None) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.fork_plan(plan_id, name)

    def plan_history(self, plan_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.plan_history(plan_id)

    def list_plans(self, study_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.list_plans(study_id)

    def get_plan(self, plan_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        plan = researchstore.get_plan(plan_id)
        if plan is None:
            raise researchstore.ResearchNotFound(f"Analysis plan {plan_id} not found")
        return plan

    def list_admission_sources(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return admission.list_sources()

    def get_admission_source(self, source_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        source = admission.get_source(source_id)
        if source is None:
            raise researchstore.ResearchNotFound(f"Source {source_id} not found")
        return source

    def register_admission_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        return admission.register_source(payload)

    def verify_source_rights(self, source_id: str, verifier: str = "desktop") -> dict[str, Any]:
        self.ensure_initialized()
        return admission.verify_rights(source_id, verifier)

    def ingest_local_source_file(
        self, source_id: str, file_path: str | os.PathLike[str]
    ) -> dict[str, Any]:
        self.ensure_initialized()
        return admission.ingest_source_file(source_id, file_path)

    def list_source_artifacts(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return admission.list_source_artifacts()

    def list_admission_instruments(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return admission.list_instruments()

    def register_admission_instrument(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        return admission.register_instrument(payload)

    def list_admission_protocols(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return admission.list_protocols()

    def register_admission_protocol(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        return admission.register_protocol(payload)

    def validate_source_artifact(
        self, artifact_id: str, family: str, metadata: dict[str, Any]
    ) -> dict[str, Any]:
        self.ensure_initialized()
        artifact = admission.get_source_artifact(artifact_id)
        if artifact is None:
            raise researchstore.ResearchNotFound(f"Source artifact {artifact_id} not found")
        if family == "CMJ_FORCE_PLATFORM":
            return admission.validate_cmj(artifact, metadata)
        if family == "SPRINT_TIMING":
            return admission.validate_sprint(artifact, metadata)
        raise researchstore.ResearchValidation(f"Unsupported measurement family: {family}")

    def admit_source_artifact(
        self, artifact_id: str, family: str, metadata: dict[str, Any]
    ) -> dict[str, Any]:
        self.ensure_initialized()
        return admission.admit_artifact(artifact_id, family, metadata)

    def list_admission_records(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return admission.list_admission_records()

    def get_admission_record(self, record_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        record = admission.get_admission_record(record_id)
        if record is None:
            raise researchstore.ResearchNotFound(f"Admission record {record_id} not found")
        return record

    def list_admission_quality(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return admission.list_quality()

    def get_admission_quality(self, quality_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        quality = admission.get_quality(quality_id)
        if quality is None:
            raise researchstore.ResearchNotFound(f"Quality assessment {quality_id} not found")
        return quality

    def list_all_studies(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        synthetic = (
            _read_json(ARTIFACT_DIR / "study.json", {}).get("study", {})
            if self.synthetic_available
            else {}
        )
        authored = []
        for entity in researchstore.list_entities(include_archived=True):
            authored.append(researchstore.study_detail(entity["id"])["study"])
        return [*([synthetic] if synthetic else []), *realstore.list_studies(), *authored]

    def get_study_detail(self, study_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        if study_id == "STUDY-001":
            if not self.synthetic_available:
                raise researchstore.ResearchNotFound("The synthetic regression fixture is unavailable")
            detail = _read_json(ARTIFACT_DIR / "study.json", {})
            if not detail:
                raise researchstore.ResearchNotFound(f"Study {study_id} not found")
            return {
                **detail,
                "snapshot": researchstore.get_snapshot(SNAPSHOT_ID),
                "runs": _read_json(ARTIFACT_DIR / "analysis_runs.json", []),
                "evidence": _read_json(ARTIFACT_DIR / "evidence.json", []),
                "figures": _read_json(ARTIFACT_DIR / "figures.json", []),
                "real_data": False,
            }
        if study_id in realstore.real_study_ids():
            detail = realstore.get_study(study_id)
            if detail is None:
                raise researchstore.ResearchNotFound(f"Study {study_id} not found")
            return detail
        detail = researchstore.study_detail(study_id)
        return detail

    def list_datasets(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return [
            item
            for item in researchstore.dataset_catalogue()
            if item.get("id") != SNAPSHOT_ID or self.synthetic_available
        ]

    def get_dataset_detail(self, snapshot_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        detail = realstore.snapshot_detail(snapshot_id)
        if detail is not None:
            snapshot = detail["snapshot"]
            return {**snapshot, **detail, "snapshot": snapshot}
        snapshot = researchstore.get_snapshot(snapshot_id)
        if snapshot is None:
            raise researchstore.ResearchNotFound(f"Snapshot {snapshot_id} is not admitted")
        if snapshot_id == SNAPSHOT_ID and not self.synthetic_available:
            raise researchstore.ResearchNotFound("The synthetic regression fixture is unavailable")
        tables = []
        for name in _table_names(snapshot):
            path = _table_path(snapshot_id, name, snapshot)
            parquet = pq.ParquetFile(path)
            tables.append(
                {
                    "name": name,
                    "file": path.name,
                    "rows": parquet.metadata.num_rows,
                    "columns": [
                        {"name": field.name, "dtype": str(field.type)}
                        for field in parquet.schema_arrow
                    ],
                }
            )
        return {**snapshot, "tables": tables}

    def read_table_page(
        self, snapshot_id: str, table_name: str, offset: int = 0, limit: int = 500
    ) -> dict[str, Any]:
        self.ensure_initialized()
        if offset < 0 or not 1 <= limit <= 500:
            raise ValueError("offset must be non-negative and limit must be between 1 and 500")
        snapshot = researchstore.get_snapshot(snapshot_id)
        if snapshot is None:
            raise researchstore.ResearchNotFound(f"Snapshot {snapshot_id} is not admitted")
        if snapshot_id == SNAPSHOT_ID and not self.synthetic_available:
            raise researchstore.ResearchNotFound("The synthetic regression fixture is unavailable")
        if table_name not in _table_names(snapshot):
            raise researchstore.ResearchNotFound(
                f"Table {table_name} is not in snapshot {snapshot_id}"
            )
        parquet = pq.ParquetFile(_table_path(snapshot_id, table_name, snapshot))
        total = parquet.metadata.num_rows
        rows: list[dict[str, Any]] = []
        group_start = 0
        for group_index in range(parquet.metadata.num_row_groups):
            group_rows = parquet.metadata.row_group(group_index).num_rows
            group_end = group_start + group_rows
            if group_end <= offset:
                group_start = group_end
                continue
            skip = max(0, offset - group_start)
            for batch in parquet.iter_batches(
                batch_size=limit, row_groups=[group_index]
            ):
                if skip >= batch.num_rows:
                    skip -= batch.num_rows
                    continue
                count = min(limit - len(rows), batch.num_rows - skip)
                rows.extend(batch.slice(skip, count).to_pylist())
                skip = 0
                if len(rows) >= limit:
                    break
            if len(rows) >= limit:
                break
            group_start = group_end
        return {
            "snapshot_id": snapshot_id,
            "table": table_name,
            "offset": offset,
            "limit": limit,
            "total_rows": total,
            "columns": parquet.schema_arrow.names,
            "rows": rows,
        }

    def list_methods(self, snapshot_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.methods_for_snapshot(snapshot_id)

    def list_metrics(self, snapshot_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.dataset_metrics(snapshot_id)

    def scientific_library(self) -> dict[str, Any]:
        self.ensure_initialized()
        from ..scientific_library import get_scientific_library

        return get_scientific_library()

    def resolve_cohort(
        self,
        study_id: str,
        excluded_subject_ids: list[str] | None = None,
        cohort_id: str | None = None,
    ) -> dict[str, Any]:
        self.ensure_initialized()
        if study_id in realstore.real_study_ids():
            return realanalysis._cohort(study_id, excluded_subject_ids)
        entity = researchstore.get_entity(study_id)
        if entity is None:
            if study_id == "STUDY-001":
                study = self.get_study_detail(study_id)
                cohort = study.get("cohort", {})
                subjects = researchstore.read_snapshot_table(SNAPSHOT_ID, "subjects")
                known = set(subjects["subject_id"].to_list())
                excluded = set(excluded_subject_ids or [])
                unknown = sorted(excluded - known)
                if unknown:
                    raise researchstore.ResearchValidation(
                        f"Unknown subject IDs: {', '.join(unknown)}"
                    )
                members = [item for item in cohort.get("subject_ids", []) if item not in excluded]
                return {"cohort": {**cohort, "subject_ids": members}, "n": len(members), "snapshot_id": SNAPSHOT_ID}
            raise researchstore.ResearchNotFound(f"Study {study_id} not found")
        cohort = researchstore.get_cohort(cohort_id or entity.get("cohort_id") or "")
        if cohort is None:
            raise researchstore.ResearchNotFound(f"Study {study_id} has no cohort")
        if cohort.get("study_id") != study_id:
            raise researchstore.ResearchValidation("The selected cohort belongs to a different study")
        return researchstore.resolve_cohort(
            cohort, entity["dataset_snapshot_id"], excluded_subject_ids
        )

    def explore_longitudinal(
        self,
        study_id: str,
        metric_id: str,
        excluded_subject_ids: list[str] | None = None,
        reference: str = "RAW",
    ) -> dict[str, Any]:
        self.ensure_initialized()
        if study_id in realstore.real_study_ids():
            return realanalysis.explore(study_id, metric_id, excluded_subject_ids, reference)
        entity = researchstore.get_entity(study_id)
        if entity is None:
            raise researchstore.ResearchNotFound(
                "Longitudinal exploration is available for admitted research studies"
            )
        cohort = researchstore.get_cohort(entity.get("cohort_id") or "")
        if cohort is None:
            raise researchstore.ResearchNotFound(f"Study {study_id} has no cohort")
        return researchanalysis.explore(entity, cohort, metric_id, excluded_subject_ids, reference)

    def analysis_methods(self, study_id: str, metric_id: str, parameters: dict | None = None,
                         scope: dict | None = None, revision_id: str | None = None,
                         excluded_subject_ids: list[str] | None = None) -> list[dict[str, Any]]:
        """Read-only planning for exactly the outcome, population and revision that will run."""
        from ..method_catalogue import catalogue, eligibility
        if study_id in realstore.real_study_ids():
            detail = realanalysis.get_study(study_id)
            metric = realanalysis.metric(metric_id)
            subjects = realanalysis._cohort(study_id, excluded_subject_ids)["cohort"]["subject_ids"]
            rows = realanalysis.read_table(detail["snapshot"]["id"], metric["table"]).to_dicts()
            return [eligibility(m, metric, rows, subjects, {"kind": "COHORT"}, "", parameters) for m in catalogue()]
        entity = researchstore.get_entity(study_id)
        if entity is None or not entity.get("dataset_snapshot_id"):
            return []
        if revision_id and revision_id != entity.get("active_data_revision_id"):
            raise researchstore.ResearchConflict("The data revision changed while planning; refresh the selector")
        metric = next((m for m in researchstore.dataset_metrics(entity["dataset_snapshot_id"]) if m["id"] == metric_id), None)
        if metric is None:
            raise researchstore.ResearchValidation("Choose a measured outcome available in this revision")
        definition = researchstore._default_cohort_definition(metric, entity["dataset_snapshot_id"])
        selected_scope = self._analysis_scope(study_id, scope) if entity.get("workspace") else {"kind": "COHORT"}
        if selected_scope["kind"] == "INDIVIDUAL":
            definition["include_subject_ids"] = [selected_scope["subject_id"]]
        if (parameters or {}).get("activity"):
            definition["activity"] = parameters["activity"]
        cohort = ({**definition, "id": "PREVIEW", "status": "DRAFT", "scope": selected_scope} if entity.get("workspace")
                  else researchstore.get_cohort(entity.get("cohort_id") or ""))
        if cohort is None:
            raise researchstore.ResearchValidation("This study has no saved analysis population")
        resolved = researchstore.resolve_cohort(cohort, entity["dataset_snapshot_id"], excluded_subject_ids=excluded_subject_ids)
        return researchstore.method_eligibility({**entity, "outcomes": {"primary": [metric]}}, cohort, resolved,
                                               {"parameters": parameters or {}})

    def execute_analysis_run(self, study_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        from ..method_catalogue import method_spec
        if payload.get("method_version"):
            current = method_spec(payload["method_id"])["version"]
            if payload["method_version"] != current:
                raise researchstore.ResearchConflict("The method version changed; refresh the analysis selector")
        self.ensure_initialized()
        if study_id in realstore.real_study_ids():
            return realanalysis.execute(
                study_id,
                payload["method_id"],
                payload["outcome_metric_id"],
                payload.get("excluded_subject_ids"),
                payload.get("parameters"),
            )
        entity = researchstore.get_entity(study_id)
        if entity is None:
            raise researchstore.ResearchNotFound(
                "Run analyses from a persisted research study"
            )
        if entity.get("state") == "ARCHIVED":
            raise researchstore.ResearchConflict("Archived studies cannot execute analyses")
        if entity.get("workspace"):
            with researchstore._tx():
                entity = researchstore.get_entity(study_id)
                expected = payload.get("data_revision_id")
                if expected != entity.get("active_data_revision_id") or not expected:
                    raise researchstore.ResearchConflict("The data revision changed before analysis started; run again")
                metric = next((m for m in researchstore.dataset_metrics(entity["dataset_snapshot_id"])
                               if m["id"] == payload["outcome_metric_id"]), None)
                if metric is None:
                    raise researchstore.ResearchValidation("Choose a measured outcome available in this revision")
                # Every execution captures its own frozen context, without claiming prospective registration.
                definition = researchstore._default_cohort_definition(metric, entity["dataset_snapshot_id"])
                if metric["table"] == "signal_trials" and payload.get("parameters", {}).get("activity"):
                    definition["activity"] = payload["parameters"]["activity"]
                scope = self._analysis_scope(study_id, payload.get("scope"))
                if payload["method_id"] == "METH-U-MEASUREMENT-TRUST":
                    from ..measurement_trust import ComparisonRequest

                    params = ComparisonRequest.model_validate(payload.get("parameters", {}))
                    reference = researchstore.get_data_revision(params.reference_revision_id)
                    if not reference or reference["workspace_id"] != study_id:
                        raise researchstore.ResearchValidation("Select a reference revision from this workspace.")
                    payload = {**payload, "parameters": params.model_dump(mode="json", exclude_none=True)}
                    definition["min_metric_observations"] = 0
                if scope["kind"] == "INDIVIDUAL":
                    definition.update({"include_subject_ids": [scope["subject_id"]], "scope": scope})
                    # Frozen at creation so an individual selection never replaces the workspace cohort binding.
                    cohort = researchstore.create_cohort(study_id, f"Individual selection · {scope['subject_id']}", definition, freeze=True)
                else:
                    cohort = researchstore.create_cohort(study_id, "Analysis selection", definition)
                selection = {**entity, "outcomes": {"primary": [metric]}}
                resolved = researchstore.resolve_cohort(cohort, entity["dataset_snapshot_id"], excluded_subject_ids=payload.get("excluded_subject_ids"))
                eligibility = researchstore.method_eligibility(selection, cohort, resolved, {"parameters": payload.get("parameters", {})})
                available = next((item for item in eligibility if item["method_id"] == payload["method_id"]), None)
                if not available or available["status"] != "ELIGIBLE":
                    raise researchstore.ResearchValidation("; ".join(available["issues"]) if available else "This method is unavailable for the selected measurements")
                cohort = researchstore.freeze_cohort(cohort["id"])
                plan = researchstore.create_plan(study_id, {**payload, "cohort_id": cohort["id"]})
                plan = researchstore.freeze_plan(plan["id"])
                if scope["kind"] == "INDIVIDUAL":
                    researchstore.update_entity(study_id, {"analysis_plan_id": entity.get("analysis_plan_id")})
            # Use the captured entity even if another revision becomes active during computation.
            return researchanalysis.execute(entity, cohort, plan, payload["method_id"], payload["outcome_metric_id"],
                                            plan["parameters"], payload.get("excluded_subject_ids"))
        cohort = researchstore.get_cohort(entity.get("cohort_id") or "")
        if cohort is None:
            raise researchstore.ResearchNotFound(f"Study {study_id} has no cohort")
        plan = researchstore.get_plan(entity.get("analysis_plan_id") or "")
        return researchanalysis.execute(
            entity,
            cohort,
            plan,
            payload["method_id"],
            payload["outcome_metric_id"],
            payload.get("parameters"),
            payload.get("excluded_subject_ids"),
        )

    def execute_analysis_isolated(
        self, study_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Isolate the real-data MixedLM and signal analyses from the GUI process."""
        if payload.get("method_id") not in {
            "METH-REAL-TREND",
            "METH-REAL-RELIABILITY",
            "METH-REAL-SIGNAL-QA",
        }:
            return self.execute_analysis_run(study_id, payload)
        return self._run_isolated_worker(
            {
                "operation": "analysis",
                "data_root": str(self.root),
                "study_id": study_id,
                "payload": payload,
            }
        )

    def run_independent_qualification(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return self._run_isolated_worker(
            {"operation": "real_qualification", "data_root": str(self.root)}
        )

    def _run_isolated_worker(self, request: dict[str, Any]) -> Any:
        encoded_request = json.dumps(request)
        if getattr(sys, "frozen", False):
            self.ensure_initialized()
            request_path = self.root / "tmp" / f"worker-{uuid.uuid4().hex}-request.json"
            response_path = self.root / "tmp" / f"worker-{uuid.uuid4().hex}-response.json"
            request_path.write_text(encoded_request, encoding="utf-8")
            try:
                process = subprocess.run(
                    [sys.executable, "--worker", str(request_path), str(response_path)],
                    capture_output=True,
                    text=True,
                    timeout=1800,
                    cwd=self.root,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                output = response_path.read_text(encoding="utf-8") if response_path.is_file() else ""
                if process.returncode:
                    try:
                        error = json.loads(output)
                        message = f"{error['type']}: {error['message']}"
                    except (KeyError, ValueError):
                        message = process.stderr.strip() or "The isolated scientific worker failed"
                    raise RuntimeError(message)
                try:
                    return json.loads(output)
                except ValueError as error:
                    raise RuntimeError("The isolated scientific worker returned invalid JSON") from error
            finally:
                request_path.unlink(missing_ok=True)
                response_path.unlink(missing_ok=True)
        process = subprocess.run(
            [sys.executable, "-m", "dynamis_science.desktop.worker"],
            input=encoded_request,
            text=True,
            capture_output=True,
            timeout=1800,
            cwd=Path(__file__).resolve().parents[2],
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if process.returncode:
            try:
                error = json.loads(process.stderr)
                message = f"{error['type']}: {error['message']}"
            except (KeyError, ValueError):
                message = process.stderr.strip() or process.stdout.strip()
            raise RuntimeError(message or "The isolated scientific worker failed")
        try:
            return json.loads(process.stdout)
        except ValueError as error:
            raise RuntimeError("The isolated scientific worker returned invalid JSON") from error

    def promote_run_to_evidence(self, run_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        if run_id.startswith("RUN-REAL-"):
            return realanalysis.promote(run_id)
        return researchanalysis.promote(run_id)

    def get_lineage_graph(self, artifact_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        if artifact_id.startswith(("RUN-REAL-", "EVID-REAL-", "FIG-REAL-", "DS-REAL-", "SRC-", "COHORT-REAL-", "REPORT-REAL-")):
            return realstore.lineage_graph(artifact_id)
        if artifact_id.startswith(("RUN-U-", "EVID-U-", "FIG-U-", "STUDY-U-", "PROG-U-", "COHORT-U-", "PLAN-U-", "INV-U-", "RPT-", "PRJ-")):
            return researchstore.lineage(artifact_id)
        raise researchstore.ResearchNotFound(f"Lineage is unavailable for {artifact_id}")

    def get_report(self, study_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        if study_id in realstore.real_study_ids():
            return realstore.get_report(study_id)
        if study_id.startswith(("STUDY-U-", "PROG-U-")):
            return researchstore.report_payload(study_id)
        if study_id == "STUDY-001":
            if not self.synthetic_available:
                raise researchstore.ResearchNotFound("The synthetic regression fixture is unavailable")
            return _read_json(ARTIFACT_DIR / "report.json", {})
        raise researchstore.ResearchNotFound(f"Report for {study_id} not found")

    def update_report(
        self, study_id: str, payload: dict[str, Any], base_version: int | None = None
    ) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.update_report(study_id, payload, base_version)

    def freeze_report(self, study_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        return researchstore.freeze_report(study_id)

    def report_versions(self, study_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        return researchstore.report_versions(study_id)

    def get_report_version(self, study_id: str, version: int) -> dict[str, Any]:
        self.ensure_initialized()
        report = researchstore.get_report_version(study_id, version)
        if report is None:
            raise researchstore.ResearchNotFound(
                f"Frozen report version {version} not found for {study_id}"
            )
        return report

    def list_investigations(self, study_id: str) -> list[dict[str, Any]]:
        self.ensure_initialized()
        if study_id == "STUDY-001":
            records = _read_json(ARTIFACT_DIR / "investigations.json", [])
            return [record for record in records if record.get("study_id") == study_id]
        if study_id in realstore.real_study_ids():
            return [
                record
                for record in realanalysis.list_investigations()
                if record.get("study_id") == study_id
            ]
        # Individual investigations have their own screen; the block editor keeps the study-level ones.
        return [item for item in researchstore.list_investigations(study_id) if not item.get("scope")]

    def create_investigation(
        self, study_id: str, title: str, blocks: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        self.ensure_initialized()
        researchstore.validate_investigation_blocks(blocks or [])
        return researchstore.create_investigation(study_id, title, blocks)

    def update_investigation(
        self,
        investigation_id: str,
        blocks: list[dict[str, Any]],
        base_version: int,
        title: str | None = None,
    ) -> dict[str, Any]:
        self.ensure_initialized()
        researchstore.validate_investigation_blocks(blocks)
        if investigation_id.startswith("INV-U-"):
            return researchstore.update_investigation_research(
                investigation_id, blocks, base_version, title
            )
        if investigation_id.startswith("INV-REAL-"):
            try:
                return realanalysis.update_investigation(
                    investigation_id, blocks, base_version
                )
            except ValueError as error:
                raise researchstore.ResearchConflict(str(error)) from error
        raise researchstore.ResearchValidation(
            "The bundled synthetic investigation is read-only"
        )

    def fork_investigation(self, investigation_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        if not investigation_id.startswith("INV-U-"):
            raise researchstore.ResearchValidation(
                "Only authored research investigations can be forked"
            )
        return researchstore.fork_investigation(investigation_id)

    def cite_report_artifact(
        self, study_id: str, artifact_id: str, section: str | None = None
    ) -> dict[str, Any]:
        self.ensure_initialized()
        if study_id in realstore.real_study_ids():
            return realstore.cite(study_id, artifact_id, section)
        return researchstore.cite_artifact(study_id, artifact_id, section)

    def uncite_report_artifact(self, study_id: str, artifact_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        if study_id in realstore.real_study_ids():
            return realstore.uncite(study_id, artifact_id)
        return researchstore.uncite_artifact(study_id, artifact_id)

    def export_report_html(
        self, study_id: str, target_path: str | os.PathLike[str], version: int | None = None
    ) -> Path:
        self.ensure_initialized()
        html = researchstore.export_html(study_id, version)
        path = Path(target_path).expanduser().resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        return path

    def render_report_html(self, study_id: str, version: int | None = None) -> str:
        self.ensure_initialized()
        return researchstore.export_html(study_id, version)

    def list_signal_trials(
        self, snapshot_id: str, subject_id: str | None = None, activity: str | None = None
    ) -> list[dict[str, Any]]:
        self.ensure_initialized()
        snapshot = researchstore.get_snapshot(snapshot_id)
        if snapshot is None:
            raise researchstore.ResearchNotFound(f"Snapshot {snapshot_id} is not admitted")
        names = _table_names(snapshot)
        if "signal_trials" in names:
            table = "signal_trials"
        elif "trace_index" in names:
            table = "trace_index"
        elif "force_traces" in names:
            table = "cmj_trials"
        else:
            return []
        frame = researchstore.read_snapshot_table(snapshot_id, table)
        if subject_id and "subject_id" in frame.columns:
            frame = frame.filter(pl.col("subject_id") == subject_id)
        if activity and "activity" in frame.columns:
            frame = frame.filter(pl.col("activity") == activity)
        return frame.to_dicts()

    def get_signal_waveform(
        self, snapshot_id: str, trial_id: str, max_points: int = 2500
    ) -> dict[str, Any]:
        self.ensure_initialized()
        if not 2 <= max_points <= 10000:
            raise ValueError("max_points must be between 2 and 10000")
        snapshot = researchstore.get_snapshot(snapshot_id)
        if snapshot is None:
            raise researchstore.ResearchNotFound(f"Snapshot {snapshot_id} is not admitted")
        signal_table = next(
            (name for name in ("force_signals", "force_traces") if name in _table_names(snapshot)),
            None,
        )
        if signal_table is None:
            raise researchstore.ResearchNotFound(f"Snapshot {snapshot_id} has no force signal table")
        path = _table_path(snapshot_id, signal_table, snapshot)
        frame = pl.scan_parquet(path).filter(pl.col("trial_id") == trial_id).collect()
        if frame.is_empty():
            raise researchstore.ResearchNotFound(f"Trial {trial_id} not found")
        time_column = next((name for name in ("time_s", "timestamp_ms", "sample") if name in frame.columns), None)
        channels = [c for c in ("force_z_n", "force_combined_n", "force_left_n", "force_right_n") if c in frame.columns]
        signal_column = next(
            (name for name in ("force_z_n", "fz_n", "vertical_force_n", "fz", "magnitude_g") if name in frame.columns),
            next((name for name in frame.columns if name not in {"trial_id", "time_s", "plate", "sample"}), None),
        )
        if time_column is None or signal_column is None:
            raise researchstore.ResearchValidation(f"Trial {trial_id} has no plottable time series")
        if "plate" in frame.columns:
            plan = [(str(g["plate"][0]), g, signal_column) for g in frame.partition_by("plate", maintain_order=True)]
        elif len(channels) > 1:  # sample-level recordings with several force channels: one series per channel
            plan = [(c.replace("force_", "").replace("_n", ""), frame, c) for c in channels]
        else:
            plan = [(signal_column, frame, signal_column)]
        series = []
        for label, group, signal_column in plan:
            samples = group.sort(time_column).select(time_column, signal_column).to_dicts()
            if len(samples) > max_points:
                bucket_count = max_points // 2
                bucket_size = math.ceil(len(samples) / bucket_count)
                reduced = []
                for start in range(0, len(samples), bucket_size):
                    bucket = samples[start : start + bucket_size]
                    reduced.extend(
                        sorted(
                            (
                                min(bucket, key=lambda item: item[signal_column]),
                                max(bucket, key=lambda item: item[signal_column]),
                            ),
                            key=lambda item: item[time_column],
                        )
                    )
                samples = reduced
            series.append(
                {
                    "label": label,
                    "time_column": time_column,
                    "value_column": signal_column,
                    "rows": samples,
                }
            )
        return {
            "snapshot_id": snapshot_id,
            "trial_id": trial_id,
            "columns": frame.columns,
            "series": series,
            "sample_count": sum(len(item["rows"]) for item in series),
            "source_rows": frame.height,
            "source_rows_bounded": True,
        }

    # ---- Data Workspace (read-only access to admitted tables)
    FAMILY_LABEL = {"CMJ_FORCE_PLATFORM": "CMJ trials", "SPRINT_TIMING": "Sprint timing", "RAW_FORCE_TIME": "Force-time recordings"}

    def logical_datasets(self) -> list[dict[str, Any]]:
        """One logical dataset per source profile and measurement family: the union of its immutable import batches."""
        self.ensure_initialized()
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for item in admission.list_admitted_snapshots():
            snapshot = admission.get_admitted_snapshot(item["id"])
            artifact = admission.get_source_artifact(item.get("source_artifact_id", ""))
            if snapshot and artifact:
                groups.setdefault((artifact["source_id"], snapshot["measurement_family"]), []).append(snapshot)
        result = []
        for (source_id, family), batches in sorted(groups.items()):
            batches.sort(key=lambda b: (b.get("admission") or {}).get("admitted_at", ""))
            source = batches[0]["source"]
            totals: dict[str, int] = {}
            for batch in batches:
                for table, count in batch["row_counts"].items():
                    totals[table] = totals.get(table, 0) + count
            result.append({
                "id": f"LOGICAL:{source_id}:{family}", "label": f"{source['name']} — {self.FAMILY_LABEL.get(family, family)}",
                "source": source, "family": family, "kind": "logical", "synthetic": all(b["synthetic"] for b in batches),
                "real_data": any(b["real_data"] for b in batches), "row_counts": totals, "tables": sorted(totals),
                "batches": [{"id": b["id"], "rows": sum(b["row_counts"].values()), "tables": b["row_counts"],
                             "status": (b.get("admission") or {}).get("status"), "admitted_at": (b.get("admission") or {}).get("admitted_at")}
                            for b in batches]})
        return result

    def list_workspace(self) -> list[dict[str, Any]]:
        """Catalogue for the Data workspace: logical datasets (with their batches) and the non-admitted datasets."""
        logical = self.logical_datasets()
        batch_ids = {b["id"] for group in logical for b in group["batches"]}
        entries = [dict(d, kind="dataset") for d in self.list_datasets() if d["id"] not in batch_ids]
        for group in logical:
            entries.append(group)
            for number, batch in enumerate(group["batches"], 1):
                entries.append({"id": batch["id"], "kind": "batch", "parent": group["id"], "source": group["source"],
                                "label": f"Batch {number} of {len(group['batches'])}", "synthetic": group["synthetic"],
                                "real_data": group["real_data"], "row_counts": batch["tables"], "tables": sorted(batch["tables"])})
        return entries

    def _workspace_tables(self, snapshot_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        if snapshot_id.startswith("LOGICAL:"):
            group = next((g for g in self.logical_datasets() if g["id"] == snapshot_id), None)
            if group is None:
                raise researchstore.ResearchNotFound(f"Dataset {snapshot_id} not found")
            union: dict[str, list[tuple[str, Path]]] = {}
            for batch in group["batches"]:
                directory = paths()["admitted"] / batch["id"]
                for table in batch["tables"]:
                    union.setdefault(table, []).append((batch["id"], directory / f"{table}.parquet"))
            return union
        snapshot = researchstore.get_snapshot(snapshot_id)
        if snapshot is None:
            raise researchstore.ResearchNotFound(f"Snapshot {snapshot_id} is not admitted")
        if snapshot_id == SNAPSHOT_ID and not self.synthetic_available:
            raise researchstore.ResearchNotFound("The synthetic regression fixture is unavailable")
        return {name: _table_path(snapshot_id, name, snapshot) for name in _table_names(snapshot)}

    def table_profile(self, snapshot_id: str, table: str) -> dict[str, Any]:
        tables = self._workspace_tables(snapshot_id)
        if table not in tables:
            raise researchstore.ResearchNotFound(f"Table {table} not found")
        return dataworkspace.profile(tables[table])

    def query_table(self, snapshot_id: str, table: str, offset: int = 0, limit: int = 200,
                    filters: list[dict[str, Any]] | None = None, sort: str | None = None,
                    descending: bool = False, columns: list[str] | None = None) -> dict[str, Any]:
        tables = self._workspace_tables(snapshot_id)
        if table not in tables:
            raise researchstore.ResearchNotFound(f"Table {table} not found")
        return dataworkspace.page(tables[table], offset, limit, filters, sort, descending, columns)

    DERIVE_METHOD = "DS-DERIVE-1.0: peak = max, mean = arithmetic mean, impulse = trapezoidal integral of force over time"

    def compare_trial(self, snapshot_id: str, trial_id: str) -> dict[str, Any]:
        """Raw-derived versus recorded values for one trace, labelled by origin.

        Derived values are computed now from the raw samples (not stored, not a vendor value); recorded values are read
        from trial-level tables admitted from the same source with the same subject and trial id.
        """
        import numpy as np

        tables = self._workspace_tables(snapshot_id)
        if "force_signals" not in tables:
            raise researchstore.ResearchNotFound("This dataset has no raw force-time samples")
        frame = pl.scan_parquet(tables["force_signals"]).filter(pl.col("trial_id") == trial_id).sort("time_s").collect()
        if frame.is_empty():
            raise researchstore.ResearchNotFound(f"Trial {trial_id} not found")
        names = frame.columns
        channels = [c for c in ("force_z_n", "force_combined_n") if c in names][:1] or \
                   [c for c in ("force_left_n", "force_right_n") if c in names]
        total = frame.select(pl.sum_horizontal(channels).alias("f"))["f"].to_numpy()
        time = frame["time_s"].to_numpy()
        derived = {"peak_force_n": float(np.nanmax(total)), "mean_force_n": float(np.nanmean(total)),
                   "duration_s": float(time[-1] - time[0]), "impulse_n_s": float(np.trapezoid(total, time)),
                   "samples": int(frame.height)}
        subject = frame["subject_id"][0]
        source_id = (admission.get_source_artifact((admission.get_admitted_snapshot(snapshot_id) or {}).get("source_artifact_id", "")) or {}).get("source_id")
        recorded: dict[str, Any] = {}
        for item in admission.list_admitted_snapshots():
            snap = admission.get_admitted_snapshot(item["id"])
            artifact = admission.get_source_artifact(item.get("source_artifact_id", ""))
            if not snap or not artifact or artifact["source_id"] != source_id or snap["measurement_family"] == "RAW_FORCE_TIME":
                continue
            table = pl.read_parquet(Path(snap["path"]) / f"{snap['table']}.parquet")
            rows = table.filter((pl.col("trial_id") == trial_id) & (pl.col("subject_id") == subject)) if {"trial_id", "subject_id"} <= set(table.columns) else table.clear()
            if rows.height and "peak_force_n" in rows.columns and rows["peak_force_n"][0] is not None:
                recorded["peak_force_n"] = (float(rows["peak_force_n"][0]), item["id"])
        labels = [("peak_force_n", "Peak force", "N"), ("mean_force_n", "Mean force", "N"),
                  ("impulse_n_s", "Impulse", "N·s"), ("duration_s", "Duration", "s")]
        rows_out = []
        for key, label, unit in labels:
            rec = recorded.get(key)
            rows_out.append({"metric": label, "unit": unit, "recorded": rec[0] if rec else None,
                             "recorded_from": rec[1] if rec else None, "derived": derived[key],
                             "difference": derived[key] - rec[0] if rec else None})
        return {"snapshot_id": snapshot_id, "trial_id": trial_id, "subject_id": subject, "channels": channels,
                "samples": derived["samples"], "method": self.DERIVE_METHOD, "rows": rows_out}

    def list_saved_queries(self) -> list[dict[str, Any]]:
        """The latest version of each saved read-only query."""
        self.ensure_initialized()
        latest: dict[str, dict[str, Any]] = {}
        for item in admission._load_list(paths()["artifacts"] / "saved_queries.json"):
            latest[item["name"]] = item
        return sorted(latest.values(), key=lambda q: q["name"].lower())

    def save_query(self, name: str, sql: str) -> dict[str, Any]:
        """Save a SELECT under a name; saving the same name again adds a version (earlier ones are kept)."""
        self.ensure_initialized()
        name = name.strip()
        if not name:
            raise ValueError("A saved query needs a name.")
        text = dataworkspace.check_sql(sql)
        path = paths()["artifacts"] / "saved_queries.json"
        items = admission._load_list(path)
        version = 1 + sum(1 for q in items if q["name"] == name)
        item = {"name": name, "sql": text, "version": version, "saved_at": datetime.now(timezone.utc).isoformat()}
        admission._save_list(path, items + [item])
        return item

    def delete_saved_query(self, name: str) -> int:
        self.ensure_initialized()
        path = paths()["artifacts"] / "saved_queries.json"
        items = admission._load_list(path)
        kept = [q for q in items if q["name"] != name]
        admission._save_list(path, kept)
        return len(items) - len(kept)

    def run_readonly_query(self, snapshot_id: str, sql: str, limit: int = 1000) -> dict[str, Any]:
        return dataworkspace.query(self._workspace_tables(snapshot_id), sql, limit)

    def dataset_inspector(self, snapshot_id: str) -> dict[str, Any]:
        """Rights, QC, exclusions, instruments, provenance and import receipts for one snapshot."""
        self.ensure_initialized()
        if snapshot_id.startswith("LOGICAL:"):
            group = next((g for g in self.logical_datasets() if g["id"] == snapshot_id), None)
            if group is None:
                raise researchstore.ResearchNotFound(f"Dataset {snapshot_id} not found")
            batches = [self.dataset_inspector(b["id"]) for b in group["batches"]]
            return {"id": snapshot_id, "label": group["label"], "logical": True, "synthetic": group["synthetic"],
                    "real_data": group["real_data"], "source": group["source"], "row_counts": group["row_counts"],
                    "batches": batches, "admission": {}, "quality": None, "provenance": {}, "checksums": {},
                    "receipts": [r for b in batches for r in b["receipts"]], "admission_class": None,
                    "used_by_studies": sorted({u for b in batches for u in b["used_by_studies"]})}
        snapshot = researchstore.get_snapshot(snapshot_id)
        if snapshot is None:
            raise researchstore.ResearchNotFound(f"Snapshot {snapshot_id} is not admitted")
        record = snapshot.get("admission") or {}
        quality = admission.get_quality(record.get("quality_assessment_id", "")) if record else None
        artifact_id = record.get("source_artifact_id")
        return {
            "id": snapshot_id, "label": snapshot.get("label"), "synthetic": bool(snapshot.get("synthetic")),
            "real_data": bool(snapshot.get("real_data")), "admission_class": snapshot.get("admission_class"),
            "source": snapshot.get("source", {}), "admission": record, "quality": quality,
            "provenance": snapshot.get("provenance", {}), "checksums": snapshot.get("checksums", {}),
            "row_counts": snapshot.get("row_counts", {}),
            "receipts": [r for r in importer.list_receipts() if artifact_id and r.get("source_artifact_id") == artifact_id],
            "used_by_studies": next((d.get("used_by_studies", []) for d in researchstore.dataset_catalogue() if d["id"] == snapshot_id), []),
        }

    def performance_page_data(self, page: str) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        if page == "context":
            return {"context": performance.context()}
        if page == "today":
            return {"today": performance.today(), "athletes": performance.athletes()}
        if page == "athlete":
            return {"athletes": performance.athletes()}
        if page == "plan":
            return {"plan": performance.get_plan()}
        if page == "monitor":
            return {"load": performance.load_overview(), "movement": performance.movement()}
        if page == "test":
            return {"tests": performance.tests()}
        if page == "research":
            return {
                "research": performance.research_link(),
                "units": performance.units(),
                "metrics": self.list_metrics("DS-SYNTH-001"),
            }
        if page == "report":
            return {"reports": performance.list_reports(), "athletes": performance.athletes()}
        if page == "match":
            return {"movement": performance.movement(), "roster": self.performance_match_roster()}
        raise ValueError(f"Unknown Performance OS workspace: {page}")

    def performance_athlete(self, athlete_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        return performance.athlete_detail(athlete_id)

    def performance_tracking(self, player_id: str, limit: int = 2500) -> dict[str, Any]:
        self.ensure_initialized()
        if not 2 <= limit <= 10000:
            raise ValueError("limit must be between 2 and 10000")
        path = PARQUET_DIR / "match_tracking.parquet"
        frame = (
            pl.scan_parquet(path)
            .filter(pl.col("player_id") == player_id)
            .sort("time_s")
            .limit(limit)
            .collect()
        )
        if frame.is_empty():
            raise researchstore.ResearchNotFound(f"Tracking data for {player_id} is unavailable")
        return {"player_id": player_id, "rows": frame.to_dicts(), "source": "DS-SYNTH-001 / match_tracking.parquet"}

    def performance_match_roster(self) -> dict[str, Any]:
        self.ensure_initialized()
        tracking = pl.scan_parquet(PARQUET_DIR / "match_tracking.parquet")
        pose = pl.scan_parquet(PARQUET_DIR / "match_pose.parquet")
        return {
            "players": tracking.select("player_id", "team").unique().sort("player_id").collect().to_dicts(),
            "pose_players": pose.select("athlete_id").unique().sort("athlete_id").collect()["athlete_id"].to_list(),
            "events": pl.scan_parquet(PARQUET_DIR / "match_events.parquet").limit(100).collect().to_dicts(),
            "source": "DS-SYNTH-001 / 10 Hz synthetic match segment",
        }

    def performance_match_frame(self, frame_number: int, athlete_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        if not 0 <= frame_number < 1800:
            raise ValueError("frame_number must be between 0 and 1799")
        tracking = (
            pl.scan_parquet(PARQUET_DIR / "match_tracking.parquet")
            .filter(pl.col("frame") == frame_number)
            .limit(24)
            .collect()
            .to_dicts()
        )
        pose = (
            pl.scan_parquet(PARQUET_DIR / "match_pose.parquet")
            .filter((pl.col("frame") == frame_number) & (pl.col("athlete_id") == athlete_id))
            .limit(32)
            .collect()
            .to_dicts()
        )
        return {"frame": frame_number, "time_s": frame_number / 10, "tracking": tracking, "pose": pose}

    def performance_log_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        return performance.log_session(performance.SessionLog.model_validate(payload))

    def performance_add_athlete_note(
        self, athlete_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        return performance.add_athlete_note(
            athlete_id, performance.AthleteNote.model_validate(payload)
        )

    def performance_update_plan(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        return performance.update_plan(performance.PlanUpdate.model_validate(payload))

    def performance_publish_plan(self) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        return performance.publish_plan()

    def performance_run_reliability(self) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        return performance.run_reliability()

    def performance_create_report(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        return performance.create_report(performance.ReportRequest.model_validate(payload))

    def performance_freeze_report(self, report_id: str) -> dict[str, Any]:
        self.ensure_initialized()
        from .. import performance

        return performance.freeze_report(report_id)

    def performance_render_report(self, report: dict[str, Any]) -> str:
        from .. import performance

        return performance.render_report(report)

    def performance_export_report(self, report_id: str, target_path: str | os.PathLike[str]) -> Path:
        self.ensure_initialized()
        from .. import performance

        html = performance.export_report(report_id)
        path = Path(target_path).expanduser().resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        return path

    def verify_research_database(self) -> dict[str, Any]:
        self.ensure_initialized()
        from scripts.sqlite_recovery import inspect_database

        return inspect_database(self.root / "research" / "research.db")

    def backup_research_database(self) -> dict[str, Any]:
        self.ensure_initialized()
        from datetime import UTC, datetime

        from scripts.sqlite_recovery import backup_database

        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        target = self.root / "backups" / f"research-{stamp}-{uuid.uuid4().hex[:8]}.dsbackup"
        result = backup_database(target)
        return {"path": str(target), **result}

    def rehearse_research_restore(
        self, backup_path: str | os.PathLike[str]
    ) -> dict[str, Any]:
        self.ensure_initialized()
        from scripts.sqlite_recovery import restore_database

        target = self.root / "tmp" / f"restore-{uuid.uuid4().hex}"
        return restore_database(Path(backup_path).expanduser(), target)


def _read_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def _table_names(snapshot: dict[str, Any]) -> list[str]:
    return sorted(snapshot.get("tables", {})) or sorted(snapshot.get("row_counts", {}))


def _table_path(snapshot_id: str, table_name: str, snapshot: dict[str, Any]) -> Path:
    if snapshot.get("workspace_snapshot"):
        path = paths()["research"] / "data" / snapshot_id / f"{table_name}.parquet"
    elif snapshot.get("admitted_source"):
        path = paths()["admitted"] / snapshot_id / f"{table_name}.parquet"
    elif snapshot.get("synthetic"):
        path = PARQUET_DIR / f"{table_name}.parquet"
    else:
        path = realstore.snapshots_dir() / snapshot_id / f"{table_name}.parquet"
    if not path.is_file():
        raise researchstore.ResearchNotFound(f"Parquet table {table_name} is unavailable")
    return path
