from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from math import isfinite
from pathlib import Path
from typing import Any

import numpy as np

from cadmetrics._mesh_io import (
    _base_source_axis,
    _native_xmax_tolerance,
    _triangle_mesh_surface_area,
)
from cadmetrics._surface_area import AreaBudget, is_elementary, refined_area


@dataclass(frozen=True)
class OcpBindings:
    Bnd_Box: Any
    BOPTools_AlgoTools3D: Any
    BRep_Builder: Any
    BRepBuilderAPI_Copy: Any
    BRepBuilderAPI_Transform: Any
    BRep_Tool: Any
    BRepAlgoAPI_Cut: Any
    BRepAlgoAPI_Fuse: Any
    BRepBndLib: Any
    BRepCheck_Analyzer: Any
    BRepClass3d_SolidClassifier: Any
    BRepGProp: Any
    BRepGProp_Face: Any
    BRepMesh_IncrementalMesh: Any
    GProp_GProps: Any
    IFSelect_RetDone: Any
    IntCurvesFace_ShapeIntersector: Any
    IntTools_Context: Any
    STEPControl_Reader: Any
    TColStd_SequenceOfAsciiString: Any
    TopAbs_FACE: Any
    TopAbs_IN: Any
    TopAbs_REVERSED: Any
    TopAbs_SHELL: Any
    TopAbs_SOLID: Any
    TopExp_Explorer: Any
    TopLoc_Location: Any
    TopoDS: Any
    TopoDS_Compound: Any
    TopTools_ListOfShape: Any
    TopTools_MapOfShape: Any
    gp_Dir: Any
    gp_Lin: Any
    gp_Pnt: Any
    gp_Pnt2d: Any
    gp_Trsf: Any
    gp_Vec: Any


@cache
def load_ocp_bindings() -> OcpBindings:
    try:
        from OCP.Bnd import Bnd_Box
        from OCP.BOPTools import BOPTools_AlgoTools3D
        from OCP.BRep import BRep_Builder, BRep_Tool
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy, BRepBuilderAPI_Transform
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
        from OCP.BRepBndLib import BRepBndLib
        from OCP.BRepCheck import BRepCheck_Analyzer
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
        from OCP.BRepGProp import BRepGProp, BRepGProp_Face
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        from OCP.GProp import GProp_GProps
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        from OCP.IntTools import IntTools_Context
        from OCP.STEPControl import STEPControl_Reader

        try:
            from OCP.TColStd import TColStd_SequenceOfAsciiString
        except ImportError:
            # OCP 8 exposes the underlying NCollection specialization directly.
            from OCP.collections import (
                Sequence_TCollection_AsciiString as TColStd_SequenceOfAsciiString,
            )
        from OCP.TopAbs import (
            TopAbs_FACE,
            TopAbs_IN,
            TopAbs_REVERSED,
            TopAbs_SHELL,
            TopAbs_SOLID,
        )
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopLoc import TopLoc_Location
        from OCP.TopoDS import TopoDS, TopoDS_Compound

        try:
            from OCP.TopTools import TopTools_ListOfShape, TopTools_MapOfShape
        except ImportError:
            # OCP 8 exports these NCollection specializations from collections.
            from OCP.collections import (
                List_TopoDS_Shape as TopTools_ListOfShape,
                Map_TopoDS_Shape_TopTools_ShapeMapHasher as TopTools_MapOfShape,
            )
        from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec
    except ImportError as exc:
        if isinstance(exc, ModuleNotFoundError) and exc.name == "OCP":
            raise RuntimeError(
                "STEP support requires the optional dependency: cadmetrics[step]."
            ) from exc
        raise RuntimeError(
            f"STEP support found OCP, but its required bindings could not be loaded: {exc}"
        ) from exc

    return OcpBindings(
        Bnd_Box=Bnd_Box,
        BOPTools_AlgoTools3D=BOPTools_AlgoTools3D,
        BRep_Builder=BRep_Builder,
        BRepBuilderAPI_Copy=BRepBuilderAPI_Copy,
        BRepBuilderAPI_Transform=BRepBuilderAPI_Transform,
        BRep_Tool=BRep_Tool,
        BRepAlgoAPI_Cut=BRepAlgoAPI_Cut,
        BRepAlgoAPI_Fuse=BRepAlgoAPI_Fuse,
        BRepBndLib=BRepBndLib,
        BRepCheck_Analyzer=BRepCheck_Analyzer,
        BRepClass3d_SolidClassifier=BRepClass3d_SolidClassifier,
        BRepGProp=BRepGProp,
        BRepGProp_Face=BRepGProp_Face,
        BRepMesh_IncrementalMesh=BRepMesh_IncrementalMesh,
        GProp_GProps=GProp_GProps,
        IFSelect_RetDone=IFSelect_RetDone,
        IntCurvesFace_ShapeIntersector=IntCurvesFace_ShapeIntersector,
        IntTools_Context=IntTools_Context,
        STEPControl_Reader=STEPControl_Reader,
        TColStd_SequenceOfAsciiString=TColStd_SequenceOfAsciiString,
        TopAbs_FACE=TopAbs_FACE,
        TopAbs_IN=TopAbs_IN,
        TopAbs_REVERSED=TopAbs_REVERSED,
        TopAbs_SHELL=TopAbs_SHELL,
        TopAbs_SOLID=TopAbs_SOLID,
        TopExp_Explorer=TopExp_Explorer,
        TopLoc_Location=TopLoc_Location,
        TopoDS=TopoDS,
        TopoDS_Compound=TopoDS_Compound,
        TopTools_ListOfShape=TopTools_ListOfShape,
        TopTools_MapOfShape=TopTools_MapOfShape,
        gp_Dir=gp_Dir,
        gp_Lin=gp_Lin,
        gp_Pnt=gp_Pnt,
        gp_Pnt2d=gp_Pnt2d,
        gp_Trsf=gp_Trsf,
        gp_Vec=gp_Vec,
    )


