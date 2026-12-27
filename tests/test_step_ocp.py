import csv
import dataclasses
import re
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("OCP")

from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_GTransform,
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_NurbsConvert,
)
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepLib import BRepLib
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakeSphere,
    BRepPrimAPI_MakeTorus,
)
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.Geom2d import Geom2d_Circle, Geom2d_Line
from OCP.Geom2dConvert import Geom2dConvert
from OCP.GeomAdaptor import GeomAdaptor_Curve
from OCP.gp import gp_Ax2, gp_Ax2d, gp_Dir, gp_Dir2d, gp_GTrsf, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopAbs import TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound

from cadmetrics.api import inspect_model, measure, measure_model, project, project_model
from cadmetrics.io import load_model
from cadmetrics.cli import app
import cadmetrics._ocp as ocp_module
import cadmetrics._surface_area as area_module
from cadmetrics._ocp import (
    _OcpShapeSet,
    _boolean_union_ocp_solids,
    _explore_ocp_subshapes,
    _extract_ocp_solids,
    _ocp_shape_metric,
    _ocp_volume_metric_gk,
    _ocp_union_matches_solids,
    _usable_step_component_name,
    load_ocp_bindings,
)
from cadmetrics._step_io import _read_step_file
from cadmetrics._surface_area import _static
from typer.testing import CliRunner


SAMPLES_DIR = Path(__file__).parents[1] / "samples"
STL_CUBE = Path(__file__).parent / "data" / "unit_cube.stl"


def test_step_preserves_declared_component_name(tmp_path: Path) -> None:
    path = tmp_path / "named_box.step"
    _write_step_with_unit(path, BRepPrimAPI_MakeBox(1.0, 2.0, 3.0).Shape(), "MM")
    path.write_text(
        re.sub(
            r"Open CASCADE STEP translator [^']+",
            "Named body",
            path.read_text(),
        )
    )

    inspected = inspect_model(path, require_mesh=False)

    assert inspected.component_names == ("Named body",)
    assert inspected.selected_components == (1,)


@pytest.mark.parametrize("assembly", [False, True])
def test_step_load_preserves_nondefault_options(tmp_path: Path, assembly: bool) -> None:
    enabled = BRepPrimAPI_MakeBox(2.0, 3.0, 4.0).Shape()
    disabled = BRepPrimAPI_MakeBox(gp_Pnt(1.0, 0.0, 0.0), 1.0, 3.0, 4.0).Shape()
    if assembly:
        paths = [tmp_path / "enabled.step", tmp_path / "disabled.step"]
        _write_step_with_unit(paths[0], enabled, "MM")
        _write_step_with_unit(paths[1], disabled, "MM")
        path = paths
    else:
        path = tmp_path / "components.step"
        _write_step_compound(path, [enabled, disabled])

    inspected = inspect_model(
        path,
        input_unit="CM",
        output_unit="millimeters",
        mesh_deflection="0.25",
        angular_deflection=0.2,
        axis_map="-X, Z, Y",
        step_metric_source="tessellated",
        step_components=(1,),
        step_component_mode="difference",
        base_tolerance=2.5e-5,
        require_mesh=False,
    )

    assert inspected.input_unit == "cm"
    assert inspected.output_unit == "mm"
    assert inspected.mesh_deflection == 0.25
    assert inspected.angular_deflection == 0.2
    assert inspected.base_tolerance == 2.5e-5
    assert inspected.step_metric_source == "mesh"
    assert inspected.step_component_mode == "subtract"
    assert inspected.selected_components == (1,)
    assert inspected.is_assembly is assembly
    # Mesh metrics still require tessellation, even when display mesh is optional.
    assert inspected.face_count > 0
    assert inspected.bounds == pytest.approx((-10.0, 0.0, 0.0, 40.0, 0.0, 30.0))
    assert inspected.volume == pytest.approx(12000.0)
    assert inspected.surface_area == pytest.approx(2600.0)
    assert inspected.newly_exposed_surface_area == pytest.approx(1200.0)
    assert inspected.base_area == pytest.approx(1200.0)


@pytest.mark.parametrize(
    ("writer_unit", "expected_input_unit"),
    # SI prefixed, unprefixed and conversion-based unit encodings in the STEP file.
    [("MM", "mm"), ("M", "m"), ("INCH", "in")],
)
def test_declared_step_units_are_converted_once(
    tmp_path: Path,
    writer_unit: str,
    expected_input_unit: str,
) -> None:
    step_path = tmp_path / f"box_{expected_input_unit}.step"
    shape = BRepPrimAPI_MakeBox(1000.0, 2000.0, 3000.0).Shape()
    _write_step_with_unit(step_path, shape, writer_unit)

    inspected = inspect_model(step_path, output_unit="m")

    assert inspected.input_unit == expected_input_unit
    assert inspected.bounds == pytest.approx((0.0, 1.0, 0.0, 2.0, 0.0, 3.0))
    assert inspected.volume == pytest.approx(6.0)
    assert inspected.surface_area == pytest.approx(22.0)
    assert inspected.base_area == pytest.approx(6.0)
    assert inspected.vertices.min(axis=0) == pytest.approx((0.0, 0.0, 0.0))
    assert inspected.vertices.max(axis=0) == pytest.approx((1.0, 2.0, 3.0))
    assert inspected.mesh_deflection == pytest.approx((1.0**2 + 2.0**2 + 3.0**2) ** 0.5 * 1.0e-3)
    assert inspected.angular_deflection == pytest.approx(0.3)


def test_metre_step_keeps_kernel_tolerances_for_sub_micrometre_box(
    tmp_path: Path,
) -> None:
    step_path = tmp_path / "sub_micrometre_box.step"
    side_mm = 1.0e-4
    shape = BRepPrimAPI_MakeBox(side_mm, side_mm, side_mm).Shape()
    _write_step_with_unit(step_path, shape, "M")

    inspected = inspect_model(step_path, output_unit="m")
    explicitly_metre = inspect_model(step_path, input_unit="m", output_unit="m")

    assert inspected.input_unit == "m"
    assert inspected.bounds == pytest.approx(
        (0.0, 1.0e-7, 0.0, 1.0e-7, 0.0, 1.0e-7),
        rel=1.0e-9,
        abs=1.0e-18,
    )
    assert inspected.volume == pytest.approx(1.0e-21, rel=1.0e-6)
    assert inspected.surface_area == pytest.approx(6.0e-14, rel=1.0e-6)
    assert inspected.is_watertight is True
    assert explicitly_metre.bounds == pytest.approx(inspected.bounds)
    assert explicitly_metre.volume == pytest.approx(inspected.volume)
    assert explicitly_metre.surface_area == pytest.approx(inspected.surface_area)
    assert explicitly_metre.is_watertight is True


def test_extended_step_unit_can_be_reinterpreted_explicitly(tmp_path: Path) -> None:
    step_path = tmp_path / "micrometre_box.step"
    shape = BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape()
    _write_step_with_unit(step_path, shape, "UM")

    detected = measure(step_path, output_unit="m")
    overridden = measure(step_path, input_unit="mm", output_unit="m")

    assert detected.input_unit == "mm"
    assert detected.volume == pytest.approx(1.0e-9)
    assert detected.x_max == pytest.approx(0.001)
    assert "converted it to mm" in "; ".join(detected.warnings)
    assert overridden.input_unit == "mm"
    assert overridden.volume == pytest.approx(1.0)
    assert overridden.x_max == pytest.approx(1.0)


def test_explicit_unit_reinterprets_mixed_declarations_in_step_assembly(
    tmp_path: Path,
) -> None:
    millimetre_path = tmp_path / "numeric_mm.step"
    inch_path = tmp_path / "numeric_inch.step"
    _write_step_with_unit(
        millimetre_path,
        BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape(),
        "MM",
    )
    _write_step_with_unit(
        inch_path,
        BRepPrimAPI_MakeBox(gp_Pnt(50.8, 0.0, 0.0), 25.4, 25.4, 25.4).Shape(),
        "INCH",
    )

    with pytest.raises(ValueError, match="different detected units"):
        measure([millimetre_path, inch_path])

    overridden = measure(
        [millimetre_path, inch_path],
        input_unit="m",
        output_unit="m",
    )

    assert overridden.input_unit == "m"
    assert overridden.volume == pytest.approx(2.0)
    assert overridden.surface_area == pytest.approx(12.0)
    assert overridden.base_area == pytest.approx(1.0)
    assert overridden.x_min == pytest.approx(0.0)
    assert overridden.x_max == pytest.approx(3.0)


