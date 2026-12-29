Using Python
============

The Python API lets you run cadmetrics from your own scripts and notebooks. It gives the same
results as the GUI and the CLI.

.. code-block:: python

   from cadmetrics import inspect_model, measure, project, sections, sweep

.. list-table::
   :header-rows: 1

   * - function
     - what it does
     - returns
   * - ``measure(path, ...)``
     - volume, surface area, base area, and bounds
     - one ``MeasurementRow``
   * - ``project(path, ...)``
     - projected area for one direction
     - one ``MeasurementRow``
   * - ``sweep(path, ...)``
     - projected area for a range of angles
     - a list of ``MeasurementRow``
   * - ``sections(path, ...)``
     - cross-sectional area distribution along the flow
     - a ``CrossSectionResult``
   * - ``inspect_model(path, ...)``
     - load the model and report its details
     - a ``ModelData``

``path`` is one path, or a list of paths that are treated as one model (see
:ref:`Several files as one model <concepts-several-files-as-one-model>`).

Measure a model
---------------

.. code-block:: python

   row = measure("model.step", output_unit="mm")

   print(row.volume)
   print(row.surface_area)
   print(row.base_area)
   print(row.warnings)

A ``MeasurementRow`` has one attribute for each :doc:`result column <results>`, for example
``row.projected_area`` or ``row.alpha_deg``. Values that do not apply are ``None``.

Projected area for one direction
--------------------------------

Choose the attitude mode with ``attitude``. Angle arguments end in ``_deg`` because they are in
degrees.

.. code-block:: python

   row = project("model.step", attitude="alpha-beta", alpha_deg=10, beta_deg=5)
   row = project("model.step", attitude="roll-pitch", roll_deg=30, pitch_deg=10)
   row = project("model.step", attitude="vector", direction="1,0,0")

   print(row.projected_area)

Arguments from another mode cannot be mixed in. For example, ``beta_deg`` is rejected with
``attitude="roll-pitch"``, and ``direction`` is required with ``attitude="vector"``. See
:doc:`Attitude Angles <attitude>`.

Sweep a range of angles
-----------------------

Each angle accepts a number or a ``"start:end:step"`` range string. Every combination is
calculated:

.. code-block:: python

   rows = sweep(
       "model.step",
       attitude="alpha-beta",
       alpha_deg="-10:20:1",
       beta_deg="-5:5:1",
   )

   for row in rows:
       print(row.alpha_deg, row.beta_deg, row.projected_area)

The range rules are the same as in the CLI: ``end`` is included when the steps land on it, and one
sweep can have at most 10,000 combinations. With ``attitude="vector"``, ``sweep`` returns one row.

To follow progress, pass ``progress_callback``. It is called with the number of finished rows, the
total, and the newest row:

.. code-block:: python

   def progress(done, total, row):
       print(f"{done}/{total}: {row.projected_area}")


   rows = sweep(
       "model.step",
       attitude="roll-pitch",
       roll_deg="0:90:15",
       pitch_deg=10,
       progress_callback=progress,
   )

Save results as CSV
-------------------

``MeasurementRow.to_csv_row()`` returns a dictionary with the same columns the CLI and GUI write:

.. code-block:: python

   import csv

   records = [row.to_csv_row() for row in rows]
   with open("sweep.csv", "w", newline="", encoding="utf-8") as file:
       writer = csv.DictWriter(file, fieldnames=list(records[0]))
       writer.writeheader()
       writer.writerows(records)

.. _api-cross-sections:

Cross sections
--------------

``sections`` cuts the model with planes along the flow and returns a ``CrossSectionResult``.
``alpha_deg`` and ``beta_deg`` set the flow direction (default 0, along +X). See
:ref:`Settings <sections-settings>` for the range and default of each argument, and
:doc:`Cross Sections and the Area Rule <sections>` for the background.

.. code-block:: python

   result = sections(
       "model.step", section_count=101, mach=1.6, theta_count=16, symmetric=True, alpha_deg=3.0
   )

   print(result.wave_drag_area)  # D/q averaged over the roll angles
   print(result.sears_haack_drag_area)  # D/q of the matching Sears-Haack bodies
   for series in result.series:  # one per roll angle; a single one at Mach 1
       print(series.theta_deg, series.weight, series.max_area, series.max_area_x)
       print(series.x, series.area)  # NumPy arrays of the cutting planes

Each ``SectionSeries`` has the attributes below (lengths and slopes are in the output unit, areas
and D/q are in its square, and ``volume`` is in its cube; see
:ref:`Reading the results <sections-reading-the-results>` and
:ref:`Result columns <sections-result-columns>` for details):

