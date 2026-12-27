from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np

from cadmetrics.coordinates import parse_axis_map
from cadmetrics.types import IntArray, ModelData
from cadmetrics.units import area_scale, length_scale, normalize_unit, volume_scale


_NOT_WATERTIGHT_WARNING = "Mesh is not watertight; volume is unavailable."
_INCONSISTENT_WINDING_WARNING = "Mesh face winding is inconsistent; volume is unavailable."
_OPPOSING_SHELLS_WARNING = (
    "Mesh contains closed shells with opposing face orientations; signed shell volumes "
    "may cancel, so volume is unavailable."
)
_INVALID_SHELL_VOLUME_WARNING = (
    "Mesh has a closed shell with an invalid or near-zero signed volume; volume is unavailable."
)


@dataclass(frozen=True)
class _MeshMetrics:
    volume: float | None
    surface_area: float | None
    is_watertight: bool
    volume_warning: str | None


@dataclass(frozen=True)
class _MeshShell:
    triangles: np.ndarray
    signed_volume: float


def _load_stl(
    path: Path,
    *,
    input_unit: str,
    output_unit: str,
    base_axis_map: str,
    base_tolerance: float,
) -> ModelData:
    try:
        import trimesh
    except ImportError as exc:
        raise RuntimeError("STL support requires the 'trimesh' dependency.") from exc

    loaded: Any = trimesh.load(path, force="mesh", process=False)
    if isinstance(loaded, trimesh.Scene):
        loaded = loaded.dump(concatenate=True)
    if isinstance(loaded, list):
        loaded = trimesh.util.concatenate(loaded)
    if not isinstance(loaded, trimesh.Trimesh):
        raise ValueError(f"Could not load STL mesh from {path}")
    mesh = loaded
    mesh = mesh.copy()
    mesh.merge_vertices()

    resolved_input_unit = "m" if input_unit.strip().lower() == "auto" else input_unit
    scale = length_scale(resolved_input_unit, output_unit)
    warnings: list[str] = []
    metrics = _trimesh_metrics(mesh)
    if metrics.volume_warning is not None:
        warnings.append(metrics.volume_warning)

    volume = (
        metrics.volume * volume_scale(resolved_input_unit, output_unit)
        if metrics.volume is not None
        else None
    )
    surface_area = (
        metrics.surface_area * area_scale(resolved_input_unit, output_unit)
        if metrics.surface_area is not None
        else None
    )
    native_vertices = np.asarray(mesh.vertices, dtype=float)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    native_diagonal = _mesh_bounding_box_diagonal(native_vertices)
    base_area, base_found = _mesh_xmax_base_area(
        native_vertices,
        faces,
        base_axis_map=base_axis_map,
        scale=scale,
        native_diagonal=native_diagonal,
        relative_tolerance=base_tolerance,
    )
    if not base_found:
        warnings.append("Could not find an Xmax base face; base_area set to 0.")
    return ModelData(
        path=path,
        source_format="stl",
        vertices=native_vertices * scale,
        faces=faces,
        input_unit=normalize_unit(resolved_input_unit),
        output_unit=normalize_unit(output_unit),
        volume=volume,
        surface_area=surface_area,
        base_area=base_area,
        is_watertight=metrics.is_watertight,
        mesh_deflection=None,
        angular_deflection=None,
        base_tolerance=base_tolerance,
        warnings=tuple(warnings),
    )


