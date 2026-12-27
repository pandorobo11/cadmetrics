"""Integrate non-elementary STEP faces over their actual trimming curves."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from math import fsum, isfinite, ulp
from typing import Any

import numpy as np

_MAX_EVALUATIONS = 500_000
_RELATIVE_TOLERANCE = 2e-5
_CHECK_TOLERANCE = 1e-3
_MAX_DISAGREEMENT = 0.05
_Trim = tuple[Any, int, list[float]]
_AREA_WARNING = (
    "Could not verify STEP face area accuracy. Check against your CAD tool or compare "
    "surface area with --step-metrics mesh --mesh-deflection auto-precise."
)


def _static(cls: Any, name: str) -> Any:
    """OCP 7 appends _s to static method names. OCP 8 drops it."""
    return getattr(cls, name + "_s", None) or getattr(cls, name)


def is_elementary(face: Any) -> bool:
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import (
        GeomAbs_Cone,
        GeomAbs_Cylinder,
        GeomAbs_Plane,
        GeomAbs_Sphere,
        GeomAbs_Torus,
    )

    try:
        kind = BRepAdaptor_Surface(face, False).GetType()
    except Exception:
        # Let the checked integration path handle malformed STEP faces.
        return False
    return kind in (
        GeomAbs_Plane,
        GeomAbs_Cylinder,
        GeomAbs_Cone,
        GeomAbs_Sphere,
        GeomAbs_Torus,
    )


@dataclass
class AreaBudget:
    """Limit additional quadrature work across all faces in a STEP load."""

    remaining: int = 16_000_000
    face_remaining: int = 0

    def start_face(self) -> None:
        if self.remaining < 2:
            raise ValueError("Model evaluation limit")
        self.face_remaining = min(_MAX_EVALUATIONS, self.remaining)

    def spend(self, count: int) -> None:
        if self.face_remaining < count:
            raise ValueError("Face evaluation limit")
        self.remaining -= count
        self.face_remaining -= count


@cache
def _gauss_rule(order: int) -> tuple[tuple[float, float], ...]:
    """Gauss-Legendre on [0, 1], using composite rules from order 16."""
    parts = order // 8 if order >= 16 else 1
    nodes, weights = np.polynomial.legendre.leggauss(order // parts)
    return tuple(
        ((i + (1 + x) / 2) / parts, w / (2 * parts))
        for i in range(parts)
        for x, w in zip(nodes.tolist(), weights.tolist(), strict=True)
    )


def _knots(count: int, fill: Any) -> list[float]:
    """Request all continuity intervals on the restricted adaptor, including periodic copies."""
    from OCP.GeomAbs import GeomAbs_CN

    try:
        from OCP.TColStd import TColStd_Array1OfReal
    except ImportError:
        from OCP.collections import Array1_double as TColStd_Array1OfReal

    if count > _MAX_EVALUATIONS:
        raise ValueError("Too many spline spans")
    values = TColStd_Array1OfReal(1, count + 1)
    fill(values, GeomAbs_CN)
    # OCP 7.8 exposes the call operator but no Value method.
    return sorted({values(i) for i in range(1, count + 2)})


def _trim_knots(curve: Any, vs: list[float], budget: AreaBudget) -> list[float]:
    from OCP.Bnd import Bnd_Box2d
    from OCP.BndLib import BndLib_Add2dCurve
    from OCP.GeomAbs import GeomAbs_CN, GeomAbs_Line
    from OCP.Geom2d import Geom2d_Line
    from OCP.Geom2dAdaptor import Geom2dAdaptor_Curve
    from OCP.Geom2dInt import Geom2dInt_GInter
    from OCP.gp import gp_Dir2d, gp_Pnt2d

    ts = _knots(curve.NbIntervals(GeomAbs_CN), curve.Intervals)
    if len(vs) <= 2:
        return ts
    a, b = ts[0], ts[-1]
    if curve.GetType() == GeomAbs_Line:
        start, end = curve.Value(a).Y(), curve.Value(b).Y()
        if start != end:
            low, high = sorted((start, end))
            for y in vs[bisect_right(vs, low) : bisect_left(vs, high)]:
                ts.append(a + (y - start) / (end - start) * (b - a))
    else:
        # Curved trims can cross one knot several times, even with equal endpoints.
        bounds = Bnd_Box2d()
        _static(BndLib_Add2dCurve, "Add")(curve, 1e-10, bounds)
        _, low, _, high = bounds.Get()
        for y in vs[bisect_right(vs, low) : bisect_left(vs, high)]:
            budget.spend(1)
            line = Geom2dAdaptor_Curve(Geom2d_Line(gp_Pnt2d(0, y), gp_Dir2d(1, 0)))
            hits = Geom2dInt_GInter(curve, line, 1e-10, 1e-10)
            if not hits.IsDone():
                raise ValueError("Could not intersect trimming curve")
            for i in range(1, hits.NbPoints() + 1):
                ts.append(hits.Point(i).ParamOnFirst())
            for i in range(1, hits.NbSegments() + 1):
                segment = hits.Segment(i)
                if segment.HasFirstPoint():
                    ts.append(segment.FirstPoint().ParamOnFirst())
                if segment.HasLastPoint():
                    ts.append(segment.LastPoint().ParamOnFirst())
        ts = [t for t in ts if a <= t <= b]
    return sorted(set(ts))


def _boundary(face: Any, budget: AreaBudget) -> tuple[Any, list[float], list[_Trim]]:
    from OCP.BRepAdaptor import BRepAdaptor_Curve2d, BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp_Domain
    from OCP.Geom2dAdaptor import Geom2dAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_BSplineCurve, GeomAbs_CN
    from OCP.GeomAdaptor import GeomAdaptor_Surface
    from OCP.TopAbs import TopAbs_REVERSED

    domain = BRepGProp_Domain(face)
    adaptor = BRepAdaptor_Surface(face, True)
    u0, u1 = adaptor.FirstUParameter(), adaptor.LastUParameter()
    v0, v1 = adaptor.FirstVParameter(), adaptor.LastVParameter()
    curves = []
    while domain.More():
        edge = domain.Value()
        curve = BRepAdaptor_Curve2d(edge, face)
        if curve.GetType() == GeomAbs_BSplineCurve and curve.IsPeriodic():
            # UVBounds and Add2dCurve can omit the part beyond the seam.
            # A nonperiodic copy of the actual arc lies inside its pole box.
            arc = curve.BSpline().Copy()
            arc.Segment(curve.FirstParameter(), curve.LastParameter(), 0.0)
            curve = Geom2dAdaptor_Curve(arc)
            for i in range(1, arc.NbPoles() + 1):
                u, v = arc.Pole(i).Coord()
                u0, u1 = min(u0, u), max(u1, u)
                v0, v1 = min(v0, v), max(v1, v)
        sign = -1 if edge.Orientation() == TopAbs_REVERSED else 1
        curves.append((curve, sign))
        domain.Next()

    adaptor = GeomAdaptor_Surface(adaptor.Surface().Surface(), u0, u1, v0, v1)
    vs = _knots(adaptor.NbVIntervals(GeomAbs_CN), adaptor.VIntervals)
    edges = []
    for curve, sign in curves:
        ts = _trim_knots(curve, vs, budget)
        budget.spend(len(ts) - 1)
        edges.append((curve, sign, ts))
    return adaptor, vs, edges


def _integral(
    surface: Any,
    us: list[float],
    vs: list[float],
    edges: list[_Trim],
    order: int,
    budget: AreaBudget,
    active: set[int] | None,
) -> dict[int, float]:
    from OCP.gp import gp_Pnt, gp_Pnt2d, gp_Vec, gp_Vec2d

    uv, tangent = gp_Pnt2d(), gp_Vec2d()
    point, normal = gp_Pnt(), gp_Vec()
    evaluate, magnitude = surface.Normal, normal.Magnitude
    rule = _gauss_rule(order)
    intervals = {}
    index = -1
    du_tol = 64 * ulp(max(1.0, abs(us[0]), abs(us[-1])))
    dv_tol = 64 * ulp(max(1.0, abs(vs[0]), abs(vs[-1])))
    u0, u1 = us[0] - du_tol, us[-1] + du_tol
    v0, v1 = vs[0] - dv_tol, vs[-1] + dv_tol
    # Green's theorem: integrate (integral from u0 to u of |Su x Sv| du) dv
    # around the oriented boundary. The edge sign accounts for holes and seams.
    for curve, sign, ts in edges:
        for a, b in pairwise(ts):
            index += 1
            if active is not None and index not in active:
                continue
            budget.spend(order)
            contributions = []
            for t, weight in rule:
                curve.D1(a + (b - a) * t, uv, tangent)
                u, v = uv.Coord()
                if not (u0 <= u <= u1 and v0 <= v <= v1):
                    raise ValueError("Trim outside surface integration bounds")
                dv = sign * tangent.Y()
                if dv == 0:
                    continue
                budget.spend(order * min(bisect_left(us, u), len(us) - 1))
                for low, high in pairwise(us):
                    width = (high if high < u else u) - low
                    if width <= 0:
                        break
                    inner = 0.0
                    for x, w in rule:
                        evaluate(low + width * x, v, point, normal)
                        inner += w * magnitude()
                    contributions.append((b - a) * weight * dv * width * inner)
            intervals[index] = fsum(contributions)
    return intervals


def _disagreement(
    area: float,
    surface: Any,
    adaptor: Any,
    us: list[float],
    vs: list[float],
    edges: list[_Trim],
    budget: AreaBudget,
) -> float:
    """Check for features missed by both low orders, independently of the knot splits."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    difference = float("inf")
    whole = [(curve, sign, [ts[0], ts[-1]]) for curve, sign, ts in edges]
    # A separate grid across the whole domain is cheap on simple open trims.
    # Use OCC directly for loops, where even this grid can miss a narrow ridge.
    if (
        len(edges) <= 8
        and budget.face_remaining >= len(edges) * 16 * 17
        and not adaptor.IsUPeriodic()
        and not adaptor.IsVPeriodic()
        and not any(curve.IsClosed() or curve.IsPeriodic() for curve, _, _ in edges)
    ):
        check = _integral(surface, [us[0], us[-1]], vs, whole, 16, budget, None)
        difference = abs(abs(fsum(check.values())) - area) / area
        if difference <= _CHECK_TOLERANCE:
            return difference
    props = GProp_GProps()
    _static(BRepGProp, "SurfaceProperties")(surface.GetFace(), props)
    difference = min(difference, abs(props.Mass() - area) / area)
    # Even OCC can miss a narrow rib. Before warning, try a uniform grid
    # with 512 samples along U, without relying on any reported knots.
    if difference > _MAX_DISAGREEMENT and budget.face_remaining >= len(edges) * 16 * 513:
        grid = np.linspace(us[0], us[-1], 33).tolist()
        check = _integral(surface, grid, vs, whole, 16, budget, None)
        difference = min(difference, abs(abs(fsum(check.values())) - area) / area)
    return difference


