from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from cadmetrics.projection import (
    ProjectionUnionError,
    _union_polygons,
    projected_metrics,
    projection_basis,
)
from cadmetrics.types import ModelData

shapely = pytest.importorskip("shapely")

# Minimal reproduction of GEOS "AssertionFailedException: found two shells in
# EdgeRing list" from shapely.union_all. Three triangles taken from the
# 16-part scripts/benchmark_step_load.py synthetic assembly (mesh auto, metres)
# projected along alpha=180, beta=60. They are near edge-on slivers whose z
# coordinates around -3 mm differ by one ulp, so they survive the exact
# constant-coordinate filter and leave almost collinear edges for GEOS to node.
SLIVER_DIRECTION = (-0.5000000000000001, -0.8660254037844386, 0.0)
SLIVER_TRIANGLES = (
    (
        (0.06774343733048814, 0.08526808394863411, -0.002999067546002448),
        (0.0673743528562905, 0.08497225135357986, -0.0029990675460024496),
        (0.06761579853889084, 0.08534608239053511, -0.0029990675460024496),
    ),
    (
        (0.05762315558730691, 0.06844780722236073, -0.0029916113915435423),
        (0.05801395439682237, 0.0687014343279001, -0.0029990675460024496),
        (0.05804719862505165, 0.06855578184728435, -0.0029916113915435423),
    ),
    (
        (0.05147248485175474, 0.056896238313784535, -0.002999067546002448),
        (0.0513283754747617, 0.05732515807912749, -0.002999067546002448),
        (0.05147131402108774, 0.05736924878147614, -0.0029990675460024496),
    ),
)


def _triangle_model(vertices: np.ndarray) -> ModelData:
    return ModelData(
        path=Path("triangles.stl"),
        source_format="stl",
        vertices=vertices,
        faces=np.arange(vertices.shape[0], dtype=np.int64).reshape(-1, 3),
        input_unit="m",
        output_unit="m",
        volume=None,
        surface_area=None,
        base_area=None,
        is_watertight=False,
    )


@pytest.fixture
def sliver_model() -> ModelData:
    return _triangle_model(np.asarray(SLIVER_TRIANGLES, dtype=float).reshape(-1, 3))


@pytest.mark.parametrize("scale", [1.0e-9, 1.0, 1.0e3])
def test_nearly_shared_edge_does_not_lose_a_triangle(scale: float) -> None:
    # GEOS 3.13.1 returns a valid outline containing only the second triangle
    # at unit scale. The interiors are disjoint, with areas 17 and 16.
    yz = scale * np.array(
        [[[-1, 4], [-4, 2], [4, -4]], [[-4, -2], [-4, np.nextafter(2.0, 0.0)], [4, -4]]]
    )
    expected = pytest.approx(33 * scale**2, rel=1.0e-12, abs=0.0)
    outline = _union_polygons(shapely, shapely.polygons(yz), np.array([1.0, 0.0, 0.0]))
    assert outline.area == expected

    model = _triangle_model(np.column_stack((np.zeros(6), yz.reshape(-1, 2))))
    assert projected_metrics(model).area == expected


def test_retries_reject_a_spurious_hole_and_added_area(monkeypatch: pytest.MonkeyPatch) -> None:
    polygons = shapely.polygons([[(0, 0), (4, 0), (0, 4)]])
    attempts: list[float | None] = []

    def wrong_union(triangles: np.ndarray, *, grid_size: float | None = None) -> object:
        attempts.append(grid_size)
        if grid_size is None:
            # The triangle centroid remains inside, but (1, 1) has been lost.
            return triangles[0].difference(shapely.box(0.9, 0.9, 1.1, 1.1))
        # All triangle probes are covered, including after translating back.
        return shapely.box(*triangles[0].bounds)

    monkeypatch.setattr(shapely, "union_all", wrong_union)
    with pytest.raises(ProjectionUnionError, match="coverage check"):
        _union_polygons(shapely, polygons, np.array([1.0, 0.0, 0.0]))
    assert len(attempts) == 3


def test_rounded_probe_outside_sliver_does_not_trigger_retry() -> None:
    # The whole model is one ulp thick. A rounded centroid can lie below
    # the sloping edge, even though the union is exact.
    low = np.nextafter(1.0e9, np.inf)
    high = np.nextafter(low, np.inf)
    polygons = shapely.polygons([[(0, high), (1, low), (1, high)]])
    outline = _union_polygons(shapely, polygons, np.array([1.0, 0.0, 0.0]))
    assert outline.wkb == shapely.union_all(polygons).wkb


def test_rounded_intersections_far_from_origin_do_not_trigger_retry() -> None:
    # At x = 0.8 the sliver's edges intersect the vertical edge at 0.8 and
    # 1.6 ulps above y. GEOS must round both intersections to whole ulps.
    y = 1.0e8
    ulp = np.spacing(y)
    polygons = shapely.polygons(
        [
            [(0.8, y - 1), (0.8, y + 1), (1.1, y)],
            [(0, y), (1, y + ulp), (1, y + 2 * ulp)],
        ]
    )
    outline = _union_polygons(shapely, polygons, np.array([1.0, 0.0, 0.0]))
    assert outline.wkb == shapely.union_all(polygons).wkb


