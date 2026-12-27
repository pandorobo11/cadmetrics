Accuracy and Mesh Settings
==========================

This page explains how accurate cadmetrics results are and which settings change them.

Short version
-------------

- By default, cadmetrics calculates STEP **volume, surface area, and base area** directly from
  the CAD geometry. The calculation is numerical, so even these results can have a small error.
  Mesh settings only affect them if you select mesh metrics or see a base area fallback warning.
- **Projected area** and **cross sections** are always calculated from a triangle mesh, so they
  carry a small error that depends on how fine the mesh is.
- The default mesh setting (``auto``, GUI ``Fast``) is meant for quickly exploring many directions.
  Its projected-area error is usually a few tenths of a percent or less.
- For final numbers, rerun the directions that matter with ``auto-precise`` (GUI ``Precise``).
- **STL** results are always mesh-based, and depend on how the STL file was exported.

.. _accuracy-why-projected-area-depends-on-the-mesh:

Why projected area depends on the mesh
--------------------------------------

To calculate the silhouette, cadmetrics converts (:ref:`tessellates <glossary-tessellation>`) curved
CAD surfaces into many small flat triangles (a :ref:`mesh <glossary-mesh>`). Flat triangles cannot
follow a curve exactly, so the outline of a curved part comes out very slightly different from the
true shape. Finer meshes are closer to the true shape but take longer to calculate.

The error can go either way. For a convex shape such as a sphere, the mesh sits slightly inside the
true outline, so projected area comes out a little low. Around a round hole the mesh cuts into the
hole, so the area comes out a little high. A coarse mesh is therefore not a safe upper or lower
limit.

.. image:: assets/mesh-error.svg
   :alt: Coarse and fine meshes of a disk and of a round hole, with the area error in orange

Left: a coarse and a fine mesh of a round outline. Right: the same for a round hole in a plate.
Orange is the error in the area: missing on the left (−), extra on the right (+).

Flat-faced shapes, such as boxes, have no mesh error.

.. _accuracy-mesh-settings:

Mesh settings
-------------

These settings only apply to STEP files.

.. list-table::
   :header-rows: 1

   * - CLI ``--mesh-deflection``
     - GUI ``Mesh quality``
     - use it for
   * - ``auto`` (default)
     - ``Fast (default)``
     - exploring many directions quickly
   * - ``auto-precise``
     - ``Precise``
     - final numbers, comparisons with CAD software
   * - a number
     - ``Mesh deflection`` with ``Auto`` unchecked
     - full control, reproducible validation

``auto`` and ``auto-precise`` scale the mesh to the size of the model, so they work for small and
large models alike. As a rule of thumb on curved models, ``auto`` is several times faster than
``auto-precise`` with a projected-area error of a few tenths of a percent, while ``auto-precise``
brings that error well below 0.1%.

There are two fine-tuning options (deflection controls how closely the mesh follows curved
surfaces):

- **Mesh deflection** (``--mesh-deflection``): the largest gap allowed between the true surface and
  the mesh, in the output unit. Smaller is finer.
- **Angular deflection** (``--angular-deflection``): the largest angle allowed between neighboring
  triangles, in radians. Smaller is finer. With ``auto``, it is ``0.3`` (or ``0.1`` with
  ``auto-precise``). This setting usually has the bigger effect on speed.

The values actually used are saved in the ``mesh_deflection`` and ``angular_deflection`` columns of
every result.

.. list-table::
   :header-rows: 1

   * - use case
     - ``--mesh-deflection``
     - ``--angular-deflection``
   * - Quick preview
     - ``auto``
     - ``auto`` (``0.3``) to ``0.5``
   * - Precise projected area
     - ``auto-precise``
     - ``auto`` (``0.1``)
   * - Comparison with CAD software
     - model size × ``3e-5`` to ``1e-5``
     - ``0.05`` to ``0.1``

Here, "model size" is the length of the diagonal of the model's bounding box.

Keep the settings the same when you compare several versions of a design, so that differences in
the results come from the design and not from the mesh.

.. note::

   Earlier versions of cadmetrics used the finer ``auto-precise`` setting as the default
   ``auto``. Pass ``auto-precise`` (GUI ``Precise``) if you need to match results from an older version.

What the mesh affects
---------------------

.. list-table::
   :header-rows: 1

   * - value
     - depends on mesh settings?
   * - Projected area and centroid (silhouette center)
     - yes
   * - Section areas and wave drag
     - yes
   * - 3D view in the GUI
     - yes
   * - STEP volume and surface area
     - no (yes with ``--step-metrics mesh`` / ``STEP metrics`` ``Mesh``)
   * - STEP base area
     - no (except in rare cases where cadmetrics falls back to the mesh, with a warning)
   * - STL values
     - no; the STL triangles are used as they are

Comparing STEP with STL
-----------------------

An STL file is itself a mesh made when it was exported, so its volume and surface area are
slightly different from the default STEP values, especially for curved shapes. If you want STEP
results that behave like STL results, set ``--step-metrics mesh`` (GUI: ``STEP metrics`` > ``Mesh``).
For curved shapes the difference is typically a few hundredths of a percent with ``auto-precise``.

If parts overlap, compare against a STEP model that was merged before export. Exporting parts to
separate STL files and adding their values counts the overlaps twice.

.. _accuracy-several-solids-and-overlaps:

Several solids and overlaps
---------------------------

When a STEP model has several solids, cadmetrics merges them into one solid (a
:ref:`boolean union <glossary-boolean-union>`) before measuring, so overlapping volume and surface
are counted only once. In rare cases the merge fails. cadmetrics then measures the solids without
merging and adds the warning ``Could not boolean-union``: volume and surface area may count
overlaps twice. Projected area is not affected. In ``Subtract unchecked`` mode, a failed merge
stops loading with an error instead.

STL files are never merged, so overlapping STL parts always count their overlap twice in volume and
surface area.

.. _accuracy-base-area:

Base area
---------

Base area is the area of the flat faces at the very rear of the model (the largest X). A shape
that only touches its rearmost point with a curve, such as a sphere, has no base face, so its base
area is ``0`` with a warning.

For a closed solid, only faces that point toward the rear and lie entirely within the base
tolerance count. This includes nearby steps but leaves out side walls and the front of a thin plate.
Add the area of steps outside the tolerance yourself if your base-drag estimate needs it.

If the mesh is open or cadmetrics cannot tell which way the faces point, it uses only the
distance from the rear end. Both sides of a thin plate may then count.

``Base tolerance`` (``--base-tolerance``) decides how close to the rear end a face must be to count.
The default rarely needs changing. Increase it a little for slightly uneven meshes exported from
other tools; decrease it if nearby faces that are not really at the rear end are being counted.

Validation
----------

cadmetrics aims to agree within 0.1% with CAD tools such as Fusion 360 for typical closed solids,
using ``auto-precise`` for projected area. Actual errors depend on the geometry. If cadmetrics warns
that it could not verify the area of a curved STEP face, check the result in your CAD tool.
You can also compare the surface area with a fine mesh using
``--step-metrics mesh --mesh-deflection auto-precise``.
