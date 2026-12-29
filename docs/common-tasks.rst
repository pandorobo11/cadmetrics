Common Tasks
============

Short recipes for everyday jobs in cadmetrics. Each recipe links to the full guide when you need
more detail.

The Python examples assume that you ran ``from cadmetrics import measure, project, sweep`` first.

My STL was exported in millimeters
----------------------------------

STL files do not store a length unit, so cadmetrics assumes meters by default. Tell cadmetrics
that the file is in millimeters, and choose whatever output unit you want for the results.

- **GUI**: On the ``Model settings`` tab, set ``Input unit`` to ``mm``, then click ``Update 3D View`` (or ``Run``).

- **CLI**:

  .. code-block:: bash

     cadmetrics measure model.stl --unit mm --output-unit m

- **Python**:

  .. code-block:: python

     row = measure("model.stl", input_unit="mm", output_unit="m")

See :ref:`Units <concepts-units>`.

My model's axes are different
-----------------------------

cadmetrics expects **X aft, Y right, Z up**. If your CAD model uses other axes, remap them instead
of rotating and re-exporting the file.

Common maps:

- **Y up, X aft** (right-handed, so +Z is left): ``x,-z,y``
- **Nose toward +X, Z up** (model faces the opposite way): ``-x,-y,z``

Steps:

- **GUI**: On the ``Model settings`` tab, set ``Axis map`` and click ``Update 3D View``.

- **CLI**:

  .. code-block:: bash

     cadmetrics project model.step --axis-map x,-z,y --alpha 10

- **Python**:

  .. code-block:: python

     row = project("model.step", axis_map="x,-z,y", alpha_deg=10)

See :ref:`Coordinate system <concepts-coordinate-system>`.

Get final, precise numbers
--------------------------

The default STEP mesh setting (``auto``, GUI ``Fast``) is tuned for exploring many directions quickly.
For final projected-area numbers or CAD comparisons, switch to the finer setting (``auto-precise``,
GUI ``Precise``).

- **GUI**: On the ``Model settings`` tab, set ``Mesh quality`` to ``Precise`` and click ``Run``.

- **CLI**:

  .. code-block:: bash

     cadmetrics sweep model.step --mesh-deflection auto-precise --alpha 0:90:5 --beta 0 --out precise.csv

- **Python**:

  .. code-block:: python

     rows = sweep("model.step", alpha_deg="0:90:5", beta_deg=0, mesh_deflection="auto-precise")

See :doc:`Accuracy and Mesh Settings <accuracy>`.

Compare two versions of a design fairly
---------------------------------------

Keep the mesh settings, units, axis map, and attitude grid identical between runs so differences
come from the geometry and not from the mesh. For STEP models, ``auto`` and ``auto-precise`` scale
with the model's bounding box; if the overall size changed noticeably between versions, pass a
fixed numeric mesh deflection and angular deflection instead.

- **GUI**: On the ``Model settings`` tab, use the same ``Output unit``, ``Axis map``, and
  ``Mesh quality`` (or open ``Mesh and base tolerances`` and uncheck ``Auto`` on ``Mesh deflection``
  and ``Angular deflection`` to fix both numbers).

- **CLI**:

  .. code-block:: bash

     cadmetrics sweep rev_a.step --mesh-deflection 0.001 --angular-deflection 0.1 --alpha 0:30:5 --out rev_a.csv
     cadmetrics sweep rev_b.step --mesh-deflection 0.001 --angular-deflection 0.1 --alpha 0:30:5 --out rev_b.csv

- **Python**:

  .. code-block:: python

     opts = dict(alpha_deg="0:30:5", mesh_deflection=0.001, angular_deflection=0.1)
     rows_a = sweep("rev_a.step", **opts)
     rows_b = sweep("rev_b.step", **opts)

See :ref:`Mesh settings <accuracy-mesh-settings>`.

.. _common-tasks-step-components:

Measure only some STEP parts, or cut a part away
------------------------------------------------

When a STEP file contains several solid bodies, you can keep only selected components (``filter``
mode) or cut the unselected components out of the selected ones (``subtract`` mode).

- **GUI**: Open the ``Components`` tab, check the parts you want to keep, choose ``Exclude`` or
  ``Subtract`` under ``Unchecked components``, and click ``Update 3D View``.

- **CLI**: First list the 1-based component numbers, then run with ``--step-component``:

  .. code-block:: bash

     cadmetrics inspect assembly.step
     cadmetrics measure assembly.step --step-component 1 --step-component 3
     cadmetrics measure assembly.step --step-component 1 --step-component 3 --component-mode subtract

