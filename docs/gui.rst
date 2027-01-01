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

Until a model is opened, the window shows only a drop area (``Drop an STL or STEP file here``), an
``Open…`` button, and ``Or try a sample:`` with ``Satellite``, ``Boxes in two files``, and
``More…`` (which opens the file dialog in the sample folder, the same as ``File`` >
``Open Sample…``). The left panel, 3D view, and results appear once a file is opened.

.. image:: assets/gui-start.png
   :alt: cadmetrics start screen with a drop area, an Open button, and sample links

Window layout
-------------

.. image:: assets/gui-layout.png
   :alt: cadmetrics window with numbers 1 to 6 on its parts

1. **Top of the left panel**: always visible. Contains the calculation switch (``Projected area`` /
   ``Sections``), the file field with ``Open…``, a one-line summary of the loaded model (such as
   ``STEP · 1 component · results in m``, or ``STL · read as m · results in m``) with ``Details``
   beside it (reading ``1 warning`` or ``2 warnings`` when the model has warnings), and the ``Run``
   button (with ``Cancel`` beside it during a calculation).
2. **Tabs below it**:

   - ``Attitude`` (named ``Cutting planes`` in ``Sections`` mode): the directions or cutting planes to
     calculate
   - ``Components``: which STEP solids to include (shows checked and total counts, such as
     ``Components 3/4``, when the model has several components)
   - ``Model settings``: units, axis map, and STEP mesh settings

3. **Values** (above the 3D view): the area of the selected result in large type on the left, and
   the loaded model's ``Volume``, ``Surface area``, and ``Base area`` on the right
4. **3D view** (right): the model, with ``Controls``, ``View``, ``Fit``, ``Display``, and
   ``Save View…`` above it
5. **Results** (below the 3D view): the result chart and table. In a wide window (for example,
   maximized or with the left panel hidden), both appear side by side with a divider you can drag.
   In a narrower window, a ``Table`` / ``Chart`` switch above the results picks one.
6. **Status bar** (bottom): progress and messages

To give the 3D view and results the full window width, click ``Controls`` above the view or choose
``View`` > ``Hide Controls`` from the menu bar (⌘B / Ctrl+B).

Window size and position, panel split sizes, whether the left control panel is shown or hidden,
preferred ``Output unit``, last opened folder, and recent files are remembered between launches.
``Input unit`` always resets to ``auto`` on launch so a previous STL override does not silently
rescale a later STEP file.

Basic workflow
--------------

1. Open one or more STL files, or one or more STEP files.
2. Check the model summary line below the file field, and adjust units on the ``Model settings``
   tab if needed.
3. On the ``Attitude`` tab, choose the attitude mode and enter the angles.
4. Click ``Run`` (⌘R / Ctrl+R).
5. Click a row in the results to see that direction in the 3D view.
6. Click ``Save CSV…`` (⌘S / Ctrl+S) to save the results.

Open a model
------------

Any of these opens a model:

- click ``Open…``
- choose ``File`` > ``Open…`` (⌘O / Ctrl+O)
- choose ``File`` > ``Open Recent`` to reopen a recently loaded model
- drag files onto the window
- type a path in the file field and press Enter

To try cadmetrics on a sample model, click ``Satellite``, ``Boxes in two files``, or ``More…`` on
the start screen, or choose ``File`` > ``Open Sample…`` at any time. ``More…`` and ``File`` >
``Open Sample…`` open the file dialog in the folder of :doc:`sample models <samples>`.

If you edit and overwrite the CAD file on disk, running a calculation or choosing ``File`` > ``Reload``
(⇧⌘R / Ctrl+Shift+R) automatically reads the updated file from disk.

The model appears in the 3D view as soon as it loads. To open several files as one model, select
them together. They must all be STL or all be STEP (see
:ref:`Several files as one model <concepts-several-files-as-one-model>`).

After a file opens, the file field shows only its name. Hover over it to see the full path.

The line below the file field summarizes the loaded model, such as ``STEP · 4 components · results in m``
(or ``STL · read as m · results in m`` for an STL file). Click ``Details`` beside it to open a small
window showing any warnings first, followed by the file, format, selected components, volume,
surface area, base area, bounds (``X range``, ``Y range``, ``Z range``), whether the shape is closed
(``Watertight``, meaning it has no holes or gaps), and vertex and face counts. When the model has
warnings, the button reads ``1 warning`` or ``2 warnings`` instead of ``Details``. Check it after
loading if a value looks wrong; see :doc:`Troubleshooting <troubleshooting>` for common warnings.

.. _gui-set-the-attitude:

Set the attitude
----------------

