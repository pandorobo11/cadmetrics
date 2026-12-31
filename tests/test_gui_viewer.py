from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6 import QtWidgets

import cadmetrics.gui.pyside_app as pyside_app
from cadmetrics.gui.jobs import CalculationRequest
from cadmetrics.gui.viewer import ModelViewer
from cadmetrics.types import MeasurementRow, ModelData


class _Property:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class _Camera:
    def zoom(self, factor) -> None:
        pass


class _Actor:
    prop = _Property()
    x_label_format = y_label_format = z_label_format = "%.1f"
    bounds: tuple[float, ...] = ()

    def GetProperty(self):
        return self.prop


class _Plotter(QtWidgets.QWidget):
    """Observe renderer requests and actor lifetimes without starting a VTK window."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # An unshown widget is 30 px high, too short for the overlay.
        self.resize(900, 560)
        self.actors = {}
        self.screenshots = []
        self.camera_position = None
        self.camera = _Camera()
        self.parallel_projection = False
        self.cube_axes_actor = None
        self.grid_calls = []

    def __getattr__(self, name):
        if name in {
            "set_background",
            "remove_all_lights",
            "add_light",
            "add_axes",
            "render",
            "reset_camera",
            "reset_camera_clipping_range",
            "enable_lightkit",
        }:
            return lambda *args, **kwargs: None
        raise AttributeError(name)

    def clear(self) -> None:
        self.actors.clear()
        self.cube_axes_actor = None

    def show_grid(self, **kwargs):
        self.grid_calls.append(kwargs)
        self.cube_axes_actor = self._add("grid", kwargs)
        return self.cube_axes_actor

    def remove_bounds_axes(self) -> None:
        if self.cube_axes_actor is not None:
            self.remove_actor(self.cube_axes_actor)
            self.cube_axes_actor = None

    def render(self) -> None:
        pass

    def enable_parallel_projection(self) -> None:
        self.parallel_projection = True

    def _add(self, kind, data):
        actor = _Actor()
        self.actors[actor] = (kind, data)
        return actor

    def add_mesh(self, mesh, **kwargs):
        return self._add("mesh", mesh)

    def add_arrows(self, start, vector, **kwargs):
        return self._add("arrow", (start, vector))

    def add_text(self, text, **kwargs):
        return self._add("text", text)

    def add_actor(self, actor, **kwargs) -> None:
        self.actors[actor] = ("overlay", None)

    def remove_actor(self, actor, render=True) -> None:
        del self.actors[actor]

    def screenshot(self, path: str) -> None:
        self.screenshots.append(path)

    def active(self, kind):
        return {
            actor: data for actor, (actor_kind, data) in self.actors.items() if actor_kind == kind
        }


@pytest.fixture
def viewer_window(qtbot, monkeypatch):
    plotters = []

    def factory(parent):
        plotter = _Plotter(parent)
        plotters.append(plotter)
        return plotter

    monkeypatch.setattr(
        pyside_app, "ModelViewer", lambda parent: ModelViewer(parent, plotter_factory=factory)
    )
    window = pyside_app.MainWindow()
    qtbot.addWidget(window)
    return window, plotters[0]


def test_model_viewer_renders_model_and_result(viewer_window) -> None:
    window, plotter = viewer_window
    viewer = window.viewer
    request = CalculationRequest(file=Path("model.stl"))
    model = _model()
    viewer.display_options.show_overlay.setChecked(True)
    viewer.set_request(request)
    viewer.set_model(model)

    assert len(plotter.active("overlay")) == 1
    content = viewer._overlay_content()
    assert content.rows == (
        ("File", "model.stl"),
        ("Format", "STL"),
        ("Surface area", "6 m²"),
        ("Base area", "1 m²"),
        ("Volume", "1 m³"),
    )
    # Without a result there is no value to put first.
    assert not content.headline and not content.caption
    assert window.viewer.display_options.show_base_face.isEnabled()
    assert window.viewer.display_options.show_newly_exposed_surface.isEnabled()

    meshes = plotter.active("mesh")
    exposed_actors = [
        actor for actor, mesh in meshes.items() if np.allclose(mesh.points[:, 2], 0.0, atol=1.0e-3)
    ]
    assert len(exposed_actors) == 1
    window.viewer.display_options.show_newly_exposed_surface.setChecked(False)
    assert exposed_actors[0] not in plotter.actors
    assert not any(
        np.allclose(mesh.points[:, 2], 0.0, atol=1.0e-3) for mesh in plotter.active("mesh").values()
    )
    window.viewer.display_options.show_newly_exposed_surface.setChecked(True)

    meshes = plotter.active("mesh")
    window.viewer.display_options.show_base_face.setChecked(True)
    added = plotter.active("mesh").keys() - meshes.keys()
    base_actors = [
        actor
        for actor in added
        if np.allclose(plotter.active("mesh")[actor].points[:, 0], 1.0, atol=1.0e-3)
    ]
    assert len(base_actors) == 1
    window.viewer.display_options.show_base_face.setChecked(False)
    assert base_actors[0] not in plotter.actors

    viewer.set_result(_row(), request, align_camera=True)
    centroid = (0.25, 0.2, 0.75)
    assert any(np.allclose(mesh.center, centroid) for mesh in plotter.active("mesh").values())
    assert len(plotter.active("overlay")) == 1
    content = viewer._overlay_content()
    assert content.caption == "Projected area  ·  Alpha 12°  ·  Beta 3°"
    assert content.headline == "0.8 m²"

    viewer.set_camera((0.0, 0.0, 1.0))
    position, focal_point, _ = plotter.camera_position
    offset = np.asarray(position) - np.asarray(focal_point)
    assert offset / np.linalg.norm(offset) == pytest.approx((0.0, 0.0, 1.0))
    assert plotter.parallel_projection

    assert plotter.active("arrow")
    window.viewer.display_options.show_projection_arrow.setChecked(False)
    assert not plotter.active("arrow")
    window.viewer.display_options.show_centroid.setChecked(False)
    assert not any(np.allclose(mesh.center, centroid) for mesh in plotter.active("mesh").values())
    window.viewer.display_options.show_centroid.setChecked(True)
    assert any(np.allclose(mesh.center, centroid) for mesh in plotter.active("mesh").values())

    window.viewer.display_options.show_base_face.setChecked(True)
    viewer.set_model(replace(model, base_area=0.0, newly_exposed_face_indices=(6, 7)))
    assert not window.viewer.display_options.show_base_face.isEnabled()
    assert not window.viewer.display_options.show_base_face.isChecked()


def test_grid_toggle_preserves_camera_results_and_other_actors(viewer_window) -> None:
    window, plotter = viewer_window
    viewer = window.viewer
    model = _model()
    request = CalculationRequest(file=model.path)
    viewer.display_options.show_overlay.setChecked(True)
    viewer.set_model(model)
    viewer.set_result(_row(), request, align_camera=True)
    camera = plotter.camera_position
    grid_actor = plotter.cube_axes_actor
    mesh_actor = viewer._mesh_actor
    window.results.set_rows([_row()])

    window._request = window._results_request = request

    window.viewer.display_options.show_grid.setChecked(False)
    window._sync_stale_results()

    assert window._request == request
    assert not window.results.is_stale
    assert grid_actor not in plotter.actors
    assert not plotter.active("grid")
    assert mesh_actor in plotter.actors
    assert plotter.active("arrow")
    assert plotter.active("overlay")
    assert plotter.camera_position == camera
    assert window.results.rows == [_row()]
    assert viewer._row == _row()
    viewer.set_result(_row(), request, align_camera=True)
    assert not plotter.active("grid")

    window.viewer.display_options.show_grid.setChecked(True)

    assert len(plotter.active("grid")) == 1
    assert mesh_actor in plotter.actors
    assert plotter.camera_position == camera
    assert window.results.rows == [_row()]
    assert viewer._row == _row()
    assert viewer._grid_actor.bounds == viewer._mesh_polydata.bounds


def test_grid_follows_loaded_geometry_and_survives_reload(viewer_window) -> None:
    window, plotter = viewer_window
    viewer = window.viewer
    model = _model()
    assert not plotter.active("grid")
    viewer.set_model(model)
    options = plotter.grid_calls[-1]
    assert options["mesh"].bounds == pytest.approx((0, 1, 0, 1, 0, 1))

    window.viewer.display_options.show_grid.setChecked(False)
    larger = replace(model, vertices=model.vertices * 20)
    viewer.set_model(larger)
    assert not plotter.active("grid")
    window.viewer.display_options.show_grid.setChecked(True)
    assert len(plotter.active("grid")) == 1
    assert plotter.grid_calls[-1]["mesh"].bounds == pytest.approx((0, 20, 0, 20, 0, 20))
    window.viewer.display_options.show_base_face.setChecked(True)
    assert viewer._grid_actor.bounds == viewer._mesh_polydata.bounds
    window.viewer.display_options.mesh_edges.setChecked(True)
    assert len(plotter.active("grid")) == 1
    assert len(plotter.grid_calls) == 2
    viewer.set_model(model)
    assert len(plotter.active("grid")) == 1
    assert plotter.grid_calls[-1]["mesh"].bounds == pytest.approx((0, 1, 0, 1, 0, 1))


def test_grid_can_be_disabled_before_loading_model(viewer_window) -> None:
    window, plotter = viewer_window
    window.viewer.display_options.show_grid.setChecked(False)
    window.viewer.set_model(_model())
    assert not plotter.active("grid")
    assert plotter.grid_calls == []
    window.viewer.display_options.show_grid.setChecked(True)
    assert len(plotter.active("grid")) == 1


def test_gui_view_can_be_saved_as_image(viewer_window, tmp_path: Path) -> None:
    window, plotter = viewer_window

    output = window.viewer.save_image(tmp_path / "view")

    assert output == tmp_path / "view.png"
    assert plotter.screenshots == [str(output)]


def test_invalid_vector_preview_clears_arrow_and_reports_calculation_error(
    viewer_window, monkeypatch, tmp_path: Path
) -> None:
    window, plotter = viewer_window
    window.viewer.display_options.show_overlay.setChecked(True)
    source = tmp_path / "model.stl"
    source.touch()
    errors = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "critical", lambda parent, title, message: errors.append(message)
    )
    window.controls.set_file_paths((source,))
    window._on_model_loaded(replace(_model(), path=source))
    window.controls.attitude_mode.setCurrentIndex(window.controls.attitude_mode.findData("vector"))
    window._on_results_ready([_row()])
    assert plotter.active("arrow")

    window.controls.vector_fields[0].setValue(0.0)

    assert not plotter.active("arrow")
    assert window.results.is_stale
    assert ("Volume", "1 m³") in window.viewer._overlay_content().rows
    assert errors == []

    window.controls.vector_fields[1].setValue(1.0)

    arrows = list(plotter.active("arrow").values())
    assert len(arrows) == 1
    _, vector = arrows[0]
    assert vector[0] / np.linalg.norm(vector[0]) == pytest.approx((0.0, 1.0, 0.0))


def test_gui_documentation_action_builds_then_reuses_local_site(
    viewer_window, monkeypatch, tmp_path: Path
) -> None:
    window, _ = viewer_window
    project = tmp_path / "project"
    source_file = project / "src" / "cadmetrics" / "gui" / "pyside_app.py"
    source_file.parent.mkdir(parents=True)
    source_file.touch()
    (project / "docs").mkdir()
    (project / "README.md").touch()
    page = project / "docs" / "index.rst"
    page.write_text("Initial documentation\n=====================\n", encoding="utf-8")
    (project / "pyproject.toml").write_text('[project]\nversion = "1.2.3"\n', encoding="utf-8")
    (project / "docs" / "conf.py").touch()
    monkeypatch.setattr(pyside_app, "__file__", str(source_file))
    monkeypatch.setattr(
        pyside_app, "_documentation_page_for_language", lambda index, locale_name: index
    )
    opened = []
    monkeypatch.setattr(
        pyside_app.QtGui.QDesktopServices, "openUrl", lambda url: opened.append(url) or True
    )
    menu_bar = window.menuBar()
    help_action = next(action for action in menu_bar.actions() if action.text() == "Help")
    help_menu = help_action.menu()
    documentation = next(
        action for action in help_menu.actions() if action.text() == "Documentation"
    )

    documentation.trigger()

    assert len(opened) == 1
    index = Path(opened[0].toLocalFile())
    assert "Initial documentation" in index.read_text(encoding="utf-8")
    page.write_text("Changed documentation\n=====================\n", encoding="utf-8")

    documentation.trigger()

    assert [Path(url.toLocalFile()) for url in opened] == [index, index]
    assert "Changed documentation" not in index.read_text(encoding="utf-8")


def test_control_panel_errors_reach_main_window_handler(viewer_window, monkeypatch) -> None:
    window, _ = viewer_window
    errors = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "critical", lambda parent, title, message: errors.append(message)
    )

    assert window.controls.run_button.isEnabled() is False
    window.controls.error.emit("Select one or more model files.")

    assert len(errors) == 1
    assert "file" in errors[0].lower()
    assert errors[0] in window.status.text()


def _view_direction(plotter) -> np.ndarray:
    position, focal_point, _ = plotter.camera_position
    offset = np.asarray(position) - np.asarray(focal_point)
    return offset / np.linalg.norm(offset)


def test_viewer_toolbar_owns_camera_presets_and_image_export(viewer_window) -> None:
    window, plotter = viewer_window
    viewer = window.viewer
    assert [action.text() for action in viewer.view_actions] == [
        "Angled from above (-X-Y+Z)",
        "Angled from below (+X+Y-Z)",
        "From +X",
        "From -X",
        "From +Y",
        "From -Y",
        "From +Z",
        "From -Z",
    ]
    assert not any(action.isEnabled() for action in viewer.view_actions)
    assert not viewer.save_image_button.isEnabled()

    viewer.set_model(_model())
    assert all(action.isEnabled() for action in viewer.view_actions)
    assert viewer.save_image_button.isEnabled()
    assert _view_direction(plotter) == pytest.approx(np.array([-1.0, -1.0, 1.0]) / np.sqrt(3))

    top = viewer.view_actions[6]
    top.trigger()
    assert _view_direction(plotter) == pytest.approx((0.0, 0.0, 1.0))

    # Choosing the same preset again re-applies it after the user has moved the camera.
    plotter.camera_position = ((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    top.trigger()
    assert _view_direction(plotter) == pytest.approx((0.0, 0.0, 1.0))

    # The chosen preset is kept for the next model.
    viewer.set_model(_model())
    assert _view_direction(plotter) == pytest.approx((0.0, 0.0, 1.0))


def _toolbar_buttons(viewer) -> list:
    return [
        viewer.controls_button,
        viewer.view_button,
        viewer.fit_button,
        viewer.display_button,
        viewer.save_image_button,
    ]


def _assert_toolbar_buttons_fit(viewer) -> None:
    toolbar = viewer.save_image_button.parentWidget()
    for button in _toolbar_buttons(viewer):
        assert button.width() >= button.sizeHint().width(), button.text()
        assert toolbar.rect().contains(button.geometry()), button.text()


def test_viewer_toolbar_buttons_fit_at_the_default_window_size(viewer_window, qtbot) -> None:
    window, _ = viewer_window
    window.resize(1320, 820)
    window.show_workspace()
    window.show()
    qtbot.waitExposed(window)
    viewer = window.viewer
    toolbar = viewer.save_image_button.parentWidget()
    qtbot.waitUntil(lambda: toolbar.width() == viewer.width() > 0)
    _assert_toolbar_buttons_fit(viewer)
    if toolbar.sizeHint().width() <= toolbar.width():
        # Everything fits on one row, with "Save View…" at the right edge.
        geometries = [button.geometry() for button in _toolbar_buttons(viewer)]
        assert max(rect.top() for rect in geometries) < min(rect.bottom() for rect in geometries)
        margin = toolbar.layout().contentsMargins().right()
        assert viewer.save_image_button.geometry().right() == toolbar.width() - 1 - margin


def test_viewer_toolbar_wraps_instead_of_squeezing_wide_buttons(viewer_window, qtbot) -> None:
    window, plotter = viewer_window
    viewer = window.viewer
    toolbar = viewer.save_image_button.parentWidget()
    # Platform fonts can be much wider than the developer's (for example on Windows CI).
    toolbar.setStyleSheet("#viewButton, #toolbarButton { font-size: 60px; }")
    window.resize(1320, 820)
    window.show_workspace()
    window.show()
    qtbot.waitExposed(window)
    qtbot.waitUntil(lambda: toolbar.width() == viewer.width() > 0)
    assert toolbar.sizeHint().width() > toolbar.width()
    _assert_toolbar_buttons_fit(viewer)
    rows = {button.geometry().top() for button in _toolbar_buttons(viewer)}
    assert len(rows) > 1
    # The 3D view sits below the taller toolbar.
    assert plotter.geometry().top() > toolbar.geometry().bottom()


def test_fit_keeps_the_view_direction_and_auto_align_can_be_turned_off(viewer_window) -> None:
    window, plotter = viewer_window
    viewer = window.viewer
    assert not viewer.fit_button.isEnabled()
    assert viewer.auto_align_enabled is True
    assert "projection direction" in viewer.auto_align_action.toolTip()

    viewer.set_model(_model())
    assert viewer.fit_button.isEnabled()
    # The user orbited to a side view; Fit refits there instead of resetting the view.
    plotter.camera_position = ((0.0, 5.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    viewer.fit_button.click()
    assert _view_direction(plotter) == pytest.approx((0.0, 1.0, 0.0))

    calls = []
    original = viewer.set_result
    viewer.set_result = lambda row, request, *, align_camera=False: (  # type: ignore[method-assign]
        calls.append(align_camera),
        original(row, request, align_camera=align_camera),
    )
    window._show_result(_row())
    viewer.auto_align_action.trigger()
    assert viewer.auto_align_enabled is False
    plotter.camera_position = ((0.0, 5.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    window._show_result(_row())
    assert calls == [True, False]
    # The camera stays where the user left it.
    assert _view_direction(plotter) == pytest.approx((0.0, 1.0, 0.0))

    viewer.set_section_mode(True)
    assert not viewer.auto_align_action.isVisible()
    viewer.set_section_mode(False)
    assert viewer.auto_align_action.isVisible()


def test_view_image_name_suggests_the_model_name(viewer_window, monkeypatch) -> None:
    window, _ = viewer_window
    suggested = []
    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getSaveFileName",
        lambda parent, caption, directory, file_filter: suggested.append(directory) or ("", ""),
    )
    window.viewer.choose_and_save_image()
    window.viewer.set_model(replace(_model(), path=Path("/models/wing.step")))
    window.viewer.choose_and_save_image()
    assert suggested == ["cadmetrics_view.png", str(Path("/models/wing_view.png"))]


def test_save_view_image_menu_action_follows_model_loading(viewer_window, monkeypatch) -> None:
    window, _ = viewer_window
    calls = []
    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: calls.append(args) or ("", ""),
    )
    assert window.save_image_action.text() == "Save View Image…"
    assert not window.save_image_action.isEnabled()

    window.controls.set_file_paths((Path("model.stl"),))
    window._on_model_loaded(_model())
    assert window.save_image_action.isEnabled()
    window.save_image_action.trigger()
    window.viewer.save_image_button.click()
    assert len(calls) == 2


def test_result_headers_with_units_are_not_clipped(viewer_window) -> None:
    window, _ = viewer_window
    results = window.results
    results.set_rows([_row()])
    header = results.table.horizontalHeader()
    for section in range(header.count()):
        assert header.sectionSize(section) >= header.sectionSizeHint(section)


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
        newly_exposed_surface_area=1.0,
        newly_exposed_face_indices=(0, 1),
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


def test_documentation_opens_japanese_pages_for_japanese_locale(tmp_path: Path) -> None:
    index = tmp_path / "site" / "index.html"
    japanese = tmp_path / "site" / "ja" / "index.html"
    japanese.parent.mkdir(parents=True)
    index.touch()

    assert pyside_app._documentation_page_for_language(index, "ja_JP") == index
    japanese.touch()
    assert pyside_app._documentation_page_for_language(index, "ja_JP") == japanese
    assert pyside_app._documentation_page_for_language(index, "en_US") == index
