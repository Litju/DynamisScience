"""The studio in a window of its own: the page, the engine behind it, and nothing beyond this computer.

    python -m dynamis_science.lab.studio FOLDER            open a workspace, or start one in an empty folder
    python -m dynamis_science.lab.studio FOLDER --quiet    print the address and open no window
"""
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")   # models run side by side; without this they fight for the processor

import json  # noqa: E402
import secrets  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import threading  # noqa: E402
import traceback  # noqa: E402
import webbrowser  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
from pathlib import Path  # noqa: E402

from ..lab import Cancelled, Lab  # noqa: E402
from ..response import Refusal  # noqa: E402
from ..synthetic import generate_squad  # noqa: E402
from .bundle import build, bundle  # noqa: E402
from .look import KINDS, look  # noqa: E402
from . import research  # noqa: E402

HERE = Path(__file__).parent
FILES = {"index.html": "text/html", "style.css": "text/css", "world.js": "text/javascript", "kit.js": "text/javascript", "fonts/Geist.woff2": "font/woff2", "engine.js": "text/javascript", "live.js": "text/javascript", "studio.js": "text/javascript", "research.js": "text/javascript", "pulse.js": "text/javascript"}
SAVES = KINDS   # the only capabilities the page may run; each adds a record and changes nothing else
ROLES = ("exposures", "tests", "roster", "injuries")
MOST = 64 * 1024**2


