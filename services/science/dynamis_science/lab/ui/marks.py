"""Painted table cells and the draggable time chart."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyledItemDelegate, QTableWidget, QTableWidgetItem

from . import look

MARK = Qt.ItemDataRole.UserRole + 1
VALUE = Qt.ItemDataRole.UserRole + 2
MINUS = "−"


def number(x: float, digits: int = 1, sign: bool = False) -> str:
    text = f"{0.0 if abs(x) < 0.5 * 10**-digits else x:{'+' if sign else ''},.{digits}f}".replace("-", MINUS)
    return text.lstrip("+") if sign and not abs(x) >= 0.5 * 10**-digits else text


def chance(p: float | None) -> str:
    return "" if p is None else "over 99%" if p > 0.99 else "under 1%" if p < 0.01 else f"{p:.0%}"


def digits(unit: str) -> int:
    return {"N": 0, "m/s": 3}.get(unit, 1)


def ticks(low: float, high: float, most: int = 5) -> list[float]:
    step = next(s for k in range(-3, 6) for m in (1, 2, 5) if (high - low) / (s := m * 10.0**k) <= most)
    return [round(v, 6) for v in np.arange(np.ceil(low / step) * step, high + step * 1e-6, step)]


def places(shown: list[float]) -> int:
    """Decimals that keep neighbouring axis labels apart."""
    step = min((b - a for a, b in zip(shown, shown[1:])), default=1.0)
    return max(0, -int(np.floor(np.log10(step) + 1e-9)))


class Marks(QStyledItemDelegate):
    """Draws an interval, a small run of tests, a meter or an axis from the cell's MARK data. The cell's text stays readable to a screen reader."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.data(MARK):
            option.text = ""

    def paint(self, painter: QPainter, option, index):
        super().paint(painter, option, index)
        mark = index.data(MARK)
        if not mark:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(option.rect).adjusted(10, 0, -10, 0)
        getattr(self, f"_{mark[0]}")(painter, box, *mark[1:])
        painter.restore()

    @staticmethod
    def _x(box, low, high):
        return lambda v: box.left() + box.width() * min(1.0, max(0.0, (v - low) / (high - low)))

    def _interval(self, painter, box, low, high, rows, zero=True, behind=None):
        x, gap = self._x(box, low, high), min(11.0, box.height() / (len(rows) + 1))
        if zero and low <= 0 <= high:
            painter.fillRect(QRectF(x(0), box.top() + 3, 1, box.height() - 6), look.token("strong"))
        if behind:
            painter.fillRect(QRectF(x(behind[0]), box.center().y() - 5, x(behind[1]) - x(behind[0]), 10), look.token("line"))
        for i, (a, mean, b, slot) in enumerate(rows):
            y = box.center().y() + (i - (len(rows) - 1) / 2) * gap
            painter.setPen(QPen(look.slot(slot), 3))
            painter.drawLine(QPointF(x(a), y), QPointF(max(x(b), x(a) + 1), y))
            painter.setPen(QPen(look.slot(slot), 2))
            painter.setBrush(look.token("bg"))
            painter.drawEllipse(QPointF(x(mean), y), 4, 4)

    def _axis(self, painter, box, low, high, suffix=""):
        x = self._x(box, low, high)
        painter.setPen(look.token("soft"))
        painter.setFont(look.font(size=12))
        whole = suffix == "place"
        shown = [v for v in ticks(low, high) if not whole or v == int(v)]
        for v in shown:
            painter.drawText(QRectF(x(v) - 40, box.top(), 80, box.height()), Qt.AlignmentFlag.AlignCenter, number(v, places(shown), low < 0) + ("" if whole else suffix))

    def _tests(self, painter, box, points, span, recent):
        painter.fillRect(QRectF(box.left(), box.center().y(), box.width(), 1), look.token("line"))
        painter.setPen(Qt.PenStyle.NoPen)
        for i, (day, percent) in enumerate(points):
            painter.setBrush(look.token("ink" if i >= len(points) - recent else "bar"))
            painter.drawEllipse(QPointF(box.left() + box.width() * day / span, box.center().y() - max(-12, min(12, percent))), 2.4, 2.4)

    def _meter(self, painter, box, share):
        bar = QRectF(box.left(), box.center().y() - 5, box.width(), 10)
        painter.fillRect(bar, look.token("line"))
        painter.fillRect(QRectF(bar.left(), bar.top(), bar.width() * min(1, max(0, share)), 10), look.token("ink"))

    def _heat(self, painter, box, strength, positive, text):
        colour = look.slot(1 if positive else 2)
        colour.setAlphaF(0.08 + 0.55 * strength)
        if strength:
            painter.fillRect(box.adjusted(-9, 1, 9, -1), colour)
        painter.setPen(look.token("ink"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


def table(name: str) -> QTableWidget:
    t = QTableWidget()
    t.setAccessibleName(name)
    t.setItemDelegate(Marks(t))
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.verticalHeader().hide()
    t.horizontalHeader().setFixedHeight(32)
    t.horizontalHeader().setHighlightSections(False)
    t.setShowGrid(False)
    t.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    t.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    t.setTabKeyNavigation(False)
    return t


def fill(t: QTableWidget, columns: list[tuple], rows: list[list], height: int = 36, grow: bool = True) -> None:
    """``columns`` are (title, width or 0 to stretch, right aligned). A cell is text, or a dict of text, mark, value, bold, tip."""
    t.clear()
    t.clearSpans()
    t.setColumnCount(len(columns))
    t.setRowCount(len(rows))
    for c, (title, width, right) in enumerate(columns):
        header = QTableWidgetItem(title)
        header.setTextAlignment((Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter)
        t.setHorizontalHeaderItem(c, header)
        t.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive if width else QHeaderView.ResizeMode.Stretch)
        if width:
            t.setColumnWidth(c, width)
    for r, row in enumerate(rows):
        t.setRowHeight(r, height)
        for c, cell in enumerate(row):
            cell = cell if isinstance(cell, dict) else dict(text=str(cell))
            item = QTableWidgetItem(cell.get("text", ""))
            item.setTextAlignment((Qt.AlignmentFlag.AlignRight if columns[c][2] else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter)
            item.setData(MARK, cell.get("mark"))
            item.setData(VALUE, cell.get("value"))
            item.setToolTip(cell.get("tip", cell.get("text", "") if cell.get("mark") or len(cell.get("text", "")) > 40 else ""))
            if cell.get("bold"):
                item.setFont(look.font(True))
            if cell.get("soft"):
                item.setForeground(look.token("soft"))
            t.setItem(r, c, item)
            if cell.get("span"):
                t.setSpan(r, c, 1, cell["span"])
    if grow:  # the page scrolls, not the table
        t.setFixedHeight(32 + height * len(rows) + 4)
        t.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)


class _Dates(pg.AxisItem):
    now = date(2026, 1, 1)

    def tickStrings(self, values, scale, spacing):
        return ["Now" if v == 0 else f"{(d := self.now + timedelta(days=int(v))).day} {d:%b}" for v in values]


class TimeChart(pg.GraphicsLayoutWidget):
    """Outcome above, daily load below, one time axis. Future bars can be dragged, or changed with the arrow keys."""
    day_changed = Signal(int, float, bool)      # day from now, share of its present load, finished

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(400)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Time chart")
        self.dates = _Dates(orientation="bottom")
        self.top = self.addPlot(row=0, col=0)
        self.low = self.addPlot(row=1, col=0, axisItems=dict(bottom=self.dates))
        self.ci.layout.setRowStretchFactor(0, 5)
        self.ci.layout.setRowStretchFactor(1, 2)
        self.low.setXLink(self.top)
        for plot in (self.top, self.low):
            plot.setMenuEnabled(False)
            plot.hideButtons()
            plot.setMouseEnabled(False, False)
            plot.getAxis("left").setWidth(52)
        self.plans, self.selected, self.held, self.at_day = [], 0, None, 0

    def show_plans(self, now: date, history: list[tuple[int, float]], tests: list[tuple[int, float]], plans: list[dict], selected: int, difference: bool, title: str, load_title: str, matches: set[int], dashed: bool):
        """``plans`` are timeline rows of the squad capability; colours follow their position."""
        self.plans, self.selected, self.dates.now = plans, selected, now
        self.setBackground(look.token("bg"))
        key, days = "difference" if difference else "percent", len(plans[0]["load"])
        past = 14 if difference else 84
        for plot, name in ((self.top, title), (self.low, load_title)):
            plot.clear()
            plot.setTitle(name, color=look.token("soft").name(), size="9pt", justify="left")
            for side in ("left", "bottom"):
                axis = plot.getAxis(side)
                axis.setPen(look.token("line"))
                axis.setTextPen(look.token("soft"))
                axis.setStyle(tickFont=look.font(size=12), tickLength=0)
            plot.showGrid(y=True, alpha=0.12)
        self.top.getAxis("bottom").setStyle(showValues=False)
        self.top.addItem(pg.InfiniteLine(0, pen=pg.mkPen(look.token("strong"))))
        self.low.addItem(pg.InfiniteLine(0, pen=pg.mkPen(look.token("strong"))))
        self.top.addItem(pg.InfiniteLine(days, pen=pg.mkPen(look.token("ink"), style=Qt.PenStyle.DashLine)))
        x = np.arange(days + 1)
        chosen = plans[selected][key]
        colour = look.slot(selected)
        colour.setAlphaF(0.16)
        edges = [pg.PlotCurveItem(x, np.array(chosen[end]), pen=pg.mkPen(0, 0, 0, 0)) for end in ("low95", "high95")]
        for edge in edges:
            self.top.addItem(edge)
        self.top.addItem(pg.FillBetweenItem(*edges, brush=colour))
        for i, p in sorted(enumerate(plans), key=lambda q: q[0] == selected):
            self.top.plot(x, p[key]["mean"], pen=pg.mkPen(look.slot(i), width=3 if i == selected else 2, style=Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine))
        seen = [] if difference else [t for t in tests if t[0] >= -past]
        if seen:
            self.top.plot(*zip(*seen), pen=None, symbol="o", symbolSize=7, symbolBrush=look.token("ink"), symbolPen=pg.mkPen(look.token("bg")))
        old = [h for h in history if h[0] >= -past]
        self.low.addItem(pg.BarGraphItem(x=[h[0] for h in old], height=[h[1] for h in old], width=0.62, brush=look.token("bar"), pen=None))
        load = plans[selected]["load"]
        self.low.addItem(pg.BarGraphItem(x=np.arange(days), height=load, width=0.62, brush=look.slot(selected), pen=None))
        top = max([*load, *(h[1] for h in old), 1])
        if matches:
            self.low.plot([d for d in sorted(matches)], [load[d] + top * 0.09 for d in sorted(matches)], pen=None, symbol="o", symbolSize=8, symbolBrush=None, symbolPen=pg.mkPen(look.token("ink"), width=1.5))
        values = [v for i, p in enumerate(plans) for v in ([*p[key]["low95"], *p[key]["high95"]] if i == selected else p[key]["mean"])] + [t[1] for t in seen]
        pad = max((max(values) - min(values)) * 0.08, 0.05)
        self.top.setYRange(min(values) - pad, max(values) + pad, padding=0)
        self.low.setYRange(0, top * 1.2, padding=0)
        self.low.getAxis("left").setTicks([[(v, number(v, 0)) for v in ticks(0, top, 2)]])
        self.top.setXRange(-past - 0.5, days + 0.8, padding=0)
        step = 7 if past + days < 60 else 14
        self.dates.setTicks([[(d, self.dates.tickStrings([d], 1, 1)[0]) for d in range(-(past // step) * step, days + 1, step)]])
        self._marker(self.at_day if self.hasFocus() else None)
        decimals = places(ticks(min(values), max(values) + 1e-9)) + 1
        self.setAccessibleDescription(f"{title}. On the last day, " + "; ".join(f"{p['name']} {number(p[key]['mean'][-1], decimals, difference)}" for p in plans)
                                      + ". Left and right arrows choose a planned day, up and down change its load.")

    def _marker(self, day):
        if getattr(self, "_mark", None) is not None:
            self.low.removeItem(self._mark)
        self._mark = None
        if day is not None and self.plans and day < len(self.plans[self.selected]["load"]):
            self._mark = pg.LinearRegionItem((day - 0.5, day + 0.5), movable=False, brush=pg.mkBrush(0, 0, 0, 0), pen=pg.mkPen(look.slot(1), width=2))
            self.low.addItem(self._mark)

    def _hit(self, event):
        where = self.mapToScene(event.position().toPoint())
        if not self.low.sceneBoundingRect().contains(where) or not self.plans:
            return None, 0.0
        point = self.low.vb.mapSceneToView(where)
        return round(point.x()), max(0.0, point.y())

    def mousePressEvent(self, event):
        day, _ = self._hit(event)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        load = self.plans[self.selected]["load"] if self.plans else []
        if day is not None and 0 <= day < len(load) and load[day] > 0:
            self.held, self.at_day = (day, load[day]), day
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        day, height = self._hit(event)
        if self.held:
            if day is not None:
                self.day_changed.emit(self.held[0], min(height / self.held[1], 5.0), False)
            return
        load = self.plans[self.selected]["load"] if self.plans else []
        inside = day is not None and 0 <= day < len(load)
        self.setCursor(Qt.CursorShape.SizeVerCursor if inside and load[day] > 0 else Qt.CursorShape.ArrowCursor)
        self.setToolTip(f"{self.dates.now + timedelta(days=day):%A %d %B}: {load[day]:,.0f}" if inside else "")
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.held:
            self.day_changed.emit(self.held[0], -1.0, True)
            self.held = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        load = self.plans[self.selected]["load"] if self.plans else []
        move = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        lift = {Qt.Key.Key_Up: 1.1, Qt.Key.Key_Down: 0.9}.get(event.key())
        if move and load:
            self.at_day = min(len(load) - 1, max(0, self.at_day + move))
            self._marker(self.at_day)
            self.setAccessibleDescription(f"{self.dates.now + timedelta(days=self.at_day):%A %d %B}, load {load[self.at_day]:,.0f}")
        elif lift and load and load[self.at_day] > 0:
            self.day_changed.emit(self.at_day, lift, True)
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._marker(self.at_day)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._marker(None)


class _Still(pg.PlotWidget):
    """A chart to read, not to handle."""

    def __init__(self, height: int):
        super().__init__()
        self.setFixedHeight(height)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.setMouseEnabled(False, False)

    def start(self, title: str):
        self.clear()
        self.setBackground(look.token("bg"))
        self.setTitle(title, color=look.token("soft").name(), size="9pt", justify="left")
        for side in ("left", "bottom"):
            axis = self.getAxis(side)
            axis.setPen(look.token("line"))
            axis.setTextPen(look.token("soft"))
            axis.setStyle(tickFont=look.font(size=12), tickLength=0)
        self.getAxis("left").setWidth(52)
        self.showGrid(y=True, alpha=0.12)

    def legend(self, names: list[str]):
        """Coloured names in the title line: the lines may end too close together to be labelled there."""
        shown = "&nbsp;&nbsp;&nbsp;".join(f'<span style="color:{look.slot(i).name()}">&#9632;</span> {name}' for i, name in enumerate(names))
        self.setTitle(self.words + "&nbsp;&nbsp;&nbsp;" + shown, color=look.token("soft").name(), size="9pt", justify="left")


class WeekChart(_Still):
    """Weekly load before now in grey, and what each plan would add, against the athlete's usual week."""

    def __init__(self):
        super().__init__(250)

    def show_weeks(self, before: list[float], usual: float, plans: list[tuple[str, list[float]]], title: str):
        self.words = title
        self.start(title)
        past = np.array(before)[len(before) % 7:].reshape(-1, 7).sum(axis=1)
        self.addItem(pg.BarGraphItem(x=np.arange(-len(past), 0) + 0.5, height=past, width=0.7, brush=look.token("bar"), pen=None))
        self.addItem(pg.InfiniteLine(usual, angle=0, pen=pg.mkPen(look.token("ink"), style=Qt.PenStyle.DashLine)))
        self.addItem(pg.InfiniteLine(0, pen=pg.mkPen(look.token("strong"))))
        whole = max(1, len(plans[0][1]) // 7)
        for i, (_, dose) in reversed(list(enumerate(plans))):
            weeks = [sum(dose[7 * k:7 * k + 7]) for k in range(whole)]
            self.plot(np.arange(whole) + 0.5, weeks, pen=pg.mkPen(look.slot(i), width=3 if not i else 2), symbol="o", symbolSize=8, symbolBrush=look.slot(i), symbolPen=pg.mkPen(look.token("bg")))
        top = max(usual, past.max(initial=0), *(sum(d[7 * k:7 * k + 7]) for _, d in plans for k in range(whole)))
        self.getAxis("left").setTicks([[(v, number(v, 0)) for v in ticks(0, top, 3)]])
        self.getAxis("bottom").setTicks([[(0, "Now"), *((k, f"{abs(k)} weeks {'ago' if k < 0 else 'on'}") for k in (-12, -8, -4, 4, 8, 12) if -len(past) <= k <= whole)]])
        self.setXRange(-len(past), whole, padding=0.02)
        self.setYRange(0, top * 1.1, padding=0)
        self.legend([name for name, _ in plans])
        self.setAccessibleName(f"{title}. Usual week {usual:,.0f}. " + "; ".join(f"{name}: " + ", ".join(f"{sum(d[7 * k:7 * k + 7]):,.0f}" for k in range(whole)) for name, d in plans))


class AheadChart(_Still):
    """How many athletes are available on each coming day, with the likely range of the first calendar."""

    def __init__(self):
        super().__init__(270)

    def show_ahead(self, now: date, seasons: list[tuple[str, dict]], squad: int):
        self.words = f"Athletes available, of {squad}"
        self.start(self.words)
        x, first = np.arange(len(seasons[0][1]["mean"])), seasons[0][1]
        colour = look.slot(0)
        colour.setAlphaF(0.16)
        edges = [pg.PlotCurveItem(x, np.array(first[end]), pen=pg.mkPen(0, 0, 0, 0)) for end in ("low80", "high80")]
        for edge in edges:
            self.addItem(edge)
        self.addItem(pg.FillBetweenItem(*edges, brush=colour))
        for i, (_, line) in reversed(list(enumerate(seasons))):
            self.plot(x, line["mean"], pen=pg.mkPen(look.slot(i), width=3 if not i else 2))
        low = min(min(first["low80"]), *(min(t["mean"]) for _, t in seasons))
        floor = max(0, int(low) - 1)
        self.getAxis("left").setTicks([[(v, f"{v:g}") for v in ticks(floor, squad, 5) if v == int(v)]])
        step = 7 * max(1, len(x) // 56)
        self.getAxis("bottom").setTicks([[(d, f"{(when := now + timedelta(days=d)).day} {when:%b}") for d in range(0, len(x), step)]])
        self.setXRange(0, len(x) - 1, padding=0.01)
        self.setYRange(floor, squad, padding=0.02)
        self.legend([name for name, _ in seasons])
        self.setAccessibleName(f"{self.words}. Average on the last day: " + "; ".join(f"{name} {t['mean'][-1]:.1f}" for name, t in seasons))


class CountChart(pg.PlotWidget):
    """Chance of each number of athletes being below usual, one plan per chart."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(150)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.setMouseEnabled(False, False)

    def show_counts(self, chances: list[float], slot: int, last: int, tallest: float, name: str):
        self.clear()
        self.setBackground(look.token("bg"))
        for side in ("left", "bottom"):
            axis = self.getAxis(side)
            axis.setPen(look.token("line"))
            axis.setTextPen(look.token("soft"))
            axis.setStyle(tickFont=look.font(size=12), tickLength=0)
        shown = chances[:last + 1]
        self.addItem(pg.BarGraphItem(x=np.arange(len(shown)), height=[100 * c for c in shown], width=0.9, brush=look.slot(slot), pen=None))
        self.getAxis("bottom").setTicks([[(i, str(i)) for i in range(last + 1)]])
        self.getAxis("left").setTicks([[(v, f"{v:g}%") for v in ticks(0, 100 * tallest, 2)]])
        self.setXRange(-0.6, last + 0.6, padding=0)
        self.setYRange(0, 105 * tallest, padding=0)
        self.setAccessibleName(f"{name}: " + ", ".join(f"{i} athletes {chance(c)}" for i, c in enumerate(shown) if c >= 0.005))
