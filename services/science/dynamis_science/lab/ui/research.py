"""Native synthetic study with linked plots and an inspectable saved record."""
import json

import pyqtgraph as pg
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QPlainTextEdit, QSpinBox

from .parts import button, row, stack, text


class ResearchPage:
    title = "Research"
    tool = ""

    def __init__(self, window):
        self.window = window
        self.lab = window.session.lab
        self.day, self.count = QSpinBox(), QSpinBox()
        for box, name, high, low, value in [(self.day, "As of day", 28, 2, 14), (self.count, "Pulse budget", 6, 1, 3)]:
            box.setRange(low, high)
            box.setValue(value)
            box.setAccessibleName(name)
        self.velocity = QCheckBox("Include velocity")
        self.velocity.setChecked(True)
        self.track = QComboBox()
        self.track.setAccessibleName("Study stage")
        self.track.addItems(["Data / force", "Data / velocity", "Digital twin", "Simulated pulse",
                             "Scenarios", "Crossover experiment", "Evidence"])
        self.track.setCurrentIndex(2)
        self.plot = pg.PlotWidget(background="#14242e")
        self.plot.setAccessibleName("Study plot")
        self.plot.setAntialiasing(True)
        self.plot.showGrid(x=False, y=True, alpha=.2)
        self.record = QPlainTextEdit()
        self.record.setReadOnly(True)
        self.record.setAccessibleName("Evidence and model assumptions")
        self.note = text()
        self.status = text()
        self.save = button("Approve and freeze", lambda: window.attempt(self.freeze))
        self.export = button("Export", self.write)
        self.previous = QComboBox()
        self.previous.setAccessibleName("Frozen revision")
        self.run = None
        self.view = stack(text("Pulse study   /   Synthetic research", "head"),
                          row(text("As of day"), self.day, text("Pulse budget"), self.count, self.velocity, None),
                          row(self.track, None, button("Preview", lambda: window.attempt(self.preview)), self.save),
                          self.plot, self.record, self.note,
                          row(self.previous, button("Reopen", lambda: window.attempt(self.reopen)), self.export, None), self.status,
                          margin=16)
        self.track.currentIndexChanged.connect(self.draw)
        self.day.valueChanged.connect(self.invalidate)
        self.count.valueChanged.connect(self.invalidate)
        self.velocity.toggled.connect(self.invalidate)
        self.invalidate()

    def fit(self, narrow):
        self.previous.setMaximumWidth(140 if narrow else 240)

    def load(self):
        if self.run is None:
            self.preview()
        self.history()

    def history(self):
        self.previous.clear()
        for obj in self.lab.store.history():
            if obj["kind"] == "research":
                self.previous.addItem(obj["digest"][:12], obj["digest"])
        if not self.previous.count():
            self.previous.setPlaceholderText("No frozen runs")

    def invalidate(self):
        self.run = None
        self.plot.clear()
        self.record.clear()
        self.note.setText("Inputs changed. Preview the revised study before freezing.")
        self.status.clear()
        self.save.setEnabled(False)
        self.export.setEnabled(False)

    def blank(self, error):
        self.invalidate()
        self.status.setText(str(error))

    def preview(self):
        request = dict(cutoff=self.day.value(), budget=self.count.value(), velocity=self.velocity.isChecked())
        self.run = self.lab.look("research", request)
        self.status.setText("Preview only. Fixed Gaussian model and 500 draws per design. Ask for a synthetic pulse study to review the default plan.")
        self.save.setEnabled(True)
        self.export.setEnabled(False)
        self.draw()

    def freeze(self):
        saved = self.lab.call("research", self.run["request"])
        if saved["result"] != self.run["result"]:
            self.blank("Preview no longer matches. Inspect the saved revision.")
            return
        self.history()
        self.previous.setCurrentIndex(self.previous.findData(saved["digest"]))
        self.reopen()

    def reopen(self):
        digest = self.previous.currentData()
        if not digest:
            return
        saved = self.lab.store.get(digest, "research")
        request = saved["request"]
        self.day.setValue(request["cutoff"])
        self.count.setValue(request["budget"])
        self.velocity.setChecked(request["velocity"])
        self.run = dict(digest=digest, **saved)
        self.save.setEnabled(False)
        self.export.setEnabled(True)
        self.status.setText("Frozen synthetic revision  /  " + digest[:16])
        self.draw()

    def write(self):
        path, _ = QFileDialog.getSaveFileName(self.view, "Export synthetic evidence", "pulse.zip", "ZIP (*.zip)")
        if path:
            self.window.attempt(lambda: self.lab.call("export", dict(path=path, digest=self.run["digest"])))

    def draw(self):
        if not self.run:
            return
        i = self.track.currentIndex()
        data = self.run["result"]
        steps = data["state"]["history"]
        scenarios = data["scenarios"]
        self.plot.clear()
        self.record.setVisible(i == 6)
        self.plot.setVisible(i != 6)
        if i == 6:
            self.record.setPlainText(json.dumps(self.run, indent=2))
            self.note.setText("Exploratory synthetic evidence. Inspect assumptions, protocol and provenance.")
            return
        xlab = "Event day"
        if i < 2:
            key = ("force", "velocity")[i]
            rows = [v["sample"] for v in steps if v["sample"]["modality"] == key]
            x, y = [v["event"] for v in rows], [v["value"] for v in rows]
            ylabel = ("Peak force (N)", "Velocity (m/s)")[i]
            caption = f"{len(rows)} synthetic observations available by cutoff." if rows else "Velocity excluded."
        elif i == 2:
            x = [v["sample"]["event"] for v in steps]
            y = [v["filtered"]["mean"] for v in steps]
            bounds = [self.plot.plot(x, [v["filtered"][k] for v in steps], pen=pg.mkPen("#518994", width=1)) for k in ("low","high")]
            self.plot.addItem(pg.FillBetweenItem(*bounds, brush=(70,177,188,65)))
            ylabel = "Latent state (SD)"
            p = data["state"]["forecast"]["force"]
            caption = f"Filtered mean and 95% band. Next-day force forecast {p['mean']:.1f} N (95% interval {p['low']:.1f} to {p['high']:.1f})."
        elif i == 3:
            pulse = scenarios["pulse"]
            x, y = pulse["seconds"], pulse["newtons"]
            xlab, ylabel = "Seconds", "Force (N)"
            caption = f"Assumed half-sine at forecast mean. Signed impulse {pulse['impulse_ns']:.2f} N s."
        elif i == 4:
            x = [d["repetitions"] for d in scenarios["designs"]]
            y = [d["lower_tail_ns"] for d in scenarios["designs"]]
            xlab, ylabel = "Pulse count", "Impulse (N s)"
            caption = "Mean of lowest 10% of simulated impulses. Assumed correlation 0.5. No adaptation inferred."
        else:
            fit = data["trial"]["fit"]
            people = list(fit["people"].values())
            x, y = list(range(1,len(people)+1)), [v["mean"] for v in people]
            self.plot.plot(x, [v["observed"] for v in people], pen=None, symbol="x", symbolPen="#ffc773")
            xlab, ylabel = "Participant", "B minus A (N)"
            caption = f"Separate randomized study. Gold crosses show paired differences. Pooled posterior {fit['posterior_mean']:.2f} N (SD {fit['posterior_sd']:.2f})."
        self.plot.setLabel("bottom", xlab)
        self.plot.setLabel("left", ylabel)
        self.plot.plot(x, y, pen=None if i in (0,1,5) else pg.mkPen("#66ded1", width=2),
                       symbol=None if i == 3 else "o", symbolSize=6, symbolBrush="#66ded1")
        self.plot.enableAutoRange()
        self.note.setText(caption)
