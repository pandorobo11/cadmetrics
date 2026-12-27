"""Cross-sectional area distributions for area-rule studies.

Sections are cut in wind axes, whose x axis points along the freestream given by the
angle of attack alpha and sideslip beta (see :func:`wind_axes`); with both at zero the
wind axes are the model axes. The planes are ``x - beta_m * (y cos(theta) +
z sin(theta)) = x0`` with ``beta_m = sqrt(M^2 - 1)``. At Mach 1 these are the planes normal
to the flow (Whitcomb's transonic area rule). Above Mach 1 they are the Mach planes of
Jones' supersonic area rule, and each roll angle theta gives one equivalent body. Every
section area is measured after projecting the cut onto the wind y-z plane, which is the
area the supersonic area rule uses, and ``x0`` is where the plane crosses the wind x axis
through the model origin.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cadmetrics.orientation import Orientation, rotation_matrix
from cadmetrics.result_schema import CsvValue, serialize_section_row
from cadmetrics.types import FloatArray, IntArray, ModelData
from cadmetrics.version import cadmetrics_hash, cadmetrics_version

DEFAULT_SECTION_COUNT = 101
MIN_SECTION_COUNT = 5
MAX_SECTION_COUNT = 2001
DEFAULT_THETA_COUNT = 16
MAX_THETA_COUNT = 72
MAX_MACH = 10.0
# Above this alpha or beta the slender-body assumptions behind the area rule break down.
FLOW_ANGLE_WARNING = 15.0

# Maximum number of faces per batch for the even-odd rule.
_PARITY_CHUNK = 256


@dataclass(frozen=True)
class SectionMesh:
    """A model mesh prepared for slicing.

    Vertices are welded by exact coordinates so that per-face STEP triangulations share
    their edges, and faces that repeat a vertex are dropped. ``face_edges[:, j]`` is the
    edge from ``faces[:, j]`` to ``faces[:, (j + 1) % 3]``; ``edges`` holds each edge's
    vertices with the smaller index first, so a crossing point computed from either
    neighbouring face is bit-identical.
    """

    vertices: FloatArray
    faces: IntArray
    edges: IntArray
    face_edges: IntArray
    closed_oriented: bool
    # +1 for outward-facing triangles, -1 for an inside-out closed mesh. Closed shells
    # that face the other way from the rest have already been turned around.
    orientation: float
    # Rows are the wind axes the vertices are expressed in, in model coordinates.
    axes: FloatArray = field(default_factory=lambda: np.eye(3))
    # Shells face opposite ways and could not be told apart from cavities; the sections
    # are filled by even-odd parity instead of winding numbers.
    unresolved_shells: bool = False
    # Some edges are shared by more than two faces: parts touch or overlap there and are
    # joined into one shell, so a part that faces the other way cannot be turned around.
    shared_edges: bool = False


@dataclass(frozen=True)
class SectionSeries:
    """The section-area distribution of one equivalent body (one roll angle)."""

    theta_deg: float | None
    weight: float
    x: FloatArray
    area: FloatArray
    # True where the plane crossed a hole in the mesh.
    open_flags: NDArray[np.bool_]
    elapsed_sec: float

    @property
    def open_sections(self) -> int:
        return int(np.count_nonzero(self.open_flags))

    @property
    def length(self) -> float:
        return float(self.x[-1] - self.x[0])

    @property
    def volume(self) -> float:
        """Integral of the area over x; equals the model volume for a closed model."""

        return float(np.trapezoid(self.area, self.x))

    @property
    def max_area(self) -> float:
        return float(np.max(self.area))

    @property
    def max_area_x(self) -> float:
        return float(self.x[int(np.argmax(self.area))])

    @property
    def area_slope(self) -> FloatArray:
        return np.gradient(self.area, self.x) if self.length > 0.0 else np.zeros_like(self.area)

    @property
    def fitted_area_slope(self) -> FloatArray:
        return fitted_area_slope(self.x, self.area)

    @property
    def wave_drag_area(self) -> float | None:
        return wave_drag_area(self.x, self.area)

    @property
    def wave_drag_spectrum(self) -> FloatArray | None:
        return wave_drag_spectrum(self.x, self.area)

    @property
    def sears_haack_area(self) -> FloatArray:
        return sears_haack_area(self.x, volume=self.volume)

    @property
    def sears_haack_area_slope(self) -> FloatArray:
        return sears_haack_area_slope(self.x, volume=self.volume)

    @property
    def sears_haack_drag_area(self) -> float | None:
        return sears_haack_drag_area(length=self.length, volume=self.volume)


@dataclass(frozen=True)
class SectionRow:
    """One cutting plane of a cross-section calculation, as written to CSV."""

    file: str
    input_unit: str
    output_unit: str
    mach: float
    alpha_deg: float
    beta_deg: float
    theta_deg: float | None
    theta_weight: float
    station: int
    x: float
    area: float
    area_slope: float
    fitted_area_slope: float
    sears_haack_area: float
    sears_haack_area_slope: float
    wave_drag_area: float | None
    sears_haack_drag_area: float | None
    mean_wave_drag_area: float | None
    open_section: bool
    step_components: tuple[int, ...] = field(default_factory=tuple)
    step_component_names: tuple[str, ...] = field(default_factory=tuple)
    mesh_deflection: float | None = None
    angular_deflection: float | None = None
    step_component_mode: str | None = None
    method: str | None = None
    cadmetrics_version: str = field(default_factory=cadmetrics_version)
    cadmetrics_hash: str = field(default_factory=cadmetrics_hash)
    warnings: tuple[str, ...] = field(default_factory=tuple)
    axis_map: str | None = None

    def to_csv_row(self) -> dict[str, CsvValue]:
        return serialize_section_row(self)


@dataclass(frozen=True)
class CrossSectionResult:
    """Cross-section distributions for every roll angle of one calculation."""

    model: ModelData
    mach: float
    alpha_deg: float
    beta_deg: float
    section_count: int
    theta_count: int
    symmetric: bool
    series: tuple[SectionSeries, ...]
    warnings: tuple[str, ...]
    elapsed_sec: float

    @property
    def wave_drag_area(self) -> float | None:
        """Wave drag D/q averaged over the roll angles, in output_unit^2."""

        return _weighted_mean([(s.weight, s.wave_drag_area) for s in self.series])

    @property
    def sears_haack_drag_area(self) -> float | None:
        """D/q of the Sears-Haack bodies with each equivalent body's length and volume."""

        return _weighted_mean([(s.weight, s.sears_haack_drag_area) for s in self.series])

    @property
    def wave_drag_spectrum(self) -> FloatArray | None:
        """D/q of each sine term averaged over the roll angles; it adds up to wave_drag_area."""

        spectra = [s.wave_drag_spectrum for s in self.series]
        if not spectra or any(spectrum is None for spectrum in spectra):
            return None
        total = sum(s.weight for s in self.series)
        mean = np.zeros(max(spectrum.shape[0] for spectrum in spectra if spectrum is not None))
        for series, spectrum in zip(self.series, spectra, strict=True):
            if spectrum is not None:
                mean[: spectrum.shape[0]] += series.weight * spectrum
        return mean / total

    @property
    def max_area(self) -> float:
        return max(s.max_area for s in self.series)

    def rows(self) -> list[SectionRow]:
        model = self.model
        warnings = tuple(dict.fromkeys((*model.warnings, *self.warnings)))
        mean_drag = self.wave_drag_area
        names = tuple(
            model.component_names[index - 1]
            for index in model.selected_components
            if 1 <= index <= len(model.component_names)
        )
        rows: list[SectionRow] = []
        for series in self.series:
            slope = series.area_slope
            fitted_slope = series.fitted_area_slope
            sears_haack = series.sears_haack_area
            sears_haack_slope = series.sears_haack_area_slope
            drag = series.wave_drag_area
            sears_haack_drag = series.sears_haack_drag_area
            for index, (x, area) in enumerate(zip(series.x, series.area, strict=True)):
                rows.append(
                    SectionRow(
                        file=str(model.path),
                        input_unit=model.input_unit,
                        output_unit=model.output_unit,
                        mach=self.mach,
                        alpha_deg=self.alpha_deg,
                        beta_deg=self.beta_deg,
                        theta_deg=series.theta_deg,
                        theta_weight=series.weight,
                        station=index + 1,
                        x=float(x),
                        area=float(area),
                        area_slope=float(slope[index]),
                        fitted_area_slope=float(fitted_slope[index]),
                        sears_haack_area=float(sears_haack[index]),
                        sears_haack_area_slope=float(sears_haack_slope[index]),
                        wave_drag_area=drag,
                        sears_haack_drag_area=sears_haack_drag,
                        mean_wave_drag_area=mean_drag,
                        open_section=bool(series.open_flags[index]),
                        step_components=model.selected_components,
                        step_component_names=names,
                        mesh_deflection=model.mesh_deflection,
                        angular_deflection=model.angular_deflection,
                        step_component_mode=model.step_component_mode,
                        method=_method_name(model),
                        cadmetrics_version=model.cadmetrics_version,
                        cadmetrics_hash=model.cadmetrics_hash,
                        warnings=warnings,
                        axis_map=model.axis_map,
                    )
                )
        return rows