def test_auto_mesh_deflection_uses_actual_sub_unit_diagonal(tmp_path: Path) -> None:
    step_path = tmp_path / "tiny_sphere.step"
    radius_mm = 0.01
    shape = BRepPrimAPI_MakeSphere(radius_mm).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone

    projected = project(
        step_path,
        output_unit="mm",
        mesh_deflection="auto-precise",
        attitude="vector",
        direction="1,0,0",
    )

    expected_diagonal = 2.0 * radius_mm * 3.0**0.5
    assert projected.mesh_deflection == pytest.approx(expected_diagonal * 1.0e-4)
    assert projected.projected_area == pytest.approx(
        3.141592653589793 * radius_mm**2,
        rel=1.0e-3,
    )


def test_auto_mesh_presets_record_effective_deflections(tmp_path: Path) -> None:
    step_path = tmp_path / "sphere.step"
    radius_mm = 10.0
    shape = BRepPrimAPI_MakeSphere(radius_mm).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    expected_diagonal = 2.0 * radius_mm * 3.0**0.5

    precise = load_model(step_path, output_unit="mm", mesh_deflection="auto-precise")
    fast = load_model(step_path, output_unit="mm")
    legacy_fast = load_model(step_path, output_unit="mm", mesh_deflection="auto-fast")
    fast_row = project(
        step_path,
        output_unit="mm",
        attitude="vector",
        direction="1,0,0",
    )

    assert precise.mesh_deflection == pytest.approx(expected_diagonal * 1.0e-4)
    assert precise.angular_deflection == pytest.approx(0.1)
    assert fast.mesh_deflection == pytest.approx(expected_diagonal * 1.0e-3)
    assert fast.angular_deflection == pytest.approx(0.3)
    assert legacy_fast.mesh_deflection == fast.mesh_deflection
    assert legacy_fast.angular_deflection == fast.angular_deflection
    assert fast_row.mesh_deflection == pytest.approx(expected_diagonal * 1.0e-3)
    assert fast_row.angular_deflection == pytest.approx(0.3)
    assert len(fast.faces) < len(precise.faces) / 4
    # B-Rep metrics do not depend on the tessellation preset.
    assert fast.volume == pytest.approx(precise.volume)
    assert fast.surface_area == pytest.approx(precise.surface_area)


def _synthetic_projection_shape(name: str):
    z_axis = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    if name == "sphere":
        return BRepPrimAPI_MakeSphere(10.0).Shape()
    if name == "cylinder_end":
        return BRepPrimAPI_MakeCylinder(z_axis, 5.0, 20.0).Shape()
    plate = BRepPrimAPI_MakeBox(10.0, 10.0, 1.0).Shape()
    hole = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(5.0, 5.0, -1.0), gp_Dir(0.0, 0.0, 1.0)), 4.0, 3.0
    ).Shape()
    return BRepAlgoAPI_Cut(plate, hole).Shape()


