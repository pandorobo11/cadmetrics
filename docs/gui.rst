Using the GUI
=============

The cadmetrics GUI is a desktop app for opening STL or STEP models, checking them in 3D, calculating
projected area and cross sections, and saving the results as CSV.

Start the GUI
-------------

Install cadmetrics with the GUI, and STEP support if you need it, as described in
:ref:`Getting Started <getting-started-install>`. Then start it:

.. code-block:: bash

   cadmetrics-gui

Window layout
-------------

.. image:: assets/gui-layout.png
   :alt: cadmetrics window with numbers 1 to 5 on its parts

1. **Left panel**: settings, from top to bottom:

   - ``Projected area`` / ``Sections``: which calculation to run
   - ``Setup``: file and units
   - ``Attitude``: the directions to calculate (``Sections`` with the ``Sections`` calculation)
   - ``Components``: which STEP solids to include
   - ``Shape Display``: what the 3D view shows
   - ``Advanced``: axis map and mesh settings
   - ``Model Details``: a summary of the loaded model

2. **Bottom of the left panel**: the loaded model's name, ``Run Sweep`` or ``Run Sections``, and
   ``Cancel`` during a calculation
3. **3D view** (right): the model, with ``Controls``, view preset, ``Fit``, ``Auto-align``, and
   ``Save View…`` buttons above it
4. **Results** (below the 3D view): the result table or chart
5. **Status bar** (bottom): progress and messages

``Components``, ``Shape Display``, ``Advanced``, and ``Model Details`` are collapsed until you need them.
Click a section title to open or close it. To give the 3D view and results the full window width,
click ``Controls`` above the view or choose ``View`` > ``Hide Controls`` (⌘B / Ctrl+B).

Window size and position, panel split sizes, whether the left control panel is shown or hidden,
preferred ``Output unit``, last opened folder, and recent files are remembered between launches.
``Input unit`` always resets to ``auto`` on launch so a previous STL override does not silently
rescale a later STEP file.

Basic workflow
--------------

1. Open one or more STL files, or one or more STEP files.
2. Check ``Input unit`` and ``Output unit``.
3. Choose the attitude mode and enter the angles.
4. Click ``Run Sweep`` (⌘R / Ctrl+R).
5. Click a row in the results to see that direction in the 3D view.
6. Click ``Save CSV…`` (⌘S / Ctrl+S) to save the results.

Open a model
------------

Any of these opens a model:

- click ``Browse``
- choose ``File`` > ``Open…`` (⌘O / Ctrl+O)
- choose ``File`` > ``Open Recent`` to reopen a recently loaded model
- drag files onto the window
- type a path in the ``File`` field and press Enter

To try cadmetrics on a sample model, choose ``File`` > ``Open Sample…``. The file dialog opens in the
folder of :doc:`sample models <samples>`.

If you edit and overwrite the CAD file on disk, running a calculation or choosing ``File`` > ``Reload``
(⇧⌘R / Ctrl+Shift+R) automatically reads the updated file from disk.

The model appears in the 3D view as soon as it loads. To open several files as one model, select
them together. They must all be STL or all be STEP (see
:ref:`Several files as one model <concepts-several-files-as-one-model>`).

After a file opens, the ``File`` field shows only its name. Hover over it to see the full path.

Set the units
-------------

- ``Input unit``: the length unit of the model file. ``auto`` reads the unit from STEP files and
  assumes meters for STL files.
- ``Output unit``: the unit for all results, the overlay, and CSV files.

STL files do not store a unit. If yours was exported in millimeters, choose ``mm``.

After a model is loaded, changing ``Input unit`` or ``Output unit`` shows an ``Apply & Reload`` button
in ``Setup`` so you can reload the 3D view and model metrics right away, or wait for the next
``Run Sweep`` / ``Run Sections`` to apply them.

.. _gui-set-the-attitude:

Set the attitude
----------------

Choose a ``Mode`` in the ``Attitude`` section:

- ``Alpha / Beta``: angle of attack and sideslip
- ``Roll / Pitch``: roll and pitch
- ``Unit vector``: one direction given as X, Y, Z

For the angle modes, each angle has ``Start``, ``End``, and ``Step`` fields in degrees. cadmetrics
calculates every value from ``Start`` to ``End`` in steps of ``Step``, for every combination of the two
angles. For example, alpha 0 to 90 step 5 and beta −10 to 10 step 5 gives 19 × 5 = 95 results.
The number of results is shown below the fields.

- To calculate a single angle, set ``Start`` and ``End`` to the same value. ``Step`` is then ignored.
- ``End`` is included when the steps land on it exactly. Otherwise the last value is the last step
  before ``End``.
