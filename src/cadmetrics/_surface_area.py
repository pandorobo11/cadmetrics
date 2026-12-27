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
    """Gauss-Legendre on [0, 1], subdividing above order eight."""
    parts = max(1, order // 8)
    nodes, weights = np.polynomial.legendre.leggauss(min(order, 8))
    return tuple(
        ((i + (1 + x) / 2) / parts, w / (2 * parts))
        for i in range(parts)
        for x, w in zip(nodes.tolist(), weights.tolist(), strict=True)
    )


def _knots(count: int, fill: Any, start: float, end: float) -> list[float]:
    try:
        from OCP.TColStd import TColStd_Array1OfReal
    except ImportError:
        from OCP.collections import Array1_double as TColStd_Array1OfReal

    # OCC returns the underlying spline's knots, which may extend beyond the trim.
    if count > _MAX_EVALUATIONS:
        raise ValueError("Too many spline spans")
    values = TColStd_Array1OfReal(1, count + 1)
    fill(values)
    # OCP 7.8 exposes the call operator but no Value method.
    knots = (values(i) for i in range(1, count + 2))
    return [start, *sorted({x for x in knots if start < x < end}), end]


def _trim_knots(surface: Any, vs: list[float], uv: Any, tangent: Any) -> list[float]:
    a, b = surface.FirstParameter(), surface.LastParameter()
    ts = _knots(surface.LIntSubs(), surface.LKnots, a, b)
    # Split straight, constant-speed edges at V knots. On curved trims these
    # interpolated crossings are only hints; refinement checks the sum.
    if len(vs) > 2:
        surface.D12d(a, uv, tangent)
        start = uv.Y()
        surface.D12d(b, uv, tangent)
        end = uv.Y()
        if start != end:
            # Avoid scanning the entire surface knot vector for every short edge.
            low, high = sorted((start, end))
            for y in vs[bisect_right(vs, low) : bisect_left(vs, high)]:
                ts.append(a + (y - start) / (end - start) * (b - a))
            return sorted(set(ts))
    return ts


def _integral(
    surface: Any,
    us: list[float],
    vs: list[float],
    order: int,
    budget: AreaBudget,
    active: set[int] | None,
) -> dict[int, float]:
    from OCP.BRepGProp import BRepGProp_Domain
    from OCP.gp import gp_Pnt, gp_Pnt2d, gp_Vec, gp_Vec2d

    domain = BRepGProp_Domain(surface.GetFace())
    uv, tangent = gp_Pnt2d(), gp_Vec2d()
    point, normal = gp_Pnt(), gp_Vec()
    evaluate, magnitude = surface.Normal, normal.Magnitude
    rule = _gauss_rule(order)
    intervals = {}
    index = -1
    # Green's theorem: integrate (integral from u0 to u of |Su x Sv| du) dv
    # around the oriented boundary. Load handles seam sides and inner wires.
    while domain.More():
        if not surface.Load(domain.Value()):
            raise ValueError("Missing trimming curve")
        domain.Next()
        for a, b in pairwise(_trim_knots(surface, vs, uv, tangent)):
            index += 1
            if active is not None and index not in active:
                continue
            budget.spend(order)
            contributions = []
            for t, weight in rule:
                surface.D12d(a + (b - a) * t, uv, tangent)
                u, v = uv.Coord()
                dv = tangent.Y()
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


def refined_area(face: Any, warnings: list[str], budget: AreaBudget) -> float | None:
    from OCP.BRepGProp import BRepGProp_Face

    best = None
    try:
        budget.start_face()
        surface = BRepGProp_Face(face, True)
        u0, u1, v0, v1 = surface.Bounds()
        us = _knots(surface.SUIntSubs(), surface.UKnots, u0, u1)
        vs = _knots(surface.SVIntSubs(), surface.VKnots, v0, v1)
        # Count only spans inside the trim. Many small patches already resolve
        # smooth surfaces with just two or three Gauss points per direction.
        orders: tuple[int, ...] = (8, 16, 32, 64, 128)
        if (len(us) - 1) * (len(vs) - 1) >= 16:
            orders = (2, 3, 5, *orders)
        values: dict[int, float] = {}
        errors: dict[int, float] = {}
        active = None
        for order in orders:
            refined = _integral(surface, us, vs, order, budget, active)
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