def _load_stl_assembly(
    paths: tuple[Path, ...],
    *,
    input_unit: str,
    output_unit: str,
    base_axis_map: str,
    base_tolerance: float,
) -> ModelData:
    # Keep the weld tolerance in the file's coordinates, even for parts
    # that form a closed mesh only after concatenation.
    native_unit = "m" if input_unit.strip().lower() == "auto" else input_unit
    scale = length_scale(native_unit, output_unit)
    models = [
        _load_stl(
            path,
            input_unit=native_unit,
            output_unit=native_unit,
            base_axis_map=base_axis_map,
            base_tolerance=base_tolerance,
        )
        for path in paths
    ]
    vertices, faces = _combine_meshes([(model.vertices, model.faces) for model in models])
    # Welding across already closed parts can turn a shared edge into a
    # non-manifold edge. Do not let that invalidate their individual volumes.
    # Open parts can close each other, but a completely collapsed part
    # would simply disappear from the combined topology check.
    watertight = all(model.is_watertight for model in models) or (
        all(_distinct_corners(model.faces).any() for model in models)
        and _mesh_metrics(vertices, faces).is_watertight
    )
    volumes = [model.volume for model in models if model.volume is not None]
    volume = (
        math.fsum(volumes) * volume_scale(native_unit, output_unit)
        if len(volumes) == len(models)
        else None
    )
    surface_area = math.fsum(
        model.surface_area for model in models if model.surface_area is not None
    ) * area_scale(native_unit, output_unit)
    base_area, base_found = _mesh_xmax_base_area(
        vertices,
        faces,
        base_axis_map=base_axis_map,
        scale=scale,
        native_diagonal=_mesh_bounding_box_diagonal(vertices),
        relative_tolerance=base_tolerance,
    )
    warnings = [
        "STL assembly meshes were concatenated without boolean union; overlapping volume and surface area may double-count."
    ]
    if not base_found:
        warnings.append("Could not find an Xmax base face; base_area set to 0.")
    for model in models:
        warnings.extend(model.warnings)

    return ModelData(
        path=_assembly_path(paths),
        source_format="stl",
        vertices=vertices * scale,
        faces=faces,
        input_unit=models[0].input_unit,
        output_unit=normalize_unit(output_unit),
        volume=volume,
        surface_area=surface_area,
        base_area=base_area,
        is_watertight=watertight,
        mesh_deflection=None,
        angular_deflection=None,
        base_tolerance=base_tolerance,
        is_assembly=True,
        warnings=tuple(dict.fromkeys(warnings)),
    )


def _mesh_volume_and_surface_area(
    vertices: np.ndarray,
    faces: np.ndarray,
) -> tuple[float | None, float | None, bool]:
    metrics = _mesh_metrics(vertices, faces)
    return metrics.volume, metrics.surface_area, metrics.is_watertight


def _mesh_metrics(vertices: np.ndarray, faces: np.ndarray) -> _MeshMetrics:
    try:
        import trimesh
    except ImportError as exc:
        raise RuntimeError("Mesh metric mode requires the 'trimesh' dependency.") from exc

    if vertices.size == 0 or faces.size == 0:
        return _MeshMetrics(None, None, False, _NOT_WATERTIGHT_WARNING)

    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    mesh.merge_vertices()
    return _trimesh_metrics(mesh)


def _distinct_corners(faces: np.ndarray) -> np.ndarray:
    a, b, c = faces.reshape(-1, 3).T
    return (a != b) & (b != c) & (c != a)


def _trimesh_metrics(mesh: Any) -> _MeshMetrics:
    surface_area = float(mesh.area)
    # Welding can collapse an edge at a STEP pole. Drop these zero-area
    # triangles for topology checks without changing the model's face indices.
    distinct = _distinct_corners(np.asarray(mesh.faces))
    if not distinct.any():
        return _MeshMetrics(None, surface_area, False, _NOT_WATERTIGHT_WARNING)
    if not distinct.all():
        mesh = mesh.copy()
        mesh.update_faces(distinct)
    is_watertight = bool(mesh.is_watertight)
    if not is_watertight:
        return _MeshMetrics(None, surface_area, False, _NOT_WATERTIGHT_WARNING)
    if not bool(mesh.is_winding_consistent):
        return _MeshMetrics(None, surface_area, True, _INCONSISTENT_WINDING_WARNING)

    vertices = np.asarray(mesh.vertices, dtype=float)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    face_adjacency = np.asarray(mesh.face_adjacency, dtype=np.int64)
    shells, _ = _mesh_shells(vertices, faces, face_adjacency)
    if not shells or any(not _valid_signed_volume(shell.signed_volume) for shell in shells):
        return _MeshMetrics(None, surface_area, True, _INVALID_SHELL_VOLUME_WARNING)

    has_positive_shell = any(shell.signed_volume > 0.0 for shell in shells)
    has_negative_shell = any(shell.signed_volume < 0.0 for shell in shells)
    if has_positive_shell and has_negative_shell:
        volume = _nested_shell_volume(shells)
        if volume is None:
            return _MeshMetrics(None, surface_area, True, _OPPOSING_SHELLS_WARNING)
        return _MeshMetrics(volume, surface_area, True, None)

    volume = math.fsum(abs(shell.signed_volume) for shell in shells)
    if not math.isfinite(volume):
        return _MeshMetrics(None, surface_area, True, _INVALID_SHELL_VOLUME_WARNING)
    return _MeshMetrics(volume, surface_area, True, None)


