from __future__ import annotations

import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.gui.gui_types import ViewerOptions
from cadmetrics.gui.jobs import CalculationRequest
from cadmetrics.gui.viewer import (
    EMPTY_STATE_TEXT,
    OVERLAY_MARGIN,
    ModelViewer,
)
from cadmetrics.gui.viewer_geometry import (
    axis_label_count,
    axis_label_decimals,
    overlay_reserved_fraction,
    scale_with_labels,
)
from cadmetrics.types import MeasurementRow, ModelData


class _TextProperty:
    def __init__(self) -> None:
        self.calls: dict[str, tuple] = {}

    def __getattr__(self, name):
        return lambda *args: self.calls.__setitem__(name, args)


class _Actor:
    def __init__(self) -> None:
        self.prop = _TextProperty()
        self.visible = True
        self.x_label_format = "%.1f"
        self.y_label_format = "%.1f"
        self.z_label_format = "%.1f"
        self.bounds: tuple[float, ...] = ()

    def GetProperty(self):
        return self.prop

    def SetVisibility(self, visible) -> None:
        self.visible = bool(visible)


REFIT_GRID_BOUNDS = (-9.0, 9.0, -9.0, 9.0, -9.0, 9.0)


class _Camera:
    def __init__(self) -> None:
        self.parallel_scale = 1.0
        self.distance = 1.0
        self.view_angle = 90.0
        self.window_center = (0.0, 0.0)

    def SetWindowCenter(self, x, y) -> None:
        self.window_center = (x, y)


