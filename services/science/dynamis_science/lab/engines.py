"""Runs one scientific method in Julia or R as a separate, bounded process, and checks what comes back.

The restricted JSON Lines protocol carries only identifiers, shapes, offsets and finite numbers.
Input tensors are Arrow IPC, Float64, column-major. Base R and Julia read their contiguous
data buffers directly and return non-null Arrow Float64 buffers with JSON shape descriptors.
There is no server: a process starts for one job and ends with it. On Windows a job object limits its memory and ends
it, with everything it started, when the job is cancelled, runs too long, or the application itself dies.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyarrow as pa

from .response import Refusal

HERE = Path(__file__).parent / "workers"
VERSION = "worker@2.0.0"
# Keep the existing Windows regression runtime in the tested matrix. Evidence
# identifies the actual version. Never treat one runtime as proof of the other.
PIN = {"r": ("4.6.2",), "julia": ("1.13.5", "1.12.0")}
MAX_CONTROL = 16384
MAX_VALUES = 5_000_000      # doubles in or out of one job: 40 MB
ENGINES = {
    "r": dict(name="R", variable="DYNAMIS_R", program="Rscript.exe" if os.name == "nt" else "Rscript", script="worker.R"),
    "julia": dict(name="Julia", variable="DYNAMIS_JULIA", program="julia.exe" if os.name == "nt" else "julia", script="worker.jl"),
}


class WorkerFailed(RuntimeError):
    """The worker broke. This is a fault, not a scientific refusal, and it never yields a number."""


@dataclass(frozen=True)
class Budget:
    seconds: float = 120
    memory_mb: int = 2048


@dataclass(frozen=True)
class Runtime:
    engine: str
    path: Path
    version: str


def _places(engine: str) -> list[Path]:
    """Where a runtime may be: the stated place, the application's own folder, the shared tools folder, then PATH."""
    spec, found = ENGINES[engine], []
    if stated := os.environ.get(spec["variable"]):
        return [Path(stated)]           # a stated place that does not work is reported, not silently replaced
    roots = [Path(sys.executable).parent / "runtimes", Path("D:/SWE_HOME/tools/dynamis-science")]
    for root in roots:
        found += sorted(root.glob(f"{'julia' if engine == 'julia' else 'R'}-*/bin/{spec['program']}"), reverse=True)
    if engine == "r" and os.name == "nt":
        for base in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", "")):
            for folder in ("Programs/R", "R"):
                found += sorted((Path(base) / folder).glob(f"R-*/bin/{spec['program']}"), reverse=True) if base else []
    if on_path := shutil.which(spec["program"]):
        found.append(Path(on_path))
    return found


@lru_cache
def _version(path: str, engine: str, stamp: float) -> str:
    out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=30, env=_environment(engine, tempfile.gettempdir(), Path(path)), creationflags=_QUIET)
    words = (out.stdout + out.stderr).replace("(", " ").split()
    return next((w for w in words if w[:1].isdigit() and "." in w), "unknown")


def find(engine: str) -> Runtime:
    """The runtime that will be used, or a readable refusal. Nothing is ever downloaded or installed."""
    for path in _places(engine):
        try:
            if path.is_file():
                version = _version(str(path), engine, path.stat().st_mtime)
                if version not in PIN[engine]:
                    raise Refusal(f"This method requires {ENGINES[engine]['name']} {' or '.join(PIN[engine])}. Found {version}.")
                return Runtime(engine, path, version)
        except (OSError, subprocess.SubprocessError):
            continue
    spec = ENGINES[engine]
    raise Refusal(f"This method runs in {spec['name']}, which was not found. Set {spec['variable']} to its {spec['program']}, or choose a method that runs without it.")


def status() -> list[dict]:
    """Which engines can be used on this computer, for the interface and the evidence record."""
    out = []
    for engine, spec in ENGINES.items():
        try:
            r = find(engine)
            out.append(dict(engine=engine, name=spec["name"], available=True, version=r.version, path=str(r.path)))
        except Refusal as error:
            out.append(dict(engine=engine, name=spec["name"], available=False, reason=str(error)))
    return out