def _component_labels(count: int, a: IntArray, b: IntArray) -> IntArray:
    """Label each node with the smallest index connected to it by edges (a, b)."""
    labels = np.arange(count, dtype=np.int64)
    while True:
        # Point every label at its root, then hook the larger root of each edge onto
        # the smaller one until both ends of every edge share a root.
        while True:
            parents = labels[labels]
            if np.array_equal(parents, labels):
                break
            labels = parents
        label_a = labels[a]
        label_b = labels[b]
        differ = label_a != label_b
        if not differ.any():
            return labels
        np.minimum.at(
            labels,
            np.maximum(label_a[differ], label_b[differ]),
            np.minimum(label_a[differ], label_b[differ]),
        )


def _mesh_shells(
    vertices: np.ndarray,
    faces: np.ndarray,
    face_adjacency: np.ndarray,
) -> tuple[tuple[_MeshShell, ...], tuple[list[int], ...]]:
    """Group faces by shared edges and keep the indices for per-shell orientation."""
    if not len(faces):
        return (), ()

    # Group by the first face of each shell, preserving the face order
    # within it for the volume reference point and containment probes.
    roots = _component_labels(len(faces), *face_adjacency.T)
    order = np.argsort(roots, kind="stable")
    splits = np.flatnonzero(np.diff(roots[order])) + 1
    groups = np.split(order, splits)
    shells: list[_MeshShell] = []
    for indices in groups:
        triangles = vertices[faces[indices]]
        reference = triangles[0, 0]
        relative = triangles - reference
        six_volumes = np.einsum(
            "ij,ij->i",
            relative[:, 0],
            np.cross(relative[:, 1], relative[:, 2]),
        )
        signed_six_volume = math.fsum(six_volumes.tolist())
        absolute_six_volume = math.fsum(np.abs(six_volumes).tolist())
        roundoff_tolerance = (
            np.finfo(float).eps * max(absolute_six_volume, np.finfo(float).tiny) * 16.0
        )
        if abs(signed_six_volume) <= roundoff_tolerance:
            signed_six_volume = 0.0
        shells.append(
            _MeshShell(
                triangles=triangles,
                signed_volume=signed_six_volume / 6.0,
            )
        )
    return tuple(shells), tuple(indices.tolist() for indices in groups)


def _nested_shell_volume(shells: tuple[_MeshShell, ...]) -> float | None:
    depths = _shell_depths(shells)
    if depths is None:
        return None
    normalized_signs = {
        (1 if shell.signed_volume > 0.0 else -1) * (-1 if depth % 2 else 1)
        for shell, depth in zip(shells, depths, strict=True)
    }
    if len(normalized_signs) != 1:
        return None

    volume_terms = [
        abs(shell.signed_volume) * (-1 if depth % 2 else 1)
        for shell, depth in zip(shells, depths, strict=True)
    ]
    volume = math.fsum(volume_terms)
    absolute_volume = math.fsum(abs(value) for value in volume_terms)
    tolerance = np.finfo(float).eps * max(absolute_volume, np.finfo(float).tiny) * 16.0
    if not math.isfinite(volume) or volume <= tolerance:
        return None
    return volume