def validate_section_options(
    *,
    section_count: int,
    mach: float,
    theta_count: int,
    symmetric: bool,
    alpha_deg: float = 0.0,
    beta_deg: float = 0.0,
) -> None:
    if not MIN_SECTION_COUNT <= section_count <= MAX_SECTION_COUNT:
        raise ValueError(
            f"sections must be between {MIN_SECTION_COUNT} and {MAX_SECTION_COUNT}, "
            f"got {section_count}."
        )
    if not math.isfinite(mach) or not 1.0 <= mach <= MAX_MACH:
        raise ValueError(f"Mach number must be between 1 and {MAX_MACH:g}, got {mach!r}.")
    for name, angle in (("alpha", alpha_deg), ("beta", beta_deg)):
        if not math.isfinite(angle):
            raise ValueError(f"{name} must be a finite angle in degrees, got {angle!r}.")
    if mach > 1.0:
        if not 1 <= theta_count <= MAX_THETA_COUNT:
            raise ValueError(
                f"theta count must be between 1 and {MAX_THETA_COUNT}, got {theta_count}."
            )
        if symmetric and theta_count % 2 != 0:
            raise ValueError("theta count must be even when the model is treated as symmetric.")
        if symmetric and beta_deg != 0.0:
            raise ValueError(
                "beta must be 0 when the model is treated as symmetric: sideslip makes the "
                "flow asymmetric."
            )


def wind_axes(alpha_deg: float = 0.0, beta_deg: float = 0.0) -> FloatArray:
    """Return the wind axes as the rows of a rotation matrix, in model coordinates.

    The first row is the freestream direction, the same direction as the projection
    direction for these angles: ``(cos a cos b, -sin b, sin a cos b)``. The third row is
    the lift direction, normal to the flow in the model's XZ plane, and the second row
    completes a right-handed frame. ``axes @ p`` gives a model point in wind axes and
    ``q @ axes`` takes a wind-axes point back.
    """

    return rotation_matrix(Orientation(alpha_deg=alpha_deg, beta_deg=beta_deg))


