"""The devices' live visualizations, each a titled panel that draws one
device's data on its own.

A device's page shows them, and so can the dashboard, beside other
devices' visualizations: each is a separate widget reading the device's
taps, which hand out copies, so any number of them can show the same
device. What a visualization keeps between frames (e.g. the signal
quality judged so far) is its own.
"""
from __future__ import annotations

import time
from datetime import datetime

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QGroupBox,
                               QHeaderView, QLabel, QSizePolicy,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import presets
from ..devices.base import Device
from ..devices.gp3 import COL, GP3Device
from ..devices.gp3_backends import EyeView
from ..devices.hiamp import HIampDevice
from ..devices.lsl import LslDevice
from ..devices.polar import ECG_RATE, PolarDevice
from ..devices.shimmer import RANGE_SPAN, ShimmerDevice
from ..devices.unicorn import EEG, NUM_EEG, SAMPLING_RATE, UnicornDevice
from ..devices.video import VideoDevice
from . import power_spectrum as spectrum
from . import quality, theme
from .eye_widgets import EYE_COLOURS, EyeViewWidget, GazeScreen, QualityPlot
from .forms import SourceToggle, fill_panel, hint, row, table
from .multi_scope import (AUTO_SCALING, MultiScope, auto_scale,
                          detrend_sweep)
from .scope import Scope
from .spectrum_view import SpectrumView


def time_plot(left: str, bottom: str) -> tuple[pg.PlotWidget, pg.PlotItem]:
    """A plot of a signal over time, in the viewers' colours."""
    widget = pg.PlotWidget()
    widget.setBackground(theme.WINDOW)
    item = widget.getPlotItem()
    item.setMenuEnabled(False)
    item.hideButtons()
    item.setMouseEnabled(False, False)
    item.showGrid(x=True, y=True, alpha=0.2)
    item.setLabel("left", left, color=theme.MUTED)
    item.setLabel("bottom", bottom, color=theme.MUTED)
    for name in ("left", "bottom"):
        item.getAxis(name).setPen(pg.mkPen(theme.MUTED))
        item.getAxis(name).setTextPen(pg.mkPen(theme.TEXT))
    return widget, item


class Visual(QGroupBox):
    """A titled panel showing one device's data live.

    The owner calls :meth:`refresh` on every frame while it is shown,
    :meth:`reset` when the device stops running, and :meth:`apply_config`
    when the device's configuration changed.
    """

    def __init__(self, device: Device, title: str, content: QWidget,
                 corner: QWidget | None = None, parent=None):
        super().__init__(title, parent)
        self.device = device
        fill_panel(self, content, corner)

    def refresh(self) -> None:
        """Draw the latest data."""

    def reset(self) -> None:
        """The device is not running: show nothing."""

    def apply_config(self) -> None:
        """Follow the device's configuration (names, scaling...)."""

    def options(self) -> dict:
        """This view's own settings, to keep (e.g. on the dashboard)."""
        return {}

    def set_options(self, options: dict) -> None:
        """Take settings :meth:`options` gave."""


class _SourceVisual(Visual):
    """A visualization of EEG that can show it filtered or raw. Other
    controls can go beside the switch, in the panel's corner."""

    def __init__(self, device: Device, title: str, content: QWidget,
                 tip: str, parent=None, beside: tuple = ()):
        self.source = SourceToggle(tip)
        corner = row(*beside, self.source) if beside else self.source
        super().__init__(device, title, content, corner, parent)

    def options(self) -> dict:
        return {"raw": self.source.is_raw()}

    def set_options(self, options: dict) -> None:
        self.source.set_raw(bool(options.get("raw", False)))


# -- g.tec Unicorn ------------------------------------------------------------