def _shell_depths(shells: tuple[_MeshShell, ...]) -> tuple[int, ...] | None:
    """How many other shells enclose each shell, or None when the nesting is unclear.

    Shells that cross each other, or that sit inside two shells neither of which
    contains the other, cannot be told apart from cavities.
    """
    if not shells:
        return ()
    points = [shell.triangles.reshape(-1, 3) for shell in shells]
    low = np.array([p.min(axis=0) for p in points])
    high = np.array([p.max(axis=0) for p in points])
    containers: list[set[int]] = [set() for _ in shells]
    for i, parent in enumerate(shells):
        scale = max(1.0, float(np.abs(points[i]).max()), float((high[i] - low[i]).max()))
        tolerance = np.finfo(float).eps * scale * 64.0
        # One row at a time keeps temporary storage linear for disjoint parts.
        candidates = np.all((low > low[i] + tolerance) & (high < high[i] - tolerance), axis=1)
        for j in np.flatnonzero(candidates).tolist():
            contained = _shell_contains(parent, shells[j])
            if contained is None:
                return None
            if contained:
                containers[j].add(i)

    for parents in containers:
        for a, b in combinations(parents, 2):
            if a not in containers[b] and b not in containers[a]:
                return None
    return tuple(map(len, containers))


def _shell_contains(parent: _MeshShell, child: _MeshShell) -> bool | None:
    child_points = child.triangles.reshape(-1, 3)
    point_indices = {0}
    for axis in range(3):
        point_indices.add(int(np.argmin(child_points[:, axis])))
        point_indices.add(int(np.argmax(child_points[:, axis])))

    classifications = {
        _point_inside_shell(child_points[index], parent.triangles) for index in point_indices
    }
    if None in classifications or len(classifications) != 1:
        return None
    return classifications.pop()


def _point_inside_shell(point: np.ndarray, triangles: np.ndarray) -> bool | None:
    vectors = triangles - point
    lengths = np.linalg.norm(vectors, axis=2)
    if bool(np.any(lengths == 0.0)):
        return None
    unit_vectors = vectors / lengths[:, :, np.newaxis]
    first = unit_vectors[:, 0]
    second = unit_vectors[:, 1]
    third = unit_vectors[:, 2]
    numerators = np.einsum("ij,ij->i", first, np.cross(second, third))
    denominators = (
        1.0
        + np.einsum("ij,ij->i", first, second)
        + np.einsum("ij,ij->i", second, third)
        + np.einsum("ij,ij->i", third, first)
    )
    solid_angle = math.fsum((2.0 * np.arctan2(numerators, denominators)).tolist())
    winding = abs(solid_angle) / (4.0 * math.pi)
    if math.isclose(winding, 1.0, rel_tol=1.0e-7, abs_tol=1.0e-7):
        return True
    if winding <= 1.0e-7:
        return False
    return None


def _valid_signed_volume(value: float) -> bool:
    return math.isfinite(value) and value != 0.0


def _mesh_xmax_base_area(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    base_axis_map: str,
    scale: float,
    native_diagonal: float,
    relative_tolerance: float,
    excluded_face_indices: Sequence[int] = (),
) -> tuple[float, bool]:
    tolerance = _native_xmax_tolerance(
        native_diagonal=native_diagonal,
        scale=scale,
        relative_tolerance=relative_tolerance,
    )
    mask = _mesh_xmax_face_mask(
        vertices,
        faces,
        tolerance,
        base_axis_map=base_axis_map,
        excluded_face_indices=excluded_face_indices,
    )
    native_area = _triangle_mesh_surface_area(vertices, faces[mask])
    return native_area * scale * scale, native_area > 0.0