- To count down, enter a ``Start`` larger than ``End`` and a negative ``Step``.
- One sweep can have at most 10,000 results.

``Unit vector`` calculates exactly one direction. The vector does not need to have length 1, but it
cannot be (0, 0, 0).

See :doc:`Attitude Angles <attitude>` for what each angle means.

Run and cancel
--------------

Click ``Run Sweep`` (⌘R / Ctrl+R). Rows appear in the results as each direction finishes, and the
status bar shows progress.

If ``Run Sweep`` is disabled, the reason is shown just above it, for example a missing file, an
invalid step, a zero unit vector, or no component selected.

``Cancel`` (⌘. / Ctrl+.) stops the sweep after the direction currently being calculated. Rows that
are already finished stay in the table. Loading a STEP file and merging solids cannot be
interrupted; if you close the window during one of these steps, the app waits for it to finish.

If you change a setting after a sweep, the old rows stay visible but are dimmed and marked
``Results are out of date — Run Sweep to update.`` You can still look at them and save them; each
row keeps the settings it was calculated with.

Opening a different model, ``Apply & Reload``, and ``File`` > ``Reload`` clear both the projected-area and
the section results. Save the results you need first.

If the model was loaded again with other units, components, or axes for the other calculation
(projected area or sections), the old results are not drawn in the 3D view, because they would
not match the model shown.

Read the results
----------------

.. _gui-table:

Table
~~~~~

The table shows the main columns: the chosen attitude mode's columns, ``Projected area``, the other
attitude angles, centroid (the center of the silhouette), volume, surface area, base area, and the
direction vector (which comes first in ``Unit vector`` mode).

- Click a row to point the 3D view along that row's direction and show its values in the overlay.
- Click a column header to sort.
- Press ⌘C / Ctrl+C to copy the selected row, or ⇧⌘C / Ctrl+Shift+C to copy every row in the
  current sort order. Rows are copied with a header row as tab-separated text, ready to paste
  into a spreadsheet.
- Right-click a cell for ``Copy Value`` (just that value), ``Copy Row``, and ``Copy All Rows``.
- Copied values keep 12 significant digits.
- Numbers are shown with 6 significant digits. CSV files keep full precision.
- Column headers include the unit, for example ``Projected area (m²)``.

Other columns (such as the file, settings, and warnings) are hidden on screen because they are
mostly the same in every row. Check ``Model Details`` for bounds, watertightness, and warnings.
Copied rows and CSV files still include every column.

See :doc:`Result Columns <results>` for the meaning of each column.

Chart
~~~~~

Click ``Chart`` above the results to plot projected area against the swept angle. By default, the
angle with more values goes on the x axis; choose another angle in ``X axis`` to swap them. Each
value of the other angle becomes one line.

For example, alpha 0 to 90 step 5 and beta 0 to 40 step 10 give five lines, one for each beta:

.. image:: assets/gui-chart-lines.png
   :alt: Projected area against alpha, with one line for each beta

- Point at a point to see its values. Click it to select that row, just like in the table.
- After clicking the chart, use the ``Left`` / ``Right`` arrow keys to step along the selected line,
  or drag from a point along a curve to scrub smoothly through points.
- Up to 8 lines get their own colors and a legend. With 9 to 24 lines, the lines go from light to
  dark blue in value order.
- Unit-vector results, a single direction, and sweeps with more than 24 lines cannot be charted;
  use the table instead.

``Save Chart…`` saves the chart as PNG or SVG. SVG is useful for documents because it stays sharp
when scaled.

Save the results
~~~~~~~~~~~~~~~~

``Save CSV…`` (⌘S / Ctrl+S, also in the ``File`` menu) saves every result row with all columns, at full
precision. Export dialogs suggest filenames derived from the loaded model (such as
``<model>_results.csv`` or ``<model>_chart.png``).

Cross sections
--------------

To calculate the cross-sectional area distribution for area-rule studies instead of projected
area:

1. Click ``Sections`` at the top of the left panel. The ``Attitude`` section is replaced by
   ``Sections``, and ``Run Sweep`` becomes ``Run Sections``.
2. Set ``Sections`` (number of cutting planes), ``Mach``, ``Alpha``, and ``Beta``. Above Mach 1, also set
   ``Roll angles`` and check ``Mirror-symmetric about XZ`` if the left and right halves match.
3. Click ``Run Sections`` (⌘R / Ctrl+R).

The results appear below the 3D view as a ``Chart`` or ``Table``. The 3D view shows the cutting plane of
the selected section and its outline in red:

.. image:: assets/gui-sections.png
   :alt: Cutting plane in the 3D view above the section area chart

The yellow notice in this image is a warning about the result: the ``satellite`` sample has a blunt
nose, so its wave drag is not meaningful. The section areas are not affected.