_QUIET = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _environment(engine: str, scratch: str, path: Path) -> dict[str, str]:
    """Only what the runtime needs: no tokens, no user profile code, one thread, temporary files in the job folder."""
    keep = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "LANG") if k in os.environ}
    root = os.environ.get("SYSTEMROOT", "C:/Windows")
    keep |= {"PATH": f"{root}/System32;{root}" if os.name == "nt" else "/usr/bin:/bin", "TEMP": scratch, "TMP": scratch, "TMPDIR": scratch, "HOME": scratch, "USERPROFILE": scratch,
             "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
    if engine == "julia":
        depot = os.environ.get("DYNAMIS_JULIA_DEPOT") or str(path.resolve().parents[2] / "depot")     # beside the runtime, never in the user's profile
        keep |= {"JULIA_DEPOT_PATH": depot + (";" if os.name == "nt" else ":"), "JULIA_PKG_OFFLINE": "true", "JULIA_NUM_THREADS": "1", "JULIA_HISTORY": os.devnull}
    return keep


def package(method: str, numbers: dict[str, float], arrays: dict[str, np.ndarray], seed: int) -> dict[str, bytes]:
    """The exact files a worker will read."""
    if not method.isascii() or not method.isidentifier() or len(numbers) + len(arrays) > 128:
        raise Refusal("Invalid method or too many worker fields.")
    lines = [["schema", 2], ["method", method], ["seed", int(seed)]]
    files = {}
    for name, value in sorted(numbers.items()):
        if not name.isascii() or not name.isidentifier() or not np.isfinite(value):
            raise Refusal(f"{name} must be a finite number.")
        lines.append(["number", name, float(value)])
    total = 0
    for name, value in sorted(arrays.items()):
        value = np.asarray(value, "<f8")
        total += value.size
        if total > MAX_VALUES:
            raise Refusal(f"This job has {total:,} values; the limit is {MAX_VALUES:,}.")
        if not name.isascii() or not name.isidentifier() or value.ndim not in (1, 2):
            raise Refusal(f"{name} cannot be sent to a worker.")
        if not np.all(np.isfinite(value)):
            raise Refusal(f"{name} has missing or infinite values; resolve them before running a method.")
        sink = pa.BufferOutputStream()
        pa.ipc.write_tensor(pa.Tensor.from_numpy(np.asfortranarray(value)), sink)
        raw = sink.getvalue().to_pybytes()
        files[name + ".arrow"] = raw
        lines.append(["array", name, len(raw) - value.nbytes, *value.shape])
    control = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in lines).encode("ascii")
    if len(control) > MAX_CONTROL:
        raise Refusal("Worker control fields are too large.")
    return {"job.jsonl": control} | files


def run(engine: str, method: str, numbers: dict[str, float] | None = None, arrays: dict[str, np.ndarray] | None = None, *, outputs: tuple[str, ...], seed: int = 1,
        budget: Budget = Budget(), tick=lambda fraction: None, folder: str | Path | None = None) -> tuple[dict, dict]:
    """(results, provenance). ``tick`` hears progress from 0 to 1 and may raise to cancel; the process is then gone before this returns.

    ``outputs`` are the names the method must return. Anything missing, extra, misshapen or not finite is a fault.
    """
    files, runtime, script = package(method, numbers or {}, arrays or {}, seed), find(engine), HERE / ENGINES[engine]["script"]
    sources = list(HERE.rglob(f"*{script.suffix}"))
    if engine == "julia":
        sources.extend(p for p in (HERE / "Project.toml", HERE / "Manifest.toml") if p.is_file())
    source = b"".join(p.relative_to(HERE).as_posix().encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n")
                      for p in sorted(sources))
    with _folder(folder) as job:
        for name, raw in files.items():
            (job / name).write_bytes(raw)
        flags = ["--vanilla", "--no-echo"] if engine == "r" else ["--startup-file=no", "--history-file=no", "--color=no", "--threads=1", f"--project={HERE}", f"--heap-size-hint={budget.memory_mb // 2}M"]
        began, peak, seen = time.perf_counter(), 0, -1.0
        with (job / "said.txt").open("wb") as said:
            process = subprocess.Popen([str(runtime.path), *flags, str(script), str(job)], stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT, cwd=job,
                                       env=_environment(engine, str(job), runtime.path), creationflags=_QUIET | (_SUSPENDED if os.name == "nt" else 0))
            cage = None
            try:
                cage = _Cage(process, budget.memory_mb)
                while process.poll() is None:
                    if time.perf_counter() - began > budget.seconds:
                        raise Refusal(f"Stopped after {budget.seconds:g} seconds, the limit for this method. Use less data or a simpler model.")
                    fraction = _progress(job / "progress.txt")
                    tick(fraction)              # also when nothing changed, so that a cancel is heard
                    seen = max(seen, fraction)
                    time.sleep(0.03)
                process.wait()
            finally:
                if cage is not None:
                    peak = cage.close()
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=30)
        seconds, text = time.perf_counter() - began, (job / "said.txt").read_bytes()[-4000:].decode("utf-8", "replace").strip()
        refused = job / "refused.txt"
        if process.returncode == 0 and refused.is_file():
            raise Refusal(refused.read_text("utf-8").strip())
        if process.returncode or not (job / "done.jsonl").is_file():
            if peak > 0.9 * budget.memory_mb or "cannot allocate" in text or "OutOfMemory" in text:
                raise Refusal(f"This job needed more than {budget.memory_mb} MB of memory, the limit for this method. Use less data or a simpler model.")
            raise WorkerFailed(f"The {ENGINES[engine]['name']} worker failed in {method}. {next((line for line in text.splitlines() if "rror" in line), "")} {text[-600:]}")
        results = _read(job, outputs, method)
    tick(1.0)
    return results, dict(engine=engine, engine_version=runtime.version, worker=VERSION, method=method, script=hashlib.sha256(source).hexdigest(), seed=int(seed),
                         inputs=hashlib.sha256(b"".join(k.encode() + b"\0" + v for k, v in sorted(files.items()))).hexdigest(), budget=dict(seconds=budget.seconds, memory_mb=budget.memory_mb),
                         measured=dict(input_bytes=sum(map(len, files.values())), seconds=round(seconds, 3), peak_mb=round(peak)))


