Getting Started
===============

This walkthrough takes you from installation to your first complete measurement using the bundled
``satellite`` sample model.

.. _getting-started-install:

Install
-------

cadmetrics needs Python 3.12 to 3.14. On macOS, the GUI also needs macOS 14.4 or newer.

cadmetrics is installed from a ``.whl`` file. In the folder that contains the file, install it with
STEP and GUI support. Replace ``X.Y.Z`` with the version in the file name:

.. code-block:: bash

   pip install "./cadmetrics-X.Y.Z-py3-none-any.whl[step,gui]"

If you need less, change the part in square brackets:

.. list-table::
   :header-rows: 1

   * - after the file name
     - what you get
   * - nothing
     - CLI and Python API, STL files only
   * - ``[step]``
     - adds STEP files
   * - ``[gui]``
     - adds the GUI
   * - ``[all]``
     - everything, same as ``[step,gui]``

To update, run the same command with the new ``.whl`` file.

The sample model
----------------

The rest of this page measures ``satellite``, a sample model included with cadmetrics. It is a closed
STEP model stored in millimeters, about 3.31 m long and 1 m wide.

Choose one of the GUI, CLI, or Python below. They all give the same results.

GUI
---

1. Start the app:

   .. code-block:: bash

      cadmetrics-gui

2. On the start screen, click ``Satellite`` next to ``Or try a sample:``. The model appears in the
   3D view, and the values above it show ``Volume`` ``2.56133 m³``, ``Surface area`` ``11.6803 m²``,
   and ``Base area`` ``0.785398 m²``.

3. Check the summary line below the file field (``STEP · 1 component · results in m``). If the
   output unit is not ``m``, change ``Output unit`` on the ``Model settings`` tab.

4. On the ``Attitude`` tab, choose ``Alpha / Beta``. For ``Alpha``, choose ``Range`` and set
   ``From`` to ``0``, ``To`` to ``90``, and ``Step`` to ``15``. For ``Beta``, choose ``Single`` and
   set ``Angle`` to ``0``.

5. Click ``Run``. Seven rows appear in the table.

6. Click a row (for example alpha ``60``) to point the 3D view along that direction and show its
   projected area (``3.17777 m²``) above the view.

7. In a wide window, the chart of projected area against alpha is already shown beside the table;
   otherwise click ``Chart`` above the results.

8. Click ``Save CSV…`` to save the table.

CLI
---

Find the bundled sample folder, measure the model, and run the same alpha sweep:

.. code-block:: bash

   MODEL="$(cadmetrics samples --path)/satellite/satellite.step"

   # volume, surface area, base area, and bounds
   cadmetrics measure "$MODEL"

   # projected area from alpha 0° to 90° in 15° steps, saved as CSV
   cadmetrics sweep "$MODEL" --alpha 0:90:15 --beta 0 --out satellite_sweep.csv

``measure`` prints a table with ``volume`` (``2.56132892301``), ``surface_area`` (``11.6803136932``), and
``base_area`` (``0.785398163397``). ``sweep`` writes ``satellite_sweep.csv`` and prints a summary:

.. code-block:: text

   min  0.783968244882  (alpha 0, beta 0)
   max  3.34263062523   (alpha 75, beta 0)
   avg  2.44966355693

Python
------

.. code-block:: python

   from cadmetrics import measure, sweep
   from cadmetrics.samples import samples_dir

   model = samples_dir() / "satellite" / "satellite.step"

   metrics = measure(model)
   print(f"volume={metrics.volume:.3f} m³, surface={metrics.surface_area:.3f} m²")

   rows = sweep(model, attitude="alpha-beta", alpha_deg="0:90:15", beta_deg=0)
   for row in rows:
       print(f"alpha={row.alpha_deg:4.0f}°  projected_area={row.projected_area:.3f} m²")

This prints:

.. code-block:: text

   volume=2.561 m³, surface=11.680 m²
   alpha=   0°  projected_area=0.784 m²
   alpha=  15°  projected_area=1.532 m²
   alpha=  30°  projected_area=2.231 m²
   alpha=  45°  projected_area=2.797 m²
   alpha=  60°  projected_area=3.178 m²
   alpha=  75°  projected_area=3.343 m²
   alpha=  90°  projected_area=3.283 m²

Check your results
------------------

With the default output unit (``m``), you should get these values. The default mesh is the fast one;
the precise mesh is described in :doc:`Accuracy and Mesh Settings <accuracy>`.

.. list-table::
   :header-rows: 1

   * - value
     - expected result
   * - Volume
     - ``2.561 m³``
   * - Surface area
     - ``11.680 m²``
   * - Base area
     - ``0.785 m²``
   * - Projected area at alpha ``0°``
     - ``0.784 m²`` (fast mesh) / ``0.785 m²`` (precise)
   * - Projected area at alpha ``60°``
     - ``3.178 m²`` (fast mesh) / ``3.180 m²`` (precise)
   * - Projected area at alpha ``75°``
     - ``3.343 m²`` (largest in a ``0:90:15`` sweep)

Next steps
----------

- :doc:`Key Concepts <concepts>`: read this before you measure your own model; axes, units, STEP vs STL,
  and components
- :doc:`Common Tasks <common-tasks>`: short recipes for everyday problems
- :doc:`Using the GUI <gui>`, :doc:`Using the CLI <cli>`, and :doc:`Using Python <api>`: full guides for
  each interface