def theta_angles(theta_count: int, *, symmetric: bool = False) -> list[tuple[float, float]]:
    """Return ``(theta_deg, weight)`` pairs for equally spaced roll angles.

    The angles are ``360 * k / theta_count`` reported in (-180, 180]. Equal spacing makes
    the weighted mean the trapezoidal rule for a periodic function, which integrates every
    harmonic below ``theta_count`` exactly. With ``symmetric``, the model is assumed to be
    mirror-symmetric about the XZ plane, so theta and 180 - theta give the same section;
    only one of each pair is calculated, in [-90, 90], with twice the weight.
    """

    if theta_count < 1:
        raise ValueError("theta count must be at least 1.")
    if symmetric and theta_count % 2 != 0:
        raise ValueError("theta count must be even when the model is treated as symmetric.")
    weights: dict[int, int] = {}
    for k in range(theta_count):
        if symmetric:
            mirror = (theta_count // 2 - k) % theta_count
            # Keep whichever of the pair lies in [-90, 90].
            if _in_right_half(mirror, theta_count) and not _in_right_half(k, theta_count):
                k = mirror
        weights[k] = weights.get(k, 0) + 1
    angles = [
        (_wrap_degrees(360.0 * k / theta_count), count / theta_count)
        for k, count in weights.items()
    ]
    return sorted(angles)


def _in_right_half(k: int, count: int) -> bool:
    # True when 360 k / count lies in [-90, 90] (mod 360); compared in integers.
    return 4 * k <= count or 4 * k >= 3 * count


def _wrap_degrees(angle: float) -> float:
    wrapped = math.fmod(angle, 360.0)
    if wrapped > 180.0:
        wrapped -= 360.0
    elif wrapped <= -180.0:
        wrapped += 360.0
    return wrapped + 0.0


def cut_direction(mach: float, theta_deg: float | None) -> FloatArray:
    """Return the (unnormalized) normal ``n`` of the cutting planes ``n . p = x0``."""

    if mach <= 1.0 or theta_deg is None:
        return np.array([1.0, 0.0, 0.0])
    beta = math.sqrt(mach * mach - 1.0)
    theta = math.radians(theta_deg)
    # Exact quarter turns keep the unused axis at exactly zero.
    cos_t, sin_t = _cos_sin_degrees(theta_deg, theta)
    return np.array([1.0, -beta * cos_t, -beta * sin_t])


def _cos_sin_degrees(theta_deg: float, theta: float) -> tuple[float, float]:
    if theta_deg % 90.0 == 0.0:
        quadrant = int((theta_deg % 360.0) / 90.0)
        return ((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0))[quadrant]
    return math.cos(theta), math.sin(theta)


def prepare_section_mesh(
    model: ModelData, *, alpha_deg: float = 0.0, beta_deg: float = 0.0
) -> SectionMesh:
    """Weld and index the model mesh, expressed in the wind axes of alpha and beta."""

    axes = wind_axes(alpha_deg, beta_deg)
    vertices = np.asarray(model.vertices, dtype=float)
    if alpha_deg != 0.0 or beta_deg != 0.0:
        # A rotation keeps areas and face orientation.
        vertices = vertices @ axes.T
    faces = np.asarray(model.faces, dtype=np.int64)
    if faces.size == 0:
        empty = np.zeros((0, 3), dtype=np.int64)
        return SectionMesh(
            vertices=np.zeros((0, 3)),
            faces=empty,
            edges=np.zeros((0, 2), dtype=np.int64),
            face_edges=empty,
            closed_oriented=False,
            orientation=1.0,
            axes=axes,
        )
    welded_vertices, welded = np.unique(vertices, axis=0, return_inverse=True)
    welded = welded.reshape(-1).astype(np.int64)
    faces = welded[faces]
    keep = (
        (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 2] != faces[:, 0])
    )
    faces = faces[keep]
    vertex_count = int(welded_vertices.shape[0])
    starts = faces.reshape(-1)
    ends = faces[:, [1, 2, 0]].reshape(-1)

    low = np.minimum(starts, ends)
    high = np.maximum(starts, ends)
    keys = low * vertex_count + high
    unique_keys, edge_index = np.unique(keys, return_inverse=True)
    edges = np.column_stack((unique_keys // vertex_count, unique_keys % vertex_count))
    face_edges = edge_index.reshape(-1, 3).astype(np.int64)
    shared_edges = bool((np.bincount(edge_index) > 2).any())

    # Count each direction on the indexed edges instead of sorting twice more.
    balance = np.bincount(edge_index, weights=np.where(starts < ends, 1.0, -1.0))
    closed_oriented = bool(balance.size and not balance.any())
    orientation = 1.0
    unresolved_shells = False
    if closed_oriented:
        oriented, orientation, unresolved_shells = _orient_shells(welded_vertices, faces)
        closed_oriented = not unresolved_shells
        # Reversing (a,b,c) to (c,b,a) swaps the first two undirected edges.
        if oriented is not faces:
            flipped = oriented[:, 0] != faces[:, 0]
            face_edges[flipped] = face_edges[flipped][:, [1, 0, 2]]
            faces = oriented
    return SectionMesh(
        vertices=welded_vertices,
        faces=faces,
        edges=edges.astype(np.int64),
        face_edges=face_edges,
        closed_oriented=closed_oriented,
        orientation=orientation,
        axes=axes,
        unresolved_shells=unresolved_shells,
        shared_edges=shared_edges,
    )


def _orient_shells(vertices: FloatArray, faces: IntArray) -> tuple[IntArray, float, bool]:
    """Make every closed shell of a consistently oriented mesh face the same way.

    Within one shell the winding is consistent, but separate shells, for example STL
    files from different tools, can face opposite ways. A shell's signed volume and how
    deeply other shells enclose it tell a solid (even depth) from a cavity (odd depth),
    as the STL volume does. Solids facing inward, with their cavities, are turned
    around. Returns the faces, the remaining overall orientation, and whether the
    nesting could not be resolved.
    """

    shell_of_vertex = _vertex_components(vertices.shape[0], faces)
    labels, shell_of_face = np.unique(shell_of_vertex[faces[:, 0]], return_inverse=True)
    shell_of_face = shell_of_face.reshape(-1)
    corners = vertices[faces] - vertices.mean(axis=0)
    six_volumes = np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2]))
    shell_volumes = np.bincount(shell_of_face, weights=six_volumes, minlength=labels.size)
    tolerance = (
        np.bincount(shell_of_face, weights=np.abs(six_volumes), minlength=labels.size)
        * np.finfo(float).eps
        * 16.0
    )
    positive = shell_volumes > tolerance
    negative = shell_volumes < -tolerance
    if not (positive.any() and negative.any()):
        return faces, -1.0 if negative.any() else 1.0, False

    from cadmetrics._mesh_io import _MeshShell, _shell_depths

    if not np.all(positive | negative):
        return faces, 1.0, True
    shells = tuple(
        _MeshShell(vertices[faces[shell_of_face == index]], float(volume) / 6.0)
        for index, volume in enumerate(shell_volumes)
    )
    depths = _shell_depths(shells)
    if depths is None:
        return faces, 1.0, True
    inward = np.array(
        [(volume > 0.0) == (depth % 2 == 1) for volume, depth in zip(shell_volumes, depths)]
    )
    turn = inward[shell_of_face]
    faces = faces.copy()
    faces[turn] = faces[turn][:, ::-1]
    return faces, 1.0, False