class Studio:
    """One workspace and at most one long job at a time."""

    def __init__(self, folder: str | Path):
        self.lab, self.job, self.lock = Lab(folder), dict(share=None, error="", refused=[]), threading.Lock()
        self._review_cancel = None
        self._proposal = None
        self._selected = None
        self._build_stop = threading.Event()
        self._page: tuple = (None, None)

    @property
    def dataset(self) -> str | None:
        found = self.lab.store.history("dataset/")
        if self._selected:
            return self._selected
        return found[0]["digest"] if len(found) == 1 else None

    def data(self) -> str:
        """The script the page starts from: everything it draws, or what is missing before it can draw."""
        with self.lock:
            dataset, busy = self.dataset, self.job["share"] is not None
            if self._page[0] != dataset or dataset is None:
                self._page = (dataset, bundle(self.lab, dataset) if dataset and not busy else None)
            if not self._page[1]:
                self._page = (None, None)
            start = dict(name=self.lab.store.get(dataset)["name"] if dataset else "", building=busy)
            choices = self.lab.store.history("dataset/")
            if choices:
                start.update(selected=dataset, datasets=choices)
            return "".join(f"const {name}={json.dumps(value, separators=(',', ':')).replace('</', '<\\/')};\n" for name, value in (("DATA", self._page[1]), ("START", start)))

    def begin(self, work) -> dict:
        """Run ``work`` in the background; the page asks for ``job`` until its share is gone."""
        with self.lock:
            if self.job["share"] is not None or self._review_cancel is not None:
                raise Refusal("The lab is still working on the last request.")
            self._build_stop.clear()
            self.job = job = dict(share=0.0, error="", refused=[])

        def run():
            try:
                work(job)
            except Cancelled:
                job["error"] = "Build stopped. Completed revisions remain available."
            except (Refusal, OSError) as error:
                job["error"] = str(error)
            except Exception as error:  # noqa: BLE001  the page must hear about it instead of waiting for ever
                traceback.print_exc()
                job["error"] = f"Something went wrong: {type(error).__name__}: {error}"
            self._page, job["share"] = (None, None), None
        threading.Thread(target=run, daemon=True).start()
        return job

    def _models(self, job, dataset):
        self._selected = dataset
        def progress(share):
            if self._build_stop.is_set():
                raise Cancelled
            job.update(share=share)
        job["refused"] = build(self.lab, dataset, progress)

    def add(self, name: str, origin: str, rights: str, files: dict[str, dict], allow_export: bool = False) -> dict:
        def work(job):
            with tempfile.TemporaryDirectory(dir=self.lab.store.folder) as scratch:   # on the disk the person chose
                paths, mappings = {}, {}
                for role, file in files.items():
                    if role not in ROLES:
                        raise Refusal(f"There is no place for {role!r}.")
                    if file.get("columns"):
                        field = dict(exposures="exposure", tests="test", roster="roster", injuries="injury")[role]
                        mappings[field + "_columns"] = file["columns"]
                    paths[role] = Path(scratch) / f"{role}{Path(file['name']).suffix}"
                    paths[role].write_text(file["text"], "utf-8")
                if missing := [r for r in ROLES[:2] if r not in paths]:
                    raise Refusal(f"A {' and a '.join(dict(exposures='training', tests='tests')[m] for m in missing)} file is needed.")
                done = self.lab.call("import_data", dict(name=name, origin=origin, rights=rights, allow_export=allow_export, **mappings, **{r: str(p) for r, p in paths.items()}))
            self._models(job, done["digest"])
        return self.begin(work)

    def sample(self) -> dict:
        def work(job):
            with tempfile.TemporaryDirectory(dir=self.lab.store.folder) as scratch:
                files = generate_squad(scratch, injured=True)
                done = self.lab.call("import_data", dict(name="Synthetic football squad", origin="SYNTHETIC", rights="Generated by DynamisScience", **{r: str(files[r]) for r in ROLES}))
            self._models(job, done["digest"])
        return self.begin(work)

    def post(self, action: str, body: dict) -> dict:
        if action == "job":
            return self.job
        if action == "sample":
            return self.sample()
        if action == "build" and self.dataset:
            return self.begin(lambda job: self._models(job, self.dataset))
        if action == "add":
            return self.add(str(body.get("name", "")), str(body.get("origin", "")), str(body.get("rights", "")), dict(body.get("files") or {}), body.get("allow_export") is True)
        if action == "research" and body.get("do") == "cancel_review":
            with self.lock:
                if self._review_cancel is not None:
                    self._review_cancel.set()
                if self.job["share"] is not None:
                    self._build_stop.set()
            return {}
        if action not in ("look", "save", "research", "select"):
            raise Refusal("The studio has no such action.")
        with self.lock:
            if self._review_cancel is not None or self.job["share"] is not None:
                raise Refusal("A job is already running.")
            self._review_cancel = stop = threading.Event()
        deadline = time.monotonic() + 300

        def tick(_):
            if stop.is_set():
                raise Cancelled
            if time.monotonic() > deadline:
                raise Refusal("Studio job exceeded five minutes.")

        try:
            return self._execute(action, body, tick)
        except Cancelled:
            raise Refusal("Cancelled the reviewed request.") from None
        finally:
            with self.lock:
                self._review_cancel = None

    def _execute(self, action, body, tick):
        if action == "select":
            chosen = body.get("digest")
            if not any(e["digest"] == chosen for e in self.lab.store.history("dataset/")):
                raise Refusal("Select a saved dataset revision.")
            self.lab._dataset(chosen)
            self._selected = chosen
            return dict(digest=chosen)
        if action == "look":
            return look(self.lab, str(body.get("kind")), dict(body.get("request") or {}), tick)
        if action == "save" and body.get("capability") in SAVES:
            return self.lab.publish_preview(body["capability"], dict(body.get("request") or {}), body.get("preview"), tick)
        if action == "research":
            task = body.get("do")
            if task == "review_workflow":
                return self.lab.review_workflow(body.get("request"), tick)
            if task == "execute_workflow_review":
                return self.lab.execute_workflow_review(body.get("review"), tick)
            if task == "execute_review":
                return self.lab.execute_review(body.get("review"), tick)
            if task == "pulse":
                if body.get("action") == "propose":
                    proposal = research.pulse(self.lab, dict(action="preview", request={}), tick)
                    self._proposal = (secrets.token_urlsafe(24), proposal["preview"])
                    return dict(proposal, review=self._proposal[0])
                reviewed = False
                if body.get("action") == "freeze" and body.get("review") is not None:
                    if self._proposal != (body["review"], body.get("preview")):
                        raise Refusal("Review the current assistant proposal.")
                    self._proposal = None
                    reviewed = True
                return research.pulse(self.lab, body, tick, reviewed=reviewed)
            if task == "distribution":
                return research.distribution(self.lab, body, tick)
            if task == "historical_library":
                from ...scientific_library import get_scientific_library
                try:
                    library = get_scientific_library()
                    result = {k: library.get(k, []) for k in ("metrics", "methods", "models", "protocols", "algorithms")}
                    if not all(isinstance(rows, list) and all(isinstance(row, dict) and
                               isinstance(row.get("id"), str) for row in rows) for rows in result.values()):
                        raise ValueError
                    return result
                except (OSError, ValueError, AttributeError, KeyError, TypeError) as exc:
                    raise Refusal("Cannot read the synthetic definition library.") from exc
            if task == "frozen_reports":
                from .archive import reports
                return reports(body)
            if task == "twin_experiment":
                from .twin_lab import run
                return run(self.lab, body, tick)
            if task == "design":
                return research.design(self.lab, body, tick)
            if task == "cohort":
                return research.cohort(self.lab, body)
            if task == "start":
                return research.start(self.lab)
            if task == "result":
                return research.result(self.lab, str(body.get("digest")), str(body.get("kind") or "analyse"))
            if task in ("records", "file", "ask", "export"):
                return dict(records=research.records, file=research.from_file, ask=research.ask,
                            export=research.export)[task](self.lab, body, tick)
        raise Refusal("The studio has no such action.")


