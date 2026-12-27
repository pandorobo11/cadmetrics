"""Integrate non-elementary STEP faces over their actual trimming curves."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from math import fsum, isfinite
from typing import Any

import numpy as np

_MAX_EVALUATIONS = 500_000
_RELATIVE_TOLERANCE = 2e-5
_CHECK_TOLERANCE = 1e-3
_Trim = tuple[Any, int, list[float]]
_AREA_WARNING = (
    "Could not verify STEP face area accuracy. Check against your CAD tool or compare "
    "surface area with --step-metrics mesh --mesh-deflection auto-precise."
)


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
        BndLib_Add2dCurve.Add_s(curve, 1e-10, bounds)
        _, low, _, high = bounds.Get()
        for y in vs[bisect_right(vs, low) : bisect_left(vs, high)]:
            budget.spend(1)
            line = Geom2dAdaptor_Curve(Geom2d_Line(gp_Pnt2d(0, y), gp_Dir2d(1, 0)))
            hits = Geom2dInt_GInter(curve, line, 1e-10, 1e-10)
            if not hits.IsDone():
                raise ValueError("Could not intersect trimming curve")
            for i in range(1, hits.NbPoints() + 1):
                t = hits.Point(i).ParamOnFirst()
                if a < t < b:
                    ts.append(t)
    return sorted(set(ts))


def _boundary(face: Any, vs: list[float], budget: AreaBudget) -> list[_Trim]:
    from OCP.BRepAdaptor import BRepAdaptor_Curve2d
    from OCP.BRepGProp import BRepGProp_Domain
    from OCP.TopAbs import TopAbs_REVERSED

    domain = BRepGProp_Domain(face)
    edges = []
    while domain.More():
        edge = domain.Value()
        curve = BRepAdaptor_Curve2d(edge, face)
        sign = -1 if edge.Orientation() == TopAbs_REVERSED else 1
        ts = _trim_knots(curve, vs, budget)
        budget.spend(len(ts) - 1)
        edges.append((curve, sign, ts))
        domain.Next()
    return edges


def _integral(
    surface: Any,
    us: list[float],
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
                dv = sign * tangent.Y()
                if dv == 0:
                    continue
                for low, high in pairwise(us):
                    width = min(high, u) - low
                    if width <= 0:
                        break
                    budget.spend(order)
                    inner = 0.0
                    for x, w in rule:
                        evaluate(low + width * x, v, point, normal)
                        inner += w * magnitude()
                    contributions.append((b - a) * weight * dv * width * inner)
            intervals[index] = fsum(contributions)
    return intervals


def _low_order_agrees(
    area: float, surface: Any, adaptor: Any, us: list[float], edges: list[_Trim], budget: AreaBudget
) -> bool:
    """Check for features missed by both low orders, independently of the knot splits."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    tolerance = _CHECK_TOLERANCE * area
    # A separate grid across the whole domain is cheap on simple open trims.
    # Use OCC directly for loops, where even this grid can miss a narrow ridge.
    if (
        len(edges) <= 8
        and not adaptor.IsUPeriodic()
        and not adaptor.IsVPeriodic()
        and not any(curve.IsClosed() or curve.IsPeriodic() for curve, _, _ in edges)
    ):
        whole = [(curve, sign, [ts[0], ts[-1]]) for curve, sign, ts in edges]
        check = _integral(surface, [us[0], us[-1]], whole, 16, budget, None)
        if abs(abs(fsum(check.values())) - area) <= tolerance:
            return True
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(surface.GetFace(), props)
    return abs(props.Mass() - area) <= tolerance


def refined_area(face: Any, warnings: list[str], budget: AreaBudget) -> float | None:
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.GeomAbs import GeomAbs_CN

    best = None
    try:
        budget.start_face()
        surface = BRepGProp_Face(face, True)
        adaptor = BRepAdaptor_Surface(face, True)
        us = _knots(adaptor.NbUIntervals(GeomAbs_CN), adaptor.UIntervals)
        vs = _knots(adaptor.NbVIntervals(GeomAbs_CN), adaptor.VIntervals)
        edges = _boundary(surface.GetFace(), vs, budget)
        # Count only spans inside the trim. Many small patches already resolve
        # smooth surfaces with just two or three Gauss points per direction.
        dense = (len(us) - 1) * (len(vs) - 1) >= 16
        orders = (2, 3, 5, 8, 13, 16, 32, 64, 128) if dense else (8, 16, 32, 64, 128)
        values: dict[int, float] = {}
        errors: dict[int, float] = {}
        active = None
        force_high_order = False
        for order in orders:
            # Reserve the independent 13-point rule for a failed check. It
            # samples different locations from the composite eight-point rules.
            if (force_high_order and order < 13) or (not force_high_order and order == 13):
                continue
            refined = _integral(surface, us, edges, order, budget, active)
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
                    if (
                        not dense
                        or force_high_order
                        or order > 16
                        or _low_order_agrees(area, surface, adaptor, us, edges, budget)
                    ):
                        return area
                    # Recheck every interval at higher order, even those skipped above.
                    force_high_order = True
                    active = None
                    continue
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
