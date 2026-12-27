# DynamisScience · Standalone engineering record

**Exploratory source build.** The first study links an asynchronous synthetic measurement stream to a latent process and then to a model-conditional pulse comparison. A separate simulated crossover estimates a randomized contrast. It does not train the twin or establish that mechanical impulse changes long-term performance. No private data or live peers are involved.

## Standalone research build · 2.0.0.dev1

The Studio and native catalogue remain available. Preserve every historical withdrawal. The qualification directory beside the local installer records the exact source commit, original Git tree, hashes and observed test outcomes. Only the checks on that specific revision apply to that installer. Earlier results below remain scoped to their named revisions.

* Use **Sheet** to import and type a revision. For **Align sampled signals**, choose a participant and trial. Set time and knowledge in seconds with one observation per row. Supply a signed correction to the second clock. Positions in Numbers refer to that revision. Do not use interpolated values before both source readings are available.
* **Statistics** supports repeated agreement, known-heterogeneity synthesis, fixed-stratum contrasts, common-grid functional PCA, conditional exposure filtering and smooth growth curves. Check [synthetic recovery and failures](v2-conditional-qualification.md) before interpreting results. The growth option needs local R with mgcv. The Gaussian REML model uses a cubic regression spline and [random participant intercepts](https://stat.ethz.ch/R-manual/R-devel/library/mgcv/html/random.effects.html). The [population curve](https://stat.ethz.ch/R-manual/R-devel/library/mgcv/html/predict.gam.html) excludes participant intercepts. Pointwise intervals use approximate smoothing uncertainty. Residual correlation above 0.3 in magnitude or a basis shift above 0.25 residual SD suppresses intervals. These thresholds are exploratory diagnostics.
* Add computed analyses to a **Research workflow** with a question and optional handoff notes. Edit a step, calculate the replacement and apply it in place. Run a manual preview or request local data and methods review. Inspect the proposed inputs, exclusions and cautions before approval. A change needs fresh review. History supports replay, forking and evidence export. Local checks carry no independent authority.
* From the service environment use `python -m dynamis_science.lab WORKSPACE review_workflow @plan.json`. Inspect the returned JSON before submitting it to `execute_workflow_review @review.json`. The CLI and Studio use the same review and stale-input checks.
* **Scenarios** separates the uncapped sensitivity count from the count selected under an upper 95th percentile cap across all nonnegative correlations. The model permits excursions above the cap. Keep these synthetic comparisons out of training prescriptions.

The supported slices do not establish full specification coverage. Open work includes general adjudication and synchronization across device families, nonlinear and irregular multivariate recovery, qualified causal estimands, prospective twin calibration, coupled strategic adaptation and multifidelity validation. The ordered sheet workflow does not yet compose every native capability. No practitioner, empirical, independent review or distribution gate follows from a local run.

## Historical local checkpoint · 2.0.0.dev1

The tested application code for this checkpoint was `1f311414c10e54af9c19b42b154f83c2ca8318cb`, tree `1b184208b3bc4b4d32b65163f61626a26b0ca0be`. The owner-modified generator manifest stayed outside the commits. Use the [predecessor receipts](v2-stack.tsv) for local branch ancestry. Remote CI on the previous drafts does not cover these local changes.

* **Verified in focused tests.** 18 cases in test_research_v2, test_studio_entry and test_studio_study passed, including the prespecified reference study, CLI and reviewed proposal identity, historical replay, failed event rollback and launcher mocks. A separate 12-case Lab recovery and export selection passed. A ten-case preview selection including the HTTP sheet journey overlaps these suites.
* **Synthetic evidence.** P07, seed 7031, day 17, both channels, four-pulse limit and fixed-design correlation sensitivity produced `964ef7cca46e5847d15d01122e548beca97d60381c34553fcbe3e1ba5d38aaf0`. The Studio service preview matched the frozen result. Every ZIP member listed in the manifest matched its SHA-256. A separate private Lab backup restored with the original workspace moved aside and replay matched. Use the backup for restoration. Treat the ZIP as evidence. Measured source files require separate access.
* **Partial earlier regression.** At `0701537a175c7dbb5af22d0cf1a69f3be18722bf`, five serial groups of six test files passed 70, 68, 111, 83 and 207 cases. The sixth was interrupted when free space on C fell below 15 GiB. Exclude the partial batch. D held over 37 GiB free. Both pinned workers were present. The previous 539 passes predate the extended preview checks. Rerun the entire suite, including Julia projections and squad saves, before promotion.
* **Still open.** Heavy regression and installer generation require restored disk headroom. Cooperative cancellation depends on computation checkpoints. Native DPI, motion, graphics fallback, the installed lifecycle, exact-head CI, private coverage, full workflow editing, disjoint empirical validation, independent review and owner acceptance remain open. No Windows release candidate or distribution approval is attached to this checkpoint.

## Desktop and scientific tools

Launch the restored interactive Studio. Open **Twin study** or type “synthetic twin study” in **Ask**. Select a synthetic participant, time cutoff and channels. Compare the forecast with the observed tracks, inspect the separate crossover and check correlation sensitivity in **Scenarios**. Freeze, reopen and replay the exact revision. A change creates a new preview. The synthetic participant streams and crossover are independent simulations even when labels match.

The Studio shell, palette, navigation, components and interactive 3D environment remain the design authority. Keep the existing desktop available for its historical workflows.

From the checkout root with the matching environment, run the synthetic qualification without opening a workspace.

~~~powershell
$env:PYTHONPATH="$PWD/packages/dynamis-stats/src;$PWD/services/science"
$python="$PWD/services/science/.venv/Scripts/python.exe"
& $python -m scripts.qualify_research
~~~

The CLI command `python -m dynamis_science.lab WORKSPACE research '{}'` saves the default study. Use `replay` with the saved digest.

## Acceptance matrix

| Work | Evidence at this checkpoint | Limits and remaining gates |
|---|---|---|
| V1 #12, #13, #19, #14 | Git ancestry checked. Current source has Arrow and JSON worker control, 40 legacy registrations and source permissions | Full method audit, rights and historical qualification remain open |
| V1 #15–17 | Preserve existing panel, joint, scenario and UX results | Prior reported misses 7/11 panel and 4/12 joint include group multiplicity, informative absence, asynchronous data and weak covariance. Optimization missed 2/5 including saturation and omitted fatigue. Below-usual missed 11/12 and stays withdrawn. No new method supersedes those gates |
| V1 #18 | Five damaged history or trigger cases reproduced before repair. Ten recovery tests passed afterward including offline replay | Format 1 requires the canonical SQLite schema. Other schema variants require explicit migration review. Independent installed lifecycle and owner acceptance open |
| A #20 | DynamisStats opt-in registry, known-SE independent normal synthesis with fixed tau, Gaussian log density. Analytical precision and density tests | No dependent studies, automatic bias assessment, estimated tau, new reliability or multivariate qualification |
| B #21 | 16-person randomized AB/BA, fixed normal prior, known contrast error and heterogeneity. Conditional Gaussian reference and refusal tests | Complete adherence, no period effects or carryover. This synthetic protocol is generated before conduct. No external registration, propensity adjustment, longitudinal g-methods or MCMC diagnostics |
| C #22 | Immutable synthetic records, event and knowledge time, units, vertical frame, duplicate refusal, original sample times and trapezoidal impulse | No general raw-device admission, anti-aliasing, curve registration, functional PCA or simultaneous testing |
| D #23 | Exact scalar stationary Gaussian transition, independent force and velocity errors, batch covariance oracle, stale refusal and next-day predictive interval | Fixed slopes, noise and five-day decay. No learned physiology, intervention response, smoothing, correlated errors, nonlinear identification or empirical validation |
| E #24 | Analytic half-sine vs sampled integral, correlated Gaussian session pulses, exhaustive count frontier, lowest decile mean and separate confirmation stream | One through six pulses. No calibrated physical solver, surrogate, chronic coupling, schedule recommendation or global sensitivity qualification |
| F #25 | Existing desktop and Lab navigation preserved. Study service, saved protocol, CLI replay and ZIP retained | Synthetic study integrated in Studio. General workflow editing, practitioner testing and full parity remain open |
| G | Integrated parity checks distinguish CLI, assistant and manual event actors. [Prespecified protocol](v2-protocol.md) at f6582e3 and [repeated summary](v2-synthetic.json). See test_research_v2.py and scripts/qualify_research.py | Source evidence only. Independent review, empirical calibration and disconnected installation remain blocked |

All four forecast variants used 640 outcomes from 128 unseen simulated individuals. The combined model's RMSE was 18.76 N, versus 18.81 N with force alone, 21.64 N for last force and 22.33 N for historical mean. Combined interval coverage was 607/640 with mean width 73.08 N. The paired difference in negative log density was −0.00299 with SE 0.00233. There is no clear velocity benefit. The crossover posterior mean bias was −0.0135 N and 121/128 intervals covered 5 N. These checks use the assumed generator and fixed coefficients. They do not measure generalization to athletes.

## Compute and release decisions

The exact Gaussian transition needs no time discretization. Conditional Gaussian inference needs no sampling and enumeration covers all six feasible counts. SciML, ModelingToolkit and SciMLSensitivity remain candidates for identifiable nonlinear models with solver convergence studies. Turing requires a nonconjugate benchmark with chain and calibration diagnostics. JuMP requires a larger constrained schedule benchmark. R mixed models and GAMs need independent design and missingness checks. These are scope decisions, with no comparative runtime claim or new dependency download.

[Source receipts](v2-stack.tsv) list each predecessor. These are local branch heads. Verify the final qualification commit and tree separately before promotion. No approval or release. Preserve RES-587, RES-986, RES-999 and RES-977. Require independent science and code review, rights-approved data, clean offline upgrade, repair, rollback, removal and owner walkthrough before acceptance.

## Resource incident

During the local M5 regression and a second compatibility run, C free space dropped from approximately 15.56 to 13.94 decimal GB despite D-based temporary paths. Both were interrupted and C recovered to 15.56 GB. D stayed above 41 GB at the checks. Cause unconfirmed. Neither local suite is a pass. Require additional C headroom before heavy local qualification and run suites serially. A synthetic installer rehearsal on GitHub cannot replace a disconnected Windows machine.