def _ocp_bounding_box_diagonal(
    bounds: tuple[float, float, float, float, float, float],
) -> float:
    xmin, ymin, zmin, xmax, ymax, zmax = bounds
    diagonal = float(np.linalg.norm([xmax - xmin, ymax - ymin, zmax - zmin]))
    return diagonal if isfinite(diagonal) and diagonal >= 0.0 else 1.0


def _ocp_xmax_base_area(
    shape: Any,
    *,
    shape_bounds: tuple[float, float, float, float, float, float],
    base_axis_map: str,
    scale: float,
    native_diagonal: float,
    relative_tolerance: float,
    ocp: OcpBindings,
    watertight: bool,
    warnings: list[str],
    budget: AreaBudget,
    excluded_faces: Sequence[Any] = (),
) -> tuple[float, bool, bool]:
    try:
        source_axis, sign = _base_source_axis(base_axis_map)
        tolerance = _native_xmax_tolerance(
            native_diagonal=native_diagonal,
            scale=scale,
            relative_tolerance=relative_tolerance,
        )
        target = shape_bounds[source_axis + 3] if sign > 0.0 else shape_bounds[source_axis]
        explorer = ocp.TopExp_Explorer(shape, ocp.TopAbs_FACE)
        face_method = getattr(ocp.TopoDS, "Face_s", None) or getattr(ocp.TopoDS, "Face")
        excluded_face_set = _OcpShapeSet(excluded_faces)
        native_area = 0.0

        while explorer.More():
            face = face_method(explorer.Current())
            if face in excluded_face_set or _outside_base_band(
                face, source_axis, sign, target, tolerance, ocp
            ):
                explorer.Next()
                continue
            face_bounds = _ocp_bounds(face, Bnd_Box=ocp.Bnd_Box, BRepBndLib=ocp.BRepBndLib)
            face_min = face_bounds[source_axis]
            face_max = face_bounds[source_axis + 3]
            if abs(face_min - target) <= tolerance and abs(face_max - target) <= tolerance:
                if watertight:
                    # BRepGProp_Face.Normal includes the face orientation.
                    surface = ocp.BRepGProp_Face(face)
                    u0, u1, v0, v1 = surface.Bounds()
                    normal = ocp.gp_Vec()
                    surface.Normal((u0 + u1) / 2, (v0 + v1) / 2, ocp.gp_Pnt(), normal)
                    if sign * normal.Coord()[source_axis] <= 0:
                        explorer.Next()
                        continue
                area = _ocp_shapes_surface_area([face], ocp=ocp, warnings=warnings, budget=budget)
                if area is None:
                    return 0.0, False, True
                if area > 0.0:
                    native_area += area
            explorer.Next()
        return native_area * scale * scale, native_area > 0, False
    except Exception:
        return 0.0, False, True


def _loose_ocp_box(shape: Any, ocp: OcpBindings) -> Any:
    box = ocp.Bnd_Box()
    add = getattr(ocp.BRepBndLib, "Add_s", None) or getattr(ocp.BRepBndLib, "Add")
    add(shape, box, False)
    return box


def _outside_base_band(
    face: Any, axis: int, sign: float, target: float, tolerance: float, ocp: OcpBindings
) -> bool:
    # Add encloses the face, including its modelling tolerance. A loose box
    # can only rule out a face, never establish that it belongs to the base.
    try:
        box = _loose_ocp_box(face, ocp)
        corner = box.CornerMax() if sign > 0 else box.CornerMin()
        return sign * (target - float(corner.Coord()[axis])) > tolerance
    except Exception:
        return False


def _ocp_bounds(
    shape: Any,
    *,
    Bnd_Box: Any,
    BRepBndLib: Any,
) -> tuple[float, float, float, float, float, float]:
    box = Bnd_Box()
    _add_ocp_bounds(shape, box, BRepBndLib)
    # OCP 8's Get() selects an unbound Bnd_Box::Limits overload. Both versions'
    # corner accessors include the same gap and reject void boxes, just like Get().
    minimum, maximum = box.CornerMin(), box.CornerMax()
    return (
        float(minimum.X()),
        float(minimum.Y()),
        float(minimum.Z()),
        float(maximum.X()),
        float(maximum.Y()),
        float(maximum.Z()),
    )


def _add_ocp_bounds(shape: Any, box: Any, BRepBndLib: Any) -> None:
    add_optimal = getattr(BRepBndLib, "AddOptimal_s", None) or getattr(
        BRepBndLib, "AddOptimal", None
    )
    if add_optimal is not None:
        try:
            add_optimal(shape, box, False, False)
            return
        except Exception:
            pass
    add_method = getattr(BRepBndLib, "Add_s", None) or getattr(BRepBndLib, "Add")
    add_method(shape, box)


