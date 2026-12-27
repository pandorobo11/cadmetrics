"""Integrate non-elementary STEP faces over their actual trimming curves."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from functools import cache
from itertools import pairwise
from math import fsum, isfinite
from typing import Any

import numpy as np

_MAX_EVALUATIONS = 80_000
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


@cache
def _gauss_rule(parts: int) -> tuple[tuple[float, float], ...]:
    """Composite eight-point Gauss-Legendre rule on [0, 1]."""
    nodes, weights = np.polynomial.legendre.leggauss(8)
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


def _integral(surface: Any, parts: int, budget: int) -> tuple[float, int]:
    from OCP.BRepGProp import BRepGProp_Domain
    from OCP.gp import gp_Pnt, gp_Pnt2d, gp_Vec, gp_Vec2d

    u0, u1, v0, v1 = surface.Bounds()
    us = _knots(surface.SUIntSubs(), surface.UKnots, u0, u1)
    vs = _knots(surface.SVIntSubs(), surface.VKnots, v0, v1)
    domain = BRepGProp_Domain(surface.GetFace())
    uv, tangent = gp_Pnt2d(), gp_Vec2d()
    point, normal = gp_Pnt(), gp_Vec()
    evaluate, magnitude = surface.Normal, normal.Magnitude
    rule = _gauss_rule(parts)
    contributions = []
    # Green's theorem: integrate (integral from u0 to u of |Su x Sv| du) dv
    # around the oriented boundary. Load handles seam sides and inner wires.
    while domain.More():
        if not surface.Load(domain.Value()):
            raise ValueError("Missing trimming curve")
        domain.Next()
        for a, b in pairwise(_trim_knots(surface, vs, uv, tangent)):
            budget -= len(rule)
            if budget < 0:
                raise ValueError("Face evaluation limit")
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
                    budget -= len(rule)
                    if budget < 0:
                        raise ValueError("Face evaluation limit")
                    inner = 0.0
                    for x, w in rule:
                        evaluate(low + width * x, v, point, normal)
                        inner += w * magnitude()
                    contributions.append((b - a) * weight * dv * width * inner)
    return abs(fsum(contributions)), budget


def refined_area(face: Any, warnings: list[str]) -> float | None:
    from OCP.BRepGProp import BRepGProp_Face

    best = None
    budget = _MAX_EVALUATIONS
    try:
        surface = BRepGProp_Face(face, True)
        for parts in (1, 2, 4, 8, 16):
            area, budget = _integral(surface, parts, budget)
            if not isfinite(area) or area <= 0:
                break
            if best is not None and abs(area - best) <= 2e-5 * area:
                return area
            best = area
    except Exception:
        # The budget ran out, or OCC could not evaluate this face or a pcurve.
        pass
    if _AREA_WARNING not in warnings:
        warnings.append(_AREA_WARNING)
    return best