# Regression bounds for these shapes only, with headroom over the observed errors
# (auto: about 0.24% to 0.32%, auto-precise: about 0.024% to 0.033%). They are not an
# accuracy guarantee for other geometry.
@pytest.mark.parametrize(
    ("name", "direction", "exact_area", "sign"),
    [
        # Chords sit inside a convex outline, so the area comes out low.
        ("sphere", "1,1,1", np.pi * 10.0**2, -1.0),
        ("cylinder_end", "0,0,1", np.pi * 5.0**2, -1.0),
        # Chords cut into a hole, so the material's area comes out high.
        ("plate_with_hole", "0,0,1", 100.0 - 16.0 * np.pi, 1.0),
    ],
)
def test_auto_mesh_presets_projected_area_against_exact_values(
    tmp_path: Path,
    name: str,
    direction: str,
    exact_area: float,
    sign: float,
) -> None:
    step_path = tmp_path / f"{name}.step"
    writer = STEPControl_Writer()
    writer.Transfer(_synthetic_projection_shape(name), STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone

    errors = {}
    for preset, bound in (("auto", 6.0e-3), ("auto-precise", 6.0e-4)):
        row = project(
            step_path,
            input_unit="mm",
            output_unit="mm",
            mesh_deflection=preset,
            attitude="vector",
            direction=direction,
        )
        errors[preset] = row.projected_area / exact_area - 1.0
        assert 0.0 < sign * errors[preset] < bound, (preset, errors[preset])
    assert abs(errors["auto-precise"]) < abs(errors["auto"])


def test_auto_mesh_presets_do_not_affect_stl() -> None:
    row = project(STL_CUBE, mesh_deflection="auto-precise", angular_deflection="auto")

    assert row.mesh_deflection is None
    assert row.angular_deflection is None


def test_step_inspect_can_skip_mesh_but_keep_bounds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    step_path = SAMPLES_DIR / "box_1x2x3" / "box_1x2x3.step"

    def fail_tessellation(*args, **kwargs):
        raise AssertionError("B-Rep measurements should not require tessellation")

    monkeypatch.setattr(
        "cadmetrics._step_io._tessellate_ocp_shape_with_marked_faces",
        fail_tessellation,
    )
    measured = measure(step_path)
    inspected = inspect_model(step_path, require_mesh=False)

    assert measured.volume == pytest.approx(6.0)
    assert measured.surface_area == pytest.approx(22.0)
    assert measured.base_area == pytest.approx(6.0)
    assert inspected.vertex_count == 0
    assert inspected.face_count == 0
    assert inspected.bounds == pytest.approx((0.0, 1.0, 0.0, 2.0, 0.0, 3.0))
    assert inspected.volume == pytest.approx(6.0)
    assert inspected.surface_area == pytest.approx(22.0)


def test_step_nurbs_ellipsoid_area_without_mesh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "ellipsoid.step"
    stretch = gp_GTrsf()
    stretch.SetValue(1, 1, 10.0)
    sphere = BRepPrimAPI_MakeSphere(10.0).Shape()
    ellipsoid = BRepBuilderAPI_GTransform(sphere, stretch, True).Shape()
    _write_step_with_unit(path, ellipsoid, "MM")

    # Closed-form surface area of a prolate spheroid with semiaxes 100, 10, 10.
    e = np.sqrt(1 - 0.1**2)
    expected = 200 * np.pi * (1 + 10 * np.arcsin(e) / e)
    model = inspect_model(path, output_unit="mm", require_mesh=False)
    assert model.surface_area == pytest.approx(expected, rel=1e-5)
    assert "face area accuracy" not in " ".join(model.warnings)

    # Inserting knots changes only the representation, so the same reference
    # must hold on a dense grid without exhausting the quadrature budget.
    face_method = _static(TopoDS, "Face")
    face = face_method(TopExp_Explorer(ellipsoid, TopAbs_FACE).Current())
    surface = _static(BRep_Tool, "Surface")(face)
    u0, u1, v0, v1 = surface.Bounds()
    for t in np.linspace(0, 1, 31)[1:-1]:
        surface.InsertUKnot(u0 + t * (u1 - u0), 1, 1e-10)
        surface.InsertVKnot(v0 + t * (v1 - v0), 1, 1e-10)
    dense_path = tmp_path / "dense.step"
    _write_step_with_unit(dense_path, ellipsoid, "MM")
    dense = inspect_model(dense_path, output_unit="mm", require_mesh=False)
    assert dense.surface_area == pytest.approx(expected, rel=1e-5)
    assert "face area accuracy" not in " ".join(dense.warnings)

    # One pass fits, but there is no budget left to confirm convergence.
    monkeypatch.setattr("cadmetrics._surface_area._MAX_EVALUATIONS", 600)
    limited = inspect_model(path, output_unit="mm", require_mesh=False)
    assert limited.surface_area == pytest.approx(expected, rel=1e-3)
    assert any("face area accuracy" in w and "--step-metrics mesh" in w for w in limited.warnings)


def test_periodic_spline_trim_crosses_its_own_seam(monkeypatch: pytest.MonkeyPatch) -> None:
    box = BRepBuilderAPI_NurbsConvert(BRepPrimAPI_MakeBox(20, 20, 20).Shape(), True)
    face = _static(TopoDS, "Face")(TopExp_Explorer(box.Shape(), TopAbs_FACE).Current())
    surface = _static(BRep_Tool, "Surface")(face)
    u0, u1, v0, v1 = surface.Bounds()
    center = gp_Pnt2d((u0 + u1) / 2, (v0 + v1) / 2)
    circle = Geom2d_Circle(gp_Ax2d(center, gp_Dir2d(1, 0)), 6.0)
    arc = _static(Geom2dConvert, "CurveToBSplineCurve")(circle)
    a, b = 0.9 * arc.Period(), 1.7 * arc.Period()
    p, q = arc.Value(a), arc.Value(b)
    chord = Geom2d_Line(q, gp_Dir2d(p.X() - q.X(), p.Y() - q.Y()))
    wire = BRepBuilderAPI_MakeWire(
        BRepBuilderAPI_MakeEdge(arc, surface, a, b).Edge(),
        BRepBuilderAPI_MakeEdge(chord, surface, 0.0, q.Distance(p)).Edge(),
    ).Wire()
    _static(BRepLib, "BuildCurves3d")(wire)
    trimmed = BRepBuilderAPI_MakeFace(surface, wire, True).Face()

    # The spline parameter is nonlinear in the angle. Use the chord of the major arc.
    angle = 2 * np.pi - 2 * np.arcsin(q.Distance(p) / (2 * circle.Radius()))
    expected = circle.Radius() ** 2 * (angle - np.sin(angle)) / 2
    warnings = []
    actual = area_module.refined_area(trimmed, warnings, area_module.AreaBudget())
    assert actual == pytest.approx(expected, rel=1e-5)
    assert not warnings

    # A bad surface range must never silently clip quadrature samples.
    knots = area_module._knots

    def clipped(count, fill):
        ts = knots(count, fill)
        if fill.__name__ == "UIntervals":
            ts[0] = center.X()
        return ts

    monkeypatch.setattr(area_module, "_knots", clipped)
    area_module.refined_area(trimmed, warnings, area_module.AreaBudget())
    assert any("face area accuracy" in w for w in warnings)


def test_dense_fluted_cylinder_accepts_converged_area() -> None:
    cylinder = BRepBuilderAPI_NurbsConvert(BRepPrimAPI_MakeCylinder(20, 2 * np.pi).Shape(), True)
    face = _static(TopoDS, "Face")(TopExp_Explorer(cylinder.Shape(), TopAbs_FACE).Current())
    surface = _static(BRep_Tool, "Surface")(face)
    for count, insert in (
        (surface.NbUPoles(), surface.InsertUKnot),
        (surface.NbVPoles(), surface.InsertVKnot),
    ):
        for t in (np.arange(80 - count) + 0.5) / (80 - count):
            insert(2 * np.pi * t, 1, 1e-10)
    for i in range(1, surface.NbUPoles() + 1):
        pole = surface.Pole(i, 1)
        scale = 1 + 0.2 * np.sin(12 * np.arctan2(pole.Y(), pole.X()))
        for j in range(1, surface.NbVPoles() + 1):
            pole = surface.Pole(i, j)
            pole.SetX(pole.X() * scale)
            pole.SetY(pole.Y() * scale)
            surface.SetPole(i, j, pole)

    # OCC's default differs by about 1.5%. The extruded profile gives a separate reference.
    fluted = BRepBuilderAPI_MakeFace(surface, 1e-6).Face()
    profile = GeomAdaptor_Curve(surface.VIso(0.0))
    length = _static(GCPnts_AbscissaPoint, "Length")(profile, 0.0, 2 * np.pi, 1e-9)
    warnings = []
    actual = area_module.refined_area(fluted, warnings, area_module.AreaBudget())
    assert actual == pytest.approx(2 * np.pi * length, rel=1e-5)
    assert not warnings


def test_periodic_spline_rib_across_seam(monkeypatch: pytest.MonkeyPatch) -> None:
    cylinder = BRepBuilderAPI_NurbsConvert(BRepPrimAPI_MakeCylinder(10.0, 10.0).Shape(), True)
    face_method = _static(TopoDS, "Face")
    face = face_method(TopExp_Explorer(cylinder.Shape(), TopAbs_FACE).Current())
    surface = _static(BRep_Tool, "Surface")(face)
    period = surface.UPeriod()
    for i in range(1, 180):
        if i % 60:  # The converted cylinder already has three spans.
            surface.InsertUKnot(period * i / 180, 1, 1e-10)
    # Pull out a narrow rib just after the seam, on the shifted side of the trim.
    for j in range(1, surface.NbVPoles() + 1):
        pole = surface.Pole(11, j)
        pole.SetX(pole.X() + 8)
        surface.SetPole(11, j, pole)
    a, b = 0.7 * period, 1.3 * period
    trimmed = BRepBuilderAPI_MakeFace(surface, a, b, 0.0, 10.0, 1e-6).Face()

    # This is still an extrusion. Integrate its profile length in the base period.
    profile = GeomAdaptor_Curve(surface.VIso(0.0))
    length = _static(GCPnts_AbscissaPoint, "Length")
    expected = 10 * (length(profile, a, period, 1e-9) + length(profile, 0.0, b - period, 1e-9))
    warnings = []
    actual = ocp_module._ocp_surface_area(trimmed, ocp=load_ocp_bindings(), warnings=warnings)
    assert actual == pytest.approx(expected, rel=1e-5)
    assert not warnings

    # Reintroduce the missing spans. Two orders can agree while missing the rib.
    knots = area_module._knots

    def drop_shifted_knots(count, fill):
        ts = knots(count, fill)
        return [t for t in ts if t <= period or t == ts[-1]]

    monkeypatch.setattr(area_module, "_knots", drop_shifted_knots)
    actual = ocp_module._ocp_surface_area(trimmed, ocp=load_ocp_bindings(), warnings=warnings)
    assert warnings or actual == pytest.approx(expected, rel=1e-4)


def test_step_nurbs_subtraction_measures_trimmed_faces_and_bore(tmp_path: Path) -> None:
    path = tmp_path / "bore.step"
    box = BRepPrimAPI_MakeBox(40.0, 30.0, 30.0).Shape()
    axis = gp_Ax2(gp_Pnt(-5.0, 15.0, 15.0), gp_Dir(1.0, 0.0, 0.0))
    cutter = BRepPrimAPI_MakeCylinder(axis, 5.0, 50.0).Shape()
    _write_step_compound(
        path, [BRepBuilderAPI_NurbsConvert(s, True).Shape() for s in (box, cutter)]
    )

    model = inspect_model(
        path,
        step_components=(1,),
        step_component_mode="subtract",
        output_unit="mm",
        require_mesh=False,
    )

    assert model.base_area == pytest.approx(900 - 25 * np.pi)
    assert model.surface_area == pytest.approx(6600 - 50 * np.pi)
    assert model.newly_exposed_surface_area == pytest.approx(400 * np.pi)
    assert not model.warnings


def test_step_elementary_faces_keep_whole_shape_integral(monkeypatch: pytest.MonkeyPatch) -> None:
    ocp = load_ocp_bindings()
    shape = BRepPrimAPI_MakeCylinder(3.0, 7.0).Shape()
    expected = _ocp_shape_metric(shape, ocp.GProp_GProps, ocp.BRepGProp, "SurfaceProperties")
    calls = []

    def record(target, *args):
        calls.append(target)
        return _ocp_shape_metric(target, *args)

    monkeypatch.setattr(ocp_module, "_ocp_shape_metric", record)
    assert ocp_module._ocp_surface_area(shape, ocp=ocp, warnings=[]) == expected
    assert calls == [shape]


def test_step_sphere_poles_do_not_open_the_metric_mesh() -> None:
    path = SAMPLES_DIR / "sphere_r1" / "sphere_r1.step"
    model = inspect_model(path, step_metric_source="mesh")
    assert model.is_watertight is True
    assert model.volume == pytest.approx(4 * np.pi / 3, rel=0.01)
    assert model.face_count == inspect_model(path).face_count


def test_step_box_can_use_tessellated_mesh_metrics(tmp_path: Path) -> None:
    step_path = tmp_path / "box.step"
    shape = BRepPrimAPI_MakeBox(1000.0, 2000.0, 3000.0).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone

    measured = measure(step_path, step_metric_source="mesh")
    assert measured.volume == pytest.approx(6.0)
    assert measured.surface_area == pytest.approx(22.0)
    assert measured.is_watertight is True
    assert measured.method == "step-mesh"
    assert "tessellated mesh" in "; ".join(measured.warnings)

    projected = project(step_path, step_metric_source="mesh")
    assert projected.method == "step-mesh+mesh-projection"
    assert projected.volume == pytest.approx(measured.volume)
    assert projected.surface_area == pytest.approx(measured.surface_area)


@pytest.mark.parametrize("metric_source", ["brep", "mesh"])
def test_open_step_shape_leaves_volume_unset(tmp_path: Path, metric_source: str) -> None:
    step_path = tmp_path / "open_box.step"
    _write_open_step_box(step_path)

    measured = measure(step_path, step_metric_source=metric_source)

    assert measured.volume is None
    assert measured.surface_area == pytest.approx(5.0)
    assert measured.is_watertight is False
    assert "volume was left unset" in "; ".join(measured.warnings)


def test_step_shape_with_multiple_solids_preserves_loose_face(tmp_path: Path) -> None:
    step_path = tmp_path / "multiple_solids_with_loose_face.step"
    first = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    second = BRepPrimAPI_MakeBox(gp_Pnt(3000.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()
    polygon = BRepBuilderAPI_MakePolygon()
    polygon.Add(gp_Pnt(5000.0, 2000.0, 0.0))
    polygon.Add(gp_Pnt(5000.0, 3000.0, 0.0))
    polygon.Add(gp_Pnt(5000.0, 3000.0, 1000.0))
    polygon.Add(gp_Pnt(5000.0, 2000.0, 1000.0))
    polygon.Close()
    loose_face = BRepBuilderAPI_MakeFace(polygon.Wire()).Face()
    _write_step_compound(step_path, [first, second, loose_face])

    measured = measure(step_path)
    projected = project(step_path)

    assert measured.volume is None
    assert measured.surface_area == pytest.approx(13.0)
    assert measured.is_watertight is False
    assert measured.x_max == pytest.approx(5.0)
    assert measured.y_max == pytest.approx(3.0)
    assert "non-solid faces" in "; ".join(measured.warnings)
    assert projected.surface_area == pytest.approx(13.0)
    assert projected.projected_area == pytest.approx(2.0)


def test_step_overlapping_solids_are_boolean_unioned_for_measurements() -> None:
    step_path = SAMPLES_DIR / "two_boxes_intersecting" / "two_boxes_intersecting.step"
    projected = project(step_path)

    assert projected.volume == pytest.approx(1.5)
    assert projected.surface_area == pytest.approx(8.0)
    assert projected.base_area == pytest.approx(1.0)
    assert projected.projected_area == pytest.approx(1.0)
    assert projected.is_watertight is True

    component_1 = measure(step_path, step_components=(1,))
    assert component_1.volume == pytest.approx(1.0)
    assert component_1.surface_area == pytest.approx(6.0)

    inspected = inspect_model(step_path, step_components=(2,), require_mesh=False)
    assert inspected.component_names == ("Component 1", "Component 2")
    assert inspected.selected_components == (2,)
    assert inspected.volume == pytest.approx(1.0)
    assert inspected.surface_area == pytest.approx(6.0)


@pytest.mark.parametrize("metric_source", ["brep", "mesh"])
def test_step_subtract_mode_removes_disabled_overlap_and_excludes_cut_face(
    tmp_path: Path,
    metric_source: str,
) -> None:
    step_path = tmp_path / "subtracting_boxes.step"
    enabled = BRepPrimAPI_MakeBox(2000.0, 1000.0, 1000.0).Shape()
    disabled = BRepPrimAPI_MakeBox(gp_Pnt(1000.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()
    _write_step_compound(step_path, [enabled, disabled])

    subtracted = measure(
        step_path,
        step_components=(1,),
        step_component_mode="subtract",
        step_metric_source=metric_source,
    )

    assert subtracted.volume == pytest.approx(1.0)
    assert subtracted.surface_area == pytest.approx(5.0)
    assert subtracted.newly_exposed_surface_area == pytest.approx(1.0)
    assert subtracted.base_area == pytest.approx(0.0)
    assert subtracted.step_component_mode == "subtract"
    assert "subtract" in (subtracted.method or "")

    if metric_source == "brep":
        inspected = inspect_model(
            step_path,
            step_components=(1,),
            step_component_mode="subtract",
        )
        marked_faces = inspected.faces[list(inspected.newly_exposed_face_indices)]
        triangles = inspected.vertices[marked_faces]
        assert triangles[:, :, 0] == pytest.approx(1.0)
        marked_area = (
            np.linalg.norm(
                np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]),
                axis=1,
            ).sum()
            / 2.0
        )
        assert marked_area == pytest.approx(1.0)

        reversed_axis = measure(
            step_path,
            step_components=(1,),
            step_component_mode="subtract",
            axis_map="-x,y,z",
        )
        assert reversed_axis.base_area == pytest.approx(1.0)


def test_step_subtract_mode_excludes_internal_cavity_surface(tmp_path: Path) -> None:
    step_path = tmp_path / "internal_cavity.step"
    enabled = BRepPrimAPI_MakeBox(3000.0, 3000.0, 3000.0).Shape()
    disabled = BRepPrimAPI_MakeBox(gp_Pnt(1000.0, 1000.0, 1000.0), 1000.0, 1000.0, 1000.0).Shape()
    _write_step_compound(step_path, [enabled, disabled])

    measured = measure(
        step_path,
        step_components=(1,),
        step_component_mode="subtract",
    )

    assert measured.volume == pytest.approx(26.0)
    assert measured.surface_area == pytest.approx(54.0)
    assert measured.newly_exposed_surface_area == pytest.approx(6.0)
    assert measured.base_area == pytest.approx(9.0)


def test_step_subtract_mode_returns_zero_for_empty_result(tmp_path: Path) -> None:
    step_path = tmp_path / "empty_subtraction.step"
    enabled = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    disabled = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    _write_step_compound(step_path, [enabled, disabled])

    measured = measure(
        step_path,
        step_components=(1,),
        step_component_mode="subtract",
    )
    projected = project(
        step_path,
        step_components=(1,),
        step_component_mode="subtract",
    )

    assert measured.volume == pytest.approx(0.0)
    assert measured.surface_area == pytest.approx(0.0)
    assert measured.newly_exposed_surface_area == pytest.approx(0.0)
    assert measured.x_min is None
    assert projected.projected_area == pytest.approx(0.0)
    assert "empty shape" in "; ".join(measured.warnings)


def test_step_subtract_mode_with_all_components_selected_is_a_noop(tmp_path: Path) -> None:
    step_path = tmp_path / "all_selected.step"
    enabled = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    other = BRepPrimAPI_MakeBox(gp_Pnt(500.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()
    _write_step_compound(step_path, [enabled, other])

    measured = measure(step_path, step_component_mode="subtract")

    assert measured.volume == pytest.approx(1.5)
    assert measured.surface_area == pytest.approx(8.0)
    assert measured.newly_exposed_surface_area is None


@pytest.mark.parametrize("disabled_x", [1000.0, 2000.0])
def test_step_subtract_mode_preserves_nonoverlapping_enabled_shape(
    tmp_path: Path,
    disabled_x: float,
) -> None:
    step_path = tmp_path / f"nonoverlapping_subtraction_{disabled_x:g}.step"
    enabled = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    disabled = BRepPrimAPI_MakeBox(gp_Pnt(disabled_x, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()
    _write_step_compound(step_path, [enabled, disabled])

    measured = measure(
        step_path,
        step_components=(1,),
        step_component_mode="subtract",
    )

    assert measured.volume == pytest.approx(1.0)
    assert measured.surface_area == pytest.approx(6.0)
    assert measured.newly_exposed_surface_area == pytest.approx(0.0)


def test_step_subtract_mode_cli_options_and_inspect_component_list(tmp_path: Path) -> None:
    step_path = tmp_path / "cli_subtract.step"
    output = tmp_path / "subtracted.csv"
    enabled = BRepPrimAPI_MakeBox(2000.0, 1000.0, 1000.0).Shape()
    disabled = BRepPrimAPI_MakeBox(gp_Pnt(1000.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()
    _write_step_compound(step_path, [enabled, disabled])

    measured = CliRunner().invoke(
        app,
        [
            "measure",
            str(step_path),
            "--step-component",
            "1",
            "--component-mode",
            "subtract",
            "--step-metrics",
            "mesh",
            "--out",
            str(output),
        ],
    )
    inspected = CliRunner().invoke(app, ["inspect", str(step_path)])

    assert measured.exit_code == 0, measured.output
    with output.open(encoding="utf-8", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["method"] == "step-mesh-subtract"
    assert float(row["volume"]) == pytest.approx(1.0)
    assert float(row["surface_area"]) == pytest.approx(5.0)
    assert float(row["newly_exposed_surface_area"]) == pytest.approx(1.0)
    assert float(row["base_area"]) == pytest.approx(0.0)
    assert inspected.exit_code == 0, inspected.output
    assert "component_list" in inspected.output
    assert "1: Component 1" in inspected.output


def _bored_cylinder_and_tangent_torus():
    # The torus' inner equator touches the cylinder's outer face along one line.
    # Without a fuzzy value OpenCascade 7.9 fuses these into a valid solid of
    # about 1599 mm^3 (the torus alone) instead of about 6024 mm^3.
    outer = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10.0, 20.0)
    bore = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -1), gp_Dir(0, 0, 1)), 5.0, 22.0)
    cylinder = BRepAlgoAPI_Cut(outer.Shape(), bore.Shape()).Shape()
    torus = BRepPrimAPI_MakeTorus(gp_Ax2(gp_Pnt(0, 16, 10), gp_Dir(0, 0, 1)), 9.0, 3.0).Shape()
    return cylinder, torus


def test_step_union_of_tangent_curved_solids_keeps_both_solids(tmp_path: Path) -> None:
    step_path = tmp_path / "tangent_torus.step"
    cylinder, torus = _bored_cylinder_and_tangent_torus()
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    builder.Add(compound, cylinder)
    builder.Add(compound, torus)
    _write_step_with_unit(step_path, compound, "MM")

    measured = measure(step_path, output_unit="millimeters")

    # Monte Carlo estimate of the union: 6021 +- 66 mm^3; parts sum to 6311 mm^3.
    assert measured.volume == pytest.approx(6024.5, rel=1.0e-3)
    assert not any("boolean-union" in warning for warning in measured.warnings)


def _union_kwargs(ocp):
    return dict(
        BRepAlgoAPI_Fuse=ocp.BRepAlgoAPI_Fuse,
        TopAbs_SOLID=ocp.TopAbs_SOLID,
        TopExp_Explorer=ocp.TopExp_Explorer,
        TopoDS=ocp.TopoDS,
    )


def _compound(shapes):
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def test_union_check_rejects_union_that_lost_a_solid() -> None:
    kwargs = dict(ocp=load_ocp_bindings())
    cylinder, torus = _bored_cylinder_and_tangent_torus()
    separate = BRepPrimAPI_MakeBox(gp_Pnt(30, 30, 0), 5, 5, 5).Shape()

    assert _ocp_union_matches_solids(_compound([torus, separate]), [torus, separate], **kwargs)
    assert not _ocp_union_matches_solids(torus, [cylinder, torus], **kwargs)


def test_union_check_samples_every_solid_of_a_sparse_assembly() -> None:
    kwargs = dict(ocp=load_ocp_bindings())
    near = BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape()
    far = BRepPrimAPI_MakeBox(gp_Pnt(100, 100, 100), 1.0, 1.0, 1.0).Shape()

    # Almost all of the assembly's bounding box is empty space.
    assert _ocp_union_matches_solids(_compound([near, far]), [near, far], **kwargs)
    assert not _ocp_union_matches_solids(near, [near, far], **kwargs)


def _thin_hollow_cylinder():
    outer = BRepPrimAPI_MakeCylinder(10.0, 20.0).Shape()
    inner = BRepPrimAPI_MakeCylinder(9.9, 20.0).Shape()
    return ocp_module._extract_ocp_solids(
        BRepAlgoAPI_Cut(outer, inner).Shape(),
        TopAbs_SOLID=load_ocp_bindings().TopAbs_SOLID,
        TopExp_Explorer=TopExp_Explorer,
        TopoDS=TopoDS,
    )[0]


def test_union_check_finds_interior_points_of_thin_walled_solids() -> None:
    ocp = load_ocp_bindings()
    cylinder = _thin_hollow_cylinder()
    cube = BRepPrimAPI_MakeBox(gp_Pnt(30, 0, 0), 1.0, 1.0, 1.0).Shape()

    # Random points in the cylinder's bounding box almost never land in its 0.1 mm wall.
    assert not _ocp_union_matches_solids(cube, [cylinder, cube], ocp=ocp)
    fused, unioned = _boolean_union_ocp_solids(_compound([cylinder, cube]), **_union_kwargs(ocp))
    assert unioned is True
    assert _ocp_shape_metric(fused, ocp.GProp_GProps, ocp.BRepGProp, "VolumeProperties") == (
        pytest.approx(1.0 + np.pi * (10.0**2 - 9.9**2) * 20.0)
    )


def test_union_check_accepts_nested_and_overlapping_solids_in_any_order() -> None:
    ocp = load_ocp_bindings()
    outer = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    nested = BRepPrimAPI_MakeBox(gp_Pnt(2, 2, 2), 3.0, 3.0, 3.0).Shape()
    overlapping = BRepPrimAPI_MakeBox(gp_Pnt(8, 8, 8), 4.0, 4.0, 4.0).Shape()

    for solids in ([outer, nested, overlapping], [overlapping, nested, outer]):
        fused, unioned = _boolean_union_ocp_solids(_compound(solids), **_union_kwargs(ocp))
        assert unioned is True
        assert _ocp_shape_metric(fused, ocp.GProp_GProps, ocp.BRepGProp, "VolumeProperties") == (
            pytest.approx(1000.0 + 64.0 - 8.0)
        )
    assert not _ocp_union_matches_solids(outer, [outer, overlapping], ocp=ocp)


@pytest.mark.parametrize(
    "case", ["no_interior_points", "intersector_raises", "intersector_not_done", "infinite_bounds"]
)
def test_union_check_that_cannot_verify_does_not_pass(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    ocp = load_ocp_bindings()
    near = BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape()
    far = BRepPrimAPI_MakeBox(gp_Pnt(3, 0, 0), 1.0, 1.0, 1.0).Shape()
    union = _compound([near, far])

    def failing_intersector():
        raise RuntimeError("no intersector")

    class NotDoneIntersector:
        def Load(self, shape, tolerance):
            pass

        def Perform(self, line, start, end):
            pass

        def IsDone(self):
            return False

        def NbPnt(self):
            return 1

    if case == "no_interior_points":
        monkeypatch.setattr(ocp_module, "_ocp_points_inside_solid", lambda *a, **k: [])
        assert not _ocp_union_matches_solids(near, [near], ocp=ocp)
    elif case == "infinite_bounds":
        infinite = (float("-inf"), 0.0, 0.0, float("inf"), 1.0, 1.0)
        monkeypatch.setattr(ocp_module, "_ocp_bounds", lambda shape, **_: infinite)
        assert not _ocp_union_matches_solids(union, [near, far], ocp=ocp)
    else:
        intersector = failing_intersector if case == "intersector_raises" else NotDoneIntersector
        broken = dataclasses.replace(ocp, IntCurvesFace_ShapeIntersector=intersector)
        assert not _ocp_union_matches_solids(union, [near, far], ocp=broken)


def test_union_fuzzy_value_does_not_close_gaps_next_to_distant_parts() -> None:
    ocp = load_ocp_bindings()
    cubes = [
        BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), 1.0, 1.0, 1.0).Shape() for x in (0.0, 1.005, 100000.0)
    ]

    fused, unioned = _boolean_union_ocp_solids(_compound(cubes), **_union_kwargs(ocp))

    assert unioned is True
    assert _ocp_shape_metric(fused, ocp.GProp_GProps, ocp.BRepGProp, "VolumeProperties") == (
        pytest.approx(3.0)
    )
    assert _ocp_shape_metric(fused, ocp.GProp_GProps, ocp.BRepGProp, "SurfaceProperties") == (
        pytest.approx(18.0)
    )


def test_union_retries_with_larger_fuzzy_value_then_gives_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ocp = load_ocp_bindings()
    boxes = [
        BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape(),
        BRepPrimAPI_MakeBox(gp_Pnt(0.5, 0, 0), 1.0, 1.0, 1.0).Shape(),
    ]
    compound = _compound(boxes)
    fuzzy_values: list[float] = []
    original_fuse = ocp_module._fuse_ocp_solids

    def recording_fuse(solids, *, fuzzy_value, **kwargs):
        fuzzy_values.append(fuzzy_value)
        return original_fuse(solids, fuzzy_value=fuzzy_value, **kwargs)

    monkeypatch.setattr(ocp_module, "_fuse_ocp_solids", recording_fuse)
    verdicts = iter([False, True])
    monkeypatch.setattr(ocp_module, "_ocp_union_matches_solids", lambda *a, **k: next(verdicts))
    fused, unioned = _boolean_union_ocp_solids(compound, **_union_kwargs(ocp))
    assert unioned is True
    assert fuzzy_values == list(ocp_module._UNION_FUZZY_VALUES_MM)
    assert _ocp_shape_metric(fused, ocp.GProp_GProps, ocp.BRepGProp, "VolumeProperties") == (
        pytest.approx(1.5)
    )

    monkeypatch.setattr(ocp_module, "_ocp_union_matches_solids", lambda *a, **k: False)
    fused, unioned = _boolean_union_ocp_solids(compound, **_union_kwargs(ocp))
    assert unioned is None
    assert fused is compound


def test_union_retries_when_fuse_result_is_invalid(monkeypatch: pytest.MonkeyPatch) -> None:
    ocp = load_ocp_bindings()
    boxes = [
        BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape(),
        BRepPrimAPI_MakeBox(gp_Pnt(0.5, 0, 0), 1.0, 1.0, 1.0).Shape(),
    ]
    validity = iter([False, True])
    monkeypatch.setattr(ocp_module, "_ocp_shape_is_valid", lambda *a: next(validity))
    checks: list[bool] = []
    original_check = ocp_module._ocp_union_matches_solids

    def recording_check(*args, **kwargs):
        checks.append(True)
        return original_check(*args, **kwargs)

    monkeypatch.setattr(ocp_module, "_ocp_union_matches_solids", recording_check)
    fused, unioned = _boolean_union_ocp_solids(_compound(boxes), **_union_kwargs(ocp))

    assert unioned is True
    assert len(checks) == 1
    assert _ocp_shape_metric(fused, ocp.GProp_GProps, ocp.BRepGProp, "VolumeProperties") == (
        pytest.approx(1.5)
    )


def test_step_validates_the_cut_even_after_validating_the_union(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "cut_after_union.step"
    _write_step_compound(
        path,
        [BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), 10, 10, 10).Shape() for x in (0, 5, 12)],
    )
    # Approve the union of the first two components, then reject the cut.
    validity = iter([True, False])
    monkeypatch.setattr(ocp_module, "_ocp_shape_is_valid", lambda *a: next(validity))
    result = inspect_model(path, step_components=(1, 2), step_component_mode="subtract")
    assert result.is_watertight is False
    assert result.volume is None


def test_rejected_union_warns_in_filter_mode_and_fails_subtraction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ocp_module, "_ocp_union_matches_solids", lambda *a, **k: False)
    step_path = SAMPLES_DIR / "two_boxes_intersecting" / "two_boxes_intersecting.step"

    measured = measure(step_path)
    assert measured.volume == pytest.approx(2.0)
    assert any("Could not boolean-union" in warning for warning in measured.warnings)

    three_path = tmp_path / "three_boxes.step"
    _write_step_compound(
        three_path,
        [
            BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape(),
            BRepPrimAPI_MakeBox(gp_Pnt(500.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape(),
            BRepPrimAPI_MakeBox(gp_Pnt(0.0, 500.0, 0.0), 1000.0, 1000.0, 1000.0).Shape(),
        ],
    )
    with pytest.raises(ValueError, match="Could not boolean-union enabled STEP components"):
        measure(three_path, step_components=(1, 2), step_component_mode="subtract")


def test_step_assembly_files_are_boolean_unioned_for_measurements(tmp_path: Path) -> None:
    step_a = tmp_path / "inch_box_a.step"
    step_b = tmp_path / "inch_box_b.step"
    box_a = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    box_b = BRepPrimAPI_MakeBox(gp_Pnt(500.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()
    _write_step_with_unit(step_a, box_a, "INCH")
    _write_step_with_unit(step_b, box_b, "INCH")

    inspected = inspect_model([step_a, step_b])
    assert inspected.input_unit == "in"
    assert inspected.bounds == pytest.approx((0.0, 1.5, 0.0, 1.0, 0.0, 1.0))
    assert inspected.vertices.max(axis=0) == pytest.approx((1.5, 1.0, 1.0))

    measured = measure_model(inspected)
    assert measured.volume == pytest.approx(1.5)
    assert measured.surface_area == pytest.approx(8.0)
    assert measured.base_area == pytest.approx(1.0)
    assert measured.is_watertight is True
    assert measured.method == "step-brep-assembly"

    projected = project_model(inspected)
    assert projected.projected_area == pytest.approx(1.0)
    assert projected.method == "step-brep-assembly+mesh-projection"

    subtracted = measure(
        [step_a, step_b],
        step_components=(1,),
        step_component_mode="subtract",
    )
    assert subtracted.volume == pytest.approx(0.5)
    assert subtracted.surface_area == pytest.approx(3.0)
    assert subtracted.newly_exposed_surface_area == pytest.approx(1.0)
    assert subtracted.base_area == pytest.approx(0.0)
    assert subtracted.method == "step-brep-subtract-assembly"


def test_step_assembly_files_accept_global_component_selection() -> None:
    paths = [
        SAMPLES_DIR / "multi_file_step_components" / "box_pair_a.step",
        SAMPLES_DIR / "multi_file_step_components" / "box_pair_b.step",
    ]
    inspected = inspect_model(paths)
    assert inspected.component_names == (
        "box_pair_a.step: Component 1",
        "box_pair_a.step: Component 2",
        "box_pair_b.step: Component 1",
        "box_pair_b.step: Component 2",
    )
    assert inspected.selected_components == (1, 2, 3, 4)
    assert inspected.volume == pytest.approx(4.0)
    assert inspected.surface_area == pytest.approx(24.0)
    assert inspected.base_area == pytest.approx(4.0)
    assert project_model(inspected).projected_area == pytest.approx(4.0)

    projected = project(paths, step_components=(2, 3))
    assert projected.volume == pytest.approx(2.0)
    assert projected.surface_area == pytest.approx(12.0)
    assert projected.base_area == pytest.approx(2.0)
    assert projected.projected_area == pytest.approx(2.0)
    assert projected.method == "step-brep-assembly+mesh-projection"
    assert projected.step_components == (2, 3)
    assert projected.step_component_names == (
        "box_pair_a.step: Component 2",
        "box_pair_b.step: Component 1",
    )

    # Selecting only a component in the second file must omit the entire first file.
    measured = measure(paths, step_components=(3,))
    assert measured.volume == pytest.approx(1.0)
    assert measured.surface_area == pytest.approx(6.0)
    assert measured.is_watertight is True
    assert measured.method == "step-brep-assembly"
    assert measured.step_components == (3,)
    assert measured.step_component_names == ("box_pair_b.step: Component 1",)


def test_step_assembly_preserves_surface_only_file_alongside_solid(tmp_path: Path) -> None:
    solid_path = tmp_path / "solid.step"
    surface_path = tmp_path / "surface.step"
    _write_step_compound(
        solid_path,
        [BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()],
    )

    polygon = BRepBuilderAPI_MakePolygon()
    polygon.Add(gp_Pnt(2000.0, 2000.0, 0.0))
    polygon.Add(gp_Pnt(2000.0, 3000.0, 0.0))
    polygon.Add(gp_Pnt(2000.0, 3000.0, 1000.0))
    polygon.Add(gp_Pnt(2000.0, 2000.0, 1000.0))
    polygon.Close()
    surface = BRepBuilderAPI_MakeFace(polygon.Wire()).Face()
    _write_step_compound(surface_path, [surface])

    measured = measure([solid_path, surface_path])
    projected = project([solid_path, surface_path])

    assert measured.volume is None
    assert measured.surface_area == pytest.approx(7.0)
    assert measured.is_watertight is False
    assert measured.x_max == pytest.approx(2.0)
    assert measured.y_max == pytest.approx(3.0)
    assert "non-solid faces" in "; ".join(measured.warnings)
    assert projected.surface_area == pytest.approx(7.0)
    assert projected.projected_area == pytest.approx(2.0)
    assert projected.is_watertight is False


def test_step_assembly_preserves_loose_face_from_file_that_also_has_solid(
    tmp_path: Path,
) -> None:
    hybrid_path = tmp_path / "hybrid.step"
    other_solid_path = tmp_path / "other_solid.step"
    solid = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    polygon = BRepBuilderAPI_MakePolygon()
    polygon.Add(gp_Pnt(2000.0, 2000.0, 0.0))
    polygon.Add(gp_Pnt(2000.0, 3000.0, 0.0))
    polygon.Add(gp_Pnt(2000.0, 3000.0, 1000.0))
    polygon.Add(gp_Pnt(2000.0, 2000.0, 1000.0))
    polygon.Close()
    loose_face = BRepBuilderAPI_MakeFace(polygon.Wire()).Face()
    _write_step_compound(hybrid_path, [solid, loose_face])
    _write_step_compound(
        other_solid_path,
        [BRepPrimAPI_MakeBox(gp_Pnt(4000.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()],
    )

    measured = measure([hybrid_path, other_solid_path])
    projected = project([hybrid_path, other_solid_path])

    assert measured.volume is None
    assert measured.surface_area == pytest.approx(13.0)
    assert measured.is_watertight is False
    assert (
        measured.x_min,
        measured.x_max,
        measured.y_min,
        measured.y_max,
        measured.z_min,
        measured.z_max,
    ) == pytest.approx((0.0, 5.0, 0.0, 3.0, 0.0, 1.0))
    assert "non-solid faces" in "; ".join(measured.warnings)
    assert projected.surface_area == pytest.approx(13.0)
    assert projected.projected_area == pytest.approx(2.0)


def test_step_thin_plate_counts_only_the_retained_rear_face(tmp_path: Path) -> None:
    from cadmetrics.gui.viewer_geometry import base_face_mask

    path = tmp_path / "plate.step"
    plate = BRepPrimAPI_MakeBox(0.001, 1000, 1000).Shape()
    cutter = BRepPrimAPI_MakeBox(gp_Pnt(0.0005, -10, -10), 10, 1020, 1020).Shape()
    _write_step_compound(path, [plate, cutter])
    model = inspect_model(path, step_components=(1,), require_mesh=False)
    assert model.base_area == pytest.approx(1.0, rel=1e-12)
    assert model.face_count == 0

    cut = inspect_model(path, step_components=(1,), step_component_mode="subtract")
    assert cut.base_area == 0.0
    assert "No retained Xmax base face" in " ".join(cut.warnings)
    assert not base_face_mask(cut.vertices, cut.faces, 1e-6, cut.newly_exposed_face_indices).any()


def test_step_base_preserves_the_native_target_when_output_bounds_round_to_zero(
    tmp_path: Path,
) -> None:
    path = tmp_path / "offset.step"
    shape = BRepPrimAPI_MakeBox(gp_Pnt(0, 5e-7, 0), 10, 20, 30).Shape()
    _write_step_with_unit(path, shape, "MM")

    # The mapped end is 5e-10 m from zero, well outside the base tolerance.
    model = inspect_model(path, axis_map="-y,x,z", base_tolerance=1e-10, require_mesh=False)
    assert model.bounds is not None and model.bounds[1] == 0.0
    assert model.base_area == pytest.approx(3e-4)


def test_step_base_area_uses_the_xmax_end(tmp_path: Path) -> None:
    step_path = tmp_path / "asymmetric_ends.step"
    small_end = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    large_end = BRepPrimAPI_MakeBox(
        gp_Pnt(1000.0, 0.0, 0.0),
        1000.0,
        2000.0,
        1000.0,
    ).Shape()
    _write_step_compound(step_path, [small_end, large_end])

    assert measure(step_path).base_area == pytest.approx(2.0)


def test_step_base_area_falls_back_to_mesh_when_exact_calculation_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    step_path = tmp_path / "box.step"
    shape = BRepPrimAPI_MakeBox(1000.0, 2000.0, 3000.0).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone

    monkeypatch.setattr(
        "cadmetrics._step_io._ocp_xmax_base_area",
        lambda *args, **kwargs: (0.0, False, True),
    )

    measured = measure(step_path)

    assert measured.base_area == pytest.approx(6.0)
    assert "mesh fallback" in "; ".join(measured.warnings)


def test_step_subtract_base_area_mesh_fallback_excludes_newly_exposed_faces(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    step_path = tmp_path / "subtract_base_fallback.step"
    enabled = BRepPrimAPI_MakeBox(2000.0, 1000.0, 1000.0).Shape()
    disabled = BRepPrimAPI_MakeBox(gp_Pnt(1000.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()
    _write_step_compound(step_path, [enabled, disabled])
    monkeypatch.setattr(
        "cadmetrics._step_io._ocp_xmax_base_area",
        lambda *args, **kwargs: (0.0, False, True),
    )

    measured = measure(
        step_path,
        step_components=(1,),
        step_component_mode="subtract",
    )

    assert measured.base_area == pytest.approx(0.0)
    assert "excluding newly exposed surfaces" in "; ".join(measured.warnings)


def test_step_subtract_base_area_is_unset_when_face_classification_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    step_path = tmp_path / "subtract_unclassified_faces.step"
    enabled = BRepPrimAPI_MakeBox(2000.0, 1000.0, 1000.0).Shape()
    disabled = BRepPrimAPI_MakeBox(gp_Pnt(1000.0, 0.0, 0.0), 1000.0, 1000.0, 1000.0).Shape()
    _write_step_compound(step_path, [enabled, disabled])
    monkeypatch.setattr(
        "cadmetrics._ocp._classify_cut_result_faces",
        lambda *args, **kwargs: (None, None),
    )

    measured = measure(
        step_path,
        step_components=(1,),
        step_component_mode="subtract",
    )

    assert measured.base_area is None
    assert "base_area was left unset" in "; ".join(measured.warnings)


def test_step_assembly_component_selection_rejects_empty_and_out_of_range(tmp_path: Path) -> None:
    step_a = tmp_path / "body.step"
    step_b = tmp_path / "wing.step"
    _write_step_compound(step_a, [BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()])
    _write_step_compound(step_b, [BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()])

    with pytest.raises(ValueError, match="Select at least one STEP component"):
        measure([step_a, step_b], step_components=())
    with pytest.raises(ValueError, match="STEP component index out of range"):
        measure([step_a, step_b], step_components=(3,))


def test_step_component_name_filter_rejects_internal_names() -> None:
    assert _usable_step_component_name("wing") == "wing"
    assert _usable_step_component_name("  horizontal tail:1  ") == "horizontal tail:1"
    assert _usable_step_component_name("3") is None
    assert _usable_step_component_name("Open CASCADE STEP translator 7.9 6") is None


def _write_step_compound(path: Path, shapes) -> None:
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    writer = STEPControl_Writer()
    writer.Transfer(compound, STEPControl_AsIs)
    assert writer.Write(str(path)) == IFSelect_RetDone


def _write_step_with_unit(path: Path, shape, writer_unit: str) -> None:
    # Construct once so OpenCascade registers the Interface_Static parameters.
    STEPControl_Writer()
    previous_unit = _static(Interface_Static, "CVal")("write.step.unit")
    assert _static(Interface_Static, "SetCVal")("write.step.unit", writer_unit)
    try:
        writer = STEPControl_Writer()
        writer.Transfer(shape, STEPControl_AsIs)
        assert writer.Write(str(path)) == IFSelect_RetDone
    finally:
        assert _static(Interface_Static, "SetCVal")("write.step.unit", previous_unit)


def _write_open_step_box(path: Path) -> None:
    shape = BRepPrimAPI_MakeBox(1000.0, 1000.0, 1000.0).Shape()
    faces = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    face_method = _static(TopoDS, "Face")
    while explorer.More():
        faces.append(face_method(explorer.Current()))
        explorer.Next()
    _write_step_compound(path, faces[:-1])


@pytest.mark.parametrize(
    ("step_paths", "expected_solids"),
    [
        (("two_boxes_intersecting/two_boxes_intersecting.step",), 2),
        (
            (
                "multi_file_step_components/box_pair_a.step",
                "multi_file_step_components/box_pair_b.step",
            ),
            4,
        ),
        # A single solid takes the no-op path and must come back unchanged.
        (("satellite/satellite.step",), 1),
    ],
)
def test_single_fuse_union_matches_pairwise_union(
    step_paths: tuple[str, ...],
    expected_solids: int,
) -> None:
    ocp = load_ocp_bindings()
    solids = [
        solid
        for step_path in step_paths
        for solid in _extract_ocp_solids(
            _read_step_file(SAMPLES_DIR / step_path, input_unit="auto", ocp=ocp).shape,
            TopAbs_SOLID=ocp.TopAbs_SOLID,
            TopExp_Explorer=ocp.TopExp_Explorer,
            TopoDS=ocp.TopoDS,
        )
    ]
    assert len(solids) == expected_solids
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for solid in solids:
        builder.Add(compound, solid)

    fused, unioned = _boolean_union_ocp_solids(
        compound,
        BRepAlgoAPI_Fuse=ocp.BRepAlgoAPI_Fuse,
        TopAbs_SOLID=ocp.TopAbs_SOLID,
        TopExp_Explorer=ocp.TopExp_Explorer,
        TopoDS=ocp.TopoDS,
    )
    reference = _pairwise_union_reference(solids)

    assert unioned is (expected_solids > 1)
    assert _union_signature(fused) == pytest.approx(_union_signature(reference), rel=1e-9)


def test_ocp_shape_set_uses_is_same_semantics() -> None:
    box = BRepPrimAPI_MakeBox(1.0, 2.0, 3.0).Shape()
    other_box = BRepPrimAPI_MakeBox(1.0, 2.0, 3.0).Shape()
    faces = _explore_ocp_subshapes(box, TopAbs_FACE, TopExp_Explorer)
    shape_set = _OcpShapeSet(faces[:3])

    assert faces[0] in shape_set
    assert faces[0].Reversed() in shape_set
    assert faces[3] not in shape_set
    assert box not in shape_set
    assert _explore_ocp_subshapes(other_box, TopAbs_FACE, TopExp_Explorer)[0] not in shape_set
    assert shape_set.add(faces[3]) is True
    assert shape_set.add(faces[3].Reversed()) is False
    # The same shape at a different location is not the same shape.
    shift = gp_Trsf()
    shift.SetTranslation(gp_Vec(10.0, 0.0, 0.0))
    assert faces[0].Moved(TopLoc_Location(shift)) not in shape_set


def _pairwise_union_reference(solids):
    ocp = load_ocp_bindings()
    fused = solids[0]
    for solid in solids[1:]:
        fuse = ocp.BRepAlgoAPI_Fuse(fused, solid)
        fuse.Build()
        assert fuse.IsDone()
        fuse.SimplifyResult(True, True, 1.0e-7)
        fused = fuse.Shape()
    return fused


def _union_signature(shape) -> tuple[float, float, int, int, bool]:
    ocp = load_ocp_bindings()
    volume = _ocp_volume_metric_gk(shape, GProp_GProps=ocp.GProp_GProps, BRepGProp=ocp.BRepGProp)
    area = _ocp_shape_metric(shape, ocp.GProp_GProps, ocp.BRepGProp, "SurfaceProperties")
    assert volume is not None and area is not None
    return (
        volume,
        area,
        len(_explore_ocp_subshapes(shape, ocp.TopAbs_FACE, ocp.TopExp_Explorer)),
        len(_explore_ocp_subshapes(shape, ocp.TopAbs_SOLID, ocp.TopExp_Explorer)),
        bool(ocp.BRepCheck_Analyzer(shape).IsValid()),
    )


def test_component_preview_meshes_are_display_only() -> None:
    from cadmetrics.api import _inspect_model_with_options
    from cadmetrics.load_options import ModelLoadOptions

    paths = (
        SAMPLES_DIR / "multi_file_step_components" / "box_pair_a.step",
        SAMPLES_DIR / "multi_file_step_components" / "box_pair_b.step",
    )
    plain = _inspect_model_with_options(
        paths, ModelLoadOptions.resolve(axis_map="y,-x,z", step_components=(1, 3))
    )
    preview = _inspect_model_with_options(
        paths,
        ModelLoadOptions.resolve(
            axis_map="y,-x,z", step_components=(1, 3), component_preview_meshes=True
        ),
    )
    assert plain.component_meshes == ()
    assert len(preview.component_meshes) == len(preview.component_names) == 4
    for field_name in ("volume", "surface_area", "base_area", "bounds", "selected_components"):
        assert getattr(preview, field_name) == getattr(plain, field_name)
    np.testing.assert_array_equal(preview.vertices, plain.vertices)
    # Component meshes share the model's output units and axis map.
    selected = np.vstack([preview.component_meshes[index - 1][0] for index in (1, 3)])
    np.testing.assert_allclose(selected.min(axis=0), preview.vertices.min(axis=0))
    np.testing.assert_allclose(selected.max(axis=0), preview.vertices.max(axis=0))
    assert preview.component_mesh_elapsed_sec > 0.0


def test_component_preview_meshes_are_coarser_than_the_measurement_mesh(tmp_path: Path) -> None:
    from cadmetrics.api import _inspect_model_with_options
    from cadmetrics.load_options import ModelLoadOptions

    path = tmp_path / "spheres.step"
    _write_step_compound(
        path,
        [
            BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), 1.0).Shape(),
            BRepPrimAPI_MakeSphere(gp_Pnt(5.0, 0.0, 0.0), 1.0).Shape(),
        ],
    )
    plain = _inspect_model_with_options(
        path, ModelLoadOptions.resolve(mesh_deflection="auto-precise")
    )
    preview = _inspect_model_with_options(
        path,
        ModelLoadOptions.resolve(mesh_deflection="auto-precise", component_preview_meshes=True),
    )
    preview_triangles = sum(faces.shape[0] for _, faces in preview.component_meshes)
    assert 0 < preview_triangles * 5 < preview.faces.shape[0]
    default = _inspect_model_with_options(
        path, ModelLoadOptions.resolve(component_preview_meshes=True)
    )
    default_preview_triangles = sum(faces.shape[0] for _, faces in default.component_meshes)
    assert 0 < default_preview_triangles < default.faces.shape[0]
    # Meshing the copies must not touch the measured mesh or metrics.
    np.testing.assert_array_equal(preview.vertices, plain.vertices)
    np.testing.assert_array_equal(preview.faces, plain.faces)
    assert preview.volume == plain.volume
    assert preview.surface_area == plain.surface_area


def test_component_preview_meshes_follow_each_component_size(tmp_path: Path) -> None:
    from cadmetrics.api import _inspect_model_with_options
    from cadmetrics.load_options import ModelLoadOptions

    # Selecting only the small sphere makes the automatic model deflection tiny; the
    # unchecked large sphere must still get a coarse preview mesh.
    path = tmp_path / "small_and_large_spheres.step"
    _write_step_compound(
        path,
        [
            BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), 1.0).Shape(),
            BRepPrimAPI_MakeSphere(gp_Pnt(150.0, 0.0, 0.0), 50.0).Shape(),
        ],
    )
    plain = _inspect_model_with_options(path, ModelLoadOptions.resolve(step_components=(1,)))
    preview = _inspect_model_with_options(
        path, ModelLoadOptions.resolve(step_components=(1,), component_preview_meshes=True)
    )
    everything = _inspect_model_with_options(
        path, ModelLoadOptions.resolve(component_preview_meshes=True)
    )
    small, large = (faces.shape[0] for _, faces in preview.component_meshes)
    # Same shape, so the large sphere needs no more triangles than the small one.
    assert 0 < large <= small * 2
    # Without the fix the large sphere had about 145,000 triangles.
    assert large < 20_000
    assert large <= everything.component_meshes[1][1].shape[0] * 2
    np.testing.assert_array_equal(preview.vertices, plain.vertices)
    np.testing.assert_array_equal(preview.faces, plain.faces)
    assert preview.volume == plain.volume
    assert preview.surface_area == plain.surface_area
