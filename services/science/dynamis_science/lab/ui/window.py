"""The main window: navigation, the question bar, who is on screen, and one place where work leaves the interface thread."""
from __future__ import annotations

import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import numpy as np
from PySide6.QtCore import QEvent, QObject, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QLineEdit, QMainWindow, QStackedWidget, QWidget

from .. import data, guide, pool, session
from ..lab import CAPABILITIES, DESCRIBED, Cancelled, Lab
from ..response import Refusal
from ..session import Session, label
from ..squad import SquadScenario, Who, group
from ..synthetic import generate_squad
from . import look
from .pages import DataPage, EvidencePage, QuestionPage, ScenarioPage, SimPage, TwinPage
from .parts import button, choose, clear, frame, row, stack, text

PAGES = dict(data=DataPage, questions=QuestionPage, twin=TwinPage, scenario=ScenarioPage, sim=SimPage, evidence=EvidencePage)
OPENS = dict(squad=("scenario", "plans"), rank=("sim", "match"), sweep=("sim", "taper"), stress=("sim", "miss"), sensitivity=("sim", "matters"), check_data=("data", ""), calibrate=("twin", "models"),
             load_check=("twin", "load"), after_match=("twin", "after"), real_change=("twin", "change"), availability=("sim", "available"), return_plan=("scenario", "back"))
HOME = dict(twin="models", scenario="plans")   # what a page shows when no tool is asked for

STEPS = dict(squad="Compare plans", rank="Compare athletes", sweep="Map tapers", stress="Value each session", sensitivity="Find what matters", simulate="Compare plans",
             check_data="Check the data", calibrate="Build a model", pool="Build the squad model", replay="Recompute a result", export="Export a result", load_check="Check the load", after_match="Measure recovery after matches", real_change="Check for real change",
             availability="Simulate availability", return_plan="Lay out the return")


class _Mail(QObject):
    """Results cross to the interface thread through these signals."""
    done = Signal(str, object, object)     # key, ticket, answer
    failed = Signal(str, object, object)
    progress = Signal(float)