def _vertex_components(vertex_count: int, faces: IntArray) -> IntArray:
    """Label each vertex with the smallest vertex index connected to it by faces."""

    labels = np.arange(vertex_count, dtype=np.int64)
    a = faces.reshape(-1)
    b = faces[:, [1, 2, 0]].reshape(-1)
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


@dataclass(frozen=True)
class _StationSegments:
    """Oriented crossing segments of one cutting plane, in YZ coordinates."""

    start: FloatArray
    end: FloatArray
    start_nodes: IntArray
    end_nodes: IntArray


@dataclass(frozen=True)
class SeriesCut:
    """All crossing segments of one series of parallel cutting planes."""

    direction: FloatArray
    stations: FloatArray
    segments: tuple[_StationSegments, ...]


def cut_series(mesh: SectionMesh, direction: FloatArray, section_count: int) -> SeriesCut:
    """Cut the mesh with ``section_count`` equally spaced planes ``direction . p = x0``.

    The planes run from the lowest to the highest value of ``direction . p`` on the mesh.
    A vertex exactly on a plane counts as lying past it, which is the same as moving the
    plane infinitely little toward lower ``x0``. Every crossing therefore cuts exactly two
    edges of a triangle, faces lying in a plane are never cut, the first plane is empty,
    and the last one gives the section just before the end of the body (a flat base
    included).
    """

    if mesh.faces.shape[0] == 0:
        stations = np.zeros(section_count)
        empty = _StationSegments(
            np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0, np.int64), np.zeros(0, np.int64)
        )
        return SeriesCut(direction, stations, tuple(empty for _ in range(section_count)))
    vertex_s = mesh.vertices @ direction
    face_s = vertex_s[mesh.faces]
    stations = np.linspace(float(vertex_s.min()), float(vertex_s.max()), section_count)
    face_min = face_s.min(axis=1)
    face_max = face_s.max(axis=1)
    # A face crosses plane x0 when face_min < x0 <= face_max.
    first = np.searchsorted(stations, face_min, side="right")
    last = np.searchsorted(stations, face_max, side="right") - 1
    counts = np.maximum(last - first + 1, 0)
    total = int(counts.sum())
    face_index = np.repeat(np.arange(mesh.faces.shape[0]), counts)
    offsets = np.repeat(np.cumsum(counts) - counts, counts)
    station_index = first[face_index] + (np.arange(total) - offsets)

    planes = stations[station_index]
    past = face_s[face_index] >= planes[:, None]
    lone_past = past.sum(axis=1) == 1
    lone = np.where(lone_past, np.argmax(past, axis=1), np.argmin(past, axis=1))
    edge_after = mesh.face_edges[face_index, lone]
    edge_before = mesh.face_edges[face_index, (lone + 2) % 3]
    # With counter-clockwise faces around their outward normal, the section boundary runs
    # counter-clockwise around +X in the YZ plane when it goes from the edge after a lone
    # vertex past the plane to the edge before it (and the other way round otherwise).
    start_edge = np.where(lone_past, edge_after, edge_before)
    end_edge = np.where(lone_past, edge_before, edge_after)
    start_points = _crossing_points(mesh, vertex_s, start_edge, planes)
    end_points = _crossing_points(mesh, vertex_s, end_edge, planes)

    order = np.argsort(station_index, kind="stable")
    per_station = np.bincount(station_index, minlength=section_count)
    bounds = np.concatenate(([0], np.cumsum(per_station)))
    start_points = start_points[order]
    end_points = end_points[order]
    start_edge = start_edge[order]
    end_edge = end_edge[order]
    segments = tuple(
        _StationSegments(
            start_points[bounds[i] : bounds[i + 1]],
            end_points[bounds[i] : bounds[i + 1]],
            start_edge[bounds[i] : bounds[i + 1]],
            end_edge[bounds[i] : bounds[i + 1]],
        )
        for i in range(section_count)
    )
    return SeriesCut(direction, stations, segments)


def _crossing_points(
    mesh: SectionMesh, vertex_s: FloatArray, edge: IntArray, planes: FloatArray
) -> FloatArray:
    a = mesh.edges[edge, 0]
    b = mesh.edges[edge, 1]
    t = (planes - vertex_s[a]) / (vertex_s[b] - vertex_s[a])
    va = mesh.vertices[a][:, 1:]
    vb = mesh.vertices[b][:, 1:]
    return va + t[:, None] * (vb - va)


@dataclass(frozen=True)
class SectionRegion:
    area: float
    # Shapely geometry of the section in YZ coordinates; None when empty.
    geometry: Any
    open: bool
    fallback: bool
    parity_excluded_area: bool = False


def _section_rings(shapely: Any, segments: _StationSegments) -> np.ndarray | None:
    """Join cuts by mesh edge ID, keeping distinct crossings at the same coordinates."""
    starts = segments.start_nodes.tolist()
    ends = segments.end_nodes.tolist()
    outgoing = dict(zip(starts, range(len(starts)), strict=True))
    order: list[int] = []
    lengths = []
    for first in starts:
        if first not in outgoing:
            continue
        begin = len(order)
        node = first
        while (i := outgoing.pop(node, None)) is not None:
            order.append(i)
            node = ends[i]
        if node != first or len(order) - begin < 3:
            return None
        lengths.append(len(order) - begin)
    if len(order) != len(starts):
        return None
    coords = segments.start[order]
    if len(lengths) == 1:
        return shapely.linearrings(coords[None, :, :])
    return shapely.linearrings(coords, indices=np.repeat(np.arange(len(lengths)), lengths))


