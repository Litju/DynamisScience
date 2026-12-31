"""Run one disk-bounded QA command and retain its log only until Linear records it."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SERVICE_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = SERVICE_ROOT.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(SERVICE_ROOT))

from dynamis_science.qa_cleanup import (  # noqa: E402
    LOCK_NAME,
    MARKER_NAME,
    RUN_PREFIX,
    QaRunError,
    RunLock,
    reject_links,
    _try_lock,
    _unlock,
    allocate_run_root,
    finalize_purge,
    read_marker,
    pid_is_alive,
    stale_run_roots,
    tree_bytes,
    validate_scratch_parent,
    write_marker,
)

DEFAULT_DATASET_ROOT = Path(r"D:\datasets\DynamisScience")
MIB = 1024 * 1024


def _git(*args: str, cwd: Path | None = None) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=cwd or REPOSITORY_ROOT, text=True, capture_output=True, check=False
    )
    if completed.returncode:
        raise QaRunError(completed.stderr.strip() or f"git {' '.join(args)} failed")
    return completed.stdout.strip()


def _tracked_bytes() -> str:
    """Git filters can hide byte changes, including line-ending changes."""
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=REPOSITORY_ROOT)
    result = hashlib.sha256()
    for name in tracked.split(b"\0"):
        if not name:
            continue
        path = REPOSITORY_ROOT / os.fsdecode(name)
        reject_links(path)
        result.update(name + b"\0")
        if path.exists():
            with path.open("rb") as stream:
                result.update(hashlib.file_digest(stream, "sha256").digest())
        else:
            result.update(b"absent")
    return result.hexdigest()


def _source_state() -> dict[str, Any]:
    changed: dict[str, str] = {}
    status = _git("status", "--porcelain", "--untracked-files=all")
    # -z preserves spaces, Unicode and Git's rename paths without unquoting
    # human-readable porcelain. A rename/copy has a second path record.
    result = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=REPOSITORY_ROOT, capture_output=True, check=False,
    )
    if result.returncode:
        raise QaRunError("Could not enumerate source files")
    records = iter(result.stdout.split(b"\0"))
    for record in records:
        if not record:
            continue
        relative = os.fsdecode(record[3:])
        if b"R" in record[:2] or b"C" in record[:2]:
            next(records, None)
        path = REPOSITORY_ROOT / relative
        if path.is_symlink() or path.is_junction():
            changed[relative] = hashlib.sha256(b"symlink\0" + os.fsencode(os.readlink(path))).hexdigest()
        elif path.is_file():
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(8 * MIB), b""):
                    digest.update(chunk)
            changed[relative] = digest.hexdigest()
    return {
        "head": _git("rev-parse", "HEAD"),
        "tree": _git("rev-parse", "HEAD^{tree}"),
        "tracked_bytes": _tracked_bytes(),
        "status": status,
        "changed_file_sha256": changed,
    }


def _source_receipt(state: dict[str, Any]) -> dict[str, Any]:
    encoded = json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return {"schema": "dynamis-source-state@1", "state": state, "sha256": hashlib.sha256(encoded).hexdigest()}


def source_state_command(args: argparse.Namespace) -> int:
    current = _source_receipt(_source_state())
    if args.receipt:
        try:
            package = json.loads(Path(args.receipt).read_text(encoding="utf-8-sig"))
            receipt = package["source_state_receipt"]
            if receipt != _source_receipt(receipt["state"]):
                raise QaRunError("Package source-state receipt has an invalid fingerprint")
            if package["source_commit"] != receipt["state"]["head"]:
                raise QaRunError("Package commit differs from its source-state receipt")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise QaRunError("Package lacks a valid source-state receipt; rebuild historical packages before verification") from exc
        if receipt != current:
            raise QaRunError("Package source state differs from the current checkout; rebuild before verification")
    print(json.dumps(current, sort_keys=True))
    return 0


def _worktree_snapshot() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    blocks = _git("worktree", "list", "--porcelain").split("\n\n")
    for block in blocks:
        fields: dict[str, str] = {}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            fields[key] = value
        path = fields.get("worktree")
        if not path:
            continue
        entry: dict[str, Any] = {
            "path": path,
            "head": fields.get("HEAD"),
            "branch": fields.get("branch"),
            "locked": fields.get("locked"),
            "primary": Path(path).resolve() == REPOSITORY_ROOT.resolve(),
            "detached": "detached" in fields,
        }
        if Path(path).is_dir():
            result = subprocess.run(
                ["git", "-C", path, "status", "--porcelain", "--untracked-files=all"],
                text=True,
                capture_output=True,
                check=False,
            )
            entry["status"] = "clean" if result.returncode == 0 and not result.stdout.strip() else "dirty-or-unknown"
        else:
            entry["status"] = "missing"
        # Worktrees not created and registered by this run are intentionally retained.
        entry["cleanup"] = "retained: not created by this run"
        records.append(entry)
    return records


def _cleanup_run_created_worktrees(
    before: list[dict[str, Any]], after: list[dict[str, Any]], run_root: Path
) -> list[dict[str, str]]:
    """Remove only clean, unlocked worktrees created beneath this run's scratch root."""
    known_paths = {str(Path(item["path"]).resolve()) for item in before if item.get("path")}
    actions: list[dict[str, str]] = []
    for item in after:
        raw_path = item.get("path")
        if not raw_path:
            continue
        path = Path(raw_path).resolve(strict=False)
        if str(path) in known_paths:
            continue
        record = {"path": str(path)}
        if not path.is_relative_to(run_root.resolve()):
            record["action"] = "retained: outside this run's owned scratch"
        elif item.get("primary"):
            record["action"] = "retained: primary repository worktree"
        elif item.get("locked") is not None:
            record["action"] = "retained: Git reports a lock"
        elif item.get("status") != "clean":
            record["action"] = "retained: dirty or unknown status"
        else:
            completed = subprocess.run(
                ["git", "-C", str(REPOSITORY_ROOT), "worktree", "remove", str(path)],
                cwd=REPOSITORY_ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            if completed.returncode == 0:
                record["action"] = "removed: clean run-created worktree via git worktree remove"
            else:
                reason = completed.stderr.strip() or f"git exited {completed.returncode}"
                record["action"] = f"retained: Git refused worktree removal ({reason})"
        actions.append(record)
    return actions


def _hash_tree(root: Path) -> tuple[int, int, str]:
    file_count = 0
    byte_count = 0
    aggregate = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or path.is_junction():
            raise QaRunError(f"Research source contains a symbolic link: {path}")
        if path.is_dir():
            aggregate.update(("dir:" + path.relative_to(root).as_posix() + "\0").encode())
            continue
        if not path.is_file():
            raise QaRunError("Unsupported data entry")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(8 * MIB), b""):
                digest.update(chunk)
        size = path.stat().st_size
        relative = path.relative_to(root).as_posix()
        aggregate.update(f"{relative}\0{size}\0{digest.hexdigest()}\n".encode("utf-8"))
        file_count += 1
        byte_count += size
    return file_count, byte_count, aggregate.hexdigest()