class UnicornScope(_SourceVisual):
    """The Unicorn's eight EEG channels and its triggers, sweeping, with
    each channel's signal quality, judged from the raw EEG."""

    def __init__(self, device: UnicornDevice, parent=None):
        self.scope = Scope()
        self.quality = quality.SignalQuality()
        self._quality_seen = 0
        super().__init__(
            device, "Data Viewer", self.scope,
            "Filtered: the EEG after the view's filter and notch (which are "
            "not recorded). Raw: as acquired, before the recording filter "
            "(see Settings).", parent)
        self.apply_config()

    def apply_config(self) -> None:
        cfg = self.device.config
        self.scope.set_scale(presets.SCALINGS.get(cfg.view_scaling, 50.0))
        names = cfg.electrode_names()
        self.scope.plot_item.getAxis("left").setTicks([[
            (NUM_EEG - i - 0.5, name) for i, name in enumerate(names)]
            + [(-0.5, "TRIG")]])

    def reset(self) -> None:
        self.scope.clear()
        self.scope.set_quality([quality.UNKNOWN] * NUM_EEG)
        self.quality.reset()
        self._quality_seen = 0

    def refresh(self) -> None:
        graph = self.device.graph
        if graph is None:
            return
        raw = self.source.is_raw()
        buffer, total = (graph.raw if raw else graph.scope).sweep()
        filled = min(total, buffer.shape[0])
        if raw and filled:
            buffer[:, EEG] -= buffer[:filled, EEG].mean(axis=0)
        self.scope.show_sweep(buffer, total, EEG, graph.trigger)
        # Signal quality, from the raw EEG not yet judged.
        seen = graph.raw.total
        new = seen - self._quality_seen
        if new > 0:
            rows = graph.raw.latest(min(new, graph.raw.capacity))
            self.quality.update(rows[:, EEG])
            self._quality_seen = seen
            self.scope.set_quality(self.quality.verdicts())


class UnicornSpectrum(_SourceVisual):
    """The power spectrum of the Unicorn's EEG, averaged across the
    electrodes. Not computed while hidden."""

    def __init__(self, device: UnicornDevice, parent=None):
        self.spectrum = SpectrumView()
        super().__init__(device, "Power Spectrum", self.spectrum,
                         "Filtered or raw EEG, averaged across the "
                         "electrodes.", parent)

    def reset(self) -> None:
        self.spectrum.clear()

    def refresh(self) -> None:
        graph = self.device.graph
        if graph is None or not self.isVisible():
            return
        tap = graph.raw if self.source.is_raw() else graph.scope
        samples = int(spectrum.WINDOW_S * SAMPLING_RATE)
        self.spectrum.show_eeg(tap.latest(samples)[:, EEG])


# -- g.tec g.HIamp ------------------------------------------------------------

#: Channels per page of the g.HIamp's viewer.
PAGE_SIZES = (8, 16, 32, 64)
DEFAULT_PAGE_SIZE = 16


