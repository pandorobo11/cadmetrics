Glossary
========

Plain-language definitions of the terms used in cadmetrics, in alphabetical order.

Alpha (angle of attack)
-----------------------

The pitch-like aerodynamic angle between the flow (or viewing direction) and the model's X axis in
the XZ plane, in degrees. Positive alpha looks from below the model toward the top. See
:ref:`Attitude Angles <attitude-alpha-and-beta>`.

Angular deflection
------------------

The largest angle allowed between neighboring triangles when cadmetrics turns a curved STEP
surface into a triangle mesh, in radians. Smaller values give a finer mesh and slower
calculations. See :ref:`Mesh settings <accuracy-mesh-settings>`.

Area rule
---------

An aerodynamic principle stating that transonic and supersonic wave drag depends on how smoothly
a body's cross-sectional area changes from nose to tail along the flow. See
:doc:`Cross Sections and the Area Rule <sections>`.

Attitude
--------

The direction you look along when measuring projected area, given as ``alpha-beta``, ``roll-pitch``,
or a ``vector``. Attitude describes the viewing or flow direction, not a rotation of the model. See
:doc:`Attitude Angles <attitude>`.

Axis map
--------

A mapping (such as ``x,-z,y``) that tells cadmetrics which of your CAD model's axes correspond to
cadmetrics X (aft), Y (right), and Z (up). It lets you measure models with other conventions
without editing the CAD file. See :ref:`Coordinate system <concepts-coordinate-system>`.

Base area
---------

The area of the flat faces at the very rear of the model (the largest X coordinate), used for
base-drag estimates. Shapes with rounded rear ends have a base area of ``0``. See
:ref:`What cadmetrics measures <concepts-what-cadmetrics-measures>`.

Base tolerance
--------------

How close to the rear end (largest X) a face must lie to be counted as base area, given as a
fraction of the model's bounding-box diagonal (default ``1e-6``). See
:ref:`Base area <accuracy-base-area>`.

Beta (sideslip)
---------------

The sideways aerodynamic angle between the flow (or viewing direction) and the model's XZ plane,
in degrees. Positive beta looks from the right side (+Y) toward the left (−Y). See
:ref:`Attitude Angles <attitude-alpha-and-beta>`.

.. _glossary-boolean-union:

Boolean union
-------------

Merging several overlapping or touching solids into one combined solid so overlapping volume and
surface area are counted only once. cadmetrics performs a boolean union automatically for
multi-solid STEP inputs. See :ref:`Several solids and overlaps <accuracy-several-solids-and-overlaps>`.

Bounds
------

The smallest and largest X, Y, and Z coordinates of the model (``x_min`` through ``z_max``), reported
in the output unit. See :ref:`Result Columns <results-model-size-and-shape>`.

B-Rep
-----

Short for *boundary representation*, the exact mathematical surfaces and solids stored inside a
STEP file. By default, cadmetrics computes STEP volume, surface area, and base area directly from
the B-Rep. See :ref:`STEP and STL files <concepts-step-and-stl-files>`.

Centroid
--------

The geometric center of the 2D silhouette in a projected-area calculation. cadmetrics reports it
both on the projection plane (``centroid_u``, ``centroid_v``) and in 3D model coordinates
(``centroid_x``, ``centroid_y``, ``centroid_z``). See :ref:`Result Columns <results-projected-area>`.

Component (STEP)
----------------

An individual solid body inside a STEP file (or across several STEP files loaded together).
Components are numbered from 1 and can be included, excluded, or subtracted. See
:ref:`STEP components <concepts-step-components>`.

Cross section
-------------

A slice cut through the model by a plane along the flow, whose area is projected onto the plane
normal to the flow. A series of cross sections from nose to tail gives the area distribution used
by the area rule. See :doc:`Cross Sections and the Area Rule <sections>`.

Deflection (mesh deflection)
----------------------------

The largest gap allowed between a true curved STEP surface and the flat triangles of the
generated mesh, in the output unit. Smaller values give a finer mesh and more accurate projected
area. See :ref:`Mesh settings <accuracy-mesh-settings>`.

Input unit
----------

The length unit used to interpret the coordinates in the input file (``auto``, ``m``, ``mm``, ``cm``,
``in``, or ``ft``). With ``auto``, STEP files use their stored unit and STL files are read as meters.
See :ref:`Units <concepts-units>`.

Mach plane
----------

