cadmetrics
==========

``cadmetrics`` measures CAD models for aerodynamic and drag-area work. Give it an STL or STEP file
and it calculates the model's volume, surface area, base area, and projected area from any
direction, including sweeps over ranges of angles.

You can use it three ways: a desktop GUI, a command-line tool, and a Python library. All three give
the same results.

.. image:: assets/gui-main.png
   :alt: cadmetrics GUI showing a satellite STEP sweep

Features
--------

- Reads STL (ASCII and binary) and STEP (``.step``, ``.stp``) files
- Calculates volume, surface area, base area (the flat rear faces), and model bounds
- Calculates projected area (the silhouette area) for any direction, counting overlapping parts
  once, together with the silhouette's center
- Sweeps angle of attack / sideslip or roll / pitch ranges
- Calculates the cross-sectional area distribution for area-rule studies, including Mach planes,
  with a wave-drag estimate compared with the ideal Sears-Haack body
- Treats several files as one model, and lets you include, exclude, or subtract STEP components
- Shows the model and results in an interactive 3D view and chart
- Saves results as CSV, including the settings and cadmetrics version used

Before you start
----------------

- cadmetrics uses **X aft, Y right, Z up**. If your model uses other axes, set the axis map.
- STL files have no unit and are read as **meters** by default. Set the input unit to ``mm`` if
  your STL was exported in millimeters.
- Projected area is calculated from a triangle mesh. The default is tuned for speed; use the
  precise setting for final numbers.

:doc:`Key Concepts <concepts>` explains these in a few minutes.

Documentation
-------------

Start Here:

- :doc:`Getting Started <getting-started>`: install and run your first measurement
- :doc:`Key Concepts <concepts>`: what cadmetrics measures, axes, units, and components

Guides:

- :doc:`Using the GUI <gui>`
- :doc:`Using the CLI <cli>`
- :doc:`Using Python <api>`
- :doc:`Common Tasks <common-tasks>`: short recipes for everyday problems
- :doc:`Cross Sections and the Area Rule <sections>`

Reference:

- :doc:`Attitude Angles <attitude>`
- :doc:`Result Columns <results>`
- :doc:`Accuracy and Mesh Settings <accuracy>`
- :doc:`Area Rule Background <area-rule-background>`
- :doc:`Troubleshooting <troubleshooting>`
- :doc:`Sample Models <samples>`
- :doc:`Glossary <glossary>`

The documentation is available in English and Japanese. In the GUI, ``Help`` > ``Documentation`` opens
it offline; use the link at the top of each page to change languages (on a narrow screen, it is in the menu).

.. toctree::
   :hidden:
   :caption: Start Here

   getting-started
   concepts

.. toctree::
   :hidden:
   :caption: Guides

   gui
   cli
   api
   common-tasks
   sections

.. toctree::
   :hidden:
   :caption: Reference

   attitude
   results
   accuracy
   area-rule-background
   troubleshooting
   samples
   glossary
