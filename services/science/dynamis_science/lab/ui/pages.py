"""The workbench pages. Each reads the session, asks the lab for a preview off the interface thread, and shows it."""
from __future__ import annotations

import shutil
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QBoxLayout, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from .. import data, session, squad
from ..lab import MAX_HORIZON, Rank, Sensitivity, SquadSimulate, Stress, Sweep, design_ranges, summary_text
from ..response import Limit, Refusal
from ..session import QUESTIONS, label
from ..squad import PlanSpec, SquadScenario, Who
from . import look, marks
from .parts import Card, Dial, Tabs, button, choose, clear, frame, grid, row, scrolled, stack, text
from .records import TITLES, Records

TESTS_SHOWN = 112  # days


class Page:
    """``view`` is the widget; ``load`` is called whenever the session changes while the page is on screen."""
    title = ""

    def __init__(self, window):
        self.window, self.s = window, window.session
        self.head, self.sub = text(role="title"), text(role="soft")
        self.notice = stack()
        self.view = self.build()

    def fit(self, narrow: bool) -> None:
        """In a narrow window the side panel goes under the main part."""
        if records := getattr(self, "records", None):
            Page.fit(records, narrow)
        if split := getattr(self, "split", None):
            split.layout().setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
            self.side.setMinimumWidth(0 if narrow else 288)
            self.side.setMaximumWidth(16777215 if narrow else 288)

    def say(self, title: str, sub: str = "") -> None:
        self.head.setText(title)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))

    def blank(self, error: Exception) -> None:
        for name in ("work", "table", "key"):
            if isinstance(part := getattr(self, name, None), QWidget):
                part.hide()
        if records := getattr(self, "records", None):
            records.leave()
        self.say("Nothing to show for this choice")
        self.refused(error)

    def warn(self, *items: QWidget) -> None:
        clear(self.notice)
        self.notice.setVisible(bool(items))
        for item in items:
            self.notice.layout().addWidget(item)

    def left_out(self, found: list[dict]) -> None:
        """Who is missing from a result, why, and the way to include them when limits allow it."""
        if not found:
            return self.warn()
        shown = " ".join(f"{x['athlete']}: {x['reason']}" for x in found[:2]) + (f" And {len(found) - 2} more." if len(found) > 2 else "")
        items = [text(f"{len(found)} {'athlete is' if len(found) == 1 else 'athletes are'} left out", "head"), text(shown)]
        if not self.s.view.exploratory and any(x["acceptable"] for x in found):
            items.append(row(button("Include as exploratory", lambda: self.window.change(exploratory=True)), None))
        self.warn(frame("notice", *items))

    def tabs_for(self, first: tuple[str, str], *tools: str) -> None:
        """The page's own view and the answers from records that sit beside it."""
        self.tool, self.records = first[0], Records(self)
        self.tabs = Tabs([first, *((t, TITLES[t]) for t in tools)], self.switch, self.title)

    def switch(self, tool: str) -> None:
        self.tool, self.s.view.exploratory = tool, False
        self.window.refresh()

    def refused(self, error: Exception) -> None:
        """A refusal is an answer: say what is missing, and offer what would help."""
        offers = []
        if isinstance(error, Limit) and not self.s.view.exploratory:
            offers.append(button("Show as exploratory", lambda: self.window.change(exploratory=True)))
        self.warn(frame("notice", text(str(error)), *([row(*offers, None)] if offers else [])))


