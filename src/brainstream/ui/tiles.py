"""The visualizations the dashboard can show: for each device type, the
visuals of :mod:`.visuals` it offers, by the id the dashboard's layout
names them with (``<device type>.<visualization>``)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from ..dashboard import FULL_WIDTH, Layout, default_layout
from ..devices.base import Device
from . import visuals as v


@dataclass(frozen=True)
class TileSpec:
    """One visualization a device type offers the dashboard."""

    #: ``<device type>.<visualization>``, as the layout names it.
    id: str
    #: The visual's own title (the dashboard adds the device's name).
    title: str
    make: Callable[[Device], v.Visual]
    #: Columns it takes in the default layout; FULL_WIDTH takes them all.
    col_span: int = 1
    #: Whether the device's configuration lets it show anything.
    available: Callable[[Device], bool] = lambda device: True

    @property
    def device_type(self) -> str:
        return self.id.split(".", 1)[0]


#: Every visualization, in the order the default layout places them:
#: device by device as the device column lists them.
SPECS: tuple[TileSpec, ...] = (
    TileSpec("unicorn.scope", "Data Viewer", v.UnicornScope, FULL_WIDTH),
    TileSpec("unicorn.spectrum", "Power Spectrum", v.UnicornSpectrum),
    TileSpec("hiamp.scope", "Data Viewer", v.HIampScope, FULL_WIDTH),
    TileSpec("gp3.eyes", "Eyes", v.GP3Eyes),
    TileSpec("gp3.gaze", "Gaze on screen", v.GP3Gaze),
    TileSpec("gp3.pupils", "Pupils", v.GP3Pupils),
    TileSpec("gp3.calibration", "Calibration", v.GP3Calibration),
    TileSpec("polar.heart", "Heart", v.PolarHeart),
    TileSpec("polar.ecg", "ECG", v.PolarEcg),
    TileSpec("polar.trend", "Heart rate, beat by beat", v.PolarTrend),
    TileSpec("shimmer.value", "GSR", v.ShimmerValue),
    TileSpec("shimmer.gsr", "Skin conductance", v.ShimmerGsr),
    TileSpec("shimmer.ppg", "Pulse (ear clip)", v.ShimmerPpg,
             available=lambda device: bool(device.config.ppg)),
    TileSpec("lsl.events", "Events", v.LslEvents),
    TileSpec("webcam.video", "Video", v.VideoView),
    TileSpec("obs.video", "Video", v.VideoView),
)
TILES: dict[str, TileSpec] = {spec.id: spec for spec in SPECS}


def tiles_for(devices: dict[str, Device]) -> list[TileSpec]:
    """The visualizations the project's devices can show now, in the
    device column's order."""
    return [spec for spec in SPECS
            if spec.device_type in devices
            and spec.available(devices[spec.device_type])]


def title(spec: TileSpec, device: Device) -> str:
    """The tile's title on the dashboard: the device's name and the
    visual's own."""
    return f"{device.NAME} · {spec.title}"


def make_tile(spec: TileSpec, device: Device,
              options: dict | None = None) -> v.Visual:
    """A new visual for a tile, titled for the dashboard, with the view
    settings the layout kept for it."""
    visual = spec.make(device)
    visual.setTitle(title(spec, device))
    if options:
        visual.set_options(options)
    return visual


def specs_of(device_types) -> list[TileSpec]:
    """Every visualization of these device types, whatever their
    configuration lets them show now."""
    types = set(device_types)
    return [spec for spec in SPECS if spec.device_type in types]


def layout_for(stored: dict, devices: dict[str, Device]) -> Layout:
    """The layout to show: the project's own (``stored``), or, when it has
    not chosen one, every visualization of its devices. Those a device's
    configuration hides now (the Shimmer's pulse, without its ear clip)
    keep their place, and show when it lets them."""
    if stored:
        return Layout.from_dict(stored)
    return default_layout((spec.id, spec.col_span)
                          for spec in specs_of(devices))


def add_device(layout: Layout, device_type: str) -> Layout:
    """Give a device just added to the project its visualizations, on
    rows of their own below the others' (those it has already keep their
    place)."""
    start = layout.rows
    for spec in specs_of([device_type]):
        if layout.tile(spec.id) is None:
            layout.place(spec.id, col_span=spec.col_span, from_row=start)
    return layout


def shown_tiles(layout: Layout, devices: dict[str, Device]
                ) -> Iterable[tuple]:
    """The layout's tiles that can be shown now, with their spec and
    device: tiles of unknown visualizations, of devices not in the
    project, or that the device's configuration rules out, are left out
    (and kept in the layout, for when they can be shown again)."""
    for tile in layout.tiles:
        spec = TILES.get(tile.id)
        device = devices.get(tile.device)
        if spec is None or device is None or not spec.available(device):
            continue
        yield tile, spec, device