def _scaled_output_bounds(
    native_bounds: tuple[float, float, float, float, float, float],
    scale: float,
) -> tuple[float, float, float, float, float, float]:
    xmin, ymin, zmin, xmax, ymax, zmax = native_bounds
    return (
        _clean_bound(xmin * scale),
        _clean_bound(xmax * scale),
        _clean_bound(ymin * scale),
        _clean_bound(ymax * scale),
        _clean_bound(zmin * scale),
        _clean_bound(zmax * scale),
    )


def _clean_bound(value: float) -> float:
    return 0.0 if abs(value) <= 1.0e-9 else value


# OpenCascade's general fuse can misclassify faces where curved solids touch
# tangentially (for example a torus resting on a cylinder) and still return a
# valid shape whose volume is badly wrong. A fuzzy value slightly above the
# modelling tolerance makes such near-coincidences robust; the result must then
# pass BRepCheck and match the input solids at sample points before it is trusted.
# The kernel always works in millimetres, so the fuzzy values are absolute: a
# value scaled by the assembly size would merge real gaps between nearby parts
# once a far-away part is added, changing the surface area.
_UNION_FUZZY_VALUES_MM = (1.0e-5, 1.0e-4)
_UNION_CHECK_SAMPLES_PER_SOLID = 4
_UNION_CHECK_INTERIOR_POINTS_PER_SOLID = 2
_UNION_CHECK_INTERIOR_FACES_PER_SOLID = 4
_UNION_CHECK_MAX_MISMATCH_FRACTION = 0.01
_UNION_CHECK_SEED = 0
_UNION_CHECK_TOLERANCE = 1.0e-7


def _boolean_union_ocp_solids(
    shape: Any,
    *,
    BRepAlgoAPI_Fuse: Any,
    TopAbs_SOLID: Any,
    TopExp_Explorer: Any,
    TopoDS: Any,
) -> tuple[Any, bool | None]:
    solids = _extract_ocp_solids(
        shape,
        TopAbs_SOLID=TopAbs_SOLID,
        TopExp_Explorer=TopExp_Explorer,
        TopoDS=TopoDS,
    )
    if len(solids) <= 1:
        return shape, False

    ocp = load_ocp_bindings()
    for fuzzy_value in _UNION_FUZZY_VALUES_MM:
        fused = _fuse_ocp_solids(
            solids,
            fuzzy_value=fuzzy_value,
            BRepAlgoAPI_Fuse=BRepAlgoAPI_Fuse,
            TopTools_ListOfShape=ocp.TopTools_ListOfShape,
        )
        if fused is None or not _ocp_shape_is_valid(fused, ocp.BRepCheck_Analyzer):
            continue
        if _ocp_union_matches_solids(fused, solids, ocp=ocp):
            return fused, True

    return shape, None


def _ocp_shape_is_valid(shape: Any, BRepCheck_Analyzer: Any) -> bool:
    try:
        return bool(BRepCheck_Analyzer(shape).IsValid())
    except Exception:
        return False


def _fuse_ocp_solids(
    solids: Sequence[Any],
    *,
    fuzzy_value: float,
    BRepAlgoAPI_Fuse: Any,
    TopTools_ListOfShape: Any,
) -> Any | None:
    # Fuse all solids in one General Fuse run: a pairwise loop re-intersects the growing
    # result against every remaining solid, which is quadratic in the solid count.
    arguments = TopTools_ListOfShape()
    arguments.Append(solids[0])
    tools = TopTools_ListOfShape()
    for solid in solids[1:]:
        tools.Append(solid)

    fuse = BRepAlgoAPI_Fuse()
    fuse.SetArguments(arguments)
    fuse.SetTools(tools)
    fuse.SetFuzzyValue(fuzzy_value)
    if hasattr(fuse, "SetRunParallel"):
        fuse.SetRunParallel(True)
    fuse.Build()
    if not fuse.IsDone():
        return None
    try:
        fuse.SimplifyResult(True, True, 1.0e-7)
    except Exception:
        pass
    return fuse.Shape()