- **Python**:

  .. code-block:: python

     from cadmetrics import inspect_model, measure

     print(inspect_model("assembly.step").component_names)
     kept = measure("assembly.step", step_components=(1, 3))
     cut = measure("assembly.step", step_components=(1, 3), step_component_mode="subtract")

See :ref:`STEP components <concepts-step-components>`.

Combine several files into one model
------------------------------------

Pass multiple files of the same format (all STEP or all STL) to measure them together as one
combined model. STEP files are merged into one solid so overlaps are counted once; STL files are
combined without merging.

- **GUI**: In ``File`` > ``Open…``, select all the files together, or drag them onto the window at
  once.

- **CLI**:

  .. code-block:: bash

     cadmetrics project fuselage.step wing.step tail.step --alpha 10

- **Python**:

  .. code-block:: python

     row = project(["fuselage.step", "wing.step", "tail.step"], alpha_deg=10)

See :ref:`Several files as one model <concepts-several-files-as-one-model>`.

Measure many models in one go
-----------------------------

cadmetrics measures one combined model per call. To measure a folder of separate models, loop
over them in your shell or in Python.

- **CLI** (one CSV per model):

  .. code-block:: bash

     for f in models/*.step; do
       cadmetrics measure "$f" --out "${f%.step}.csv"
     done

- **Python** (all models in one CSV):

  .. code-block:: python

     import csv
     from pathlib import Path
     from cadmetrics import measure

     records = [measure(path).to_csv_row() for path in sorted(Path("models").glob("*.step"))]
     with open("all_models.csv", "w", newline="", encoding="utf-8") as file:
         writer = csv.DictWriter(file, fieldnames=list(records[0]))
         writer.writeheader()
         writer.writerows(records)

Find the angle with the largest or smallest projected area
----------------------------------------------------------

Run a sweep over the angles of interest, then inspect the summary or sort the rows by
``projected_area``.

- **GUI**: Run the sweep, then click the ``Projected area`` column header in the table to sort from
  smallest to largest (click again to reverse).

- **CLI**: ``cadmetrics sweep`` prints a summary table with ``min``, ``max``, and ``avg`` projected area
  and the angles where ``min`` and ``max`` occur:

  .. code-block:: bash

     cadmetrics sweep model.step --alpha 0:90:5 --beta -10:10:5 --out sweep.csv

- **Python**:

  .. code-block:: python

     rows = sweep("model.step", attitude="alpha-beta", alpha_deg="0:90:5", beta_deg="-10:10:5")
     smallest = min(rows, key=lambda r: r.projected_area)
     largest = max(rows, key=lambda r: r.projected_area)
     print("min:", smallest.alpha_deg, smallest.beta_deg, smallest.projected_area)
     print("max:", largest.alpha_deg, largest.beta_deg, largest.projected_area)

Get a drag coefficient from wave drag D/q
-----------------------------------------

Cross-section results report zero-lift wave drag as ``D/q`` (drag divided by dynamic pressure),
which has units of area (the square of the output unit). Divide it by your reference area
``S_ref`` (in the same area unit) to get a wave-drag coefficient ``CD_wave = (D/q) / S_ref``.

- **CLI / GUI**: Take ``mean_wave_drag_area`` from the CSV (or the ``D/q`` value in the summary)
  and divide it by your reference area.

- **Python**:

  .. code-block:: python

     from cadmetrics import sections

     result = sections("model.step", mach=1.6, theta_count=16, symmetric=True)
     s_ref = 12.5  # reference area in m²
     cd_wave = result.wave_drag_area / s_ref
     print(f"CD_wave = {cd_wave:.5f}")

See :doc:`Cross Sections and the Area Rule <sections>` for what ``D/q`` includes and when it applies.

Trace a saved CSV back to its settings and version
--------------------------------------------------

Every CSV row records the inputs, calculation settings, and software version that produced it.
Check these columns when auditing or reproducing an older result:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - kind
     - CSV columns
   * - Inputs
     - ``file``, ``step_components``, ``step_component_names``, ``step_component_mode``, ``input_unit``, ``output_unit``, ``axis_map``
   * - Calculation settings
     - ``mesh_deflection``, ``angular_deflection``, ``base_tolerance`` (not in section results), ``method``
   * - Software version
     - ``cadmetrics_version``, ``cadmetrics_hash`` (``-dirty`` means the source tree had uncommitted local edits)
   * - Diagnostics
     - ``warnings``

See :doc:`Result Columns <results>` for the full list of columns.