class Window(QMainWindow):
    def __init__(self, folder: str):
        super().__init__()
        self.session = Session(Lab(folder))
        self.stop, self.mail, self.threads = threading.Event(), _Mail(), QThreadPool(self)
        self.running: dict[str, tuple] = {}
        self.waiting: dict[str, tuple] = {}
        self.mail.done.connect(lambda key, ticket, answer: self._arrive(key, ticket, answer, None))
        self.mail.failed.connect(lambda key, ticket, error: self._arrive(key, ticket, None, error))
        self.mail.progress.connect(lambda share: self.pages["data"].progress(share))
        self.setWindowTitle("DynamisScience")
        self.pages = {k: page(self) for k, page in PAGES.items()}
        self.here = "questions" if self.session.twins else "data"
        self._frame()
        self.go(self.here)

    # frame -------------------------------------------------------------------------------------

    def _frame(self):
        self.navigation = {}
        nav = stack(text("DynamisScience", "head"), spacing=4, margin=12)
        nav.setObjectName("nav")
        self.nav = nav
        for i, (key, page) in enumerate(self.pages.items(), 1):
            b = button(page.title, lambda key=key: self.go(key), "nav", f"Alt+{i}")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            self.navigation[key] = b
            nav.layout().addWidget(b)
            QShortcut(QKeySequence(f"Alt+{i}"), self, lambda key=key: self.go(key))
        nav.layout().addStretch(1)
        self.line = QLineEdit()
        self.line.setAccessibleName("Ask or type a command")
        self.line.setPlaceholderText("Ask: 4 matches for the starters, with lighter training")
        self.line.returnPressed.connect(lambda: self.ask(self.line.text()))
        self.undo = button("Undo", self.back, tip="Ctrl+Z")
        QShortcut(QKeySequence.StandardKey.Undo, self, self.back)
        QShortcut(QKeySequence("Ctrl+K"), self, self.line.setFocus)
        asking = row(self.line, self.undo)
        asking.setObjectName("ask")
        asking.layout().setContentsMargins(24, 10, 24, 10)
        self.who, self.by, self.outcome, self.day = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        self.who.activated.connect(self._pick_who)
        self.by.activated.connect(lambda: self.change(group_by=self.by.currentData()))
        self.outcome.activated.connect(lambda: self.change(metric=self.outcome.currentData()))
        self.day.activated.connect(lambda: self.change(days=self.day.currentData()))
        parts, self.words, self.day_label = [], [], text("On the morning of", "soft", False)
        for name, box in (("Who", self.who), ("Group by", self.by), ("Outcome", self.outcome), ("On the morning of", self.day)):
            box.setAccessibleName(name)
            said = self.day_label if box is self.day else text(name, "soft", False)
            box.setToolTip(name)
            self.words += [said] if name != "Group by" else []
            parts += [said, box]
        self.scope = row(*parts, None)
        self.scope.setObjectName("scope")
        self.scope.layout().setContentsMargins(24, 8, 24, 8)
        self.card = stack(spacing=8)
        self.card.layout().setContentsMargins(24, 12, 24, 0)
        self.card.hide()
        self.book = QStackedWidget()
        for page in self.pages.values():
            self.book.addWidget(page.view)
        right = stack(asking, self.scope, self.card, self.book, spacing=0)
        right.layout().setStretchFactor(self.book, 1)
        body = row(nav, right, spacing=0)
        body.setObjectName("page")
        self.setCentralWidget(body)
        self.state = text("", wrap=False)
        self.statusBar().addWidget(self.state)
        self.statusBar().setSizeGripEnabled(False)
        self.setMinimumSize(QSize(980, 620))
        self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self) -> None:
        self.narrow = self.width() < 1180
        self.nav.setFixedWidth(148 if self.narrow else 200)
        for w in self.words:
            w.setVisible(not self.narrow and (w is not self.day_label or self.dated()))
        for page in self.pages.values():
            page.fit(self.narrow)

    def go(self, key: str, tool: str = "") -> None:
        self.here = key
        if tool:
            self.pages[key].tool = tool
        self.navigation[key].setChecked(True)
        self.navigation[key].setFocus()
        self.session.view.exploratory = False   # consent was for what the other page showed
        self.book.setCurrentWidget(self.pages[key].view)
        self.refresh()

    def refresh(self) -> None:
        """Redraw the bar and the page. A choice the data cannot answer is explained there, never an error."""
        try:
            self._bar()
            self.pages[self.here].load()
        except Refusal as error:
            self.forget("page")
            self.pages[self.here].blank(error)

    def dated(self) -> bool:
        """Whether the page answers for the day chosen above it; availability looks ahead by weeks of its own."""
        return self.here in ("scenario", "sim") and self.pages[self.here].tool != "available"

    def _bar(self) -> None:
        s = self.session
        shown = bool(s.twins) and self.here in ("twin", "scenario", "sim")
        self.scope.setVisible(shown)
        self.undo.setEnabled(bool(s.undo))
        if shown:
            choices = s.choices()
            if s.view.who not in [w for _, w in choices]:
                choices.append((s.who_label(), s.view.who))
            choose(self.who, [*choices, ("Choose athletes…", "pick")], s.view.who)
            numeric = [c for c in ("body_mass",) if c in s.roster.columns]
            choose(self.by, [("No groups", None), *((c.replace("_", " ").capitalize(), c) for c in [*s.categories(), *numeric])], s.view.group_by)
            choose(self.outcome, [(label(m), m) for m in s.metrics], s.view.metric)
            choose(self.day, [(f"{s.now + (s.on - s.now) * d // s.view.days:%a %d %b}, {d} days ahead", d) for d in sorted({7, 14, 21, 28, 42, s.view.days})], s.view.days)
            self.day.setVisible(self.dated())
            self.day_label.setVisible(self.dated() and not self.narrow)

    # changes -----------------------------------------------------------------------------------

    def attempt(self, action: Callable) -> bool:
        try:
            action()
            return True
        except (Refusal, ValueError) as error:
            self.tell(str(error).splitlines()[0])
            return False

    def change(self, **values) -> None:
        if self.attempt(lambda: self.session.change(**values)):
            self.refresh()

    def edit(self, quiet: bool = False, **values) -> None:
        """Edit the selected plan. ``quiet`` redraws the page without rebuilding the bar above it."""
        if self.attempt(lambda: self.session.edit(**values)):
            self.pages[self.here].load() if quiet else self.refresh()

    def select(self, index: int) -> None:
        self.session.view.selected = index
        if self.here == "sim":   # each simulation is about one plan, so consent does not carry to the next
            self.session.view.exploratory = False
        self.refresh()

    def add_plan(self):
        if self.attempt(self.session.add):
            self.refresh()

    def remove_plan(self):
        self.session.remove()
        self.refresh()

    def back(self):
        if self.session.back():
            self.refresh()

    def _pick_who(self):
        chosen = self.who.currentData()
        if chosen != "pick":
            return self.change(who=chosen)
        dialog, boxes = QDialog(self), {}
        dialog.setWindowTitle("Choose athletes")
        lines, now = QGridLayout(dialog), set(self.session.people())
        for i, a in enumerate(self.session.twins):
            boxes[a] = QCheckBox(self.named(a))
            boxes[a].setChecked(a in now and len(now) < len(self.session.twins))
            lines.addWidget(boxes[a], i // 3, i % 3)
        keys = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        keys.accepted.connect(dialog.accept)
        keys.rejected.connect(dialog.reject)
        lines.addWidget(keys, len(boxes) // 3 + 1, 0, 1, 3)
        picked = dialog.exec() and [a for a, b in boxes.items() if b.isChecked()]
        self.change(who=Who(athletes=picked)) if picked else self.refresh()

    # words and pictures shared by pages --------------------------------------------------------

    def tell(self, message: str) -> None:
        clear(self.card)
        self.card.layout().addWidget(frame("notice", self._line(message)))
        self.card.show()

    def _line(self, message: str) -> QWidget:
        line = row(text(message), button("Close", self.card.hide))
        line.layout().setStretch(0, 1)
        return line

    def named(self, athlete: str) -> str:
        found = self.session.roster.filter(self.session.roster["athlete"] == athlete)
        return f"{athlete}, {str(found['position'][0]).lower()}" if len(found) and "position" in found.columns and found["position"][0] else athlete

    def grouped(self, people: list[str]) -> list[tuple[str, list[str]]]:
        s = self.session
        found = group(s.roster, people, s.view.group_by if s.view.group_by in s.roster.columns else None, None)
        return [(g, [a for a in people if found[a] == g]) for g in dict.fromkeys(found.values())] if found else [("", people)]

    def history(self, people: list[str]) -> tuple[list, list]:
        """Average past load, and average test result as percent of own usual on days when at least half were tested."""
        load, tests = {}, {}
        for a in people:
            t = self.session.body(self.session.twins[a])
            shift = (date.fromisoformat(t["now"]) - self.session.now).days - len(t["series"]["dose"])
            for d, x in enumerate(t["series"]["dose"]):
                load[d + shift] = load.get(d + shift, 0) + x / len(people)
            usual = float(np.mean(t["series"]["value"]))
            for d, y in zip(t["series"]["day"], t["series"]["value"]):
                tests.setdefault(d + shift, []).append(100 * y / usual)
        return sorted(load.items()), sorted((d, float(np.mean(v))) for d, v in tests.items() if len(v) >= len(people) / 2)

    @staticmethod
    def swatch(slot: int) -> QIcon:
        picture = QPixmap(14, 4)
        picture.fill(look.slot(slot))
        return QIcon(picture)

    # work off the interface thread -------------------------------------------------------------

    @staticmethod
    def request(capability: str, **values):
        return CAPABILITIES[capability][0].model_validate(values)

    def work(self, key: str, job: Callable, done: Callable, failed: Callable | None = None, live: bool = False) -> None:
        """Run ``job`` elsewhere and ``done`` here. Per key one job runs and only the newest waits, so nothing queues up.

        An answer that something newer has replaced is dropped, except while dragging (``live``), where it keeps the picture moving.
        """
        ticket = (job, done, failed or (lambda error: self.tell(str(error))))
        if key in self.running:
            if key in ("page", "check"):
                self.waiting[key] = ticket
                if not live:
                    self.running[key] = None
            else:
                self.tell("The last one is still being worked on. Try again when it has finished.")
            return
        self.running[key] = ticket
        self.state.setText("Calculating…")

        def body():
            try:
                self.mail.done.emit(key, ticket, job())
            except Exception as error:  # noqa: BLE001  shown to the person in the interface thread
                self.mail.failed.emit(key, ticket, error)
        self.threads.start(body)

    def forget(self, key: str) -> None:
        self.waiting.pop(key, None)
        if key in self.running:
            self.running[key] = None

    def _arrive(self, key, ticket, answer, error):
        wanted = self.running.pop(key) is ticket
        newer = self.waiting.pop(key, None)
        if newer:
            self.work(key, *newer)
        elif not self.running:
            self.state.setText("")
        if not wanted:
            return
        if error is None:
            ticket[1](answer)
        elif not newer:
            if not isinstance(error, (Refusal, Cancelled, OSError)):
                import traceback
                traceback.print_exception(error)
                error = RuntimeError(f"Something went wrong: {type(error).__name__}: {error}")
            ticket[2](error)

    def idle(self) -> bool:
        return not self.running and not self.waiting

    def keep(self, capability: str, *requests) -> None:
        """Save exactly what is on screen to the evidence history."""
        def saved(out):
            self.tell(f"Saved as {', '.join(x['digest'][:12] for x in out)}. It is on the Evidence page and can be recomputed or exported.")
        self.work("save", lambda: [self.session.lab.call(capability, r) for r in requests], saved)

    # data and models ---------------------------------------------------------------------------

    def open_dataset(self, digest: str) -> None:
        self.card.hide()   # an open proposal is about the previous dataset
        self.session.open(digest)
        self.go("data")

    def add_sample(self):
        def job():
            with tempfile.TemporaryDirectory(dir=self.session.lab.store.folder) as scratch:
                files = generate_squad(scratch, injured=True)
                return self.session.lab.call("import_data", dict(name="Synthetic football squad", origin="SYNTHETIC", rights="Generated by DynamisScience", **{k: str(files[k]) for k in ("exposures", "tests", "roster", "injuries")}))
        self.work("import", job, lambda out: self.open_dataset(out["digest"]))

    def build_models(self, jobs: list[tuple[str, str]], dose: str) -> None:
        lab, dataset, shares, refused = self.session.lab, self.session.dataset, [0.0] * len(jobs), []
        self.stop.clear()

        def ticker(i):
            def tick(share):
                if self.stop.is_set():
                    raise Cancelled
                shares[i] = share
                self.mail.progress.emit(0.95 * sum(shares) / len(jobs))
            return tick

        def one(i):
            if self.stop.is_set():
                raise Cancelled
            try:
                lab.call("calibrate", dict(dataset=dataset, athlete=jobs[i][0], metric=jobs[i][1], dose=dose), tick=ticker(i))
            except Refusal as error:   # one athlete without enough data must not stop the others
                refused.append(f"{jobs[i][0]}, {label(jobs[i][1]).lower()}: {error}")
            ticker(i)(1.0)

        def job():
            with ThreadPoolExecutor(3) as workers:
                list(workers.map(one, range(len(jobs))))
            fresh = Session(lab)
            fresh.dataset = dataset
            fresh.reload()
            for (metric, measure), twins in fresh.built.items():  # every athlete with a model of this outcome, not only the new ones
                if measure == dose and len(twins) >= pool.MIN_ATHLETES:
                    try:
                        lab.call("pool", dict(twins=list(twins.values())))
                    except Refusal as error:
                        refused.append(f"Squad model of {label(metric).lower()}: {error}")

        def finish(message=""):
            self.pages["data"].progress(None)
            self.session.reload()
            self.go("data" if message or not self.session.twins else "questions")
            if message:
                self.tell(message)
        self.pages["data"].progress(0.0)
        self.work("build", job, lambda _: finish(f"{len(refused)} could not be built. " + " ".join(sorted(refused)[:3]) if refused else ""), lambda error: finish("Stopped. Models already built are kept." if isinstance(error, Cancelled) else str(error)))

    # questions and the assistant ---------------------------------------------------------------

    def answer(self, question: session.Question) -> None:
        if self.attempt(lambda: session.ask(self.session, question)):
            self.card.hide()
            self.go(question.page, question.tool or HOME.get(question.page, ""))

    def ask(self, words: str) -> None:
        s = self.session
        if not words.strip():
            return
        try:
            proposal = guide.propose(s.lab, words, s.dataset, team=s.team() if s.twins else None)
        except (Refusal, ValueError) as error:
            return self.tell(str(error))
        clear(self.card)
        lines = [text(f"Assistant proposal: {proposal.understood}", "head"), *(text(f"{i}. {STEPS[x.capability]}. {x.why}.", "soft") for i, x in enumerate(proposal.steps, 1)), *(text(note, "soft") for note in proposal.notes)]
        keys = [button("Run", lambda: self.run_proposal(proposal), "go")]
        if proposal.scenarios and proposal.steps[0].capability in ("squad", "rank"):
            keys.append(button("Edit as my plan", lambda: self.adopt(proposal)))
        self.card.layout().addWidget(frame("proposal", *lines, row(*keys, button("Discard", self.card.hide), None)))
        self.card.show()
        keys[0].setFocus()

    def adopt(self, proposal: guide.Proposal) -> None:
        """Take the proposal over as the plan on screen; from here on it is the person's own."""
        self.card.hide()
        s, asked = self.session, proposal.steps[0].request
        page, tool = OPENS[proposal.steps[0].capability]
        values: dict = {}
        if model := asked.get("twin") or next(iter(asked.get("twins", ())), None):   # show the outcome that was asked about, not the one on screen
            values = dict(metric=s.body(model)["metric"], exploratory=False)
        if "who" in asked and "scenarios" in asked or "plan" in asked:
            values |= dict(who=Who.model_validate(asked["who"]), plans=tuple(proposal.scenarios), selected=len(proposal.scenarios) - 1)
        elif "twin" in asked:
            days = 7 * asked["weeks"] if "weeks" in asked else len(asked["scenario"]["dose"])
            values |= dict(who=Who(athletes=[s.body(model)["athlete"]]), days=days, plans=(SquadScenario(name=session.USUAL),), selected=0)
        if values:
            s.change(**values)
        records = proposal.steps[0].capability in DESCRIBED
        if records:
            s.change(who=Who.model_validate(asked["who"]) if "who" in asked else Who(athletes=[asked["athlete"]]), **(dict(metric=asked["metric"]) if "metric" in asked else {}),
                     **(dict(days=(date.fromisoformat(asked["match"]) - s.now).days) if "match" in asked else {}))
            self.pages[page].records.adopt(asked)
        elif "on" in asked:
            s.view.days = (date.fromisoformat(asked["on"]) - s.now).days
        if not records:
            self.pages["sim"].adopt(asked)
        self.go(page, proposal.tool or tool)

    def run_proposal(self, proposal: guide.Proposal):
        def done(out):
            self.session.reload()
            self.adopt(proposal)
            if found := [x["digest"][:12] for x in out if x.get("digest")]:
                self.tell(f"The assistant ran this and saved it as {', '.join(found)}.")

        def failed(error):
            self.adopt(proposal)   # shows the same limits on the page, where they can be resolved or accepted
            self.tell(str(error))
        self.work("assistant", lambda: guide.approve(self.session.lab, proposal), done, failed)

    # window ------------------------------------------------------------------------------------

    def closeEvent(self, event):
        self.stop.set()
        self.waiting.clear()
        self.threads.waitForDone(15000)
        super().closeEvent(event)


def settle(window: Window, limit: float = 60.0) -> None:
    """For tests and scripted walkthroughs: process events until no work is left."""
    import time
    end = time.monotonic() + limit
    while time.monotonic() < end:
        QApplication.processEvents()
        if window.idle():
            QTimer.singleShot(0, lambda: None)
            QApplication.processEvents()
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)   # only a running event loop drops replaced widgets
            if window.idle():
                return
        time.sleep(0.005)
    raise TimeoutError("The workbench is still calculating.")


__all__ = ["Qt", "QWidget", "Window", "data", "settle"]
