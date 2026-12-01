"""The Shimmer3 GSR+'s page: skin conductance now and over the last
minute, the ear clip's pulse, and the unit's settings."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QPushButton, QSplitter

from ..devices.shimmer import RATES, ShimmerDevice, find_ports, pairing_help
from . import icons, theme
from .device_page import DevicePage
from .forms import ConfigForm, hint, row
from .visuals import ShimmerGsr, ShimmerPpg, ShimmerValue


class ShimmerPage(DevicePage):
    def __init__(self, device: ShimmerDevice, parent=None):
        super().__init__(device, parent)
        self.value_view = ShimmerValue(device)
        self.gsr_view = ShimmerGsr(device)
        self.ppg_view = ShimmerPpg(device)
        self.ppg_view.setVisible(device.config.ppg)
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.gsr_view)
        right.addWidget(self.ppg_view)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.value_view)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 4)
        self.tabs.addTab(split, icons.device("shimmer"), "GSR")
        self._build_settings()
        self._idle()

    # -- settings --------------------------------------------------------------------

    def _build_settings(self):
        cfg = self.device.config
        unit = ConfigForm("Unit", cfg)
        self.port = QComboBox()
        self.port.setEditable(True)
        self.port.setMinimumWidth(260)
        self.port.setToolTip("The paired unit's serial port. Empty uses the "
                             "port named after a Shimmer, or the only "
                             "Bluetooth serial port.")
        self.port.lineEdit().setPlaceholderText("automatic")
        self.port.setEditText(cfg.port)
        self.port.lineEdit().editingFinished.connect(self._port_changed)
        self.port.activated.connect(self._port_picked)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._fill_ports)
        unit.form.addRow("Serial port", row(self.port, refresh, None))
        unit.form.addRow("", hint(pairing_help()))
        unit.boolean("simulate", "Simulated", "A simulated unit (no "
                     "hardware)")
        unit.number("latency_ms", "Bluetooth delay", 0, 500,
                    "The link's minimum delay, taken off the time stamps "
                    "when known. The clock offset is measured "
                    "continuously; only this fixed part cannot be.",
                    " ms", 0)
        unit.choice("sampling_rate", "Sampling rate",
                    {r: f"{r:g} Hz" for r in RATES})
        unit.boolean("ppg", "Ear clip", "Record the ear clip's pulse (PPG, "
                     "internal ADC A13)")
        unit.changed.connect(self._changed)
        self.add_settings_tab(unit, hint(
            "The real unit needs pyshimmer, an optional extra under the "
            "GPL-3.0: pip install 'brainstream[shimmer]'. The packaged app "
            "installs it on first launch."))
        self._fill_ports()

    def _fill_ports(self):
        current = self.port.currentText()
        self.port.clear()
        try:
            ports = find_ports()
        except Exception:  # noqa: BLE001
            ports = []
        for device, desc in ports:
            self.port.addItem(f"{device}", device)
            self.port.setItemData(self.port.count() - 1, desc,
                                  Qt.ItemDataRole.ToolTipRole)
        self.port.setEditText(current)

    def _port_picked(self, index: int):
        self.port.setEditText(self.port.itemData(index) or "")
        self._port_changed()

    def _port_changed(self):
        value = self.port.currentText().strip()
        if value != self.device.config.port:
            self.device.config.port = value
            self.config_changed.emit()

    def _changed(self, attr: str):
        if attr == "ppg":
            self.ppg_view.setVisible(self.device.config.ppg)
        self.config_changed.emit()

    # -- live ------------------------------------------------------------------------

    def _idle(self):
        for view in (self.value_view, self.gsr_view, self.ppg_view):
            view.reset()

    def set_state(self, state):
        super().set_state(state)
        if state != "running" and hasattr(self, "value_view"):
            self._idle()

    def refresh(self):
        for view in (self.value_view, self.gsr_view, self.ppg_view):
            view.refresh()

    def status_icons(self):
        d = self.device
        if not d.running:
            return []
        tip = "Shimmer3 GSR+"
        if d.latest and d.latest[0] == d.latest[0]:
            tip += f": {d.latest[0]:.2f} µS"
        if d.battery is not None:
            tip += f", battery {d.battery:.0f}%"
        return [(icons.device("shimmer", theme.ICON_ACTIVE), tip)]
