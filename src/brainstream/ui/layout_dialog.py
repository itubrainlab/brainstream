"""Choosing the dashboard's layout: how many columns its grid has, which
visualizations it shows, and where each goes and how far it spans."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox,
                               QFormLayout, QGridLayout, QLabel, QPushButton,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ..dashboard import MAX_COLUMNS, Layout, Tile
from ..devices.base import Device
from . import theme
from .forms import hint
from .tiles import TileSpec, layout_for, specs_of, title

#: How far down, and how many rows tall, a tile can be placed.
MAX_ROW = 99
MAX_ROW_SPAN = 12


@dataclass
class _Row:
    """One visualization's line of the dialog."""

    spec: TileSpec
    show: QCheckBox
    name: QLabel
    row: QSpinBox
    col: QSpinBox
    row_span: QSpinBox
    col_span: QSpinBox

    def place(self) -> tuple[int, int, int, int]:
        """Row, column and spans, counted from 0 as the layout does."""
        return (self.row.value() - 1, self.col.value() - 1,
                self.row_span.value(), self.col_span.value())

    def set_place(self, tile: Tile) -> None:
        for box, value in ((self.row, tile.row + 1),
                           (self.col, tile.col + 1),
                           (self.row_span, tile.row_span),
                           (self.col_span, tile.col_span)):
            box.blockSignals(True)
            box.setValue(value)
            box.blockSignals(False)

    def set_enabled(self, on: bool) -> None:
        for box in (self.row, self.col, self.row_span, self.col_span):
            box.setEnabled(on)


def _spin(low: int, high: int, tip: str) -> QSpinBox:
    box = QSpinBox()
    box.setRange(low, high)
    box.setToolTip(tip)
    box.setFixedWidth(64)
    return box


class LayoutDialog(QDialog):
    """The dashboard's layout for the project's devices, to change.

    Rows and columns are counted from 1 here. A visualization shown is
    put in the first free place; it can then be moved and made to span
    more rows or columns. The layout cannot be kept while tiles overlap
    or reach past the last column.
    """

    def __init__(self, layout: Layout, devices: dict[str, Device],
                 parent=None):
        super().__init__(parent)
        self.devices = devices
        #: Each visualization's view settings, kept as they were.
        self._options = {t.id: dict(t.options) for t in layout.tiles}
        self.setWindowTitle("Dashboard layout")
        self.setMinimumWidth(720)
        column = QVBoxLayout(self)
        column.addWidget(hint(
            "Choose the visualizations the dashboard shows, and where: the "
            "row and column of each one's top left corner, and how many "
            "rows and columns it spans (an EEG viewer, say, across the "
            "whole width)."))

        form = QFormLayout()
        self.columns = _spin(1, MAX_COLUMNS, "Columns of the dashboard's "
                             "grid, sharing its width")
        self.columns.setValue(layout.columns)
        self.columns.valueChanged.connect(self._columns_changed)
        form.addRow("Columns", self.columns)
        column.addLayout(form)

        grid_box = QWidget()
        grid = QGridLayout(grid_box)
        for c, text in enumerate(("Show", "Visualization", "Row", "Column",
                                  "Rows", "Columns")):
            label = QLabel(f"<b>{text}</b>")
            grid.addWidget(label, 0, c)
        self.rows: dict[str, _Row] = {}
        for r, spec in enumerate(specs_of(devices), start=1):
            device = devices[spec.device_type]
            show = QCheckBox()
            name = QLabel(title(spec, device))
            name.setWordWrap(True)
            if not spec.available(device):
                name.setText(f"{title(spec, device)} <span style='color:"
                             f"{theme.MUTED}'>(hidden by its settings "
                             f"now)</span>")
            line = _Row(spec, show, name,
                        _spin(1, MAX_ROW, "Row of its top edge"),
                        _spin(1, MAX_COLUMNS, "Column of its left edge"),
                        _spin(1, MAX_ROW_SPAN, "Rows it spans"),
                        _spin(1, MAX_COLUMNS, "Columns it spans"))
            for c, widget in enumerate((show, name, line.row, line.col,
                                        line.row_span, line.col_span)):
                grid.addWidget(widget, r, c)
            self.rows[spec.id] = line
            show.toggled.connect(lambda on, i=spec.id: self._shown(i, on))
            for box in (line.row, line.col, line.row_span, line.col_span):
                box.valueChanged.connect(lambda _: self._check())
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(len(self.rows) + 1, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(grid_box)
        column.addWidget(scroll, 1)
        if not self.rows:
            column.addWidget(hint("The project has no devices: add some "
                                  "first."))

        self.problems = hint("")
        self.problems.setStyleSheet(f"color: {theme.WARNING}")
        column.addWidget(self.problems)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        self.default = QPushButton("Default layout")
        self.default.setToolTip("Every visualization, each device's on rows "
                                "of their own")
        self.default.clicked.connect(self._default)
        buttons.addButton(self.default,
                          QDialogButtonBox.ButtonRole.ResetRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        column.addWidget(buttons)
        self._fill(layout)

    # -- filling and reading --------------------------------------------------

    def _fill(self, layout: Layout) -> None:
        for tile_id, line in self.rows.items():
            tile = layout.tile(tile_id)
            line.show.blockSignals(True)
            line.show.setChecked(tile is not None)
            line.show.blockSignals(False)
            line.set_place(tile or Tile(tile_id))
            line.set_enabled(tile is not None)
        self._check()

    def chosen_layout(self) -> Layout:
        """The layout as chosen: the visualizations shown, in the order
        the dialog lists them, with the view settings they had."""
        layout = Layout(columns=self.columns.value())
        for tile_id, line in self.rows.items():
            if line.show.isChecked():
                row, col, row_span, col_span = line.place()
                layout.tiles.append(Tile(
                    tile_id, row, col, row_span, col_span,
                    dict(self._options.get(tile_id, {}))))
        return layout

    # -- editing --------------------------------------------------------------

    def _shown(self, tile_id: str, on: bool) -> None:
        line = self.rows[tile_id]
        line.set_enabled(on)
        if on:
            # In the first place it fits, as wide as it starts.
            others = self.chosen_layout()
            others.remove(tile_id)
            tile = others.place(tile_id, col_span=line.spec.col_span)
            line.set_place(tile)
        self._check()

    def _columns_changed(self, _value: int) -> None:
        self._check()

    def _default(self) -> None:
        default = layout_for({}, self.devices)
        self.columns.blockSignals(True)
        self.columns.setValue(default.columns)
        self.columns.blockSignals(False)
        self._fill(default)

    def _check(self) -> None:
        """Say what is wrong with the layout, and keep it from being
        kept until it is right."""
        found = self.chosen_layout().problems()
        names = {tile_id: line.spec for tile_id, line in self.rows.items()}
        text = []
        for problem in found:
            for tile_id in names:
                if tile_id in problem:
                    device = self.devices[names[tile_id].device_type]
                    problem = problem.replace(
                        tile_id, title(names[tile_id], device))
            text.append(problem)
        self.problems.setText("\n".join(text))
        self.problems.setVisible(bool(text))
        self.ok.setEnabled(not text)