class DataPage(Page):
    title = "Data"

    def build(self):
        self.shown = None
        self.files: dict[str, str] = {}
        self.columns: dict[str, dict] = {}
        self.sets = QComboBox()
        self.sets.setAccessibleName("Dataset")
        self.sets.activated.connect(lambda: self.window.open_dataset(self.sets.currentData()))
        self.facts = text(role="soft")
        form = QWidget()
        lines = QFormLayout(form)
        lines.setContentsMargins(0, 0, 0, 0)
        self.name, self.rights = QLineEdit(), QLineEdit()
        self.name.setPlaceholderText("For example, First team 2026")
        self.rights.setPlaceholderText("Who may use this data, and for what")
        self.origin = QComboBox()
        self.origin.setAccessibleName("Origin")
        choose(self.origin, [("Measured", "EMPIRICAL"), ("Synthetic", "SYNTHETIC"), ("Not stated", "UNSTATED")], "UNSTATED")
        self.pickers = {}
        for role, title, hint in (("exposures", "Training file", "Athlete, date, status, and RPE with minutes or sets with reps and load"),
                                  ("tests", "Tests file", "Athlete, date, metric, value, unit"), ("roster", "Roster file, optional", "Athlete, position, role, body mass: anything to group by"),
                                  ("injuries", "Injury file, optional", "Athlete, date, return date, training or match, and kind. An empty return date means still out")):
            shown = text(hint, "small")
            match = button("Columns…", lambda role=role: self.map_columns(role))
            match.setEnabled(False)
            self.pickers[role] = (shown, match)
            lines.addRow(text(title, wrap=False), self.wide(button("Choose…", lambda role=role: self.pick(role)), match, shown))
        lines.addRow(text("Name", wrap=False), self.name)
        lines.addRow(text("Origin", wrap=False), row(self.origin, None))
        lines.addRow(text("Rights", wrap=False), self.rights)
        self.add = button("Add dataset", self.import_files, "go")
        self.dose = QComboBox()
        self.dose.setAccessibleName("Training measure")
        self.dose.activated.connect(lambda: self.load())
        self.build_button = button("Build models", self.make_models, "go")
        self.stop = button("Stop", lambda: self.window.stop.set())
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.ready = marks.table("Athletes and outcomes")
        self.stop.hide()
        self.bar.hide()
        return scrolled(stack(self.head, self.sub, self.notice, row(text("Dataset", wrap=False), self.sets, None), self.facts,
                              row(text("Training measure", wrap=False), self.dose, self.build_button, self.stop, None), self.bar, self.ready,
                              frame("card", text("Add data", "head"), form, row(self.add, button("Add a synthetic football squad", self.window.add_sample), None), spacing=10), None, margin=24))

    @staticmethod
    def wide(*items) -> QWidget:
        line = row(*items)
        line.layout().setStretch(len(items) - 1, 1)
        return line

    def load(self):
        found = self.s.lab.store.history("dataset/")
        choose(self.sets, [(f"{r['name'].split('/', 1)[1]}, version {r['version']}", r["digest"]) for r in found], self.s.dataset)
        free = shutil.disk_usage(self.s.lab.store.folder).free / 1e9
        where = f"Everything is saved in {self.s.lab.store.folder}, where {free:.0f} GB is free."
        for w in (self.sets, self.dose, self.build_button, self.ready):
            w.setEnabled(bool(found))
        self.warn(*([frame("notice", text(f"Only {free:.1f} GB is free on this disk. Move the workspace to a disk with more room before adding data."))] if free < 2 else []))
        if not self.s.dataset:
            self.facts.setText("")
            self.ready.setRowCount(0)
            return self.say("Add training and test data to begin", where)
        body = self.s.body(self.s.dataset)
        aside = sum(x["set_aside"] for x in body["sources"].values())
        self.say(body["name"], f"{ {'SYNTHETIC': 'Synthetic data', 'EMPIRICAL': 'Measured data', 'UNSTATED': 'Origin not stated'}[body['origin']]}. {where}")
        self.facts.setText(" ".join(f"{x['file']}: {x['used']:,} of {x['rows']:,} rows used." for x in body["sources"].values())
                           + (f" {aside:,} rows set aside, first because {next(p[0]['reason'] for p in body['set_aside'].values() if p)}." if aside else ""))
        known = next((self.s.body(d)["dose"] for twins in self.s.models.values() for d in twins.values()), None)
        keep = self.dose.currentData() if self.shown == self.s.dataset else known   # a measure chosen for another dataset means nothing here
        self.shown = self.s.dataset
        choose(self.dose, [(v[0], k) for k, v in data.DOSES.items()], keep)
        self.window.work("check", lambda: self._check(keep), self.show_ready)

    def _check(self, dose):
        """Without a choice, use the training measure that makes most athletes usable."""
        found = {d: self.s.lab.preview("check_data", self.window.request("check_data", dataset=self.s.dataset, dose=d))["rows"] for d in ([dose] if dose else data.DOSES)}
        best = max(found, key=lambda d: sum(r["ready"] for r in found[d]))
        return best, found[best]

    def show_ready(self, answer):
        dose, rows = answer
        self.dose.setCurrentIndex(self.dose.findData(dose))
        built = {(a, m) for (m, measure), twins in self.s.built.items() if measure == dose for a in twins}
        todo = [r for r in rows if r["ready"] and (r["athlete"], r["metric"]) not in built]
        self.todo = [(r["athlete"], r["metric"]) for r in todo]
        self.build_button.setText(f"Build {len(todo)} models" if todo else "All models built" if built else "Nothing to build")
        self.build_button.setEnabled(bool(todo) and "build" not in self.window.running)
        marks.fill(self.ready, [("Athlete", 120, False), ("Outcome", 170, False), ("Test days", 90, True), ("State", 0, False)], [
            [r["athlete"], label(r["metric"]) if r["metric"] else "", r["test_days"], "Model built" if (r["athlete"], r["metric"]) in built else "Ready" if r["ready"] else r["reason"]] for r in rows], 32, False)
        self.ready.setFixedHeight(min(330, 36 + 32 * len(rows)))

    def pick(self, role):
        name, _ = QFileDialog.getOpenFileName(self.view, "Choose a file", "", "Tables (*.csv *.tsv *.txt *.xlsx *.parquet)")
        if name:
            self.take(role, name)

    def take(self, role: str, name: str):
        try:
            frame_, _ = data.read(name)
        except Refusal as error:
            return self.window.tell(str(error))
        self.files[role], self.columns[role] = name, data.propose_mapping(frame_, role)
        shown, match = self.pickers[role]
        self.headers = getattr(self, "headers", {}) | {role: frame_.columns}
        missing = [f for f in data.REQUIRED[role] if f not in self.columns[role]]
        shown.setText(Path(name).name + (f". Choose the column for {', '.join(missing)}." if missing else f", {len(frame_):,} rows. Columns recognised."))
        match.setEnabled(True)

    def map_columns(self, role: str):
        dialog = QDialog(self.view)
        dialog.setWindowTitle("Match columns")
        lines, boxes = QFormLayout(dialog), {}
        for field in {"tests": data.TESTS, "exposures": data.EXPOSURES, "roster": data.ROSTER, "injuries": data.INJURIES}[role]:
            boxes[field] = QComboBox()
            choose(boxes[field], [("Not in this file", None), *((c, c) for c in self.headers[role])], self.columns[role].get(field))
            lines.addRow(field.replace("_", " ").capitalize() + (" (needed)" if field in data.REQUIRED[role] else ""), boxes[field])
        keys = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        keys.accepted.connect(dialog.accept)
        keys.rejected.connect(dialog.reject)
        lines.addRow(keys)
        if dialog.exec():
            self.columns[role] = {f: b.currentData() for f, b in boxes.items() if b.currentData()}
            missing = [f for f in data.REQUIRED[role] if f not in self.columns[role]]
            self.pickers[role][0].setText(Path(self.files[role]).name + (f". Choose the column for {', '.join(missing)}." if missing else ". Columns matched."))

    def import_files(self):
        if not {"exposures", "tests"} <= set(self.files):
            return self.window.tell("Choose a training file and a tests file first.")
        if not self.name.text().strip():
            self.name.setFocus()
            return self.window.tell("Give the dataset a name.")
        request = dict(name=self.name.text().strip(), origin=self.origin.currentData(), rights=self.rights.text(), exposures=self.files["exposures"], tests=self.files["tests"],
                       roster=self.files.get("roster"), exposure_columns=self.columns["exposures"], test_columns=self.columns["tests"], roster_columns=self.columns.get("roster"),
                       injuries=self.files.get("injuries"), injury_columns=self.columns.get("injuries"))
        self.window.work("import", lambda: self.s.lab.call("import_data", request), lambda out: self.window.open_dataset(out["digest"]))

    def make_models(self):
        self.window.build_models(self.todo, self.dose.currentData())

    def progress(self, share: float | None):
        for w in (self.stop, self.bar):
            w.setVisible(share is not None)
        for w in (self.build_button, self.add, self.sets):
            w.setEnabled(share is None)
        self.bar.setValue(int(1000 * (share or 0)))


class QuestionPage(Page):
    title = "Questions"

    def build(self):
        self.say("What do you need to decide?", "Each question opens a lab already set up. Change who, when and what from there.")
        self.list = stack(spacing=18)
        return scrolled(stack(self.head, self.sub, self.notice, self.list, None, margin=24, spacing=12))

    def load(self):
        clear(self.list)
        for section in dict.fromkeys(q.section for q in QUESTIONS):
            cards = []
            for q in (q for q in QUESTIONS if q.section == section):
                reason = session.available(self.s, q)
                if q.page and not reason:
                    b = Card()
                    b.setProperty("kind", "question")
                    b.clicked.connect(lambda _=False, q=q: self.window.answer(q))
                    b.setAccessibleName(f"{q.title} {q.detail}")
                    inside = stack(text(q.title), text(q.detail, "small"), spacing=2)
                    inside.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                    layout = QVBoxLayout(b)
                    layout.setContentsMargins(12, 8, 12, 8)
                    layout.addWidget(inside)
                    cards.append(b)
                else:
                    cards.append(frame("quiet", text(q.title), text(reason, "small"), spacing=2))
            self.list.layout().addWidget(stack(text(section, "head"), grid(cards)))


