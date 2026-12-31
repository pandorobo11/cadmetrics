from __future__ import annotations

import math
import re
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.gui.display_options import DisplayOptions
from cadmetrics.gui.flow_layout import FlowLayout
from cadmetrics.gui.gui_formatters import default_export_path, overlay_content
from cadmetrics.gui.gui_types import OverlayContent, SectionDisplay, ViewerOptions
from cadmetrics.gui.jobs import CalculationRequest
from cadmetrics.gui.overlay import OverlayLayout, draw_overlay, fit_overlay, overlay_actor
from cadmetrics.gui.viewer_geometry import (
    axis_label_count,
    axis_label_decimals,
    base_face_polydata,
    box_corners,
    camera_geometry,
    newly_exposed_surface_polydata,
    overlay_reserved_fraction,
    projection_arrow_geometry,
    projection_camera_geometry,
    row_centroid_point,
    scale_with_labels,
    section_plane_corners,
)
from cadmetrics.orientation import Orientation, parse_vector, projection_direction_for_orientation
from cadmetrics.types import MeasurementRow, ModelData

PlotterFactory = Callable[[QtWidgets.QWidget], Any]

# (menu label, direction the camera looks from), in groups
CAMERA_VIEWS: tuple[tuple[tuple[str, tuple[float, float, float]], ...], ...] = (
    (
        ("Angled from above (-X-Y+Z)", (-1.0, -1.0, 1.0)),
        ("Angled from below (+X+Y-Z)", (1.0, 1.0, -1.0)),
    ),
    (
        ("From +X", (1.0, 0.0, 0.0)),
        ("From -X", (-1.0, 0.0, 0.0)),
        ("From +Y", (0.0, 1.0, 0.0)),
        ("From -Y", (0.0, -1.0, 0.0)),
        ("From +Z", (0.0, 0.0, 1.0)),
        ("From -Z", (0.0, 0.0, -1.0)),
    ),
)
DEFAULT_CAMERA_DIRECTION = (-1.0, -1.0, 1.0)
# Keep the orientation triad in the lower-right corner, away from the upper-left overlay.
AXES_VIEWPORT = (0.82, 0.0, 1.0, 0.18)

MODEL_COLOR = "#9fc8ef"
# Unapplied component selection preview: excluded parts fade out, subtracted parts go red.
EXCLUDED_COMPONENT_COLOR = "#9aa5b1"
EXCLUDED_COMPONENT_OPACITY = 0.22
SUBTRACTED_COMPONENT_COLOR = "#e0735f"
SUBTRACTED_COMPONENT_OPACITY = 0.35
# The preview meshes are coarse stand-ins, so the notice says the shape is approximate.
COMPONENT_PREVIEW_TEXT = "Approximate preview: Update 3D View or Run to see the exact shape"
COMPONENT_SUBTRACT_PREVIEW_TEXT = (
    "Preview: red parts will be cut away. Update 3D View or Run to see the cut shape"
)
COMPONENT_PREVIEW_MESH_EDGES_TEXT = "Mesh edges show after the update"
# Component under the pointer in the Components list.
HIGHLIGHT_COMPONENT_COLOR = "#7c3aed"
HIGHLIGHT_COMPONENT_OPACITY = 0.6
ComponentSelection = tuple[tuple[int, ...], str]

MOUSE_HINT = "Drag to rotate · Shift-drag to pan · Scroll to zoom"
EMPTY_STATE_TEXT = (
    "Open an STL or STEP file to begin\nChoose a file on the left or drag and drop it here"
    f"\n\n{MOUSE_HINT}"
)
AUTO_ALIGN_TOOLTIP = (
    "Automatically point the camera along each selected result's projection direction."
)

# Text sizes are logical pixels so the grid labels and empty-state hint keep
# their size relative to the Qt UI on HiDPI screens.
EMPTY_STATE_FONT_SIZE = 15
GRID_LABEL_FONT_SIZE = 12
OVERLAY_MARGIN = 10
# Measured widths in a grid label, and a gap that keeps two labels from reading as one.
_GRID_LABEL_DIGIT_WIDTH = 0.78 * GRID_LABEL_FONT_SIZE
_GRID_LABEL_SIGN_WIDTH = 0.35 * GRID_LABEL_FONT_SIZE
_GRID_LABEL_GAP = 0.8 * GRID_LABEL_FONT_SIZE
# Room for the labels and titles of the grid beside, above, and below the model, in logical
# pixels for a label size of 1; measured on models seen from 14 directions.
_GRID_LABEL_MARGINS = (82.0, 56.0, 80.0)
# The overlay takes no more than this share of the view width, unless the view is very narrow.
_OVERLAY_MAX_WIDTH_FRACTION = 0.42
_OVERLAY_MIN_WIDTH = 180
_TEXT_COLOR = "#1f2933"
_MUTED_TEXT_COLOR = "#52606d"
_UI_FONT_CANDIDATES = {
    "darwin": (
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ),
    "win32": ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"),
    "linux": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ),
}


def _ui_font_file() -> str | None:
    """Return a system UI font close to Qt's, or None to use VTK's built-in Arial."""
    for candidate in _UI_FONT_CANDIDATES.get(sys.platform, ()):
        if Path(candidate).is_file():
            return candidate
    return None


def _grid_label_width(label: str) -> float:
    """Return the width of a grid label and the gap to the next, before VTK scales it."""
    return _GRID_LABEL_GAP + sum(
        _GRID_LABEL_DIGIT_WIDTH if character.isdigit() else _GRID_LABEL_SIGN_WIDTH
        for character in label
    )