def _copy_source(source: Path, destination: Path) -> dict[str, Any]:
    if not source.is_dir() or source.is_symlink():
        raise QaRunError("The authorized test source root is missing or unsafe.")
    if tree_bytes(source) > shutil.disk_usage(destination.parent).free:
        raise QaRunError("Insufficient free space for one disposable research source copy.")
    _copy_tree_contents(source, destination)
    source_count, source_bytes, source_hash = _hash_tree(source)
    copy_count, copy_bytes, copy_hash = _hash_tree(destination)
    if (source_count, source_bytes, source_hash) != (copy_count, copy_bytes, copy_hash):
        raise QaRunError("Disposable research source copy failed full file-hash verification.")
    return {"file_count": source_count, "bytes": source_bytes, "tree_sha256": source_hash}


def _copy_tree_contents(source: Path, destination: Path) -> None:
    """Copy files into a writable disposable tree without cloning source attributes."""
    destination.mkdir()
    for source_entry in source.iterdir():
        if source_entry.is_symlink() or source_entry.is_junction():
            raise QaRunError(f"Research source contains a symbolic link: {source_entry}")
        target = destination / source_entry.name
        if source_entry.is_dir():
            _copy_tree_contents(source_entry, target)
        elif source_entry.is_file():
            shutil.copyfile(source_entry, target)
        else:
            raise QaRunError(f"Research source contains an unsupported entry: {source_entry}")