class TwinPage(Page):
    title = "Twin lab"

    def build(self):
        self.tabs_for(("models", "Models"), "load", "after", "change", "programme")
        self.table = marks.table("Athlete models")
        self.table.itemSelectionChanged.connect(self.detail)
        self.table.cellActivated.connect(lambda r, c: self.plan())   # double-click or Enter
        self.side = stack(spacing=8)
        self.key = text("Each point is a test against the athlete’s own average, the latest four darker. The short-term effect is the fatigue from training twice the usual load; grey is what the athlete’s own tests say alone. Double-click an athlete to plan with them.", "small")
        body = self.split = row(stack(self.table, self.key, None), stack(self.side, None), spacing=20)
        return scrolled(stack(self.tabs, self.head, self.sub, self.notice, body, self.records.view, None, margin=24))

    def load(self):
        s = self.s
        clear(self.side)
        self.warn()
        self.tabs.pick(self.tool)
        self.split.setVisible(self.tool == "models")
        if self.tool != "models" and s.twins:
            return self.records.load(self.tool)
        self.records.leave()
        self.window.forget("page")
        if not s.twins:
            self.table.hide()
            self.key.hide()
            return self.say("No models yet", "Build the athletes’ models on the Data page.")
        self.table.show()
        self.key.show()
        name, people = label(s.view.metric).lower(), s.people()
        pooled, found = s.body(s.pools[s.view.metric]) if s.view.metric in s.pools else None, [s.body(s.twins[a]) for a in people]
        own = sum(t["status"] == "SUPPORTED" for t in found)
        if s.use():
            self.say(f"Training moves {name} in this squad", f"Held-out tests are forecast better with training than without, summed over {len(pooled['twins'])} athletes. "
                     f"{own} of the {len(people)} shown show it on their own, so each model borrows from the squad and keeps the athlete’s own tests.")
        else:
            self.say(f"No squad-wide training signal for {name}" if not own else f"{own} of {len(people)} athletes show a training signal for {name}",
                     "For the others, knowing the training does not improve forecasts of unseen tests. They can be compared from their tests, but a plan’s effect on them is unknown.")
        effects = {r["athlete"]: r["effects"]["fast"] for r in pooled["athletes"]} if s.use() else {}
        low, high = -45.0, 15.0
        shown = [x for e in effects.values() for x in (e["squad"]["low95"], e["squad"]["high95"])]
        if shown:
            low, high = min(-10.0, *shown) * 1.1, max(10.0, *shown) * 1.1
        rows = [[dict(text=""), dict(text=""), "", dict(text="Percent", mark=("axis", low, high, "%")), ""]] if effects else []
        self.at = [None] * len(rows)
        for group, members in self.window.grouped(people):
            if group:
                rows.append([dict(text=f"{group}, {len(members)}", bold=True, span=5), "", "", "", ""])
                self.at.append(None)
            for a in members:
                t = s.body(s.twins[a])
                y, end = np.array(t["series"]["value"]), len(t["series"]["dose"])
                percent, days = 100 * (y / y.mean() - 1), np.array(t["series"]["day"]) - (end - TESTS_SHOWN)
                latest = percent[-4:].mean()
                changed = abs(latest) > 2 * 100 * t["parameters"]["sigma"]["median"] / y.mean() / 2
                e = effects.get(a)
                basis = "Own signal and squad" if s.use() and t["status"] == "SUPPORTED" else "Through the squad" if s.use() else "Own signal" if t["status"] == "SUPPORTED" else "Tests only"
                rows.append([a, dict(text=f"{len(y)} test days, latest {marks.number(percent[-1], 1, True)}%", mark=("tests", [(float(d), float(p)) for d, p in zip(days, percent) if d >= 0], TESTS_SHOWN, 4)),
                             f"{marks.number(latest, 1, True)}%, {'beyond noise' if changed else 'within noise'}",
                             dict(text=f"{e['squad']['mean']:.0f}% ({e['squad']['low95']:.0f} to {e['squad']['high95']:.0f})".replace("-", "−"),
                                  mark=("interval", low, high, [(e["squad"]["low95"], e["squad"]["mean"], e["squad"]["high95"], 0)], True, (e["alone"]["low95"], e["alone"]["high95"]))) if e else "",
                             basis])
                self.at.append(a)
        marks.fill(self.table, [("Athlete", 110, False), ("Tests, last 16 weeks", 0, False), ("Latest four tests", 170, True),
                                ("Short-term effect of double load", 0, False), ("Model", 160, False)], rows)
        if (first := next((i for i, a in enumerate(self.at) if a), None)) is not None:
            self.table.selectRow(first)

    def detail(self):
        picked = self.table.currentRow()
        clear(self.side)
        a = self.at[picked] if 0 <= picked < len(self.at) else None
        if not a:
            return
        t = self.s.body(self.s.twins[a])
        g, unit, d = t["gate"], t["unit"], marks.digits(t["unit"])
        add = self.side.layout().addWidget
        add(text(f"{a}, {label(t['metric']).lower()}", "head"))
        add(button("Plan with this athlete", self.plan, "go"))
        add(text("Forecasting the next unseen test", "head"))
        for name, value in (("With training", g["mae"]), (f"Without training, {'drifting level' if g['baseline'] == 'level' else 'trend'}", g["baseline_mae"]), ("Repeating the last test", g["last_value_mae"])):
            add(row(text(name, "soft", False), None, text(f"{marks.number(value, d + 1)} {unit}", wrap=False)))
        add(text(f"Average error over {g['forecasts']} tests. Log-score gain {marks.number(g['gain'], 1, True)}; more than 4, and twice its error of {g['gain_se']:.1f}, is needed.", "small"))
        add(text("Limits", "head"))
        weeks = [7 * x for x in t["dose_range"]["28"]]
        add(text(f"Checked to {t['horizon']} days ahead. Four-week load on record: {weeks[0]:,.0f} to {weeks[1]:,.0f} {t['dose_unit']} a week.", "small"))
        add(text("Assumptions", "head"))
        for line in t["assumptions"]:
            add(text(line, "small"))
        versions = [r for r in self.s.lab.store.history(f"twin/{a}/{t['metric']}/") if r["kind"] == "twin"]
        add(text(f"Revision {versions[0]['version']} of {len(versions)}, {self.s.twins[a][:10]}. Refitted when data changes; earlier revisions are kept.", "small"))

    def plan(self):
        a = self.at[self.table.currentRow()] if self.table.currentRow() >= 0 else None
        if a:
            self.window.change(who=Who(athletes=[a]))
            self.window.go("scenario", "plans")


