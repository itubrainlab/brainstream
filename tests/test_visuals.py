"""The devices' visualizations draw on their own: several can show one
device at once, each with its own state and settings."""
import time

import numpy as np
from PySide6.QtWidgets import QApplication

from brainstream.devices import make_device
from brainstream.ui import quality
from brainstream.ui.visuals import HIampScope, UnicornScope, UnicornSpectrum

from conftest import connect_all


def _wait(app, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)


def test_two_unicorn_views_of_one_device(tmp_path):
    app = QApplication.instance() or QApplication([])
    device = make_device("unicorn", {"electrodes": ["Fz", "Cz"]}, tmp_path,
                         simulate=True)
    first, second = UnicornScope(device), UnicornScope(device)
    spectrum = UnicornSpectrum(device)
    for view in (first, second, spectrum):
        view.show()
    ticks = first.scope.plot_item.getAxis("left")._tickLevels[0]
    assert [name for _, name in ticks][:3] == ["Fz", "Cz", "EEG 3"]

    pipeline = connect_all([device])
    try:
        _wait(app, 1.5)
        first.refresh()
        second.refresh()
        spectrum.refresh()
        # Each judges the quality from every sample it has not seen yet.
        seen = device.graph.raw.total
        assert first._quality_seen > 0 and second._quality_seen > 0
        assert first._quality_seen <= seen and second._quality_seen <= seen
        assert len(spectrum.spectrum.curve.getData()[0]) > 0
        # A view's own settings stay its own.
        second.set_options({"raw": True})
        assert second.options() == {"raw": True}
        assert first.options() == {"raw": False}
        second.refresh()
        curve = second.scope.curves[0].getData()[1]
        assert np.isfinite(curve).any()
    finally:
        pipeline.stop()
    first.reset()
    assert first._quality_seen == 0
    assert first.quality.verdicts() == [quality.UNKNOWN] * quality.NUM_EEG
    assert second._quality_seen > 0      # untouched by the other's reset


def test_hidden_spectrum_is_not_computed(tmp_path):
    app = QApplication.instance() or QApplication([])
    device = make_device("unicorn", {}, tmp_path, simulate=True)
    spectrum = UnicornSpectrum(device)          # never shown
    pipeline = connect_all([device])
    try:
        _wait(app, 1.0)
        spectrum.refresh()
        assert spectrum.spectrum.curve.getData()[0] is None or \
            len(spectrum.spectrum.curve.getData()[0]) == 0
    finally:
        pipeline.stop()


def test_two_hiamp_views_show_their_own_channels(tmp_path):
    app = QApplication.instance() or QApplication([])
    device = make_device("hiamp", {"channel_count": 32,
                                   "sampling_rate": 256,
                                   "electrodes": ["Fp1", "Fp2"]},
                         tmp_path, simulate=True)
    first, second = HIampScope(device), HIampScope(device)
    # Its channel pickers are in its own corner unless asked otherwise.
    assert first.isAncestorOf(first.page)
    assert first.isAncestorOf(first.page_size)
    bare = HIampScope(device, pickers_in_corner=False)
    assert not bare.isAncestorOf(bare.page)
    assert not bare.isAncestorOf(bare.page_size)
    assert first.options() == {"raw": False, "page_size": 16,
                               "first_channel": 0}
    pipeline = connect_all([device])
    try:
        _wait(app, 1.0)
        first.apply_config()     # connected: the amplifier's channels
        second.apply_config()
        assert first.page.count() == 2
        second.set_options({"raw": True, "page_size": 8,
                            "first_channel": 24})
        assert second.options() == {"raw": True, "page_size": 8,
                                    "first_channel": 24}
        first.refresh()
        second.refresh()
        assert first.scope._names[:3] == ["Fp1", "Fp2", "Ch3"]
        assert len(first.scope._names) == 16
        assert second.scope._names == [f"Ch{i}" for i in range(25, 33)]
        assert np.isfinite(second.scope.curves[0].getData()[1]).any()
    finally:
        pipeline.stop()
    first.reset()
    assert first.scope.curves[0].getData()[0] is None or \
        len(first.scope.curves[0].getData()[0]) == 0
    # Unknown options are ignored.
    first.set_options({"page_size": 5, "first_channel": 999})
    assert first.options()["page_size"] == 16
