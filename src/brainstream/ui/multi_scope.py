"""The g.HIamp's data viewer: stacked EEG traces of one page of channels
at a time (a high-density cap has too many to show at once), sweeping like
the Unicorn's, with the trigger channel's onsets marked."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import theme

SECONDS = 10
#: Points drawn per trace, at most: enough for the eye, light to draw.
MAX_POINTS = 2000


class MultiScope(QWidget):
    """Stacked EEG traces of one page of channels, sweeping like the
    Unicorn's, with the trigger channel's onsets marked."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.plot = pg.PlotWidget()
        self.plot.setBackground(theme.WINDOW)
        item = self.plot.getPlotItem()
        item.setMenuEnabled(False)
        item.hideButtons()
        item.setMouseEnabled(False, False)
        item.showGrid(x=True, y=False, alpha=0.3)
        item.setXRange(0, SECONDS, padding=0)
        item.setLabel("bottom", "Time (s)", color=theme.MUTED)
        for name in ("left", "bottom"):
            item.getAxis(name).setPen(pg.mkPen(theme.MUTED))
            item.getAxis(name).setTextPen(pg.mkPen(theme.TEXT))
        item.getAxis("left").setWidth(56)
        self.item = item
        self.curves: list = []
        self.cursor = pg.InfiniteLine(0, angle=90,
                                      pen=pg.mkPen(theme.HIGHLIGHT, width=2))
        item.addItem(self.cursor)
        self.marks: list = []
        self.scale_uv = 50.0
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.plot)
        self._names: list[str] = []

    def set_channels(self, names: list[str]) -> None:
        if names == self._names:
            return
        self._names = list(names)
        for curve in self.curves:
            self.item.removeItem(curve)
        pen = pg.mkPen(theme.TEXT, width=1)
        self.curves = [self.item.plot(pen=pen, connect="finite")
                       for _ in names]
        n = len(names)
        self.item.setYRange(-0.5, n, padding=0)
        self.item.getAxis("left").setTicks(
            [[(n - i - 0.5, name) for i, name in enumerate(names)]])

    def clear(self) -> None:
        for curve in self.curves:
            curve.setData([], [])
        for mark in self.marks:
            self.item.removeItem(mark)
        self.marks = []

    def show(self, buffer: np.ndarray, total: int, fs: float,
             columns: list[int], trigger) -> None:
        capacity = buffer.shape[0]
        if total == 0 or not columns:
            self.clear()
            return
        cursor = total % capacity
        filled = min(total, capacity)
        step = max(1, capacity // MAX_POINTS)
        x = np.arange(0, capacity, step) / fs
        n = len(columns)
        for row, (curve, column) in enumerate(zip(self.curves, columns)):
            y = buffer[::step, column] / (2 * self.scale_uv)
            y = (n - row - 0.5) + np.clip(y, -0.5, 0.5)
            if filled < capacity:
                y[filled // step:] = np.nan
            y[min(len(y) - 1, cursor // step)] = np.nan
            curve.setData(x, y)
        self.cursor.setValue(cursor / fs)
        for mark in self.marks:
            self.item.removeItem(mark)
        self.marks = []
        if trigger is not None:
            values = buffer[:filled, trigger]
            previous = np.concatenate(([0.0], values[:-1]))
            for slot in np.flatnonzero((values != 0) & (values != previous)):
                mark = pg.InfiniteLine(slot / fs, angle=90,
                                       pen=pg.mkPen(theme.WARNING, width=1))
                self.item.addItem(mark)
                self.marks.append(mark)
