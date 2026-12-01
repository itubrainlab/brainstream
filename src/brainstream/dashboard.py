"""The dashboard's layout: which device visualizations it shows, and where.

The dashboard is a grid of ``columns`` columns and as many rows as its
tiles need. Each tile shows one visualization, named
``<device type>.<visualization>`` (e.g. ``unicorn.scope``), from its row
and column over ``row_span`` rows and ``col_span`` columns, so a wide
view such as an EEG viewer can take the whole width.

The layout is stored in the project (:attr:`Project.dashboard`) as a
plain dict; an empty one means the project has not chosen one yet, and the
dashboard shows every visualization in a default layout. Nothing here
needs Qt, so it is tested on its own.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

DEFAULT_COLUMNS = 3
MAX_COLUMNS = 6
#: A tile spanning this many columns takes the whole width, whatever the
#: number of columns.
FULL_WIDTH = 0


@dataclass
class Tile:
    """One visualization and the cells of the grid it covers."""

    id: str
    row: int = 0
    col: int = 0
    row_span: int = 1
    col_span: int = 1
    #: The visualization's own view settings (e.g. raw or filtered).
    options: dict = field(default_factory=dict)

    @property
    def device(self) -> str:
        """The type of the device the visualization belongs to."""
        return self.id.split(".", 1)[0]

    def cells(self) -> set[tuple[int, int]]:
        return {(r, c)
                for r in range(self.row, self.row + self.row_span)
                for c in range(self.col, self.col + self.col_span)}

    @classmethod
    def from_dict(cls, data: dict) -> "Tile":
        """Raises ValueError (or TypeError) for a tile that cannot be one."""
        tile_id = data["id"]
        if not isinstance(tile_id, str) or not tile_id:
            raise ValueError(f"Not a visualization: {tile_id!r}")
        options = data.get("options") or {}
        if not isinstance(options, dict):
            raise ValueError(f"Options of {tile_id} are not a dict")
        return cls(id=tile_id,
                   row=int(data.get("row", 0)), col=int(data.get("col", 0)),
                   row_span=int(data.get("row_span", 1)),
                   col_span=int(data.get("col_span", 1)),
                   options=dict(options))

    def to_dict(self) -> dict:
        return {"id": self.id, "row": self.row, "col": self.col,
                "row_span": self.row_span, "col_span": self.col_span,
                "options": dict(self.options)}


@dataclass
class Layout:
    """The dashboard's grid and its tiles, in the order they were added."""

    columns: int = DEFAULT_COLUMNS
    tiles: list[Tile] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> "Layout":
        """Tolerant, as projects are: a missing or unreadable number of
        columns takes the default, and unreadable tiles are left out."""
        data = data if isinstance(data, dict) else {}
        try:
            columns = int(data.get("columns", DEFAULT_COLUMNS))
        except (TypeError, ValueError):
            columns = DEFAULT_COLUMNS
        columns = min(max(columns, 1), MAX_COLUMNS)
        tiles = []
        for item in data.get("tiles") or []:
            try:
                tiles.append(Tile.from_dict(item))
            except (KeyError, TypeError, ValueError):
                continue
        return cls(columns=columns, tiles=tiles)

    def to_dict(self) -> dict:
        return {"columns": self.columns,
                "tiles": [t.to_dict() for t in self.tiles]}

    # -- reading -------------------------------------------------------------

    @property
    def rows(self) -> int:
        """Rows the tiles take, down to the lowest one."""
        return max((t.row + t.row_span for t in self.tiles), default=0)

    def tile(self, tile_id: str) -> Optional[Tile]:
        return next((t for t in self.tiles if t.id == tile_id), None)

    def problems(self) -> list[str]:
        """Why the layout cannot be shown as it is; empty when it can."""
        found = []
        seen: set[str] = set()
        taken: dict[tuple[int, int], str] = {}
        for t in self.tiles:
            if t.id in seen:
                found.append(f"{t.id} is in the layout twice.")
                continue
            seen.add(t.id)
            if t.row < 0 or t.col < 0 or t.row_span < 1 or t.col_span < 1:
                found.append(f"{t.id} has a negative place or an empty "
                             f"span.")
                continue
            if t.col + t.col_span > self.columns:
                found.append(f"{t.id} reaches past column {self.columns}.")
                continue
            for cell in sorted(t.cells()):
                other = taken.get(cell)
                if other is not None:
                    found.append(f"{t.id} overlaps {other} (row "
                                 f"{cell[0] + 1}, column {cell[1] + 1}).")
                    break
            for cell in t.cells():
                taken.setdefault(cell, t.id)
        return found

    def first_free(self, row_span: int = 1, col_span: int = 1,
                   from_row: int = 0) -> tuple[int, int]:
        """The first place, row by row from ``from_row``, where a tile
        this big fits."""
        col_span = min(max(col_span, 1), self.columns)
        row_span = max(row_span, 1)
        taken = set().union(*(t.cells() for t in self.tiles))
        row = max(from_row, 0)
        while True:
            for col in range(self.columns - col_span + 1):
                cells = {(r, c) for r in range(row, row + row_span)
                         for c in range(col, col + col_span)}
                if not cells & taken:
                    return row, col
            row += 1

    # -- changing ------------------------------------------------------------

    def place(self, tile_id: str, row_span: int = 1,
              col_span: int = 1, options: Optional[dict] = None,
              from_row: int = 0) -> Tile:
        """Add a visualization at the first place it fits, from row
        ``from_row`` on. A ``col_span`` of :data:`FULL_WIDTH`, or wider
        than the grid, takes the whole width."""
        if self.tile(tile_id) is not None:
            raise ValueError(f"{tile_id} is already in the layout.")
        if col_span == FULL_WIDTH or col_span > self.columns:
            col_span = self.columns
        row_span = max(row_span, 1)
        row, col = self.first_free(row_span, col_span, from_row)
        tile = Tile(tile_id, row, col, row_span, col_span,
                    dict(options or {}))
        self.tiles.append(tile)
        return tile

    def remove(self, tile_id: str) -> None:
        self.tiles = [t for t in self.tiles if t.id != tile_id]

    def keep_devices(self, device_types: Iterable[str]) -> None:
        """Forget the tiles of devices not among ``device_types``."""
        keep = set(device_types)
        self.tiles = [t for t in self.tiles if t.device in keep]


def default_layout(visualizations: Iterable[tuple[str, int]],
                   columns: int = DEFAULT_COLUMNS) -> Layout:
    """Every visualization, in the order given, each at the first place it
    fits, each device's starting on a row of its own, below the others'.
    ``visualizations`` are ``(id, col_span)`` pairs; a ``col_span`` of
    :data:`FULL_WIDTH` takes the whole width."""
    layout = Layout(columns=min(max(columns, 1), MAX_COLUMNS))
    device = None
    start = 0
    for tile_id, col_span in visualizations:
        if layout.tile(tile_id) is not None:
            continue
        tile_device = tile_id.split(".", 1)[0]
        if tile_device != device:
            device, start = tile_device, layout.rows
        layout.place(tile_id, col_span=col_span, from_row=start)
    return layout
