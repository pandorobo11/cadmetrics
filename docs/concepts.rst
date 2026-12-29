Key Concepts
============

This page explains the ideas you need to read cadmetrics results correctly. The GUI, the CLI, and
the Python API all follow the same rules.

.. _concepts-what-cadmetrics-measures:

What cadmetrics measures
------------------------

.. list-table::
   :header-rows: 1

   * - value
     - what it means
     - result column
   * - Volume
     - The volume enclosed by the model. Only available for closed (:ref:`watertight <glossary-watertight>`, with no holes or gaps) shapes.
     - ``volume``
   * - Surface area
     - The total area of all faces of the model, including the walls of closed cavities inside it.
     - ``surface_area``
   * - Base area
     - The area of the flat faces at the very rear of the model (the largest X position). It is ``0`` when the rear end is rounded. See :ref:`Base area <accuracy-base-area>`.
     - ``base_area``
   * - Projected area
     - The area of the model's silhouette when you look at it along one direction.
     - ``projected_area``
   * - Projected centroid
     - The center of that silhouette.
     - ``centroid_u``, ``centroid_v``, ``centroid_x/y/z``
   * - Bounds
     - The smallest and largest X, Y, and Z coordinates of the model.
     - ``x_min`` … ``z_max``
   * - Section area
     - The area of a cut through the model along the flow, for area-rule studies. See :doc:`Cross Sections and the Area Rule <sections>`.
     - separate section results

Projected area is the outline area only. Where parts of the model overlap in the view, that area
is counted once, which is what you want for drag-area screening.

Area values use the square of the output unit (for example m²) and volume uses its cube (m³).
See :doc:`Result Columns <results>` for every column.

.. _concepts-coordinate-system:

Coordinate system
-----------------

cadmetrics assumes the following axes for the model:

- **X**: aft (toward the rear)
- **Y**: right
- **Z**: up

The rear of the model is therefore at the largest X value, which is where the base area is
measured.

If your CAD model uses different axes, you do not need to change the CAD file. Use the axis map
to tell cadmetrics which of your axes is its X, Y, and Z:

- GUI: ``Model settings`` > ``Axis map``
- CLI: ``--axis-map`` (for example ``--axis-map x,-z,y``)
- Python: ``axis_map="x,-z,y"``

``x,-z,y`` means: cadmetrics X is your X, cadmetrics Y is your −Z, and cadmetrics Z is your Y. Each
of your axes must be used exactly once.

Projection direction
--------------------

Projected area depends on the direction you look from. With all angles at 0 you look along +X, so
you see the model from the front. The angles turn your viewing direction, not the model.

See :doc:`Attitude Angles <attitude>` for the ways to give the direction and which way each angle
turns.

.. _concepts-units:

Units
-----

- **Input unit** is the length unit of the model file. The default ``auto`` reads the unit from a
  STEP file and assumes meters for STL, because STL files do not store a unit.
- **Output unit** is the unit used for all results. The default is ``m``.

Supported units are ``m``, ``mm``, ``cm``, ``in``, and ``ft``.

STL files exported in millimeters are common. In that case, set the input unit to ``mm``; otherwise
the results are :ref:`off by large factors <troubleshooting-scale>`. For STEP files, keep ``auto``
unless you know the unit stored in the file is wrong: an explicit input unit reinterprets the
numbers in the file.

.. _concepts-step-and-stl-files:

STEP and STL files
------------------

- **STEP** files (``.step``, ``.stp``) hold exact CAD geometry. Volume, surface area, and base area are
  calculated from that exact geometry by default. Solids that overlap are merged first, so the
  overlap is counted once.
- **STL** files (ASCII and binary) hold a triangle mesh, so every value is calculated from the
  triangles. Parts are not merged: where they overlap, volume and surface area count the overlap
  twice, even within one file.

Projected area is always calculated from a triangle mesh, and overlaps are counted once for both
formats. For STEP files cadmetrics generates that mesh itself. The default mesh is tuned for speed;
use the precise setting for final numbers. See :doc:`Accuracy and Mesh Settings <accuracy>`.

.. _concepts-several-files-as-one-model:

Several files as one model
--------------------------

You can open several files at once. cadmetrics treats them as one combined model, for example a
fuselage, wings, and tail stored in separate files. All files must be the same format: STEP and STL
cannot be mixed. Overlaps between files are counted in the same way as overlaps within one file.

.. _concepts-step-components:

STEP components
---------------

A STEP file often contains several solid bodies, called components here. You can choose which of
them to include; :ref:`Common Tasks <common-tasks-step-components>` shows how. Components are numbered
from 1. With several files, numbering continues across files in the order you gave them.

There are two ways to treat the components you leave out:

- **Exclude** (default): they are simply left out.
- **Subtract**: they are cut away from the components you keep. Use this, for example, to remove
  a cavity or a mounting part from the main body.

Subtracting can create new faces where material was cut away. These
:ref:`newly exposed surfaces <glossary-newly-exposed-surface>` are not included in ``surface_area``
or ``base_area``. Their area is reported separately as ``newly_exposed_surface_area``, and the GUI
highlights them in orange.

What cadmetrics does not do
---------------------------

- It does not repair broken geometry. Fix open, self-intersecting, or otherwise invalid models in
  your CAD or mesh tool first.
- It measures one combined model at a time.