def _terminate_tree(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except OSError:
            process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _command_with_pytest_scratch(command: list[str], run_root: Path) -> list[str]:
    if any(Path(item).name.lower() in {"pytest", "pytest.exe"} for item in command):
        if any(item.startswith(("--basetemp", "cache_dir=", "-ocache_dir", "--override-ini")) for item in command):
            raise QaRunError("The guard owns pytest scratch paths")
        command = [*command, "--basetemp", str(run_root / "pytest-basetemp"),
                   "-o", f"cache_dir={run_root / 'pytest-cache'}"]
    return command


def _pytest_summary(log_path: Path) -> dict[str, int] | None:
    if not log_path.is_file():
        return None
    with log_path.open("rb") as stream:
        stream.seek(max(0, log_path.stat().st_size - 16384))
        text = stream.read().decode("utf-8", errors="replace")
    summary: dict[str, int] = {}
    for key in ("passed", "failed", "skipped", "errors", "xfailed", "xpassed", "deselected"):
        matches = re.findall(rf"\b(\d+)\s+{key}\b", text)
        if matches:
            summary[key] = int(matches[-1])
    return summary or None


LOCAL_ROOT = Path("D:/projects/DynamisScience-lab")
LOCAL_SCRATCH = Path("D:/Dynamis/qa")
GIB = 1024**3


def preflight(args: argparse.Namespace) -> Path:
    if os.name != "nt":
        raise QaRunError("Bounded process jobs require Windows")
    if min(args.timeout_seconds, args.max_scratch_mib, args.min_free_mib,
           args.memory_mib, args.processes) <= 0:
        raise QaRunError("Resource limits must be positive")
    scratch = Path(args.scratch_parent)
    reject_links(scratch)
    reject_links(args.dataset_root)
    if args.hosted:
        if (os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
                or os.getenv("GITHUB_REPOSITORY") != "Litju/DynamisScience"
                or REPOSITORY_ROOT != Path(os.environ["GITHUB_WORKSPACE"]).resolve()
                or not scratch.resolve().is_relative_to(Path(os.environ["RUNNER_TEMP"]).resolve())
                or args.copy_source or _git("rev-parse", "HEAD") != os.environ["GITHUB_SHA"]):
            raise QaRunError("Hosted profile requires an exact synthetic GitHub checkout")
        args.min_free_mib = max(4096, args.min_free_mib)
        lease = Path(os.environ["RUNNER_TEMP"])
    else:
        if Path(args.dataset_root).resolve() != DEFAULT_DATASET_ROOT:
            raise QaRunError("Local protection requires the canonical dataset root")
        if REPOSITORY_ROOT != LOCAL_ROOT or scratch.resolve() != LOCAL_SCRATCH:
            raise QaRunError("Wrong checkout or scratch location")
        args.min_free_mib = max(20 * 1024, args.min_free_mib)
        lease = LOCAL_SCRATCH
    check_disk(args, args.max_scratch_mib * MIB)
    if args.processes > 128 or args.timeout_seconds > 14400:
        raise QaRunError("Process count or timeout exceeds the QA ceiling")
    import ctypes
    # MEMORYSTATUSEX includes physical, commit and address-space counters.
    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                    ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                    ("remaining", ctypes.c_uint64 * 5)]
    state = Memory()
    state.length = ctypes.sizeof(state)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
        raise QaRunError("Cannot establish available memory")
    if state.available < (args.memory_mib + 1024) * MIB:
        raise QaRunError("Not enough physical memory for the job and 1 GiB reserve")
    return lease


def check_disk(args, planned: int = 0) -> None:
    if not args.hosted and shutil.disk_usage("C:/").free < 15 * GIB:
        raise QaRunError("C: below 15 GiB minimum (target 20 GiB)")
    if shutil.disk_usage(Path(args.scratch_parent).anchor).free < args.min_free_mib * MIB + planned:
        raise QaRunError("Scratch drive cannot preserve its reserve")


def run_command(args: argparse.Namespace) -> int:
    lease = preflight(args)
    lease.mkdir(parents=True, exist_ok=True)
    path = lease / "dynamis-heavy.lock"
    reject_links(path)
    with path.open("a+b") as handle:
        if not _try_lock(handle):
            raise QaRunError("Another Dynamis workload owns this machine")
        try:
            return _run_locked(args)
        finally:
            _unlock(handle)