Choose an attitude mode on the ``Attitude`` tab:

- ``Alpha / Beta``: angle of attack and sideslip
- ``Roll / Pitch``: roll and pitch
- ``Vector``: one direction given as ``X``, ``Y``, ``Z``

For ``Alpha / Beta`` and ``Roll / Pitch``, each angle has a ``Single`` / ``Range`` switch:

- Choose ``Single`` for one value, entered in the ``Angle`` field in degrees.
- Choose ``Range`` for a sweep, with ``From``, ``To``, and ``Step`` fields in degrees. A line below
  the fields lists the values and count, such as ``0°, 15°, 30°, … 90°  ·  7 values``.

cadmetrics calculates every combination of the two angles. For example, alpha 0 to 90 step 5 and
beta −10 to 10 step 5 gives 19 × 5 = 95 directions. The total appears on the ``Run`` button (such as
``Run 95 directions``).

- ``To`` is included when the steps land on it exactly. Otherwise the last value is the last step
  before ``To``.
- To count down, enter a ``From`` larger than ``To`` and a negative ``Step``.
- One sweep can have at most 10,000 results.

``Vector`` calculates one direction. The vector does not need to have length 1, but it cannot be
(0, 0, 0).

See :doc:`Attitude Angles <attitude>` for what each angle means.

Run and cancel
--------------

The ``Run`` button names what it calculates, such as ``Run 7 directions``, ``Run 1 direction``, or
``Run 101 sections``. Click ``Run`` (⌘R / Ctrl+R, or ``File`` > ``Run``). Rows appear in the results
as each direction finishes, and the status bar shows progress.

If an input is invalid, the button reads ``Run`` and is disabled. An invalid angle range is marked
on the ``Attitude`` tab with the reason below it, and the panel says ``Fix the marked value.`` below
``Run``. When another tab is open, or for other problems (such as a missing file, a zero vector, an
invalid axis map, or no component selected), the full reason appears below ``Run``.

``Cancel`` (⌘. / Ctrl+.), shown beside ``Run`` during a calculation, stops the sweep after the
direction currently being calculated. Rows that are already finished stay in the table. Loading a
STEP file and merging solids cannot be interrupted; if you close the window during one of these
steps, the app waits for it to finish.

If you change a setting after a calculation, the old rows stay visible but are dimmed and marked
``Results are out of date. Run again to update them.`` You can still look at them and save them;
each row keeps the settings it was calculated with.

Opening a different model, ``Update 3D View``, and ``File`` > ``Reload`` clear both the
projected-area and the section results. Save the results you need first.

If the model was loaded again with other units, components, or axes for the other calculation
(projected area or sections), the old results are not drawn in the 3D view, because they would
not match the model shown.

Read the results
----------------

The bar above the 3D view shows the key numbers at a glance:

- On the left, the selected result's area in large type with its attitude (such as
  ``Projected area · Alpha 45° · Beta 0°``), or in ``Sections`` mode the selected section's area
  with its position (such as ``Section area · x 1.44441 m``).
- On the right, the loaded model's ``Volume``, ``Surface area``, and ``Base area``.

``—`` means nothing is selected or calculated yet; ``n/a`` means a value is not available (for
example, volume on an open mesh). You can select any value with the mouse and copy it.

After you change an input, the last selected area stays visible, dimmed, with ``out of date`` in its
label. While model or component changes are not in the 3D view yet, ``Volume``, ``Surface area``,
and ``Base area`` are dimmed because they still describe the loaded model.

.. _gui-table:

Table
~~~~~

The table shows the main columns: the chosen attitude mode's columns, ``Projected area``, the other
attitude angles, centroid (the center of the silhouette), volume, surface area, base area, and the
direction vector (which comes first in ``Vector`` mode).

- Click a row to point the 3D view along that row's direction and show its area above the view.
- Click a column header to sort.
- Press ⌘C / Ctrl+C to copy the selected row, or ⇧⌘C / Ctrl+Shift+C to copy every row in the
  current sort order. Rows are copied with a header row as tab-separated text, ready to paste
  into a spreadsheet.
- Right-click a cell for ``Copy Value`` (just that value), ``Copy Row``, and ``Copy All Rows``.
- Copied values keep 12 significant digits.
- Numbers are shown with 6 significant digits. CSV files keep full precision.
- Column headers include the unit, for example ``Projected area (m²)``.

Other columns (such as the file, settings, and warnings) are hidden on screen because they are
mostly the same in every row. Check ``Details`` below the file field for bounds, watertightness,
and warnings. Copied rows and CSV files still include every column.

See :doc:`Result Columns <results>` for the meaning of each column.

Chart
~~~~~