def _ocp_union_matches_solids(union: Any, input_solids: Sequence[Any], *, ocp: OcpBindings) -> bool:
    """Check that sample points inside the union are the points inside some input solid.

    A volume bound such as max(part) <= union <= sum(parts) misses real failures
    (a union collapsing onto its largest part, or an overlap that is kept twice),
    whereas a misclassified region shows up as disagreeing sample points.

    Every input solid contributes points that its own classifier puts inside it,
    found along lines through points on its faces so thin walls are hit too; the
    union fails when it loses all of them, or when no such point can be found.
    Each solid also contributes random points in its bounding box, compared
    against all inputs, to catch volume the union gained. Input solids are small,
    so the exact solid classifier is cheap for them; the union can have thousands
    of faces, so it is classified by ray-crossing parity. A check that cannot run
    returns False: an unverified union is not trusted.
    """
    try:
        input_bounds = np.array(
            [
                _ocp_bounds(solid, Bnd_Box=ocp.Bnd_Box, BRepBndLib=ocp.BRepBndLib)
                for solid in input_solids
            ]
        )
        if input_bounds.size == 0 or not np.all(np.isfinite(input_bounds)):
            return False
        union_intersector = ocp.IntCurvesFace_ShapeIntersector()
        union_intersector.Load(union, _UNION_CHECK_TOLERANCE)
        # A skewed direction avoids running rays along axis-aligned faces and edges.
        ray_direction = ocp.gp_Dir(0.5873, 0.5703, 0.5803)
        classifiers: dict[int, Any] = {}
        rng = np.random.default_rng(_UNION_CHECK_SEED)

        def classifier_for(index: int) -> Any:
            classifier = classifiers.get(index)
            if classifier is None:
                classifier = ocp.BRepClass3d_SolidClassifier(input_solids[index])
                classifiers[index] = classifier
            return classifier

        def inside_inputs(point: np.ndarray) -> bool:
            ocp_point = ocp.gp_Pnt(*(float(value) for value in point))
            candidates = np.flatnonzero(
                np.all((input_bounds[:, :3] <= point) & (point <= input_bounds[:, 3:]), axis=1)
            )
            for index in candidates.tolist():
                classifier = classifier_for(index)
                classifier.Perform(ocp_point, _UNION_CHECK_TOLERANCE)
                if classifier.State() == ocp.TopAbs_IN:
                    return True
            return False

        def inside_union(point: np.ndarray) -> bool:
            ocp_point = ocp.gp_Pnt(*(float(value) for value in point))
            union_intersector.Perform(ocp.gp_Lin(ocp_point, ray_direction), 0.0, float("inf"))
            if not union_intersector.IsDone():
                raise RuntimeError("union ray intersection did not complete")
            return union_intersector.NbPnt() % 2 == 1

        tested = 0
        mismatches = 0
        for index, (solid, bounds) in enumerate(zip(input_solids, input_bounds)):
            interior_points = _ocp_points_inside_solid(
                solid,
                classifier_for(index),
                reach=2.0 * float(np.linalg.norm(bounds[3:] - bounds[:3])) + 1.0,
                rng=rng,
                ocp=ocp,
            )
            if not interior_points:
                return False
            lost = sum(not inside_union(point) for point in interior_points)
            if lost == len(interior_points):
                return False
            tested += len(interior_points)
            mismatches += lost
            for _ in range(_UNION_CHECK_SAMPLES_PER_SOLID):
                point = rng.uniform(bounds[:3], bounds[3:])
                tested += 1
                mismatches += inside_inputs(point) != inside_union(point)
    except Exception:
        return False
    return mismatches <= _UNION_CHECK_MAX_MISMATCH_FRACTION * tested


def _ocp_points_inside_solid(
    solid: Any,
    classifier: Any,
    *,
    reach: float,
    rng: np.random.Generator,
    ocp: OcpBindings,
) -> list[np.ndarray]:
    """Return points that ``classifier`` puts strictly inside ``solid``.

    A line through a point on one of the solid's faces crosses its boundary there,
    so a segment between neighbouring crossings lies in the material next to that
    face, however thin the wall is. Random points in the bounding box would mostly
    miss thin or hollow solids.
    """
    intersector = ocp.IntCurvesFace_ShapeIntersector()
    intersector.Load(solid, _UNION_CHECK_TOLERANCE)
    context = ocp.IntTools_Context()
    # OCP 7 exposes static methods with an ``_s`` suffix; OCP 8 drops it.
    point_in_face = getattr(ocp.BOPTools_AlgoTools3D, "PointInFace_s", None) or getattr(
        ocp.BOPTools_AlgoTools3D, "PointInFace"
    )
    face_method = getattr(ocp.TopoDS, "Face_s", None) or getattr(ocp.TopoDS, "Face")
    points: list[np.ndarray] = []
    faces = _explore_ocp_subshapes(solid, ocp.TopAbs_FACE, ocp.TopExp_Explorer)
    for face in faces[:_UNION_CHECK_INTERIOR_FACES_PER_SOLID]:
        face_point = ocp.gp_Pnt()
        if point_in_face(face_method(face), face_point, ocp.gp_Pnt2d(), context):
            continue
        origin = np.array([face_point.X(), face_point.Y(), face_point.Z()])
        direction = rng.normal(size=3)
        direction /= np.linalg.norm(direction)
        intersector.Perform(
            ocp.gp_Lin(face_point, ocp.gp_Dir(*(float(value) for value in direction))),
            -reach,
            reach,
        )
        if not intersector.IsDone():
            raise RuntimeError("solid ray intersection did not complete")
        parameters = sorted(intersector.WParameter(i) for i in range(1, intersector.NbPnt() + 1))
        for start, end in zip(parameters, parameters[1:]):
            if end - start <= 1.0e3 * _UNION_CHECK_TOLERANCE:
                continue
            point = origin + 0.5 * (start + end) * direction
            classifier.Perform(
                ocp.gp_Pnt(*(float(value) for value in point)), _UNION_CHECK_TOLERANCE
            )
            if classifier.State() == ocp.TopAbs_IN:
                points.append(point)
                break
        if len(points) >= _UNION_CHECK_INTERIOR_POINTS_PER_SOLID:
            break
    return points