class _Plotter(QtWidgets.QWidget):
    """Record what the viewer asks VTK to draw without opening a render window."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # An unshown widget is 30 px high, too short for the overlay.
        self.resize(900, 560)
        self.actors: dict[_Actor, tuple[str, object, dict]] = {}
        self.lights: list = []
        self.camera = _Camera()
        self.camera_position = None
        # Like PyVista, actor changes request a render unless render=False is passed.
        self.render_requests = 0

    def __getattr__(self, name):
        if name in {
            "set_background",
            "add_axes",
            "reset_camera_clipping_range",
            "enable_parallel_projection",
            "remove_bounds_axes",
        }:
            return lambda *args, **kwargs: None
        raise AttributeError(name)

    def render(self) -> None:
        self.render_requests += 1

    def reset_camera(self) -> None:
        # Like VTK, which shows everything also in a view that is taller than wide.
        self.camera.parallel_scale = max(1.0, self.height() / self.width())

    def remove_all_lights(self) -> None:
        self.lights.clear()

    def add_light(self, light) -> None:
        self.lights.append(light)

    def clear(self) -> None:
        self.actors.clear()

    def _add(self, kind, data, kwargs):
        actor = _Actor()
        # PyVista refits the grid to every actor whenever actors change.
        for grid in self.active("grid"):
            grid.bounds = REFIT_GRID_BOUNDS
        self.actors[actor] = (kind, data, kwargs)
        if kwargs.get("render", True):
            self.render()
        return actor

    def show_grid(self, **kwargs):
        for grid in self.active("grid"):
            del self.actors[grid]
        return self._add("grid", None, {**kwargs, "render": False})

    def add_mesh(self, mesh, **kwargs):
        return self._add("mesh", mesh, kwargs)

    def add_arrows(self, start, vector, **kwargs):
        return self._add("arrow", (start, vector), kwargs)

    def add_text(self, text, **kwargs):
        return self._add("text", text, kwargs)

    def add_actor(self, actor, *, render, **kwargs) -> None:
        self.actors[actor] = ("overlay", None, kwargs)
        if render:
            self.render()

    def remove_actor(self, actor, render=True) -> None:
        self.actors.pop(actor, None)
        if render:
            self.render()

    def active(self, kind):
        return {actor: entry for actor, entry in self.actors.items() if entry[0] == kind}


@pytest.fixture
def viewer(qtbot):
    plotters: list[_Plotter] = []

    def factory(parent):
        plotter = _Plotter(parent)
        plotters.append(plotter)
        return plotter

    widget = ModelViewer(plotter_factory=factory)
    widget.resize(900, 600)
    qtbot.addWidget(widget)
    return widget, plotters[0]


def test_invalid_request_without_result_shows_no_projection_arrow(viewer) -> None:
    widget, plotter = viewer
    widget.set_model(_model())
    widget.set_request(None)
    assert not plotter.active("arrow")

    widget.set_result(_row(), None)
    assert len(plotter.active("arrow")) == 1

    widget.set_result(None, None)
    assert not plotter.active("arrow")

    widget.set_request(CalculationRequest(file=Path("model.stl"), alpha_start=0.0))
    assert len(plotter.active("arrow")) == 1


def test_empty_state_hint_is_shown_until_a_model_loads(viewer) -> None:
    widget, plotter = viewer
    texts = [entry[1] for entry in plotter.active("text").values()]
    assert texts == [EMPTY_STATE_TEXT]

    widget.resize(700, 500)
    assert [entry[1] for entry in plotter.active("text").values()] == [EMPTY_STATE_TEXT]

    widget.set_model(_model())
    texts = [entry[1] for entry in plotter.active("text").values()]
    assert EMPTY_STATE_TEXT not in texts
    assert widget._empty_state_actor is None


def test_overlay_reserves_space_and_shifts_scene_away_from_panel(viewer) -> None:
    widget, plotter = viewer
    widget.display_options.show_overlay.setChecked(True)
    widget.set_model(_model())
    reserve = widget._overlay_reserve
    assert 0.0 < reserve <= 0.45
    assert plotter.camera.window_center == pytest.approx((-reserve, 0.0))

    scale = plotter.camera.parallel_scale
    widget.set_options(ViewerOptions(show_overlay=False))
    assert widget._overlay_reserve == 0.0
    assert plotter.camera.window_center == (0.0, 0.0)
    # Releasing the reserved column enlarges the model by the same proportion.
    assert plotter.camera.parallel_scale == pytest.approx(scale * (1.0 - reserve))


def test_resizing_refits_the_view_until_the_user_zooms_or_pans(viewer) -> None:
    widget, plotter = viewer
    camera = plotter.camera
    camera.focal_point = (0.5, 0.5, 0.5)
    camera.GetDirectionOfProjection = lambda: (1.0, 0.0, 0.0)
    camera.GetViewUp = lambda: (0.0, 0.0, 1.0)
    widget.set_model(_model())

    def scale_after_resize(width: int, height: int) -> float:
        plotter.resize(width, height)
        widget.resizeEvent(QtGui.QResizeEvent(QtCore.QSize(), QtCore.QSize()))
        return camera.parallel_scale

    large = scale_after_resize(1600, 1200)
    # The labels keep their size, so a small view needs more room for them.
    small = scale_after_resize(400, 200)
    assert small > large
    assert scale_after_resize(200, 400) > large
    assert scale_after_resize(1600, 1200) == pytest.approx(large)

    camera.parallel_scale = 0.3 * large
    assert scale_after_resize(400, 200) == pytest.approx(0.3 * large)
    widget.fit_view()
    plotter.camera_position = ((9.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    widget.fit_view()
    fitted = camera.parallel_scale
    camera.focal_point = (0.5, 0.9, 0.5)
    assert scale_after_resize(1600, 1200) == pytest.approx(fitted)


def test_component_preview_refits_a_fitted_view_when_it_shows_other_parts(
    viewer, monkeypatch
) -> None:
    widget, plotter = viewer
    camera = plotter.camera
    camera.focal_point = (0.5, 0.5, 0.5)
    camera.GetDirectionOfProjection = lambda: (1.0, 0.0, 0.0)
    camera.GetViewUp = lambda: (0.0, 0.0, 1.0)
    fits = []
    # VTK includes the grid when it fits the view, so the grid must be up to date by then.
    monkeypatch.setattr(widget, "fit_view", lambda: fits.append(tuple(widget._grid_actor.bounds)))

    # Only component 1 is loaded; the preview also shows component 2 beside it.
    widget.set_model(_component_model((1,)))
    widget.set_component_selection(((1, 2), "filter"))
    assert fits == [(0.0, 3.0, 0.0, 1.0, 0.0, 1.0)]
    widget.set_component_selection(((2,), "filter"))
    assert len(fits) == 1
    widget.set_component_selection(((1,), "filter"))
    assert fits[1:] == [(0.0, 1.0, 0.0, 1.0, 0.0, 1.0)]

    camera.parallel_scale *= 0.5  # The user zoomed in.
    widget.set_component_selection(((1, 2), "filter"))
    assert len(fits) == 2


def test_scale_with_labels_fits_the_points_and_their_labels() -> None:
    points = np.array([[-1.0, -2.0], [3.0, 1.0]])
    margins = (80.0, 50.0, 70.0)
    # Without labels, the largest extent fills half the view.
    assert scale_with_labels(points, (400.0, 200.0), 0.0, margins) == pytest.approx(2.0)
    assert scale_with_labels(points, (200.0, 200.0), 0.0, margins) == pytest.approx(3.0)
    for size in ((400.0, 200.0), (200.0, 400.0), (900.0, 300.0)):
        scale = scale_with_labels(points, size, 1.5, margins)
        pixels, label_size = size[1] / (2.0 * scale), 1.5 / scale
        room = [
            size[0] / 2.0 - 3.0 * pixels - 80.0 * label_size,
            size[0] / 2.0 - 1.0 * pixels - 80.0 * label_size,
            size[1] / 2.0 - 1.0 * pixels - 50.0 * label_size,
            size[1] / 2.0 - 2.0 * pixels - 70.0 * label_size,
        ]
        assert min(room) == pytest.approx(0.0)


def test_lights_follow_camera_and_markers_stay_bright(viewer) -> None:
    widget, plotter = viewer
    widget.set_model(_model())
    assert plotter.lights
    assert all(light.light_type in {1, 2} for light in plotter.lights)  # headlight, camera
    widget.set_result(_row(), CalculationRequest(file=Path("model.stl")), align_camera=True)

    centroid = [
        kwargs
        for _, mesh, kwargs in plotter.active("mesh").values()
        if np.allclose(mesh.center, (0.25, 0.2, 0.75))
    ]
    assert len(centroid) == 1


def test_text_sizes_track_device_pixel_ratio(viewer, monkeypatch) -> None:
    widget, plotter = viewer
    monkeypatch.setattr(widget, "_device_pixel_ratio", lambda: 2.0)

    class _RenderWindow:
        def __init__(self, dpi) -> None:
            self.dpi = dpi

        def GetDPI(self):
            return self.dpi

    # VTK already scales text actors by the render-window DPI.
    plotter.ren_win = _RenderWindow(144)
    assert widget._text_font_size(12) == 12
    plotter.ren_win = _RenderWindow(72)
    assert widget._text_font_size(12) == 24

    widget.set_model(_model())
    ((_, _, grid_kwargs),) = plotter.active("grid").values()
    assert grid_kwargs["font_size"] == 24


def test_axis_label_count_follows_the_room_on_screen() -> None:
    even = (26.0, 26.0, 26.0)
    assert axis_label_count(100.0, 1.0, even) == 3
    assert axis_label_count(40.0, 1.0, even) == 2
    assert axis_label_count(20.0, 1.0, even) == 0
    # The middle label needs room beside the wider end, as in 0.0, 2500.0, 5000.0.
    assert axis_label_count(90.0, 1.0, (20.0, 50.0, 50.0)) == 2
    assert axis_label_count(100.0, 1.0, (20.0, 50.0, 50.0)) == 3
    # Labels of an axis that points nearly at the viewer are too flat to read.
    assert axis_label_count(100.0, 0.2, even) == 0


def test_axis_label_decimals_tell_the_middle_from_the_ends() -> None:
    assert [axis_label_decimals(length) for length in (5000.0, 30.0, 1.0, 0.2)] == [1, 1, 1, 1]
    assert [axis_label_decimals(length) for length in (0.1, 0.01, 0.0001)] == [2, 3, 5]
    assert axis_label_decimals(0.0) == 1


def test_section_area_leads_the_overlay_and_a_tiny_view_has_none(viewer) -> None:
    from cadmetrics.gui.gui_types import SectionDisplay

    widget, plotter = viewer
    widget.set_model(_model())
    widget.set_section_mode(True)
    widget.set_options(ViewerOptions(show_overlay=True))
    widget.set_section(
        SectionDisplay(loops=(), direction=(1.0, 0.0, 0.0), x0=0.5, place="x 0.5 m", area="0.25 m²")
    )
    content = widget._overlay_content()
    assert (content.caption, content.headline) == ("Section area  ·  x 0.5 m", "0.25 m²")
    assert len(plotter.active("overlay")) == 1
    assert widget._overlay_reserve > 0.0

    plotter.resize(900, 2 * OVERLAY_MARGIN + 5)
    widget._update_overlay()
    assert not plotter.active("overlay")
    assert widget._overlay_reserve == 0.0


def test_grid_labels_follow_the_camera(viewer) -> None:
    widget, plotter = viewer
    widget.set_model(_model())

    def labels(axis: str) -> int:
        """Return how many labels the axis shows; without labels it has no title either."""
        ((_kind, _data, options),) = plotter.active("grid").values()
        assert options[f"show_{axis}labels"] == bool(options[f"{axis}title"].strip())
        return options[f"n_{axis}labels"] if options[f"show_{axis}labels"] else 0

    def set_bounds(*bounds: float) -> None:
        widget._mesh_polydata = SimpleNamespace(bounds=bounds)
        widget._sync_grid_bounds()

    def look(direction, unit_pixels: float) -> None:
        plotter.camera.GetDirectionOfProjection = lambda: direction
        # A camera whose labels are drawn at their nominal size.
        plotter.camera.parallel_scale = plotter.height() / (2.0 * unit_pixels)
        plotter.camera.distance = plotter.camera.parallel_scale
        widget._sync_grid_labels()

    set_bounds(-1.5, 1.5, -0.5, 0.5, -0.5, 0.5)
    look((-1.0, 0.0, 0.0), 200.0)
    assert [labels(axis) for axis in "xyz"] == [0, 3, 3]
    grid = widget._grid_actor
    look((-1.0, 0.0, 0.0), 40.0)
    assert [labels(axis) for axis in "xyz"] == [0, 2, 2]
    # VTK does not redraw a changed grid reliably, so the labels need a new one.
    assert widget._grid_actor is not grid
    grid = widget._grid_actor
    # Zooming scales the labels with the model, so it does not make room for more.
    plotter.camera.parallel_scale /= 5.0
    widget._sync_grid_labels()
    assert widget._grid_actor is grid
    look((0.0, -1.0, 0.0), 15.0)
    assert [labels(axis) for axis in "xyz"] == [2, 0, 0]
    # 2500.0 is as wide as 5000.0, so the short 0.0 leaves no extra room for it.
    set_bounds(0.0, 5000.0, 0.0, 5000.0, 0.0, 5000.0)
    look((0.0, -1.0, 0.0), 105.0 / 5000.0)
    assert labels("x") == 2
    look((0.0, -1.0, 0.0), 130.0 / 5000.0)
    assert labels("x") == 3
    # The decimals follow the size of the model.
    set_bounds(0.0, 0.01, 0.0, 0.1, 0.0, 1.0)
    look((0.0, -1.0, 0.0), 130.0)
    grid = widget._grid_actor
    assert (grid.x_label_format, grid.y_label_format, grid.z_label_format) == (
        "%.3f",
        "%.2f",
        "%.1f",
    )
    plotter.camera.parallel_scale = 0.0
    widget._sync_grid_labels()


_DRAW_GRID_LABELS = """
from types import SimpleNamespace