class HIampScope(_SourceVisual):
    """One page of the g.HIamp's channels, sweeping, with its triggers.

    Which page, and how many channels it has, are chosen with
    :attr:`page` and :attr:`page_size`: in the panel's corner, or, with
    ``pickers_in_corner=False``, wherever the owner puts them. The rows'
    range follows the device's Scaling, which on Auto fits the channels
    shown (issue #45); raw, each channel is shown without its offset and
    slow drift (issue #46).
    """

    def __init__(self, device: HIampDevice, parent=None,
                 pickers_in_corner: bool = True):
        self.scope = MultiScope()
        self.page_size = QComboBox()
        for n in PAGE_SIZES:
            self.page_size.addItem(f"{n} per page", n)
        self.page_size.setCurrentIndex(PAGE_SIZES.index(DEFAULT_PAGE_SIZE))
        self.page = QComboBox()
        self.page.setMinimumWidth(110)
        super().__init__(
            device, "Data Viewer", self.scope,
            "Filtered: after the view's filter and notch (which are not "
            "recorded). Raw: as acquired and recorded, through the "
            "amplifier's filters (see Settings), shown without its offset "
            "and slow drift so that each trace stays in its row.", parent,
            beside=(self.page, self.page_size) if pickers_in_corner else ())
        self.page_size.currentIndexChanged.connect(lambda _: self._pages())
        # Auto starts from 50 µV, until the first frame fits it.
        self.scope.set_scale(presets.SCALINGS.get(
            self.device.config.view_scaling, 50.0))
        self.apply_config()

    def apply_config(self) -> None:
        scaling = self.device.config.view_scaling
        if scaling in presets.SCALINGS:
            self.scope.set_scale(presets.SCALINGS[scaling])
        self._pages()

    def _pages(self) -> None:
        """The pages of channels, keeping the one shown if it still is."""
        names = self.device.channel_names()
        size = self.page_size.currentData() or DEFAULT_PAGE_SIZE
        current = self.page.currentIndex()
        self.page.blockSignals(True)
        self.page.clear()
        for start in range(0, len(names), size):
            end = min(start + size, len(names))
            self.page.addItem(f"{names[start]} – {names[end - 1]}", start)
        self.page.setCurrentIndex(max(0, min(current, self.page.count() - 1)))
        self.page.blockSignals(False)

    def reset(self) -> None:
        self.scope.clear()

    def options(self) -> dict:
        return {"raw": self.source.is_raw(),
                "page_size": self.page_size.currentData(),
                "first_channel": self.page.currentData() or 0}

    def set_options(self, options: dict) -> None:
        super().set_options(options)
        index = self.page_size.findData(options.get("page_size"))
        if index >= 0:
            self.page_size.setCurrentIndex(index)
        self._pages()
        index = self.page.findData(options.get("first_channel"))
        if index >= 0:
            self.page.setCurrentIndex(index)

    def refresh(self) -> None:
        d = self.device
        graph = d.graph
        if graph is None:
            return
        raw = self.source.is_raw()
        tap = graph.raw if raw else graph.scope
        buffer, total = tap.sweep()
        columns = d.signal_columns()
        names = d.channel_names()
        if self.page.count() == 0:
            self._pages()
        start = self.page.currentData() or 0
        size = self.page_size.currentData() or DEFAULT_PAGE_SIZE
        shown = columns[start:start + size]
        self.scope.set_channels(names[start:start + len(shown)])
        if raw:
            detrend_sweep(buffer, total, shown)
        if d.config.view_scaling == AUTO_SCALING:
            self.scope.set_scale(auto_scale(buffer, total, shown))
        self.scope.show(buffer, total, d.rate, shown, d.trigger_column())


# -- Gazepoint GP3 ------------------------------------------------------------

#: Gaze samples the GP3's views draw from: ten seconds at 60 Hz.
GP3_ROWS = 600
#: Of which the gaze trail shows the last half second.
TRAIL_ROWS = 30
RATING = {"good": theme.GOOD, "fair": theme.WARNING, "poor": theme.BAD}


class GP3Eyes(Visual):
    """The eyes as the GP3's camera sees them (or, remotely, where its
    pupils are), with the head distance."""

    def __init__(self, device: GP3Device, parent=None):
        self.eyes = EyeViewWidget()
        super().__init__(device, "Eyes", self.eyes, parent=parent)
        self.apply_config()

    def apply_config(self) -> None:
        self.eyes.mirror = self.device.config.mirror_view

    def reset(self) -> None:
        self.eyes.show_view(EyeView(), connected=False)

    def refresh(self) -> None:
        d = self.device
        if d.backend is None or d.graph is None:
            return
        self.eyes.show_view(d.backend.eye_view())