def section_region(
    mesh: SectionMesh, segments: _StationSegments, *, with_geometry: bool = False
) -> SectionRegion:
    """Return the area enclosed by one plane's crossing segments.

    For a closed, consistently oriented mesh a point is inside the section when its
    winding number is at least 1, so overlapping or duplicated bodies are counted once.
    Otherwise the even-odd rule is used on the closed loops, and loose ends (from holes
    in the mesh) are ignored and reported as an open section.
    """

    import shapely

    if not len(segments.start):
        return SectionRegion(0.0, None, False, False)
    lines = None
    is_open = False
    if mesh.closed_oriented and not mesh.shared_edges:
        lines = _section_rings(shapely, segments)
        if lines is not None:
            polygons = shapely.polygons(lines)
            # With no holes, a valid MultiPolygon guarantees simple rings and
            # disjoint interiors. Nested rings also fail this test.
            shape = polygons[0] if len(lines) == 1 else shapely.multipolygons(polygons)
            # Preserve the original summation order on very thin rings,
            # where cancellation can amplify a change of starting vertex.
            if shape.is_valid and np.all(
                shapely.area(polygons) * 1e-12 >= np.finfo(float).eps * shapely.length(lines) ** 2
            ):
                inside = shapely.is_ccw(lines) == (mesh.orientation > 0)
                area = float(shapely.area(polygons[inside]).sum())
                geometry = None
                if with_geometry and inside.any():
                    geometry = shape if inside.all() else shapely.multipolygons(polygons[inside])
                return SectionRegion(area, geometry, False, False)
    elif not mesh.closed_oriented:
        nodes = np.concatenate((segments.start_nodes, segments.end_nodes))
        _, node_counts = np.unique(nodes, return_counts=True)
        is_open = bool(np.any(node_counts == 1))

    for snap in (False, True):
        start, end = segments.start, segments.end
        grid = None
        center = None
        # Far from the origin, intersection rounding can hide a winding
        # error even on the unsnapped pass. Keep the margin local.
        if snap or (
            mesh.closed_oriented
            and 8 * np.finfo(float).eps * np.abs(start[0]).max()
            > 1e-12 * np.abs(start - start[0]).max()
        ):
            low = np.minimum(start.min(axis=0), end.min(axis=0))
            high = np.maximum(start.max(axis=0), end.max(axis=0))
            center = (low + high) * 0.5
            start, end = start - center, end - center
            lines = None
            if snap:
                # About 2**-44 of the half-extent, rounded down to a binary
                # grid so coordinates already on a coarser grid stay exact.
                radius = float((high - low).max()) * 0.5
                grid = 256 * math.ulp(radius or 1.0)
        try:
            result = _node_lines(shapely, mesh, start, end, lines, grid)
            if result is None:
                continue
            filled, excluded = result
            area = float(shapely.area(filled).sum())
            geometry = None
            if with_geometry and len(filled):
                geometry = shapely.union_all(filled)
                if center is not None:
                    geometry = shapely.transform(geometry, lambda xy: xy + center)
            return SectionRegion(area, geometry, is_open, False, excluded)
        except shapely.errors.GEOSException:
            continue

    signed = _signed_areas(segments.start, segments.end, mesh.closed_oriented)
    return SectionRegion(abs(float(signed.sum())), None, is_open, True)


def _signed_areas(start: FloatArray, end: FloatArray, closed: bool) -> FloatArray:
    # Only a closed chain's sum is translation invariant. Cross the
    # translated point with the edge vector so a tiny edge contributes
    # a tiny product even when another loop is far away.
    if closed:
        start, end = start - start[0], end - start
    return 0.5 * (start[:, 0] * end[:, 1] - end[:, 0] * start[:, 1])


def _node_lines(
    shapely: Any,
    mesh: SectionMesh,
    start: FloatArray,
    end: FloatArray,
    lines: np.ndarray | None,
    grid: float | None,
) -> tuple[np.ndarray, bool] | None:
    """Return filled faces and the parity flag, or None if winding is uncertain."""
    if mesh.closed_oriented:
        triangles = _signed_areas(start, end, True)
        signed = float(triangles.sum())
        # Rounding an intersection sweeps out a strip along the boundary.
        # Keep the original segment order when this can affect the area.
        length = np.abs(end - start).sum()
        rounding = 8 * np.finfo(float).eps * np.abs(start).max()
        if rounding * length > 1e-12 * abs(signed):
            lines = None
    if lines is None:
        lines = shapely.linestrings(np.stack((start, end), axis=1))
    noded = shapely.union_all(lines, grid_size=grid)
    polygons, cuts, dangles, _invalid = shapely.polygonize_full(shapely.get_parts(noded))
    faces = shapely.get_parts(polygons)
    if mesh.closed_oriented:
        margin = max(rounding, grid or 0.0)
        areas = shapely.area(faces)
        centroids = shapely.centroid(faces)
        # Slivers between nearly coincident parts have no usable probe. Leave
        # out a negligible area. On the centred retry, a strip no wider than
        # one grid step can disappear entirely, so allow for that too.
        limit = 1e-9 * areas.sum() + (grid or 0.0) * length
        points, safe = _section_probes(shapely, faces, centroids, areas, margin, limit)
        dropped = float(areas[~safe].sum())
        if dropped > limit:
            return None

        winding = _winding_numbers(shapely.get_coordinates(points[safe]), start, end)
        # Equal-area cells can have opposite winding errors. Check both
        # the integral of winding and its first moments about a nearby point.
        weighted = winding * areas[safe]
        tolerance = 1e-11 * max(abs(signed), float(np.abs(weighted).sum())) + margin * length
        # A sliver can be covered by one layer more than any other face.
        tolerance += dropped * (np.abs(winding).max(initial=0) + 1)
        if abs(float(weighted.sum()) - signed) > tolerance:
            return None
        a, b = start - start[0], end - start[0]
        moment = triangles @ (a + b) / 3
        actual = weighted @ (shapely.get_coordinates(centroids[safe]) - start[0])
        if np.abs(actual - moment).max() > tolerance * np.abs(a).max():
            return None
        return faces[safe][winding * mesh.orientation >= 1], False

    points = shapely.get_coordinates(shapely.point_on_surface(faces))
    if not len(faces):
        return faces, False
    boundary = noded
    loose = shapely.union_all(np.concatenate((shapely.get_parts(cuts), shapely.get_parts(dangles))))
    if not loose.is_empty:
        boundary = shapely.difference(noded, loose)
    coords, line_index = shapely.get_coordinates(shapely.get_parts(boundary), return_index=True)
    # Consecutive coordinates of the same line form one boundary segment.
    same_line = line_index[:-1] == line_index[1:]
    crossings = _crossing_counts(points, coords[:-1][same_line], coords[1:][same_line])
    inside = crossings % 2 == 1
    # Parity cannot distinguish a cavity from the overlap of two solids.
    return faces[inside], not bool(inside.all())