import pyvista as pv

pv.Plotter(off_screen=True).screenshot(return_img=True)
print("can draw", flush=True)

from cadmetrics.gui.viewer import ModelViewer


class Viewer:
    _component_preview_shown = False
    _grid_layout = None
    _options = SimpleNamespace(show_grid=True)
    _add_grid = ModelViewer._add_grid
    _update_grid = ModelViewer._update_grid
    _shown_bounds = ModelViewer._shown_bounds
    _sync_grid_bounds = ModelViewer._sync_grid_bounds
    _sync_grid_labels = ModelViewer._sync_grid_labels

    def _device_pixel_ratio(self):
        return 1.0

    def _view_size(self):
        return tuple(self._plotter.window_size)


# Draw one plotter at each window height and view in turn; yield each image and the X labels.
def draw(mesh, *steps):
    viewer = Viewer()
    viewer._mesh_polydata = mesh
    viewer._plotter = plotter = pv.Plotter(off_screen=True, window_size=(500, 500))
    # Smooth edges make each drawing take about a second in a software renderer.
    plotter.render_window.SetMultiSamples(0)
    # Transparent, so that it does not hide a missing grid line.
    plotter.add_mesh(mesh, opacity=0.0)
    viewer._add_grid([3, 3, 3])
    plotter.enable_parallel_projection()
    plotter.renderer.AddObserver("StartEvent", lambda *_args: viewer._sync_grid_labels())
    if not steps:
        yield viewer
    for height, view in steps:
        # The size sets the camera, so it is the same for every plotter.
        plotter.window_size = (500, 500)
        getattr(plotter, view)()
        # Keep the axis titles inside the image.
        plotter.camera.zoom(0.6)
        plotter.window_size = (500, height)
        # The viewer sets the bounds again whenever it is resized.
        viewer._sync_grid_bounds()
        yield plotter.screenshot(return_img=True), viewer._grid_actor.x_labels


