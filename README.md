# DynamisScience

[Explore the synthetic V2 pulse study and qualification limits](docs/lab/v2-report.md). The standalone candidate remains under review.

**A local-first scientific research workstation for Windows.**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/PySide6-Qt%20Widgets-41CD52?logo=qt&logoColor=white)
![Scientific stack](https://img.shields.io/badge/NumPy%20%C2%B7%20SciPy%20%C2%B7%20statsmodels-science-4B8BBE)
![Licence](https://img.shields.io/badge/licence-All%20rights%20reserved-B22222)

## Standalone Lab

Start with a question or a table of prepared measurements. Use [the Lab](docs/lab/README.md) to check units and protocols, compare people or repeated measurements, fit longitudinal models, explore hypothetical scenarios, register experiments and keep evidence. The local assistant proposes an editable request. Review its inputs before running it. Model outputs remain research candidates. The empirical and installed-product acceptance gates are open.

## What it does

Studio opens the interactive research environment in a local browser window. Python runs the scientific methods and serves the session on loopback. The separate Qt desktop retains these workflows.

- **Research:** project and study authoring, dataset admission and quality control, cohort resolution, frozen analysis plans, qualified runs, diagnostics, evidence, lineage and versioned reports.
- **Performance OS:** Squad Command, Athlete 360, planning, monitoring, performance tests, match/pose inspection, research links and practitioner reports.

The research workspaces are **Overview & Protocol**, **Dataset & Cohort**, **Exploration & Signals**, **Analysis Plan & Runs**, **Evidence & Report**, and **Series of experiments**. The series workflow compares version-bound individual experiments descriptively, with explicit design checks and participant/report drill-down. The Performance OS follows **Today → Plan → Monitor → Test → Research → Report**.

The separate desktop uses PySide6/Qt Widgets, pyqtgraph for interactive signals, and Matplotlib for scientific figures and PNG/PDF/SVG exports. Scientific methods and persistent application logic run directly in Python. The desktop application does not require Node.js, a browser runtime, or a local HTTP server.

![Native Performance OS Squad Command](docs/desktop/evidence/g3-performance-today.png)

Additional native evidence: [Research workstation](docs/desktop/evidence/g1-native-synthetic.png), [study authoring](docs/desktop/evidence/g2-study-authoring.png), [Athlete 360](docs/desktop/evidence/g3-performance-athlete.png), and [Match & Pose](docs/desktop/evidence/g3-performance-match.png).

## Run on Windows

Install Python 3.12+ and `uv`, then:

```powershell
uv sync --locked --directory services/science
uv run --directory services/science python -m dynamis_science.lab.studio D:\Research\MyLab
```

Choose an empty directory or an existing Lab workspace. In Studio, open **Twin study** for the synthetic study or **Sheet** to admit a prepared table. In the squad view select the dataset revision before building models. The historical Qt desktop runs with `python -m dynamis_science.desktop` in the service environment and uses a separate private data root.

Package only in an owned QA scratch directory through `services/science/scripts/qa_run.py run` with the Windows build script. Record the exact source, installer and executable hashes. Development packages require independent validation before distribution.

The installer includes a deterministic synthetic fixture only. It does not include private Mendeley or MoveSmart records. Installation and uninstall do not remove the configured data root. Qt and Python dependency notices are available under **Help → Open-source licenses** and in [the licensing notice](docs/desktop/THIRD_PARTY_LICENSES.md).

## Scientific integrity and data boundaries

- Mendeley and MoveSmart snapshots retain their checksums, source rights and limitations. Displayed licences come from each admitted source manifest, never from hardcoded labels. The MoveSmart manifest records CC0-1.0 (Zenodo `license.id = cc-zero`, re-checked 2026-11-10); DataCite also lists a "© 2025 The Authors" rights statement, so owner review is required before any commercial reliance. Pseudonymous participant metadata stays private regardless of licence.
- Synthetic `DS-SYNTH-001` data are labeled as demonstration data and are never empirical evidence.
- Unsupported models remain marked as prototypes or unavailable. The app does not produce athlete predictions or injury-risk estimates from unsupported methods.
- Studies, cohorts, plans, runs, evidence, figures, reports and audit history persist in SQLite. Scientific tables and artifacts use Parquet and the configured private filesystem.
- Database integrity checks, verified online backups, isolated restore rehearsals and independent real-data qualification are available from the native **Tools** menu. Qualification uses the qualified Python methods and an optional local R/lme4 reference; without R, the application records an honest blocked state.

The current packaging measurements are recorded in [G4 evidence](docs/desktop/evidence/g4-packaging-benchmarks.json). The migration status and remaining verification are tracked in [RES-604 progress](docs/desktop/RES-604_PROGRESS.md).

## Verify

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
uv run --directory services/science pytest -q
```

## Licence

**Copyright © 2026 Julio Rodriguez. All rights reserved.** This repository is public for portfolio viewing only. No permission is granted to copy, distribute, modify, deploy or otherwise use any part of it without prior written permission. See [LICENSE](LICENSE) for the full terms.
