from __future__ import annotations

import sys
import tempfile
from contextlib import ExitStack
from importlib import resources
from pathlib import Path
from typing import Any

from cadmetrics.docs_site import build_documentation_site
from cadmetrics.samples import samples_dir

try:
    from PySide6 import QtCore as _QtCore
    from PySide6 import QtGui as _QtGui
    from PySide6 import QtWidgets as _QtWidgets
except ImportError:  # pragma: no cover - entry point without GUI extra
    _QtCore = None  # type: ignore[assignment]
    _QtGui = None  # type: ignore[assignment]
    _QtWidgets = None  # type: ignore[assignment]

QtCore: Any = _QtCore
QtGui: Any = _QtGui
QtWidgets: Any = _QtWidgets


class MissingGuiDependency(RuntimeError):
    pass


def main() -> None:
    if QtWidgets is None:
        raise MissingGuiDependency(
            "PySide6 GUI dependencies are not installed. Run: uv sync --extra gui"
        )
    app = QtWidgets.QApplication(sys.argv)
    window = MainWindow()
    window.resize(1320, 820)
    window.show()
    raise SystemExit(app.exec())


if QtWidgets is not None:
    from cadmetrics.gui.calculation_controller import CalculationController
    from cadmetrics.gui.control_panel import ControlPanel
    from cadmetrics.gui.gui_types import OperationState, SectionDisplay
    from cadmetrics.gui.jobs import AnalysisMode, CalculationRequest
    from cadmetrics.gui.results_panel import ResultsPanel
    from cadmetrics.gui.sections_panel import SectionsPanel
    from cadmetrics.sections import (
        CrossSectionResult,
        SectionMesh,
        SectionRow,
        cut_direction,
        prepare_section_mesh,
        section_outline,
    )
    from cadmetrics.gui.styles import application_stylesheet
    from cadmetrics.gui.viewer import ModelViewer
    from cadmetrics.types import MeasurementRow, ModelData

    MODEL_FILE_SUFFIXES = frozenset({".stl", ".step", ".stp"})

    class MainWindow(QtWidgets.QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("cadmetrics")
            self.setAcceptDrops(True)
            # Current inputs, and the inputs that produced the rows in the results panel.
            self._request: CalculationRequest | None = None
            self._results_request: CalculationRequest | None = None
            self._section_results_request: CalculationRequest | None = None
            # Model and its prepared slicing mesh, for drawing section outlines.
            self._section_mesh: tuple[ModelData, tuple[float, float], SectionMesh] | None = None
            # The model the projection rows were calculated on. Calculating the other
            # analysis can reload the model while these rows are kept.
            self._results_model: ModelData | None = None
            self._running_analysis: AnalysisMode = "projection"
            self._calculation_running = False
            self._close_when_idle = False
            self._documentation_resources = ExitStack()
            self._documentation_tempdir: tempfile.TemporaryDirectory[str] | None = None
            self._documentation_index: Path | None = None
            self.controller = CalculationController(self)
            self.controls = ControlPanel(self)
            self.viewer = ModelViewer(self)
            self.results = ResultsPanel(self)
            self.sections = SectionsPanel(self)
            self._build_ui()
            self._build_menu()
            self._connect_components()
            self._on_state_changed(OperationState.IDLE)

        def _build_ui(self) -> None:
            self.setStyleSheet(application_stylesheet())
            root = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
            self.setCentralWidget(root)
            root.addWidget(self.controls)
            right = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
            right.addWidget(self.viewer)
            self.results_stack = QtWidgets.QStackedWidget()
            self.results_stack.addWidget(self.results)
            self.results_stack.addWidget(self.sections)
            right.addWidget(self.results_stack)
            # The results area gets enough height for the Sections chart and its banners.
            right.setSizes([480, 340])
            root.addWidget(right)
            root.setSizes([440, 880])

            self.status = QtWidgets.QLabel("Ready")
            self.progress_bar = QtWidgets.QProgressBar()
            self.progress_bar.setRange(0, 1)
            self.progress_bar.setValue(0)
            self.progress_bar.setFixedWidth(180)
            self.progress_bar.setTextVisible(False)
            # Shown only while an operation runs; the status text reports the outcome.
            self.progress_bar.setVisible(False)
            status_bar = QtWidgets.QStatusBar()
            status_bar.addWidget(self.status, 1)
            status_bar.addPermanentWidget(self.progress_bar)
            self.setStatusBar(status_bar)

        def _build_menu(self) -> None:
            file_menu = self.menuBar().addMenu("File")
            self.open_action = QtGui.QAction("Open…", self)
            self.open_action.setShortcut(QtGui.QKeySequence.StandardKey.Open)
            self.open_action.triggered.connect(self._open_file)
            self.open_sample_action = QtGui.QAction("Open Sample…", self)
            self.open_sample_action.triggered.connect(self._open_sample)
            self.reload_action = QtGui.QAction("Reload", self)
            self.reload_action.setShortcut(QtGui.QKeySequence("Ctrl+Shift+R"))
            self.reload_action.setToolTip("Read the model files again from disk.")
            self.reload_action.triggered.connect(self._reload_model)
            self.run_action = QtGui.QAction("Run Sweep", self)
            # Qt maps Ctrl to Command on macOS.
            self.run_action.setShortcut(QtGui.QKeySequence("Ctrl+R"))
            self.run_action.triggered.connect(self._run_sweep)
            self.save_csv_action = QtGui.QAction("Save CSV…", self)
            self.save_csv_action.setShortcut(QtGui.QKeySequence.StandardKey.Save)
            self.save_csv_action.triggered.connect(self._save_csv)
            self.cancel_action = QtGui.QAction("Cancel", self)
            self.cancel_action.setShortcut(QtGui.QKeySequence("Ctrl+."))
            self.cancel_action.triggered.connect(self.controller.cancel)
            self.save_image_action = QtGui.QAction("Save View Image…", self)
            self.save_image_action.setShortcut(QtGui.QKeySequence("Ctrl+Shift+S"))
            self.save_image_action.triggered.connect(self.viewer.choose_and_save_image)
            self.save_image_action.setEnabled(False)
            file_menu.addAction(self.open_action)
            file_menu.addAction(self.open_sample_action)
            file_menu.addAction(self.reload_action)
            file_menu.addSeparator()
            file_menu.addAction(self.run_action)
            file_menu.addAction(self.cancel_action)
            file_menu.addSeparator()
            file_menu.addAction(self.save_csv_action)
            file_menu.addAction(self.save_image_action)

            help_menu = self.menuBar().addMenu("Help")
            documentation_action = QtGui.QAction("Documentation", self)
            documentation_action.triggered.connect(self._show_documentation)
            help_menu.addAction(documentation_action)

        def _connect_components(self) -> None:
            self.controls.calculation_requested.connect(self._calculate)
            self.controls.model_reload_requested.connect(self._load_model)
            self.controls.cancel_requested.connect(self.controller.cancel)
            self.controls.viewer_options_changed.connect(self.viewer.set_options)
            self.controls.request_changed.connect(self._preview_request)
            self.controls.component_selection_changed.connect(self.viewer.set_component_selection)
            self.controls.component_hovered.connect(self.viewer.set_highlighted_component)
            self.viewer.component_toggle_requested.connect(self.controls.toggle_component)
            self.controls.error.connect(self._show_error)
            self.viewer.base_face_available.connect(self._set_base_face_available)
            self.viewer.newly_exposed_surface_available.connect(
                self._set_newly_exposed_surface_available
            )
            self.viewer.error.connect(self._show_error)
            self.viewer.message.connect(self.status.setText)
            self.results.selected_row_changed.connect(self._show_result)
            self.results.rows_changed.connect(self._sync_actions)
            self.results.error.connect(self._show_error)
            self.results.message.connect(self.status.setText)
            self.sections.selected_row_changed.connect(self._show_section)
            self.sections.rows_changed.connect(self._sync_actions)
            self.sections.error.connect(self._show_error)
            self.sections.message.connect(self.status.setText)
            self.controls.analysis_changed.connect(self._on_analysis_changed)
            self.controller.sections_ready.connect(self._on_sections_ready)
            self.controller.model_loaded.connect(self._on_model_loaded)
            self.controller.rows_appended.connect(self._on_rows_appended)
            self.controller.results_ready.connect(self._on_results_ready)
            self.controller.progress.connect(self._on_progress)
            self.controller.state_changed.connect(self._on_state_changed)
            self.controller.failed.connect(self._on_failed)
            self.controller.cancelled.connect(self._on_cancelled)
            self.controller.message.connect(self.status.setText)
            self.controller.shutdown_ready.connect(self._finish_close)

        @QtCore.Slot(object)
        def _calculate(self, request: CalculationRequest) -> None:
            self._running_analysis = request.analysis
            if request.analysis == "sections":
                self._request = request
                self._invalidate_section_results()
                self._section_results_request = request
                self.viewer.set_request(request)
                self._calculation_running = True
                self.controller.calculate(request)
                return
            self._request = request
            self._invalidate_results()
            self._results_request = request
            self.results.set_protected_paths(_request_paths(request))
            self.results.set_attitude_mode(request.attitude_mode)
            self.viewer.set_request(request)
            self._calculation_running = True
            self.controller.calculate(request)

        @QtCore.Slot(object)
        def _load_model(self, request: CalculationRequest) -> None:
            self._request = request
            self._invalidate_results()
            self._invalidate_section_results()
            self.viewer.set_request(request)
            self.controller.load_only(request)

        def _reload_model(self) -> None:
            """Read the model files again, even when they look unchanged on disk."""
            if self.controller.state is not OperationState.IDLE:
                return
            if not self.controls.can_reload_model():
                return
            try:
                request = self.controls.request()
            except Exception as exc:
                self._show_error(str(exc))
                return
            self.controls.mark_model_changes_applied()
            self._request = request
            self._invalidate_results()
            self._invalidate_section_results()
            self.viewer.set_request(request)
            self.controller.load_only(request, force=True)

        @QtCore.Slot(object)
        def _preview_request(self, request: CalculationRequest | None) -> None:
            if request != self._request:
                self._request = request
                self._sync_stale_results()
            self.viewer.set_request(request)
            self._sync_actions()

        @QtCore.Slot(object)
        def _on_model_loaded(self, model: ModelData) -> None:
            self.controls.set_model(model)
            self.viewer.set_model(model)
            self.viewer.set_request(self._request)
            self.save_image_action.setEnabled(True)
            self.status.setText("Model loaded")

        @QtCore.Slot(list)
        def _on_rows_appended(self, rows: list[MeasurementRow]) -> None:
            self._results_model = self.controller.model
            self.results.append_rows(rows)

        @QtCore.Slot(list)
        def _on_results_ready(self, rows: list[MeasurementRow]) -> None:
            self._calculation_running = False
            self._results_model = self.controller.model
            if self._results_request is None:
                self._results_request = self._request
            protected_paths = (
                _request_paths(self._results_request) if self._results_request is not None else ()
            )
            streamed = self.results.rows
            if len(streamed) != len(rows) or any(
                left is not right for left, right in zip(streamed, rows, strict=True)
            ):
                self.results.set_rows(rows, protected_paths=protected_paths)
            else:
                self.results.set_protected_paths(protected_paths)
            if not self.results.has_selection():
                self.results.select_last_row()
            self.progress_bar.setRange(0, max(len(rows), 1))
            self.progress_bar.setValue(len(rows))
            self.status.setText(f"Done: {len(rows):,} row(s)")
            # Inputs edited while the sweep was running make the new rows stale at once.
            self._sync_stale_results()

        @QtCore.Slot(object)
        def _on_sections_ready(self, result: CrossSectionResult) -> None:
            self._calculation_running = False
            if self._section_results_request is None:
                self._section_results_request = self._request
            request = self._section_results_request
            self.sections.set_result(
                result, protected_paths=_request_paths(request) if request is not None else ()
            )
            self.sections.select_max_area()
            total = len(self.sections.rows)
            self.progress_bar.setRange(0, max(total, 1))
            self.progress_bar.setValue(total)
            self.status.setText(f"Done: {total:,} section(s)")
            self._sync_stale_results()

        @QtCore.Slot(object)
        def _show_section(self, row: SectionRow) -> None:
            result = self.sections.result
            if result is None or self.controls.analysis_mode != "sections":
                return
            model = result.model
            if model is not self.controller.model:
                self._hide_reloaded_result("sections")
                return
            mesh = self._section_mesh
            if mesh is None or mesh[0] is not model or mesh[1] != (row.alpha_deg, row.beta_deg):
                mesh = (
                    model,
                    (row.alpha_deg, row.beta_deg),
                    prepare_section_mesh(model, alpha_deg=row.alpha_deg, beta_deg=row.beta_deg),
                )
                self._section_mesh = mesh
            try:
                loops = section_outline(
                    mesh[2],
                    mach=row.mach,
                    theta_deg=row.theta_deg,
                    x0=row.x,
                    alpha_deg=row.alpha_deg,
                    beta_deg=row.beta_deg,
                )
            except Exception as exc:
                self._show_error(str(exc))
                return
            unit = row.output_unit
            place = f"Section x {row.x:.6g} {unit}"
            flow = []
            if row.theta_deg is not None:
                flow.append(f"Mach {row.mach:g}, θ {row.theta_deg:g}°")
            if row.alpha_deg or row.beta_deg:
                flow.append(f"α {row.alpha_deg:g}°, β {row.beta_deg:g}°")
            if flow:
                place += "  ·  " + ", ".join(flow)
            direction = cut_direction(row.mach, row.theta_deg)
            self.viewer.set_section(
                SectionDisplay(
                    loops=tuple(loops),
                    direction=(float(direction[0]), float(direction[1]), float(direction[2])),
                    x0=row.x,
                    overlay_lines=(place, f"Section area  {row.area:.6g} {unit}²"),
                    axes=mesh[2].axes,
                    request=self._section_results_request,
                )
            )

        @QtCore.Slot(str)
        def _on_analysis_changed(self, mode: str) -> None:
            sections = mode == "sections"
            self.results_stack.setCurrentWidget(self.sections if sections else self.results)
            self.viewer.set_section_mode(sections)
            if sections:
                self.viewer.set_result(None, self._request)
                section = self.sections.selected_row()
                if section is not None:
                    self._show_section(section)
            else:
                row = self.results.selected_row()
                if row is not None:
                    self._show_result(row)
            self._sync_actions()

        @QtCore.Slot()
        def _on_cancelled(self) -> None:
            self._calculation_running = False
            if self._running_analysis == "sections":
                self.status.setText("Cancelled")
                self._sync_stale_results()
                return
            count = len(self.results.rows)
            self.status.setText(
                f"Cancelled: kept {count:,} completed row(s)" if count else "Cancelled"
            )
            self._sync_stale_results()

        @QtCore.Slot(str)
        def _on_failed(self, message: str) -> None:
            self._calculation_running = False
            self._sync_stale_results()
            self._show_error(message)

        @QtCore.Slot(object)
        def _show_result(self, row: MeasurementRow) -> None:
            if self._results_model is not self.controller.model:
                self._hide_reloaded_result("results")
                return
            # Rows always render with the request that produced them, even when stale.
            self.viewer.set_result(
                row,
                self._results_request,
                align_camera=getattr(self.viewer, "auto_align_enabled", True),
            )

        def _hide_reloaded_result(self, kind: str) -> None:
            # The shown model was reloaded with other units, components, or axes, so the
            # result would be drawn at the wrong place or scale.
            if kind == "sections":
                self.viewer.set_section(None)
            else:
                self.viewer.set_result(None, self._request)
            self.status.setText(
                f"The model changed after these {kind}: run again to show them in 3D"
            )

        @QtCore.Slot(int, int, str)
        def _on_progress(self, index: int, total: int, description: str) -> None:
            # Progress text lives next to Cancel in the action bar; the status bar keeps
            # only the progress bar so the same message is not shown twice.
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(index)
            if self._running_analysis == "sections":
                self.controls.set_operation_message(f"Section {index:,} of {total:,}")
                return
            self.controls.set_operation_message(f"Sweep {index:,} of {total:,} · {description}")

        @QtCore.Slot(object)
        def _on_state_changed(self, state: OperationState) -> None:
            self.controls.set_busy(state)
            busy = state is not OperationState.IDLE
            self.progress_bar.setVisible(busy)
            loading_only = state is OperationState.LOADING and not self._calculation_running
            self.results.set_busy(busy, title="Loading model…" if loading_only else "Calculating…")
            self.sections.set_busy(busy, title="Loading model…" if loading_only else "Calculating…")
            if state is OperationState.LOADING:
                self.progress_bar.setRange(0, 0)
                self.status.setText("Loading model")
            elif state is OperationState.CALCULATING:
                self.progress_bar.setRange(0, 0)
                self.status.setText("Calculating")
            elif state is OperationState.CANCELLING:
                self.status.setText("Finishing the current geometry operation")
            elif state is OperationState.IDLE:
                self._calculation_running = False
                if self.progress_bar.maximum() == 0:
                    self.progress_bar.setRange(0, 1)
                    self.progress_bar.setValue(0)
            self._sync_actions()

        @QtCore.Slot()
        def _sync_actions(self) -> None:
            idle = self.controller.state is OperationState.IDLE
            self.open_action.setEnabled(idle)
            self.open_sample_action.setEnabled(idle)
            self.reload_action.setEnabled(idle and self.controls.can_reload_model())
            self.run_action.setEnabled(idle)
            self.cancel_action.setEnabled(self.controller.state is OperationState.CALCULATING)
            sections = self.controls.analysis_mode == "sections"
            self.run_action.setText("Run Sections" if sections else "Run Sweep")
            panel = self.sections if sections else self.results
            self.save_csv_action.setEnabled(panel.can_save)

        def _open_file(self) -> None:
            if self.controls.browse_button.isEnabled():
                self.controls.browse_button.click()

        def _open_sample(self) -> None:
            try:
                directory = samples_dir()
            except FileNotFoundError as exc:
                QtWidgets.QMessageBox.warning(self, "Open Sample", str(exc))
                return
            names, _ = QtWidgets.QFileDialog.getOpenFileNames(
                self,
                "Open sample file(s)",
                str(directory),
                "CAD Files (*.stl *.step *.stp);;All Files (*)",
            )
            self.load_dropped_files(tuple(Path(name) for name in names))

        def _run_sweep(self) -> None:
            if self.controls.run_button.isEnabled():
                self.controls.run_button.click()

        def _save_csv(self) -> None:
            panel = self.sections if self.controls.analysis_mode == "sections" else self.results
            if panel.can_save:
                panel.choose_csv_path()

        def load_dropped_files(self, paths: tuple[Path, ...]) -> bool:
            if not paths or self.controller.state is not OperationState.IDLE:
                return False
            self.controls.set_file_paths(paths)
            # ControlPanel has no public "load these files" API, and control_panel.py is
            # owned elsewhere. Reuse the exact steps of its Browse handler: reset the
            # component filter for the new files, then emit model_reload_requested.
            self.controls._clear_components()
            self.controls._apply_advanced_settings()
            return True

        def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:  # noqa: N802
            self._accept_model_drag(event)

        def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:  # noqa: N802
            self._accept_model_drag(event)

        def _accept_model_drag(self, event: QtGui.QDragMoveEvent) -> None:
            if _dropped_model_paths(event.mimeData()) and (
                self.controller.state is OperationState.IDLE
            ):
                event.acceptProposedAction()
            else:
                event.ignore()

        def dropEvent(self, event: QtGui.QDropEvent) -> None:  # noqa: N802
            if self.load_dropped_files(_dropped_model_paths(event.mimeData())):
                event.acceptProposedAction()
            else:
                event.ignore()

        @QtCore.Slot(bool)
        def _set_base_face_available(self, available: bool) -> None:
            self.controls.show_base_face.setEnabled(available)
            self.controls.show_base_face.setToolTip(
                "Highlight the Xmax base face." if available else "No Xmax base face found."
            )
            if not available:
                self.controls.show_base_face.setChecked(False)

        @QtCore.Slot(bool)
        def _set_newly_exposed_surface_available(self, available: bool) -> None:
            checkbox = self.controls.show_newly_exposed_surface
            was_available = checkbox.isEnabled()
            checkbox.setEnabled(available)
            checkbox.setToolTip(
                "Highlight surfaces newly exposed by subtraction."
                if available
                else "No newly exposed subtraction surfaces found."
            )
            if not available:
                checkbox.setChecked(False)
            elif not was_available:
                # A subtraction that newly exposes surfaces highlights them at once.
                checkbox.setChecked(True)

        def _show_documentation(self) -> None:
            if self._documentation_index is None:
                try:
                    self._documentation_index, self._documentation_tempdir = (
                        _documentation_site_index(self._documentation_resources)
                    )
                except Exception as exc:
                    self._show_error(str(exc))
                    return
            url = QtCore.QUrl.fromLocalFile(str(self._documentation_index))
            if not QtGui.QDesktopServices.openUrl(url):
                self._show_error("Could not open the documentation site in the default browser.")

        @QtCore.Slot(str)
        def _show_error(self, message: str) -> None:
            self.status.setText(f"Error: {message}")
            QtWidgets.QMessageBox.critical(self, "cadmetrics error", message)

        def _invalidate_results(self) -> None:
            self.results.clear()
            self._results_request = None
            self._results_model = None
            self.viewer.set_result(None, self._request)
            self.progress_bar.setRange(0, 1)
            self.progress_bar.setValue(0)

        def _invalidate_section_results(self) -> None:
            self.sections.clear()
            self._section_results_request = None
            if self.controls.analysis_mode == "sections":
                self.viewer.set_section(None)

        def _sync_stale_results(self) -> None:
            if self._calculation_running:
                return
            self._sync_stale_sections()
            if not self.results.rows:
                return
            model_changed = (
                self._results_model is not None
                and self.controller.model is not None
                and self._results_model is not self.controller.model
            )
            stale = model_changed or _inputs(self._request, "projection") != _inputs(
                self._results_request, "projection"
            )
            was_stale = self.results.is_stale
            self.results.mark_stale(stale)
            if self.controls.analysis_mode != "projection":
                return
            if stale and not was_stale:
                # The preview follows the edited inputs; stale rows re-render with their
                # own request only when the user selects one.
                self.viewer.set_result(None, self._request)
                self.status.setText("Inputs changed: results are out of date")
            elif was_stale and not stale:
                self.status.setText(f"Inputs match the results: {len(self.results.rows):,} row(s)")

        def _sync_stale_sections(self) -> None:
            if not self.sections.rows:
                return
            model_changed = (
                self.sections.result is not None
                and self.controller.model is not None
                and self.sections.result.model is not self.controller.model
            )
            stale = model_changed or _inputs(self._request, "sections") != _inputs(
                self._section_results_request, "sections"
            )
            was_stale = self.sections.is_stale
            self.sections.mark_stale(stale)
            if self.controls.analysis_mode != "sections":
                return
            if stale and not was_stale:
                self.viewer.set_section(None)
                self.status.setText("Inputs changed: sections are out of date")
            elif was_stale and not stale:
                self.status.setText("Inputs match the sections")

        def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802
            if self.controller.state is not OperationState.IDLE:
                self._close_when_idle = True
                previous_state = self.controller.state
                self.controller.shutdown()
                if previous_state is OperationState.LOADING:
                    self.status.setText(
                        "Waiting for the current geometry operation to finish before exit"
                    )
                else:
                    self.status.setText("Stopping after the current sweep case before exit")
                event.ignore()
                return
            self._documentation_resources.close()
            event.accept()

        @QtCore.Slot()
        def _finish_close(self) -> None:
            if self._close_when_idle:
                self._close_when_idle = False
                self.close()

    def _inputs(
        request: CalculationRequest | None, analysis: AnalysisMode
    ) -> CalculationRequest | None:
        """The parts of a request that change one analysis's results."""
        if request is None:
            return None
        return request.section_inputs() if analysis == "sections" else request.projection_inputs()

    def _request_paths(request: CalculationRequest) -> tuple[Path, ...]:
        return request.file if isinstance(request.file, tuple) else (request.file,)

    def _dropped_model_paths(mime_data: QtCore.QMimeData | None) -> tuple[Path, ...]:
        if mime_data is None or not mime_data.hasUrls():
            return ()
        paths = tuple(Path(url.toLocalFile()) for url in mime_data.urls() if url.isLocalFile())
        if not paths or any(path.suffix.lower() not in MODEL_FILE_SUFFIXES for path in paths):
            return ()
        return paths

else:
    MainWindow = object  # type: ignore[misc,assignment]


def _documentation_site_index(
    stack: ExitStack,
) -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    source_file = Path(__file__).resolve()
    for parent in source_file.parents:
        if (parent / "README.md").is_file() and (parent / "docs").is_dir():
            temporary = tempfile.TemporaryDirectory(prefix="cadmetrics-docs-")
            site_dir = Path(temporary.name) / "site"
            build_documentation_site(parent, site_dir)
            return site_dir / "index.html", temporary

    packaged = resources.files("cadmetrics").joinpath("_docs_site")
    try:
        site_dir = stack.enter_context(resources.as_file(packaged))
    except (FileNotFoundError, ModuleNotFoundError) as exc:
        raise RuntimeError("Bundled cadmetrics documentation site was not found.") from exc
    index = Path(site_dir) / "index.html"
    if not index.is_file():
        raise RuntimeError("Bundled cadmetrics documentation index was not found.")
    return index, None


if __name__ == "__main__":
    main()
