# cadmetrics Requirements

## Goal

Build a Python package for aerodynamic and drag-area evaluation by measuring CAD geometry
from STL and STEP files.

## Users

- Primary users: the author and design engineers with similar skill level
- Primary use case: aerodynamic projected-area and resistance-area evaluation

## MVP

- Manage the project with `uv`
- Provide a pip-installable Python package named `cadmetrics`
- Provide a CLI entry point named `cadmetrics`
- Provide an optional PySide6 GUI entry point named `cadmetrics-gui`
- Support STL ASCII/Binary and STEP input
- Support CLI/API calculation from multiple files when all files are the same format
- Calculate volume and surface area
- Calculate exterior base-face area at cadmetrics-coordinate `Xmax`
- Calculate orthographic projected outline area
- Sweep all combinations for the selected attitude mode: alpha/beta or roll/pitch
- Calculate cross-sectional area distributions along the flow (alpha/beta) for area-rule
  studies, with Mach-plane cuts at several roll angles and a slender-body wave-drag estimate
- Write CSV output
- Publish a Python API

## Geometry Scope

- STL is treated as mesh geometry. Self-intersecting or overlapping STL components are not
  repaired automatically; volume and surface area may double-count overlaps in those cases.
- Multi-file STL input is supported by concatenating triangle meshes. It does not perform STL
  boolean union or overlap repair.
- Geometry repair is out of scope for this package; invalid or damaged geometry should be repaired
  in CAD/mesh tools before using cadmetrics.
- STEP volume and surface area should use B-Rep calculations when the `step` extra is installed
- STEP volume should use OCP/OpenCascade `VolumePropertiesGK`
- STEP multiple-solid input should be boolean-unioned before volume and surface-area
  calculation so intersecting solids do not double-count overlap volume
- Multi-file STEP input should be loaded as one combined model and boolean-unioned before volume
  and surface-area calculation when possible.
- Mixed STEP/STL multi-file input is out of scope and should be rejected.
- STEP volume and surface area can optionally be calculated from the tessellated mesh for
  STL-like comparison workflows
- STEP base area should use B-Rep face area at `Xmax` when possible, with tessellated mesh
  fallback on internal calculation failure
- STL base area should use triangle faces on the `Xmax` plane
- STEP projected area is calculated from a tessellated mesh
- STEP `measure` and CLI `inspect` should skip tessellation when B-Rep metrics are sufficient
- Multiple solids are treated as one projected silhouette, so overlapping projected regions are
  counted once
- The GUI, Python API, and CLI can turn STEP solid components on or off before calculation.
- Optional STEP subtraction mode boolean-cuts disabled components from the enabled union and
  reports surfaces newly exposed by subtraction separately.
- Open or non-watertight STL meshes are accepted with warnings and report no volume
- STEP assemblies and compounds are supported geometrically, but assembly metadata is not a
  first-version requirement
- Surface-only STEP geometry is allowed to load if tessellation succeeds, but volume may be zero
  or unavailable

## Units

- Default input length unit: `auto`
- With `auto`, STEP units are read from the file and STL is assumed to be meters
- Input unit can be specified
- Output unit can be specified separately
- Area and volume are reported in the selected output unit squared and cubed

## Attitude Convention

- Default coordinate convention: X aft, Y right, Z up
- Users can remap input model axes by choosing the signed source axis used for cadmetrics X, Y,
  and Z
- CLI `project` accepts single angle values, and CLI `sweep` accepts inclusive
  `start:end:step` ranges
- CLI and GUI projected-area input modes are alpha/beta, roll/pitch, and unit vector
- Alpha/beta mode sweeps every combination of alpha and beta
- Roll/pitch mode sweeps every combination of roll and pitch
- Unit-vector mode calculates one direction without sweep
- `alpha`, `beta`, `roll`, and `pitch` describe the projection direction attitude.
- Projected-area output reports equivalent alpha/beta, roll/pitch, and unit-vector direction
  values for each case, plus an `attitude` column naming the input mode. The input mode's own
  angle pair keeps the requested values unnormalized; the other pair is recovered from the
  direction.
- Projected-area output reports the projected 2D centroid and a corresponding 3D marker
  position on the projection plane through the model center.
- Output rows report model XYZ coordinate bounds in the selected output unit.
- Output rows report the axis map in the normalized form of the `axis_map` option, including the
  default `x,y,z`, so it can be passed back to reproduce a result.
- Output rows report the cadmetrics package version and git hash used for calculation.
- With normalized projection direction `d = (d_x, d_y, d_z)`, recovered output angles are
  `alpha = atan2(d_z, d_x)`, `beta = asin(-d_y)`,
  `pitch = atan2(sqrt(d_y^2 + d_z^2), d_x)`, and `roll = atan2(-d_y, d_z)`.
- Positive roll is the right-hand rotation around the +X axis, so `roll=90 deg` maps the
  roll/pitch direction from +Z toward -Y.

## CLI Shape