def _section_probes(
    shapely: Any,
    faces: np.ndarray,
    centroids: np.ndarray,
    areas: np.ndarray,
    margin: float,
    limit: float,
) -> tuple[np.ndarray, np.ndarray]:
    points = centroids.copy()
    safe = _interior(shapely, faces, points, margin)
    if not safe.all():
        points[~safe] = shapely.point_on_surface(faces[~safe])
        safe[~safe] = _interior(shapely, faces[~safe], points[~safe], margin)
    if areas[~safe].sum() > limit:
        # GEOS searches along one horizontal line. If it crosses a narrow neck,
        # even a large face may leave no clearance. Triangulate the vertices
        # and take the triangle centre farthest from the boundary.
        left = np.flatnonzero(~safe)
        triangles, index = shapely.get_parts(
            shapely.delaunay_triangles(faces[left]), return_index=True
        )
        centres = shapely.centroid(triangles)
        index = left[index]
        clearance = shapely.distance(centres, shapely.boundary(faces[index]))
        clearance[~shapely.contains(faces[index], centres)] = 0.0
        order = np.argsort(clearance)
        # The last assignment to each face has the largest clearance.
        points[index[order]] = centres[order]
        safe[left] = _interior(shapely, faces[left], points[left], margin)
    return points, safe


def _interior(shapely: Any, faces: np.ndarray, points: np.ndarray, margin: float) -> np.ndarray:
    # The centroid of a concave face may be outside it. Even point_on_surface
    # can round onto the boundary of a narrow strip.
    clearance = shapely.distance(points, shapely.boundary(faces))
    return shapely.contains(faces, points) & (clearance > margin)


def _winding_numbers(points: FloatArray, start: FloatArray, end: FloatArray) -> IntArray:
    # Bound the work array even when every edge straddles every ray.
    result = np.zeros(len(points), dtype=np.int64)
    batch = max(1, 131_072 // max(1, len(start)))
    au, av = start.T
    bu, bv = end.T
    for offset in range(0, len(points), batch):
        chunk = points[offset : offset + batch]
        x, y = chunk.T[:, :, None]
        side = (bu - au) * (y - av) - (bv - av) * (x - au)
        up = (av <= y) & (y < bv) & (side > 0)
        down = (bv <= y) & (y < av) & (side < 0)
        result[offset : offset + len(chunk)] = up.sum(axis=1) - down.sum(axis=1)
    return result


def _crossing_counts(points: FloatArray, start: FloatArray, end: FloatArray) -> IntArray:
    result = np.zeros(points.shape[0], dtype=np.int64)
    for offset in range(0, points.shape[0], _PARITY_CHUNK):
        chunk = points[offset : offset + _PARITY_CHUNK]
        pu = chunk[:, 0:1]
        pv = chunk[:, 1:2]
        au, av = start[None, :, 0], start[None, :, 1]
        bu, bv = end[None, :, 0], end[None, :, 1]
        straddles = (av > pv) != (bv > pv)
        with np.errstate(divide="ignore", invalid="ignore"):
            crossing_u = au + (pv - av) * (bu - au) / (bv - av)
        result[offset : offset + chunk.shape[0]] = (straddles & (crossing_u > pu)).sum(axis=1)
    return result


def section_outline(
    model_or_mesh: ModelData | SectionMesh,
    *,
    mach: float,
    theta_deg: float | None,
    x0: float,
    alpha_deg: float = 0.0,
    beta_deg: float = 0.0,
) -> list[FloatArray]:
    """Return the outline of one section as closed 3D polylines in model coordinates."""

    import shapely

    if isinstance(model_or_mesh, SectionMesh):
        mesh = model_or_mesh
        _require_axes(mesh, alpha_deg, beta_deg)
    else:
        mesh = prepare_section_mesh(model_or_mesh, alpha_deg=alpha_deg, beta_deg=beta_deg)
    direction = cut_direction(mach, theta_deg)
    cut = _cut_single_plane(mesh, direction, x0)
    region = section_region(mesh, cut, with_geometry=True)
    if region.geometry is None:
        return []
    loops: list[FloatArray] = []
    for polygon in shapely.get_parts(region.geometry):
        rings = [polygon.exterior, *polygon.interiors]
        for ring in rings:
            yz = np.asarray(ring.coords, dtype=float)
            # Distinct mesh edges can meet the plane at the same vertex.
            yz = yz[np.r_[True, np.any(yz[1:] != yz[:-1], axis=1)]]
            x = x0 - direction[1] * yz[:, 0] - direction[2] * yz[:, 1]
            loops.append(np.column_stack((x, yz)) @ mesh.axes)
    return loops


def _require_axes(mesh: SectionMesh, alpha_deg: float, beta_deg: float) -> None:
    if not np.array_equal(mesh.axes, wind_axes(alpha_deg, beta_deg)):
        raise ValueError("The section mesh was prepared for a different alpha or beta.")


def _cut_single_plane(mesh: SectionMesh, direction: FloatArray, x0: float) -> _StationSegments:
    if mesh.faces.shape[0] == 0:
        return _StationSegments(
            np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0, np.int64), np.zeros(0, np.int64)
        )
    vertex_s = mesh.vertices @ direction
    face_s = vertex_s[mesh.faces]
    crossing = (face_s.min(axis=1) < x0) & (face_s.max(axis=1) >= x0)
    face_index = np.flatnonzero(crossing)
    planes = np.full(face_index.shape[0], float(x0))
    past = face_s[face_index] >= planes[:, None]
    lone_past = past.sum(axis=1) == 1
    lone = np.where(lone_past, np.argmax(past, axis=1), np.argmin(past, axis=1))
    edge_after = mesh.face_edges[face_index, lone]
    edge_before = mesh.face_edges[face_index, (lone + 2) % 3]
    start_edge = np.where(lone_past, edge_after, edge_before)
    end_edge = np.where(lone_past, edge_before, edge_after)
    return _StationSegments(
        _crossing_points(mesh, vertex_s, start_edge, planes),
        _crossing_points(mesh, vertex_s, end_edge, planes),
        start_edge,
        end_edge,
    )