# The shortest order of the four steps that has every run of three.
order, runs = [0, 0], set()
while len(runs) < 4**3:
    order.append(next(i for i in (3, 2, 1, 0) if (*order[-2:], i) not in runs))
    runs.add(tuple(order[-3:]))

# VTK changes the decimals of the small box while drawing it. A model far from the origin is no use
# here: on GitHub's macOS runners, a few of its edge pixels differ in a used plotter.
for mesh, tall, short, labels in (
    (pv.Box((-512.0, 512.0) * 3), 500, 125, ["-512.0", "0.0", "512.0"]),
    (pv.Box((0.0, 0.01, 0.0, 0.05, 0.0, 0.01)), 900, 450, ["0.000", "0.005", "0.010"]),
):
    # 40 is too short for any label.
    steps = [(tall, "view_xy"), (short, "view_xy"), (40, "view_xy"), (tall, "view_isometric")]
    fresh = {step: next(draw(mesh, step)) for step in steps}
    assert fresh[steps[0]][1] == labels, fresh[steps[0]][1]
    assert fresh[steps[1]][1] == labels[::2], fresh[steps[1]][1]
    sequence = [steps[index] for index in order]
    for index, (image, _) in enumerate(draw(mesh, *sequence)):
        assert (image == fresh[sequence[index]][0]).all(), sequence[: index + 1][-4:]

# PyVista draws a frame while it removes a grid, which must not bring the grid back.
viewer = next(draw(pv.Cube()))
viewer._plotter.view_xy()
viewer._plotter.screenshot(return_img=True)
for shown in (False, True, False, True):
    viewer._options = SimpleNamespace(show_grid=shown)
    viewer._update_grid()
    viewer._plotter.screenshot(return_img=True)
    props = viewer._plotter.renderer.GetViewProps()
    grids = [prop for prop in props if prop.IsA("vtkCubeAxesActor")]
    assert len(grids) == shown, (shown, len(grids))
print("done", flush=True)
"""


def _draw_in_own_process(script: str) -> None:
    """Run a drawing script, because VTK can crash where nothing can be drawn."""
    pytest.importorskip("pyvista")
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=120
    )
    if "can draw" not in result.stdout:
        pytest.skip("VTK cannot draw off screen here")
    assert "done" in result.stdout, result.stderr


def test_grid_does_not_depend_on_what_was_drawn_before() -> None:
    _draw_in_own_process(_DRAW_GRID_LABELS)


_DRAW_LABELS_AT_THE_EDGE = """
from types import SimpleNamespace

import numpy as np
import pyvista as pv

pv.Plotter(off_screen=True).screenshot(return_img=True)
print("can draw", flush=True)

from cadmetrics.gui.viewer import ModelViewer
from cadmetrics.gui.viewer_geometry import box_corners, camera_geometry


class Viewer(SimpleNamespace):
    def __getattr__(self, name):
        return getattr(ModelViewer, name).__get__(self)

    def _device_pixel_ratio(self):
        return 1.0

    def _view_size(self):
        return tuple(self._plotter.window_size)


