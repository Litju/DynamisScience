# Milestone B acceptance matrix

## Studio migration

The counts below describe historical engineering receipts. They do not certify installed Studio interactions. See [the per-test register](studio-parity.tsv) for all 166 removed test functions from f81f855 to d868928. Destinations indicate where to check behavior. A file-level pointer is a starting point only.

* `same-body` means the Python test definition survived unchanged by AST comparison. Fixtures and installed application behavior still require verification.
* `service-only` identifies the frozen-report replacement checked against historical bytes and the active revision.
* `verify-interaction` remains open for a corresponding Studio journey and assertion review.
* `owner-review` flags implementation-specific behavior for an explicit decision. No retirement is approved by this list.

## Historical coverage

One row for each of the 58 open issues. File names are under `services/science/dynamis_science`, checks under `services/science/tests/test_*`.

| Standing | Issues | Meaning |
|---|---|---|
| Built and tested | 24 | The code and its automatic checks are complete. No claim about athletes. |
| Built, tested on synthetic truth | 14 | As above, and its error rates were measured where the truth is known. Not checked on athletes. |
| Built, restricted | 9 | As above, with a limit that failed a preset standard and is stated or refused in the app. See robustness.md. |
| Withdrawn | 1 | Refused everywhere, also in old records and exports. |
| Waits for people or data | 3 | The software part is ready. What is left cannot be produced by software. |
| Waits for the owner | 7 | Only the owner can decide it. |

"Built" is about what the named checks cover. The specification names more methods than exist; what was found missing is written in the last column. That list comes from a search for named techniques, not from a line-by-line review, so there may be more.

No row says that a method is validated on athletes, that a person has reviewed it, or that it is accepted.