The chart plots projected area against the swept angle. In a wide window it appears beside the
table; in a narrower window, click ``Chart`` above the results to show it. By default, the angle
with more values goes on the x axis; choose another angle in ``X axis`` to swap them. Each value
of the other angle becomes one line.

For example, alpha 0 to 90 step 5 and beta 0 to 40 step 10 give five lines, one for each beta:

.. image:: assets/gui-chart-lines.png
   :alt: Projected area against alpha, with one line for each beta

- Point at a point to see its values. Click it to select that row, just like in the table.
- After clicking the chart, use the ``Left`` / ``Right`` arrow keys to step along the selected line,
  or drag from a point along a curve to scrub smoothly through points.
- Up to 8 lines get their own colors and a legend. With 9 to 24 lines, the lines go from light to
  dark blue in value order.
- ``Vector`` mode results, a single direction, and sweeps with more than 24 lines cannot be charted;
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

1. Click ``Sections`` at the top of the left panel. The first tab becomes ``Cutting planes``.
2. Set ``Sections`` (number of cutting planes), ``Mach``, ``Alpha``, and ``Beta``. Above Mach 1, also set
   ``Roll angles`` and check ``Mirror-symmetric about XZ`` if the left and right halves match.
3. Click ``Run`` (⌘R / Ctrl+R).

The results appear below the 3D view. In a wide window, the chart and table appear side by side; in
a narrower window, ``Table`` / ``Chart`` above the results switches between them. The 3D view shows
the cutting plane of the selected section and its outline in red:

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
in ``Details``. Copied rows and CSV files include every
:ref:`section result column <sections-result-columns>`.

See :doc:`Cross Sections and the Area Rule <sections>` for what the values mean.

Use the 3D view
---------------

Use the mouse to move the view:

- drag to rotate
- scroll to zoom
- Shift-drag (or drag with the middle button) to pan

Click ``View`` in the toolbar above the 3D view to choose where the camera looks from:
``Angled from above (-X-Y+Z)``, ``Angled from below (+X+Y-Z)``, ``From +X``, ``From -X``,
``From +Y``, ``From -Y``, ``From +Z``, or ``From -Z``. The chosen view is kept when you open another
model. In ``Projected area`` mode, this menu also includes ``Auto-align`` (on by default), which
automatically points the camera along each selected result row's projection direction; uncheck it to
inspect a sweep from a fixed viewing angle.

- ``Fit`` re-centers and fits the model without changing the current viewing angle. Resizing the
  window fits the model again in the same way, unless you have zoomed or panned since the last fit.
- ``Display`` chooses which model features and annotations are drawn (see below).
- ``Save View…`` above the view, or ``File`` > ``Save View Image…`` (⇧⌘S / Ctrl+Shift+S), saves the
  current view as PNG.

After a sweep, selecting a result row shows the red projection direction arrow and the yellow
projected-area centroid marker (and aligns the camera when ``Auto-align`` is on). The camera then looks
along the arrow. To see the arrow from the side, choose a direction from the ``View`` button above
the view, such as ``Angled from above (-X-Y+Z)``:

.. image:: assets/gui-direction.png
   :alt: Red projection direction arrow and yellow centroid marker on the model

The overlay
~~~~~~~~~~~

Because the key values are shown above the 3D view, the overlay panel in the upper-left corner of
the view is off by default. Turn on ``Display`` > ``Overlay`` to show it inside the 3D view and
include the values in images saved with ``Save View…``.

The overlay puts the selected projected area (or section area in ``Sections`` mode) first in large
type, with its attitude (or section position) above it, followed by the file, format, surface area,
base area, and volume. Values that are not available are shown as ``n/a``. If the view is too small
for all rows, the last ones are left out and the overlay says how many.

Display options
~~~~~~~~~~~~~~~

Click ``Display`` above the 3D view to change what it shows.

Model:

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
   * - ``Base face``
     - Highlight the base face in yellow (available when a base face is found).
     - off
   * - ``Newly exposed surface``
     - Highlight surfaces created by subtraction in orange (available in ``Subtract`` mode when any exist).
     - on

Annotations:

.. list-table::
   :header-rows: 1
   :widths: 28 58 14

   * - option
     - what it shows
     - default
   * - ``Projection arrow``
     - The red direction arrow (available in ``Projected area`` mode only).
     - on
   * - ``Centroid``
     - The yellow centroid marker for the selected result (available in ``Projected area`` mode only).
     - on
   * - ``Grid``
     - Coordinate grid with axis labels (also included in saved images).
     - on
   * - ``Overlay``
     - The value panel in the upper-left corner (also included in saved images).
     - off
   * - ``Detailed overlay``
     - Add bounds and calculation details to the overlay (available only while ``Overlay`` is on).
     - off