class GP3Gaze(Visual):
    """Where the participant looks on the screen: the last half second of
    gaze, and the current fixation."""

    def __init__(self, device: GP3Device, parent=None):
        self.gaze = GazeScreen()
        super().__init__(device, "Gaze on screen", self.gaze, parent=parent)

    def reset(self) -> None:
        self.gaze.show_gaze(np.empty((0, 2)), None, self.gaze.screen_size)

    def refresh(self) -> None:
        d = self.device
        backend, graph = d.backend, d.graph
        if backend is None or graph is None:
            return
        rows = graph.tap.latest(GP3_ROWS)
        if len(rows) == 0:
            return
        recent = rows[-TRAIL_ROWS:]
        ok = recent[:, COL["BPOGV"]] > 0
        trail = recent[ok][:, [COL["BPOGX"], COL["BPOGY"]]]
        last = rows[-1]
        fixation = ((last[COL["FPOGX"]], last[COL["FPOGY"]])
                    if last[COL["FPOGV"]] > 0 else None)
        screen = (backend.screen.width, backend.screen.height)
        self.gaze.show_gaze(trail, fixation, screen)


class GP3Pupils(Visual):
    """Each pupil's size over the last ten seconds."""

    def __init__(self, device: GP3Device, parent=None):
        plot = pg.PlotWidget()
        plot.setBackground(theme.WINDOW)
        item = plot.getPlotItem()
        item.setMenuEnabled(False)
        item.hideButtons()
        item.setMouseEnabled(False, False)
        item.showGrid(x=True, y=True, alpha=0.2)
        item.setLabel("left", "Pupil (mm)", color=theme.MUTED)
        item.setLabel("bottom", "Time (s)", color=theme.MUTED)
        item.setYRange(1.5, 7.5)
        for name in ("left", "bottom"):
            item.getAxis(name).setPen(pg.mkPen(theme.MUTED))
            item.getAxis(name).setTextPen(pg.mkPen(theme.TEXT))
        self.pupil_curves = {
            side: item.plot(pen=pg.mkPen(EYE_COLOURS[side], width=1.5),
                            connect="finite", name=side)
            for side in ("L", "R")}
        self.pupil_item = item
        super().__init__(device, "Pupils", plot, parent=parent)

    def reset(self) -> None:
        for curve in self.pupil_curves.values():
            curve.setData([], [])

    def refresh(self) -> None:
        d = self.device
        if d.backend is None or d.graph is None:
            return
        rows = d.graph.tap.latest(GP3_ROWS)
        if len(rows) == 0:
            return
        t = rows[:, COL["TIME"]]
        t = t - t[-1]
        for side, curve in self.pupil_curves.items():
            y = rows[:, COL[f"{side}PMM"]].astype(float)
            y[rows[:, COL[f"{side}PMMV"]] <= 0] = np.nan
            curve.setData(t, y)
        self.pupil_item.setXRange(-10, 0, padding=0)


class GP3Calibration(Visual):
    """The last calibration's quality: its rating, its summary, the last
    validation, and where each eye's gaze landed on the targets.

    ``controls`` (the GP3 page's Calibrate and Validate buttons) go above
    it; without them, it only shows. It redraws when the calibration or
    validation changes, not on every frame.
    """

    def __init__(self, device: GP3Device, parent=None,
                 controls: tuple = ()):
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        for widget in controls:
            column.addWidget(widget)
        self.badge = QLabel()
        self.badge.setObjectName("QualityBadge")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        column.addWidget(row(self.badge, self.summary, None))
        self.validation = hint("")
        column.addWidget(self.validation)
        self.plot = QualityPlot()
        column.addWidget(self.plot, 1)
        self._shown: tuple | None = None
        super().__init__(device, "Calibration", box, parent=parent)
        self.show_quality()

    def _key(self) -> tuple:
        d = self.device
        return (dict(d.config.last_calibration),
                dict(d.config.last_validation), bool(d.calibrations))

    def show_quality(self) -> None:
        """Show the device's last calibration and validation."""
        d = self.device
        self._shown = self._key()
        cal = d.last_calibration
        self.plot.show_quality(cal)
        if cal is None:
            self.badge.setText("")
            self.badge.setStyleSheet("")
            self.summary.setText("Not calibrated yet.")
        else:
            rating = cal.rating()
            self.badge.setText(rating.upper())
            self.badge.setStyleSheet(
                f"background:{RATING[rating]}; color:#111;")
            when = datetime.fromtimestamp(cal.created).strftime("%H:%M")
            current = "" if d.calibrations else " (from an earlier session)"
            self.summary.setText(f"{cal.summary()} · {when}{current}")
        val = d.last_validation
        self.validation.setText(f"Validation: {val.summary()}"
                                if val else "")

    def apply_config(self) -> None:
        self.show_quality()

    def reset(self) -> None:
        self.show_quality()

    def refresh(self) -> None:
        if self._key() != self._shown:
            self.show_quality()


