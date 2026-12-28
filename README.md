# DynamisScience

[Explore the synthetic V2 pulse study and qualification limits](docs/lab/v2-report.md). The standalone candidate remains under review.

**A local-first scientific research workstation for Windows.**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Scientific stack](https://img.shields.io/badge/NumPy%20%C2%B7%20SciPy%20%C2%B7%20statsmodels-science-4B8BBE)
![Licence](https://img.shields.io/badge/licence-All%20rights%20reserved-B22222)

## Standalone Lab

Start with a question or a table of prepared measurements. Use [the Lab](docs/lab/README.md) to check units and protocols, compare people or repeated measurements, fit longitudinal models, explore hypothetical scenarios, register experiments and keep evidence. The local assistant proposes an editable request. Review its inputs before running it. Model outputs remain research candidates. The empirical and installed-product acceptance gates are open.

## What it does

Studio is the app. It opens in its own window, and Python runs the scientific methods on this computer only.

The engine also holds project and study records, dataset admission and quality control, frozen analysis plans, qualified runs and reports. These have no Studio screens yet and are reached from Python through `dynamis_science.app_service`.

## Run on Windows

Install Python 3.12+ and `uv`, then:

```powershell
uv sync --locked --directory services/science
uv run --directory services/science python -m dynamis_science.lab.studio D:\Research\MyLab
```

Choose an empty directory or an existing Lab workspace. In Studio, open **Twin study** for the synthetic study or **Sheet** to admit a prepared table. In the squad view select the dataset revision before building models.

Package only in an owned QA scratch directory through `services/science/scripts/qa_run.py run` with the Windows build script. Record the exact source, installer and executable hashes. Development packages require independent validation before distribution.

The installer includes a deterministic synthetic fixture only. It does not include private Mendeley or MoveSmart records. Installation and uninstall do not remove the configured data root. Python dependency notices are in [the licensing notice](docs/THIRD_PARTY_LICENSES.md).

## Scientific integrity and data boundaries

- Mendeley and MoveSmart snapshots retain their checksums, source rights and limitations. Displayed licences come from each admitted source manifest, never from hardcoded labels. The MoveSmart manifest records CC0-1.0 (Zenodo `license.id = cc-zero`, re-checked 2026-11-10); DataCite also lists a "© 2025 The Authors" rights statement, so owner review is required before any commercial reliance. Pseudonymous participant metadata stays private regardless of licence.
- Synthetic `DS-SYNTH-001` data are labeled as demonstration data and are never empirical evidence.
- Unsupported models remain marked as prototypes or unavailable. The app does not produce athlete predictions or injury-risk estimates from unsupported methods.
- Studies, cohorts, plans, runs, evidence, figures, reports and audit history persist in SQLite. Scientific tables and artifacts use Parquet and the configured private filesystem.
- Database integrity checks, verified online backups, isolated restore rehearsals and independent real-data qualification are available from `dynamis_science.app_service`. Qualification uses the qualified Python methods and an optional local R/lme4 reference; without R, the application records an honest blocked state.

## Verify

```powershell
uv run --directory services/science pytest -q
```

## Licence

**Copyright © 2026 Julio Rodriguez. All rights reserved.** This repository is public for portfolio viewing only. No permission is granted to copy, distribute, modify, deploy or otherwise use any part of it without prior written permission. See [LICENSE](LICENSE) for the full terms.