- Use ``Area`` or ``Slope`` to plot the section area or its slope against x.
- Use ``Terms`` to plot the wave drag by sine term.
- Above Mach 1, use ``Roll angles`` to plot the wave drag of each roll angle, and use ``Roll angle``
  to show every roll angle or one of them.
- Check ``Sears-Haack`` to overlay the reference curve.
- Click a chart point or table row, drag along the ``Area`` or ``Slope`` curve, or press the ``Left`` /
  ``Right`` arrow keys to move the cutting plane and section outline in the 3D view.
- Use ``Save Chart…`` or ``Save CSV…`` to export the chart or table.

Switching between ``Projected area`` and ``Sections`` keeps both sets of results. The section table
supports column sorting and copying the same way as the :ref:`result table <gui-table>`. On screen,
it shows roll angle, x, area, slopes, wave drag, Sears-Haack reference values, and ``Open``; the
mean D/q and warnings about the sections appear above the table. Warnings about the model itself are
in ``Model Details``. Copied rows and CSV files include every
:ref:`section result column <sections-result-columns>`.

See :doc:`Cross Sections and the Area Rule <sections>` for what the values mean.

Use the 3D view
---------------

Use the mouse to move the view:

- drag to rotate
- scroll to zoom
- Shift-drag (or drag with the middle button) to pan

The buttons above the view show the model from ``+X``, ``-X``, ``+Y``, ``-Y``, ``+Z``, or ``-Z``, or from one
of two angled views: ``-X-Y+Z`` (from above) and ``+X+Y-Z`` (from below). Each label names the side
the camera looks from. The chosen view is kept when you open another model.

- ``Fit`` re-centers and fits the model without changing the current viewing angle.
- ``Auto-align`` (on by default in ``Projected area`` mode) automatically points the camera along each
  selected result row's projection direction. Turn it off to inspect a sweep from a fixed viewing
  angle.
- ``Save View…`` above the view, or ``File`` > ``Save View Image…`` (⇧⌘S / Ctrl+Shift+S), saves the
  current view as PNG.

After a sweep, selecting a result row shows the red projection direction arrow and the yellow
projected-area centroid marker (and aligns the camera when ``Auto-align`` is on). The camera then looks
along the arrow. To see the arrow from the side, click a view button such as ``-X-Y+Z``:

.. image:: assets/gui-direction.png
   :alt: Red projection direction arrow and yellow centroid marker on the model

The overlay
~~~~~~~~~~~

The panel in the upper-left corner of the view shows the file, units, surface area, base area, and
volume. When a result row is selected, it also shows that row's attitude and projected area.
Values that are not available are shown as ``n/a``.

Shape Display options
~~~~~~~~~~~~~~~~~~~~~

Open ``Shape Display`` to change what the view shows.

Rendering:

.. list-table::
   :header-rows: 1
   :widths: 28 58 14

   * - option
     - what it shows
     - default
   * - ``Transparent``
     - Draw the model see-through.
     - off
   * - ``Mesh edges``
     - Draw the triangle edges.
     - off
   * - ``Feature edges``
     - Draw sharp edges.
     - on

Annotations:

.. list-table::
   :header-rows: 1
   :widths: 28 58 14

   * - option
     - what it shows
     - default
   * - ``Overlay``
     - The value panel in the upper-left corner.
     - on
   * - ``Detailed overlay``
     - Add bounds and calculation details to the overlay (shown when ``Overlay`` is on).
     - off
   * - ``Grid``
     - Coordinate grid with axis labels (also included in saved images).
     - on
   * - ``Projection arrow``
     - The red direction arrow (available in ``Projected area`` mode only).
     - on
   * - ``Centroid``
     - The yellow centroid marker for the selected result (available in ``Projected area`` mode only).
     - on
   * - ``Base face``
     - Highlight the base face in yellow (available when a base face is found).
     - off
   * - ``Newly exposed surface``
     - Highlight surfaces created by subtraction in orange (available in ``Subtract unchecked`` mode when any exist).
     - on

Choose STEP components
----------------------

When a STEP file contains several solids, the ``Components`` section opens and lists them. Names
come from the STEP file; unnamed solids are listed as ``Component 1``, ``Component 2``, and so on.
With several files, the list is grouped by file name.

- Clear a checkbox to leave that solid out. ``All`` and ``None`` check or clear the whole list.
- Point at a name to highlight that solid in the 3D view (in violet, drawn on top so hidden parts
  can be found).
- Double-click a part in the 3D view to toggle its checkbox.
- With nine or more components, a ``Filter components`` field lets you narrow the list. ``All`` and
  ``None`` then act on the listed components only.

``Mode`` decides what happens to unchecked components:

