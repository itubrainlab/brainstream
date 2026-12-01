"""The devices' live visualizations, each a titled panel that draws one
device's data on its own.

A device's page shows them, and so can the dashboard, beside other
devices' visualizations: each is a separate widget reading the device's
taps, which hand out copies, so any number of them can show the same
device. What a visualization keeps between frames (e.g. the signal
quality judged so far) is its own.
"""
from __future__ import annotations

from PySide6.QtWidgets import QGroupBox, QWidget

from .. import presets
from ..devices.base import Device
from ..devices.unicorn import EEG, NUM_EEG, SAMPLING_RATE, UnicornDevice
from . import power_spectrum as spectrum
from . import quality
from .forms import SourceToggle, fill_panel
from .scope import Scope
from .spectrum_view import SpectrumView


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
    """A visualization of EEG that can show it filtered or raw."""

    def __init__(self, device: Device, title: str, content: QWidget,
                 tip: str, parent=None):
        self.source = SourceToggle(tip)
        super().__init__(device, title, content, self.source, parent)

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
