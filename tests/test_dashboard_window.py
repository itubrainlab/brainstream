"""The dashboard in the main window: its entry in the device column, drawn
by the window's timer, following the devices added and removed, and its
view settings kept in the project."""
import time

from PySide6.QtWidgets import QApplication, QMessageBox

from brainstream.dashboard import Layout
from brainstream.devices.base import IDLE
from brainstream.project import Project
from brainstream.ui.device_column import DASHBOARD
from brainstream.ui.main_window import MainWindow


def _window(tmp_path, *devices, project=None):
    QApplication.instance() or QApplication([])
    if project is None:
        project = Project.create(tmp_path / "p", "P")
        for key in devices:
            project.add_device(key, {})
    return MainWindow(project, simulate=True)


def _wait_until(app, done, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline and not done():
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()


def test_dashboard_entry_drawn_by_the_window(tmp_path):
    """One device only: disconnecting it stops the pipeline, rather than
    restarting it with the others in the background while the test goes
    on."""
    app = QApplication.instance() or QApplication([])
    window = _window(tmp_path, "polar")
    try:
        assert DASHBOARD in window.column.cards
        window.show()
        window.column.select(DASHBOARD)
        assert window.stack.currentWidget() is window.dashboard
        assert window.column.cards[DASHBOARD].property("selected") == "true"
        assert list(window.dashboard.tiles) == [
            "polar.heart", "polar.ecg", "polar.trend"]
        window.pipeline.connect(list(window.devices.values()))
        heart = window.dashboard.tiles["polar.heart"]
        ecg = window.dashboard.tiles["polar.ecg"]

        def drawn():
            window._refresh_view()
            return heart.bpm.text().isdigit()
        _wait_until(app, drawn, 5)
        assert heart.bpm.text().isdigit()
        assert len(ecg.ecg_curve.getData()[0]) > 0
        # Disconnected, its tiles show nothing: the window hears of it
        # through its relay, so wait for the state it relays.
        window.disconnect_device("polar")
        _wait_until(app, lambda: window.devices["polar"].state == IDLE, 10)
        assert window.devices["polar"].state == IDLE
        assert heart.bpm.text() == "—"
        assert len(ecg.ecg_curve.getData()[0] or []) == 0
    finally:
        window.close()
    assert all(d.state == IDLE for d in window.devices.values())


def test_default_layout_follows_the_devices(tmp_path):
    window = _window(tmp_path, "unicorn")
    window._add_device("polar")
    assert "polar.ecg" in window.dashboard.tiles
    window.column.select(DASHBOARD)
    window.column.select("unicorn")        # nothing changed: nothing kept
    window.close()
    assert window.project.dashboard == {}
    assert Project.load(window.project.path).dashboard == {}


def test_view_settings_are_kept(tmp_path):
    window = _window(tmp_path, "unicorn", "lsl")
    window.column.select(DASHBOARD)
    window.dashboard.tiles["unicorn.scope"].set_options({"raw": True})
    window.column.select("lsl")
    kept = Layout.from_dict(Project.load(window.project.path).dashboard)
    assert kept.tile("unicorn.scope").options == {"raw": True}
    window.close()
    again = _window(tmp_path, project=Project.load(window.project.path))
    assert again.dashboard.tiles["unicorn.scope"].options() == {"raw": True}
    # Saved on closing too.
    again.dashboard.tiles["unicorn.scope"].set_options({"raw": False})
    again.close()
    kept = Layout.from_dict(Project.load(window.project.path).dashboard)
    assert kept.tile("unicorn.scope").options == {"raw": False}


def test_own_layout_with_devices_added_and_removed(tmp_path, monkeypatch):
    project = Project.create(tmp_path / "p", "P")
    project.add_device("polar", {})
    project.add_device("lsl", {})
    project.dashboard = Layout(columns=2).to_dict()
    project.dashboard["tiles"] = [{"id": "lsl.events", "row": 0, "col": 1}]
    project.save()
    window = _window(tmp_path, project=project)
    assert list(window.dashboard.tiles) == ["lsl.events"]   # its own choice
    window._add_device("shimmer")
    layout = Layout.from_dict(window.project.dashboard)
    assert [(t.id, t.row, t.col) for t in layout.tiles] == [
        ("lsl.events", 0, 1), ("shimmer.value", 1, 0),
        ("shimmer.gsr", 1, 1), ("shimmer.ppg", 2, 0)]
    assert list(window.dashboard.tiles) == [t.id for t in layout.tiles]
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    window._remove_device("lsl")
    layout = Layout.from_dict(Project.load(project.path).dashboard)
    assert [t.id for t in layout.tiles] == [
        "shimmer.value", "shimmer.gsr", "shimmer.ppg"]
    assert "lsl.events" not in window.dashboard.tiles
    window.close()


def test_configuration_reaches_the_dashboard(tmp_path):
    window = _window(tmp_path, "shimmer")
    assert "shimmer.ppg" in window.dashboard.tiles
    window.devices["shimmer"].config.ppg = False
    window.pages["shimmer"].config_changed.emit()
    assert "shimmer.ppg" not in window.dashboard.tiles
    assert Project.load(window.project.path).devices["shimmer"]["ppg"] \
        is False
    window.close()
