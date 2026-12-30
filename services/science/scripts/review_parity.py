"""Exact synthetic review receipts. Diagnostic differences never authorize publication."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


def differences(left, right, path=()):
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(left.keys() | right.keys()):
            if key in left and key in right:
                yield from differences(left[key], right[key], (*path, key))
            else:
                yield dict(path=(*path, key), missing="cli" if key in left else "installed")
    elif isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
        for i, (a, b) in enumerate(zip(left, right)):
            yield from differences(a, b, (*path, i))
    elif type(left) != type(right) or left != right:
        delta = {}
        if type(left) in (int, float) and type(right) in (int, float):
            delta = dict(absolute=abs(left-right), installed_hex=float(left).hex(), cli_hex=float(right).hex())
        yield dict(path=path, installed=left, cli=right, **delta)


def compare(folder, plan, installed, cli, opened):
    import numpy as np
    import scipy
    from dynamis_science.lab.lab import environment

    config = io.StringIO()
    with contextlib.redirect_stdout(config):
        np.show_config()
        scipy.show_config()
    report = dict(cpu=platform.processor(), system=platform.platform(), runtime=environment(),
                  installed=opened.get("environment"), config=config.getvalue(),
                  settings={key: os.getenv(key) for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS",
                            "MKL_NUM_THREADS", "POLARS_MAX_THREADS", "JULIA_NUM_THREADS")},
                  plan=plan, reference=installed, comparisons=[])
    dest = Path(sys.argv[2]).with_name("review-parity.json")
    def record(label, result):
        raw = json.dumps(result, sort_keys=True, allow_nan=False).encode()
        report["comparisons"].append(dict(label=label, sha256=hashlib.sha256(raw).hexdigest(),
                                          differences=list(differences(installed, result))))
        dest.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    record("cli", cli)
    from dynamis_science.lab.lab import Lab
    from installed_cases import cases
    from slopes_reference import assess
    readings = next(rows for name, _, rows, _ in cases() if name == "random_slopes")
    source = Lab(folder).look("analyse", plan["steps"][0])
    report.update(observations=readings, tables=opened["tables"], cautions=opened["cautions"],
                  numerical_differences=list(differences(opened["tables"], source["tables"])),
                  caution_differences=list(differences(opened["cautions"], source["cautions"])))
    dest.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    report["decimal_reference"] = assess(opened["tables"], readings)
    dest.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    for i in range(3):
        output = subprocess.check_output([sys.executable, "-B", "-m", "dynamis_science.lab",
                                          str(folder), "review_workflow", json.dumps(plan)], timeout=120)
        record(f"fresh-{i}", json.loads(output))
    if (report["numerical_differences"] or report["caution_differences"]
            or not all(item["within"] for item in report["decimal_reference"])
            or any(row["differences"] for row in report["comparisons"])):
        raise AssertionError("random_slopes review mismatch, see review-parity.json")