def _ocp_shape_is_watertight(
    shape: Any,
    *,
    already_valid: bool,
    BRepCheck_Analyzer: Any,
    BRep_Tool: Any,
    TopAbs_FACE: Any,
    TopAbs_SHELL: Any,
    TopAbs_SOLID: Any,
    TopExp_Explorer: Any,
) -> bool:
    if not already_valid and not _ocp_shape_is_valid(shape, BRepCheck_Analyzer):
        return False

    solids = _explore_ocp_subshapes(shape, TopAbs_SOLID, TopExp_Explorer)
    if not solids:
        return False

    solid_faces = _OcpShapeSet()
    # BRepCheck_Analyzer.IsValid() covers the shape and all its subshapes.
    # Still require closed shells and account for loose faces separately.
    for solid in solids:
        shells = _explore_ocp_subshapes(solid, TopAbs_SHELL, TopExp_Explorer)
        if not shells:
            return False
        try:
            if any(not BRep_Tool.IsClosed_s(shell) for shell in shells):
                return False
        except Exception:
            return False
        solid_faces.update(_explore_ocp_subshapes(solid, TopAbs_FACE, TopExp_Explorer))

    all_faces = _explore_ocp_subshapes(shape, TopAbs_FACE, TopExp_Explorer)
    return all(face in solid_faces for face in all_faces)


def _explore_ocp_subshapes(shape: Any, shape_type: Any, TopExp_Explorer: Any) -> list[Any]:
    subshapes: list[Any] = []
    explorer = TopExp_Explorer(shape, shape_type)
    while explorer.More():
        subshapes.append(explorer.Current())
        explorer.Next()
    return subshapes


def _ocp_shape_has_subshape(shape: Any, shape_type: Any, TopExp_Explorer: Any) -> bool:
    try:
        explorer = TopExp_Explorer(shape, shape_type)
        return bool(explorer.More())
    except Exception:
        return False


def _ocp_surface_area(
    shape: Any, *, ocp: OcpBindings, warnings: list[str], budget: AreaBudget | None = None
) -> float | None:
    faces = _explore_ocp_subshapes(shape, ocp.TopAbs_FACE, ocp.TopExp_Explorer)
    return _ocp_shapes_surface_area(
        faces, ocp=ocp, warnings=warnings, budget=budget or AreaBudget(), whole=shape
    )


def _ocp_shapes_surface_area(
    shapes: Sequence[Any],
    *,
    ocp: OcpBindings,
    warnings: list[str],
    budget: AreaBudget,
    whole: Any = None,
) -> float | None:
    face_method = getattr(ocp.TopoDS, "Face_s", None) or getattr(ocp.TopoDS, "Face")
    faces = [face_method(shape) for shape in shapes]
    elementary = [is_elementary(face) for face in faces]
    if whole is not None and all(elementary):
        # Keep OCC's original summation (including its rounding) for these models.
        return _ocp_shape_metric(whole, ocp.GProp_GProps, ocp.BRepGProp, "SurfaceProperties")
    total = 0.0
    for face, simple in zip(faces, elementary, strict=True):
        area = None if simple else refined_area(face, warnings, budget)
        if area is None:
            area = _ocp_shape_metric(face, ocp.GProp_GProps, ocp.BRepGProp, "SurfaceProperties")
        if area is None:
            return None
        total += area
    return total


def _extract_ocp_solids(
    shape: Any,
    *,
    TopAbs_SOLID: Any,
    TopExp_Explorer: Any,
    TopoDS: Any,
) -> list[Any]:
    solids = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    solid_method = getattr(TopoDS, "Solid_s", None) or getattr(TopoDS, "Solid")

    while explorer.More():
        solids.append(solid_method(explorer.Current()))
        explorer.Next()
    return solids


def _extract_ocp_non_solid_faces(
    shape: Any,
    solids: Sequence[Any],
    *,
    TopAbs_FACE: Any,
    TopExp_Explorer: Any,
) -> list[Any]:
    solid_faces = _OcpShapeSet(
        face
        for solid in solids
        for face in _explore_ocp_subshapes(solid, TopAbs_FACE, TopExp_Explorer)
    )
    return [
        face
        for face in _explore_ocp_subshapes(shape, TopAbs_FACE, TopExp_Explorer)
        if face not in solid_faces
    ]


def _resolve_step_component_selection(
    step_components: tuple[int, ...] | None,
    component_count: int,
) -> tuple[int, ...]:
    if component_count == 0:
        if step_components is not None:
            raise ValueError("STEP component selection is only available for solid components.")
        return ()
    if step_components is None:
        return tuple(range(1, component_count + 1))

    selected = tuple(dict.fromkeys(int(index) for index in step_components))
    if not selected:
        raise ValueError("Select at least one STEP component.")
    invalid = [index for index in selected if index < 1 or index > component_count]
    if invalid:
        raise ValueError(
            "STEP component index out of range: "
            f"{', '.join(str(index) for index in invalid)} "
            f"(available: 1..{component_count})"
        )
    return selected


