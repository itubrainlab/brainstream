"""The g.HIamp's data viewer: stacked EEG traces of one page of channels
at a time (a high-density cap has too many to show at once), sweeping like
the Unicorn's, with the trigger channel's onsets marked; its Auto scaling
(issue #45), and its raw view without offset or drift (issue #46)."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import theme

SECONDS = 10
#: Points drawn per trace, at most: enough for the eye, light to draw.
MAX_POINTS = 2000
#: The Scaling box's entry that fits the range to the signals (issue #45).
AUTO_SCALING = "Auto"
#: Auto scaling's ranges (half the row, in µV): 1, 2, 5 steps, so the
#: range changes in clear steps rather than with every frame.
AUTO_STEPS = tuple(m * 10.0 ** e for e in range(0, 6) for m in (1, 2, 5))


def detrend_sweep(buffer: np.ndarray, total: int,
                  columns: list[int]) -> None:
    """Take the straight line that best fits each column's samples, in the
    order they came, off a sweep buffer (in place): the raw signal's
    offset and slow drift, which would otherwise carry the traces out of
    their rows (issue #46)."""
    capacity = buffer.shape[0]
    filled = min(total, capacity)
    if filled < 2 or not columns:
        return
    if filled < capacity:
        slots = np.arange(filled)
        t = slots.astype(float)
    else:
        slots = np.arange(capacity)
        # The oldest sample is the one just after the cursor.
        t = ((slots - total % capacity) % capacity).astype(float)
    t -= t.mean()
    y = buffer[np.ix_(slots, columns)]
    mean = y.mean(axis=0)
    slope = (t @ (y - mean)) / (t @ t)
    buffer[np.ix_(slots, columns)] = y - mean - np.outer(t, slope)


def auto_scale(buffer: np.ndarray, total: int, columns: list[int]) -> float:
    """Half a row's range, in µV, that fits the shown channels: the first
    step of :data:`AUTO_STEPS` above most of their samples (a channel or
    two far out, e.g. off the head, does not shrink every other one)."""
    filled = min(total, buffer.shape[0])
    if filled == 0 or not columns:
        return 50.0
    y = np.abs(buffer[:filled, columns] - buffer[:filled, columns].mean(0))
    per_channel = np.percentile(y, 99, axis=0)
    level = float(np.median(per_channel)) * 1.2
    if not np.isfinite(level):
        return 50.0
    return next((v for v in AUTO_STEPS if v >= level), AUTO_STEPS[-1])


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

    def set_scale(self, half_range_uv: float) -> None:
        if half_range_uv != self.scale_uv or \
                not self.item.getAxis("left").labelText:
            self.scale_uv = half_range_uv
            self.item.setLabel("left", f"±{half_range_uv:g} µV per row",
                               color=theme.MUTED)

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