box = pv.Box((0.0, 1.0, 0.0, 2.0, 0.0, 3.0))
plotter = pv.Plotter(off_screen=True, window_size=(600, 300))
plotter.render_window.SetMultiSamples(0)
plotter.set_background("white")
plotter.add_mesh(box, color="#eeeeee", lighting=False)
viewer = Viewer(
    _plotter=plotter,
    _mesh_polydata=box,
    _model=SimpleNamespace(vertices=np.asarray(box.points), vertex_count=box.n_points),
    _front_renderer=None,
    _component_preview_shown=False,
    _grid_layout=None,
    _overlay_reserve=0.0,
    _options=SimpleNamespace(show_grid=True),
)
viewer._add_grid([3, 3, 3])
plotter.renderer.AddObserver("StartEvent", lambda *_args: viewer._sync_grid_labels())


def check(direction):
    viewer._set_camera(*camera_geometry(box.points, np.array(direction)))
    plotter.render()
    # Only the grid and its labels are dark.
    drawn = (plotter.screenshot(return_img=True) < 200).any(axis=2)
    columns, rows = np.nonzero(drawn.any(axis=0))[0], np.nonzero(drawn.any(axis=1))[0]
    ends = np.array((columns[0], 599 - columns[-1], rows[0], 299 - rows[-1]))
    assert ends.min() > 0, (direction, ends)
    # The labels are there: something sticks out of the box that the grid lines stay in.
    camera = plotter.camera
    up = np.array(camera.GetViewUp())
    right = np.cross(camera.GetDirectionOfProjection(), up)
    corners = box_corners(viewer._shown_bounds()) - np.array(camera.focal_point)
    x, y = corners @ right, corners @ up
    box_ends = np.array((x.min(), -x.max(), -y.max(), y.min())) * 150 / camera.parallel_scale
    assert (box_ends + (300, 300, 150, 150) - ends).max() > 15, (direction, ends)


for direction in ((-1.0, -1.0, 1.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)):
    check(direction)

# A preview can show components outside the loaded model.
viewer._component_preview_shown = True
part = pv.Box((0.0, 1.0, 0.0, 1.0, -12.0, 0.0))
viewer._component_preview_bounds = [part.bounds]
actor = plotter.add_mesh(part, color="#eeeeee", lighting=False)
check((-1.0, 0.0, 0.0))
viewer._component_preview_shown = False
plotter.remove_actor(actor)