def _shape_from_selected_components(
    original_shape: Any,
    solids: list[Any],
    selected_components: tuple[int, ...],
    *,
    BRep_Builder: Any,
    TopoDS_Compound: Any,
) -> Any:
    if not selected_components or len(selected_components) == len(solids):
        return original_shape
    if len(selected_components) == 1:
        return solids[selected_components[0] - 1]

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for component_index in selected_components:
        builder.Add(compound, solids[component_index - 1])
    return compound


def _build_step_component_shape(
    original_shape: Any,
    solids: list[Any],
    selected_components: tuple[int, ...],
    *,
    component_mode: str,
    BRepAlgoAPI_Cut: Any,
    BRepAlgoAPI_Fuse: Any,
    BRep_Builder: Any,
    TopAbs_FACE: Any,
    TopAbs_SOLID: Any,
    TopExp_Explorer: Any,
    TopoDS: Any,
    TopoDS_Compound: Any,
) -> tuple[Any, bool | None, list[Any] | None, list[Any] | None]:
    enabled_shape = _shape_from_selected_components(
        original_shape,
        solids,
        selected_components,
        BRep_Builder=BRep_Builder,
        TopoDS_Compound=TopoDS_Compound,
    )
    enabled_shape, unioned = _boolean_union_ocp_solids(
        enabled_shape,
        BRepAlgoAPI_Fuse=BRepAlgoAPI_Fuse,
        TopAbs_SOLID=TopAbs_SOLID,
        TopExp_Explorer=TopExp_Explorer,
        TopoDS=TopoDS,
    )
    if component_mode == "filter" or not solids or len(selected_components) == len(solids):
        return enabled_shape, unioned, None, None
    if unioned is None:
        raise ValueError(
            "Could not boolean-union enabled STEP components before subtraction: "
            f"{', '.join(str(index) for index in selected_components)}"
        )

    selected = set(selected_components)
    disabled_components = tuple(
        index for index in range(1, len(solids) + 1) if index not in selected
    )
    disabled_shape = _shape_from_selected_components(
        original_shape,
        solids,
        disabled_components,
        BRep_Builder=BRep_Builder,
        TopoDS_Compound=TopoDS_Compound,
    )
    disabled_shape, disabled_unioned = _boolean_union_ocp_solids(
        disabled_shape,
        BRepAlgoAPI_Fuse=BRepAlgoAPI_Fuse,
        TopAbs_SOLID=TopAbs_SOLID,
        TopExp_Explorer=TopExp_Explorer,
        TopoDS=TopoDS,
    )
    if disabled_unioned is None:
        raise ValueError(
            "Could not boolean-union disabled STEP components before subtraction: "
            f"{', '.join(str(index) for index in disabled_components)}"
        )

    cut = BRepAlgoAPI_Cut(enabled_shape, disabled_shape)
    if hasattr(cut, "SetRunParallel"):
        cut.SetRunParallel(True)
    if hasattr(cut, "SetToFillHistory"):
        cut.SetToFillHistory(True)
    cut.Build()
    if not cut.IsDone():
        raise ValueError(
            "Could not subtract disabled STEP components: "
            f"{', '.join(str(index) for index in disabled_components)}"
        )

    result = cut.Shape()
    retained_faces, cut_faces = _classify_cut_result_faces(
        enabled_shape,
        result,
        cut,
        TopAbs_FACE=TopAbs_FACE,
        TopExp_Explorer=TopExp_Explorer,
    )
    return result, unioned, retained_faces, cut_faces


def _classify_cut_result_faces(
    source_shape: Any,
    result_shape: Any,
    cut: Any,
    *,
    TopAbs_FACE: Any,
    TopExp_Explorer: Any,
) -> tuple[list[Any] | None, list[Any] | None]:
    if hasattr(cut, "HasHistory") and not cut.HasHistory():
        return None, None

    result_faces = _explore_ocp_subshapes(result_shape, TopAbs_FACE, TopExp_Explorer)
    retained_faces: list[Any] = []
    retained_face_set = _OcpShapeSet()
    source_faces = _explore_ocp_subshapes(source_shape, TopAbs_FACE, TopExp_Explorer)
    try:
        for source_face in source_faces:
            modified = list(cut.Modified(source_face))
            if modified:
                for face in modified:
                    if retained_face_set.add(face):
                        retained_faces.append(face)
            elif not cut.IsDeleted(source_face):
                if retained_face_set.add(source_face):
                    retained_faces.append(source_face)
    except Exception:
        return None, None

    result_face_set = _OcpShapeSet(result_faces)
    if any(face not in result_face_set for face in retained_faces):
        return None, None
    generated_faces = [face for face in result_faces if face not in retained_face_set]
    return retained_faces, generated_faces


class _OcpShapeSet:
    """Set of OCP shapes compared with ``IsSame`` (same TShape and Location), hashed by OCCT."""

    def __init__(self, shapes: Iterable[Any] = ()) -> None:
        self._map = load_ocp_bindings().TopTools_MapOfShape()
        self.update(shapes)

    def add(self, shape: Any) -> bool:
        """Add ``shape`` and return whether it was not already present."""
        return bool(self._map.Add(shape))

    def update(self, shapes: Iterable[Any]) -> None:
        for shape in shapes:
            self._map.Add(shape)

    def __contains__(self, shape: Any) -> bool:
        return bool(self._map.Contains(shape))


