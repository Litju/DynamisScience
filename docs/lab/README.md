# DynamisScience lab

A standalone Windows workbench for one question: **what is likely to happen to these athletes' test results if we train this way?** It builds a model per athlete (the Twin lab), compares training plans for one athlete, any group, a position, a role or a body-mass band (the Scenario lab), and looks ahead to a date, such as a match (the Simulation lab).

This is the first deep slice of the refoundation (RES-966). It replaces the interface direction of RES-754 to RES-761, not the earlier science, which stays in the repository and still runs as `python -m dynamis_science.desktop`.

| Read | For |
|---|---|
| [methods.md](methods.md) | Every method: maths, assumptions, checks, measured reliability, refusals, and what is not built |
| [evidence.md](evidence.md) | What staff ask in high-performance sport, the numbers behind the synthetic squad, claims to avoid |
| [evidence-methods.md](evidence-methods.md) | The literature on response models, twins, uncertainty, datasets and software |
| [preservation.md](preservation.md) | What happened to each earlier branch, issue and component |
| [concept/index.html](concept/index.html) | The clickable design, on synthetic data |

## Run it

```powershell
uv sync --locked --directory services/science
cd services/science
.venv\Scripts\python -m dynamis_science.lab.ui D:\DynamisLab
```

The folder is the workspace: every dataset, model and result lives in it. Without a folder the app asks for one and remembers it. "Add a synthetic football squad" on the Data page gives 23 invented players to try it with. The same work is available from the command line: `python -m dynamis_science.lab --help`.

## Storage rule

This device has little room on its system disk, so these rules apply to every task, issue and run:

1. Work on **D:**. Workspaces, environments, caches, temporary files and evidence go there. Set `TEMP` and `TMP` to a folder on D: before long runs.
2. Keep **at least 14 GB free on C:**. Check both disks before and after heavy work. If C: is below 14 GB, write nothing to it and tell the owner.
3. Delete only what the run itself created. Anything else needs the owner's yes, after looking at what it holds.
4. The app never picks a folder on its own. It shows where the workspace is and how much room is left, and warns below 2 GB.

## Decisions

**1. Keep Python, Qt and the installed scientific stack.** NumPy, SciPy, Polars, Qt Widgets and pyqtgraph already cover the slice; no dependency was added. Previews of a 23-athlete squad take about 50 ms, so dragging a day updates the picture while the hand moves. Rejected: a web or Electron shell (a second runtime for no gain), PyMC (adds about 60 MB and a compiler step; the model has a closed form given three grid parameters), a rewrite in another language (would discard qualified science). Revisit when a needed model has no closed form or low-dimensional integral.

**2. New package beside the old one.** `dynamis_science/lab` does not import the old application, and the old application does not import it. Either can be removed or rolled back alone.

**3. One door to the numbers.** `Lab.call(capability, request, actor)` is the only way to compute or save. The window, the command line and the assistant send the same typed requests, so the same question gives the same answer from each.

**4. The interface is one time axis plus "who".** Three directions were compared before drawing screens:

| Direction | Good at | Why not chosen |
|---|---|---|
| Notebook of analysis steps | Transparency, long studies | Staff must know the method first; comparing plans means scrolling between cells |
| Graph of connected models | Explaining structure | Shows the machinery, not the decision; poor with a squad |
| **One time axis: past tests, drag future days, compare plans** | Planning, comparing, seeing uncertainty grow | Chosen. Long studies still need the Evidence page |

The owner then asked for named twin, scenario and simulation labs that work for individuals, groups, positions, roles, body weight and match days. The structure became: *Questions* (what staff ask, ready to run), *Twin lab*, *Scenario lab*, *Simulation lab*, *Evidence*, with one bar above them that says who, which outcome and which day.

**5. The assistant proposes, a person decides.** It is a small rule-based planner, not a language model: no paid call, no data leaves the computer. It turns a sentence into typed steps and shows them. *Run* saves the results under the actor "assistant"; *Edit as my plan* turns them into the person's own; *Discard* leaves nothing behind. It refuses injury, medical, readiness and "optimal plan" questions. Everything it can do can also be done by hand.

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
| `ui/` | The native window |
| `qualify.py`, `synthetic.py` | Reliability studies and the invented squad |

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
| 3 | With no true effect, the app does not claim one | `qualification.json`, `qualification-squad.json` |
| 4 | Intervals contain the truth about as often as they say | same |
| 5 | Any athlete, position, role, body-mass band or hand-picked set can be planned for and compared | `test_lab_squad.py`, `test_lab_ui.py` |
| 6 | The window shows the engine's numbers | `test_the_page_shows_the_numbers_of_the_engine` |
| 7 | Out-of-range plans are refused until accepted, and consent does not carry over to another plan | `test_beyond_recorded_loads_is_refused_until_accepted` |
| 8 | By hand and through the assistant give the same request | `test_the_assistant_proposes_and_the_person_decides` |
| 9 | Saved results recompute to the same numbers; damage is detected | `test_saved_results_can_be_recomputed_and_checked`, `test_lab_workspace.py` |
| 10 | Keyboard, small windows, dark mode, named controls | `test_lab_ui.py` |
| 11 | **Owner accepts the product** | Open. No test can replace it |
| 12 | **Works on the owner's real data** | Open. Everything so far uses synthetic data |

```powershell
cd services/science
.venv\Scripts\python -m pytest tests/test_lab_model.py tests/test_lab_workspace.py tests/test_lab_squad.py tests/test_lab_pool.py tests/test_lab_ui.py
```