```bash
cadmetrics measure model.step --unit m --out result.csv
cadmetrics project model.stl --attitude alpha-beta --alpha 10 --beta 0 --out projected.csv
cadmetrics project model.stl --attitude roll-pitch --roll 0 --pitch 10 --out projected.csv
cadmetrics project model.stl --attitude vector --direction 1,0,0 --out projected.csv
cadmetrics sweep model.step --attitude alpha-beta --alpha -10:20:1 --beta -5:5:1 --out sweep.csv
cadmetrics sweep model.step --attitude roll-pitch --roll 0:90:5 --pitch 0:30:5 --out sweep.csv
cadmetrics inspect model.step
cadmetrics project body.step wing.step tail.step --attitude alpha-beta --alpha 10 --out projected.csv
```

Default `--unit` is `auto`: STEP units are read from the file, and STL is assumed to be meters.

## GUI Shape

The first GUI is a PySide6 desktop application installed through the `gui` extra:

```bash
uv sync --extra gui
cadmetrics-gui
```

Until the first model is opened, the window shows a start screen with a drop area, an `Open…`
button, and sample links (`Satellite`, `Boxes in two files`, and `More…`). Once a file is opened, it
supports one combined calculation model at a time, immediate shape display, a values bar above the
3D view (selected projected or section area in large type alongside the loaded model's `Volume`,
`Surface area`, and `Base area`), a PyVista 3D view, a calculation switch (`Projected area` /
`Sections`), a model summary line with a `Details` popup, `Run` and `Cancel` controls, a progress
bar, a result table and chart, and CSV and image export. GUI file selection can load one file or a
same-format multi-file assembly. Controls below the header are grouped into three tabs: `Attitude`
(`Cutting planes` in `Sections` mode), `Components` (STEP solid component selection with `Exclude`
and `Subtract` modes for single STEP files and same-format multi-file STEP assemblies), and
`Model settings` (units, axis map, mesh quality, STEP metrics, and mesh and base tolerances).
Attitude input supports `Alpha / Beta`, `Roll / Pitch`, and `Vector` modes; angle modes switch each
angle between `Single` (`Angle`) and `Range` (`From`, `To`, `Step`), while `Vector` calculates a
single direction. Unapplied component or model-setting changes are shown in a bottom bar with
`Update 3D View` and applied by `Update 3D View` or `Run` (while pending, the model values above the
view are dimmed; after inputs change, the last selected area stays dimmed and marked `out of date`).
The 3D viewer toolbar provides `Controls`, a `View` menu (angled and axis camera directions, plus
`Auto-align` in `Projected area` mode), `Fit`, a `Display` menu (transparency, mesh and feature
edges, base face, newly exposed surface, projection arrow, centroid, grid, and `Overlay` /
`Detailed overlay` options, with `Overlay` off by default), and `Save View…`. In both `Projected area`
and `Sections` modes, the result chart and table appear side by side in a horizontal splitter when
the results area is at least 1000 pixels wide (hiding the `Table` / `Chart` switch); below that
width, the switch above the results picks one.

## CSV Columns

- `file`
- `step_components`
- `step_component_names`
- `step_component_mode`
- `input_unit`
- `output_unit`
- `axis_map`
- `attitude`
- `alpha_deg`
- `beta_deg`
- `roll_deg`
- `pitch_deg`
- `direction_x`
- `direction_y`
- `direction_z`
- `projected_area`
- `centroid_u`
- `centroid_v`
- `centroid_x`
- `centroid_y`
- `centroid_z`
- `volume`
- `surface_area`
- `newly_exposed_surface_area`
- `base_area`
- `is_watertight`
- `x_min`
- `x_max`
- `y_min`
- `y_max`
- `z_min`
- `z_max`
- `mesh_deflection`
- `angular_deflection`
- `base_tolerance`
- `method`
- `load_elapsed_sec`
- `elapsed_sec`
- `cadmetrics_version`
- `cadmetrics_hash`
- `warnings`

## Performance Notes

- Large curved STEP files can be slow because cadmetrics currently tessellates STEP geometry
  when projected area, mesh metrics, or GUI display are needed.
- `measure` and CLI `inspect` avoid STEP tessellation in default B-Rep mode.
- The GUI reuses the loaded display model for calculation so `Run` does not reload the same
  model immediately after `Open…` or `Update 3D View`.

## Accuracy Target

- Target validation tolerance: 0.1% against Fusion 360 for representative closed solids, with
  `--mesh-deflection auto-precise` for projected area
- Projected area, the GUI display, `--step-metrics mesh` volume and surface area, and the
  base-area fallback depend on mesh/tessellation quality; default B-Rep volume and surface area
  do not
- `--mesh-deflection` defaults to `auto`, which uses the STEP bounding-box diagonal times
  `1e-3` in the selected output length unit and, with the default `--angular-deflection auto`,
  a `0.3` rad angular deflection
- `--mesh-deflection auto-precise` uses the diagonal times `1e-4` and `0.1` rad (the `auto`
  of earlier versions); `auto-fast` is accepted as another name for `auto`
- Changing the default changes mesh-based results slightly; the largest projected-area
  difference the user observed on production models was 0.12%
- `--mesh-deflection` accepts an explicit positive number so STEP projected-area accuracy can
  be adjusted or fixed for reproducibility
