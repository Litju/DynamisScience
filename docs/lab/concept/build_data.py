"""Write data.js for the concept page: a synthetic football squad, modelled by the real engine and shown by the studio's own files.

Run from services/science: python ../../docs/lab/concept/build_data.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from dynamis_science.lab.lab import Lab  # noqa: E402
from dynamis_science.lab.studio.bundle import build, bundle  # noqa: E402
from dynamis_science.lab.synthetic import generate_squad  # noqa: E402

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    files, lab = generate_squad(Path(folder) / "source", injured=True), Lab(Path(folder) / "workspace")
    dataset = lab.call("import_data", dict(name="Football squad", origin="SYNTHETIC", **{k: str(files[k]) for k in ("exposures", "tests", "roster", "injuries")}))["digest"]
    print("Not built:", build(lab, dataset) or "nothing")
    data = bundle(lab, dataset)
path = Path(__file__).with_name("data.js")
path.write_text("const DATA=" + json.dumps(data, separators=(",", ":")) + ";const START=null;\n", encoding="utf-8", newline="\n")
print(path.stat().st_size // 1024, "KB", data["now"], data["counts"], {m: s["status"] for m, s in data["squads"].items()})