.. list-table::
   :header-rows: 1
   :widths: 32 68

   * - attribute
     - meaning
   * - ``theta_deg``
     - Roll angle of the Mach planes in degrees; ``None`` at Mach 1.
   * - ``weight``
     - Weight of this roll angle in the mean wave drag (weights sum to 1).
   * - ``x``
     - Cutting-plane positions along the flow axis through the origin (NumPy array).
   * - ``area``
     - Section area at each ``x``, projected onto the plane normal to the flow (NumPy array).
   * - ``length``
     - Axial span ``x[-1] - x[0]``.
   * - ``volume``
     - Area integrated along ``x`` (∫S dx); equals the model volume for a closed model.
   * - ``max_area``
     - Largest section area.
   * - ``max_area_x``
     - Position ``x`` where ``max_area`` occurs.
   * - ``area_slope``
     - Finite-difference dArea/dX at each ``x`` (NumPy array).
   * - ``fitted_area_slope``
     - dArea/dX of the fitted sine series at each ``x`` (NumPy array).
   * - ``wave_drag_area``
     - Wave drag D/q of this roll angle, or ``None`` if it cannot be fitted.
   * - ``wave_drag_spectrum``
     - D/q of each sine term from n = 1 (NumPy array, sums to ``wave_drag_area``), or ``None``.
   * - ``sears_haack_area``
     - Area of the matching Sears-Haack body at each ``x`` (NumPy array).
   * - ``sears_haack_area_slope``
     - dArea/dX of the matching Sears-Haack body at each ``x`` (NumPy array).
   * - ``sears_haack_drag_area``
     - D/q of the matching Sears-Haack body, or ``None`` if ``length`` or ``volume`` is not positive.
   * - ``open_flags``
     - Boolean NumPy array, ``True`` where a plane crosses a hole in the mesh (``open_sections`` gives the count).
   * - ``elapsed_sec``
     - Seconds spent calculating this roll angle.

``result.wave_drag_spectrum`` averages ``wave_drag_spectrum`` over the roll angles (or ``None`` if
any roll angle cannot be fitted). ``result.rows()`` returns one ``SectionRow`` per cutting plane,
and ``SectionRow.to_csv_row()`` gives the same columns as the CLI and GUI. To follow progress, pass
``progress_callback(done, total)`` with two arguments: the number of finished sections and the
total (unlike ``sweep``, which passes three arguments).

Check a model and its components
--------------------------------

``inspect_model`` loads the model and returns its details without calculating projected area:

.. code-block:: python

   model = inspect_model(["fuselage.step", "wing.step"])

   print(model.input_unit, model.output_unit)
   print(model.x_min, model.x_max)
   print(model.is_watertight)
   print(model.component_names)
   print(model.warnings)

By default it also creates the triangle mesh of a STEP model. If you only need the details above,
pass ``require_mesh=False`` to skip the mesh, which is faster for large models.

Use the order of ``component_names`` to choose STEP components. Numbers start at 1:

.. code-block:: python

   files = ["fuselage.step", "wing.step"]

   row = project(files, attitude="alpha-beta", alpha_deg=10, step_components=(1, 3))

   cut = measure(files, step_components=(1, 3), step_component_mode="subtract")
   print(cut.surface_area)                # surfaces of the remaining body
   print(cut.newly_exposed_surface_area)  # surfaces created by the cut

``step_component_mode="filter"`` (the default) leaves the other components out;
``"subtract"`` cuts them away. See :ref:`STEP components <concepts-step-components>`.

Options
-------

All five functions (``measure``, ``project``, ``sweep``, ``sections``, and ``inspect_model``) accept these
keyword arguments:

.. list-table::
   :header-rows: 1

   * - argument
     - default
     - meaning
   * - ``input_unit``
     - ``"auto"``
     - Length unit of the model file. ``"auto"`` reads it from STEP files and uses ``"m"`` for STL.
   * - ``output_unit``
     - ``"m"``
     - Unit for all results: ``"m"``, ``"mm"``, ``"cm"``, ``"in"``, or ``"ft"``.
   * - ``axis_map``
     - ``"x,y,z"``
     - Which of your model's axes become cadmetrics X, Y, Z, for example ``"x,-z,y"``.
   * - ``step_components``
     - all
     - Tuple of 1-based STEP components to include.
   * - ``step_component_mode``
     - ``"filter"``
     - ``"filter"`` or ``"subtract"``.
   * - ``step_metric_source``
     - ``"brep"``
     - Source of STEP volume and surface area: ``"brep"`` (exact CAD geometry) or ``"mesh"`` (generated triangle mesh).
   * - ``mesh_deflection``
     - ``"auto"``
     - STEP mesh fineness (allowed gap between the true surface and the triangle mesh): ``"auto"``, ``"auto-precise"``, or a number in the output unit.
   * - ``angular_deflection``
     - ``"auto"``
     - Largest angle allowed between neighboring mesh triangles in radians, or ``"auto"``.
   * - ``base_tolerance``
     - ``1e-6``
     - How close to the rear end a face must be to count as base area, as a fraction of the model size.

These match the CLI options of the same name (see :ref:`Using the CLI <cli-options>`) and the GUI's
``Model settings`` and ``Components`` tabs. For the mesh options, see :doc:`Accuracy and Mesh Settings <accuracy>`.

Version and sample models
-------------------------

- ``cadmetrics.__version__`` and ``cadmetrics.cadmetrics_version()`` return the installed version
  string.
- ``cadmetrics.cadmetrics_hash()`` returns the source revision hash (with ``-dirty`` if there were
  local changes).
- ``cadmetrics.samples.samples_dir()`` returns the ``Path`` to the folder containing the bundled
  :doc:`sample models <samples>`.
