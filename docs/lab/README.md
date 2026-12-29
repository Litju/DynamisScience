# DynamisScience lab

A local workbench for prepared human-performance measurements. Start with a sheet or a question. A synthetic squad is one example. Use the native window for manual mapping, spreadsheets, programme analysis, record history and export. The Studio provides typed sheets and SQL, statistics, fitted models, hypothetical plans, experiments and evidence. The earlier research desktop remains available with `python -m dynamis_science.desktop`.

To reproduce a result, keep the sheet revision, units, protocol and method request. Review the provider, diagnostics, omissions and limits before interpreting intervals. Model draws describe uncertainty conditional on the model. They cannot establish that an intervention will work. The below-usual probability is withdrawn. Joint outcomes require matched dates, and unsupported group comparisons and correlation estimates are withheld.

| Read | For |
|---|---|
| [methods.md](methods.md) | Every method: maths, assumptions, checks, measured reliability, refusals, and what is not built |
| [evidence.md](evidence.md) | What staff ask in high-performance sport, the numbers behind the synthetic squad, claims to avoid |
| [evidence-methods.md](evidence-methods.md) | The literature on response models, twins, uncertainty, datasets and software |
| [preservation.md](preservation.md) | What happened to each earlier branch, issue and component |
| [use-cases.md](use-cases.md) | The questions performance staff ask, and what the lab does about each |
| [robustness.md](robustness.md) | Every failed check, whether it repeats, and what the app refuses or warns about |
| [build-and-move.md](build-and-move.md) | Building, backing up, moving to another computer, and the merge order |
| [acceptance-matrix.md](acceptance-matrix.md) | The 58 open issues: where each one is built, how it is checked, and what it still needs |
| [design.md](design.md) | The design language: colour, type, and the rules every chart follows |
| [concept/index.html](concept/index.html) | The first mock-up, with an invented squad; opens in a browser, nothing to install |

## Run it

```powershell
uv sync --locked --directory services/science
cd services/science
.venv\Scripts\python -m dynamis_science.lab.studio D:\DynamisLab
```

This opens the **studio**, the current design. The first screen brings in your files or a sample squad. The earlier window still runs with `dynamis_science.lab.ui` and the same folder; it is needed for programme analysis, matching columns by hand, spreadsheet files, record history and export.

The folder is the workspace: every dataset, model and result lives in it. Without a folder the earlier window asks for one and remembers it. The same work is available from the command line: `python -m dynamis_science.lab --help`.

### Julia and R

Both are optional. The app looks for them on the path; a fixed place can be given:

```powershell
$env:DYNAMIS_R = "C:\path\to\R\bin\Rscript.exe"
$env:DYNAMIS_JULIA = "D:\path\to\julia\bin\julia.exe"
$env:DYNAMIS_JULIA_DEPOT = "D:\path\to\julia-depot"
```

Checked with R 4.6.2 (package `nlme`, part of every R installation) and Julia 1.13.5 (standard library only).

## Storage rule

This device has little room on its system disk, so these rules apply to every task, issue and run:

1. Work on **D:**. Workspaces, environments, caches, temporary files and evidence go there. Set `TEMP` and `TMP` to a folder on D: before long runs.
2. Keep **at least 15 GB free on C:** (target 20) and aim for 20 GB on D:. Check both disks before and after heavy work. Below 15 GB on C:, write nothing to it and tell the owner.
3. Delete only what the run itself created. Anything else needs the owner's yes, after looking at what it holds.
4. The app never picks a folder on its own. It shows where the workspace is and how much room is left, and warns below 2 GB.

## Decisions

**1. Keep Python as the application, and add Julia and R as bounded workers.** Julia is for modelling and simulation, R for statistics and independent checks. A worker is one process for one job: it starts when a method needs it, has a time and memory limit, gets numbers and group codes only, and is gone before the call returns. There is no server and nothing runs in the background. Without Julia or R the app still works, and says which methods are off.

*Earlier decision, kept for the record:* NumPy, SciPy and Polars cover the slice; no dependency was added. Previews of a 23-athlete squad take about 50 ms, so dragging a day updates the picture while the hand moves. Rejected: Electron (a second runtime), PyMC (adds about 60 MB and a compiler step; the model has a closed form given three grid parameters), a rewrite in another language (would discard qualified science). Revisit when a needed model has no closed form or low-dimensional integral.

**2. New package beside the old one.** `dynamis_science/lab` does not import the old application, and the old application does not import it. Either can be removed or rolled back alone.

**3. One door to the numbers.** `Lab.call(capability, request, actor)` is the only way to compute or save. The window, the command line and the assistant send the same typed requests, so the same question gives the same answer from each.

**4. The interface is one time axis plus "who".** Three directions were compared before drawing screens:

| Direction | Good at | Why not chosen |
|---|---|---|
| Notebook of analysis steps | Transparency, long studies | Staff must know the method first; comparing plans means scrolling between cells |
| Graph of connected models | Explaining structure | Shows the machinery, not the decision; poor with a squad |
| **One time axis: past tests, drag future days, compare plans** | Planning, comparing, seeing uncertainty grow | Chosen. Long studies still need the Evidence page |

The owner then asked for named twin, scenario and simulation labs that work for individuals, groups, positions, roles, body weight and match days. The structure became: *Questions* (what staff ask, ready to run), *Twin lab*, *Scenario lab*, *Simulation lab*, *Evidence*, with one bar above them that says who, which outcome and which day.

