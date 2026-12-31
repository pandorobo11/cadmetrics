from __future__ import annotations

import re
import textwrap
from collections.abc import Sequence
from pathlib import Path

from cadmetrics.gui.gui_types import OverlayContent
from cadmetrics.gui.jobs import CalculationRequest
from cadmetrics.types import MeasurementRow, ModelData


def format_cell(value: object) -> str:
    """Format a result-table cell; floats use 6 significant digits (CSV keeps full precision)."""
    if value is None:
        return ""
    if isinstance(value, float):
        # Adding 0.0 turns -0.0 into 0.0 so the table does not show "-0".
        return f"{value + 0.0:.6g}"
    return str(value)


def wrap_tooltip(text: str) -> str:
    """Break a long tooltip into lines; Qt shows plain text on one line however long it is."""
    return "\n".join(
        textwrap.fill(line, width=80, break_long_words=False, break_on_hyphens=False)
        for line in text.splitlines()
    )


def format_file_selection(paths: tuple[Path, ...]) -> str:
    if not paths:
        return ""
    if len(paths) == 1:
        return str(paths[0])
    return f"{paths[0].name} + {len(paths) - 1} more"


def format_model_file_label(path: Path) -> str:
    parts = [part.strip() for part in str(path).split(";") if part.strip()]
    if len(parts) <= 1:
        return path.name
    names = [Path(part).name for part in parts]
    if len(names) <= 3:
        return " + ".join(names)
    return f"{names[0]} + {len(names) - 1} more"


def default_export_path(model_paths: Sequence[str | Path], name: str) -> str:
    """Suggest ``<stem>_<name>`` next to the first model file, else ``cadmetrics_<name>``.

    A combined model path such as ``a.step;b.step`` names the first file.
    """
    for raw in model_paths:
        first = next((part.strip() for part in str(raw).split(";") if part.strip()), "")
        path = Path(first)
        if first and path.stem:
            return str(path.with_name(f"{path.stem}_{name}"))
    return f"cadmetrics_{name}"


def component_display_groups(
    component_names: tuple[str, ...],
    *,
    grouped: bool,
) -> list[tuple[str | None, list[tuple[int, str]]]]:
    if not grouped:
        return [(None, list(enumerate(component_names, start=1)))]
    groups: list[tuple[str | None, list[tuple[int, str]]]] = []
    group_index_by_name: dict[str | None, int] = {}
    for index, full_name in enumerate(component_names, start=1):
        group_name, component_name = (
            full_name.split(": ", 1) if ": " in full_name else (None, full_name)
        )
        if group_name not in group_index_by_name:
            group_index_by_name[group_name] = len(groups)
            groups.append((group_name, []))
        groups[group_index_by_name[group_name]][1].append((index, component_name))
    return groups


def overlay_content(
    row: MeasurementRow | None,
    *,
    model: ModelData | None,
    request: CalculationRequest | None,
    detailed: bool = False,
) -> OverlayContent:
    """Describe the selected result and the model for the panel in the 3D view."""
    # The details belong to the result; the short form shows the model as it is loaded.
    source = (row or model) if detailed else (model or row)
    if source is None:
        return OverlayContent()
    unit = source.output_unit
    path = source.path if isinstance(source, ModelData) else Path(source.file)
    rows = [("File", format_model_file_label(path))]
    if model is not None:
        rows.append(("Format", _format_name(model)))
    rows.append(("Surface area", metric_with_unit(source.surface_area, f"{unit}²")))
    if detailed:
        rows.append(
            ("Newly exposed area", metric_with_unit(source.newly_exposed_surface_area, f"{unit}²"))
        )
    rows.append(("Base area", metric_with_unit(source.base_area, f"{unit}²")))
    rows.append(("Volume", metric_with_unit(source.volume, f"{unit}³")))
    if detailed:
        rows.extend(_range_rows(source))
        if row is not None:
            rows.extend(_result_detail_rows(row))
            if model is not None:
                rows.extend(_unchecked_component_rows(model, row.step_component_mode))
        elif request is not None:
            rows.extend(_request_detail_rows(request))
        version = f"{source.cadmetrics_version} ({source.cadmetrics_hash})"
        rows.append(("Cadmetrics", version))
        if source.warnings:
            rows.append(("Warnings", "; ".join(map(_warning_label, source.warnings))))
    if row is None:
        return OverlayContent(rows=tuple(rows))
    return OverlayContent(
        caption=f"Projected area  ·  {result_attitude_text(row, request)}",
        headline=metric_with_unit(row.projected_area, f"{row.output_unit}²"),
        rows=tuple(rows),
    )


def _result_detail_rows(row: MeasurementRow) -> list[tuple[str, str]]:
    centroid = _format_vector_values(row.centroid_x, row.centroid_y, row.centroid_z)
    rows = [
        ("Alpha, beta", f"{_format_degrees(row.alpha_deg)}, {_format_degrees(row.beta_deg)}"),
        ("Roll, pitch", f"{_format_degrees(row.roll_deg)}, {_format_degrees(row.pitch_deg)}"),
    ]
    if row.direction_x is not None:
        direction = _format_vector_values(row.direction_x, row.direction_y, row.direction_z)
        rows.append(("Direction", direction))
    has_centroid = row.centroid_x is not None
    rows.append(("Centroid", f"{centroid} {row.output_unit}" if has_centroid else "n/a"))
    if row.method:
        rows.append(("Method", _method_label(row.method)))
    return rows


