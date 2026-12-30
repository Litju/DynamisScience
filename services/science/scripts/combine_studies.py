"""Combine synthetic shards only after checking source identity and the complete seed sets."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from dynamis_science.lab import qualify_joint, qualify_models, qualify_search

# Each group is one of the fixed studies, including its original case ordering.
GROUPS = {
    "joint": (qualify_joint, 30, 9_000_000, 10_000, 40),
    "models": (qualify_models, 9, 7_000_000, 1_000, 40),
    "search": (qualify_search, 3, 8_000_000, 1_000, 30),
    "independent": (qualify_search, 3, 18_000_000, 1_000, 30),
}


def combine(root: Path, group: str, commit: str, tree: str) -> None:
    module, count, base, step, repeats = GROUPS[group]
    expected = {(case, base + step * i + j) for i, case in enumerate(module.CASES) for j in range(repeats)}
    seen = []
    target = root / f"{group}.json"
    if target.exists():
        raise FileExistsError(target)
    with TemporaryDirectory(dir=root) as scratch:
        for i in range(count):
            tag = group + (str(i // 3) if count > 3 else "")
            folder = root / f"synthetic-{tag}"
            source = json.loads((folder / f"{tag}-source.json").read_text("utf-8-sig"))
            if source != dict(commit=commit, tree=tree, study=tag):
                raise ValueError(f"Wrong source for {tag}")
            file = folder / f"{group}.part{i}.json{'' if group == 'joint' else 'l'}"
            text = file.read_text("utf-8")
            if group == "joint":
                seen.extend((case, r["seed"]) for case, rows in json.loads(text)["runs"].items() for r in rows)
            else:
                seen.extend((r["case"], r["seed"]) for r in map(json.loads, text.splitlines()))
            shutil.copyfile(file, Path(scratch) / file.name)
        if set(seen) != expected or len(seen) != len(expected):
            raise ValueError(f"Incomplete or duplicated seeds for {group}")
        output = Path(scratch) / target.name
        args = ["--join", str(count)] if group == "joint" else ["--join", "--parts", str(count)]
        if group == "independent":
            args.append("--holdout")
        subprocess.run([sys.executable, "-m", module.__name__, str(output), *args], check=True)
        data = json.loads(output.read_text("utf-8"))
        # The join process may be on another machine. Its engine inventory
        # does not describe the workers which produced the samples.
        data.pop("engines", None)
        data.update(commit=commit, tree=tree, verified_seeds=len(seen))
        text = json.dumps(data, allow_nan=False, indent=2)
        with target.open("x", encoding="utf-8") as report:
            report.write(text + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("group", choices=GROUPS)
    args = parser.parse_args()
    def git(rev):
        return subprocess.check_output(["git", "rev-parse", rev], text=True).strip()
    combine(args.root, args.group, git("HEAD"), git("HEAD^{tree}"))
