"""The dashboard page: the layout's tiles in a grid, drawn live, following
the devices."""
import logging
import time

from PySide6.QtWidgets import QApplication

from brainstream.dashboard import Layout, Tile
from brainstream.devices import DEVICE_TYPES, make_device
from brainstream.devices.base import IDLE
from brainstream.ui.dashboard_page import ROW_HEIGHT, DashboardPage
from brainstream.ui.tiles import SPECS, layout_for

from conftest import connect_all


def _app():
    return QApplication.instance() or QApplication([])


def _devices(tmp_path, keys=DEVICE_TYPES):
    return {key: make_device(key, {}, tmp_path, simulate=True)
            for key in keys}


def _place(page, tile_id):
    grid = page.grid
    return grid.getItemPosition(grid.indexOf(page.tiles[tile_id]))


def test_every_visualization_drawn_live(tmp_path, caplog):
    app = _app()
    devices = _devices(tmp_path)
    page = DashboardPage()
    page.show_layout(layout_for({}, devices), devices)
    page.resize(1400, 900)
    page.show()
    assert list(page.tiles) == [spec.id for spec in SPECS]
    assert page.count_label.text() == f"{len(SPECS)} visualizations"
    assert page.empty.isHidden() and not page.scroll.isHidden()
    columns = page.layout_.columns
    assert _place(page, "hiamp.scope") == (0, 0, 1, columns)
    assert _place(page, "unicorn.scope") == (1, 0, 1, columns)
    assert _place(page, "unicorn.spectrum") == (2, 0, 1, 1)
    assert page.tiles["polar.ecg"].title() == "Polar H10 · ECG"

    pipeline = connect_all(list(devices.values()))
    try:
        deadline = time.time() + 2
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.02)
        with caplog.at_level(logging.WARNING):
            page.refresh()
        assert "failed to draw" not in caplog.text
        for tile_id, visual in page.tiles.items():
            visual.refresh()        # raises, if one cannot draw
        assert page.tiles["polar.heart"].bpm.text().isdigit()
    finally:
        pipeline.stop()
    page.set_state("polar", IDLE)
    assert page.tiles["polar.heart"].bpm.text() == "—"


def test_a_failing_tile_does_not_stop_the_others(tmp_path, caplog):
    _app()
    devices = _devices(tmp_path, ["polar", "lsl"])
    page = DashboardPage()
    page.show_layout(layout_for({}, devices), devices)
    drawn = []

    def fail():
        raise RuntimeError("broken")
    page.tiles["polar.heart"].refresh = fail
    page.tiles["lsl.events"].refresh = lambda: drawn.append(1)
    with caplog.at_level(logging.ERROR):
        page.refresh()
        page.refresh()
    assert drawn == [1, 1]
    assert caplog.text.count("polar.heart failed to draw") == 1


def test_layout_and_view_settings(tmp_path, caplog):
    _app()
    devices = _devices(tmp_path, ["unicorn", "shimmer", "polar"])
    page = DashboardPage()
    layout = Layout(columns=2, tiles=[
        Tile("unicorn.scope", 0, 0, row_span=2),
        Tile("shimmer.ppg", 0, 1, options={}),
        Tile("polar.ecg", 1, 1),
        Tile("polar.heart", 1, 1),               # overlaps polar.ecg
        Tile("polar.trend", 0, 2),               # past the last column
        Tile("webcam.video", 2, 0),              # not in the project
        Tile("unicorn.spectrum", 3, 0),          # under an empty row
    ])
    with caplog.at_level(logging.WARNING):
        page.show_layout(layout, devices)
    assert list(page.tiles) == ["unicorn.scope", "shimmer.ppg", "polar.ecg",
                                "unicorn.spectrum"]
    assert "polar.heart does not fit" in caplog.text
    assert "polar.trend does not fit" in caplog.text
    assert _place(page, "unicorn.scope") == (0, 0, 2, 1)
    assert page.grid.rowCount() == 4
    assert page.grid.rowMinimumHeight(2) == 0        # nothing in it
    assert page.grid.rowMinimumHeight(3) == ROW_HEIGHT

    # View settings are kept through a rebuild and into the layout.
    page.tiles["unicorn.scope"].set_options({"raw": True})
    devices["shimmer"].config.ppg = False             # no ear clip
    page.config_changed("shimmer")
    assert "shimmer.ppg" not in page.tiles
    assert page.tiles["unicorn.scope"].options() == {"raw": True}
    kept = page.current_layout()
    assert kept.tile("unicorn.scope").options == {"raw": True}
    assert kept.tile("shimmer.ppg") is not None        # for when it can
    assert len(kept.tiles) == len(layout.tiles)
    devices["shimmer"].config.ppg = True
    page.config_changed("shimmer")
    assert "shimmer.ppg" in page.tiles

    # A configuration change that shows the same tiles keeps them.
    scope = page.tiles["unicorn.scope"]
    devices["unicorn"].config.electrodes = ["Fz"]
    page.config_changed("unicorn")
    assert page.tiles["unicorn.scope"] is scope


def test_nothing_to_show(tmp_path):
    _app()
    page = DashboardPage()
    assert page.tiles == {} and not page.empty.isHidden()
    assert page.scroll.isHidden()
    assert page.count_label.text() == "0 visualizations"
    devices = _devices(tmp_path, ["lsl"])
    page.show_layout(layout_for({}, devices), devices)
    assert page.count_label.text() == "1 visualization"
    page.show_layout(Layout(), devices)       # chosen: none
    assert page.tiles == {} and not page.empty.isHidden()


def test_default_layout_shows_a_view_once_the_device_allows_it(tmp_path):
    _app()
    devices = {"shimmer": make_device("shimmer", {"ppg": False}, tmp_path,
                                      simulate=True)}
    page = DashboardPage()
    page.show_layout(layout_for({}, devices), devices)
    assert list(page.tiles) == ["shimmer.value", "shimmer.gsr"]
    devices["shimmer"].config.ppg = True
    page.config_changed("shimmer")
    assert list(page.tiles) == ["shimmer.value", "shimmer.gsr",
                                "shimmer.ppg"]