def _run_locked(args: argparse.Namespace) -> int:
    if not args.command:
        raise QaRunError("Pass a command after `--`.")
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        raise QaRunError("Pass a command after `--`.")
    _command_with_pytest_scratch(command, Path(args.scratch_parent))
    cwd = Path(args.cwd).resolve() if args.cwd else SERVICE_ROOT.resolve()
    if not cwd.is_relative_to(REPOSITORY_ROOT.resolve()):
        raise QaRunError("QA commands must run from the canonical repository.")
    dataset_root = Path(args.dataset_root).resolve()
    scratch_parent = validate_scratch_parent(
        args.scratch_parent,
        repository=REPOSITORY_ROOT,
        protected_roots=(dataset_root,),
    )
    stale = stale_run_roots(scratch_parent, older_than_seconds=args.stale_after_minutes * 60)
    if stale:
        paths = ", ".join(str(path) for path in stale)
        raise QaRunError(
            "Abandoned marked scratch needs review before a new run: " + paths +
            ". Use `recover`, inspect/record each result in Linear, then `purge`."
        )
    run_root, marker = allocate_run_root(
        scratch_parent,
        repository=REPOSITORY_ROOT,
        protected_roots=(dataset_root,),
        issue_id=args.issue,
        max_bytes=args.max_scratch_mib * MIB,
        min_free_bytes=args.min_free_mib * MIB,
    )
    log_path = run_root / "run.log"
    marker.update(
        {
            "state": "RUNNING",
            "command": command,
            "cwd": str(cwd),
            "started_at": datetime.now(UTC).isoformat(),
            "log_path": str(log_path),
            "runner_pid": os.getpid(),
            "source_state": _source_state(),
            "initial_scratch_bytes": tree_bytes(run_root),
            "source_copy": None,
            "protected_root_fingerprint_before": None,
        }
    )
    child_env = os.environ.copy()
    child_env.pop("PYTEST_ADDOPTS", None)
    for key, value in {
        "PIP_CACHE_DIR": str(run_root / "pip"),
        "R_LIBS_USER": str(run_root / "R"),
        "JULIA_DEPOT_PATH": str(run_root / "julia") + os.pathsep,
        "DYNAMIS_JULIA_DEPOT": (os.environ.get("DYNAMIS_JULIA_DEPOT") if args.hosted else None) or str(run_root / "julia"),
        "JULIA_PKG_OFFLINE": "true",
        "DYNAMISSCIENCE_DATA_ROOT": str(run_root / "data"),
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "POLARS_MAX_THREADS": "1",
        "JULIA_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
        "UV_PYTHON_INSTALL_DIR": str(run_root / "python"),
        "PYINSTALLER_CONFIG_DIR": str(run_root / "pyinstaller"),
        "TEMP": str(run_root),
        "TMP": str(run_root),
        "TMPDIR": str(run_root),
        "PYTHONPYCACHEPREFIX": str(run_root / "pycache"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "UV_PROJECT_ENVIRONMENT": str(run_root / "venv"),
        "UV_CACHE_DIR": str(run_root / "uv-cache"),
        "MPLCONFIGDIR": str(run_root / "matplotlib"),
        "XDG_CACHE_HOME": str(run_root / "cache"),
        "DYNAMISSCIENCE_QA_RUN_ROOT": str(run_root),
        "DYNAMISSCIENCE_QA_RUN_ID": marker["run_id"],
        "DYNAMISSCIENCE_QA_ISSUE_ID": args.issue,
    }.items():
        child_env[key] = value
    if args.copy_source:
        source_copy = run_root / "research-source"
        try:
            source_bytes = tree_bytes(dataset_root)
            if source_bytes > marker["max_bytes"] - tree_bytes(run_root):
                raise QaRunError(
                    f"Source copy needs {source_bytes} bytes, beyond remaining run budget."
                )
            marker["source_copy"] = _copy_source(dataset_root, source_copy)
            child_env["DYNAMISSCIENCE_TEST_SOURCE_ROOT"] = str(source_copy)
            child_env["DYNAMISSCIENCE_DATA_ROOT"] = str(source_copy)
        except Exception as exc:
            marker["setup_error"] = f"{type(exc).__name__}: {exc}"
            marker["state"] = "AWAITING_LINEAR_RECORD"
            marker["exit_code"] = 125
            marker["finished_at"] = datetime.now(UTC).isoformat()
            marker["peak_bytes"] = tree_bytes(run_root)
            marker["bytes_reclaimable"] = marker["peak_bytes"]
            marker["free_bytes_end_before_purge"] = shutil.disk_usage(run_root).free
            write_marker(run_root, marker)
            print(json.dumps(_summary(marker, run_root), indent=2))
            return 125
    else:
        child_env["DYNAMISSCIENCE_TEST_SOURCE_ROOT"] = str(run_root / "no-private-fixture")
    if dataset_root.is_dir():
        try:
            count, size, digest = _hash_tree(dataset_root)
            if args.copy_source and marker["source_copy"]["tree_sha256"] != digest:
                raise QaRunError("Dataset changed while preparing the disposable copy")
            marker["protected_root_fingerprint_before"] = {
                "file_count": count,
                "bytes": size,
                "tree_sha256": digest,
            }
        except Exception as exc:
            marker["setup_error"] = f"{type(exc).__name__}: {exc}"
            marker["state"] = "AWAITING_LINEAR_RECORD"
            marker["exit_code"] = 125
            marker["finished_at"] = datetime.now(UTC).isoformat()
            marker["peak_bytes"] = tree_bytes(run_root)
            marker["bytes_reclaimable"] = marker["peak_bytes"]
            marker["free_bytes_end_before_purge"] = shutil.disk_usage(run_root).free
            write_marker(run_root, marker)
            print(json.dumps(_summary(marker, run_root), indent=2))
            return 125
    child_env.setdefault("QT_QPA_PLATFORM", "offscreen")
    child_command = _command_with_pytest_scratch(command, run_root)
    write_marker(run_root, marker)
    return_code = 127
    peak = tree_bytes(run_root)
    budget_reason: str | None = None
    spawn_error: str | None = None
    started = time.monotonic()
    process: subprocess.Popen[bytes] | None = None
    cage = None
    marker["limits"] = dict(hosted=args.hosted, memory_mib=args.memory_mib,
                            processes=args.processes, seconds=args.timeout_seconds)
    worktrees_before = _worktree_snapshot() if args.hosted else []
    try:
        with RunLock(run_root), log_path.open("wb") as log:
            try:
                from dynamis_science.lab.engines import _Cage, _SUSPENDED
                check_disk(args, max(0, marker["max_bytes"] - tree_bytes(run_root)))
                flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
                process = subprocess.Popen(
                    child_command,
                    cwd=cwd,
                    env=child_env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    shell=False,
                    creationflags=flags | _SUSPENDED,
                    start_new_session=os.name != "nt",
                )
                cage = _Cage(process, args.memory_mib, max_processes=args.processes)
                marker["child_pid"] = process.pid
                write_marker(run_root, marker)
                while process.poll() is None:
                    time.sleep(0.25)
                    current = tree_bytes(run_root)
                    peak = max(peak, current)
                    free_now = shutil.disk_usage(run_root).free
                    if not args.hosted and shutil.disk_usage("C:/").free < 15 * GIB:
                        budget_reason = "Windows system drive below campaign reserve"
                        _terminate_tree(process)
                        break
                    if current > marker["max_bytes"]:
                        budget_reason = f"scratch usage {current} exceeded budget {marker['max_bytes']}"
                        _terminate_tree(process)
                        break
                    if free_now < marker["min_free_bytes"]:
                        budget_reason = f"free space {free_now} fell below reserve {marker['min_free_bytes']}"
                        _terminate_tree(process)
                        break
                    if args.timeout_seconds and time.monotonic() - started > args.timeout_seconds:
                        budget_reason = f"run exceeded timeout {args.timeout_seconds}s"
                        _terminate_tree(process)
                        break
                return_code = process.wait()
            except OSError as exc:
                spawn_error = f"{type(exc).__name__}: {exc}"
                return_code = 127
            except KeyboardInterrupt:
                return_code = 130
                budget_reason = "Interrupted"
            finally:
                if cage is not None:
                    marker["job_peak_mib"] = cage.close()
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
            log.flush()
            os.fsync(log.fileno())
        peak = max(peak, tree_bytes(run_root))
        with log_path.open("rb") as stream:
            log_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        worktree_actions = _cleanup_run_created_worktrees(
            worktrees_before, _worktree_snapshot(), run_root
        ) if args.hosted else []
        if dataset_root.is_dir():
            count, size, digest = _hash_tree(dataset_root)
            marker["protected_root_fingerprint_after"] = {
                "file_count": count,
                "bytes": size,
                "tree_sha256": digest,
            }
        marker["source_after"] = _source_state()
        if marker["source_after"] != marker["source_state"] or (
            marker["protected_root_fingerprint_before"] != marker.get("protected_root_fingerprint_after")
        ):
            return_code = 125
            budget_reason = "Source or protected data changed"
        if peak > marker["max_bytes"] or time.monotonic() - started > args.timeout_seconds:
            budget_reason = budget_reason or "Final resource limit exceeded"
        check_disk(args)
        marker.update(
            {
                "state": "AWAITING_LINEAR_RECORD",
                "finished_at": datetime.now(UTC).isoformat(),
                "exit_code": int(return_code or (124 if budget_reason else 0)),
                "spawn_error": spawn_error,
                "stop_reason": budget_reason,
                "duration_seconds": round(time.monotonic() - started, 3),
                "peak_bytes": int(peak),
                "bytes_reclaimable": int(tree_bytes(run_root)),
                "free_bytes_end_before_purge": int(shutil.disk_usage(run_root).free),
                "log_sha256": log_hash,
                "test_summary": _pytest_summary(log_path),
                "worktrees": _worktree_snapshot() if args.hosted else [],
                "worktree_actions": worktree_actions,
            }
        )
        write_marker(run_root, marker)
        print(json.dumps(_summary(marker, run_root), indent=2))
        return return_code if budget_reason is None else (return_code or 124)
    except Exception:
        # Preserve a marked failure for its compact Linear disposition and guarded purge.
        if dataset_root.is_dir():
            try:
                count, size, digest = _hash_tree(dataset_root)
                marker["protected_root_fingerprint_after"] = {
                    "file_count": count,
                    "bytes": size,
                    "tree_sha256": digest,
                }
            except Exception as fingerprint_error:
                marker["protected_root_fingerprint_error"] = (
                    f"{type(fingerprint_error).__name__}: {fingerprint_error}"
                )
        marker.update(
            {
                "state": "AWAITING_LINEAR_RECORD",
                "finished_at": datetime.now(UTC).isoformat(),
                "exit_code": int(return_code or 125),
                "stop_reason": "runner exception; inspect run.log",
                "peak_bytes": max(peak, tree_bytes(run_root)),
                "bytes_reclaimable": tree_bytes(run_root),
                "free_bytes_end_before_purge": shutil.disk_usage(run_root).free,
            }
        )
        write_marker(run_root, marker)
        print(json.dumps(_summary(marker, run_root), indent=2))
        raise


def _summary(marker: dict[str, Any], run_root: Path) -> dict[str, Any]:
    source_state = marker.get("source_state") or _source_state()
    return {
        "issue_id": marker["issue_id"],
        "run_id": marker["run_id"],
        "state": marker["state"],
        "source_commit": source_state["head"],
        "source_state": source_state,
        "command": marker.get("command"),
        "exit_code": marker.get("exit_code"),
        "test_summary": marker.get("test_summary"),
        "stop_reason": marker.get("stop_reason") or marker.get("setup_error"),
        "interrupt_raced_with_clean_child_exit": marker.get("interrupt_raced_with_clean_child_exit", False),
        "duration_seconds": marker.get("duration_seconds"),
        "scratch_root": str(run_root),
        "scratch_peak_bytes_sampled": marker.get("peak_bytes"),
        "bytes_created": max(0, marker.get("peak_bytes", 0) - marker.get("initial_scratch_bytes", 0)),
        "bytes_reclaimable": marker.get("bytes_reclaimable", tree_bytes(run_root)),
        "free_bytes_start": marker.get("free_bytes_start"),
        "free_bytes_end_before_purge": marker.get("free_bytes_end_before_purge"),
        "source_copy": marker.get("source_copy"),
        "protected_root_fingerprint_before": marker.get("protected_root_fingerprint_before"),
        "protected_root_fingerprint_after": marker.get("protected_root_fingerprint_after"),
        "protected_root_mutated": (
            marker.get("protected_root_fingerprint_before") != marker.get("protected_root_fingerprint_after")
            if marker.get("protected_root_fingerprint_before") is not None
            and marker.get("protected_root_fingerprint_after") is not None
            else None
        ),
        "log_sha256": marker.get("log_sha256"),
        "log_path": marker.get("log_path"),
        "worktrees": marker.get("worktrees", []),
        "worktree_actions": marker.get("worktree_actions", []),
        "linear_record_required_before_purge": True,
    }


def recover(args: argparse.Namespace) -> int:
    reject_links(args.scratch_parent)
    if Path(args.scratch_parent).resolve() != LOCAL_SCRATCH:
        raise QaRunError("Recovery only inspects the local QA directory")
    roots = stale_run_roots(args.scratch_parent, older_than_seconds=args.older_than_minutes * 60)
    records = []
    for root in roots:
        with RunLock(root):
            marker = read_marker(root)
            if (Path(marker["repository"]) != REPOSITORY_ROOT or marker["state"] not in ("ALLOCATED", "RUNNING")
                    or pid_is_alive(marker.get("child_pid", -1))):
                continue
            marker["state"] = "ABANDONED"
            marker["abandoned_detected_at"] = datetime.now(UTC).isoformat()
            write_marker(root, marker)
        records.append(
            {
                "run_id": marker["run_id"],
                "issue_id": marker.get("issue_id"),
                "scratch_root": str(root),
                "state": marker["state"],
                "bytes_reclaimable": tree_bytes(root),
                "exit_code": marker.get("exit_code"),
                "log_path": marker.get("log_path"),
                "action": "retained until findings are recorded in Linear",
            }
        )
    print(json.dumps({"stale_runs": records}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    source = subparsers.add_parser("source-state", help="fingerprint the checkout or verify a package receipt")
    source.add_argument("--receipt", type=Path)
    source.set_defaults(handler=source_state_command)
    run = subparsers.add_parser("run", help="allocate, run, measure, and retain until Linear closeout")
    run.add_argument("--issue", required=True)
    run.add_argument("--scratch-parent", default=str(LOCAL_SCRATCH))
    run.add_argument("--dataset-root", default=os.environ.get("DYNAMISSCIENCE_DATA_ROOT", str(DEFAULT_DATASET_ROOT)))
    run.add_argument("--hosted", action="store_true")
    run.add_argument("--memory-mib", type=int, default=8192)
    run.add_argument("--processes", type=int, default=64)
    run.add_argument("--cwd")
    run.add_argument("--copy-source", action="store_true", help="copy and hash-verify the authorized private research source")
    run.add_argument("--max-scratch-mib", type=int, default=16 * 1024)
    run.add_argument("--min-free-mib", type=int, default=12 * 1024)
    run.add_argument("--timeout-seconds", type=int, default=1800)
    run.add_argument("--stale-after-minutes", type=int, default=30)
    run.add_argument("command", nargs=argparse.REMAINDER)
    run.set_defaults(handler=run_command)

    purge = subparsers.add_parser("purge", help="purge one completed run after a Linear record exists")
    purge.add_argument("--run-root", required=True)
    purge.add_argument("--issue", required=True)
    purge.add_argument("--linear-reference", required=True)
    purge.set_defaults(handler=purge_command)

    stale = subparsers.add_parser("recover", help="list safe-to-review marked roots left by crashed runs")
    stale.add_argument("--scratch-parent", required=True)
    stale.add_argument("--older-than-minutes", type=int, default=30)
    stale.set_defaults(handler=recover)
    return parser


def purge_command(args: argparse.Namespace) -> int:
    marker = read_marker(args.run_root)
    if (Path(args.run_root).resolve().parent != LOCAL_SCRATCH or Path(marker["repository"]) != REPOSITORY_ROOT
            or pid_is_alive(marker.get("child_pid", -1))):
        raise QaRunError("Unverified ownership or active child")
    result = finalize_purge(
        args.run_root,
        issue_id=args.issue,
        linear_recording_reference=args.linear_reference,
    )
    print(json.dumps(result, indent=2))
    return 1 if result.get("leftover_path") else 0


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = args.handler(args)
        return int(result or 0)
    except QaRunError as exc:
        print(json.dumps({"error": str(exc), "safe_to_continue": False}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
