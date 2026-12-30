# What was kept

Nothing was deleted, reset, rebased or force-pushed. Every earlier branch and draft pull request stands as it was on 23 December 2026.

## Branches

| Branch | Commit | State | Decision |
|---|---|---|---|
| `main` | 4a4be76 | Release line | Untouched |
| `codex/res-613-athlete-selection` | f8a9626 | Not merged | Kept. Its selection rules inform "who" in the lab |
| `codex/res-621-research-workflow`, `res-644-persistent-workspace`, `res-647-longitudinal-research` | 9b9c204, 2bdf638, 46c9d0c | Earlier science and review work | Kept |
| `res-620-analysis-workbench` | d47ca8f | Merged | Done |
| `codex/res-722-reconciliation` | 2c911f5 | Reconciled science and earlier interface | **Base of the lab branch.** Science kept, interface direction rejected |
| `codex/res-755` … `res-759`, `res-761` | c99d763, c14e307, 1ead67e, 0f51885, 6c03164, c3dd70d | Draft pull requests of the rejected interface | Kept as drafts; not merged |
| `codex/res-760-native-qualification` | e59e01f | Installer and interface qualification | Kept. Commits 76dfa56 and e59e01f (installer provenance, installer smoke test) are candidates to reuse in the Windows qualification |
| `res-966-science-lab-refoundation` | this work | Lab | Local commits on the base above |

The uncommitted change to `data/synthetic/generator_manifest.json` in the owner's checkout was left alone.

## Components

| Component | Decision |
|---|---|
| Methods, plans, runs, provenance and reports of the research workstation | Kept and runnable. Move into the lab one method at a time, each with its own qualification |
| Dataset admission, rights and quality control | Kept. The lab has a lighter import; joining the two is a data-studio issue |
| N-of-1, randomised onset and series of experiments | Kept. Planned link: a lab plan becomes a registered experiment |
| Performance OS screens (squad command, athlete page, planning board) | Kept in the old application; superseded as product direction |
| Interface transformation of RES-722 and RES-754 to RES-761 | Superseded by the lab. Its accessibility and scaling checks were reused as requirements |
| Private data folder | Never written by the lab |

## Going back

The lab is one package (`services/science/dynamis_science/lab`), its tests and this folder. No earlier file depends on it. Its workspaces are separate folders, so no existing database was migrated.
