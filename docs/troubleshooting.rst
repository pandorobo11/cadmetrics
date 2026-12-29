Troubleshooting
===============

Warnings appear in the ``warnings`` column, in the GUI's ``Details`` window (whose button reads
``1 warning`` or ``2 warnings`` when any exist), and in the output of ``cadmetrics inspect``. A
warning does not stop the calculation; it tells you that a value may be missing or less reliable.
Errors stop the calculation until the input is fixed.

Quick checks
------------

.. _troubleshooting-scale:

Values are off by large scale factors
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The input unit may be wrong. STL files do not store a unit, so cadmetrics assumes meters. If the
STL was exported in millimeters, set the input unit to ``mm`` (GUI ``Input unit``, CLI ``--unit mm``).
Reading millimeter coordinates as meters makes lengths 1,000 times too large, areas 1,000,000
times too large, and volumes 1,000,000,000 times too large. Also check the output unit; its square
is used for areas and its cube for volumes.

Projected area is for the wrong side of the model
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The model's axes probably differ from cadmetrics' X aft, Y right, Z up. Use the axis map to fix
this without changing the file. See :ref:`Coordinate system <concepts-coordinate-system>`.

Calculations are slow
~~~~~~~~~~~~~~~~~~~~~

- Keep the default mesh setting (``auto``, GUI ``Fast``) while exploring, and switch to ``auto-precise``
  (GUI ``Precise``) only for final numbers.
- Reduce the number of directions: use larger angle steps first, then refine around interesting
  angles.
- Exclude STEP components that do not matter for the result.
- ``measure`` and ``inspect`` are faster than ``project`` and ``sweep`` for STEP files, because they do
  not need a triangle mesh.

In the GUI, ``Cancel`` (``⌘.`` / ``Ctrl+.``) stops a sweep after the current direction and keeps the
finished rows.

Warnings
--------

.. _troubleshooting-volume-surface-area-and-mesh:

Volume, surface area, and mesh
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Volume needs a closed (watertight, meaning no holes or gaps) shape. Surface area and projected
area are still calculated when volume is unavailable.

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``Mesh is not watertight; volume is unavailable.``
     - The STL mesh has holes or gaps.
     - Repair the mesh in your CAD or mesh tool and export it again.
   * - ``Mesh face winding is inconsistent; volume is unavailable.``
     - Some STL triangles face the wrong way.
     - Recalculate or unify face normals in your mesh tool and export again.
   * - ``Mesh contains closed shells with opposing face orientations; signed shell volumes may cancel, so volume is unavailable.``
     - The STL mesh has several closed parts, and some of them are inside out.
     - Make the face normals of every part point outward in your mesh tool and export again.
   * - ``Mesh has a closed shell with an invalid or near-zero signed volume; volume is unavailable.``
     - A closed part of the STL mesh encloses almost no volume, for example because it is flat.
     - Remove or repair that part in your mesh tool and export again.
   * - ``STEP shape is open, invalid, or contains non-solid faces; volume was left unset.``
     - The STEP file contains open surfaces or invalid solids.
     - Stitch or repair the surfaces into a closed solid in your CAD tool.
   * - ``STEP shape has zero volume; it may be open or surface-only geometry.``
     - The STEP shape encloses no volume.
     - Export closed solid bodies rather than surface-only geometry.
   * - ``Could not calculate exact STEP volume.`` / ``Could not calculate mesh STEP volume.``
     - Volume could not be computed from the STEP geometry or triangle mesh.
     - Check earlier warnings and repair open or invalid solids in your CAD tool.
   * - ``Could not calculate exact STEP surface area.`` / ``Could not calculate mesh STEP surface area.``
     - Surface area could not be computed (for example, after cut-face classification failed).
     - Check earlier warnings and repair the model or adjust component selection.
   * - ``Could not verify STEP face area accuracy. …``
     - The area of at least one curved face is an estimate that cadmetrics could not confirm.
     - Check the affected areas in your CAD tool. For surface area, compare with ``--step-metrics mesh --mesh-deflection auto-precise``. Base area still uses the CAD faces.
   * - ``STEP volume and surface area were calculated from the tessellated mesh.``
     - Volume and surface area came from the triangle mesh instead of exact CAD geometry.
     - Expected when using ``--step-metrics mesh`` (GUI ``STEP metrics`` > ``Mesh``).
   * - ``STEP tessellated mesh is not watertight; mesh volume may be unreliable.``
     - The triangle mesh generated from the STEP file has gaps when using ``--step-metrics mesh``.
     - Use the default ``brep`` metrics, or try a finer mesh deflection.