- ``Exclude unchecked (default)``: they are left out.
- ``Subtract unchecked``: they are cut away from the checked components. Faces created by the cut
  are shown in orange and reported as ``newly_exposed_surface_area`` instead of ``surface_area``.

Changes are not applied immediately. The section title shows ``Components · changes pending``, and
the 3D view shows a rough preview: checked parts in the model color, unchecked parts in faint grey
(or translucent red when subtracting). The preview does not perform the cut, and the overlay
values still describe the applied selection. Click ``Apply & Reload`` to apply the change, or just
click ``Run Sweep`` or ``Run Sections``, which applies it too.

.. image:: assets/gui-components.png
   :alt: Component list with one part unchecked, and its previews when excluding and subtracting

From left to right: the list with ``2: Component 2`` unchecked, the preview with
``Exclude unchecked (default)``, and the preview with ``Subtract unchecked``.

The checked components are saved in the ``step_components`` and ``step_component_names`` columns, so
you can always tell which parts a result includes. Component selection is available for STEP
files only.

Advanced settings
-----------------

Open ``Advanced`` when you need to change the axes or the mesh settings. Changes are marked
``Advanced · changes pending`` and are used on the next ``Run Sweep`` or ``Run Sections``. Click ``Apply & Reload`` to
reload the model with them right away.

- ``Axis map``: choose which of your model's axes becomes cadmetrics X, Y, and Z. Choose a minus
  sign, such as ``-Z``, for an axis that points the other way. See
  :ref:`Coordinate system <concepts-coordinate-system>`.
- ``STEP metrics``: where STEP volume and surface area come from. ``B-Rep (default)`` uses the exact
  CAD geometry (boundary representation). ``Mesh`` uses the generated triangle mesh, which is useful
  when comparing with an STL export.
- ``Mesh quality``: ``Fast (default)`` is good for exploring many directions quickly. ``Precise`` makes a
  finer mesh for more accurate projected area but is several times slower.
- ``Mesh deflection``: with ``Auto`` checked (default), follows ``Mesh quality``. Uncheck ``Auto`` to enter
  the deflection (the largest allowed gap between the true surface and the mesh), in the output
  unit.
- ``Angular deflection``: with ``Auto`` checked (default), follows ``Mesh quality`` (``0.3``, or ``0.1`` with
  ``Precise``). It is ``0.3`` if you entered your own ``Mesh deflection``. Uncheck ``Auto`` to enter the largest angle between neighboring mesh triangles, in
  radians.
- ``Base tolerance``: how close to the rear end (largest X) a face must be to count as base area,
  as a fraction of the model size. Displayed in scientific notation (such as ``1e-6``), and rarely
  needs changing.

The mesh settings only affect STEP files. They change projected area, cross sections, and the 3D display, but not
the default B-Rep volume and surface area. See :doc:`Accuracy and Mesh Settings <accuracy>` for
guidance.

Model Details
-------------

``Model Details`` shows a text summary of the loaded model: format, number of vertices and faces,
bounds, volume, surface area, base area, whether the shape is closed (``watertight``, meaning it has
no holes or gaps), the number of selected components, and any warnings. Check it after loading if
a value looks wrong; see :doc:`Troubleshooting <troubleshooting>` for common warnings.

Keyboard shortcuts
------------------

.. list-table::
   :header-rows: 1

   * - Action
     - macOS
     - Windows / Linux
   * - Open model (``File`` > ``Open…``)
     - ``⌘O``
     - ``Ctrl+O``
   * - Reload model from disk (``File`` > ``Reload``)
     - ``⇧⌘R``
     - ``Ctrl+Shift+R``
   * - Run calculation (``Run Sweep`` / ``Run Sections``)
     - ``⌘R``
     - ``Ctrl+R``
   * - Cancel calculation
     - ``⌘.``
     - ``Ctrl+.``
   * - Save CSV (``File`` > ``Save CSV…``)
     - ``⌘S``
     - ``Ctrl+S``
   * - Save 3D view image (``File`` > ``Save View Image…``)
     - ``⇧⌘S``
     - ``Ctrl+Shift+S``
   * - Show or hide left panel (``View`` > ``Hide Controls``)
     - ``⌘B``
     - ``Ctrl+B``
   * - Copy selected row (in table)
     - ``⌘C``
     - ``Ctrl+C``
   * - Copy all rows (in table)
     - ``⇧⌘C``
     - ``Ctrl+Shift+C``
   * - Step along selected line (in chart)
     - ``Left`` / ``Right``
     - ``Left`` / ``Right``

Open this documentation
-----------------------

Choose ``Help`` > ``Documentation`` to open this documentation in your web browser. It is included
with cadmetrics and works offline.
