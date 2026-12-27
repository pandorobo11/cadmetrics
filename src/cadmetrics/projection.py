from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations
from typing import Any

import numpy as np

from cadmetrics.orientation import (
    Orientation,
    normalize_vector,
    projection_direction_for_orientation,
)
from cadmetrics.types import FloatArray, ModelData


@dataclass(frozen=True)
class ProjectionMetrics:
    area: float
    centroid_u: float | None
    centroid_v: float | None


def projected_area(
    model: ModelData,
    *,
    orientation: Orientation | None = None,
    direction: FloatArray | None = None,
) -> float:
    """Calculate orthographic 2D outline area with overlapping triangles unioned."""

    return projected_metrics(model, orientation=orientation, direction=direction).area


def projected_metrics(
    model: ModelData,
    *,
    orientation: Orientation | None = None,
    direction: FloatArray | None = None,
) -> ProjectionMetrics:
    """Calculate orthographic 2D outline area and its projected centroid."""

    try:
        import shapely
    except ImportError as exc:
        raise RuntimeError("Projected area calculation requires the 'shapely' dependency.") from exc

    if model.face_count == 0:
        return ProjectionMetrics(area=0.0, centroid_u=None, centroid_v=None)

    vertices = model.vertices
    projection_direction = np.array([1.0, 0.0, 0.0], dtype=float)

    if orientation is not None:
        projection_direction = projection_direction_for_orientation(orientation)

    if direction is not None:
        projection_direction = normalize_vector(direction)

    basis_u, basis_v = projection_basis(projection_direction)
    projected = np.column_stack((vertices @ basis_u, vertices @ basis_v))
    faces = np.asarray(model.faces, dtype=np.int64)
    triangles = projected[faces]

    # A constant u or v coordinate is exactly degenerate, at any scale.
    # Leave other cases to shapely; do not round small positive areas away.
    u = triangles[:, :, 0]
    v = triangles[:, :, 1]
    keep = ~(
        ((u[:, 0] == u[:, 1]) & (u[:, 1] == u[:, 2]))
        | ((v[:, 0] == v[:, 1]) & (v[:, 1] == v[:, 2]))
    )

    if model.is_watertight is True and _is_closed_oriented_surface(vertices, faces):
        # Every line along the projection direction crosses a closed, consistently
        # oriented surface as often front-to-back as back-to-front, so the triangles
        # of either winding sign alone already cover the whole silhouette.
        signed = (u[:, 1] - u[:, 0]) * (v[:, 2] - v[:, 0]) - (u[:, 2] - u[:, 0]) * (
            v[:, 1] - v[:, 0]
        )
        positive = keep & (signed > 0.0)
        negative = keep & (signed < 0.0)
        keep = positive if np.count_nonzero(positive) <= np.count_nonzero(negative) else negative

    if not np.any(keep):
        return ProjectionMetrics(area=0.0, centroid_u=None, centroid_v=None)

    polygons = shapely.polygons(triangles[keep])
    polygons = polygons[shapely.is_valid(polygons) & (shapely.area(polygons) > 0.0)]

    if polygons.size == 0:
        return ProjectionMetrics(area=0.0, centroid_u=None, centroid_v=None)

    outline, center = _union_polygons(shapely, polygons, projection_direction)
    centroid = outline.centroid
    u_center, v_center = centroid.x, centroid.y
    if center is not None:
        u_center += float(center[0])
        v_center += float(center[1])
    return ProjectionMetrics(area=float(outline.area), centroid_u=u_center, centroid_v=v_center)


# Snap-rounding grid sizes for the retry, relative to the outline's half-extent
# (the largest coordinate once the outline is centred on the origin). Snapping
# moves each vertex by at most half a cell, so the area changes by about
# perimeter * grid: 2**-44 kept the 16-part benchmark assembly within 6e-15
# relative. Grids near one ulp (2**-52) fail again, and the coarser second size
# is a last resort.
_UNION_RETRY_RELATIVE_GRIDS = (2.0**-44, 2.0**-34)