Base area
~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``Could not find an Xmax base face; base_area set to 0.``
     - The model has no flat face at its rear end (largest X). Normal for rounded rear ends.
     - Check that the rear points to +X with the axis map; for a slightly uneven mesh, increase ``Base tolerance``.
   * - ``No retained Xmax base face after excluding newly exposed surfaces; base_area set to 0.``
     - In subtract mode, the cut created the entire rear face, and cut faces are never counted as base area.
     - Expected when the cut removes the original rear face; check your component selection if unexpected.
   * - ``Could not calculate exact STEP base area; used tessellated mesh fallback.``
     - Base area came from the generated triangle mesh instead of the exact CAD faces.
     - Check the result; use a finer mesh setting if higher precision is needed.
   * - ``Could not classify newly exposed STEP faces; base_area was left unset.``
     - In subtract mode, cadmetrics could not tell original rear faces from cut faces.
     - Repair or simplify the overlapping STEP solids in your CAD tool.

STEP units
~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``Could not detect STEP length unit …; assuming m.``
     - The STEP file does not declare a length unit.
     - Set the input unit explicitly (GUI ``Input unit``, CLI ``--unit``).
   * - ``STEP length unit '…' in … is not available as an input unit; OpenCascade converted it to mm.``
     - The file uses a unit cadmetrics does not list; OpenCascade (the CAD engine cadmetrics uses to read STEP files) converted the geometry to millimeters automatically.
     - Nothing to do; the values are converted accurately.

Overlapping parts and STEP components
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``Could not boolean-union …; volume and surface area may double-count overlaps.``
     - cadmetrics could not merge overlapping STEP solids into one solid (boolean union). Projected area is not affected.
     - Fix overlapping or touching parts in your CAD tool, or exclude parts you do not need.
   * - ``STL assembly meshes were concatenated without boolean union; overlapping volume and surface area may double-count.``
     - Always shown when you open several STL files as one model, whether they overlap or not.
     - Nothing to do if the parts do not overlap. If they do, merge them in your CAD tool before exporting.
   * - ``Non-solid STEP inputs were excluded by solid component selection.``
     - The STEP file had extra surfaces or shells alongside solids, and they were left out when you selected specific solid components.
     - Select all components if you need those surfaces, or convert them to solids in your CAD tool.
   * - ``Could not classify STEP cut faces; surface_area was left unset.``
     - In subtract mode, cadmetrics could not separate original faces from faces created by the cut.
     - Simplify or repair the overlapping STEP solids in your CAD tool.
   * - ``STEP component subtraction produced an empty shape.``
     - The unchecked components completely covered the checked ones.
     - Review which components are checked and unchecked.

STL files are never merged, so overlapping STL parts always count the overlap twice in volume and
surface area. See :ref:`Several files as one model <concepts-several-files-as-one-model>`.

Cross sections
~~~~~~~~~~~~~~

