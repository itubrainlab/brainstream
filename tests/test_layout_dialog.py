"""Choosing the dashboard's layout in its dialog."""
from PySide6.QtWidgets import QApplication

from brainstream.dashboard import Layout, Tile
from brainstream.devices import make_device
from brainstream.project import Project
from brainstream.ui.layout_dialog import LayoutDialog
from brainstream.ui.main_window import MainWindow
from brainstream.ui.tiles import layout_for


def _devices(tmp_path, *keys, **configs):
    QApplication.instance() or QApplication([])
    return {key: make_device(key, configs.get(key, {}), tmp_path,
                             simulate=True) for key in keys}


def test_shows_the_layout_given(tmp_path):
    devices = _devices(tmp_path, "unicorn", "polar")
    layout = Layout(columns=2, tiles=[
        Tile("unicorn.scope", 0, 0, 1, 2, {"raw": True}),
        Tile("polar.ecg", 1, 1)])
    dialog = LayoutDialog(layout, devices)
    assert list(dialog.rows) == ["unicorn.scope", "unicorn.spectrum",
                                 "polar.heart", "polar.ecg", "polar.trend"]
    assert dialog.columns.value() == 2
    scope = dialog.rows["unicorn.scope"]
    assert scope.show.isChecked() and scope.place() == (0, 0, 1, 2)
    # Shown counted from 1.
    ecg = dialog.rows["polar.ecg"]
    assert (ecg.row.value(), ecg.col.value()) == (2, 2)
    assert not dialog.rows["polar.heart"].show.isChecked()
    assert not dialog.rows["polar.heart"].row.isEnabled()
    assert dialog.ok.isEnabled() and dialog.problems.isHidden()
    # Unchanged, it gives the layout back, view settings and all.
    assert dialog.chosen_layout().to_dict() == layout.to_dict()


def test_showing_places_and_problems_block_ok(tmp_path):
    devices = _devices(tmp_path, "unicorn", "polar")
    dialog = LayoutDialog(Layout(columns=2, tiles=[
        Tile("unicorn.scope", 0, 0, 1, 2)]), devices)
    dialog.rows["polar.heart"].show.setChecked(True)
    assert dialog.rows["polar.heart"].place() == (1, 0, 1, 1)
    dialog.rows["polar.ecg"].show.setChecked(True)
    assert dialog.rows["polar.ecg"].place() == (1, 1, 1, 1)
    # A wide one goes where the whole width is free.
    dialog.rows["unicorn.scope"].show.setChecked(False)
    dialog.rows["unicorn.scope"].show.setChecked(True)
    assert dialog.rows["unicorn.scope"].place() == (0, 0, 1, 2)
    assert dialog.ok.isEnabled()

    # Overlapping: said, with the visualizations' names, and not kept.
    dialog.rows["polar.ecg"].col.setValue(1)
    assert not dialog.ok.isEnabled()
    assert "Polar H10 · ECG overlaps Polar H10 · Heart" in \
        dialog.problems.text()
    assert not dialog.problems.isHidden()
    dialog.rows["polar.ecg"].row.setValue(3)
    assert dialog.ok.isEnabled() and dialog.problems.isHidden()

    # Fewer columns than a tile spans.
    dialog.columns.setValue(1)
    assert not dialog.ok.isEnabled()
    assert "reaches past column 1" in dialog.problems.text()
    dialog.rows["unicorn.scope"].col_span.setValue(1)
    assert dialog.ok.isEnabled(), dialog.problems.text()
    chosen = dialog.chosen_layout()
    assert chosen.columns == 1
    assert [(t.id, t.row, t.col) for t in chosen.tiles] == [
        ("unicorn.scope", 0, 0), ("polar.heart", 1, 0), ("polar.ecg", 2, 0)]


def test_default_layout_button(tmp_path):
    devices = _devices(tmp_path, "gp3", "shimmer", shimmer={"ppg": False})
    dialog = LayoutDialog(Layout(columns=5), devices)
    assert not any(line.show.isChecked() for line in dialog.rows.values())
    assert "(hidden by its settings now)" in \
        dialog.rows["shimmer.ppg"].name.text()
    assert "hidden" not in dialog.rows["shimmer.gsr"].name.text()
    dialog.default.click()
    assert dialog.chosen_layout().to_dict() == \
        layout_for({}, devices).to_dict()
    assert dialog.columns.value() == layout_for({}, devices).columns


def test_edit_layout_from_the_window(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    project = Project.create(tmp_path / "p", "P")
    project.add_device("polar", {})
    project.add_device("lsl", {})
    window = MainWindow(project, simulate=True)
    seen = {}

    def exec_(dialog):
        seen["rows"] = list(dialog.rows)
        dialog.rows["polar.trend"].show.setChecked(False)
        dialog.rows["lsl.events"].col_span.setValue(3)
        dialog.rows["lsl.events"].col.setValue(1)
        return LayoutDialog.DialogCode.Accepted
    monkeypatch.setattr(LayoutDialog, "exec", exec_)
    window.dashboard.edit.click()
    assert seen["rows"] == ["polar.heart", "polar.ecg", "polar.trend",
                            "lsl.events"]
    stored = Layout.from_dict(Project.load(project.path).dashboard)
    assert [t.id for t in stored.tiles] == ["polar.heart", "polar.ecg",
                                            "lsl.events"]
    assert stored.tile("lsl.events").col_span == 3
    assert list(window.dashboard.tiles) == [t.id for t in stored.tiles]

    # Cancelled, nothing changes.
    monkeypatch.setattr(LayoutDialog, "exec",
                        lambda d: LayoutDialog.DialogCode.Rejected)
    window.dashboard.edit.click()
    assert Layout.from_dict(Project.load(project.path).dashboard) == stored
    window.close()
