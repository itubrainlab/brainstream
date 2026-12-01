"""The devices' visualizations draw on their own: several can show one
device at once, each with its own state and settings."""
import time

import numpy as np
from PySide6.QtWidgets import QApplication

from brainstream.devices import make_device
from brainstream.ui import quality
from brainstream.devices.base import Event
from brainstream.devices.gp3_backends import CalibrationQuality
from brainstream.ui.visuals import (GP3Calibration, GP3Eyes, GP3Gaze,
                                    GP3Pupils, HIampScope, LslEvents,
                                    PolarEcg,
                                    PolarHeart, PolarTrend, ShimmerGsr,
                                    ShimmerPpg, ShimmerValue, UnicornScope,
                                    UnicornSpectrum, VideoView)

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


def test_gp3_views(tmp_path):
    app = QApplication.instance() or QApplication([])
    device = make_device("gp3", {"mirror_view": False}, tmp_path,
                         simulate=True)
    eyes, gaze, pupils = GP3Eyes(device), GP3Gaze(device), GP3Pupils(device)
    calibration = GP3Calibration(device)
    other = GP3Gaze(device)
    assert eyes.eyes.mirror is False
    assert calibration.summary.text() == "Not calibrated yet."
    pipeline = connect_all([device])
    try:
        _wait(app, 1.5)
        for view in (eyes, gaze, pupils, calibration, other):
            view.refresh()
        assert eyes.eyes.connected
        assert len(gaze.gaze.trail) > 0
        assert np.array_equal(gaze.gaze.trail.shape, other.gaze.trail.shape)
        assert np.isfinite(pupils.pupil_curves["L"].getData()[1]).any()
    finally:
        pipeline.stop()
    for view in (eyes, gaze, pupils):
        view.reset()
    assert not eyes.eyes.connected
    assert len(gaze.gaze.trail) == 0
    assert len(pupils.pupil_curves["L"].getData()[0] or []) == 0

    # The calibration panel follows the device's calibration, and leaves
    # what its owner wrote (a calibration's progress) until it changes.
    calibration.summary.setText("Calibrating… point 3 of 9")
    calibration.refresh()
    assert calibration.summary.text() == "Calibrating… point 3 of 9"
    done = CalibrationQuality(accuracy_deg=0.6, screen=(1920, 1080))
    device.calibration_done(done)
    calibration.refresh()
    assert calibration.badge.text() == "GOOD"
    assert calibration.summary.text().startswith(f"{done.summary()} · ")
    assert "earlier session" not in calibration.summary.text()
    assert calibration.validation.text() == ""
    check = CalibrationQuality(kind="validation", accuracy_deg=0.8)
    device.calibration_done(check)
    calibration.refresh()
    assert calibration.validation.text() == f"Validation: {check.summary()}"


def test_polar_views(tmp_path):
    app = QApplication.instance() or QApplication([])
    device = make_device("polar", {}, tmp_path, simulate=True)
    heart, ecg, trend = (PolarHeart(device), PolarEcg(device),
                         PolarTrend(device))
    assert heart.bpm.text() == "—"
    pipeline = connect_all([device])
    try:
        _wait(app, 2.5)
        for view in (heart, ecg, trend):
            view.refresh()
        assert heart.bpm.text().isdigit()       # the strap's last rate
        assert heart.rr.text().startswith("last RR ")
        assert len(ecg.ecg_curve.getData()[0]) > 0
        assert len(trend.trend_curve.getData()[0]) > 0
    finally:
        pipeline.stop()
    for view in (heart, ecg, trend):
        view.reset()
    assert heart.bpm.text() == "—" and heart.rr.text() == ""
    assert len(ecg.ecg_curve.getData()[0] or []) == 0
    assert len(trend.trend_curve.getData()[0] or []) == 0


def test_shimmer_views(tmp_path):
    app = QApplication.instance() or QApplication([])
    device = make_device("shimmer", {"ppg": True}, tmp_path, simulate=True)
    value, gsr, ppg = (ShimmerValue(device), ShimmerGsr(device),
                       ShimmerPpg(device))
    assert value.value.text() == "—"
    pipeline = connect_all([device])
    try:
        _wait(app, 1.5)
        for view in (value, gsr, ppg):
            view.refresh()
        assert value.value.text() != "—"
        assert value.resistance.text().endswith(" kΩ")
        t, _ = gsr.gsr_curve.getData()
        assert len(t) > 0 and t[-1] == 0
        t, _ = ppg.ppg_curve.getData()
        assert len(t) > 0 and t.min() > -8
    finally:
        pipeline.stop()
    for view in (value, gsr, ppg):
        view.reset()
    assert value.value.text() == "—" and value.battery_label.text() == ""
    assert len(gsr.gsr_curve.getData()[0] or []) == 0
    assert len(ppg.ppg_curve.getData()[0] or []) == 0