@contextmanager
def _folder(parent):
    """A folder that is gone afterwards. Windows holds the files of a killed process for a moment, so removal is tried again."""
    job = Path(tempfile.mkdtemp(prefix="job-", dir=parent))
    try:
        yield job
    finally:
        for wait in (0, .05, .1, .2, .4, .8, 1.6):
            time.sleep(wait)
            shutil.rmtree(job, ignore_errors=True)
            if not job.exists():
                break


def _progress(path: Path) -> float:
    try:
        return min(0.99, max(0.0, float(path.read_text("ascii").split()[-1])))
    except (OSError, ValueError, IndexError):
        return 0.0


def _read(job: Path, outputs: tuple[str, ...], method: str) -> dict:
    found, total = {}, 0
    control = job / "done.jsonl"
    if control.stat().st_size > MAX_CONTROL:
        raise WorkerFailed("Worker response is too large.")
    for line in control.read_bytes().splitlines():
        if not line:
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, list) or not 2 <= len(row) <= 5:
                raise ValueError
            name, *dims = row
            if not isinstance(name, str) or any(type(n) is not int or not 0 <= n <= MAX_VALUES for n in dims):
                raise ValueError
        except (ValueError, RecursionError) as error:
            raise WorkerFailed("Invalid worker result descriptor.") from error
        shape = tuple(dims)
        size = math.prod(shape)
        total += size
        if name not in outputs or name in found or not name.isidentifier() or total > MAX_VALUES:
            raise WorkerFailed(f"{method} returned something that was not asked for: {name}.")
        path = job / f"{name}.buffer"
        if not path.is_file() or path.stat().st_size != 8 * size:
            raise WorkerFailed(f"{method} returned {name} with the wrong size.")
        array = pa.Array.from_buffers(pa.float64(), size, [None, pa.py_buffer(path.read_bytes())])
        value = array.to_numpy().reshape(shape, order="F")
        if not np.all(np.isfinite(value)):
            raise WorkerFailed(f"{method} returned {name} with values that are not finite.")
        found[name] = float(value[0]) if shape == (1,) else value.copy()
    if missing := set(outputs) - set(found):
        raise WorkerFailed(f"{method} did not return {min(missing)}.")
    return found


# Windows: a job object holds the process and everything it starts ---------------------------------

_SUSPENDED = 0x4


class _Cage:
    """Memory limit, end-together and peak memory. Elsewhere it does nothing and the peak is reported as 0."""

    def __init__(self, process: subprocess.Popen, memory_mb: int):
        self.handle = None
        if os.name != "nt":
            return
        from ctypes import wintypes as w

        class Basic(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", w.DWORD), ("low", ctypes.c_size_t), ("high", ctypes.c_size_t), ("active", w.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("schedule", w.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]
        self.kind, self.k = Extended, ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.CreateJobObjectW.restype = w.HANDLE
        self.k.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
        self.k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
        self.k.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPVOID]
        self.k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        self.k.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        self.k.CloseHandle.argtypes = [w.HANDLE]
        limits = Extended()
        limits.basic.flags, limits.job_memory = 0x2000 | 0x200, memory_mb * 1024**2      # end with the handle; limit the whole job
        self.handle = self.k.CreateJobObjectW(None, None)
        try:
            ready = self.handle and self.k.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)) and self.k.AssignProcessToJobObject(self.handle, int(process._handle))
            if not ready:
                raise WorkerFailed("Windows did not allow limits on the worker, so it was not started.")
            resume = ctypes.WinDLL("ntdll").NtResumeProcess
            resume.argtypes = [w.HANDLE]
            if resume(int(process._handle)) != 0:
                raise WorkerFailed("Windows could not start the bounded worker.")
        except BaseException:
            self.close()
            raise

    def close(self) -> float:
        """End whatever is left; returns the peak memory in MB."""
        if not self.handle:
            return 0.0
        found = self.kind()
        self.k.QueryInformationJobObject(self.handle, 9, ctypes.byref(found), ctypes.sizeof(found), None)
        self.k.TerminateJobObject(self.handle, 1)
        self.k.CloseHandle(self.handle)
        self.handle = None
        return found.peak_job / 1024**2