def _step_component_names_from_xcaf(path: Path, *, expected_count: int) -> tuple[str, ...]:
    if expected_count == 0:
        return ()
    try:
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPCAFControl import STEPCAFControl_Reader
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.TDataStd import TDataStd_Name
        from OCP.TDF import TDF_Label

        try:
            from OCP.TDF import TDF_LabelSequence
        except ImportError:
            from OCP.collections import Sequence_TDF_Label as TDF_LabelSequence
        from OCP.TDocStd import TDocStd_Document
        from OCP.TopAbs import TopAbs_SOLID
        from OCP.TopExp import TopExp_Explorer
        from OCP.XCAFDoc import XCAFDoc_DocumentTool
    except ImportError:
        return ()

    try:
        doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
        reader = STEPCAFControl_Reader()
        reader.SetNameMode(True)
        if reader.ReadFile(str(path)) != IFSelect_RetDone:
            return ()
        if not reader.Transfer(doc):
            return ()
        shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
        free_shapes = TDF_LabelSequence()
        shape_tool.GetFreeShapes(free_shapes)
        name_id = TDataStd_Name.GetID_s()
    except Exception:
        return ()

    def label_name(label: Any) -> str | None:
        try:
            attr = TDataStd_Name()
            if label.FindAttribute(name_id, attr):
                return _usable_step_component_name(attr.Get().ToExtString())
        except Exception:
            return None
        return None

    def referred_label(label: Any) -> Any | None:
        try:
            referred = TDF_Label()
            if shape_tool.GetReferredShape_s(label, referred) and not referred.IsNull():
                return referred
        except Exception:
            return None
        return None

    def solid_count(label: Any) -> int:
        try:
            shape = shape_tool.GetShape_s(label)
            explorer = TopExp_Explorer(shape, TopAbs_SOLID)
            count = 0
            while explorer.More():
                count += 1
                explorer.Next()
            return count
        except Exception:
            return 0

    def collect(label: Any, inherited_names: tuple[str, ...]) -> list[str | None]:
        own_name = label_name(label)
        ref = referred_label(label)
        ref_name = label_name(ref) if ref is not None else None
        names = tuple(name for name in (*inherited_names, own_name, ref_name) if name)

        components = TDF_LabelSequence()
        try:
            shape_tool.GetComponents_s(label, components)
        except Exception:
            components = TDF_LabelSequence()
        if components.Length() > 0:
            collected: list[str | None] = []
            for index in range(1, components.Length() + 1):
                collected.extend(collect(components.Value(index), names))
            return collected

        count = solid_count(label)
        if count == 0 and ref is not None:
            count = solid_count(ref)
        if count == 0:
            return []

        base_name = names[-1] if names else None
        if count == 1:
            return [base_name]
        if base_name is None:
            return [None] * count
        return [f"{base_name} #{index}" for index in range(1, count + 1)]

    names: list[str | None] = []
    for index in range(1, free_shapes.Length() + 1):
        names.extend(collect(free_shapes.Value(index), ()))

    if len(names) != expected_count:
        return ()
    return tuple(name or f"Component {index}" for index, name in enumerate(names, start=1))