def calculate_sections(
    model: ModelData,
    *,
    section_count: int = DEFAULT_SECTION_COUNT,
    mach: float = 1.0,
    theta_count: int = DEFAULT_THETA_COUNT,
    symmetric: bool = False,
    alpha_deg: float = 0.0,
    beta_deg: float = 0.0,
    progress_callback: Callable[[int, int], None] | None = None,
    cancel_callback: Callable[[], None] | None = None,
    mesh: SectionMesh | None = None,
) -> CrossSectionResult:
    """Calculate the cross-sectional area distribution of a loaded model.

    ``alpha_deg`` and ``beta_deg`` give the freestream direction; the sections are cut
    relative to it (see :func:`wind_axes`).
    """

    validate_section_options(
        section_count=section_count,
        mach=mach,
        theta_count=theta_count,
        symmetric=symmetric,
        alpha_deg=alpha_deg,
        beta_deg=beta_deg,
    )
    start = perf_counter()
    if mesh is None:
        mesh = prepare_section_mesh(model, alpha_deg=alpha_deg, beta_deg=beta_deg)
    else:
        _require_axes(mesh, alpha_deg, beta_deg)
    angles: list[tuple[float | None, float]]
    if mach > 1.0:
        angles = list(theta_angles(theta_count, symmetric=symmetric))
    else:
        angles = [(None, 1.0)]
    total = len(angles) * section_count
    done = 0
    series: list[SectionSeries] = []
    open_total = 0
    fallback_total = 0
    parity_excluded_area = False
    for theta_deg, weight in angles:
        if cancel_callback is not None:
            cancel_callback()
        series_start = perf_counter()
        cut = cut_series(mesh, cut_direction(mach, theta_deg), section_count)
        areas = np.zeros(section_count)
        open_flags = np.zeros(section_count, dtype=bool)
        for index, segments in enumerate(cut.segments):
            if cancel_callback is not None:
                cancel_callback()
            region = section_region(mesh, segments)
            areas[index] = region.area
            open_flags[index] = region.open
            fallback_total += int(region.fallback)
            parity_excluded_area |= region.parity_excluded_area
            done += 1
            if progress_callback is not None:
                progress_callback(done, total)
        item = SectionSeries(
            theta_deg=theta_deg,
            weight=weight,
            x=cut.stations,
            area=areas,
            open_flags=open_flags,
            elapsed_sec=perf_counter() - series_start,
        )
        open_total += item.open_sections
        series.append(item)

    warnings: list[str] = []
    if max(abs(alpha_deg), abs(beta_deg)) > FLOW_ANGLE_WARNING:
        warnings.append(
            f"The flow is more than {FLOW_ANGLE_WARNING:g}° off the X axis; the area rule and "
            "the wave drag D/q assume flow nearly along the body, so treat them as a rough "
            "reference."
        )
    if any(_blunt_start(item) for item in series):
        warnings.append(
            "The body starts with a blunt face; the wave drag D/q assumes a slender body "
            "with a pointed nose and is not meaningful here."
        )
    overlap_warning = "Areas where parts overlap may be left out of the sections."
    if open_total:
        warning = (
            f"{open_total} section(s) cross holes in the mesh; their areas include only "
            "closed outlines and may be too small."
        )
        if parity_excluded_area:
            warning += " " + overlap_warning
        warnings.append(warning)
    elif parity_excluded_area and not mesh.unresolved_shells:
        warnings.append("The mesh is open or some faces point the wrong way. " + overlap_warning)
    if mesh.unresolved_shells:
        warnings.append(
            "Closed shells in the mesh face opposite ways and cross or touch each other, so "
            "they cannot be told apart from cavities; sections are filled by even-odd parity "
            "and areas where parts overlap are left out."
        )
    if mesh.shared_edges:
        warnings.append(
            "Parts of the mesh touch or overlap along shared edges; if one of them faces "
            "inward (inside out), its sections may be partly or entirely left out."
        )
    if fallback_total:
        warnings.append(
            f"{fallback_total} section outline(s) could not be built; their areas were summed "
            "without removing overlaps."
        )
    return CrossSectionResult(
        model=model,
        mach=float(mach),
        alpha_deg=float(alpha_deg),
        beta_deg=float(beta_deg),
        section_count=section_count,
        theta_count=theta_count if mach > 1.0 else 1,
        symmetric=bool(symmetric and mach > 1.0),
        series=tuple(series),
        warnings=tuple(warnings),
        elapsed_sec=perf_counter() - start,
    )


# A nose whose first section past the tip already has this fraction of the largest area is
# treated as blunt.
_BLUNT_START_FRACTION = 0.25


