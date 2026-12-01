"""The visualizations the dashboard offers, device by device."""
from PySide6.QtWidgets import QApplication

from brainstream.dashboard import Layout, Tile
from brainstream.devices import DEVICE_TYPES, make_device
from brainstream.ui.tiles import (SPECS, TILES, layout_for, make_tile,
                                  shown_tiles, specs_of, tiles_for)


def _devices(tmp_path, **configs):
    return {key: make_device(key, configs.get(key, {}), tmp_path,
                             simulate=True)
            for key in DEVICE_TYPES}


def test_every_device_offers_visualizations_in_column_order():
    types = [spec.device_type for spec in SPECS]
    assert set(types) == set(DEVICE_TYPES)
    # Grouped by device, in the device column's order.
    firsts = list(dict.fromkeys(types))
    assert firsts == list(DEVICE_TYPES)
    assert len(TILES) == len(SPECS)


def test_each_visualization_is_made_with_its_title(tmp_path):
    QApplication.instance() or QApplication([])
    devices = _devices(tmp_path)
    for spec in SPECS:
        device = devices[spec.device_type]
        assert spec.make(device).title() == spec.title, spec.id
        tile = make_tile(spec, device)
        assert tile.title() == f"{device.NAME} · {spec.title}"
        assert tile.device is device
    # The layout's view settings are applied.
    scope = make_tile(TILES["unicorn.scope"], devices["unicorn"],
                      {"raw": True})
    assert scope.options() == {"raw": True}


def test_what_the_devices_can_show(tmp_path):
    devices = _devices(tmp_path, shimmer={"ppg": False})
    ids = [spec.id for spec in tiles_for(devices)]
    assert "shimmer.ppg" not in ids and "shimmer.gsr" in ids
    assert ids == [spec.id for spec in SPECS if spec.id != "shimmer.ppg"]
    only = {"polar": devices["polar"], "gp3": devices["gp3"]}
    assert [spec.id for spec in tiles_for(only)] == [
        "gp3.eyes", "gp3.gaze", "gp3.pupils", "gp3.calibration",
        "polar.heart", "polar.ecg", "polar.trend"]


def test_layout_default_or_stored(tmp_path):
    devices = _devices(tmp_path)
    default = layout_for({}, devices)
    assert default.problems() == []
    assert [t.id for t in default.tiles] == [s.id for s in SPECS]
    # The g.HIamp first, as in the device column (issue #41); both EEG
    # viewers across the whole width.
    hiamp = default.tile("hiamp.scope")
    assert (hiamp.row, hiamp.col, hiamp.col_span) == (0, 0, default.columns)
    unicorn = default.tile("unicorn.scope")
    assert (unicorn.row, unicorn.col, unicorn.col_span) == (
        1, 0, default.columns)
    # A view the configuration hides keeps its place, for when it shows.
    no_clip = _devices(tmp_path, shimmer={"ppg": False})
    assert layout_for({}, no_clip).to_dict() == default.to_dict()
    stored = Layout(columns=2, tiles=[Tile("polar.ecg", 0, 1)]).to_dict()
    assert layout_for(stored, devices).to_dict() == stored
    assert layout_for({}, {}).tiles == []


def test_shown_tiles_leave_out_what_cannot_be_shown(tmp_path):
    devices = _devices(tmp_path, shimmer={"ppg": False})
    del devices["obs"]
    layout = Layout(tiles=[Tile("polar.ecg", 0, 0),
                           Tile("obs.video", 0, 1),        # not in project
                           Tile("shimmer.ppg", 0, 2),      # no ear clip
                           Tile("polar.future", 1, 0),     # unknown
                           Tile("lsl.events", 1, 1)])
    shown = list(shown_tiles(layout, devices))
    assert [(t.id, s.id, d.TYPE) for t, s, d in shown] == [
        ("polar.ecg", "polar.ecg", "polar"),
        ("lsl.events", "lsl.events", "lsl")]
    assert len(layout.tiles) == 5          # kept for when they can be


def test_specs_of_device_types():
    assert [s.id for s in specs_of(["shimmer"])] == [
        "shimmer.value", "shimmer.gsr", "shimmer.ppg"]
    assert specs_of([]) == []