def _usable_step_component_name(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return None
    if text.lower().startswith("open cascade step translator"):
        return None
    return text


def _ocp_shape_metric(
    shape: Any, props_type: Any, gprop_type: Any, method_name: str
) -> float | None:
    props = props_type()
    method = getattr(gprop_type, f"{method_name}_s", None) or getattr(gprop_type, method_name, None)
    if method is None:
        return None
    try:
        method(shape, props)
        return float(props.Mass())
    except Exception:
        return None


def _ocp_volume_metric_gk(shape: Any, *, GProp_GProps: Any, BRepGProp: Any) -> float | None:
    props = GProp_GProps()
    method = getattr(BRepGProp, "VolumePropertiesGK_s", None) or getattr(
        BRepGProp, "VolumePropertiesGK", None
    )
    if method is None:
        return _ocp_shape_metric(shape, GProp_GProps, BRepGProp, "VolumeProperties")

    try:
        error = method(shape, props, 1.0e-3, False, True, False, False, False)
        if error is not None and error < 0.0:
            return _ocp_shape_metric(shape, GProp_GProps, BRepGProp, "VolumeProperties")
        return float(props.Mass())
    except Exception:
        return _ocp_shape_metric(shape, GProp_GProps, BRepGProp, "VolumeProperties")


def _tessellate_ocp_shape(
    shape: Any,
    *,
    BRep_Tool: Any,
    TopAbs_FACE: Any,
    TopAbs_REVERSED: Any,
    TopExp_Explorer: Any,
    TopLoc_Location: Any,
    TopoDS: Any,
) -> tuple[np.ndarray, np.ndarray]:
    vertices, faces, _marked_face_indices = _tessellate_ocp_shape_with_marked_faces(
        shape,
        marked_faces=(),
        BRep_Tool=BRep_Tool,
        TopAbs_FACE=TopAbs_FACE,
        TopAbs_REVERSED=TopAbs_REVERSED,
        TopExp_Explorer=TopExp_Explorer,
        TopLoc_Location=TopLoc_Location,
        TopoDS=TopoDS,
    )
    return vertices, faces


def _tessellate_ocp_shape_with_marked_faces(
    shape: Any,
    *,
    marked_faces: Sequence[Any],
    BRep_Tool: Any,
    TopAbs_FACE: Any,
    TopAbs_REVERSED: Any,
    TopExp_Explorer: Any,
    TopLoc_Location: Any,
    TopoDS: Any,
) -> tuple[np.ndarray, np.ndarray, tuple[int, ...]]:
    rows: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    marked_face_indices: list[int] = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    triangulation_method = getattr(BRep_Tool, "Triangulation_s", None) or getattr(
        BRep_Tool, "Triangulation"
    )
    face_method = getattr(TopoDS, "Face_s", None) or getattr(TopoDS, "Face")
    marked_face_set = _OcpShapeSet(marked_faces)

    while explorer.More():
        face = face_method(explorer.Current())
        location = TopLoc_Location()
        triangulation = triangulation_method(face, location)
        if triangulation is None:
            explorer.Next()
            continue

        transform = location.Transformation()
        base_index = len(rows)
        for index in range(1, triangulation.NbNodes() + 1):
            point = triangulation.Node(index).Transformed(transform)
            rows.append((float(point.X()), float(point.Y()), float(point.Z())))

        reversed_face = face.Orientation() == TopAbs_REVERSED
        marked = face in marked_face_set
        for index in range(1, triangulation.NbTriangles() + 1):
            n1, n2, n3 = triangulation.Triangle(index).Get()
            if reversed_face:
                n2, n3 = n3, n2
            if marked:
                marked_face_indices.append(len(faces))
            faces.append((base_index + n1 - 1, base_index + n2 - 1, base_index + n3 - 1))
        explorer.Next()

    return (
        np.asarray(rows, dtype=float),
        np.asarray(faces, dtype=np.int64),
        tuple(marked_face_indices),
    )


def _tessellated_ocp_shapes_surface_area(
    shapes: Sequence[Any],
    *,
    BRep_Tool: Any,
    TopAbs_FACE: Any,
    TopAbs_REVERSED: Any,
    TopExp_Explorer: Any,
    TopLoc_Location: Any,
    TopoDS: Any,
) -> float:
    total = 0.0
    for shape in shapes:
        vertices, faces = _tessellate_ocp_shape(
            shape,
            BRep_Tool=BRep_Tool,
            TopAbs_FACE=TopAbs_FACE,
            TopAbs_REVERSED=TopAbs_REVERSED,
            TopExp_Explorer=TopExp_Explorer,
            TopLoc_Location=TopLoc_Location,
            TopoDS=TopoDS,
        )
        total += _triangle_mesh_surface_area(vertices, faces)
    return total


def _detect_step_length_unit(
    reader: Any,
    *,
    TColStd_SequenceOfAsciiString: Any,
) -> str | None:
    unit_name = _step_length_unit_name(
        reader,
        TColStd_SequenceOfAsciiString=TColStd_SequenceOfAsciiString,
    )
    return None if unit_name is None else _step_unit_name_to_length_unit(unit_name)


def _step_length_unit_name(
    reader: Any,
    *,
    TColStd_SequenceOfAsciiString: Any,
) -> str | None:
    lengths = TColStd_SequenceOfAsciiString()
    angles = TColStd_SequenceOfAsciiString()
    solid_angles = TColStd_SequenceOfAsciiString()
    try:
        reader.FileUnits(lengths, angles, solid_angles)
    except Exception:
        return None

    units = [
        lengths.Value(index).ToCString().strip().lower() for index in range(1, lengths.Length() + 1)
    ]
    if not units:
        return None

    return units[0]


def _step_unit_name_to_length_unit(unit_name: str) -> str | None:
    normalized = unit_name.replace("_", " ").replace("-", " ").strip().lower()
    mapping = {
        "metre": "m",
        "meter": "m",
        "m": "m",
        "millimetre": "mm",
        "millimeter": "mm",
        "mm": "mm",
        "centimetre": "cm",
        "centimeter": "cm",
        "cm": "cm",
        "inch": "in",
        "in": "in",
        "foot": "ft",
        "feet": "ft",
        "ft": "ft",
    }
    return mapping.get(normalized)


def _step_unit_name_to_millimetres(unit_name: str) -> float | None:
    normalized = unit_name.replace("_", " ").replace("-", " ").strip().lower()
    mapping = {
        "metre": 1000.0,
        "meter": 1000.0,
        "m": 1000.0,
        "decimetre": 100.0,
        "decimeter": 100.0,
        "dm": 100.0,
        "millimetre": 1.0,
        "millimeter": 1.0,
        "mm": 1.0,
        "centimetre": 10.0,
        "centimeter": 10.0,
        "cm": 10.0,
        "micrometre": 0.001,
        "micrometer": 0.001,
        "micron": 0.001,
        "um": 0.001,
        "nanometre": 1.0e-6,
        "nanometer": 1.0e-6,
        "nm": 1.0e-6,
        "kilometre": 1.0e6,
        "kilometer": 1.0e6,
        "km": 1.0e6,
        "inch": 25.4,
        "in": 25.4,
        "foot": 304.8,
        "feet": 304.8,
        "ft": 304.8,
        "mil": 0.0254,
        "microinch": 2.54e-5,
        "mile": 1_609_344.0,
    }
    return mapping.get(normalized)