# A spurious hole can miss the centroid. Lost strips and corners can miss
# all four inner probes, so also sample near each edge's midpoint and ends.
# Stay just inside the edge to avoid ambiguity on rounded boundaries.
_TRIANGLE_PROBES = np.array(
    [
        [1 / 3, 1 / 3, 1 / 3],
        [0.5, 0.25, 0.25],
        [0.25, 0.5, 0.25],
        [0.25, 0.25, 0.5],
        [127 / 256, 127 / 256, 2 / 256],
        [2 / 256, 127 / 256, 127 / 256],
        [127 / 256, 2 / 256, 127 / 256],
        *permutations((239 / 256, 1 / 16, 1 / 256)),
    ]
)
# Cell centres of a 10 by 10 grid over the candidate outline.
_PROBE_GRID = (np.indices((10, 10)).reshape(2, -1) + 0.5) / 10
_MAX_MISSED_AREA_FRACTION = 1.0e-12


class ProjectionUnionError(RuntimeError):
    """The projected triangles could not be unioned into an outline."""


def _outline_matches_triangles(
    shapely: Any, polygons: np.ndarray, outline: Any, grid_size: float = 0.0
) -> bool:
    """Sample coverage in both directions. A valid GEOS polygon can still be wrong."""

    area = outline.area
    # Nested shells can cover exactly the right points but count area twice.
    if not np.isfinite(area) or area <= 0.0 or not outline.is_valid:
        return False
    x0, y0, x1, y1 = outline.bounds
    # GEOS rounds intersections in world coordinates, even when the outline
    # spans only a small fraction of its distance from the origin.
    scale = max(x1 - x0, y1 - y0, abs(x0), abs(x1), abs(y0), abs(y1))
    # Cascaded unions can snap the same boundary more than once.
    tolerance = 2 * grid_size + 8 * np.finfo(float).eps * scale
    shapely.prepare(outline)

    # Each triangle ring repeats its first vertex at the end.
    vertices = shapely.get_coordinates(polygons).reshape(-1, 4, 2)
    probes = _TRIANGLE_PROBES @ vertices[:, :3]
    missed = ~shapely.intersects_xy(outline, probes[..., 0], probes[..., 1])
    if missed.any():
        # A rounded probe of an ulp-thin triangle can lie outside it.
        # Charge only misses farther away than that rounding error. Snapping
        # can erase a few slivers, so bound their combined area, not each one.
        indices = np.nonzero(missed)[0]
        points = shapely.points(probes[missed])
        triangles = polygons[indices]
        lost = shapely.distance(outline, points) > shapely.distance(triangles, points) + tolerance
        lost_area = shapely.area(polygons[np.unique(indices[lost])]).sum()
        if lost_area > _MAX_MISSED_AREA_FRACTION * area:
            return False

    # Conversely, a filled hole or a spurious bridge can cover all triangle probes.
    u, v = _PROBE_GRID
    x, y = x0 + u * (x1 - x0), y0 + v * (y1 - y0)
    inside = shapely.contains_xy(outline, x, y)
    points = shapely.points(x[inside], y[inside])
    if not len(points) or shapely.get_num_geometries(outline) > 1:
        # Narrow or widely separated parts can fit between grid points.
        extra = shapely.point_on_surface(shapely.get_parts(outline))
        points = np.concatenate((points, extra[shapely.contains(outline, extra)]))
    tree = shapely.STRtree(polygons)
    hits, _ = tree.query(points, predicate="intersects")
    missing = np.ones(len(points), dtype=bool)
    missing[hits] = False
    if missing.any():
        unmatched = points[missing]
        nearest = polygons[tree.nearest(unmatched)]
        return bool(np.all(shapely.distance(nearest, unmatched) <= tolerance))
    return True


