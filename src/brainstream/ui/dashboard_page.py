"""The dashboard: every device's visualizations on one page, laid out in
a grid as the project's dashboard layout says (see
:mod:`brainstream.dashboard`), each a visual of :mod:`.visuals` of its
own, beside the ones on the devices' pages."""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

from ..dashboard import Layout
from ..devices.base import RUNNING, Device
from . import icons
from .device_page import placeholder
from .tiles import make_tile, shown_tiles
from .visuals import Visual

log = logging.getLogger(__name__)

#: Height of a grid row, at least: below it, the page scrolls.
ROW_HEIGHT = 280


def placed_tiles(layout: Layout, devices: dict[str, Device]) -> list[tuple]:
    """The tiles to show, with their spec and device: those
    :func:`shown_tiles` keeps that also fit the grid. A layout edited by
    hand may not fit; what does not is left out, rather than drawn over
    another tile."""
    placed = []
    seen: set[str] = set()
    taken: set[tuple[int, int]] = set()
    for tile, spec, device in shown_tiles(layout, devices):
        cells = tile.cells()
        if (tile.row < 0 or tile.col < 0 or tile.row_span < 1
                or tile.col_span < 1
                or tile.col + tile.col_span > layout.columns
                or tile.id in seen or cells & taken):
            log.warning("Dashboard tile %s does not fit the layout; left "
                        "out", tile.id)
            continue
        seen.add(tile.id)
        taken |= cells
        placed.append((tile, spec, device))
    return placed


class DashboardPage(QWidget):
    """A grid of visualizations of the project's devices."""

    #: Edit layout was pressed.
    edit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(10, 8, 10, 8)
        column.setSpacing(6)

        header = QHBoxLayout()
        self.icon = QLabel()
        self.icon.setPixmap(icons.grid().pixmap(26, 26))
        header.addWidget(self.icon)
        header.addWidget(QLabel("<b>Dashboard</b>"))
        self.count_label = QLabel()
        self.count_label.setObjectName("Hint")
        header.addWidget(self.count_label)
        header.addStretch(1)
        #: Controls in the header's right end (e.g. editing the layout).
        self.controls = QHBoxLayout()
        header.addLayout(self.controls)
        self.edit = QPushButton("Edit layout…")
        self.edit.setToolTip("Choose the visualizations shown, and where")
        self.edit.clicked.connect(lambda: self.edit_requested.emit())
        self.controls.addWidget(self.edit)
        column.addLayout(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        column.addWidget(self.scroll, 1)
        self.empty = placeholder(
            "Nothing to show: add devices to the project, or choose "
            "visualizations for the dashboard.")
        column.addWidget(self.empty, 1)

        self.layout_ = Layout()
        self.devices: dict[str, Device] = {}
        #: The tiles shown, by visualization id, in the layout's order.
        self.tiles: dict[str, Visual] = {}
        #: Each tile's view settings as it was made, to tell a change.
        self._made_with: dict[str, dict] = {}
        self._failing: set[str] = set()
        self.show_layout(Layout(), {})

    # -- the grid ------------------------------------------------------------

    def show_layout(self, layout: Layout, devices: dict[str, Device]) -> None:
        """Show ``layout``'s tiles of ``devices``, each a new visual; tiles
        that cannot be shown now are left out (see :func:`placed_tiles`)."""
        self.layout_ = layout
        self.devices = devices
        self.tiles = {}
        self._made_with = {}
        self._failing = set()
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        rows: set[int] = set()
        for tile, spec, device in placed_tiles(layout, devices):
            visual = make_tile(spec, device, tile.options)
            grid.addWidget(visual, tile.row, tile.col, tile.row_span,
                           tile.col_span)
            self.tiles[tile.id] = visual
            self._made_with[tile.id] = visual.options()
            rows.update(range(tile.row, tile.row + tile.row_span))
        for col in range(layout.columns):
            grid.setColumnStretch(col, 1)
        # Rows no tile covers take no room.
        for row in rows:
            grid.setRowStretch(row, 1)
            grid.setRowMinimumHeight(row, ROW_HEIGHT)
        # The old grid and its visuals go with the widget it replaces.
        self.scroll.setWidget(body)
        self.grid = grid
        shown = len(self.tiles)
        self.scroll.setVisible(shown > 0)
        self.empty.setVisible(shown == 0)
        self.count_label.setText(
            f"{shown} visualization{'s' if shown != 1 else ''}")

    def current_layout(self) -> Layout:
        """The layout shown, with the view settings of the tiles whose
        settings changed since they were made (e.g. a viewer switched to
        raw); the others keep what the layout had, so an unchanged
        dashboard gives back the layout it was shown."""
        layout = Layout.from_dict(self.layout_.to_dict())
        for tile in layout.tiles:
            visual = self.tiles.get(tile.id)
            if visual is None:
                continue
            options = visual.options()
            if options != self._made_with.get(tile.id):
                tile.options = options
        return layout

    def visuals_of(self, device_type: str) -> list[Visual]:
        return [visual for tile_id, visual in self.tiles.items()
                if tile_id.split(".", 1)[0] == device_type]

    # -- following the devices ------------------------------------------------

    def set_state(self, device_type: str, state: str) -> None:
        """A device's state changed: when it is not running, its tiles show
        nothing."""
        if state == RUNNING:
            return
        for visual in self.visuals_of(device_type):
            visual.reset()

    def config_changed(self, device_type: str) -> None:
        """A device's configuration changed: its tiles follow it, and the
        tiles shown change if it decides what can be shown (the Shimmer's
        ear clip)."""
        wanted = [tile.id for tile, _, _ in placed_tiles(self.layout_,
                                                         self.devices)]
        if wanted != list(self.tiles):
            self.show_layout(self.current_layout(), self.devices)
            return
        for visual in self.visuals_of(device_type):
            visual.apply_config()

    def refresh(self) -> None:
        """Draw every tile's latest data. A tile that fails does not stop
        the others; its failure is logged once."""
        for tile_id, visual in self.tiles.items():
            try:
                visual.refresh()
            except Exception:  # noqa: BLE001 - a frame is not worth a crash
                if tile_id not in self._failing:
                    self._failing.add(tile_id)
                    log.exception("Dashboard tile %s failed to draw", tile_id)

    def tile(self, tile_id: str) -> Optional[Visual]:
        return self.tiles.get(tile_id)