def _blunt_start(series: SectionSeries) -> bool:
    if series.area.shape[0] < 2:
        return False
    max_area = series.max_area
    return max_area > 0.0 and float(series.area[1]) > _BLUNT_START_FRACTION * max_area


def wave_drag_terms(station_count: int) -> int:
    """Number of sine terms fitted to a section-area distribution.

    Truncating the series is what smooths the area curve: wave drag weights term n by n,
    so tessellation noise in the highest terms would otherwise dominate.
    """

    return max(2, min(30, (station_count - 1) // 4))


def _wave_drag_fit(
    x: FloatArray, area: FloatArray, terms: int | None
) -> tuple[FloatArray, FloatArray] | None:
    """The angles ``phi`` of the stations and the sine coefficients ``A_n`` of S'(x)."""

    if x.shape[0] < 4 or x.shape != area.shape:
        return None
    length = float(x[-1] - x[0])
    if not length > 0.0 or not np.all(np.isfinite(area)):
        return None
    count = terms if terms is not None else wave_drag_terms(x.shape[0])
    count = max(1, min(count, x.shape[0] - 1))
    phi = np.arccos(np.clip(1.0 - 2.0 * (x - x[0]) / length, -1.0, 1.0))
    basis = np.empty((x.shape[0], count))
    basis[:, 0] = length / 4.0 * (phi - np.sin(2.0 * phi) / 2.0)
    for n in range(2, count + 1):
        basis[:, n - 1] = (
            length / 4.0 * (np.sin((n - 1) * phi) / (n - 1) - np.sin((n + 1) * phi) / (n + 1))
        )
    coefficients, *_ = np.linalg.lstsq(basis, area, rcond=None)
    return phi, coefficients


def wave_drag_area(x: FloatArray, area: FloatArray, *, terms: int | None = None) -> float | None:
    """Zero-lift wave drag D/q of a slender body with the given area distribution.

    Uses the von Karman slender-body result
    ``D/q = -1/(2 pi) int int S''(x1) S''(x2) ln|x1 - x2| dx1 dx2`` in its Fourier form:
    with ``x = L (1 - cos phi) / 2`` and ``S'(x) = sum A_n sin(n phi)``,
    ``D/q = pi/4 sum n A_n^2``. The coefficients are fitted to S(x) by least squares, so
    the body is taken to start with zero area and zero slope and to end with zero slope
    (a flat base is allowed). The result is in the square of the length unit.
    """

    spectrum = wave_drag_spectrum(x, area, terms=terms)
    return None if spectrum is None else float(np.sum(spectrum))


def wave_drag_spectrum(
    x: FloatArray, area: FloatArray, *, terms: int | None = None
) -> FloatArray | None:
    """D/q of each sine term ``pi/4 n A_n^2``, from n = 1; they add up to the wave drag.

    The first term carries the base area, the second the overall size (it is all of a
    Sears-Haack body), and the higher ones the local shape: kinks, bumps, and steps.
    """

    fit = _wave_drag_fit(np.asarray(x, dtype=float), np.asarray(area, dtype=float), terms)
    if fit is None:
        return None
    _, coefficients = fit
    orders = np.arange(1, coefficients.shape[0] + 1)
    return np.asarray(math.pi / 4.0 * orders * coefficients**2, dtype=float)


def fitted_area_slope(x: FloatArray, area: FloatArray, *, terms: int | None = None) -> FloatArray:
    """dArea/dX of the sine series :func:`wave_drag_area` fits, at the stations ``x``.

    This is the slope the wave drag is computed from: smooth, without tessellation noise,
    and zero at both ends. It is zero everywhere when no series can be fitted.
    """

    x = np.asarray(x, dtype=float)
    fit = _wave_drag_fit(x, np.asarray(area, dtype=float), terms)
    if fit is None:
        return np.zeros_like(x)
    phi, coefficients = fit
    orders = np.arange(1, coefficients.shape[0] + 1)
    return np.sin(np.outer(phi, orders)) @ coefficients


def sears_haack_area(x: FloatArray, *, volume: float) -> FloatArray:
    """Sears-Haack body area at the stations ``x``, with the same length and volume."""

    x = np.asarray(x, dtype=float)
    length = float(x[-1] - x[0]) if x.size else 0.0
    if not length > 0.0 or not volume > 0.0:
        return np.zeros_like(x)
    xi = np.clip((x - x[0]) / length, 0.0, 1.0)
    max_area = 16.0 * volume / (3.0 * math.pi * length)
    return max_area * (4.0 * xi * (1.0 - xi)) ** 1.5


def sears_haack_area_slope(x: FloatArray, *, volume: float) -> FloatArray:
    """dArea/dX of the Sears-Haack body with the same length and volume."""

    x = np.asarray(x, dtype=float)
    length = float(x[-1] - x[0]) if x.size else 0.0
    if not length > 0.0 or not volume > 0.0:
        return np.zeros_like(x)
    xi = np.clip((x - x[0]) / length, 0.0, 1.0)
    max_area = 16.0 * volume / (3.0 * math.pi * length)
    return 6.0 * max_area / length * np.sqrt(4.0 * xi * (1.0 - xi)) * (1.0 - 2.0 * xi)


def sears_haack_drag_area(*, length: float, volume: float) -> float | None:
    """D/q of the minimum-wave-drag body of the given length and volume."""

    if not length > 0.0 or not volume > 0.0:
        return None
    return 128.0 * volume * volume / (math.pi * length**4)


def _weighted_mean(values: list[tuple[float, float | None]]) -> float | None:
    if not values or any(value is None for _, value in values):
        return None
    total = sum(weight for weight, _ in values)
    return sum(weight * value for weight, value in values if value is not None) / total


def _method_name(model: ModelData) -> str:
    if model.source_format == "step":
        assembly = "-assembly" if model.is_assembly else ""
        component_mode = "-subtract" if model.step_component_mode == "subtract" else ""
        return f"step{component_mode}{assembly}+mesh-sections"
    assembly = "-assembly" if model.is_assembly else ""
    return f"stl-mesh{assembly}-sections"