A cutting plane tilted back at the Mach angle μ = asin(1/M) relative to the flow, used for
cross-sectional area distributions above Mach 1. See
:ref:`Cross Sections and the Area Rule <sections-what-is-calculated>`.

.. _glossary-mesh:

Mesh
----

A surface made of flat triangles, either loaded directly from an STL file or generated from a
STEP file by tessellation. Projected area and cross sections are always calculated from a mesh.
See :doc:`Accuracy and Mesh Settings <accuracy>`.

.. _glossary-newly-exposed-surface:

Newly exposed surface
---------------------

New faces created where material was cut away in STEP subtract mode. They are excluded from
``surface_area`` and ``base_area``, reported separately as ``newly_exposed_surface_area``, and
highlighted in orange in the GUI. See :ref:`STEP components <concepts-step-components>`.

Output unit
-----------

The length unit used for all reported lengths (``m``, ``mm``, ``cm``, ``in``, or ``ft``; default ``m``).
Areas use the square of the output unit and volumes use its cube. See :ref:`Units <concepts-units>`.

Pitch
-----

In ``roll-pitch`` attitude mode, the angle in degrees that the projection direction tilts away from
+X. See :ref:`Roll and Pitch <attitude-roll-and-pitch>`.

Projected area
--------------

The area of the model's 2D silhouette when viewed along the projection direction. Parts that
overlap in the view are counted only once. See
:ref:`What cadmetrics measures <concepts-what-cadmetrics-measures>`.

Projection direction
--------------------

The unit vector ``d = (d_x, d_y, d_z)`` along which the model is viewed to compute its silhouette
and projected area. At zero angles it points along +X (looking from the front). See
:doc:`Attitude Angles <attitude>`.

Roll
----

In ``roll-pitch`` attitude mode, the angle in degrees around the X axis that sets which way the
pitch tilts (positive roll turns from +Z toward −Y). See
:ref:`Roll and Pitch <attitude-roll-and-pitch>`.

Roll angle θ (sections)
-----------------------

In supersonic cross-section calculations (above Mach 1), the angle around the flow direction
setting which side the Mach plane leans toward (``0°`` leans toward +Y, ``90°`` toward +Z). Wave drag
is averaged over all roll angles. See
:ref:`Roll angles above Mach 1 <sections-roll-angles-above-mach-1>`.

.. _glossary-sears-haack-body:

Sears-Haack body
----------------

The theoretical slender body with the lowest zero-lift wave drag for a given length and volume
when both ends have zero area. cadmetrics plots it as a dashed reference curve alongside your
model's section area. See :ref:`Area Rule Background <area-rule-background-sears-haack-end-conditions>`.

STEP
----

A standard CAD exchange format (``.step``, ``.stp``) that stores exact 3D geometry (B-Rep) and a
length unit. Requires ``cadmetrics[step]``. See :ref:`STEP and STL files <concepts-step-and-stl-files>`.

STL
---

A 3D mesh format (``.stl``, ASCII or binary) that stores a model as flat triangles without a length
unit. Supported by the base ``cadmetrics`` install. See
:ref:`STEP and STL files <concepts-step-and-stl-files>`.

Subtract mode
-------------

A STEP component mode (``subtract``, GUI ``Subtract unchecked``) that cuts unselected components away
from the selected components instead of simply leaving them out. See
:ref:`STEP components <concepts-step-components>`.

Sweep
-----

A calculation that evaluates projected area for every combination of two angle ranges (for
example, alpha and beta) in one run, up to 10,000 combinations. See
:ref:`Using the CLI <cli-sweep>` and :ref:`Using the GUI <gui-set-the-attitude>`.

.. _glossary-tessellation:

Tessellation
------------

The process of converting exact curved CAD surfaces from a STEP file into a triangle mesh for
projected-area, cross-section, and 3D display calculations. Controlled by mesh deflection and
angular deflection. See :ref:`Accuracy and Mesh Settings <accuracy-why-projected-area-depends-on-the-mesh>`.

.. _glossary-watertight:

Watertight
----------

A closed mesh or solid with no holes, gaps, or mismatched edges, so it encloses a well-defined
volume. Non-watertight models cannot report ``volume``. See
:ref:`Troubleshooting <troubleshooting-volume-surface-area-and-mesh>`.

Wave drag D/q
-------------

The estimated zero-lift wave drag divided by dynamic pressure, reported in the square of the
output unit (area). Divide D/q by a reference area to obtain a wave-drag coefficient. See
:ref:`Cross Sections and the Area Rule <sections-reading-the-results>`.