def refined_area(face: Any, warnings: list[str], budget: AreaBudget) -> float | None:
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.GeomAbs import GeomAbs_CN

    best = None
    try:
        budget.start_face()
        surface = BRepGProp_Face(face, True)
        adaptor, vs, edges = _boundary(surface.GetFace(), budget)
        us = _knots(adaptor.NbUIntervals(GeomAbs_CN), adaptor.UIntervals)
        # Count only spans inside the trim. Many small patches already resolve
        # smooth surfaces with just two or three Gauss points per direction.
        dense = (len(us) - 1) * (len(vs) - 1) >= 16
        orders = (2, 3, 4, 5, 8, 16, 32, 64, 128) if dense else (8, 16, 32, 64, 128)
        values: dict[int, float] = {}
        errors: dict[int, float] = {}
        active = None
        verify = False
        start = budget.remaining
        for order in orders:
            if order == 4 and not verify:
                continue
            refined = _integral(surface, us, vs, edges, order, budget, active)
            if values:
                errors.update((i, abs(val - values[i])) for i, val in refined.items())
            values.update(refined)
            area = abs(fsum(values.values()))
            if not isfinite(area) or area <= 0:
                break
            best = area
            if errors:
                tolerance = _RELATIVE_TOLERANCE * area
                if fsum(errors.values()) <= tolerance:
                    if not dense:
                        return area
                    difference = _disagreement(area, surface, adaptor, us, vs, edges, budget)
                    # OCC can miss several percent on a smooth, fluted face.
                    # Confirm a suspect two/three-point pair with a fourth
                    # order only when a comparable amount of work still fits.
                    if (
                        order == 3
                        and difference > _CHECK_TOLERANCE
                        and budget.face_remaining >= 2 * (start - budget.remaining)
                    ):
                        verify = True
                        active = None
                        continue
                    if difference > _MAX_DISAGREEMENT:
                        break
                    return area
                # Keep the errors of skipped intervals in the sum. Together
                # they can consume at most half the current tolerance.
                cutoff = tolerance / (2 * len(values))
                active = {i for i, error in errors.items() if error > cutoff}
    except Exception:
        # The budget ran out, or OCC could not evaluate this face or a pcurve.
        pass
    if _AREA_WARNING not in warnings:
        warnings.append(_AREA_WARNING)
    return best