def _union_polygons(
    shapely: Any, polygons: np.ndarray, direction: FloatArray
) -> tuple[Any, FloatArray | None]:
    """Return the checked outline and the origin used if snap-rounding was needed.

    GEOS retries a failed floating-point overlay with snapping and its own
    snap-rounding, but those retries only handle TopologyException. Nearly
    collinear edges, such as sliver triangles whose coordinates differ by one
    ulp, can instead raise "AssertionFailedException: found two shells in
    EdgeRing list" or silently lose or add area. Retrying with an explicit tiny
    grid_size runs the snap-rounding overlay on every pairwise union, so only
    the failing directions pay for it and every other result stays
    bit-identical.
    """

    first_error: Exception | None = None
    try:
        outline = shapely.union_all(polygons)
        if _outline_matches_triangles(shapely, polygons, outline):
            return outline, None
    except shapely.errors.GEOSException as exc:
        first_error = exc

    # Snap in coordinates centred on the outline so the grid follows the
    # outline's size, not its distance from the origin.
    bounds = shapely.total_bounds(polygons)
    center = np.array([(bounds[0] + bounds[2]) / 2.0, (bounds[1] + bounds[3]) / 2.0])
    local = shapely.transform(polygons, lambda coords: coords - center)
    scale = float(np.max(np.abs(shapely.total_bounds(local))))
    if not np.isfinite(scale) or scale == 0.0:
        scale = 1.0
    reason = "even with snap-rounding retries"
    for relative_grid in _UNION_RETRY_RELATIVE_GRIDS:
        grid_size = scale * relative_grid
        try:
            outline = shapely.union_all(local, grid_size=grid_size)
            # A coarser grid cannot reliably recover an erased outline.
            if outline.is_empty:
                reason = f"and the snap-rounding retry (grid_size={grid_size!r}) erased the whole outline"
                break
            # Translating back can merge distinct intersections. Validate and
            # measure in the snapping frame and translate only the centroid.
            if _outline_matches_triangles(shapely, local, outline, grid_size):
                return outline, center
        except shapely.errors.GEOSException:
            continue

    direction_text = ", ".join(repr(float(value)) for value in direction)
    detail = str(first_error) if first_error else "outline failed the validity or coverage check"
    raise ProjectionUnionError(
        f"Could not union {polygons.size} projected triangles for projection direction "
        f"({direction_text}), {reason}: {detail}"
    ) from first_error


def _is_closed_oriented_surface(vertices: FloatArray, faces: np.ndarray) -> bool:
    """Return whether every directed edge is matched by its reverse.

    Vertices are welded by exact coordinates first, so per-face triangulations
    that duplicate shared vertices still count. Inconsistently wound faces leave
    unmatched edges and make this False.
    """

    _, welded = np.unique(vertices, axis=0, return_inverse=True)
    welded = welded.reshape(-1).astype(np.int64)
    corners = welded[faces]
    starts = corners.reshape(-1)
    ends = corners[:, [1, 2, 0]].reshape(-1)
    distinct = starts != ends
    starts = starts[distinct]
    ends = ends[distinct]
    if starts.size == 0:
        return False
    vertex_count = int(welded.max()) + 1
    forward = np.sort(starts * vertex_count + ends)
    backward = np.sort(ends * vertex_count + starts)
    return bool(np.array_equal(forward, backward))


def projection_basis(direction: FloatArray) -> tuple[FloatArray, FloatArray]:
    normal = normalize_vector(direction)
    helper = np.array([0.0, 0.0, 1.0], dtype=float)
    if abs(float(np.dot(normal, helper))) > 0.95:
        helper = np.array([0.0, 1.0, 0.0], dtype=float)

    basis_u = np.cross(helper, normal)
    basis_u = normalize_vector(basis_u)
    basis_v = np.cross(normal, basis_u)
    basis_v = normalize_vector(basis_v)
    return basis_u, basis_v
