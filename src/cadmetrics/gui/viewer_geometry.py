from __future__ import annotations

import math
import textwrap
from collections.abc import Sequence
from typing import Any

import numpy as np

from cadmetrics._mesh_io import _mesh_xmax_face_mask
from cadmetrics.io import DEFAULT_BASE_TOLERANCE
from cadmetrics.projection import projection_basis
from cadmetrics.types import MeasurementRow, ModelData


def row_centroid_point(row: MeasurementRow | None) -> np.ndarray | None:
    if row is None or row.centroid_x is None or row.centroid_y is None or row.centroid_z is None:
        return None
    return np.array([row.centroid_x, row.centroid_y, row.centroid_z], dtype=float)


def model_scale(vertices: np.ndarray) -> float:
    """Largest model extent; falls back to 1.0 only for empty or point-like models."""
    if vertices.size == 0:
        return 1.0
    extent = float(np.ptp(vertices, axis=0).max())
    return extent if np.isfinite(extent) and extent > 0.0 else 1.0


def projection_arrow_geometry(
    vertices: np.ndarray,
    direction: np.ndarray,
    *,
    through_point: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    anchor = vertices.mean(axis=0) if through_point is None else through_point
    unit_direction = direction / np.linalg.norm(direction)
    scale = model_scale(vertices)
    clearance = scale * 0.15
    projections = (vertices - anchor) @ unit_direction
    upstream_edge = float(projections.min())
    arrow_length = scale * 0.35
    start = anchor + unit_direction * (upstream_edge - clearance - arrow_length)
    vector = unit_direction * arrow_length
    return start, vector


def base_face_mask(
    vertices: np.ndarray,
    faces: np.ndarray,
    relative_tolerance: float,
    excluded_face_indices: tuple[int, ...] = (),
) -> np.ndarray:
    if vertices.size == 0 or faces.size == 0:
        return np.zeros(faces.shape[0], dtype=bool)
    diagonal = float(np.linalg.norm(np.ptp(vertices, axis=0)))
    tolerance = max(diagonal * relative_tolerance, 1.0e-12)
    return _mesh_xmax_face_mask(
        vertices, faces, tolerance, excluded_face_indices=excluded_face_indices
    )


def base_face_polydata(model: ModelData, pv: Any) -> Any | None:
    if model.base_area is None:
        return None
    relative_tolerance = model.base_tolerance or DEFAULT_BASE_TOLERANCE
    mask = base_face_mask(
        model.vertices,
        model.faces,
        relative_tolerance,
        model.newly_exposed_face_indices,
    )
    if not bool(np.any(mask)):
        return None

    triangles = model.vertices[model.faces[mask]].copy()
    diagonal = float(np.linalg.norm(np.ptp(model.vertices, axis=0)))
    triangles[:, :, 0] += max(diagonal * 1.0e-5, 1.0e-12)
    highlight_vertices = triangles.reshape(-1, 3)
    highlight_faces = np.column_stack(
        [
            np.full(triangles.shape[0], 3, dtype=np.int64),
            np.arange(highlight_vertices.shape[0], dtype=np.int64).reshape(-1, 3),
        ]
    ).ravel()
    return pv.PolyData(highlight_vertices, highlight_faces)


def newly_exposed_surface_polydata(model: ModelData, pv: Any) -> Any | None:
    if not model.newly_exposed_face_indices:
        return None
    indices = np.asarray(model.newly_exposed_face_indices, dtype=np.int64)
    if np.any(indices < 0) or np.any(indices >= model.faces.shape[0]):
        return None

    triangles = model.vertices[model.faces[indices]].copy()
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    valid = lengths > 0.0
    normals[valid] /= lengths[valid, np.newaxis]
    normals[~valid] = 0.0
    diagonal = float(np.linalg.norm(np.ptp(model.vertices, axis=0)))
    triangles += normals[:, np.newaxis, :] * max(diagonal * 1.0e-5, 1.0e-12)
    highlight_vertices = triangles.reshape(-1, 3)
    highlight_faces = np.column_stack(
        [
            np.full(triangles.shape[0], 3, dtype=np.int64),
            np.arange(highlight_vertices.shape[0], dtype=np.int64).reshape(-1, 3),
        ]
    ).ravel()
    return pv.PolyData(highlight_vertices, highlight_faces)


def projection_camera_geometry(
    vertices: np.ndarray,
    direction: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    center = vertices.mean(axis=0)
    unit_direction = direction / np.linalg.norm(direction)
    scale = model_scale(vertices)
    distance = scale * 3.0
    _, view_up = projection_basis(unit_direction)
    position = center - unit_direction * distance
    return position, center, view_up


def default_camera_geometry(vertices: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return camera_geometry(vertices, np.array([-1.0, -1.0, 1.0], dtype=float))


def camera_geometry(
    vertices: np.ndarray,
    from_direction: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    center = vertices.mean(axis=0)
    from_direction = from_direction / np.linalg.norm(from_direction)
    scale = model_scale(vertices)
    distance = scale * 3.0
    position = center + from_direction * distance
    view_direction = (center - position) / np.linalg.norm(center - position)
    up_hint = (
        np.array([0.0, 1.0, 0.0], dtype=float)
        if abs(float(view_direction[2])) > 0.9
        else np.array([0.0, 0.0, 1.0], dtype=float)
    )
    view_up = up_hint - view_direction * float(np.dot(up_hint, view_direction))
    view_up = view_up / np.linalg.norm(view_up)
    return position, center, view_up


def section_plane_corners(
    vertices: np.ndarray,
    direction: tuple[float, float, float],
    x0: float,
    *,
    axes: np.ndarray | None = None,
    padding: float = 0.08,
) -> np.ndarray:
    """Corners of the cutting plane ``direction . q = x0`` over the model's extent.

    ``q = axes @ p`` is a point in the wind axes the plane is defined in (the model axes
    when ``axes`` is None); the corners are returned in model coordinates.
    """
    if axes is not None:
        vertices = vertices @ axes.T
    low = vertices[:, 1:].min(axis=0)
    high = vertices[:, 1:].max(axis=0)
    margin = (high - low).max() * padding or 1.0e-6
    y0, z0 = low - margin
    y1, z1 = high + margin
    corners_yz = np.array([[y0, z0], [y1, z0], [y1, z1], [y0, z1]], dtype=float)
    _, dy, dz = direction
    x = x0 - dy * corners_yz[:, 0] - dz * corners_yz[:, 1]
    corners = np.column_stack((x, corners_yz))
    return corners if axes is None else corners @ axes


def fit_overlay_text(text: str, max_chars: int, *, max_lines_per_entry: int = 3) -> str:
    """Wrap long overlay lines and elide entries that would still run on."""
    width = max(max_chars, 8)
    fitted: list[str] = []
    for line in text.splitlines():
        if len(line) <= width:
            fitted.append(line)
            continue
        wrapped = textwrap.wrap(line, width=width, subsequent_indent="  ")
        if len(wrapped) > max_lines_per_entry:
            wrapped = wrapped[:max_lines_per_entry]
            last = wrapped[-1]
            wrapped[-1] = (last[: width - 1] if len(last) >= width else last) + "…"
        fitted.extend(wrapped)
    return "\n".join(fitted)


def limit_overlay_lines(text: str, max_lines: int, *, footer: str = "") -> str:
    """Leave out lines that do not fit, those above the footer first, and say how many."""
    lines = text.splitlines()
    last = footer.splitlines()
    if len(lines) + len(last) <= max_lines:
        return "\n".join(lines + last)
    room = max(max_lines - 1, 0)
    hidden = len(lines) + len(last) - room
    notice = f"… {hidden} more line{'s' if hidden > 1 else ''}"
    if room < len(last):
        return "\n".join([*last[:room], notice])
    return "\n".join([*lines[: room - len(last)], notice, *last])


def axis_label_decimals(length: float) -> int:
    """Return the decimals that tell the middle of a grid axis from its ends, at least 1."""
    if length <= 0.0:
        return 1
    return max(1, -math.floor(math.log10(length / 2.0)))


def axis_label_count(length: float, foreshortening: float, widths: Sequence[float]) -> int:
    """Return how many tick labels fit along a grid axis: 3, 2 (the ends), or 0.

    ``length`` is the length of the axis on screen, and ``foreshortening`` that length
    relative to the same axis seen from the side. ``widths`` are those of the labels at the
    low end, the middle, and the high end, each centred on its tick. An axis pointing nearly
    at the viewer gets no labels, because they are drawn too flat to read.
    """
    low, middle, high = widths
    if foreshortening < 0.35 or length < (low + high) / 2.0:
        return 0
    return 3 if length >= middle + max(low, high) else 2


def overlay_reserved_fraction(overlay_width: float, view_width: float, *, limit: float) -> float:
    """Return the share of the view width the upper-left overlay keeps free of geometry."""
    if overlay_width <= 0.0 or view_width <= 0.0:
        return 0.0
    return min(max(overlay_width / view_width, 0.0), limit)
