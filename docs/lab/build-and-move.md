# Build, back up and move to another computer

For the development candidate 2.0.0.dev1. **Nothing here has been released.** Merging, installing over the owner's app and moving real data each need the owner's word.

## What it is built from

| Part | Version | Fixed by |
|---|---|---|
| Python | 3.12 | `services/science/pyproject.toml` |
| Every Python package | exact version and hash | `services/science/uv.lock` |
| DynamisStats | 0.3.1, from this repository | `packages/dynamis-stats` |
| Packager | PyInstaller 6.22.3, Inno Setup 6 | `packaging/DynamisScience.spec`, `packaging/DynamisScience.iss` |
| R 4.6.2 and Julia 1.13.5 | optional, never bundled | The methods that need them say so when they are absent |

The Studio page is plain HTML, JavaScript and WebGL. It has no build step and asks nothing of the internet.

## Build

Use a folder outside the repository, with 8 GB free, and a checkout without changes. Inno Setup's `ISCC.exe` must be installed.

```powershell
uv sync --locked --directory services/science
```

```powershell
uv run --directory services/science --locked python scripts/qa_run.py run --issue RES-1083 --scratch-parent D:\ds-build -- pwsh -NoProfile -File scripts/build_windows.ps1
```

The run folder then holds `dist\DynamisScience` (the portable app), `dist\installer` (the setup file) and `packaging-measurements.json`, which names the commit, the versions and the SHA-256 of both programs. The script stops if the source changes while it builds.

`-WithRehearsal` also makes a setup file with its own identity, so that installing it cannot touch an installed app. `.github/workflows/candidate.yml` builds the pushed commit and rehearses first start, use, repair, removal, upgrade from an older build and going back, with synthetic data only.

## Where your work is kept

The program and your work are separate. Removing or replacing the program does not touch either of these.

| Work | Place |
|---|---|
| A Studio workspace | The folder you open. `lab.sqlite3` and `blobs` belong together |
| The research database | `research` inside the private data folder that the app asks for |

## Back up

Close the app first. Run these from `services/science`.

```powershell
uv run --locked python -m scripts.sqlite_recovery lab-backup --workspace D:\MyWorkspace --destination D:\Backups\workspace.dsbackup
```

```powershell
uv run --locked python -m scripts.sqlite_recovery backup --destination D:\Backups\research.dsbackup
```

The second needs `DYNAMISSCIENCE_DATA_ROOT` set to the private data folder. Both check the copy before they report success. The desktop app has the same two actions in its menu.

## Move to another computer

1. On the old computer, back up as above. Note the SHA-256 that the command prints. Keep the old computer unchanged until step 6 is done.
2. Copy the setup file or the portable ZIP, `SHA256SUMS.txt` and the backups. Backups hold private data: use an encrypted drive.
3. On the new computer, check each file with `Get-FileHash` against the recorded values. The app is not signed, so Windows will warn about an unknown publisher.
4. Install, or unpack the ZIP into a short path. No administrator rights are needed. It works without a network.
5. Restore into **new, empty folders**. Never restore over an existing workspace.

```powershell
uv run --locked python -m scripts.sqlite_recovery lab-restore --backup D:\Backups\workspace.dsbackup --destination-root D:\MyWorkspace
```

```powershell
uv run --locked python -m scripts.sqlite_recovery restore --backup D:\Backups\research.dsbackup --destination-root D:\MyData
```

6. Open the workspace. Replay a saved result: it must come back with the same identity. If it does not, stop and keep the old computer in use.
7. Install R and Julia only if you use the methods that need them, and point to them as [README.md](README.md) describes.

To go back, remove the new program, install the earlier setup file and restore the backup that was made before the upgrade into a new folder.

**Not tested yet:** a disconnected computer that is not a developer's, a physical second screen, and moving the owner's real database. Each needs the owner.

## Order for merging

Each pull request contains the ones before it. Merge in this order, wait for green checks on the exact commit each time, and stop at the first red one.

12 → 13 → 19 → 14 → 15 → 16 → 17 → 18 → 20 → 21 → 22 → 23 → 24 → 25 → 26

Use merge commits. Squashing would rewrite the commits that the next pull request stands on. Before 26, build again from its exact commit and compare the versions with this page.