# -- Polar H10 ----------------------------------------------------------------

ECG_SECONDS = 8
TREND_SECONDS = 180


class PolarHeart(Visual):
    """The heart rate, big, as a monitor shows it, with the skin contact,
    the last RR interval and the battery."""

    def __init__(self, device: PolarDevice, parent=None):
        side = QWidget()
        column = QVBoxLayout(side)
        self.bpm = QLabel("—")
        self.bpm.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bpm.setStyleSheet(f"font-size: 64px; font-weight: 700; "
                               f"color: {theme.BRAND};")
        unit = QLabel("beats per minute")
        unit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        unit.setObjectName("Hint")
        self.contact = QLabel()
        self.contact.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rr = QLabel()
        self.rr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rr.setObjectName("Hint")
        self.battery_label = QLabel()
        self.battery_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.battery_label.setObjectName("Hint")
        for w in (self.bpm, unit, self.contact, self.rr, self.battery_label):
            column.addWidget(w)
        column.addStretch(1)
        super().__init__(device, "Heart", side, parent=parent)
        self.reset()

    def reset(self) -> None:
        self.bpm.setText("—")
        self.contact.setText("")
        self.rr.setText("")
        self.battery_label.setText("")

    def refresh(self) -> None:
        d = self.device
        if d.graph is None:
            return
        self.bpm.setText(str(d.heart_rate) if d.heart_rate else "—")
        if d.contact is False:
            self.contact.setText("No skin contact: moisten the electrodes")
            self.contact.setStyleSheet(f"color: {theme.WARNING}")
        elif d.contact:
            self.contact.setText("Skin contact")
            self.contact.setStyleSheet(f"color: {theme.GOOD}")
        else:
            self.contact.setText("")
        beats = list(d.beats)
        if beats:
            self.rr.setText(f"last RR {beats[-1][1] * 1000:.0f} ms")
        battery = d.battery
        self.battery_label.setText(f"Battery {battery}%" if battery
                                   is not None else "")


class PolarEcg(Visual):
    """The last seconds of the Polar's ECG."""

    def __init__(self, device: PolarDevice, parent=None):
        ecg, self.ecg_item = time_plot("ECG (mV)", "Time (s)")
        self.ecg_item.setXRange(-ECG_SECONDS, 0, padding=0)
        self.ecg_curve = self.ecg_item.plot(pen=pg.mkPen(theme.TEXT,
                                                         width=1.2))
        super().__init__(device, "ECG", ecg, parent=parent)

    def reset(self) -> None:
        self.ecg_curve.setData([], [])

    def refresh(self) -> None:
        graph = self.device.graph
        if graph is None:
            return
        rows = graph.ecg_tap.latest(int(ECG_SECONDS * ECG_RATE))
        if len(rows):
            t = rows[:, 0] - rows[-1, 0]
            self.ecg_curve.setData(t, rows[:, 1] / 1000.0)