def _outward_face_signs(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray | None:
    """Return winding corrections for solid and cavity walls, if resolvable."""
    import trimesh

    points, welded = np.unique(vertices, axis=0, return_inverse=True)
    corners = welded.reshape(-1)[faces]
    keep = _distinct_corners(corners)
    if not keep.any():
        return None
    corners = corners[keep]
    mesh = trimesh.Trimesh(vertices=points, faces=corners, process=False)
    if not mesh.is_watertight or not mesh.is_winding_consistent:
        return None

    shells, groups = _mesh_shells(points, corners, mesh.face_adjacency)
    if any(not _valid_signed_volume(shell.signed_volume) for shell in shells):
        return None
    # As for volume and sections, shells facing the same way are all solids.
    depths: tuple[int, ...] | None = (0,) * len(shells)
    if len({shell.signed_volume > 0.0 for shell in shells}) > 1:
        depths = _shell_depths(shells)
    if depths is None:
        return None
    signs = np.empty(len(corners))
    for shell, indices, depth in zip(shells, groups, depths, strict=True):
        # The outward normal of the material points into an enclosed cavity.
        signs[indices] = np.sign(shell.signed_volume) * (-1 if depth % 2 else 1)
    result = np.zeros(len(faces))
    result[keep] = signs
    return result


def _mesh_xmax_face_mask(
    vertices: np.ndarray,
    faces: np.ndarray,
    tolerance: float,
    *,
    base_axis_map: str = "x,y,z",
    excluded_face_indices: Sequence[int] = (),
) -> np.ndarray:
    if vertices.size == 0 or faces.size == 0:
        return np.zeros(faces.shape[0], dtype=bool)

    axis, sign = _base_source_axis(base_axis_map)
    coordinates = sign * vertices[:, axis]
    distance = np.max(coordinates) - np.min(coordinates[faces], axis=1)
    mask = distance <= tolerance

    # A face exactly on the supporting plane of a solid can only face
    # outward towards Xmax. Inside the band even a cavity wall may qualify.
    if np.any(distance[mask] > 0):
        outward = _outward_face_signs(vertices, faces)
        if outward is not None:
            triangles = vertices[faces[mask]]
            normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
            axial = sign * normals[:, axis]
            mask[mask] = axial * outward[mask] > 0

    for index in excluded_face_indices:
        if 0 <= index < mask.size:
            mask[index] = False
    return mask


def _mesh_bounding_box_diagonal(vertices: np.ndarray) -> float:
    if vertices.size == 0:
        return 0.0
    extents = np.max(vertices, axis=0) - np.min(vertices, axis=0)
    return float(np.linalg.norm(extents))


def _combine_meshes(
    meshes: Sequence[tuple[np.ndarray, np.ndarray]],
) -> tuple[np.ndarray, np.ndarray]:
    vertices: list[np.ndarray] = []
    faces: list[np.ndarray] = []
    offset = 0
    for mesh_vertices, mesh_faces in meshes:
        vertices.append(mesh_vertices)
        faces.append(mesh_faces + offset)
        offset += int(mesh_vertices.shape[0])
    if not vertices:
        return np.empty((0, 3), dtype=float), np.empty((0, 3), dtype=np.int64)
    return np.vstack(vertices), np.vstack(faces).astype(np.int64, copy=False)


def _empty_mesh() -> tuple[np.ndarray, np.ndarray]:
    return np.empty((0, 3), dtype=float), np.empty((0, 3), dtype=np.int64)


def _assembly_path(paths: Sequence[Path]) -> Path:
    return Path("; ".join(str(path) for path in paths))


def _base_source_axis(base_axis_map: str) -> tuple[int, float]:
    return parse_axis_map(base_axis_map)[0]


def _native_xmax_tolerance(
    *,
    native_diagonal: float,
    scale: float,
    relative_tolerance: float,
) -> float:
    if scale <= 0.0:
        return max(native_diagonal * relative_tolerance, 1.0e-12)
    output_tolerance = max(native_diagonal * scale * relative_tolerance, 1.0e-12)
    return output_tolerance / scale


def _triangle_mesh_surface_area(vertices: np.ndarray, faces: np.ndarray) -> float:
    if vertices.size == 0 or faces.size == 0:
        return 0.0
    triangles = vertices[faces]
    return float(
        np.sum(
            0.5
            * np.linalg.norm(
                np.cross(
                    triangles[:, 1] - triangles[:, 0],
                    triangles[:, 2] - triangles[:, 0],
                ),
                axis=1,
            )
        )
    )
