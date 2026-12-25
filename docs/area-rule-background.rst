Area Rule Background
====================

This page collects the theory behind the wave-drag numbers and reference curves shown in
:doc:`Cross Sections and the Area Rule <sections>`. You do not need it to run a calculation, but it
helps explain how the numbers are defined and why different roll angles behave differently.

.. _area-rule-background-sine-series-wave-drag-formula:

Sine-series wave drag formula
-----------------------------

cadmetrics writes the area slope dArea/dX as a sum of sine waves along the body, where the n-th
wave has n half-waves over the body length L:

.. code-block:: text

   D/q = π/4 · Σ n·Aₙ²     with dArea/dX = Σ Aₙ sin(nφ) and x = L (1 − cos φ) / 2

The Sears-Haack body has only the n = 2 wave. Every other wave adds drag, and higher-n waves
(shorter features) are weighted by n, so they cost more than long ones.

.. _area-rule-background-sears-haack-end-conditions:

Sears-Haack end conditions
--------------------------

The Sears-Haack reference is the minimum-wave-drag body for a given length and volume *with zero area at both ends*. It is not a lower bound for a body with a nonzero base area: such a body has
different end conditions and can have a wave-drag ratio below 1 without a calculation error. For
example, the von Karman ogive has one eighth of the Sears-Haack D/q for the same length and volume
under this theory. Compare ratios as an optimality measure only when the end conditions match.

.. _area-rule-background-why-roll-angles-differ-above-mach-1:

Why roll angles differ above Mach 1
-----------------------------------

Above Mach 1, each Mach plane leans back at the Mach angle μ = asin(1/M), and the roll angle θ
decides which side it leans toward. Each roll angle cuts the model into a different equivalent
body with its own area distribution and wave drag.

For a wing that lies close to the XY plane, the planes that lean toward ±Z (θ = ±90°) cut the
wing almost as at Mach 1, so its area appears over a short stretch and the bump is sharpest. The
planes that lean toward ±Y (θ = 0° and 180°) cut the wing at an angle and spread its area along
x. Because sharper bumps cost more wave drag, these roll angles often differ most.
