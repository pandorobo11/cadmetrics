from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

import cadmetrics.projection as projection
from cadmetrics.api import inspect_model
from cadmetrics.projection import _union_polygons, projected_metrics, projection_basis
from cadmetrics.types import ModelData

shapely = pytest.importorskip("shapely")
trimesh = pytest.importorskip("trimesh")

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def _model(mesh) -> ModelData:
    return replace(
        inspect_model(SAMPLES / "unit_cube/unit_cube_binary.stl"),
        vertices=np.asarray(mesh.vertices),
        faces=np.asarray(mesh.faces),
        is_watertight=bool(mesh.is_watertight),
    )


@pytest.mark.parametrize(
    "sample",
    [
        "frame_with_hole",
        "two_boxes_intersecting",
        "two_boxes_overlap_projection",
        "open_cube_missing_face",
        "sphere_r1",
    ],
)
def test_contours_match_checked_union_of_all_triangles(sample: str) -> None:
    model = inspect_model(SAMPLES / sample / f"{sample}_binary.stl")
    for direction in (np.array([1.0, 0.0, 0.0]), np.array([0.3, -0.7, 0.2])):
        direction /= np.linalg.norm(direction)
        u, v = projection_basis(direction)
        points = np.column_stack((model.vertices @ u, model.vertices @ v))
        triangles = shapely.polygons(points[model.faces])
        polygons = triangles[shapely.is_valid(triangles) & (shapely.area(triangles) > 0)]
        outline, offset = _union_polygons(shapely, polygons, direction)
        expected = np.array(outline.centroid.coords[0])
        if offset is not None:
            expected += offset
        metrics = projected_metrics(model, direction=direction)
        assert metrics.area == pytest.approx(outline.area, rel=1e-12)
        assert (metrics.centroid_u, metrics.centroid_v) == pytest.approx(expected, abs=1e-12)


def test_nested_reversed_and_flipped_faces_preserve_box_silhouette(monkeypatch) -> None:
    outer = trimesh.creation.box((1, 2, 3))
    outer.faces[0] = outer.faces[0, ::-1]
    inner = trimesh.creation.box((0.5, 1, 2))
    inner.invert()
    mesh = trimesh.util.concatenate((outer, inner))
    mesh.unmerge_vertices()
    model = _model(mesh)
    monkeypatch.setattr(projection, "_union_polygons", Mock(side_effect=AssertionError))
    direction = np.array([1.0, -2.0, 3.0])
    result = projected_metrics(model, direction=direction)
    assert result.area == pytest.approx((6 + 2 * 3 + 3 * 2) / np.sqrt(14))
    assert (result.centroid_u, result.centroid_v) == pytest.approx((0, 0), abs=1e-14)


def test_many_aligned_parts_share_projected_edges_and_ray_heights(monkeypatch) -> None:
    boxes = [
        trimesh.creation.box().apply_translation((x, 2 * y, 0)) for x in (0, 2) for y in range(64)
    ]
    model = _model(trimesh.util.concatenate(boxes))
    monkeypatch.setattr(projection, "_union_polygons", Mock(side_effect=AssertionError))
    result = projected_metrics(model)
    assert (result.area, result.centroid_u, result.centroid_v) == pytest.approx((64, 63, 0))


def test_crossing_bars_avoid_building_a_quadratic_arrangement(monkeypatch) -> None:
    bars = []
    for i in range(24):
        offset = i - 11.5
        bars.append(trimesh.creation.box((1, 24, 0.5)).apply_translation((0, 0, offset)))
        bars.append(trimesh.creation.box((1, 0.5, 24)).apply_translation((2, offset, 0)))
    model = _model(trimesh.util.concatenate(bars))
    monkeypatch.setattr(projection, "_contour_metrics", Mock(side_effect=AssertionError))
    assert projected_metrics(model).area == pytest.approx(24**2 * 0.75)


def test_edge_on_rotated_tube_avoids_iterated_noding(monkeypatch) -> None:
    # This view of the end rings can spend minutes inside GEOSNode.
    rng = np.random.default_rng(7)
    tube = trimesh.creation.annulus(0.8, 1, 2, sections=200)
    rotation = trimesh.transformations.random_rotation_matrix(rng.random(3))
    tube.apply_transform(rotation)
    # Preserve the failing direction independently of trimesh's face ordering.
    direction = np.array([0.20783351217055215, -0.1558182744227482, -0.9979586569658903])
    width_axis = np.cross(rotation[:3, 2], direction)
    width = np.ptp(tube.vertices @ (width_axis / np.linalg.norm(width_axis)))
    monkeypatch.setattr(shapely, "node", Mock(side_effect=AssertionError))
    result = projected_metrics(_model(tube), direction=direction)
    assert result.area == pytest.approx(2 * width, rel=1e-12)


def test_empty_or_fully_collapsed_mesh_has_no_centroid() -> None:
    model = _model(trimesh.creation.box())
    empty = replace(model, vertices=model.vertices[:0], faces=model.faces[:0])
    collapsed = replace(model, vertices=np.zeros_like(model.vertices))
    for case in (empty, collapsed):
        assert projected_metrics(case) == projection.ProjectionMetrics(0.0, None, None)


def test_ulp_strips_cannot_pass_on_weighted_area_alone(monkeypatch) -> None:
    # Three strips with coverages 1, 2, 1. Rounded boundary points give
    # 2, 2, 0 instead, preserving the weighted sum while losing one strip.
    h = np.spacing(1.0)
    vertices = []
    faces = []
    for index in (1, 2, 2, 3):
        n = len(vertices)
        y = 1 + index * h
        vertices.extend([(n, y, 0), (n, y, 1), (n + 1, y + h, 1), (n + 1, y + h, 0)])
        faces.extend([(n, n + 1, n + 2), (n, n + 2, n + 3)])
    model = _model(trimesh.Trimesh(vertices, faces, process=False))
    fallback = Mock(wraps=_union_polygons)
    monkeypatch.setattr(projection, "_union_polygons", fallback)
    assert projected_metrics(model).area == pytest.approx(3 * h, rel=1e-12, abs=0)
    fallback.assert_called_once()


def test_wrong_winding_retries_and_checks_the_triangle_fallback(monkeypatch) -> None:
    model = _model(trimesh.creation.box())
    wrong = Mock(return_value=np.array([1.0]))  # Both sides project onto the same square.
    monkeypatch.setattr(projection, "_winding", wrong)
    union = shapely.union_all

    def wrong_outline(geometries, **kwargs):
        if geometries[0].geom_type == "Polygon":
            return shapely.box(-1, -1, 1, 1)
        return union(geometries, **kwargs)

    monkeypatch.setattr(shapely, "union_all", wrong_outline)
    with pytest.raises(projection.ProjectionUnionError, match="coverage check"):
        projected_metrics(model)
    assert wrong.call_count == 2