class PolarTrend(Visual):
    """The heart rate beat by beat, over the last minutes."""

    def __init__(self, device: PolarDevice, parent=None):
        trend, self.trend_item = time_plot("Heart rate (bpm)", "Time (s)")
        self.trend_item.setXRange(-TREND_SECONDS, 0, padding=0)
        self.trend_curve = self.trend_item.plot(
            pen=pg.mkPen(theme.BRAND, width=1.5), symbol="o", symbolSize=3,
            symbolBrush=theme.BRAND, symbolPen=None)
        super().__init__(device, "Heart rate, beat by beat", trend,
                         parent=parent)

    def reset(self) -> None:
        self.trend_curve.setData([], [])

    def refresh(self) -> None:
        d = self.device
        if d.graph is None:
            return
        beats = list(d.beats)
        if beats:
            now = time.time()
            times = np.array([b[0] for b in beats]) - now
            keep = times > -TREND_SECONDS
            self.trend_curve.setData(times[keep],
                                     np.array([b[2] for b in beats])[keep])


# -- Shimmer3 GSR+ ------------------------------------------------------------

GSR_SECONDS = 60
PPG_SECONDS = 8


class ShimmerValue(Visual):
    """The skin conductance now, big, with the skin's resistance, the
    unit's range and its battery."""

    def __init__(self, device: ShimmerDevice, parent=None):
        side = QWidget()
        column = QVBoxLayout(side)
        self.value = QLabel("—")
        self.value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value.setStyleSheet(f"font-size: 52px; font-weight: 700; "
                                 f"color: {theme.BRAND};")
        unit = QLabel("µS skin conductance")
        unit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        unit.setObjectName("Hint")
        self.resistance = QLabel()
        self.resistance.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.range = QLabel()
        self.range.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.range.setObjectName("Hint")
        self.battery_label = QLabel()
        self.battery_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.battery_label.setObjectName("Hint")
        for w in (self.value, unit, self.resistance, self.range,
                  self.battery_label):
            column.addWidget(w)
        column.addStretch(1)
        super().__init__(device, "GSR", side, parent=parent)
        self.reset()

    def reset(self) -> None:
        self.value.setText("—")
        self.resistance.setText("")
        self.range.setText("")
        self.battery_label.setText("")

    def refresh(self) -> None:
        d = self.device
        if d.graph is None:
            return
        if d.latest and d.latest[0] == d.latest[0]:
            us, kohm, band = d.latest
            self.value.setText(f"{us:.2f}")
            self.resistance.setText(f"{kohm:.0f} kΩ")
            self.range.setText(f"range {band} ({RANGE_SPAN[band]})")
        battery = d.battery
        self.battery_label.setText(f"Battery {battery:.0f}%" if battery
                                   is not None else "")


def _shimmer_rows(device: ShimmerDevice) -> np.ndarray:
    """The Shimmer's last minute of samples, oldest first."""
    rate = float(device.config.sampling_rate)
    return device.graph.tap.latest(int(GSR_SECONDS * rate))


class ShimmerGsr(Visual):
    """The skin conductance over the last minute."""

    def __init__(self, device: ShimmerDevice, parent=None):
        gsr, self.gsr_item = time_plot("Conductance (µS)", "Time (s)")
        self.gsr_item.setXRange(-GSR_SECONDS, 0, padding=0)
        self.gsr_curve = self.gsr_item.plot(pen=pg.mkPen(theme.BRAND,
                                                         width=1.5))
        super().__init__(device, "Skin conductance", gsr, parent=parent)

    def reset(self) -> None:
        self.gsr_curve.setData([], [])

    def refresh(self) -> None:
        if self.device.graph is None:
            return
        rows = _shimmer_rows(self.device)
        if len(rows):
            t = rows[:, 0] - rows[-1, 0]
            self.gsr_curve.setData(t, rows[:, 1])