The owner then rejected the flat look of the window. The **studio** keeps the structure and changes how it is shown: one stage, one chart, and each chart turns into the next. Depth carries meaning (a solid shape is a distribution, its height is density), and motion shows what changed. It is plain HTML and WebGL2 drawn by the computer's own browser engine, served by Python's standard library to this computer only, through an address that changes on every start. Qt widgets could not draw this without the Quick 3D add-on, a further large download. People, pitches and other sports scenery were tried and rejected: the picture is the statistics.

**5. The assistant proposes, a person decides.** It is a small rule-based planner, not a language model: no paid call, no data leaves the computer. It turns a sentence into typed steps and shows them. *Run* saves the results under the actor "assistant"; *Edit as my plan* turns them into the person's own; *Discard* leaves nothing behind. It refuses injury, medical, readiness and "optimal plan" questions. Everything it can do can also be done by hand.

**6. Places for the other products exist now.** The Connect screen has eleven docks. Four are live from files; seven say *Not connected*. The labs show the matching slot where a plan would be sent or a record brought in. No connection is built (RES-1025).

## How it fits together

```
files ─► data ─► response (one athlete) ─► pool (squad) ─► simulate / squad ─► window, command line, assistant
            └──────────── lab.py: typed requests, limits, history ───────────┘
                          store.py: content-addressed records, never overwritten
```

| Module | Does |
|---|---|
| `data.py` | Reads CSV, TSV, XLSX and Parquet; keeps every rejected row with its reason |
| `response.py` | Fits one athlete, tests forecasts on unseen tests, decides whether training helps |
| `pool.py` | Squad model: athletes borrow strength from each other |
| `simulate.py`, `squad.py` | Plans, groups, rankings, sweeps, sensitivity |
| `lab.py`, `store.py` | Capabilities, limits, cancellation, history, replay, export |
| `guide.py`, `session.py` | Assistant; interface state and the question library |
| `monitor.py`, `availability.py`, `comeback.py` | Answers from the records, without a model |
| `sheets.py` | Tables of any subject and measurement: typed columns, units, steps, revisions, SQL questions |
| `analyse.py` | Eleven statistical methods on a sheet |
| `methods.py`, `engines.py`, `workers/` | Typed methods that run in Julia or R, and the bounded process around them |
| `studio/` | The studio: two pages (squad labs; data and statistics), chart engine, chart and card kit, local server |
| `ui/` | The earlier native window |
| `qualify.py`, `qualify_workers.py`, `synthetic.py` | Reliability studies and the invented squad |

**History.** A record is stored under the hash of its content together with its inputs, settings and the hash of the code that made it. Rebuilding a model adds a revision; it never replaces one. *Recompute and compare* runs a stored result again and reports the largest difference.

**Limits.** A result is *within validated limits*, *exploratory* (outside them, and only after the person asked), or refused with the reason. A blocked plan never shows its number.

## Boundaries

- Standalone. No connector, shared database or remote agent to any other product. The later integration must use a versioned file or message with its own provenance, and starts only after the owner accepts this app (see the deferred milestone in Linear).
- Mechanics and waveform analysis stay where they are. This lab starts from finished test results.
- No injury prediction, medical clearance, readiness score or "best plan".
- "Twin" is the product's name for an athlete's model. In the strict sense used by the US National Academies a digital twin needs automatic data flow and feedback; with files added by hand, "athlete model" is the accurate term, and the text of the app uses it.

## Acceptance of this slice

| # | Must hold | Shown by |
|---|---|---|
| 1 | Files become a dataset; every rejected row has a reason | `test_lab_workspace.py`, `test_lab_ui.py` |
| 2 | Model maths agrees with independent calculations | `test_lab_model.py` |
| 3 | With no true effect, the app does not claim one | `qualification.json`, `qualification-squad.json`, `qualification-joint.json` (fails with four groups) |
| 4 | Intervals contain the truth about as often as they say | same |
| 5 | Any athlete, position, role, body-mass band or hand-picked set can be planned for and compared | `test_lab_squad.py`, `test_lab_ui.py` |
| 6 | The window shows the engine's numbers | `test_the_page_shows_the_numbers_of_the_engine` |
| 7 | Out-of-range plans are refused until accepted, and consent does not carry over to another plan | `test_beyond_recorded_loads_is_refused_until_accepted` |
| 8 | By hand and through the assistant give the same request | `test_the_assistant_proposes_and_the_person_decides` |
| 9 | Saved results recompute to the same numbers; damage is detected | `test_saved_results_can_be_recomputed_and_checked`, `test_lab_workspace.py` |
| 10 | Keyboard, small windows, dark mode, named controls | `test_lab_ui.py` |
| 11 | The studio answers only this computer, may only add saved results, and shows the engine's numbers | `test_lab_studio.py` |
| 12 | A table of any subjects comes in with types and units, is changed in recorded steps, analysed, and taken out | `test_lab_sheets.py`, `test_lab_studio.py` |
| 13 | The statistics agree with R on published datasets and keep their error rates | `test_lab_analyse.py` |
| 14 | A Julia or R job stays inside its limits, can be cancelled and leaves nothing behind | `test_lab_engines.py`, `qualification-workers.json` |
| 15 | **Owner accepts the product** | Open. No test can replace it |
| 16 | **Works on the owner's real data** | Open. Everything so far uses synthetic data |

```powershell
cd services/science
.venv\Scripts\python -m pytest tests/test_lab_model.py tests/test_lab_workspace.py tests/test_lab_squad.py tests/test_lab_pool.py tests/test_lab_ui.py tests/test_lab_monitor.py tests/test_lab_studio.py tests/test_lab_sheets.py tests/test_lab_analyse.py tests/test_lab_engines.py
```

On a computer with 8 GB of memory, run them in at most three parts side by side.