# Resizing gives the same view as fitting at the new size.
check((-1.0, 0.0, 0.0))
fresh = plotter.camera.parallel_scale, plotter.camera.distance
plotter.window_size = (200, 600)
viewer.fit_view()
assert viewer._view_is_fitted()
plotter.window_size = (600, 300)
viewer.fit_view()
assert np.allclose((plotter.camera.parallel_scale, plotter.camera.distance), fresh)
print("done", flush=True)
"""


def test_grid_labels_are_not_cut_off_in_a_small_view() -> None:
    _draw_in_own_process(_DRAW_LABELS_AT_THE_EDGE)


def test_frames_drawn_while_clearing_do_not_make_a_grid(viewer, monkeypatch) -> None:
    widget, plotter = viewer
    plotter.camera.GetDirectionOfProjection = lambda: (0.0, 0.0, -1.0)
    widget.set_model(_model())
    widget._sync_grid_labels()
    made = []

    def clear() -> None:
        widget._sync_grid_labels()
        made.append(widget._grid_actor)
        plotter.actors.clear()

    monkeypatch.setattr(plotter, "clear", clear)
    widget.set_model(_model())
    assert made == [None]
    assert len(plotter.active("grid")) == 1


def test_overlay_reserved_fraction_is_bounded() -> None:
    assert overlay_reserved_fraction(0.0, 800.0, limit=0.4) == 0.0
    assert overlay_reserved_fraction(200.0, 800.0, limit=0.4) == pytest.approx(0.25)
    assert overlay_reserved_fraction(700.0, 800.0, limit=0.4) == pytest.approx(0.4)
    assert overlay_reserved_fraction(100.0, 0.0, limit=0.4) == 0.0


def _model() -> ModelData:
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
            [1.0, 0.0, 1.0],
            [1.0, 1.0, 1.0],
            [0.0, 1.0, 1.0],
        ],
        dtype=float,
    )
    faces = np.array(
        [
            [0, 1, 2],
            [0, 2, 3],
            [4, 6, 5],
            [4, 7, 6],
            [0, 4, 5],
            [0, 5, 1],
            [1, 5, 6],
            [1, 6, 2],
            [2, 6, 7],
            [2, 7, 3],
            [3, 7, 4],
            [3, 4, 0],
        ],
        dtype=np.int64,
    )
    return ModelData(
        path=Path("model.stl"),
        source_format="stl",
        vertices=vertices,
        faces=faces,
        input_unit="m",
        output_unit="m",
        volume=1.0,
        surface_area=6.0,
        base_area=1.0,
        is_watertight=True,
    )


def _row() -> MeasurementRow:
    return MeasurementRow(
        file="model.stl",
        input_unit="m",
        output_unit="m",
        roll_deg=0.0,
        alpha_deg=12.0,
        beta_deg=3.0,
        direction_x=1.0,
        direction_y=0.0,
        direction_z=0.0,
        centroid_x=0.25,
        centroid_y=0.2,
        centroid_z=0.75,
        volume=1.0,
        surface_area=6.0,
        projected_area=0.8,
        is_watertight=True,
    )


def test_overlay_is_anchored_to_render_area_below_toolbar(viewer) -> None:
    widget, plotter = viewer
    widget.display_options.show_overlay.setChecked(True)
    widget.show()
    widget.set_model(_model())
    assert plotter.height() < widget.height()  # The view toolbar sits above the render area.

    (actor,) = plotter.active("overlay")
    ratio = widget._device_pixel_ratio()
    left, _, _, top, _, _ = actor.GetMapper().GetInput().GetBounds()
    # The panel sits on whole pixels.
    assert left == pytest.approx(OVERLAY_MARGIN * ratio, abs=0.5)
    assert top == pytest.approx((plotter.height() - OVERLAY_MARGIN) * ratio, abs=0.5)


def _component_model(selected: tuple[int, ...], mode: str = "filter") -> ModelData:
    base = _model()
    cube = (base.vertices, base.faces)
    shifted = (base.vertices + np.array([2.0, 0.0, 0.0]), base.faces)
    return replace(
        base,
        component_names=("A", "B"),
        selected_components=selected,
        step_component_mode=mode,
        component_meshes=(cube, shifted),
    )


def _meshes(plotter, widget=None) -> list[tuple[object, dict]]:
    """Model surfaces only: feature edges are drawn as a separate line mesh."""
    edges = None if widget is None else widget._feature_edges_actor
    return [
        (actor, entry[2]) for actor, entry in plotter.active("mesh").items() if actor is not edges
    ]


def test_unapplied_component_changes_preview_per_component(viewer) -> None:
    widget, plotter = viewer
    model = _component_model((1, 2))
    widget.set_model(model)
    widget.set_component_selection(((1, 2), "filter"))
    union = widget._mesh_actor
    assert widget.component_preview_active is False
    assert union.visible is True
    assert len(_meshes(plotter, widget)) == 1

    widget.set_component_selection(((1,), "filter"))
    assert widget.component_preview_active is True
    assert union.visible is False
    assert widget._feature_edges_actor.visible is False
    previews = [kwargs for actor, kwargs in _meshes(plotter, widget) if actor is not union]
    assert previews[0]["color"] != previews[1]["color"]
    assert previews[1]["opacity"] < 0.5
    filter_disabled_color = previews[1]["color"]
    assert "Update 3D View" in widget._component_preview_notice_text()
    assert len(plotter.active("overlay")) == 1

    widget.set_component_selection(((1,), "subtract"))
    previews = [kwargs for actor, kwargs in _meshes(plotter, widget) if actor is not union]
    assert previews[1]["color"] != filter_disabled_color

    # Back to the loaded selection: the union returns and preview actors are removed.
    widget.set_component_selection(((1, 2), "subtract"))
    assert widget.component_preview_active is False
    assert union.visible is True
    assert len(_meshes(plotter, widget)) == 1
    assert not plotter.active("overlay")


def test_loading_a_model_with_the_new_selection_ends_the_preview(viewer) -> None:
    widget, plotter = viewer
    widget.set_model(_component_model((1, 2)))
    widget.set_component_selection(((2,), "filter"))
    assert widget.component_preview_active is True

    widget.set_model(_component_model((2,)))
    assert widget.component_preview_active is False
    assert len(_meshes(plotter, widget)) == 1
    assert widget._mesh_actor.visible is True


def test_mode_change_alone_previews_only_when_a_component_is_unchecked(viewer) -> None:
    widget, _ = viewer
    widget.set_model(_component_model((1, 2), mode="filter"))
    widget.set_component_selection(((1, 2), "subtract"))
    assert widget.component_preview_active is False

    widget.set_model(_component_model((1,), mode="filter"))
    widget.set_component_selection(((1,), "subtract"))
    assert widget.component_preview_active is True


def test_models_without_component_meshes_never_preview(viewer) -> None:
    widget, _ = viewer
    widget.set_model(_model())
    widget.set_component_selection(((1,), "filter"))
    assert widget.component_preview_active is False


def _many_component_model(count: int, selected: tuple[int, ...]) -> ModelData:
    base = _model()
    meshes = tuple(
        (base.vertices + np.array([2.0 * index, 0.0, 0.0]), base.faces) for index in range(count)
    )
    return replace(
        base,
        component_names=tuple(f"C{index}" for index in range(1, count + 1)),
        selected_components=selected,
        component_meshes=meshes,
    )


def test_component_preview_updates_render_once_regardless_of_component_count(viewer) -> None:
    widget, plotter = viewer
    count = 40
    widget.set_model(_many_component_model(count, tuple(range(1, count + 1))))

    plotter.render_requests = 0
    widget.set_component_selection((tuple(range(2, count + 1)), "filter"))
    assert widget.component_preview_active is True
    assert len(_meshes(plotter, widget)) == count + 1  # Hidden union plus every component.
    assert plotter.render_requests == 1

    # Repopulating controls with the same selection must not rebuild all preview actors.
    actors = tuple(widget._component_preview_actors)
    plotter.render_requests = 0
    widget.set_component_selection((tuple(range(2, count + 1)), "filter"))
    assert tuple(widget._component_preview_actors) == actors
    assert plotter.render_requests == 0

    plotter.render_requests = 0
    widget.set_component_selection((tuple(range(3, count + 1)), "subtract"))
    assert plotter.render_requests == 1

    # Back to the loaded selection: removing every preview actor still renders once.
    plotter.render_requests = 0
    widget.set_component_selection((tuple(range(1, count + 1)), "subtract"))
    assert widget.component_preview_active is False
    assert plotter.render_requests == 1


def test_toolbar_does_not_set_the_viewer_minimum_width(viewer, qtbot) -> None:
    widget, _ = viewer
    # Platform fonts and button padding vary; a wide toolbar must never block a resize.
    toolbar = widget.save_image_button.parentWidget()
    font = toolbar.font()
    font.setPointSizeF(font.pointSizeF() * 4)
    toolbar.setFont(font)
    widget.show()
    assert toolbar.sizeHint().width() > 700
    assert widget.minimumSizeHint().width() <= 600
    for width in (800, 700, 600):
        widget.resize(width, 500)
        qtbot.waitUntil(lambda width=width: widget.width() == width)


def test_resizing_during_a_component_preview_only_moves_the_notice(viewer, qtbot) -> None:
    widget, plotter = viewer
    count = 40
    widget.show()
    widget.set_model(_many_component_model(count, tuple(range(1, count + 1))))
    widget.set_request(CalculationRequest(file=Path("model.step")))

    def resize_render_requests(width: int) -> int:
        plotter.render_requests = 0
        widget.resize(width, 500)
        qtbot.waitUntil(lambda: plotter.render_requests > 0)
        return plotter.render_requests

    without_preview = resize_render_requests(800)
    assert tuple(widget._grid_actor.bounds) == tuple(widget._mesh_polydata.bounds)
    widget.set_component_selection((tuple(range(2, count + 1)), "filter"))
    previews = set(widget._component_preview_actors)
    preview_bounds = tuple(widget._grid_actor.bounds)

    # The preview adds no render requests per component, and its actors are kept.
    assert resize_render_requests(700) == without_preview
    assert set(widget._component_preview_actors) == previews
    assert tuple(widget._grid_actor.bounds) == preview_bounds
    assert len(plotter.active("overlay")) == 1
    assert "Update 3D View" in widget._component_preview_notice_text()
    # The notice stays in the middle of the view.
    left, right, bottom, *_ = widget._component_preview_notice.GetMapper().GetInput().GetBounds()
    ratio = widget._device_pixel_ratio()
    assert (left + right) / 2.0 == pytest.approx(plotter.width() * ratio / 2.0, abs=1.0)
    assert bottom == pytest.approx(OVERLAY_MARGIN * ratio, abs=1.0)


def test_projection_updates_keep_the_grid_on_the_component_preview(viewer) -> None:
    widget, plotter = viewer
    widget.set_model(_component_model((1,)))
    widget.set_component_selection(((1, 2), "filter"))
    preview_bounds = (0.0, 3.0, 0.0, 1.0, 0.0, 1.0)
    assert tuple(widget._grid_actor.bounds) == preview_bounds

    widget.set_request(CalculationRequest(file=Path("model.stl"), alpha_start=0.0))
    assert len(plotter.active("arrow")) == 1  # The arrow refits the grid in PyVista.
    assert tuple(widget._grid_actor.bounds) == preview_bounds

    widget.set_result(_row(), None)
    assert tuple(widget._grid_actor.bounds) == preview_bounds

    widget.set_component_selection(((1,), "filter"))
    assert tuple(widget._grid_actor.bounds) == (0.0, 1.0, 0.0, 1.0, 0.0, 1.0)
    widget.set_request(CalculationRequest(file=Path("model.stl"), alpha_start=5.0))
    assert tuple(widget._grid_actor.bounds) == (0.0, 1.0, 0.0, 1.0, 0.0, 1.0)


def test_component_preview_never_shows_coarse_mesh_edges(viewer) -> None:
    widget, plotter = viewer
    widget.set_model(_component_model((1, 2)))
    widget.set_options(replace(widget._options, mesh_edges=True))
    widget.set_component_selection(((1,), "filter"))
    union = widget._mesh_actor
    previews = [kwargs for actor, kwargs in _meshes(plotter, widget) if actor is not union]
    assert previews and not any(kwargs.get("show_edges") for kwargs in previews)
    assert "Mesh edges show after the update" in widget._component_preview_notice_text()
    assert len(plotter.active("overlay")) == 1


def test_subtract_preview_notice_and_overlay_name_the_applied_values(viewer) -> None:
    widget, plotter = viewer
    widget.display_options.show_overlay.setChecked(True)
    widget.set_model(_component_model((1, 2)))
    widget.set_component_selection(((1,), "subtract"))
    assert "red parts will be cut away" in widget._component_preview_notice_text()
    assert len(plotter.active("overlay")) == 2
    assert widget._overlay_content().note == "Values: applied 2/2 components"

    widget.set_component_selection(((1, 2), "subtract"))
    assert widget._overlay_content().note == ""


def test_highlighted_component_is_drawn_and_cleared(viewer) -> None:
    widget, plotter = viewer
    widget.set_model(_component_model((1, 2)))
    widget.set_highlighted_component(2)
    assert widget.highlighted_component == 2
    highlight = widget._highlight_actor
    assert plotter.actors[highlight][1].bounds[0] == 2.0

    widget.set_highlighted_component(None)
    assert widget.highlighted_component is None
    assert highlight not in plotter.actors


def test_nearest_component_maps_a_surface_point(viewer) -> None:
    widget, _ = viewer
    widget.set_model(_component_model((1, 2)))
    assert widget._nearest_component(np.array([0.5, 0.5, 1.0])) == 1
    assert widget._nearest_component(np.array([2.9, 0.5, 0.0])) == 2


@pytest.mark.parametrize("pending", (False, True))
def test_component_highlight_preserves_grid_bounds(viewer, pending: bool) -> None:
    widget, _ = viewer
    widget.set_model(_component_model((1,)))
    if pending:
        widget.set_component_selection(((1, 2), "filter"))
    bounds = tuple(widget._grid_actor.bounds)

    widget.set_highlighted_component(2)
    assert tuple(widget._grid_actor.bounds) == bounds
    widget.set_highlighted_component(None)
    assert tuple(widget._grid_actor.bounds) == bounds


def test_nearest_component_ignores_filtered_out_coincident_surfaces(viewer) -> None:
    widget, _ = viewer
    model = _component_model((2,))
    cube = model.component_meshes[1]
    widget.set_model(replace(model, vertices=cube[0], faces=cube[1], component_meshes=(cube, cube)))
    assert widget._nearest_component(np.array([2.9, 0.5, 0.0])) == 2


@pytest.mark.parametrize("pending", (False, True))
def test_component_picker_only_targets_shown_model_actors(viewer, monkeypatch, pending) -> None:
    from vtkmodules import vtkRenderingCore

    widget, plotter = viewer
    widget.set_model(_component_model((1, 2)))
    if pending:
        widget.set_component_selection(((1,), "filter"))
    plotter.renderer = object()
    expected = widget._component_preview_actors if pending else [widget._mesh_actor]
    picked = expected[-1]
    picker_actors = []

    class Picker:
        restricted = False

        def SetTolerance(self, _tolerance):
            pass

        def PickFromListOn(self):
            self.restricted = True

        def AddPickList(self, actor):
            picker_actors.append(actor)

        def Pick(self, _x, _y, _z, _renderer):
            assert self.restricted
            assert picker_actors == expected
            return 1

        def GetActor(self):
            return picked

        def GetPickPosition(self):
            return (0.5, 0.5, 1.0)

    monkeypatch.setattr(vtkRenderingCore, "vtkCellPicker", Picker)
    assert widget.component_at((10.0, 20.0)) == (2 if pending else 1)


def test_nearest_component_keeps_subtraction_cutters_as_candidates(viewer) -> None:
    widget, _ = viewer
    widget.set_model(_component_model((1,), mode="subtract"))
    assert widget._nearest_component(np.array([2.9, 0.5, 0.0])) == 2


def test_detailed_overlay_uses_selected_sections_own_request(viewer) -> None:
    from cadmetrics.gui.gui_types import SectionDisplay

    widget, _ = viewer
    widget.set_model(_model())
    widget.set_section_mode(True)
    widget.set_options(ViewerOptions(show_overlay=True, detailed_overlay=True))
    widget.set_request(CalculationRequest(file=Path("model.stl"), analysis="sections", mach=2.0))
    stale_request = CalculationRequest(file=Path("model.stl"), analysis="sections", mach=1.5)
    widget.set_section(
        SectionDisplay(
            loops=(),
            direction=(1.0, 0.0, 0.0),
            x0=0.5,
            place="x 0.5 m  ·  Mach 1.5, θ 0°",
            area="1 m²",
            request=stale_request,
        )
    )
    assert dict(widget._overlay_content().rows)["Mach"] == "1.5"


def test_display_menu_works_with_the_keyboard(viewer, qtbot) -> None:
    view, _plotter = viewer
    view.show()
    qtbot.waitExposed(view)
    options = view.display_options
    menu = view.display_button.menu()
    menu.popup(view.mapToGlobal(QtCore.QPoint(0, 0)))
    qtbot.waitUntil(lambda: QtWidgets.QApplication.focusWidget() is options.transparent_shape)

    def press(key) -> None:
        qtbot.keyClick(QtWidgets.QApplication.focusWidget(), key)

    press(QtCore.Qt.Key.Key_Space)
    assert options.transparent_shape.isChecked()
    press(QtCore.Qt.Key.Key_Down)
    press(QtCore.Qt.Key.Key_Tab)
    assert QtWidgets.QApplication.focusWidget() is options.feature_edges
    # Unavailable options are skipped, and the ends are connected.
    press(QtCore.Qt.Key.Key_Down)
    assert QtWidgets.QApplication.focusWidget() is options.show_projection_arrow
    for _ in range(4):
        press(QtCore.Qt.Key.Key_Up)
    # The detailed overlay is unavailable until the overlay is on.
    assert QtWidgets.QApplication.focusWidget() is options.show_overlay
    press(QtCore.Qt.Key.Key_Space)
    press(QtCore.Qt.Key.Key_Down)
    assert QtWidgets.QApplication.focusWidget() is options.detailed_overlay
    assert menu.isVisible()
    press(QtCore.Qt.Key.Key_Escape)
    assert not menu.isVisible()