def _request_detail_rows(request: CalculationRequest) -> list[tuple[str, str]]:
    if request.analysis == "sections":
        alpha, beta = request.section_alpha, request.section_beta
        rows = [
            ("Sections", str(request.section_count)),
            ("Mach", f"{request.mach:g}"),
            ("Alpha, beta", f"{_format_degrees(alpha)}, {_format_degrees(beta)}"),
        ]
        if request.mach > 1.0:
            rows.append(("Roll angles", str(request.theta_count)))
            rows.append(("Symmetric", "Yes" if request.symmetric else "No"))
        return rows
    if request.attitude_mode == "roll_pitch":
        return [
            ("Roll", _format_sweep(request.roll_start, request.roll_end, request.roll_step)),
            ("Pitch", _format_sweep(request.pitch_start, request.pitch_end, request.pitch_step)),
        ]
    if request.attitude_mode == "vector":
        vector = _format_vector_values(request.vector_x, request.vector_y, request.vector_z)
        return [("Direction", vector)]
    return [
        ("Alpha", _format_sweep(request.alpha_start, request.alpha_end, request.alpha_step)),
        ("Beta", _format_sweep(request.beta_start, request.beta_end, request.beta_step)),
    ]


def _warning_label(warning: str) -> str:
    """Name a value the way the overlay does, as in "base_area set to 0"."""
    return re.sub(r"\b(base|surface)_area (?=set |was )", r"\1 area ", warning)


def _method_label(method: str) -> str:
    """Put a method name of the results into words; an unknown one stays as it is."""
    for prefix, label in (
        ("step-brep", "Exact STEP"),
        ("step-mesh", "STEP mesh"),
        ("stl-mesh", "STL mesh"),
    ):
        if method.startswith(prefix):
            return f"{label}, mesh projection" if method.endswith("projection") else label
    return method


def result_attitude_text(row: MeasurementRow, request: CalculationRequest | None) -> str:
    mode = request.attitude_mode if request is not None else None
    if mode == "vector" or (
        mode is None
        and row.direction_x is not None
        and row.alpha_deg is None
        and row.beta_deg is None
    ):
        direction = _format_vector_values(row.direction_x, row.direction_y, row.direction_z)
        return f"Direction  {direction}"
    if mode == "roll_pitch" or (
        mode is None and row.alpha_deg is None and row.roll_deg is not None
    ):
        return f"Roll {format_metric(row.roll_deg)}°  ·  Pitch {format_metric(row.pitch_deg)}°"
    return f"Alpha {format_metric(row.alpha_deg)}°  ·  Beta {format_metric(row.beta_deg)}°"


def model_details(model: ModelData) -> list[tuple[str, str]]:
    """Name and describe the values in the Details window, warnings first."""
    unit = model.output_unit
    rows = [("Warnings", "\n".join(map(_warning_label, model.warnings)))] if model.warnings else []
    rows.append(("File", format_model_file_label(model.path)))
    rows.append(("Format", _format_name(model)))
    if model.component_names:
        count = f"{len(model.selected_components)} of {len(model.component_names)} selected"
        rows.append(("Components", count))
        rows.extend(_unchecked_component_rows(model, model.step_component_mode))
    rows.append(("Volume", metric_with_unit(model.volume, f"{unit}³")))
    rows.append(("Surface area", metric_with_unit(model.surface_area, f"{unit}²")))
    if model.newly_exposed_surface_area is not None:
        exposed = metric_with_unit(model.newly_exposed_surface_area, f"{unit}²")
        rows.append(("Newly exposed area", exposed))
    rows.append(("Base area", metric_with_unit(model.base_area, f"{unit}²")))
    rows.extend(_range_rows(model))
    watertight = {True: "Yes", False: "No", None: "n/a"}[model.is_watertight]
    rows.append(("Watertight", watertight))
    rows.append(("Vertices", f"{model.vertex_count:,}"))
    rows.append(("Faces", f"{model.face_count:,}"))
    return rows


def _format_name(model: ModelData) -> str:
    return f"{model.source_format.upper()}{' assembly' if model.is_assembly else ''}"


def _range_rows(source: MeasurementRow | ModelData) -> list[tuple[str, str]]:
    rows = []
    for axis, low, high in (
        ("X", source.x_min, source.x_max),
        ("Y", source.y_min, source.y_max),
        ("Z", source.z_min, source.z_max),
    ):
        span = "n/a"
        if low is not None and high is not None:
            span = f"{format_metric(low)} to {format_metric(high)} {source.output_unit}"
        rows.append((f"{axis} range", span))
    return rows


def _unchecked_component_rows(model: ModelData, mode: str | None) -> list[tuple[str, str]]:
    """Say what happened to unchecked components, if there are any."""
    if not 0 < len(model.selected_components) < len(model.component_names):
        return []
    return [("Unchecked components", "Subtracted" if mode == "subtract" else "Excluded")]


def format_metric(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.6g}"


def metric_with_unit(value: float | None, unit: str) -> str:
    return format_metric(value) if value is None else f"{format_metric(value)} {unit}"


def _format_degrees(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.6g}°"


def _format_vector(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.4g}"


def _format_vector_values(x: float | None, y: float | None, z: float | None) -> str:
    return f"({_format_vector(x)}, {_format_vector(y)}, {_format_vector(z)})"


def _format_sweep(start: float, end: float, step: float) -> str:
    if start == end:
        return _format_degrees(start)
    return f"{_format_degrees(start)} to {_format_degrees(end)}, step {_format_degrees(step)}"