class ScenarioPage(Page):
    title = "Scenario lab"

    def build(self):
        self.tabs_for(("plans", "Plans"), "back")
        self.difference, self.lowest = True, False
        self.chart = marks.TimeChart()
        self.chart.day_changed.connect(self.drag)
        self.dragging = None
        self.shown = Tabs([("difference", "Difference"), ("level", "Percent of usual")], self.show_as, "Chart shows")
        self.order = Tabs([("group", "By group"), ("lowest", "Lowest first")], self.order_by, "Order")
        self.ladder = marks.table("Difference for each athlete")
        self.ladder.cellActivated.connect(self.open_athlete)
        self.save = button("Save result", self.keep)
        self.work = stack(row(self.shown, None, text("Drag a coloured bar to change that day.", "small", False)), self.chart, row(text("Who gains and who loses", "head", False), None, self.order, self.save), self.ladder,
                          text("Model results from observed training, not proven effects. Group rows describe these athletes, not the position in general.", "small"))
        self.plans = stack(spacing=6)
        self.name = QLineEdit()
        self.name.setAccessibleName("Plan name")
        self.name.editingFinished.connect(lambda: self.name.text().strip() != self.plan.name and self.window.edit(name=self.name.text()))
        put = lambda key, scale=1: lambda v: self.window.edit(**{key: v / scale})  # noqa: E731
        self.dials = dict(
            volume=Dial("Training volume", 0, 200, 5, lambda v: f"{v}% of usual", put("volume", 100)), taper_days=Dial("Taper length", 0, 21, 1, lambda v: f"{v} days", lambda v: self.window.edit(taper_days=v)),
            taper_cut=Dial("Taper depth", 0, 100, 5, lambda v: f"{v}% less", put("taper_cut", 100)), adherence=Dial("Sessions completed", 50, 100, 5, lambda v: f"{v}%", put("adherence", 100)),
            matches=Dial("Matches", 0, 8, 1, lambda v: f"{v} in {self.s.view.days} days" if v else "As usual", lambda v: self.window.edit(matches=int(v))),
            minutes=Dial("Minutes in each", 0, 120, 5, lambda v: f"{v} min", put("minutes")), rest_after=Dial("Days off after a match", 0, 3, 1, lambda v: str(v) if v else "None", lambda v: self.window.edit(rest_after=v)))
        self.own = QCheckBox("Use each athlete’s expected minutes")
        self.own.clicked.connect(lambda on: self.window.edit(minutes="expected_minutes" if on else 90.0))
        self.only = QComboBox()
        self.only.setAccessibleName("Applies to")
        self.only.activated.connect(lambda: self.window.edit(only=self.only.currentData()))
        self.reset = button("Undo single-day edits", lambda: self.window.edit(days={}))
        self.support = stack(spacing=6)
        self.side = stack(text("Plans", "head"), self.plans, self.name, *self.dials.values(), self.own, text("Applies to", wrap=False), self.only, self.reset, text("What supports this", "head"), self.support, None)
        self.side.setFixedWidth(288)
        body = row(stack(self.tabs, self.head, self.sub, self.notice, self.work, self.records.view, None), self.side, spacing=24)
        return scrolled(stack(body, margin=24))

    def fit(self, narrow):
        Page.fit(self.records, narrow)
        self.side.setFixedWidth(236 if narrow else 288)   # the controls stay beside the chart they change

    @property
    def plan(self):
        return self.s.view.plans[self.s.view.selected]

    def load(self):
        s = self.s
        self.tabs.pick(self.tool)
        if self.tool == "back" and s.twins:
            self.side.hide()
            self.work.hide()
            return self.records.load(self.tool)
        self.records.leave()
        usable = bool(s.twins) and s.signal()
        if not usable:
            self.window.forget("page")
        self.side.setVisible(usable)
        if not usable:
            self.work.hide()
            self.warn()
            return self.say(f"Plans cannot be compared on {label(s.view.metric).lower()} yet" if s.twins else "No models yet",
                            "Knowing the training does not improve forecasts of unseen tests here, so any effect of a plan would be a guess. Choose another outcome." if s.twins else "Build the athletes’ models on the Data page.")
        self.controls()
        request = SquadSimulate.model_validate(s.compare())
        self.window.work("page", lambda: self.compute(request), self.show, self.refuse, live=self.dragging is not None)

    def compute(self, request):
        out = self.s.lab.preview("squad", request)
        return out, self.window.history([r["athlete"] for r in out["result"]["athletes"]])

    def refuse(self, error):
        self.work.setVisible(self.dragging is not None)   # hiding the chart would drop the bar in hand
        self.say(f"{self.s.who_label()}: this comparison cannot be made")
        self.refused(error)

    def show(self, answer):
        out, (load, tests) = answer
        s, rows = self.s, out["result"]["athletes"]
        self.result = out
        self.work.show()
        self.say(*session.describe(s, out))
        self.left_out(out["left_out"])
        single = len(rows) == 1
        lines, unit, scale = [dict(p) for p in out["result"]["timeline"]][:len(s.view.plans)], "%", 1.0
        if single:
            t = s.body(s.twins[rows[0]["athlete"]])
            unit, scale = out["unit"], float(np.mean(t["series"]["value"])) / 100
            lines = [{**p, **{k: {e: [v * scale for v in x] for e, x in p[k].items()} for k in ("percent", "difference")}} for p in lines]
        chosen = min(s.view.selected, len(lines) - 1)
        name = label(s.view.metric)
        apart = self.difference and len(lines) > 1
        title = f"Difference from {s.view.plans[0].name.lower()}, {'% of usual' if unit == '%' else unit}" if apart else f"{name}, {unit}" if single else f"{name}, average percent of own usual"
        spec = s.spec()
        self.chart.show_plans(s.now, load, [(d, v * scale) for d, v in tests], lines, chosen, apart, title, "Load per day" + ("" if single else ", average"),
                              {d for m in spec.matches if 0 <= (d := (m - s.now).days) < s.view.days}, out["status"] == "EXPLORATORY")
        self.shown.setVisible(len(lines) > 1)
        self.shown.pick("difference" if self.difference else "level")
        self.shown.buttons["level"].setText("Score" if single else "Percent of usual")
        self.order.setVisible(not single and bool(s.view.group_by))
        self.order.pick("lowest" if self.lowest else "group")
        self.table(out, unit, single)
        clear(self.support)
        horizon = min(s.body(s.twins[r["athlete"]])["horizon"] for r in rows)
        pooled = s.body(s.use()[0]) if s.use() else None
        for head, line in ((("Squad evidence", f"Training improves forecasts of unseen tests by {pooled['gate']['gain']:.0f} log-score points across {len(pooled['twins'])} athletes; more than 4 is needed.") if pooled else
                            ("Each athlete’s own evidence", "Only athletes whose own tests show a training signal are included.")),
                           (f"{len(rows)} of {len(s.people())} included", "Loads beyond what an athlete has done are left out unless you ask."), (f"Checked to {horizon} days ahead", f"These plans run {s.view.days} days.")):
            self.support.layout().addWidget(stack(text(head), text(line, "small"), spacing=0))

    def table(self, out, unit, single):
        s, key = self.s, "difference" if single else "percent"
        many = range(1, len(s.view.plans))
        if not many:
            return self.ladder.hide()
        self.ladder.show()
        pick = max(1, min(s.view.selected, len(s.view.plans) - 1))
        spans = lambda scenarios: [(scenarios[k][key]["low95"], scenarios[k][key]["mean"], scenarios[k][key]["high95"], k) for k in many]  # noqa: E731
        every = [v for r in out["result"]["athletes"] for a, _, b, _ in spans(r["scenarios"]) for v in (a, b)]
        low, high = min(0.0, *every), max(0.0, *every)
        pad = (high - low or 1) * 0.06
        low, high, d = low - pad, high + pad, marks.digits(unit)
        tail = "%" if unit == "%" else f" {unit}"
        def line(name, scenarios, bold=False, athlete=None):
            x = scenarios[pick][key]
            words = "; ".join(f"{s.view.plans[k].name} {marks.number(m, d, True)}{tail} ({marks.number(a, d, True)} to {marks.number(b, d, True)})" for a, m, b, k in spans(scenarios))
            return [dict(text=name, bold=bold, value=athlete), dict(text=words, mark=("interval", low, high, spans(scenarios))), dict(text=marks.number(x["mean"], d, True) + tail, bold=bold), dict(text=marks.chance(scenarios[pick]["chance_higher"]), bold=bold)]
        rows, by = [["", dict(text=f"Difference in {unit}", mark=("axis", low, high, "%" if unit == "%" else "")), "", ""]], {r["athlete"]: r for r in out["result"]["athletes"]}
        groups = {g["group"]: g for g in out["result"]["groups"]}
        if self.lowest or not s.view.group_by or single:
            order = sorted(by.values(), key=lambda r: r["scenarios"][pick][key]["mean"])
            rows += [line(self.window.named(r["athlete"]), r["scenarios"], athlete=r["athlete"]) for r in order]
        else:
            for name in dict.fromkeys(r["group"] for r in by.values()):
                members = [r for r in by.values() if r["group"] == name]
                rows.append(line(f"{name}, average of {len(members)}", groups[name]["scenarios"], True) if len(members) > 1 else [dict(text=name, bold=True, span=4), "", "", ""])
                rows += [line(self.window.named(r["athlete"]), r["scenarios"], athlete=r["athlete"]) for r in members]
        marks.fill(self.ladder, [("Athlete", 190, False), (f"Difference from {s.view.plans[0].name.lower()}, 95% interval", 0, False), (s.view.plans[pick].name, 120, True), ("Chance higher", 110, True)], rows, 34 if len(many) < 3 else 44)

    def controls(self):
        s, spec = self.s, self.s.spec()
        held = QApplication.focusWidget() in self.plans.findChildren(QWidget)
        clear(self.plans)
        for i, p in enumerate(s.view.plans):
            b = button(("Reference: " if not i else "") + p.name, lambda i=i: self.window.select(i), "plan")
            b.setCheckable(True)
            b.setChecked(i == s.view.selected)
            b.setIcon(self.window.swatch(i))
            self.plans.layout().addWidget(b)
            if held and i == s.view.selected:
                b.show()   # focus is refused while hidden
                b.setFocus()
        add, drop = button("Add plan", self.window.add_plan), button("Remove", self.window.remove_plan)
        add.setEnabled(len(s.view.plans) < session.MAX_PLANS)
        drop.setEnabled(s.view.selected > 0)
        self.plans.layout().addWidget(row(add, drop, None))
        if not self.name.hasFocus():
            self.name.setText(self.plan.name)
        rpe = all(s.body(d)["dose"] == "session_rpe" for d in s.twins.values())
        most = len(session.guide.match_days(s.now, s.on, 99))
        self.dials["taper_days"].limits(0, min(42, s.view.days))
        self.dials["matches"].limits(0, most)
        for key, value in dict(volume=100 * spec.volume, taper_days=spec.taper_days, taper_cut=100 * spec.taper_cut, adherence=100 * spec.adherence, matches=sum(s.now <= m < s.on for m in spec.matches),
                               minutes=spec.minutes if isinstance(spec.minutes, float) else 90, rest_after=spec.rest_after).items():
            self.dials[key].put(value)
        named = isinstance(spec.minutes, str)
        self.dials["matches"].setVisible(rpe)
        self.dials["rest_after"].setVisible(rpe and bool(spec.matches))
        self.dials["minutes"].setVisible(rpe and bool(spec.matches) and not named)
        self.own.setVisible(rpe and bool(spec.matches) and "expected_minutes" in s.roster.columns)
        self.own.setChecked(named)
        self.reset.setVisible(bool(spec.days))
        choices = [("Everyone shown", Who()), *((n + " only", w) for n, w in s.choices()[1:])]
        if s.only() not in [w for _, w in choices]:
            choices.append((s.who_label(s.only()) + " only", s.only()))
        choose(self.only, choices, s.only())

    def drag(self, day: int, share: float, finished: bool):
        """``share`` is of the bar's height when the drag began; a negative one only ends the drag."""
        when, days = self.s.now + timedelta(days=day), self.s.spec().days
        if self.dragging is None:
            self.dragging = days.get(when, 1.0)
        base = self.dragging
        if finished:
            self.dragging = None
        if share >= 0:
            self.window.edit(days={**days, when: round(min(5.0, base * share), 3)}, quiet=not finished)
        else:
            self.window.refresh()

    def show_as(self, key):
        self.difference = key == "difference"
        self.load()

    def order_by(self, key):
        self.lowest = key == "lowest"
        self.load()

    def open_athlete(self, r, c):
        if a := self.ladder.item(r, 0).data(marks.VALUE):
            self.window.change(who=Who(athletes=[a]))

    def keep(self):
        self.window.keep("squad", self.s.compare())