class ModelViewer(QtWidgets.QWidget):
    error = QtCore.Signal(str)
    message = QtCore.Signal(str)
    base_face_available = QtCore.Signal(bool)
    newly_exposed_surface_available = QtCore.Signal(bool)
    # 1-based component index double-clicked in the view.
    component_toggle_requested = QtCore.Signal(int)
    controls_toggled = QtCore.Signal(bool)

    def __init__(
        self,
        parent: QtWidgets.QWidget | None = None,
        *,
        plotter_factory: PlotterFactory | None = None,
    ) -> None:
        super().__init__(parent)
        self._model: ModelData | None = None
        self._request: CalculationRequest | None = None
        self._row: MeasurementRow | None = None
        self._options = ViewerOptions()
        self._plotter: Any | None = None
        self._mesh_actor: Any | None = None
        self._mesh_polydata: Any | None = None
        self._feature_edges_actor: Any | None = None
        self._base_face_actor: Any | None = None
        self._base_face_polydata: Any | None = None
        self._newly_exposed_surface_actor: Any | None = None
        self._newly_exposed_surface_polydata: Any | None = None
        self._vector_actor: Any | None = None
        self._centroid_actor: Any | None = None
        self._front_renderer: Any | None = None
        self._overlay_actor: Any | None = None
        self._overlay_reserve = 0.0
        # The scale at which VTK shows everything without a margin.
        self._reset_scale = 1.0
        # The scale and the focal point of the last fitted view.
        self._fitted_view: tuple[float, tuple[float, ...]] | None = None
        self._empty_state_actor: Any | None = None
        self._grid_actor: Any | None = None
        # Bounds and label counts that the grid was made for.
        self._grid_layout: tuple[tuple[float, ...], list[int]] | None = None
        self._component_selection: ComponentSelection | None = None
        self._component_preview_actors: list[Any] = []
        self._component_preview_notice: Any | None = None
        self._component_preview_shown = False
        self._component_preview_bounds: list[tuple[float, ...]] = []
        self._component_preview_indexes: list[int] = []
        self._component_polydata: dict[int, Any] = {}
        self._highlighted_component: int | None = None
        self._highlight_actor: Any | None = None
        self._section_mode = False
        self._section: SectionDisplay | None = None
        self._section_plane_actor: Any | None = None
        self._section_outline_actor: Any | None = None
        self._camera_direction: tuple[float, float, float] = DEFAULT_CAMERA_DIRECTION
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_toolbar())
        widget = self._create_plotter(plotter_factory)
        layout.addWidget(widget, 1)
        self._sync_toolbar()
        self._update_empty_state()

    @property
    def available(self) -> bool:
        return self._plotter is not None

    def set_model(self, model: ModelData) -> None:
        self._model = model
        self._row = None
        if self._plotter is None:
            return
        import pyvista as pv

        faces = np.column_stack(
            [np.full(model.faces.shape[0], 3, dtype=np.int64), model.faces]
        ).ravel()
        # PyVista draws frames while the scene is cleared, which must not make a new grid.
        self._grid_actor = None
        self._mesh_polydata = pv.PolyData(model.vertices, faces)
        self._component_polydata = {}
        self._section = None
        self._remove_centroid()
        self._remove_section_outline()
        self._remove_highlight()
        self._plotter.clear()
        self._reset_actors()
        self._update_empty_state()
        self._base_face_polydata = base_face_polydata(model, pv)
        self.base_face_available.emit(self._base_face_polydata is not None)
        self._newly_exposed_surface_polydata = newly_exposed_surface_polydata(model, pv)
        self.newly_exposed_surface_available.emit(self._newly_exposed_surface_polydata is not None)
        self._configure_lighting()
        self._plotter.add_axes(viewport=AXES_VIEWPORT)
        self._mesh_actor = self._plotter.add_mesh(
            self._mesh_polydata,
            color=MODEL_COLOR,
            show_edges=self._options.mesh_edges,
            edge_color="#111111",
            opacity=self._shape_opacity(),
            smooth_shading=True,
            split_sharp_edges=True,
            ambient=0.35,
            diffuse=0.72,
            specular=0.18,
            specular_power=24,
        )
        self._update_grid()
        self._apply_mesh_shading()
        self._update_feature_edges(render=False)
        self._update_base_face(render=False)
        self._update_newly_exposed_surface(render=False)
        self.set_camera(self._camera_direction)
        self._update_projection()
        self._update_component_preview(render=False)
        self._update_highlight(render=True)
        self._sync_toolbar()

    def set_component_selection(self, selection: ComponentSelection | None) -> None:
        """Preview checked/unchecked STEP components before the model is reloaded."""
        if selection == self._component_selection:
            return
        self._component_selection = selection
        self._update_component_preview(render=True)

    @property
    def component_preview_active(self) -> bool:
        return self._component_preview_shown

    def set_highlighted_component(self, index: int | None) -> None:
        """Highlight one STEP component, for example the one pointed at in the list."""
        if index == self._highlighted_component:
            return
        self._highlighted_component = index
        self._update_highlight(render=True)

    @property
    def highlighted_component(self) -> int | None:
        return self._highlighted_component if self._highlight_actor is not None else None

    def set_request(self, request: CalculationRequest | None) -> None:
        self._request = request
        if self._model is not None:
            self._update_projection()

    def set_result(
        self,
        row: MeasurementRow | None,
        request: CalculationRequest | None,
        *,
        align_camera: bool = False,
    ) -> None:
        self._row = row
        self._request = request
        self._update_projection(align_camera=align_camera)

    @property
    def auto_align_enabled(self) -> bool:
        """Whether selecting a result turns the camera to its projection direction."""
        return self.auto_align_action.isChecked()

    def fit_view(self) -> None:
        """Fit the model in the view, keeping the current viewing direction."""
        if self._plotter is None or self._model is None or self._model.vertex_count == 0:
            return
        try:
            position, focal_point, view_up = self._plotter.camera_position
        except (AttributeError, TypeError, ValueError):
            self.set_camera(self._camera_direction)
            return
        direction = np.asarray(position, dtype=float) - np.asarray(focal_point, dtype=float)
        if not np.isfinite(direction).all() or np.linalg.norm(direction) == 0.0:
            self.set_camera(self._camera_direction)
            return
        self._set_camera(
            np.asarray(position, dtype=float),
            np.asarray(focal_point, dtype=float),
            np.asarray(view_up, dtype=float),
        )
        self._plotter.render()

    def set_section_mode(self, enabled: bool) -> None:
        """Show cross sections instead of the projection arrow and centroid."""
        if enabled == self._section_mode:
            return
        self._section_mode = enabled
        self.display_options.set_section_mode(enabled)
        # Sections have no projection direction to align the camera with.
        self.auto_align_action.setVisible(not enabled)
        if not enabled:
            self._section = None
        self._update_section(render=False)
        self._update_projection()

    def set_section(self, section: SectionDisplay | None) -> None:
        self._section = section
        self._update_section(render=False)
        self._update_overlay()
        if self._plotter is not None:
            self._plotter.render()

    @property
    def section(self) -> SectionDisplay | None:
        return self._section if self._section_mode else None

    def set_options(self, options: ViewerOptions) -> None:
        grid_changed = options.show_grid != self._options.show_grid
        self._options = options
        if grid_changed:
            self._update_grid()
        self._apply_display_options()
        self._update_base_face(render=False)
        self._update_newly_exposed_surface(render=False)
        self._update_projection()
        # Re-created overlays must stay hidden while a component preview is shown.
        self._update_component_preview(render=True)

    def set_view_direction(self, direction: tuple[float, float, float]) -> None:
        """Look from a preset direction and keep it for models loaded later."""
        self._camera_direction = direction
        self.set_camera(direction)

    def set_camera(self, direction: tuple[float, float, float]) -> None:
        if self._plotter is None or self._model is None or self._model.vertex_count == 0:
            return
        position, focal_point, view_up = camera_geometry(
            self._model.vertices, np.asarray(direction, dtype=float)
        )
        self._set_camera(position, focal_point, view_up)
        self._plotter.render()

    def save_image(self, path: str | Path) -> Path:
        if self._plotter is None:
            raise RuntimeError("3D viewer is not available.")
        output = Path(path)
        if not output.suffix:
            output = output.with_suffix(".png")
        self._plotter.screenshot(str(output))
        return output

    def choose_and_save_image(self) -> None:
        model_paths = [self._model.path] if self._model is not None else []
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Save View Image",
            default_export_path(model_paths, "view.png"),
            "PNG Images (*.png);;All Files (*)",
        )
        if not path:
            return
        try:
            output = self.save_image(path)
        except Exception as exc:
            self.error.emit(str(exc))
            return
        self.message.emit(f"Saved image: {output}")

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._plotter is None:
            return
        # Pixel-sized text needs new wrap widths and anchors when the view changes size.
        self._update_empty_state()
        if self._model is not None and self._model.vertex_count > 0:
            self._update_overlay()
        if self._component_preview_shown:
            self._update_component_preview_notice()
        if self._view_is_fitted():
            self.fit_view()
        self._sync_grid_bounds()
        self._plotter.render()

    def _create_plotter(self, factory: PlotterFactory | None) -> QtWidgets.QWidget:
        if factory is None:
            try:
                from pyvistaqt import QtInteractor
            except ImportError:
                placeholder = QtWidgets.QTextEdit()
                placeholder.setReadOnly(True)
                placeholder.setText(
                    "3D viewer dependencies are not installed.\nRun: uv sync --extra gui"
                )
                return placeholder
            factory = QtInteractor
        self._plotter = factory(self)
        self._plotter.set_background("white")
        self._configure_lighting()
        self._plotter.add_axes(viewport=AXES_VIEWPORT)
        self._plotter.enable_parallel_projection()
        try:
            # Rotating, zooming, and resizing all change which grid labels fit.
            self._plotter.renderer.AddObserver(
                "StartEvent", lambda *_args: self._sync_grid_labels()
            )
        except AttributeError:
            pass
        try:
            self._plotter.track_click_position(
                callback=lambda _point: self._on_double_click(), side="left", double=True
            )
        except AttributeError:
            pass
        return self._plotter

    def _build_toolbar(self) -> QtWidgets.QWidget:
        toolbar = QtWidgets.QWidget()
        toolbar.setObjectName("viewerToolbar")
        # The toolbar's natural width depends on the platform's fonts and button padding. When the
        # buttons do not fit on one row they wrap onto another instead of being squeezed, and the
        # toolbar only needs the widest button's width, so it never blocks narrowing the viewer.
        row = FlowLayout(toolbar)
        row.setContentsMargins(8, 2, 8, 4)
        row.setSpacing(4)
        self.controls_button = QtWidgets.QToolButton()
        self.controls_button.setObjectName("viewButton")
        self.controls_button.setText("Controls")
        self.controls_button.setCheckable(True)
        self.controls_button.setChecked(True)
        self.controls_button.setToolTip("Show or hide the left controls panel (Ctrl+B).")
        self.controls_button.toggled.connect(self.controls_toggled)
        row.addWidget(self.controls_button)
        row.addSpacing(8)
        self.view_button, view_menu = self._menu_button(
            "View", f"Choose where to look at the model from.\n{MOUSE_HINT}"
        )
        view_menu.setToolTipsVisible(True)
        self.view_actions: list[QtGui.QAction] = []
        for group in CAMERA_VIEWS:
            for text, direction in group:
                view_action = view_menu.addAction(text)
                view_action.setToolTip("")
                view_action.triggered.connect(
                    lambda _checked=False, direction=direction: self.set_view_direction(direction)
                )
                self.view_actions.append(view_action)
            view_menu.addSeparator()
        self.auto_align_action = view_menu.addAction("Auto-align")
        self.auto_align_action.setCheckable(True)
        self.auto_align_action.setChecked(True)
        self.auto_align_action.setToolTip(AUTO_ALIGN_TOOLTIP)
        row.addWidget(self.view_button)
        self.fit_button = QtWidgets.QToolButton()
        self.fit_button.setObjectName("viewButton")
        self.fit_button.setText("Fit")
        self.fit_button.setToolTip(f"Fit the model in the view.\n{MOUSE_HINT}")
        self.fit_button.clicked.connect(self.fit_view)
        row.addWidget(self.fit_button)
        self.display_options = DisplayOptions()
        self.display_options.changed.connect(self.set_options)
        self.base_face_available.connect(self.display_options.set_base_face_available)
        self.newly_exposed_surface_available.connect(
            self.display_options.set_newly_exposed_surface_available
        )
        self.display_button, menu = self._menu_button("Display", "Choose what the 3D view shows.")
        action = QtWidgets.QWidgetAction(menu)
        action.setDefaultWidget(self.display_options)
        menu.addAction(action)
        # The menu takes the focus while it opens, so move it on afterwards.
        menu.aboutToShow.connect(
            lambda: QtCore.QTimer.singleShot(0, self.display_options.focus_first)
        )
        row.addWidget(self.display_button)
        row.addStretch()
        self.save_image_button = QtWidgets.QPushButton("Save View…")
        self.save_image_button.setObjectName("toolbarButton")
        self.save_image_button.setToolTip("Save the current 3D view as a PNG image.")
        self.save_image_button.clicked.connect(self.choose_and_save_image)
        row.addWidget(self.save_image_button)
        return toolbar

    @staticmethod
    def _menu_button(text: str, tooltip: str) -> tuple[QtWidgets.QToolButton, QtWidgets.QMenu]:
        button = QtWidgets.QToolButton()
        button.setObjectName("viewButton")
        button.setProperty("menu", True)
        button.setText(text)
        button.setToolTip(tooltip)
        button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QtWidgets.QMenu(button)
        button.setMenu(menu)
        return button, menu

    def set_controls_visible(self, visible: bool) -> None:
        """Keep the Controls toggle button in sync with the View menu."""
        with QtCore.QSignalBlocker(self.controls_button):
            self.controls_button.setChecked(visible)

    def _sync_toolbar(self) -> None:
        ready = (
            self._plotter is not None and self._model is not None and self._model.vertex_count > 0
        )
        for action in self.view_actions:
            action.setEnabled(ready)
        self.fit_button.setEnabled(ready)
        self.save_image_button.setEnabled(ready)

    def _reset_actors(self) -> None:
        self._mesh_actor = None
        self._feature_edges_actor = None
        self._base_face_actor = None
        self._newly_exposed_surface_actor = None
        self._vector_actor = None
        self._centroid_actor = None
        self._overlay_actor = None
        self._empty_state_actor = None
        self._grid_actor = None
        self._grid_layout = None
        self._component_preview_actors = []
        self._component_preview_notice = None
        self._component_preview_shown = False
        self._component_preview_bounds = []
        self._component_preview_indexes = []
        self._highlight_actor = None
        self._section_plane_actor = None
        self._section_outline_actor = None

    def _update_grid(self) -> None:
        if self._plotter is None:
            return
        # PyVista draws a frame while removing, which must not bring the grid back.
        self._grid_actor = None
        self._grid_layout = None
        self._plotter.remove_bounds_axes()
        if not self._options.show_grid or self._mesh_polydata is None:
            return
        self._add_grid([3, 3, 3])

    def _add_grid(self, label_counts: list[int]) -> None:
        """Draw a new grid; an axis with a count of 0 has no labels and no title."""
        assert self._plotter is not None and self._mesh_polydata is not None
        labels: dict[str, Any] = {}
        for axis, count in zip("xyz", label_counts, strict=True):
            labels[f"n_{axis}labels"] = max(count, 2)
            labels[f"show_{axis}labels"] = count > 0
            labels[f"{axis}title"] = f"{axis.upper()} Axis" if count else " "
        self._grid_actor = None  # As above: this also removes the old grid.
        # Bind to geometry rather than the empty renderer or auxiliary actors.
        # Explicit text settings avoid theme-sized labels and VTK-version defaults.
        self._grid_actor = self._plotter.show_grid(
            mesh=self._mesh_polydata,
            # Axis labels are drawn in render-window pixels without DPI scaling.
            font_size=round(GRID_LABEL_FONT_SIZE * self._device_pixel_ratio()),
            bold=False,
            use_3d_text=False,
            **labels,
        )
        self._sync_grid_bounds()
        bounds = tuple(self._grid_actor.bounds)
        for index, axis in enumerate("xyz"):
            # The way to write the format depends on the VTK version, so change only the decimals.
            name = f"{axis}_label_format"
            decimals = axis_label_decimals(bounds[2 * index + 1] - bounds[2 * index])
            label_format = re.sub(r"\.\d+f", f".{decimals}f", getattr(self._grid_actor, name))
            setattr(self._grid_actor, name, label_format)

    def _configure_lighting(self) -> None:
        if self._plotter is None:
            return
        try:
            self._plotter.remove_all_lights()
            import pyvista as pv

            # Lights follow the camera so projection-aligned and user-orbited views keep the
            # same brightness; scene-fixed lights left back-facing views dark.
            for light in (
                pv.Light(light_type="headlight", intensity=0.8),
                pv.Light(
                    position=(-0.6, 0.8, 1.0),
                    focal_point=(0.0, 0.0, 0.0),
                    light_type="camera light",
                    intensity=0.35,
                ),
            ):
                self._plotter.add_light(light)
        except Exception:
            try:
                self._plotter.enable_lightkit()
            except Exception:
                pass

    def _shape_opacity(self) -> float:
        return 0.45 if self._options.transparent_shape else 1.0

    def _apply_display_options(self) -> None:
        if self._plotter is None or self._mesh_actor is None:
            return
        try:
            prop = self._mesh_actor.GetProperty()
        except AttributeError:
            prop = self._mesh_actor.prop
        prop.SetOpacity(self._shape_opacity())
        prop.SetEdgeVisibility(1 if self._options.mesh_edges else 0)
        prop.SetEdgeColor(0.07, 0.07, 0.07)
        self._apply_mesh_shading(prop)
        self._update_feature_edges(render=False)

    def _apply_mesh_shading(self, prop: Any | None = None) -> None:
        if self._mesh_actor is None:
            return
        if prop is None:
            try:
                prop = self._mesh_actor.GetProperty()
            except AttributeError:
                prop = self._mesh_actor.prop
        try:
            prop.SetInterpolationToPhong()
            prop.SetAmbient(0.35)
            prop.SetDiffuse(0.72)
            prop.SetSpecular(0.18)
            prop.SetSpecularPower(24)
        except AttributeError:
            pass

    def _update_feature_edges(self, *, render: bool) -> None:
        if self._plotter is None:
            return
        self._remove_actor("_feature_edges_actor")
        if self._mesh_polydata is None or not self._options.feature_edges:
            if render:
                self._plotter.render()
            return
        try:
            edges = self._mesh_polydata.extract_feature_edges(
                feature_angle=35.0,
                boundary_edges=True,
                feature_edges=True,
                manifold_edges=False,
                non_manifold_edges=True,
            )
        except Exception:
            return
        if edges.n_cells > 0:
            self._feature_edges_actor = self._plotter.add_mesh(
                edges,
                color="#1d2730",
                line_width=2.5,
                render_lines_as_tubes=True,
                opacity=0.9,
                pickable=False,
            )
        if render:
            self._plotter.render()

    def _update_base_face(self, *, render: bool) -> None:
        if self._plotter is None:
            return
        self._remove_actor("_base_face_actor")
        if self._base_face_polydata is not None and self._options.show_base_face:
            self._base_face_actor = self._plotter.add_mesh(
                self._base_face_polydata,
                color="#ffd400",
                opacity=1.0,
                smooth_shading=False,
                ambient=0.75,
                diffuse=0.25,
            )
        if render:
            self._plotter.render()

    def _update_newly_exposed_surface(self, *, render: bool) -> None:
        if self._plotter is None:
            return
        self._remove_actor("_newly_exposed_surface_actor")
        if (
            self._newly_exposed_surface_polydata is not None
            and self._options.show_newly_exposed_surface
        ):
            self._newly_exposed_surface_actor = self._plotter.add_mesh(
                self._newly_exposed_surface_polydata,
                color="#ff7a00",
                opacity=1.0,
                smooth_shading=False,
                ambient=0.75,
                diffuse=0.25,
                pickable=False,
            )
        if render:
            self._plotter.render()

    def _update_projection(self, *, align_camera: bool = False) -> None:
        if self._plotter is None or self._model is None or self._model.vertex_count == 0:
            return
        direction = self._projection_direction()
        self._remove_actor("_vector_actor")
        if self._options.show_projection_arrow and direction is not None:
            start, vector = projection_arrow_geometry(
                self._model.vertices,
                direction,
                through_point=row_centroid_point(self._row),
            )
            self._vector_actor = self._plotter.add_arrows(
                start.reshape(1, 3),
                vector.reshape(1, 3),
                color="#d04a02",
                ambient=0.45,
                diffuse=0.65,
                specular=0.1,
            )
        self._update_centroid()
        if align_camera and direction is not None:
            position, focal_point, view_up = projection_camera_geometry(
                self._model.vertices, direction
            )
            self._set_camera(position, focal_point, view_up)
        self._update_overlay()
        self._sync_grid_bounds()
        self._plotter.render()

    def _projection_direction(self) -> np.ndarray | None:
        if self._section_mode:
            return None
        if self._row is not None and self._row.direction_x is not None:
            return np.array(
                [self._row.direction_x, self._row.direction_y, self._row.direction_z], dtype=float
            )
        request = self._request
        if request is None:
            # Without a valid request there is no attitude to preview.
            return None
        if request.attitude_mode == "vector":
            try:
                return parse_vector(f"{request.vector_x},{request.vector_y},{request.vector_z}")
            except ValueError:
                # An unfinished vector has no preview; calculation validates it separately.
                return None
        if request.attitude_mode == "roll_pitch":
            orientation = Orientation(
                roll_deg=request.roll_start,
                alpha_deg=request.pitch_start,
                beta_deg=0.0,
            )
        else:
            orientation = Orientation(
                roll_deg=0.0,
                alpha_deg=request.alpha_start,
                beta_deg=request.beta_start,
            )
        return projection_direction_for_orientation(orientation)

    def _update_centroid(self) -> None:
        if self._plotter is None:
            return
        self._remove_centroid()
        if not self._options.show_centroid:
            return
        point = row_centroid_point(self._row)
        if point is None or self._model is None:
            return
        import pyvista as pv

        radius = max(float(np.ptp(self._model.vertices, axis=0).max()) * 0.025, 1.0e-6)
        marker = pv.Sphere(
            radius=radius, center=tuple(point), theta_resolution=24, phi_resolution=12
        )
        actor = self._plotter.add_mesh(
            marker,
            color="#ffd400",
            ambient=0.55,
            diffuse=0.55,
            specular=0.0,
            pickable=False,
        )
        self._centroid_actor = actor
        # The projected-area centroid usually lies inside the body and, in a projection-aligned
        # view, directly behind the arrow; draw it in a front layer so it stays visible.
        front = self._ensure_front_renderer()
        if front is not None:
            self._plotter.remove_actor(actor)
            front.AddActor(actor)

    def _ensure_front_renderer(self) -> Any | None:
        if self._plotter is None:
            return None
        try:
            render_window = self._plotter.ren_win
            camera = self._plotter.camera
        except AttributeError:
            return None
        if render_window is None:
            return None
        if self._front_renderer is None:
            from vtkmodules.vtkRenderingCore import vtkRenderer

            renderer = vtkRenderer()
            renderer.SetLayer(1)
            renderer.InteractiveOff()
            render_window.SetNumberOfLayers(max(render_window.GetNumberOfLayers(), 2))
            render_window.AddRenderer(renderer)
            self._front_renderer = renderer
        # PyVista may replace the camera object; keep the front layer on the active one.
        self._front_renderer.SetActiveCamera(camera)
        return self._front_renderer

    def _remove_centroid(self) -> None:
        actor = self._centroid_actor
        if actor is None:
            return
        if self._front_renderer is not None and self._front_renderer.HasViewProp(actor):
            self._front_renderer.RemoveActor(actor)
            self._centroid_actor = None
        else:
            self._remove_actor("_centroid_actor")

    def _overlay_content(self) -> OverlayContent:
        """Return the values for the overlay, empty when it is off."""
        if not self._options.show_overlay:
            return OverlayContent()
        section = self.section
        content = overlay_content(
            self._row,
            model=self._model,
            request=(
                section.request
                if section is not None and section.request is not None
                else self._request
            ),
            detailed=self._options.detailed_overlay,
        )
        if section is not None and section.area:
            content = replace(
                content, caption=f"Section area  ·  {section.place}", headline=section.area
            )
        if self._component_preview_pending():
            assert self._model is not None
            applied = len(self._model.selected_components) or len(self._model.component_meshes)
            # The preview shows the edited selection; the values still describe the loaded one.
            note = f"Values: applied {applied}/{len(self._model.component_meshes)} components"
            content = replace(content, note=note)
        return content

    def _update_overlay(self) -> None:
        """Rebuild the overlay panel; the caller renders."""
        if self._plotter is None:
            return
        self._remove_actor("_overlay_actor", render=False)
        view_width, view_height = self._view_size()
        layout = fit_overlay(
            self._overlay_content(),
            self.font(),
            max(view_width * _OVERLAY_MAX_WIDTH_FRACTION, _OVERLAY_MIN_WIDTH),
            view_height - 2 * OVERLAY_MARGIN,
        )
        if layout is None:
            self._set_overlay_reserve(0.0)
            return
        self._overlay_actor = self._add_panel(layout, OVERLAY_MARGIN, view_height - OVERLAY_MARGIN)
        self._set_overlay_reserve(
            overlay_reserved_fraction(
                layout.width + 2 * OVERLAY_MARGIN,
                view_width,
                limit=_OVERLAY_MAX_WIDTH_FRACTION + 0.03,
            )
        )

    def _add_panel(self, layout: OverlayLayout, left: float, top: float) -> Any:
        """Show a panel of text with its top-left corner at a point counted from the bottom."""
        assert self._plotter is not None
        ratio = self._device_pixel_ratio()
        actor = overlay_actor(draw_overlay(layout, ratio), left=left * ratio, top=top * ratio)
        self._plotter.add_actor(actor, reset_camera=False, pickable=False, render=False)
        return actor

    def _view_size(self) -> tuple[int, int]:
        """Size of the 3D render area in logical pixels, excluding the toolbar."""
        view = self._plotter if isinstance(self._plotter, QtWidgets.QWidget) else self
        return max(view.width(), 1), max(view.height(), 1)

    def _update_empty_state(self) -> None:
        if self._plotter is None:
            return
        self._remove_actor("_empty_state_actor")
        if self._model is not None:
            return
        ratio = self._device_pixel_ratio()
        view_width, view_height = self._view_size()
        actor = self._plotter.add_text(
            EMPTY_STATE_TEXT,
            position=(view_width * ratio / 2, view_height * ratio / 2),
            font_size=EMPTY_STATE_FONT_SIZE,
            color=_MUTED_TEXT_COLOR,
            shadow=False,
        )
        self._empty_state_actor = actor
        self._style_text(
            actor,
            font_size=self._text_font_size(EMPTY_STATE_FONT_SIZE),
            color=_MUTED_TEXT_COLOR,
            horizontal="center",
            vertical="center",
        )

    def _style_text(
        self,
        actor: Any,
        *,
        font_size: int,
        color: str,
        horizontal: str,
        vertical: str,
    ) -> None:
        try:
            prop = actor.GetTextProperty()
        except AttributeError:
            prop = actor.prop
        try:
            from pyvista import Color

            font_file = _ui_font_file()
            if font_file is not None:
                prop.SetFontFamily(4)  # VTK_FONT_FILE
                prop.SetFontFile(font_file)
            else:
                prop.SetFontFamilyToArial()
            prop.SetFontSize(font_size)
            prop.SetColor(Color(color).float_rgb)
            prop.SetLineSpacing(1.2)
            prop.SetJustification({"left": 0, "center": 1, "right": 2}[horizontal])
            prop.SetVerticalJustification({"bottom": 0, "center": 1, "top": 2}[vertical])
        except (AttributeError, ImportError):
            pass

    def _set_overlay_reserve(self, reserve: float) -> None:
        """Shift the scene right so geometry stays clear of the upper-left overlay."""
        previous = self._overlay_reserve
        self._overlay_reserve = reserve
        if self._plotter is None or reserve == previous:
            return
        if self._view_is_fitted():
            self._fit_scale()
            return
        camera = self._plotter.camera
        try:
            # Keep the apparent model size proportional to the free part of the view.
            camera.parallel_scale = camera.parallel_scale * (1.0 - previous) / (1.0 - reserve)
            camera.SetWindowCenter(-reserve, 0.0)
        except AttributeError:
            pass

    def _device_pixel_ratio(self) -> float:
        try:
            return max(float(self.devicePixelRatioF()), 1.0)
        except (AttributeError, RuntimeError):
            return 1.0

    def _text_font_size(self, size: int) -> int:
        """Convert logical pixels to a VTK text size, which VTK scales by the window DPI."""
        dpi = 72.0
        try:
            dpi = float(self._plotter.ren_win.GetDPI()) if self._plotter is not None else dpi
        except (AttributeError, TypeError):
            pass
        return max(round(size * self._device_pixel_ratio() * 72.0 / max(dpi, 1.0)), 1)

    def _set_camera(
        self, position: np.ndarray, focal_point: np.ndarray, view_up: np.ndarray
    ) -> None:
        if self._plotter is None:
            return
        self._plotter.camera_position = (tuple(position), tuple(focal_point), tuple(view_up))
        if self._front_renderer is not None:
            self._ensure_front_renderer()
        self._plotter.enable_parallel_projection()
        self._plotter.reset_camera()
        self._reset_scale = self._plotter.camera.parallel_scale
        self._fit_scale()
        try:
            self._plotter.reset_camera_clipping_range()
        except AttributeError:
            pass

    def _fit_scale(self) -> None:
        """Fit what is shown, the grid labels around it, and the overlay in the view."""
        assert self._plotter is not None
        camera = self._plotter.camera
        free = 1.0 - self._overlay_reserve
        # Half the height that a parallel projection shows, in model units.
        scale = self._reset_scale / (0.9 * free)
        camera.parallel_scale = scale
        try:
            camera.SetWindowCenter(-self._overlay_reserve, 0.0)
            forward = np.asarray(camera.GetDirectionOfProjection())
            up = np.asarray(camera.GetViewUp())
            distance, view_angle = camera.distance, camera.view_angle
        except AttributeError:
            self._fitted_view = None
            return
        if self._mesh_polydata is not None:
            width, height = self._view_size()
            corners = box_corners(self._shown_bounds()) - np.asarray(camera.focal_point)
            labelled = scale_with_labels(
                corners @ np.column_stack((np.cross(forward, up), up)),
                (width * free, height),
                distance * math.tan(math.radians(view_angle) / 2.0),
                _GRID_LABEL_MARGINS,
            )
            camera.parallel_scale = max(scale, labelled)
        self._fitted_view = (camera.parallel_scale, tuple(camera.focal_point))

    def _view_is_fitted(self) -> bool:
        """Whether the view still has the fitted scale, so neither zoomed nor panned."""
        if self._plotter is None or self._fitted_view is None:
            return False
        scale, focal_point = self._fitted_view
        camera = self._plotter.camera
        return math.isclose(camera.parallel_scale, scale) and np.allclose(
            camera.focal_point, focal_point, rtol=0.0, atol=1.0e-6 * scale
        )

    def _component_preview_pending(self) -> bool:
        model = self._model
        if model is None or self._component_selection is None or not model.component_meshes:
            return False
        selected, mode = self._component_selection
        count = len(model.component_meshes)
        loaded = set(model.selected_components) or set(range(1, count + 1))
        if set(selected) != loaded:
            return True
        # The mode only changes the geometry when some component is unchecked.
        return mode != model.step_component_mode and len(loaded) < count

    def _shown_bounds(self) -> tuple[float, ...]:
        """Return the bounds of the model and of the components in a preview."""
        assert self._mesh_polydata is not None
        bounds = [tuple(self._mesh_polydata.bounds)]
        if self._component_preview_shown:
            bounds.extend(self._component_preview_bounds)
        return tuple(
            function(values)
            for function, values in zip((min, max) * 3, zip(*bounds, strict=True), strict=True)
        )

    def _sync_grid_bounds(self) -> None:
        # PyVista refits the grid to every actor (including the projection arrow and
        # highlight offsets) when actors change; keep it on the geometry shown.
        if self._grid_actor is None or self._mesh_polydata is None:
            return
        shown = self._shown_bounds()
        if tuple(self._grid_actor.bounds) != shown:
            self._grid_actor.bounds = shown
            self._grid_layout = None  # Changing the bounds also remade the labels.

    def _sync_grid_labels(self) -> None:
        """Show only the grid labels that fit along each axis in the current view."""
        self._sync_grid_bounds()
        grid = self._grid_actor
        if grid is None or self._plotter is None:
            return
        camera = self._plotter.camera
        if not camera.parallel_scale > 0.0:
            return
        direction = camera.GetDirectionOfProjection()
        # A parallel projection shows twice the parallel scale over the view height.
        pixels_per_unit = self._view_size()[1] / (2.0 * camera.parallel_scale)
        # VTK sizes the labels for a perspective view from the camera's distance, so in this
        # projection they grow and shrink with the model.
        label_scale = (
            camera.distance
            * math.tan(math.radians(camera.view_angle) / 2.0)
            / camera.parallel_scale
        )
        bounds = tuple(grid.bounds)
        counts = []
        for index in range(3):
            low, high = bounds[2 * index : 2 * index + 2]
            foreshortening = math.sqrt(max(1.0 - direction[index] ** 2, 0.0))
            decimals = axis_label_decimals(high - low)
            widths = [
                label_scale * _grid_label_width(f"{value:.{decimals}f}")
                for value in (low, (low + high) / 2.0, high)
            ]
            counts.append(
                axis_label_count(
                    (high - low) * foreshortening * pixels_per_unit, foreshortening, widths
                )
            )
        # VTK leaves labels and titles missing, stale, or misplaced when an existing grid
        # changes, so make a new one. This happens as a frame starts, and does not render.
        if (bounds, counts) != self._grid_layout:
            self._add_grid(counts)
            self._grid_layout = (bounds, counts)

    def _update_component_preview(self, *, render: bool) -> None:
        if self._plotter is None:
            return
        shown = None if self._mesh_polydata is None else self._shown_bounds()
        # PyVista renders on every actor change by default; with hundreds of components
        # that queues hundreds of full renders, so render at most once at the end.
        for actor in self._component_preview_actors:
            try:
                self._plotter.remove_actor(actor, render=False)
            except Exception:
                pass
        self._component_preview_actors = []
        self._component_preview_bounds = []
        self._component_preview_indexes = []
        self._remove_actor("_component_preview_notice", render=False)
        pending = self._component_preview_pending()
        overlay_changed = pending != self._component_preview_shown
        if pending or self._component_preview_shown:
            # The loaded union and its highlights describe the applied selection only.
            for attribute in (
                "_mesh_actor",
                "_feature_edges_actor",
                "_base_face_actor",
                "_newly_exposed_surface_actor",
            ):
                actor = getattr(self, attribute)
                if actor is not None:
                    actor.SetVisibility(not pending)
        self._component_preview_shown = pending
        if pending:
            self._add_component_preview_actors()
            self._update_component_preview_notice()
        if overlay_changed and self._model is not None and self._model.vertex_count > 0:
            self._update_overlay()
        self._sync_grid_bounds()  # Fitting includes the grid.
        if shown is not None and shown != self._shown_bounds() and self._view_is_fitted():
            self.fit_view()
        if render:
            self._plotter.render()

    def _component_mesh(self, index: int) -> Any | None:
        """Display mesh of one 1-based component, built once per loaded model."""
        if self._model is None or not 1 <= index <= len(self._model.component_meshes):
            return None
        if index not in self._component_polydata:
            import pyvista as pv

            vertices, faces = self._model.component_meshes[index - 1]
            if faces.size == 0:
                self._component_polydata[index] = None
            else:
                cells = np.column_stack([np.full(faces.shape[0], 3, dtype=np.int64), faces]).ravel()
                self._component_polydata[index] = pv.PolyData(vertices, cells)
        return self._component_polydata[index]

    def _add_component_preview_actors(self) -> None:
        assert self._plotter is not None and self._model is not None
        assert self._component_selection is not None
        selected, mode = self._component_selection
        chosen = set(selected)
        for index in range(1, len(self._model.component_meshes) + 1):
            polydata = self._component_mesh(index)
            if polydata is None:
                continue
            self._component_preview_bounds.append(tuple(polydata.bounds))
            if index in chosen:
                # No mesh edges: these coarse display meshes are not the measured mesh.
                style: dict[str, Any] = {
                    "color": MODEL_COLOR,
                    "opacity": self._shape_opacity(),
                    "ambient": 0.35,
                    "diffuse": 0.72,
                    "specular": 0.18,
                    "specular_power": 24,
                }
            elif mode == "subtract":
                style = {
                    "color": SUBTRACTED_COMPONENT_COLOR,
                    "opacity": SUBTRACTED_COMPONENT_OPACITY,
                }
            else:
                style = {"color": EXCLUDED_COMPONENT_COLOR, "opacity": EXCLUDED_COMPONENT_OPACITY}
            self._component_preview_actors.append(
                self._plotter.add_mesh(
                    polydata,
                    smooth_shading=True,
                    split_sharp_edges=True,
                    render=False,
                    **style,
                )
            )
            self._component_preview_indexes.append(index)

    def _update_component_preview_notice(self) -> None:
        if self._plotter is None:
            return
        self._remove_actor("_component_preview_notice", render=False)
        view_width, _ = self._view_size()
        lines = self._component_preview_notice_text().splitlines()
        layout = fit_overlay(
            OverlayContent(rows=tuple((line, "") for line in lines)),
            self.font(),
            view_width - 2 * OVERLAY_MARGIN,
            math.inf,
        )
        if layout is None:
            return
        self._component_preview_notice = self._add_panel(
            layout, (view_width - layout.width) / 2, OVERLAY_MARGIN + layout.height
        )

    def _component_preview_notice_text(self) -> str:
        selection = self._component_selection
        subtract = (
            selection is not None
            and selection[1] == "subtract"
            and self._model is not None
            and len(selection[0]) < len(self._model.component_meshes)
        )
        text = COMPONENT_SUBTRACT_PREVIEW_TEXT if subtract else COMPONENT_PREVIEW_TEXT
        if self._options.mesh_edges:
            text += f"\n{COMPONENT_PREVIEW_MESH_EDGES_TEXT}"
        return text

    def _update_highlight(self, *, render: bool) -> None:
        if self._plotter is None:
            return
        self._remove_highlight()
        index = self._highlighted_component
        polydata = None if index is None else self._component_mesh(index)
        if polydata is not None:
            actor = self._plotter.add_mesh(
                polydata,
                color=HIGHLIGHT_COMPONENT_COLOR,
                opacity=HIGHLIGHT_COMPONENT_OPACITY,
                ambient=0.6,
                diffuse=0.5,
                pickable=False,
                render=False,
            )
            self._highlight_actor = actor
            # Draw above the model so a component inside or behind others is still found.
            front = self._ensure_front_renderer()
            if front is not None:
                self._plotter.remove_actor(actor, render=False)
                front.AddActor(actor)
        self._sync_grid_bounds()
        if render:
            self._plotter.render()

    def _remove_highlight(self) -> None:
        actor = self._highlight_actor
        if actor is None:
            return
        self._highlight_actor = None
        if self._front_renderer is not None and self._front_renderer.HasViewProp(actor):
            self._front_renderer.RemoveActor(actor)
        elif self._plotter is not None:
            try:
                self._plotter.remove_actor(actor, render=False)
            except Exception:
                pass

    def _on_double_click(self) -> None:
        if self._plotter is None:
            return
        position = getattr(self._plotter, "click_position", None)
        if position is None:
            return
        index = self.component_at(position)
        if index is not None:
            self.component_toggle_requested.emit(index)

    def component_at(self, position: tuple[float, float]) -> int | None:
        """Return the 1-based component under a display position, or None."""
        if self._plotter is None or self._model is None or not self._model.component_meshes:
            return None
        from vtkmodules.vtkRenderingCore import vtkCellPicker

        picker = vtkCellPicker()
        picker.SetTolerance(0.0005)
        # Auxiliary actors, such as the projection arrow, are not components.
        picker.PickFromListOn()
        actors = [self._mesh_actor]
        if self._component_preview_shown:
            actors = self._component_preview_actors
        for candidate in actors:
            if candidate is not None:
                picker.AddPickList(candidate)
        if not picker.Pick(float(position[0]), float(position[1]), 0.0, self._plotter.renderer):
            return None
        actor = picker.GetActor()
        for preview_actor, index in zip(
            self._component_preview_actors, self._component_preview_indexes, strict=True
        ):
            if actor is preview_actor:
                return index
        return self._nearest_component(np.asarray(picker.GetPickPosition(), dtype=float))

    def _nearest_component(self, point: np.ndarray) -> int | None:
        """Component whose display mesh is closest to a point on the loaded model surface."""
        assert self._model is not None
        best_index: int | None = None
        best_distance = float("inf")
        candidates: list[tuple[float, int]] = []
        for index in range(1, len(self._model.component_meshes) + 1):
            # An applied filter cannot show excluded components, even where their
            # surfaces coincide. Subtraction retains cutters as possible cut surfaces.
            if (
                self._model.step_component_mode != "subtract"
                and self._model.selected_components
                and index not in self._model.selected_components
            ):
                continue
            vertices, faces = self._model.component_meshes[index - 1]
            if faces.size == 0 or len(vertices) == 0:
                continue
            gap = np.maximum(
                0.0, np.maximum(vertices.min(axis=0) - point, point - vertices.max(axis=0))
            )
            candidates.append((float(np.linalg.norm(gap)), index))
        for box_distance, index in sorted(candidates):
            if box_distance > best_distance:
                break
            polydata = self._component_mesh(index)
            if polydata is None:
                continue
            _, closest = polydata.find_closest_cell(point, return_closest_point=True)
            distance = float(np.linalg.norm(np.asarray(closest) - point))
            if distance < best_distance:
                best_index, best_distance = index, distance
        return best_index

    def _update_section(self, *, render: bool) -> None:
        if self._plotter is None:
            return
        self._remove_actor("_section_plane_actor", render=False)
        self._remove_section_outline()
        section = self.section
        if section is None or self._model is None or self._model.vertex_count == 0:
            if render:
                self._plotter.render()
            return
        import pyvista as pv

        corners = section_plane_corners(
            self._model.vertices, section.direction, section.x0, axes=section.axes
        )
        plane = pv.PolyData(corners, np.array([4, 0, 1, 2, 3]))
        self._section_plane_actor = self._plotter.add_mesh(
            plane,
            color="#2f78c4",
            opacity=0.18,
            smooth_shading=False,
            ambient=0.8,
            diffuse=0.2,
            pickable=False,
        )
        if section.loops:
            points = np.vstack(section.loops)
            lines: list[int] = []
            offset = 0
            for loop in section.loops:
                count = loop.shape[0]
                lines.extend([count, *range(offset, offset + count)])
                offset += count
            outline = pv.PolyData(points, lines=np.asarray(lines))
            actor = self._plotter.add_mesh(
                outline,
                color="#e0306b",
                line_width=3.0,
                render_lines_as_tubes=True,
                pickable=False,
            )
            self._section_outline_actor = actor
            # The outline lies on the surface; draw it in front so it is never hidden.
            front = self._ensure_front_renderer()
            if front is not None:
                self._plotter.remove_actor(actor)
                front.AddActor(actor)
        if render:
            self._plotter.render()

    def _remove_section_outline(self) -> None:
        actor = self._section_outline_actor
        if actor is None:
            return
        if self._front_renderer is not None and self._front_renderer.HasViewProp(actor):
            self._front_renderer.RemoveActor(actor)
            self._section_outline_actor = None
        else:
            self._remove_actor("_section_outline_actor", render=False)

    def _remove_actor(self, attribute: str, *, render: bool = True) -> None:
        if self._plotter is None:
            return
        actor = getattr(self, attribute)
        if actor is not None:
            try:
                self._plotter.remove_actor(actor, render=render)
            except Exception:
                pass
            setattr(self, attribute, None)