Choose STEP components
----------------------

When a STEP file contains several solids, the ``Components`` tab title shows the checked and total
count (such as ``Components 4/4``). Open the ``Components`` tab to see the list. Names come from
the STEP file; unnamed solids are listed as ``Component 1``, ``Component 2``, and so on. With
several files, the list is grouped by file name.

- Clear a checkbox to leave that solid out. ``All`` and ``None`` check or clear the whole list.
- Point at a name to highlight that solid in the 3D view (in violet, drawn on top so hidden parts
  can be found).
- Double-click a part in the 3D view to toggle its checkbox and open the ``Components`` tab.
- With nine or more components, a ``Filter components`` field lets you narrow the list. ``All`` and
  ``None`` then act on the listed components only.

Below the list, ``Unchecked components`` decides what happens to unchecked solids:

- ``Exclude`` (default): they are left out.
- ``Subtract``: they are cut away from the checked components. Faces created by the cut are shown in
  orange and reported as ``newly_exposed_surface_area`` instead of ``surface_area``.

Changes are not applied immediately. The tab title gets a dot (such as ``Components 3/4 •``), a bar
at the bottom of the left panel reports pending changes (such as ``1 change not in the 3D view yet``)
with an ``Update 3D View`` button, and the 3D view shows a rough preview: checked parts in the
model color, unchecked parts in faint grey (or translucent red when subtracting). The preview does
not perform the cut, and the values above the view (dimmed) and in the overlay still describe the
applied selection. Click ``Update 3D View`` to apply the changes right away, or click ``Run``, which
applies them before calculating.

.. image:: assets/gui-components.png
   :alt: Component list with one part unchecked, and its previews when excluding and subtracting

From left to right: the list with ``2: Component 2`` unchecked, the preview with ``Exclude``, and
the preview with ``Subtract``.

The checked components are saved in the ``step_components`` and ``step_component_names`` columns, so
you can always tell which parts a result includes. Component selection is available for STEP
files only.

Model settings
--------------

Open the ``Model settings`` tab to change units, axes, or STEP mesh settings. Changing any setting
after a model is loaded adds a dot to the tab title (``Model settings •``) and shows the
pending-changes bar at the bottom of the left panel (for example ``2 changes not in the 3D view yet``)
with ``Update 3D View``. Click ``Update 3D View`` to reload the model right away, or click ``Run``
to apply the changes when calculating.

- ``Input unit``: the length unit of the model file. ``auto`` reads the unit from STEP files and
  assumes meters for STL files. STL files do not store a unit; if yours was exported in millimeters,
  choose ``mm``.
- ``Output unit``: the unit for all displayed values, results, and CSV files.
- ``Axis map``: choose which of your model's axes becomes cadmetrics X, Y, and Z. Choose a minus
  sign, such as ``-Z``, for an axis that points the other way. See
  :ref:`Coordinate system <concepts-coordinate-system>`.
- ``Mesh quality``: ``Fast (default)`` is good for exploring many directions quickly. ``Precise`` makes a
  finer mesh for more accurate projected area but is several times slower.
- ``STEP metrics``: where STEP volume and surface area come from. ``B-Rep (default)`` uses the exact
  CAD geometry (boundary representation). ``Mesh`` uses the generated triangle mesh, which is useful
  when comparing with an STL export.

Click ``Mesh and base tolerances`` at the bottom of the tab to expand the fine-tuning fields:

- ``Mesh deflection``: with ``Auto`` checked (default), follows ``Mesh quality``. Uncheck ``Auto`` to enter
  the deflection (the largest allowed gap between the true surface and the mesh), in the output
  unit.
- ``Angular deflection``: with ``Auto`` checked (default), follows ``Mesh quality`` (``0.3``, or ``0.1`` with
  ``Precise``). It is ``0.3`` if you entered your own ``Mesh deflection``. Uncheck ``Auto`` to enter
  the largest angle between neighboring mesh triangles, in radians.
- ``Base tolerance``: how close to the rear end (largest X) a face must be to count as base area,
  as a fraction of the model size. Displayed in scientific notation (such as ``1e-6``), and rarely
  needs changing.

The mesh settings only affect STEP files. They change projected area, cross sections, and the 3D display, but not
the default B-Rep volume and surface area. See :doc:`Accuracy and Mesh Settings <accuracy>` for
guidance.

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
   * - Run calculation (``File`` > ``Run``)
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
   * - Show or hide left panel (menu bar ``View`` > ``Hide Controls`` / ``Show Controls``)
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