class ShimmerPpg(Visual):
    """The ear clip's pulse over the last seconds, when it is recorded."""

    def __init__(self, device: ShimmerDevice, parent=None):
        ppg, self.ppg_item = time_plot("PPG (mV)", "Time (s)")
        self.ppg_item.setXRange(-PPG_SECONDS, 0, padding=0)
        self.ppg_curve = self.ppg_item.plot(pen=pg.mkPen(theme.TEXT,
                                                         width=1.2))
        super().__init__(device, "Pulse (ear clip)", ppg, parent=parent)

    def reset(self) -> None:
        self.ppg_curve.setData([], [])

    def refresh(self) -> None:
        d = self.device
        if d.graph is None or not d.config.ppg:
            return
        rows = _shimmer_rows(d)
        if len(rows) and rows.shape[1] > 4:
            t = rows[:, 0] - rows[-1, 0]
            keep = t > -PPG_SECONDS
            self.ppg_curve.setData(t[keep], rows[keep, 4])


# -- LSL streams --------------------------------------------------------------

#: Events the LSL log keeps, newest first.
EVENT_ROWS = 300


class LslEvents(Visual):
    """The LSL streams' samples as they arrive, newest first, marked when
    they were recorded."""

    def __init__(self, device: LslDevice, parent=None):
        self.events = table(["Time", "Stream", "Value", ""])
        self.events.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.events.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.ResizeToContents)
        self._shown_events = 0
        super().__init__(device, "Events", self.events, parent=parent)

    def refresh(self) -> None:
        d = self.device
        if d.received == self._shown_events:
            return
        new = d.received - self._shown_events
        self._shown_events = d.received
        latest = list(d.log)[-min(new, 200):]
        for ev in latest:
            self.events.insertRow(0)
            when = datetime.fromtimestamp(ev.time).strftime("%H:%M:%S.%f")[:-3]
            recorded = d.recording
            for c, text in enumerate((when, ev.trial_type, ev.value,
                                      "● REC" if recorded else "")):
                item = QTableWidgetItem(text)
                if c == 3:
                    item.setForeground(QColor(theme.RECORDING))
                self.events.setItem(0, c, item)
        while self.events.rowCount() > EVENT_ROWS:
            self.events.removeRow(self.events.rowCount() - 1)


# -- Video Stream and Screen Capture ------------------------------------------


class Preview(QLabel):
    """The latest frame, scaled to fit."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(QSize(320, 180))
        self.setSizePolicy(QSizePolicy.Policy.Ignored,
                           QSizePolicy.Policy.Ignored)
        self.setStyleSheet(f"background: {theme.DARK}; color: {theme.MUTED};")
        self._shown = None

    def show_image(self, image: np.ndarray, key) -> None:
        if key is self._shown:
            return
        self._shown = key
        rgb = np.ascontiguousarray(image[:, :, ::-1])
        h, w = rgb.shape[:2]
        qimage = QImage(rgb.data, w, h, rgb.strides[0],
                        QImage.Format.Format_RGB888)
        self.setPixmap(QPixmap.fromImage(qimage).scaled(
            self.size(), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def blank(self, text: str) -> None:
        self._shown = None
        self.clear()
        self.setText(text)


class VideoView(Visual):
    """What a camera (or OBS) sends, live, with its size and frame rate."""

    def __init__(self, device: VideoDevice, parent=None):
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        self.preview = Preview()
        column.addWidget(self.preview, 1)
        self.info = QLabel()
        self.info.setObjectName("Hint")
        column.addWidget(self.info)
        super().__init__(device, "Video", box, parent=parent)
        self.reset()

    def reset(self) -> None:
        self.preview.blank("Connect to see the video")
        self.info.setText("")

    def refresh(self) -> None:
        d = self.device
        frame = d.latest()
        if frame is None:
            return
        self.preview.show_image(frame.image, frame)
        size = d.source.info.get("size", "") if d.source else ""
        text = f"{d.identity()} · {size} · {d.fps:.1f} fps"
        if d.recording:
            text += " · recording"
        self.info.setText(text)