def test_shimmer_pulse_needs_the_ear_clip(tmp_path):
    app = QApplication.instance() or QApplication([])
    device = make_device("shimmer", {"ppg": False}, tmp_path, simulate=True)
    gsr, ppg = ShimmerGsr(device), ShimmerPpg(device)
    pipeline = connect_all([device])
    try:
        _wait(app, 1.0)
        gsr.refresh()
        ppg.refresh()
        assert len(gsr.gsr_curve.getData()[0]) > 0
        assert len(ppg.ppg_curve.getData()[0] or []) == 0
    finally:
        pipeline.stop()


def test_lsl_event_logs(tmp_path):
    """Each log shows every event it has not shown yet, newest first,
    whenever it was made, and keeps the last EVENT_ROWS."""
    QApplication.instance() or QApplication([])
    from brainstream.ui.visuals import EVENT_ROWS
    device = make_device("lsl", {}, tmp_path, simulate=True)
    first = LslEvents(device)
    for i in range(3):
        device._event(Event(time=1000.0 + i, trial_type="markers",
                            value=str(i)))
    first.refresh()
    late = LslEvents(device)
    late.refresh()
    for log in (first, late):
        assert log.events.rowCount() == 3
        assert [log.events.item(r, 2).text() for r in range(3)] ==             ["2", "1", "0"]
        assert log.events.item(0, 1).text() == "markers"
        assert log.events.item(0, 3).text() == ""        # not recording
    first.refresh()                                     # nothing new
    assert first.events.rowCount() == 3
    for i in range(3, 3 + EVENT_ROWS):
        device._event(Event(time=1000.0 + i, trial_type="markers",
                            value=str(i)))
        if i % 100 == 0:
            first.refresh()
    first.refresh()
    assert first.events.rowCount() == EVENT_ROWS
    assert first.events.item(0, 2).text() == str(2 + EVENT_ROWS)


def test_two_video_views_of_one_camera(tmp_path):
    app = QApplication.instance() or QApplication([])
    device = make_device("webcam", {}, tmp_path, simulate=True)
    first, second = VideoView(device), VideoView(device)
    for view in (first, second):
        view.resize(400, 300)
        view.show()
        assert view.preview.text() == "Connect to see the video"
    pipeline = connect_all([device])
    try:
        _wait(app, 1.5)
        for view in (first, second):
            view.refresh()
            assert view.preview.pixmap() is not None
            assert not view.preview.pixmap().isNull()
            assert view.info.text().endswith(" fps")
    finally:
        pipeline.stop()
    first.reset()
    assert first.preview.text() == "Connect to see the video"
    assert first.info.text() == ""
    assert not second.preview.pixmap().isNull()      # its own


def test_hiamp_view_follows_auto_scaling_and_detrends_raw(tmp_path,
                                                        monkeypatch):
    """Issues #45 and #46, on any g.HIamp viewer (a dashboard's as the
    page's): the Scaling's Auto fits the rows, and raw traces are taken
    off their offset and drift (detrend_sweep itself is tested in
    test_hiamp_view.py; the simulated amplifier hardly drifts)."""
    from brainstream import presets
    from brainstream.ui import visuals
    from brainstream.ui.multi_scope import AUTO_SCALING, AUTO_STEPS
    app = QApplication.instance() or QApplication([])
    hundred = next(k for k, v in presets.SCALINGS.items() if v == 100.0)
    device = make_device("hiamp", {"channel_count": 8,
                                   "view_scaling": hundred}, tmp_path,
                         simulate=True)
    view = HIampScope(device)
    assert view.scope.scale_uv == 100.0
    assert view.scope.item.getAxis("left").labelText == "±100 µV per row"
    device.config.view_scaling = AUTO_SCALING
    view.apply_config()                  # Auto: kept until a frame fits it
    assert view.scope.scale_uv == 100.0
    detrended = []
    real = visuals.detrend_sweep
    monkeypatch.setattr(visuals, "detrend_sweep",
                        lambda *a: (detrended.append(a[2]), real(*a)))
    fitted = []
    real_fit = visuals.auto_scale
    monkeypatch.setattr(visuals, "auto_scale",
                        lambda *a: fitted.append(real_fit(*a)) or fitted[-1])
    pipeline = connect_all([device])
    try:
        _wait(app, 1.5)
        view.refresh()                   # filtered: as it is
        assert detrended == []
        assert len(fitted) == 1 and fitted[0] in AUTO_STEPS
        assert view.scope.scale_uv == fitted[0]
        view.set_options({"raw": True})
        view.refresh()
        assert detrended == [device.signal_columns()[:8]]
        # A fixed scaling is not fitted.
        device.config.view_scaling = hundred
        view.apply_config()
        view.refresh()
        assert len(fitted) == 2 and view.scope.scale_uv == 100.0
    finally:
        pipeline.stop()
