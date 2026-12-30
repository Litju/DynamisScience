"""PyInstaller entry point for the native GUI and its hidden worker mode."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _database_smoke(data_root: str, response_path: str) -> int:
    os.environ["DYNAMISSCIENCE_DATA_ROOT"] = data_root
    from dynamis_science.desktop.services import DynamisAppService

    try:
        service = DynamisAppService()
        verification = service.verify_research_database()
        backup = service.backup_research_database()
        restore = service.rehearse_research_restore(backup["path"])
        result = {"verification": verification, "backup": backup, "restore": restore}
    except Exception as error:
        result = {"type": type(error).__name__, "message": str(error)}
        Path(response_path).write_text(json.dumps(result), encoding="utf-8")
        return 1
    Path(response_path).write_text(
        json.dumps(result, sort_keys=True, default=str), encoding="utf-8"
    )
    return 0


def _lab_provenance_smoke(response_path: str) -> int:
    from dynamis_science.lab.lab import environment

    try:
        result = environment()
    except Exception as error:
        Path(response_path).write_text(json.dumps({"type": type(error).__name__, "message": str(error)}), encoding="utf-8")
        return 1
    Path(response_path).write_text(json.dumps(result, sort_keys=True), encoding="utf-8")
    return 0


def _lab_recovery_smoke(folder: str, response: str) -> int:
    """Exercise the installed registry, agent, archived blobs and replay with invented data."""
    from dynamis_science.lab.lab import Lab
    from scripts.sqlite_recovery import backup_workspace, restore_workspace

    root = Path(folder)
    root.mkdir(parents=True, exist_ok=False)
    source = root / "synthetic.csv"
    source.write_text("grip\n10\n20\n30\n", encoding="ascii")
    lab = Lab(root / "lab")
    sheet = lab.call("add_sheet", dict(name="Fixture", path=str(source), origin="SYNTHETIC",
                                      columns=dict(grip=dict(type="number", unit="N"))))
    proposal = lab.look("plan_question", dict(sheet=sheet["digest"], question="Describe grip"))
    result = lab.execute_review(proposal["review"])
    if result != lab.call("analyse", proposal["review"]["inputs"]):
        raise RuntimeError("Manual and agent results differ")
    table = result["tables"][0]
    if table["rows"][0][table["head"].index("Mean")] != 20:
        raise RuntimeError("Incorrect synthetic mean")
    # The same prepared measurements exercise two distinct analysis contracts.
    windows = root / "prepared.csv"
    windows.write_text("person,protocol,t,trial,force\nA,v1,0,1,0\nA,v1,1,1,2\nA,v1,3,1,6\n", encoding="ascii")
    prepared = lab.call("add_sheet", dict(name="Prepared", path=str(windows), origin="SYNTHETIC", columns=dict(
        person=dict(type="category", role="subject"), protocol=dict(type="category", role="protocol"),
        t=dict(type="number", role="time", unit="s"), trial=dict(type="integer", role="trial"),
        force=dict(type="number", role="outcome", unit="N"))))
    records = {}
    for question, expected, index in (("Compare visits for strength force", 6, 1),
                                      ("Processed trace of force maximum gap 2 seconds", 9, 8)):
        review = lab.look("plan_question", dict(sheet=prepared["digest"], question=question))["review"]
        answer = lab.execute_review(review)
        if answer != lab.call("analyse", review["inputs"]) or abs(answer["tables"][0]["rows"][0][index] - expected) > 1e-8:
            raise RuntimeError("Domain result differs from the analytic reference")
        records[answer["method"]] = answer["digest"]
    archive = root / "fixture.dsbackup"
    receipt = backup_workspace(root / "lab", archive, "lab")
    (root / "lab").rename(root / "offline")
    source.rename(root / "original.csv")
    windows.rename(root / "original-windows.csv")
    restore_workspace(archive, root / "restored", "lab")
    replay = Lab(root / "restored").call("replay", dict(digest=result["digest"]))
    if not replay["matches"] or not replay["same_code"]:
        raise RuntimeError("Restored replay failed")
    for record in records.values():
        if not Lab(root / "restored").call("replay", dict(digest=record))["matches"]:
            raise RuntimeError("Domain replay differs after restore")
    Path(response).write_text(json.dumps(dict(domains=records, provider=result["providers"], replay=replay["matches"],
                                              result=result["digest"], archive=receipt["sha256"])), encoding="utf-8")
    return 0


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--lab-recovery-smoke":
        try:
            return _lab_recovery_smoke(sys.argv[2], sys.argv[3])
        except Exception as exc:
            # Windowless builds otherwise wait for a modal crash dialog in CI.
            # Keep only code locations. Never expose arguments, paths or values.
            import traceback

            frames = [[frame.f_code.co_name, line] for frame,line in traceback.walk_tb(exc.__traceback__)]
            try:
                with Path(sys.argv[3]+".failure.json").open("x", encoding="utf-8") as failure:
                    json.dump(dict(error=type(exc).__name__, frames=frames),failure)
            except OSError:
                pass
            return 1
    if len(sys.argv) == 5 and sys.argv[1] in ("--lab-backup", "--lab-restore"):
        from scripts.sqlite_recovery import backup_workspace, restore_workspace
        action = backup_workspace if sys.argv[1] == "--lab-backup" else restore_workspace
        report = Path(sys.argv[4])
        with report.open("x", encoding="utf-8") as output:
            json.dump(action(Path(sys.argv[2]), Path(sys.argv[3]), "lab"), output)
        return 0
    if len(sys.argv) > 2 and sys.argv[1] == "--qualification-walkthrough":
        import runpy
        sys.argv = ["res647_walkthrough", *sys.argv[2:]]
        runpy.run_module("scripts.res647_walkthrough", run_name="__main__")
        return 0
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        from dynamis_science.desktop.worker import run_files

        return run_files(sys.argv[2], sys.argv[3])
    if len(sys.argv) == 4 and sys.argv[1] == "--database-smoke":
        return _database_smoke(sys.argv[2], sys.argv[3])
    if len(sys.argv) == 3 and sys.argv[1] == "--lab-provenance-smoke":
        return _lab_provenance_smoke(sys.argv[2])
    if len(sys.argv) > 1 and sys.argv[1] == "--studio":
        from dynamis_science.lab.studio.__main__ import main as studio_main

        if len(sys.argv) == 2:  # started from the Start menu
            from dynamis_science.desktop.__main__ import chosen_root

            root = chosen_root()
            if root is None:
                return 0
            sys.argv.append(str(root / "lab"))
        return studio_main(sys.argv[2:])
    from dynamis_science.desktop.__main__ import main as desktop_main

    return desktop_main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