See :doc:`Cross Sections and the Area Rule <sections>` for background on these warnings.

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``The flow is more than 15° off the X axis; the area rule and the wave drag D/q assume flow nearly along the body, so treat them as a rough reference.``
     - ``Alpha`` or ``Beta`` is above 15° or below −15°.
     - Use small cruise angles for area-rule comparisons, or use the axis map if the model itself is rotated.
   * - ``The body starts with a blunt face; the wave drag D/q assumes a slender body with a pointed nose and is not meaningful here.``
     - The nose has a flat front face rather than a point.
     - Use the section area curve directly; do not rely on the D/q number for blunt-nosed shapes.
   * - ``… section(s) cross holes in the mesh; their areas include only closed outlines and may be too small.``
     - One or more cutting planes hit a hole in the mesh (``open_section`` is ``True`` on those rows).
     - Repair holes in the mesh in your CAD or mesh tool and re-export.
   * - ``The mesh is open or some faces point the wrong way. Areas where parts overlap may be left out of the sections.``
     - cadmetrics cannot tell whether a region is a hole or an overlap. The second sentence can also appear with the warning about holes in the mesh.
     - Close any gaps and make the faces of each part point outward in your CAD or mesh tool.
   * - ``Closed shells in the mesh face opposite ways and cross or touch each other, so they cannot be told apart from cavities; sections are filled by even-odd parity and areas where parts overlap are left out.``
     - An inside-out part crosses another part, so overlapping areas are not counted.
     - Make all mesh faces point outward in your CAD or mesh tool.
   * - ``Parts of the mesh touch or overlap along shared edges; if one of them faces inward (inside out), its sections may be partly or entirely left out.``
     - Separate parts share edges in the mesh.
     - Safe to ignore if every part faces outward; otherwise fix inward-facing parts and re-export.
   * - ``… section outline(s) could not be built; their areas were summed without removing overlaps.``
     - A cutting plane's outline could not be resolved cleanly, so overlapping parts may be counted twice on those planes.
     - Try slightly changing the number of sections or repairing intersecting triangles in the mesh.

Errors that stop the calculation
--------------------------------

In the GUI, ``Run`` is disabled while an input is invalid. An invalid angle range is marked on the
``Attitude`` tab with the reason below it and ``Fix the marked value.`` below ``Run``; other
problems (or a marked value on another tab) show the full reason below ``Run``.

Missing optional dependencies
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``STEP support requires the optional dependency: cadmetrics[step].``
     - The STEP reader is not installed.
     - Install cadmetrics again with ``[step]``; see :ref:`Install <getting-started-install>`. In a
       source checkout, run ``uv sync --extra step``.
   * - ``PySide6 GUI dependencies are not installed. Run: uv sync --extra gui``
     - The GUI libraries are not installed.
     - Install cadmetrics again with ``[gui]``; see :ref:`Install <getting-started-install>`. In a
       source checkout, run ``uv sync --extra gui``.

Files and formats
~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``File does not exist: …``
     - The path could not be found on disk.
     - Check the file path and spelling.
   * - ``Could not read STEP file: …``
     - The STEP file could not be opened or parsed.
     - Check that the file is a valid ``.step`` / ``.stp`` export and is not corrupted.
   * - ``STEP file did not contain transferable roots: …``
     - The STEP file had no geometry that could be loaded.
     - Re-export the model from your CAD tool with solid or surface geometry included.
   * - ``Could not load STL mesh from …``
     - The STL file could not be read or contained no mesh.
     - Check that the file is a valid binary or ASCII STL with triangles.
   * - ``Cannot assemble mixed STEP and STL inputs.``
     - Both STEP and STL files were given together.
     - Open only STEP files or only STL files at once.
   * - ``Cannot assemble STEP files with different detected units: …``
     - The STEP files declare different length units.
     - Re-export the files in a common unit so physical sizes stay accurate. Use an explicit ``--unit`` only if all files already share the same numeric unit and the stored declarations are wrong.
   * - ``Unsupported file type …``
     - The file extension is not supported.
     - Use ``.stl``, ``.step``, or ``.stp`` files.
   * - ``CSV output path must not overwrite an input CAD file: …``
     - The ``--out`` path points to one of the input CAD files.
     - Choose a different ``.csv`` filename for ``--out``.