| Issue | PR | Subject | Where it is | Checks | Standing | Still needed |
|---|---|---|---|---|---|---|
| RES-966 | 12 | M0 architecture gate | lab/engines.py, lab/store.py, data_root.py | lab_engines, lab_workspace, storage_isolation | Built and tested | Independent architecture review |
| RES-1026 | 13 | Below-usual probability | lab/squad.py BELOW_WITHDRAWN, lab/lab.py withdrawn_from | lab_squad (refusal, old record, export, replay), lab_studio (see parity register for UI gaps), qualify_below.py | Withdrawn | None. It stays withdrawn; no repair met the preset standard |
| RES-1032 | 13 | Capability registry and workers | lab/lab.py, lab/methods.py, lab/engines.py | lab_engines (cancel, time limit, memory limit, crash, wrong or missing output, malformed job) | Built and tested | Independent review |
| RES-1033 | 13 | One engine for preview and saved result | lab/lab.py, lab/extensions.py, studio/research.js | extension_routes, lab_studio, studio_study, studio_fallback.cjs | Built and tested | Independent review |
| RES-1034 | 13 | Julia and R workers on Windows | lab/engines.py, lab/workers/ | lab_engines; qualification-workers.json | Built and tested | A disconnected clean PC |
| RES-968 | 14 | Data admission gate | admission.py, importer.py, lab/sheets.py | admission, import_review, importer, real_admission, lab_sheets | Built and tested | Independent replay by a person |
| RES-969 | 14 | Statistical workbench gate | lab/analyse.py, lab/advanced.py, lab/general.py, lab/estimation.py | lab_analyse, advanced_sheet, general_inference, method_catalogue, gaps | Built, restricted | Reviewer; panel and joint restrictions below |
| RES-981 | 14 | Admission and revisions | admission.py, dataworkspace.py | admission, data_workspace, persistent_workspace | Built and tested | Independent review |
| RES-982 | 14 | Protocol, device and timing metadata | measurement_trust.py, lab/observations.py | measurement_trust, lab_alignment, multimodal | Built and tested | Independent review |
| RES-983 | 14 | Reliability and meaningful change | measurement_trust.py, lab/analyse.py, lab/multimodal.py device_drift | measurement_trust, advanced_sheet, measurement_value, multimodal | Built and tested | Real repeat-test data with known protocol |
| RES-984 | 14 | Group and individual comparison | lab/analyse.py, lab/general.py | lab_analyse, sheet_evidence, general_inference | Built and tested | Independent review |
| RES-985 | 14 | Methods in the Studio | lab/analyse.py, lab/extensions.py, studio/research.js | lab_analyse, lab_studio, extension_routes | Built and tested | Independent review |
| RES-1037 | 14 | Data sheets and SQL | lab/sheets.py, lab/data.py | lab_sheets, data_workspace, sqlite_recovery | Built and tested | Independent review |
| RES-619 | 14 | Independent method audit | method_catalogue.py, lab/methods.py, packages/dynamis-stats | method_catalogue; numerical references of the package | Waits for people or data | An independent human statistician |
| RES-722 | 14 | Source and identity reconciliation | reconciliation.py | reconciliation, reconciliation_baseline | Built and tested | Independent review |
| RES-1070 | 14, 20 | Shared statistics package in the workbench | lab/advanced.py, lab/analyse.py | sheet_evidence, advanced_sheet, extension_routes | Built and tested | Independent review |
| RES-970 | 15 | Forecast gate | lab/model*.py, lab/pool.py, lab/joint.py | lab_model, lab_models, lab_joint; qualification-models.json | Built, restricted | Real chronological data; panel limits below |
| RES-971 | 15 | Revisioned twins gate | lab/lab.py calibrate, compare_models | lab_model_history, cohort_forecast, lab_workspace | Built and tested | Independent review |
| RES-974 | 15 | Domain modules gate | lab/domains.py, lab/mechanics.py, lab/sport.py | lab_domains, lab_growth, gaps | Built, tested on synthetic truth | Outside validation of each domain. Not built: heart-rate variability in the frequency domain, recovery speed fitted to a person |
| RES-978 | 15 | Individual response model | lab/response.py | lab_model; qualification.json | Built, tested on synthetic truth | Real chronological data |
| RES-979 | 15 | Cohort response model | lab/pool.py, lab/models.py, lab/slopes.py | lab_pool, lab_models, random_slopes | Built, restricted | Real data; panel limits below |
| RES-986 | 15 | Forecast check on real data | realanalysis.py, lab/models.py | real_admission; tests on the owner's private snapshots | Waits for people or data | A rights-cleared frozen cohort with later outcomes |
| RES-987 | 15 | Exposure and recovery dynamics | lab/response.py, lab/saturation.py, lab/learned.py | cohort_forecast, saturation, learned_twin | Built, restricted | Real data; saturation and hidden-tiredness limits |
| RES-988 | 15 | Interruption and return scenarios | lab/comeback.py, lab/availability.py | lab_model_history, lab_squad, squad_rules | Built, tested on synthetic truth | Real return data. It is never a clearance |
| RES-989 | 15 | Several outcomes and groups | lab/joint.py | lab_joint; qualification-joint.json | Built, restricted | Joint limits below |
| RES-990 | 15 | Twin history and replay | lab/lab.py replay, lab/store.py | lab_model_history, lab_workspace, table_ports | Built and tested | Independent review |
| RES-996 | 15 | Curves and body mass | traces.py, lab/multimodal.py registered_curves, lab/analyse.py | traces, trace_projection, decimation, multimodal | Built, tested on synthetic truth | Independent waveform reference data |
| RES-1003 | 15 | Endurance capacity | lab/analyse.py capacity, lab/sport.py work_balance | lab_analyse; capacity-protocol.md, gaps; gaps-protocol.md | Built, tested on synthetic truth | Measured duration trials; day-to-day repeatability |
| RES-1038 | 15 | Model Lab | lab/models.py, lab/lab.py | lab_models, lab_model_history, research_workflow | Built and tested | Independent review |
| RES-1039 | 15 | Mobility and cardiorespiratory models | lab/domains.py, lab/analyse.py, lab/sport.py | lab_domains, gaps | Built, tested on synthetic truth | Real data of each kind |
| RES-972 | 16 | Scenario gate | lab/search.py, lab/simulate.py, lab/planning.py | lab_search, planning, lab_workspace | Built, restricted | Reviewer; search limits below |
| RES-973 | 16 | Experiment gate | experiments.py, lab/experiment.py | experiments, experiment_analysis, lab_experiment | Built, tested on synthetic truth | A real registered experiment |
| RES-992 | 16 | Sweeps and sensitivity | lab/simulate.py, lab/planning.py input_shares | lab_search, planning | Built, tested on synthetic truth | Independent review |
| RES-993 | 16 | Selection and robust choice | lab/search.py, lab/planning.py timetable | lab_search, planning; qualification-search.json | Built, restricted | Search limits below |
| RES-994 | 16 | Registered and N-of-1 experiments | lab/experiment.py, lab/sequential.py, randomized_onset.py | lab_experiment, experiment_series, randomized_onset, sequential | Built, restricted | Few persons per block: ranges are too wide |
| RES-995 | 16 | Evidence and value of information | lab/brief.py, lab/planning.py information_value | lab_brief, experiment_reports, measurement_value, planning | Built, tested on synthetic truth | Independent review |
| RES-1036 | 16 | Simulation and robust optimization | lab/simulate.py, lab/planning.py | lab_search, planning (against all 4096 plans) | Built, tested on synthetic truth | Independent review |
| RES-975 | 17 | Agent workbench gate | lab/question.py, lab/lab.py review_workflow | lab_question, research_workflow, result_ports | Built and tested | Independent review |
| RES-976 | 17 | Studio gate | lab/studio/ | lab_studio, studio_study, studio_analysis.cjs, studio_fallback.cjs | Waits for the owner | Owner's look at the design and a physical display |
| RES-997 | 17 | Agent request checks | lab/question.py | lab_question (correct, ambiguous, refused, hostile and foreign requests) | Built and tested | A held-out request set written by somebody else |
| RES-999 | 17 | Owner and practitioner walkthrough | installed Studio | none can replace it | Waits for the owner | The walkthrough itself |
| RES-1024 | 17 | One scientific Studio | lab/studio/ | lab_studio, studio_study, studio_entry | Built and tested: the owner agreed and the old desktop is removed | Owner accepts the finished Studio |
| RES-1035 | 17 | Agent execution and evidence | lab/question.py, lab/lab.py | lab_question, research_workflow, studio_study | Built and tested | Independent review |
| RES-587 | 18 | Real data and qualification | admission.py, ingest_real.py, realanalysis.py | real_admission, service (see parity register for historical tests) | Waits for people or data | Rights-cleared longitudinal data and a reviewer |
| RES-589 | 18 | Local security and recovery | data_root.py, storage_isolation, lab/engines.py | storage_isolation, storage_isolation_probe, sqlite_recovery, lab_engines | Built and tested | Independent security review |
| RES-977 | 18 | Owner acceptance | all | none can replace it | Waits for the owner | Owner only |
| RES-1000 | 18 | Earlier work and records preserved | lab/lab.py replay, lab/studio/archive.py | persistent_workspace, sqlite_recovery, lab_model_history, integrity_636, randomized_onset, studio_parity | Built and tested | Rehearsal on a copy of the owner's workspace, if wanted |
| RES-1001 | 18 | Installed Windows app | scripts/build_windows.ps1, scripts/rehearse_candidate.ps1 | installer rehearsal under a test identity | Built and tested | A clean disconnected PC with an earlier version |
| RES-1074 | 18 | V1 closeout | PRs 12 to 18 | hosted regression of each head | Waits for the owner | Review and merge permission |
| RES-1076 | 20 | Method foundation | packages/dynamis-stats, lab/general.py, lab/advanced.py, lab/estimation.py | general_inference, advanced_sheet; general-protocol.md, gaps; gaps-protocol.md | Built, tested on synthetic truth | Independent review |
| RES-1077 | 21 | Longitudinal, Bayesian and causal inference | lab/inference.py, lab/experiment.py, lab/slopes.py, lab/sequential.py, lab/estimation.py | advanced_inference, random_slopes, sequential; inference-protocol.md, gaps; gaps-protocol.md | Built, restricted | General samplers (HMC) need a new runtime; reviewer. Not built: a general Bayesian model builder, splines with several persons and terms, more than one change point |
| RES-1078 | 22 | Several sensors and curves | lab/multimodal.py, lab/observations.py, traces.py | multimodal, clock_drift, decimation, trace_projection; multimodal-protocol.md | Built, tested on synthetic truth | Real synchronized recordings |
| RES-1079 | 23 | Dynamic twins | lab/learned.py, lab/dynamic.py, lab/saturation.py | learned_twin, saturation, cohort_forecast; learned-protocol.md | Built, tested on synthetic truth | Real athletes; no continuous-time or neural model. Not built: nonlinear filters |
| RES-1080 | 24 | Coupled scenarios | lab/planning.py, lab/simulate.py | planning, measurement_value; planning-protocol.md | Built, tested on synthetic truth | No mechanical solver is claimed; reviewer. Not built: a trained stand-in for a solver |
| RES-1081 | 25 | Studio workflows | lab/lab.py TableStep, studio/research.js | table_ports, extension_routes, result_ports, studio_analysis.cjs | Built and tested | Independent usability check. A saved workflow is recalculated as a whole, not only the changed steps |
| RES-1082 | 26 | Integrated qualification | scripts/, docs/lab/ | this folder; hosted regression; installer rehearsal | Built and tested | Clean PC, reviewers, owner. Hosted rehearsal checks installed payload and emits windows.cdx.json. Signing remains open |
| RES-1075 | all | V2 coordination | all of 20 to 26 | this matrix | Waits for the owner | Follows the issues above |
| RES-1083 | all | Campaign controller | all | this matrix | Waits for the owner | Stays open until the outside gates close |
