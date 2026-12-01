import json

from brainstream import project as proj
from brainstream.dashboard import (DEFAULT_COLUMNS, FULL_WIDTH, MAX_COLUMNS,
                                   Layout, Tile, default_layout)


def test_tile_device_and_cells():
    tile = Tile("unicorn.scope", row=1, col=0, row_span=2, col_span=2)
    assert tile.device == "unicorn"
    assert tile.cells() == {(1, 0), (1, 1), (2, 0), (2, 1)}


def test_default_layout_puts_wide_views_across_the_grid():
    """Wide views take the whole width; each device starts a row of its
    own, so devices are not mixed in a row."""
    layout = default_layout([("unicorn.scope", FULL_WIDTH),
                             ("unicorn.spectrum", 1),
                             ("polar.ecg", 1),
                             ("polar.heart", 1),
                             ("polar.trend", 1),
                             ("polar.extra", 1),
                             ("hiamp.scope", FULL_WIDTH),
                             ("webcam.video", 1)], columns=3)
    places = {t.id: (t.row, t.col, t.row_span, t.col_span)
              for t in layout.tiles}
    assert places == {"unicorn.scope": (0, 0, 1, 3),
                      "unicorn.spectrum": (1, 0, 1, 1),
                      "polar.ecg": (2, 0, 1, 1),
                      "polar.heart": (2, 1, 1, 1),
                      "polar.trend": (2, 2, 1, 1),
                      "polar.extra": (3, 0, 1, 1),
                      "hiamp.scope": (4, 0, 1, 3),
                      "webcam.video": (5, 0, 1, 1)}
    assert layout.rows == 6
    assert layout.problems() == []


def test_place_from_a_row():
    layout = Layout(columns=2, tiles=[Tile("a.x", 0, 0)])
    tile = layout.place("b.x", from_row=2)
    assert (tile.row, tile.col) == (2, 0)
    assert layout.first_free() == (0, 1)              # still fills gaps


def test_place_fills_gaps_and_clamps_spans():
    layout = Layout(columns=2, tiles=[Tile("a.x", 0, 1)])
    assert layout.place("b.x").to_dict()["col"] == 0      # the gap at (0, 0)
    wide = layout.place("c.x", col_span=5)
    assert (wide.row, wide.col, wide.col_span) == (1, 0, 2)
    tall = layout.place("d.x", row_span=2)
    assert (tall.row, tall.col, tall.row_span) == (2, 0, 2)
    assert layout.problems() == []


def test_problems_say_what_is_wrong():
    layout = Layout(columns=2, tiles=[
        Tile("a.x", 0, 0, col_span=2),
        Tile("b.x", 0, 1),                  # overlaps a.x
        Tile("c.x", 1, 1, col_span=2),      # past the last column
        Tile("d.x", -1, 0),                 # negative row
        Tile("e.x", 2, 0, row_span=0),      # empty span
        Tile("a.x", 3, 0),                  # twice
    ])
    found = layout.problems()
    assert len(found) == 5
    assert "b.x overlaps a.x (row 1, column 2)." in found
    assert "c.x reaches past column 2." in found
    assert any(p.startswith("d.x") for p in found)
    assert any(p.startswith("e.x") for p in found)
    assert "a.x is in the layout twice." in found


def test_round_trip_and_tolerance():
    layout = default_layout([("gp3.eyes", 1), ("lsl.events", 2)])
    layout.tiles[0].options["raw"] = True
    saved = json.loads(json.dumps(layout.to_dict()))
    assert Layout.from_dict(saved) == layout
    # Unreadable parts take defaults or are left out, as in projects.
    loaded = Layout.from_dict({"columns": "many", "tiles": [
        {"id": "polar.ecg", "row": 0, "col": 0, "from_the_future": 1},
        {"row": 1}, {"id": ""}, {"id": "x.y", "row": "top"},
        {"id": "x.z", "options": [1]}, "nonsense"]})
    assert loaded.columns == DEFAULT_COLUMNS
    assert [t.id for t in loaded.tiles] == ["polar.ecg"]
    assert Layout.from_dict(None) == Layout()
    assert Layout.from_dict({"columns": 99}).columns == MAX_COLUMNS
    assert Layout.from_dict({"columns": 0}).columns == 1


def test_keep_devices_and_remove():
    layout = default_layout([("unicorn.scope", 1), ("polar.ecg", 1),
                             ("polar.heart", 1)])
    layout.keep_devices(["unicorn", "gp3"])
    assert [t.id for t in layout.tiles] == ["unicorn.scope"]
    layout.remove("unicorn.scope")
    assert layout.tiles == []


def test_project_keeps_the_dashboard(tmp_path):
    p = proj.Project.create(tmp_path / "p", "P")
    assert p.dashboard == {}
    p.add_device("unicorn", {})
    p.add_device("polar", {})
    p.set_dashboard(default_layout([("unicorn.scope", FULL_WIDTH),
                                    ("polar.ecg", 1)]))
    loaded = proj.Project.load(p.path)
    assert Layout.from_dict(loaded.dashboard) == Layout.from_dict(p.dashboard)
    # Removing a device forgets its visualizations.
    loaded.remove_device("polar")
    again = Layout.from_dict(proj.Project.load(p.path).dashboard)
    assert [t.id for t in again.tiles] == ["unicorn.scope"]


def test_projects_without_a_dashboard_open(tmp_path):
    """Projects saved before the dashboard (or with a broken one) open with
    none, and removing a device leaves it unchosen."""
    p = proj.Project.create(tmp_path / "p", "P")
    p.add_device("unicorn", {})
    data = json.loads(p.path.read_text(encoding="utf-8"))
    data.pop("dashboard")
    p.path.write_text(json.dumps(data), encoding="utf-8")
    loaded = proj.Project.load(p.path)
    assert loaded.dashboard == {}
    loaded.remove_device("unicorn")
    assert proj.Project.load(p.path).dashboard == {}
    data["dashboard"] = ["not", "a", "dict"]
    p.path.write_text(json.dumps(data), encoding="utf-8")
    assert proj.Project.load(p.path).dashboard == {}
