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
from cadmetrics.types import FloatArray, IntArray, ModelData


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

    if direction is not None:
        normal = normalize_vector(direction)
    elif orientation is not None:
        normal = projection_direction_for_orientation(orientation)
    else:
        normal = np.array([1.0, 0.0, 0.0])
    return _project_prepared(_prepare_projection(model), normal)


@dataclass(frozen=True)
class _ProjectionMesh:
    vertices: FloatArray
    faces: IntArray
    edges: IntArray
    face_edges: IntArray
    signs: np.ndarray
    origin: FloatArray | None


def _prepare_projection(model: ModelData) -> _ProjectionMesh:
    """Build the undirected edge table once, including for open or flipped meshes."""
    vertices, inverse = np.unique(
        np.asarray(model.vertices, dtype=float), axis=0, return_inverse=True
    )
    faces = inverse.reshape(-1)[np.asarray(model.faces, dtype=np.int64).reshape(-1, 3)]
    a, b, c = faces.T
    faces = faces[(a != b) & (b != c) & (c != a)]
    n = len(vertices)
    start = faces.ravel()
    end = faces[:, [1, 2, 0]].ravel()
    keys = np.minimum(start, end) * n + np.maximum(start, end)
    unique, index = np.unique(keys, return_inverse=True)
    edges = np.column_stack((unique // n, unique % n))
    signs = np.where(start < end, 1, -1).astype(np.int8).reshape(-1, 3)

    # For a small object far from the origin, project local differences so
    # rounding the dot products doesn't consume the object's precision.
    origin = None
    if n:
        low, high = vertices.min(axis=0), vertices.max(axis=0)
        if np.max(np.abs(low)) > 1024 * np.max(high - low):
            origin = (low + high) * 0.5
            vertices -= origin
    face_edges = index.reshape(-1, 3)
    for array in (vertices, faces, edges, face_edges, signs, origin):
        if array is not None:
            array.setflags(write=False)
    return _ProjectionMesh(vertices, faces, edges, face_edges, signs, origin)


def _triangle_integrals(triangles: FloatArray) -> tuple[FloatArray, float, FloatArray]:
    """Signed double areas for winding and unsigned integrals for verification."""
    a, b, c = triangles.transpose(1, 2, 0)
    signed = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    areas = np.abs(signed) * 0.5
    moment = np.einsum("i,ijk->k", areas, triangles) / 3
    return signed, float(areas.sum()), moment


def _project_prepared(mesh: _ProjectionMesh, direction: FloatArray) -> ProjectionMetrics:
    """Use only direction-local temporaries. Sweep workers share the mesh."""
    try:
        import shapely
    except ImportError as exc:
        raise RuntimeError("Projected area calculation requires the 'shapely' dependency.") from exc

    if not len(mesh.faces):
        return ProjectionMetrics(0.0, None, None)
    u, v = projection_basis(direction)
    projected = np.column_stack((mesh.vertices @ u, mesh.vertices @ v))
    signed, total, moment = _triangle_integrals(projected[mesh.faces])
    if not signed.any():
        return ProjectionMetrics(0.0, None, None)

    result = _try_contours(shapely, mesh, projected, signed, total, moment)
    if result is None:
        # For a closed oriented surface either winding covers the outline.
        # This reduces the cost of the fallback on dense lattices.
        faces = mesh.faces
        if not np.bincount(mesh.face_edges.ravel(), weights=mesh.signs.ravel()).any():
            positive, negative = signed > 0, signed < 0
            smaller = positive if positive.sum() <= negative.sum() else negative
            if smaller.any():
                faces = faces[smaller]
        polygons = shapely.polygons(projected[faces])
        polygons = polygons[shapely.is_valid(polygons) & (shapely.area(polygons) > 0.0)]
        if not polygons.size:
            return ProjectionMetrics(0.0, None, None)
        outline, offset = _union_polygons(shapely, polygons, direction)
        area = float(outline.area)
        centroid = np.asarray(outline.centroid.coords[0])
        if offset is not None:
            centroid += offset
    else:
        area, centroid = result
    if mesh.origin is not None:
        centroid += (mesh.origin @ u, mesh.origin @ v)
    return ProjectionMetrics(area, float(centroid[0]), float(centroid[1]))


def _try_contours(
    shapely: Any,
    mesh: _ProjectionMesh,
    projected: FloatArray,
    signed: FloatArray,
    total: float,
    moment: FloatArray,
) -> tuple[float, FloatArray] | None:
    # Orient every triangle counterclockwise in projection. Interior edges
    # cancel exactly, while overlapping contours retain their multiplicity.
    # Nearly edge-on facets can form thousands of spurious contour crossings
    # (e.g. a tube's end rings seen from the side). Omit roundoff-sized
    # contributions only from the contour, charging their combined area to
    # the same budget as cells without a reliable interior point.
    tiny = np.abs(signed) <= 4 * np.finfo(float).eps * total
    omitted = float(np.abs(signed[tiny]).sum() * 0.5)
    weights = mesh.signs * np.sign(signed)[:, None]
    weights[tiny] = 0
    counts = np.bincount(mesh.face_edges.ravel(), weights=weights.ravel())
    active = counts != 0
    segments = projected[mesh.edges[active]]
    multiplicity = counts[active]
    if not len(segments):
        return None
    center = np.zeros(2)
    grid = None
    for snap in (False, True):
        if snap:
            low = segments.min(axis=(0, 1))
            high = segments.max(axis=(0, 1))
            center = (low + high) * 0.5
            grid = (high - low).max() * 0.5 * _UNION_RETRY_RELATIVE_GRIDS[0]
            # Snap the overlay only. Rounding the winding edges themselves
            # can reverse the orientation of thin triangles.
            segments = segments - center
        if len(segments) > 128:
            segments, multiplicity = _combine_segments(segments, multiplicity)
            if not len(segments):
                return None
            # A grid of crossing bars creates quadratically many cells.
            # Estimate crossings from total spans in units of the view box,
            # and switch before GEOS has to build that arrangement.
            spans = np.abs(segments[:, 1] - segments[:, 0]).sum(axis=0)
            extent = np.ptp(segments, axis=(0, 1))
            if spans.prod() > 1.5 * max(len(signed), len(segments)) * extent.prod():
                return None
        try:
            result = _contour_metrics(
                shapely, segments, multiplicity, total, moment - center * total, grid, omitted
            )
        except shapely.errors.GEOSException:
            continue
        if result is not None:
            area, centroid = result
            return area, centroid + center
    return None


def _combine_segments(segments: FloatArray, counts: FloatArray) -> tuple[FloatArray, FloatArray]:
    # Projecting down a column of identical parts can put thousands of
    # edges on the same segment. Pairwise noding would cost quadratic space.
    a, b = segments.transpose(1, 0, 2)
    reverse = (a[:, 0] > b[:, 0]) | ((a[:, 0] == b[:, 0]) & (a[:, 1] > b[:, 1]))
    segments[reverse] = segments[reverse, ::-1]
    counts[reverse] *= -1
    unique, index = np.unique(segments.reshape(-1, 4), axis=0, return_inverse=True)
    net = np.bincount(index.ravel(), weights=counts)
    active = net != 0
    return unique[active].reshape(-1, 2, 2), net[active]


def _ray_spans(
    points: FloatArray, segments: FloatArray, axis: int
) -> tuple[IntArray, IntArray, IntArray]:
    order = points[:, axis].argsort()
    heights = points[order, axis]
    start, end = np.searchsorted(heights, segments[:, :, axis].T)
    return order, np.maximum(start, end), np.cumsum(np.abs(end - start))


def _winding(points: FloatArray, segments: FloatArray, counts: FloatArray) -> FloatArray:
    """Count signed ray crossings, including only the lower endpoint."""
    a, b = segments.transpose(1, 0, 2)
    dy = b[:, 1] - a[:, 1]
    dx = b[:, 0] - a[:, 0]
    if len(points) * len(segments) < 4096:
        x, y = points.T[:, :, None]
        side = dx * (y - a[:, 1]) - dy * (x - a[:, 0])
        up = (a[:, 1] <= y) & (y < b[:, 1]) & (side > 0)
        down = (b[:, 1] <= y) & (y < a[:, 1]) & (side < 0)
        return (up @ counts) - (down @ counts)

    # Sort rays by height. Each edge spans a contiguous slice of them.
    # Enumerate only those pairs, in bounded batches even for dense grids.
    order, last, stops = _ray_spans(points, segments, 1)
    if stops[-1] > 8 * len(segments):
        # A row of parts may all share the same height. Cast vertical
        # rays instead if cheaper. Swapping axes reverses the winding.
        vertical = _ray_spans(points, segments, 0)
        if vertical[2][-1] < stops[-1]:
            order, last, stops = vertical
            points, a = points[:, ::-1], a[:, ::-1]
            dx, dy = dy, dx
            counts = -counts
    winding = np.zeros(len(points))
    batch = 131072
    for lo in range(0, int(stops[-1]), batch):
        pairs = np.arange(lo, min(lo + batch, int(stops[-1])))
        edge = np.searchsorted(stops, pairs, side="right")
        ray = order[last[edge] - (stops[edge] - pairs)]
        x, y = (points[ray] - a[edge]).T
        side = dx[edge] * y - dy[edge] * x
        hits = np.sign(side) == np.sign(dy[edge])
        winding += np.bincount(
            ray, weights=hits * np.sign(dy[edge]) * counts[edge], minlength=len(points)
        )
    return winding


def _contour_metrics(
    shapely: Any,
    segments: FloatArray,
    counts: FloatArray,
    total: float,
    moment: FloatArray,
    grid: float | None,
    omitted: float,
) -> tuple[float, FloatArray] | None:
    # GEOSNode can keep splitting nearly coincident edges for minutes on
    # an edge-on tube. Use OverlayNG, including for snap-rounded intersections.
    lines = shapely.union_all(shapely.linestrings(segments), grid_size=grid)
    cells = shapely.get_parts(shapely.polygonize(shapely.get_parts(lines)))
    if not len(cells):
        return None
    scale = np.max(np.abs(segments))
    areas = shapely.area(cells)
    # A representative of an ulp-wide strip may round onto its boundary.
    # Even the weighted area identity can then pass with the wrong union.
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        points = shapely.point_on_surface(cells)
        clearance = shapely.distance(points, shapely.boundary(cells))
    margin = max(grid or 0.0, 8 * np.finfo(float).eps * scale)
    safe = shapely.contains(cells, points) & (clearance > margin)
    dropped = omitted + areas[~safe].sum()
    cells, areas = cells[safe], areas[safe]
    if not len(cells) or not shapely.is_valid(cells).all():
        return None
    winding = _winding(shapely.get_coordinates(points[safe]), segments, counts)
    inside = winding >= 1
    area = float(areas[inside].sum())
    if area <= 0 or dropped > area * _MAX_MISSED_AREA_FRACTION or (winding < 0).any():
        return None
    centroids = shapely.get_coordinates(shapely.centroid(cells))
    # Integrating the coverage count must reproduce the input triangles'
    # total area and first moments, including every overlapping layer.
    weighted = areas * winding
    tolerance = 1e-11 * total
    if not (
        abs(weighted.sum() - total) <= tolerance
        and np.max(np.abs(weighted @ centroids - moment)) <= tolerance * scale
    ):
        return None
    centroid = areas[inside] @ centroids[inside] / area
    return area, centroid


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