Units, axes, and directions
~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``Unsupported unit '…'``
     - The unit name is not recognized.
     - Use ``m``, ``mm``, ``cm``, ``in``, or ``ft`` (or ``auto`` for input unit).
   * - ``axis_map must contain three comma-separated axes, e.g. x,y,z``
     - The axis map does not list three axes.
     - Provide three comma-separated axes such as ``x,y,z`` or ``x,-z,y``.
   * - ``axis_map must use each source axis exactly once``
     - An axis (``x``, ``y``, or ``z``) was repeated or omitted.
     - Use each of ``x``, ``y``, and ``z`` once (with optional ``-`` signs).
   * - ``Invalid axis '…'``
     - One of the axis names is not valid.
     - Use ``x``, ``-x``, ``y``, ``-y``, ``z``, or ``-z``.
   * - ``Vector must have exactly three comma-separated values, e.g. 1,0,0``
     - The direction vector does not have three numbers.
     - Give three numbers separated by commas, such as ``1,0,0``.
   * - ``Invalid vector '…'``
     - One of the vector components is not a valid number.
     - Enter plain numbers for X, Y, and Z.
   * - ``Vector magnitude must be greater than zero``
     - The direction vector is ``(0, 0, 0)``.
     - Set at least one component to a nonzero value.

STEP components
~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``Select at least one STEP component.``
     - No STEP components are selected.
     - Check at least one component (GUI) or pass at least one ``--step-component``.
   * - ``STEP component index out of range: …``
     - A component number is smaller than 1 or larger than the component count.
     - Run ``cadmetrics inspect`` to check the valid 1-based component numbers.
   * - ``STEP component selection is only available for solid components.``
     - The STEP file has no solid components to select.
     - Remove ``--step-component`` or export solid bodies from your CAD tool.
   * - ``step_component_mode='subtract' is only available for STEP input.``
     - Subtract mode was requested for an STL file.
     - Use a STEP file, or switch component mode back to ``filter``.
   * - ``Could not boolean-union enabled/disabled STEP components before subtraction: …`` / ``Could not subtract disabled STEP components: …``
     - Merging or cutting the selected STEP solids failed.
     - Repair overlapping or tangent faces in your CAD tool, or use ``filter`` mode instead.

Sweeps and cross sections
~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - What you see
     - What it means
     - What to do
   * - ``Sweep would generate … combinations; the maximum is 10,000.``
     - The angle grid has too many directions.
     - Use larger steps, a narrower range, or split the sweep into several runs.
   * - ``Sweep range must be start:end:step``
     - A range string does not have three colon-separated values.
     - Write a single number (e.g. ``0``) or ``start:end:step`` (e.g. ``0:90:5``).
   * - ``Sweep step must be positive when end is greater than start`` (or ``negative when end is less than start``, or ``must not be zero``)
     - The step sign does not match the range direction.
     - Use a positive step when counting up, or a negative step when counting down.
   * - ``Mach number must be between 1 and 10, got …``
     - Mach is below 1 or above 10.
     - Set Mach between ``1`` and ``10``.
   * - ``sections must be between 5 and 2001, got …``
     - The number of cutting planes is out of range.
     - Set ``Sections`` (``--sections``) between ``5`` and ``2001``.
   * - ``theta count must be between 1 and 72, got …``
     - The number of roll angles is out of range.
     - Set ``Roll angles`` (``--thetas``) between ``1`` and ``72``.
   * - ``theta count must be even when the model is treated as symmetric.``
     - Symmetric mode was enabled with an odd roll-angle count.
     - Use an even number of roll angles (such as ``16``), or turn off symmetry.
   * - ``beta must be 0 when the model is treated as symmetric: sideslip makes the flow asymmetric.``
     - Symmetric mode was enabled with nonzero ``Beta``.
     - Set ``Beta`` to ``0``, or turn off symmetry.
