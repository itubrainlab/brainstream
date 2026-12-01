"""The main window opens on a project, connects simulated devices and
draws their views (offscreen)."""
import time

from PySide6.QtWidgets import QApplication

from brainstream.project import Project
from brainstream.ui import theme
from brainstream.ui.forms import ConfigForm
from brainstream.ui.main_window import MainWindow


def test_main_window_simulated(tmp_path):
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    project = Project.create(tmp_path / "p", "P")
    project.add_device("unicorn", {})
    project.add_device("gp3", {})
    project.add_device("lsl", {})
    project.add_device("polar", {})
    project.add_device("shimmer", {})
    project.add_device("hiamp", {})
    project.add_device("webcam", {})
    project.add_device("obs", {})
    window = MainWindow(project, simulate=True)
    window.show()
    # Connect all: one g.Pype pipeline, started once with every device.
    window.pipeline.connect(list(window.devices.values()))
    assert window.pipeline.devices == list(window.devices.values())
    assert all(d.session is window.pipeline
               for d in window.devices.values())
    deadline = time.time() + 2
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
    for key, page in window.pages.items():
        window.column.select(key)
        page.refresh()
    # The dashboard: every device's visualizations, drawn together.
    from brainstream.ui.device_column import DASHBOARD
    from brainstream.ui.tiles import SPECS
    window.column.select(DASHBOARD)
    assert window.stack.currentWidget() is window.dashboard
    assert list(window.dashboard.tiles) == [spec.id for spec in SPECS]
    for visual in window.dashboard.tiles.values():
        visual.refresh()
    window._refresh_view()
    window._refresh_status()
    assert all(d.running for d in window.devices.values())
    window.close()
    assert not any(d.running for d in window.devices.values())


def test_simulate_flag_is_shown_and_not_saved(tmp_path):
    """Started with --simulate, every page says so and shows its device
    simulated, but the project keeps its own settings."""
    app = QApplication.instance() or QApplication([])
    project = Project.create(tmp_path / "p", "P")
    project.add_device("webcam", {"simulate": False})
    window = MainWindow(project, simulate=True)
    page = window.pages["webcam"]
    assert not page.forced.isHidden()
    assert "simulated" in page.state_label.text()
    box = next(f.fields["simulate"] for f in page.findChildren(ConfigForm)
               if "simulate" in f.fields)
    assert box.isChecked() and not box.isEnabled()
    window.close()
    assert Project.load(project.path).devices["webcam"]["simulate"] is False

    window = MainWindow(Project.load(project.path), simulate=False)
    page = window.pages["webcam"]
    assert page.forced.isHidden()
    assert "simulated" not in page.state_label.text()
    window.close()


def _connected_window(tmp_path):
    app = QApplication.instance() or QApplication([])
    project = Project.create(tmp_path / "p", "P")
    project.add_device("unicorn", {})
    project.add_device("lsl", {})
    window = MainWindow(project, simulate=True)
    window.show()
    window.pipeline.connect(list(window.devices.values()))
    assert all(d.running for d in window.devices.values())
    return app, window


def test_quitting_without_closing_the_window_disconnects(tmp_path):
    app, window = _connected_window(tmp_path)
    app.aboutToQuit.emit()
    assert not any(d.running for d in window.devices.values())
    window.shutdown_devices()  # a second call does nothing
    window.close()


def test_ctrl_c_closes_the_window_and_disconnects(tmp_path):
    import signal
    from brainstream.app import close_on_signals
    app, window = _connected_window(tmp_path)
    before = signal.getsignal(signal.SIGINT)
    try:
        timer = close_on_signals(app)
        signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
        timer.stop()
    finally:
        signal.signal(signal.SIGINT, before)
    assert not window.isVisible()
    assert not any(d.running for d in window.devices.values())


def test_clicking_a_supported_device_does_not_add_it(tmp_path):
    """Issue #43: only the card's + button adds a device."""
    from brainstream.ui.device_column import DeviceColumn
    app = QApplication.instance() or QApplication([])
    column = DeviceColumn()
    added = []
    column.add_requested.connect(added.append)
    column.rebuild("P", "bids", {})
    card = column.findChildren(type(column.cards["project"]))
    supported = [c for c in card if c.property("available") == "true"]
    assert supported
    supported[0].clicked.emit()
    assert added == []
    supported[0].button.click()
    assert len(added) == 1


def test_new_project_leaves_the_unicorn_out(tmp_path):
    """Issue #41: a new project has the g.HIamp, not the Unicorn."""
    from brainstream.devices import DEVICE_TYPES
    from brainstream.ui.project_dialog import NewProjectDialog
    app = QApplication.instance() or QApplication([])
    assert next(iter(DEVICE_TYPES)) == "hiamp"
    dialog = NewProjectDialog()
    dialog.name.setText("Lab")
    dialog.location.edit.setText(str(tmp_path))
    dialog._create()
    devices = dialog.project.devices
    assert "hiamp" in devices and "unicorn" not in devices
    assert devices["gp3"]["host"] == "10.0.0.2"
    assert devices["hiamp"]["latency_ms"] == 10.0


def test_hiamp_viewer_auto_scaling_and_raw(tmp_path):
    """Issues #45 and #46: the g.HIamp's viewer scales itself on Auto, and
    its raw view keeps the traces in their rows."""
    from brainstream.ui.hiamp_page import AUTO_SCALING
    app = QApplication.instance() or QApplication([])
    project = Project.create(tmp_path / "p", "P")
    project.add_device("hiamp", {"channel_count": 8})
    window = MainWindow(project, simulate=True)
    window.show()
    window.pipeline.connect(list(window.devices.values()))
    page = window.pages["hiamp"]
    page.scaling.setCurrentText(AUTO_SCALING)
    assert window.devices["hiamp"].config.view_scaling == AUTO_SCALING
    view = page.scope_view          # the page's viewer
    view.source.raw.setChecked(True)
    assert view.source.is_raw()
    deadline = time.time() + 1.5
    while time.time() < deadline:
        app.processEvents()
        page.refresh()
        time.sleep(0.05)
    assert view.scope.scale_uv > 0
    assert "µV per row" in view.scope.item.getAxis("left").labelText
    window.close()