def test_missing_slivers_share_one_area_allowance(monkeypatch: pytest.MonkeyPatch) -> None:
    # Each sliver alone is negligible. Together they exceed the allowance.
    polygons = shapely.polygons(
        [[(x, 0), (x + 1, 0), (x, h)] for x, h in [(0, 1), (2, 6e-13), (4, 6e-13)]]
    )
    monkeypatch.setattr(shapely, "union_all", lambda triangles, **kwargs: triangles[0])
    direction = np.array([1.0, 0.0, 0.0])
    assert _union_polygons(shapely, polygons[:2], direction).area == 0.5
    with pytest.raises(ProjectionUnionError, match="coverage check"):
        _union_polygons(shapely, polygons, direction)


def _projected_polygons(model: ModelData) -> np.ndarray:
    basis_u, basis_v = projection_basis(np.asarray(SLIVER_DIRECTION))
    projected = np.column_stack((model.vertices @ basis_u, model.vertices @ basis_v))
    return shapely.polygons(projected[model.faces])


def test_projected_metrics_recovers_from_geos_assertion(sliver_model: ModelData) -> None:
    polygons = _projected_polygons(sliver_model)
    # The pairwise overlaps are below 1e-34, so the outline area is the plain sum.
    expected = float(np.sum(shapely.area(polygons)))

    metrics = projected_metrics(sliver_model, direction=np.asarray(SLIVER_DIRECTION))

    assert metrics.area == pytest.approx(expected, rel=1.0e-9, abs=0.0)
    assert metrics.centroid_u is not None and np.isfinite(metrics.centroid_u)
    assert metrics.centroid_v is not None and np.isfinite(metrics.centroid_v)


def test_projected_metrics_reports_unrecoverable_union(
    sliver_model: ModelData, monkeypatch: pytest.MonkeyPatch
) -> None:
    def always_fail(*args: object, **kwargs: object) -> object:
        raise shapely.errors.GEOSException("AssertionFailedException: synthetic failure")

    monkeypatch.setattr(shapely, "union_all", always_fail)

    with pytest.raises(ProjectionUnionError) as error:
        projected_metrics(sliver_model, direction=np.asarray(SLIVER_DIRECTION))

    message = str(error.value)
    assert "3 projected triangles" in message
    assert "even with snap-rounding retries" in message
    assert "(-0.5000000000000001, -0.8660254037844386, 0.0)" in message
    assert "synthetic failure" in message
    assert isinstance(error.value.__cause__, shapely.errors.GEOSException)


def test_projected_metrics_reports_outline_collapsed_by_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A positive, almost edge-on square is narrower than the retry grid.
    model = ModelData(
        path=Path("edge_on_square.stl"),
        source_format="stl",
        vertices=np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 1.0], [0.0, 0.0, 1.0]]),
        faces=np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64),
        input_unit="m",
        output_unit="m",
        volume=None,
        surface_area=None,
        base_area=None,
        is_watertight=False,
    )
    direction = np.array([1.0e-16, 0.0, 1.0])
    assert projected_metrics(model, direction=direction).area > 0.0
    original_union = shapely.union_all
    attempts: list[float | None] = []

    def fail_first(polygons: np.ndarray, *, grid_size: float | None = None) -> object:
        attempts.append(grid_size)
        if grid_size is None:
            raise shapely.errors.GEOSException("synthetic first-attempt failure")
        outline = original_union(polygons, grid_size=grid_size)
        assert outline.is_empty
        return outline

    monkeypatch.setattr(shapely, "union_all", fail_first)
    with pytest.raises(ProjectionUnionError, match="2 projected triangles") as error:
        projected_metrics(model, direction=direction)

    assert isinstance(error.value.__cause__, shapely.errors.GEOSException)
    assert "synthetic first-attempt failure" in str(error.value)
    assert "erased the whole outline" in str(error.value)
    # Do not try to recreate already-erased geometry with an even coarser grid.
    assert len(attempts) == 2


def test_snap_rounding_retry_is_independent_of_distance_from_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A 1 mm square 1e9 m from the origin. Scaling the retry grid by the raw
    # coordinates made it ~6e-5 m and inflated the area by about 5 %.
    offset, size = 1.0e9, 1.0e-3
    model = ModelData(
        path=Path("far_square.stl"),
        source_format="stl",
        vertices=np.array(
            [
                [0.0, offset, offset],
                [0.0, offset + size, offset],
                [0.0, offset + size, offset + size],
                [0.0, offset, offset + size],
            ]
        ),
        faces=np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64),
        input_unit="m",
        output_unit="m",
        volume=None,
        surface_area=None,
        base_area=None,
        is_watertight=False,
    )
    direction = np.array([1.0, 0.0, 0.0])
    expected = projected_metrics(model, direction=direction)
    original_union = shapely.union_all
    grid_sizes: list[float | None] = []

    def fail_first(polygons: np.ndarray, *, grid_size: float | None = None) -> object:
        grid_sizes.append(grid_size)
        if grid_size is None:
            raise shapely.errors.GEOSException("synthetic first-attempt failure")
        return original_union(polygons, grid_size=grid_size)

    monkeypatch.setattr(shapely, "union_all", fail_first)
    metrics = projected_metrics(model, direction=direction)

    assert len(grid_sizes) == 2
    assert grid_sizes[1] is not None and grid_sizes[1] < size * 1.0e-12
    assert metrics.area == pytest.approx(expected.area, rel=1.0e-9, abs=0.0)
    assert metrics.centroid_u == pytest.approx(expected.centroid_u, rel=0.0, abs=size * 1.0e-9)
    assert metrics.centroid_v == pytest.approx(expected.centroid_v, rel=0.0, abs=size * 1.0e-9)