def serve(studio: Studio, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """Answer only this computer, and only a page that knows the secret part of the address."""
    key = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        protocol_version, timeout = "HTTP/1.1", 60

        def log_message(self, *_):
            pass

        def reply(self, code: int, kind: str, body: str | bytes) -> None:
            raw = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            for name, value in {"Content-Type": kind if isinstance(body, bytes) else f"{kind}; charset=utf-8", "Content-Length": str(len(raw)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(raw)

        def wanted(self) -> str | None:
            """The part of the path after the secret. Another site that reaches this port by name fails on Host."""
            start, path = f"/{key}/", self.path.partition("?")[0]
            return path[len(start):] if self.headers.get("Host") == home and secrets.compare_digest(path[:len(start)].encode(), start.encode()) else None

        def do_GET(self):
            name = self.wanted()
            name = "index.html" if name == "" else name
            if name == "data.js":
                try:
                    return self.reply(200, "text/javascript", studio.data())
                except Exception as error:  # noqa: BLE001
                    traceback.print_exc()
                    return self.reply(200, "text/javascript", f"const DATA=null,START={json.dumps(dict(name='', building=False, error=f'This workspace could not be read: {error}'))};")
            if name not in FILES:
                return self.reply(404, "text/plain", "Not here.")
            if name.endswith(".woff2"):
                return self.reply(200, FILES[name], (HERE / name).read_bytes())
            text = (HERE / name).read_text("utf-8")
            self.reply(200, FILES[name], text.replace("<html lang=\"en\">", "<html lang=\"en\" data-live=\"1\">") if name == "index.html" else text)

        def refuse(self, code: int, size: int, reason: str) -> None:
            """Read what was sent before answering; Windows drops the answer otherwise."""
            while size > 0 and (part := self.rfile.read(min(size, 1024**2))):
                size -= len(part)
            self.close_connection = True
            self.reply(code, "application/json", json.dumps(dict(refused=reason)))

        def do_POST(self):
            action, given = self.wanted(), self.headers.get("Content-Length") or "0"
            size = int(given) if given.isdecimal() else 0
            if action is None or self.headers.get("Origin") != f"http://{home}" or self.headers.get("Content-Type") != "application/json":
                return self.refuse(403, size, "Not allowed.")
            if size > MOST:
                return self.refuse(413, size, f"These files are larger than {MOST // 1024**2} MB together.")
            try:
                body = json.loads(self.rfile.read(size) or b"{}")
                answer = studio.post(action, body if isinstance(body, dict) else {})
            except (Refusal, ValueError, KeyError, TypeError, AttributeError, OSError) as error:
                answer = dict(refused=str(error) or "This request could not be read.")
            except Exception as error:  # noqa: BLE001  one failed request must not leave the page waiting
                traceback.print_exc()
                answer = dict(refused=f"Something went wrong: {type(error).__name__}: {error}")
            self.reply(200, "application/json", json.dumps(answer, default=str))

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, address):
            if not isinstance(sys.exception(), ConnectionError):   # a closed window is not an error
                super().handle_error(request, address)

    server = Server(("127.0.0.1", port), Handler)
    home = f"127.0.0.1:{server.server_address[1]}"
    return server, f"http://{home}/{key}/"


def window(address: str, folder: Path) -> subprocess.Popen | None:
    """A window without browser controls. Its profile stays in the workspace, not on the system disk."""
    found = next((p for p in (shutil.which("msedge"), *(os.path.join(os.environ.get(v, ""), "Microsoft/Edge/Application/msedge.exe") for v in ("ProgramFiles(x86)", "ProgramFiles"))) if p and Path(p).is_file()), None)
    if found:
        return subprocess.Popen([found, f"--app={address}", f"--user-data-dir={folder / 'window'}", "--window-size=1440,900", "--no-first-run", "--disable-sync"])
    if not webbrowser.open(address):
        raise OSError("No browser could open Studio.")
    return None


def wait_for_browser():
    """The default browser supplies no child process to wait for."""
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    notice = QMessageBox()
    notice.setWindowTitle("DynamisScience Studio")
    notice.setText("Studio is running in your browser. Close this window to stop the local session.")
    notice.setStandardButtons(QMessageBox.StandardButton.Close)
    notice.exec()
    app.processEvents()


def main(argv: list[str]) -> int:
    folders = [a for a in argv if not a.startswith("--")]
    if len(folders) != 1:
        print(__doc__)
        return 2
    try:
        studio = Studio(folders[0])
    except Exception as error:  # noqa: BLE001  a damaged or foreign folder must not end in a traceback
        print(f"This workspace could not be opened. {error}")
        return 1
    server, address = serve(studio)
    if not studio.lab.store.history("dataset/") and not studio.lab.store.history("sheet/"):
        address += "#pulse"
    if "--quiet" in argv and "--write-ready" in argv:
        # A windowless qualification run cannot print the temporary loopback address.
        with (Path(folders[0]) / "studio-ready.txt").open("x", encoding="ascii") as ready:
            ready.write(address)
    if sys.stdout is not None:
        print(address, flush=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        opened = None if "--quiet" in argv else window(address, Path(folders[0]).resolve())
        if opened:
            opened.wait()
        elif "--quiet" in argv:
            threading.Event().wait()
        else:
            wait_for_browser()
    except KeyboardInterrupt:
        pass
    except OSError as error:
        if sys.stderr:
            print(error, file=sys.stderr)
        return 1
    finally:
        studio.post("research", {"do": "cancel_review"})
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