class SimPage(Page):
    title = "Simulation lab"

    def build(self):
        self.records = Records(self)
        self.tool, self.top, self.scale, self.mix, self.missed = "match", 3, "own", {}, 2
        self.tabs = Tabs([("match", "Match day"), ("below", "Below usual"), ("available", "Availability"), ("taper", "Taper map"), ("miss", "Session value"), ("matters", "What matters")], self.switch, "Simulation")
        self.under = QComboBox()
        self.under.setAccessibleName("Under the plan")
        self.under.activated.connect(lambda i: self.window.select(i))
        self.under_label = text("Under the plan", "soft", False)
        self.save = button("Save result", self.keep)
        self.body = stack(spacing=12)
        self.table = marks.table("Results")
        self.table.cellClicked.connect(self.clicked)
        self.table.cellActivated.connect(self.clicked)   # Enter
        self.charts = [marks.CountChart() for _ in range(session.MAX_PLANS)]
        self.captions = [text(role="head") for _ in self.charts]
        self.foot = text(role="small")
        self.scales = Tabs([("own", "Own usual"), ("units", "Raw"), ("mass", "Body mass")], self.scale_by, "Compare by")
        self.places = Dial("Places", 1, 1, 1, lambda v: f"Top {v}", self.set_places)
        self.weights = stack(spacing=6)
        self.side = stack(text("Compare by", "head"), self.scales, self.places, self.weights, text("What this is not", "head"),
                          text("These are expected levels on a test, not match performance. Skill, tactics, opponent and health are not in this data, and published links between jump tests and match output are weak.", "small"),
                          text("Below usual means more than 5% under the athlete’s own average.", "small"), None)
        main = stack(self.table, *(w for pair in zip(self.captions, self.charts) for w in pair), self.foot, None)
        self.split = row(main, self.side, spacing=24)
        return scrolled(stack(self.tabs, self.head, self.sub, row(self.under_label, self.under, self.save, None), self.notice, self.split, self.records.view, None, margin=24))

    def adopt(self, asked: dict):
        """Settings from an approved assistant request, so the page shows what was run."""
        self.top, self.scale, self.missed = asked.get("top", self.top), asked.get("scale", "own"), asked.get("missed", 2)
        self.mix = {m: round(100 * w) for m, w in asked.get("weights", {}).items()}

    def scale_by(self, scale):
        self.scale = scale
        self.window.refresh()

    def set_places(self, value):
        self.top = value
        self.window.refresh()

    def request(self):
        """(capability, typed requests, one per plan for the count of athletes below usual)."""
        s = self.s
        if self.tool in ("match", "below"):
            people = s.people()
            if len(people) < 2:
                raise Refusal("Choose at least two athletes to compare.")
            self.top = min(self.top, len(people) - 1)
            if self.tool == "below":
                return "rank", [Rank.model_validate(s.rank(1, plan=p)) for p in s.view.plans]
            return "rank", [Rank.model_validate(s.rank(self.top, self.scale, {m: w / 100 for m, w in self.mix.items()} or None))]
        athlete, base = s.single()
        weeks = max(1, s.view.days // 7)
        if self.tool == "taper":
            return "sweep", [Sweep(**base, weeks=weeks, taper_days=[d for d in (0, 3, 5, 7, 10, 14, 21) if d <= s.view.days], taper_cuts=[0.2, 0.3, 0.4, 0.5, 0.6])]
        if self.tool == "matters":
            return "sensitivity", [Sensitivity(**base, weeks=weeks, ranges=design_ranges())]
        members, _, roster = s.lab.members(list(s.twins.values()), s.use())
        plan = squad.build_plan(next(m for m in members if m.athlete == athlete), s.view.plans[s.view.selected], roster, s.now, s.on)
        return "stress", [Stress(**base, scenario=dict(name=plan.name, dose=list(plan.dose), adherence=plan.adherence, begins=plan.begins), missed=self.missed)]

    def ahead(self, days: int) -> date:
        """The date that many days into this athlete's own forecast, which starts when their records end."""
        return date.fromisoformat(self.s.body(self.s.twins[self.s.people()[0]])["now"]) + timedelta(days=days)

    def load(self):
        s = self.s
        self.window.forget("page")
        self.tabs.pick(self.tool)
        self.warn()
        records = self.tool == "available" and bool(s.twins)
        self.split.setVisible(not records)
        self.save.setVisible(not records)
        if records:
            self.under.hide()
            self.under_label.hide()
            return self.records.load(self.tool)
        self.records.leave()
        self.foot.setText("")
        picking = self.tool in ("match", "miss")
        self.under.setVisible(picking)
        self.under_label.setVisible(picking and not self.window.narrow)
        choose(self.under, [(p.name, i) for i, p in enumerate(s.view.plans)], s.view.selected)
        self.side.setVisible(self.tool == "match")
        for w in (self.table, *self.captions, *self.charts):
            w.hide()
        self.save.setEnabled(False)
        if not s.twins:
            return self.say("No models yet", "Build the athletes’ models on the Data page.")
        self.scales.pick(self.scale)
        self.places.limits(1, max(1, len(s.people()) - 1))
        self.places.put(self.top)
        self.mix = {m: w for m, w in self.mix.items() if m in s.models}
        self.weight_controls()
        try:
            capability, requests = self.request()
        except Refusal as error:
            self.say("Choose one athlete" if self.tool in ("taper", "miss", "matters") else "Choose more athletes", str(error))
            if self.tool in ("taper", "miss", "matters"):
                self.warn(grid([button(a, lambda a=a: self.window.change(who=Who(athletes=[a]))) for a in s.people()[:24]], 8))
            else:
                self.warn(row(button("Compare everyone", lambda: self.window.change(who=Who())), None))
            return
        self.window.work("page", lambda: [s.lab.preview(capability, r) for r in requests], self.show, self.refuse)

    def refuse(self, error):
        self.say(f"{self.s.who_label()}: this cannot be answered yet")
        self.refused(error)

    def show(self, found):
        self.save.setEnabled(True)
        getattr(self, f"show_{self.tool}")(found)
        if any(x["status"] == "EXPLORATORY" for x in found):
            self.head.setText(f"Exploratory: {self.head.text()}")
            said = list(dict.fromkeys((f"{x['athlete']}: " if "athlete" in x else "") + x["message"] for f in found for x in f["limits"]))
            self.notice.layout().addWidget(frame("notice", text("Beyond what the data supports", "head"), text(" ".join(said[:3]) + (f" And {len(said) - 3} more." if len(said) > 3 else ""))))
            self.notice.show()

    def show_match(self, found):
        out, s = found[0], self.s
        self.left_out(out["left_out"])
        rows, one = sorted(out["combined"], key=lambda r: (-r["chance_top"], r["expected_rank"])), len(out["outcomes"]) == 1
        first = {r["athlete"]: r for r in out["outcomes"][0]["athletes"]}
        best = [r["athlete"] for r in rows[:self.top]]
        close = sum(r["chance_top"] > 0.1 for r in rows)
        names = best[0] if len(best) == 1 else ", ".join(best[:-1]) + " and " + best[-1]
        clear_cut = min(r["chance_top"] for r in rows if r["athlete"] in best) > 0.8
        unit = out["outcomes"][0]["unit"]
        how = "Outcomes combined with your weights." if not one else f"{label(s.view.metric)}, " + dict(own="each athlete against their own usual.", units=f"in {unit}.", mass="divided by body mass to the power 0.67.")[self.scale]
        self.say(f"{names} {'is' if len(best) == 1 else 'are'} most likely to test highest on {s.on:%A %d %B}",
                 ("They stand clear of the others. " if clear_cut else f"It is close: {close} athletes have a real chance of the top {self.top if self.top > 1 else 'place'}. ") + how)
        lines = [["", dict(text="Place", mark=("axis", 1.0, float(len(rows)), "place")), "", "", "", ""]]
        for r in rows:
            x = first[r["athlete"]]
            level = f"{marks.number(x['mean'], 1, True)}%" if self.scale == "own" else f"{marks.number(x['mean'], marks.digits(unit))} {unit if self.scale == 'units' else ''}"
            lines.append([dict(text=self.window.named(r["athlete"]), value=r["athlete"]), dict(text=f"{r['rank_low95']} to {r['rank_high95']}", mark=("interval", 1.0, float(len(rows)), [(r["rank_low95"], r["expected_rank"], r["rank_high95"], 0)], False)),
                          dict(text=marks.chance(r["chance_top"]), mark=("meter", r["chance_top"])), marks.chance(r["chance_top"]), level if one else marks.chance(r.get("top_under_any_weights")), marks.chance(x["chance_below"])])
        marks.fill(self.table, [("Athlete", 160, False), (f"Place, 1 to {len(rows)}, 95% interval", 0, False), (f"Chance of top {self.top}", 130, False), ("", 80, False),
                                (("Against usual" if self.scale == "own" else "Expected") if one else "Under any weights", 140, True), ("Below usual" if one else f"Below usual, {label(out['outcomes'][0]['metric']).lower()}", 110 if one else 210, True)], lines, 34)
        self.table.show()
        self.foot.setText(("The share of all possible weightings that keep an athlete on top shows how far the answer rests on your weights. " if not one else "") + "Select an athlete to plan with them.")

    def show_below(self, found):
        s, plan = self.s, self.s.view.selected
        self.left_out(found[plan]["left_out"])
        counts = [f["outcomes"][0]["below_count"] for f in found]
        mean = [sum(i * c for i, c in enumerate(x)) for x in counts]
        last = max(1, *(max(i for i, c in enumerate(x) if c > 0.004) for x in counts)) + 1
        tallest = max(max(x) for x in counts)
        total = len(found[plan]["outcomes"][0]["athletes"])
        self.say(f"{'Probably none' if mean[plan] < 0.5 else f'About {mean[plan]:.0f}'} of {total} athletes would be below usual under “{s.view.plans[plan].name}”",
                 f"{s.who_label()}, {label(s.view.metric).lower()} on {s.on:%A %d %B}. Below usual means more than 5% under the athlete’s own average.")
        for i, (caption, chart, x) in enumerate(zip(self.captions, self.charts, counts)):
            caption.setText(f"{s.view.plans[i].name}: about {mean[i]:.1f} athletes")
            chart.show_counts(x, i, last, tallest, s.view.plans[i].name)
            caption.show()
            chart.show()
        rows = {r["athlete"]: [r["chance_below"]] for r in found[plan]["outcomes"][0]["athletes"]}
        order = sorted(rows, key=lambda a: -rows[a][0])[:8]
        cell = lambda f, a: next((marks.chance(r["chance_below"]) for r in f["outcomes"][0]["athletes"] if r["athlete"] == a), "Left out")  # noqa: E731
        marks.fill(self.table, [("Most likely to be below", 0, False), *((p.name, 150, True) for p in s.view.plans)], [[dict(text=self.window.named(a), value=a), *(cell(f, a) for f in found)] for a in order])
        self.table.show()

    def show_taper(self, found):
        out, r = found[0], found[0]["result"]
        cells = [(v, x, y) for y, line in zip(r["y"], r["delta"]) for x, v in zip(r["x"], line) if v is not None and x > 0]
        if not cells:
            return self.say("Every taper here is lighter than this athlete’s recorded training")
        value, days, cut = max(cells)
        most = max(abs(c[0]) for c in cells) or 1
        d = marks.digits(out["unit"])
        self.say(f"A {days:.0f}-day taper cutting {cut:.0%} gives the largest expected gain on this grid, {session.signed(value, out['unit'])}" if value > 0 else "No taper on this grid beats the usual week",
                 f"{self.s.people()[0]}, on {self.ahead(7 * max(1, self.s.view.days // 7)):%A %d %B}, against the usual week. A dash is lighter than anything on record. The map shows model results, not a recommendation.")
        marks.fill(self.table, [("Cut", 80, False), *((f"{x:.0f} days", 0, False) for x in r["x"])], [
            [f"{y:.0%}", *(dict(text="–", tip="Lighter than recorded training") if v is None else
                           dict(text=(t := marks.number(v, d, True)), mark=("heat", abs(v) / most if t.strip("0.") else 0, v > 0, t), value=(int(x), y)) for x, v in zip(r["x"], line))] for y, line in zip(r["y"], r["delta"])])
        self.table.show()
        self.foot.setText(f"Expected difference in {out['unit']}. Select a cell to open it as a plan with its uncertainty.")

    def show_miss(self, found):
        out, r, s = found[0], found[0]["result"], self.s
        effects = r["session_effects"]
        when = lambda d: f"{self.ahead(d):%A %d %B}"  # noqa: E731
        best, worst = max(effects, key=lambda e: e["effect"]), min(effects, key=lambda e: e["effect"])
        self.say(f"{when(best['day'])} is worth keeping most: {session.signed(best['effect'], out['unit'])}" if best["effect"] > 0 else "No session adds to the result on this date",
                 f"{s.people()[0]}, {s.view.plans[s.view.selected].name.lower()}, value of each session on {s.on:%A %d %B}." + (f" {when(worst['day'])} costs the most, because its fatigue has not cleared by then." if worst["effect"] < 0 else ""))
        reach = max(abs(e["effect"]) for e in effects) or 1
        d = marks.digits(out["unit"]) + 1
        marks.fill(self.table, [("Session", 200, False), (f"Change if done instead of missed, {out['unit']}", 0, False), ("", 110, True)], [
            ["", dict(text="Scale", mark=("axis", -reach * 1.1, reach * 1.1)), ""], *([when(e["day"]), dict(text=marks.number(e["effect"], d, True), mark=("interval", -reach * 1.1, reach * 1.1, [(min(0, e["effect"]), e["effect"], max(0, e["effect"]), s.view.selected)])),
             marks.number(e["effect"], d, True)] for e in effects)], 30)
        self.table.show()
        self.foot.setText(f"A session that costs on this date may still build later. Missing {self.missed} sessions could cost at most " + session.signed(-r["loss_from_missed"], out["unit"]) + ".")

    def show_matters(self, found):
        out, athlete = found[0], self.s.people()[0]
        names = {"volume": "Training volume, ±8%", "taper_days": "Taper length, 0 to 10 days", "taper_cut": "Taper depth, 0 to 30%", "adherence": "Sessions completed, 90 to 100%", "model uncertainty": "Not knowing this athlete’s response"}
        rows = sorted(out["result"]["inputs"], key=lambda i: -i["total"])
        unknown = rows[0]["name"] == "model uncertainty"
        self.say(f"Not knowing how {athlete} responds matters more than any plan choice" if unknown else f"{names[rows[0]['name']].split(',')[0]} matters most for {athlete}",
                 ("More tests would help more than fine-tuning the plan. " if unknown else "") + f"On {self.ahead(7 * max(1, self.s.view.days // 7)):%A %d %B}.")
        share = lambda v: f"{max(0.0, v):.0%}"  # noqa: E731
        marks.fill(self.table, [("Source", 270, False), ("Share of the spread in outcomes", 0, False), ("Alone", 90, True), ("With interactions", 140, True)],
                   [[names[i["name"]], dict(text=share(i["total"]), mark=("meter", i["total"])), share(i["first"]), share(i["total"])] for i in rows])
        self.table.show()

    def weight_controls(self):
        shown = (tuple(self.s.models), tuple(self.mix))
        if shown == getattr(self, "weights_for", None):   # rebuilding a slider while it moves would drop it
            return
        self.weights_for = shown
        clear(self.weights)
        add = self.weights.layout().addWidget
        if len(self.s.models) < 2:
            return
        if not self.mix:
            return add(button("Combine outcomes", lambda: self.combine({m: 100 // len(self.s.models) for m in self.s.models})))
        add(text("Your weights", "head"))
        for m, w in self.mix.items():
            dial = Dial(label(m), 0, 100, 5, lambda v: f"{v}%", lambda v, m=m: self.combine({**self.mix, m: v}))
            dial.put(w)
            add(dial)
        add(button("Use one outcome", lambda: self.combine({})))

    def combine(self, mix):
        if set(mix) != set(self.mix):   # another outcome brings limits nobody has seen yet
            self.s.view.exploratory = False
        self.mix = mix
        self.window.refresh()

    def clicked(self, r, c):
        item = self.table.item(r, c if self.tool == "taper" else 0)
        value = item and item.data(marks.VALUE)
        if self.tool == "taper" and value:
            days, cut = value
            name = f"{days}-day taper, −{cut:.0%}"
            self.window.change(plans=(SquadScenario(name=session.USUAL), SquadScenario(name=name, plan=PlanSpec(taper_days=days, taper_cut=cut))), selected=1)
            self.window.go("scenario", "plans")
        elif self.tool in ("match", "below") and value:
            self.window.change(who=Who(athletes=[value]))
            self.window.go("scenario", "plans")

    def keep(self):
        capability, requests = self.request()
        self.window.keep(capability, *requests)


class EvidencePage(Page):
    title = "Evidence"
    KINDS = dict(dataset="Dataset", twin="Athlete model", pool="Squad model", squad="Plan comparison", rank="Athlete comparison", sweep="Taper map", stress="Session value", sensitivity="What matters", simulation="Simulation",
                 load_check="Load", after_match="After a match", real_change="Real change", programme="Programme", availability="Availability", return_plan="Return plan")

    def build(self):
        self.say("Evidence", "Every saved result keeps its data, model, settings and code version. Nothing here can be edited or overwritten.")
        self.table = marks.table("Saved results")
        self.table.itemSelectionChanged.connect(self.detail)
        self.table.setMinimumHeight(260)
        self.events = marks.table("Activity")
        self.events.setMinimumHeight(220)
        self.summary = text()
        self.replay = button("Recompute and compare", self.recompute)
        self.export = button("Export…", self.save_as)
        self.check = button("Check every file", self.verify)
        return stack(self.head, self.sub, self.notice, row(self.replay, self.export, self.check, None), self.table, self.summary, text("Activity", "head"), self.events, margin=24)

    def load(self):
        store, keep = self.s.lab.store, (getattr(self, "rows", None) and self.picked() or {}).get("digest")
        self.rows = store.history()
        marks.fill(self.table, [("Kind", 170, False), ("Name", 0, False), ("Version", 80, True), ("Saved", 160, False), ("Identity", 130, False)], [
            [self.KINDS.get(r["kind"], r["kind"]), self.name(r), r["version"], self.when(r["created_at"]), r["digest"][:12]] for r in self.rows], 32, False)
        states = dict(done="Done", refused="Declined", cancelled="Stopped")
        marks.fill(self.events, [("When", 160, False), ("Who", 120, False), ("What", 160, False), ("Result", 90, False), ("Reason", 0, False)], [
            [self.when(e["at"]), e["actor"].capitalize(), e["action"].replace("_", " ").capitalize(), states.get(e["status"], e["status"]), e["detail"].get("reason", "")] for e in store.events(100)], 30, False)
        if self.rows:
            self.table.selectRow(next((i for i, r in enumerate(self.rows) if r["digest"] == keep), 0))
        self.detail()

    @staticmethod
    def name(r) -> str:
        parts = r["name"].split("/")[1:] or ["Chosen athletes"]
        return ", ".join(p if r["kind"] == "dataset" else label(p) if p in data.METRICS else data.DOSES[p][0] if p in data.DOSES else p for p in parts)

    @staticmethod
    def when(stamp: str) -> str:
        from datetime import datetime
        return f"{datetime.fromisoformat(stamp).astimezone():%d %b %Y, %H:%M}"

    def picked(self):
        r = self.table.currentRow()
        return self.rows[r] if 0 <= r < len(self.rows) else None

    def detail(self):
        r = self.picked()
        self.export.setEnabled(bool(r))
        self.replay.setEnabled(bool(r) and r["kind"] != "dataset")
        if not r:
            return self.summary.setText("")
        b = self.s.body(r["digest"])
        words = [f"{ {'SYNTHETIC': 'Synthetic data', 'EMPIRICAL': 'Measured data'}.get(b['origin'], 'Origin not stated')}."]
        if b.get("status"):
            words.append({"SUPPORTED": "Training signal supported.", "NOT SUPPORTED": "Training signal not supported."}.get(b["status"], b["status"].capitalize() + "."))
        words += [x["message"] for x in b.get("limits", [])[:2]]
        if "environment" in b:
            words.append(f"Code {b['environment']['code'][:10]}, Python {b['environment']['python']}, NumPy {b['environment']['numpy']}.")
        self.summary.setText(" ".join(words))

    def recompute(self):
        r = self.picked()
        def done(out):
            same = "" if out["same_code"] else " The code has changed since it was saved."
            self.warn(frame("card", text(f"Every number matches when recomputed.{same}" if out["matches"] else
                                         f"It differs when recomputed: {out['where']} by {out['largest_relative_difference']:.2g}.{same}")))
            self.load()
        self.window.work("file", lambda: self.s.lab.call("replay", dict(digest=r["digest"])), done)

    def save_as(self):
        r = self.picked()
        name, _ = QFileDialog.getSaveFileName(self.view, "Export result", f"{r['kind']}-{r['digest'][:12]}.zip", "Zip archive (*.zip)")
        if name:
            self.window.work("file", lambda: self.s.lab.call("export", dict(digest=r["digest"], path=name)), lambda out: self.window.tell(f"Exported {out['objects']} linked records to {Path(out['path']).name}."))

    def verify(self):
        def done(out):
            bad = len(out["damaged"]) + len(out["missing"])
            fine = not bad and out["sqlite"] == "ok"
            self.warn(frame("card" if fine else "notice", text(f"{out['objects']} records and {out['files']} files are intact." if fine else
                                                               f"{bad or 'Some'} items are damaged or missing. Restore this workspace from a backup.")))
        self.window.work("file", self.s.lab.store.verify, done)


__all__ = ["MAX_HORIZON", "DataPage", "EvidencePage", "QuestionPage", "ScenarioPage", "SimPage", "TwinPage", "date", "look", "summary_text"]
