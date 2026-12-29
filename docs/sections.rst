Cross Sections and the Area Rule
================================

cadmetrics can calculate how the cross-sectional area of a model changes from nose to tail. This
curve, the *area distribution* S(x), is what the transonic and supersonic area rules look at:
the smoother it is, the lower the wave drag. Use it to find where the area grows too quickly, for
example where the wing joins the fuselage, and to compare design changes.

.. image:: assets/section-area.svg
   :alt: A body with swept wings above its section area curve S(x)

The solid line is the area distribution of the model above it. The dashed line is the body alone:
the wing adds a bump between the two vertical lines.

.. _sections-what-is-calculated:

What is calculated
------------------

cadmetrics cuts the model with a series of equally spaced planes along the flow and measures the
area inside each cut. By default the flow runs along +X; see
:ref:`Flow direction <sections-flow-direction>` to cut relative to the cruise attitude instead.

- **Mach 1** (default): the planes are normal to the flow. This is the area distribution used by
  Whitcomb's transonic area rule.
- **Above Mach 1**: the planes lean back at the Mach angle μ = asin(1/M), as used by Jones'
  supersonic area rule. Leaning planes cut the model differently depending on which side they
  lean toward, so cadmetrics cuts them at several *roll angles* θ around the flow and gives one
  area distribution for each. θ = 0° leans toward +Y and θ = 90° toward +Z.

.. image:: assets/cutting-planes.svg
   :alt: Cutting planes at Mach 1 and above Mach 1, and the roll angle

Left and center: the model from above, with the cutting planes at Mach 1 and above Mach 1 (θ = 0°).
Right: the model from behind, with the direction the planes lean toward at a roll angle θ.

Every section area is the area of the cut seen along the flow, that is, projected onto the plane
normal to the flow. ``x`` is where the cutting plane crosses the flow axis through the model
origin. With the flow along +X and at Mach 1 this is simply the X position of the plane; above
Mach 1 it runs past the ends of the model, because tilted planes touch the model before and after
the axis does.

The first plane touches the front of the model and has zero area. The last plane gives the
section just in front of the rear end, so a flat base shows up as its full area.

On a closed mesh with consistent face directions, overlapping parts such as a wing passing
through a fuselage count once. If the mesh has gaps or some faces point the wrong way,
cadmetrics may treat an overlap as a hole and leave it out of the section area.

Run it
------

GUI
~~~

1. Open a model.
2. Click ``Sections`` at the top of the left panel.
3. On the ``Cutting planes`` tab, set ``Sections`` (the number of cutting planes) and ``Mach``, and
   ``Alpha`` and ``Beta`` if the sections should follow the cruise attitude. Above Mach 1, also set
   ``Roll angles``, and check ``Mirror-symmetric about XZ`` if the left and right halves of the model
   are mirror images.
4. Click ``Run``.

The results appear below the 3D view as a chart of area against x, with one line per roll angle.
Click a point, or a table row, to show that cutting plane and the outline of the section in the
3D view. The section with the largest area is selected when the calculation finishes.

- ``Area`` / ``Slope`` plots the section area or its slope dArea/dX against x (see
  :ref:`Area and slope <sections-area-and-slope>`).
- ``Terms`` plots how much each part of the slope adds to the wave drag (see
  :ref:`Wave drag by term <sections-wave-drag-by-term>`).
- Above Mach 1, ``Roll angles`` plots the wave drag of each roll angle, and ``Roll angle`` shows
  every roll angle or one of them (see :ref:`Roll angles above Mach 1 <sections-roll-angles-above-mach-1>`).
- ``Sears-Haack`` overlays the ideal body for comparison as a dashed line (see below). Against x,
  it needs a single line.

``Save CSV…`` saves every section, and ``Save Chart…`` saves the chart.

Switching back to ``Projected area`` keeps the section results, and the projected-area results are
kept while you work with sections.

CLI
~~~

.. code-block:: bash

   # 101 sections normal to X
   cadmetrics sections model.step --out sections.csv

   # Mach 1.6, 16 roll angles, left-right symmetric model
   cadmetrics sections model.step --mach 1.6 --thetas 16 --symmetric --out sections.csv

   # Relative to a cruise attitude of 3° angle of attack
   cadmetrics sections model.step --mach 1.6 --alpha 3 --symmetric --out sections.csv

A summary table is printed after the calculation. See :ref:`Using the CLI <cli-sections>`.

Python
~~~~~~

.. code-block:: python

   from cadmetrics import sections

   result = sections("model.step", mach=1.6, theta_count=16, symmetric=True)
   print(result.wave_drag_area, result.sears_haack_drag_area)
   for series in result.series:
       print(series.theta_deg, series.max_area, series.max_area_x)

See :ref:`Using Python <api-cross-sections>`.

.. _sections-settings:

Settings
--------

.. list-table::
   :header-rows: 1
   :widths: 20 15 17 10 38

   * - GUI
     - CLI
     - Python
     - default
     - meaning
   * - ``Sections``
     - ``--sections``
     - ``section_count``
     - 101
     - Number of cutting planes, 5 to 2001.
   * - ``Mach``
     - ``--mach``
     - ``mach``
     - 1
     - Mach number, 1 to 10.
   * - ``Alpha``
     - ``--alpha``
     - ``alpha_deg``
     - 0
     - Angle of attack of the flow in degrees.
   * - ``Beta``
     - ``--beta``
     - ``beta_deg``
     - 0
     - Sideslip angle of the flow in degrees.
   * - ``Roll angles``
     - ``--thetas``
     - ``theta_count``
     - 16
     - Equally spaced roll angles, 1 to 72.
   * - ``Mirror-symmetric about XZ``
     - ``--symmetric``
     - ``symmetric``
     - off
     - Cut one of each left-right pair.

``Roll angles`` (``--thetas`` / ``theta_count``) and ``Mirror-symmetric about XZ`` (``--symmetric`` /
``symmetric``) are used above Mach 1 only. The symmetric option is for models that are
mirror-symmetric about the XZ plane: it cuts only one of each left-right pair of roll angles and
counts it twice, and needs an even number of roll angles and Beta 0.

.. _sections-flow-direction:

Flow direction
~~~~~~~~~~~~~~

The area rule is about how the model's area is arranged *along the flow*, so the sections should
be cut relative to the flow at the condition you are designing for, usually cruise. ``Alpha`` and
``Beta`` give that flow direction with the same angles as the projected-area attitude
(:ref:`Attitude Angles <attitude-alpha-and-beta>`): the flow runs along
``(cos α cos β, −sin β, sin α cos β)``. Roll angles are measured around the flow, with θ = 90°
leaning toward the lift direction (normal to the flow, in the model's XZ plane).

What changes is mostly *where* the parts of the model meet the planes, not how big they are.
A part at height z above the axis moves by about z·sin α along the flow: at α = 3°, a fin tip 2 m
above the axis moves about 0.1 m. This matters most for tails, nacelles, and stores far above or
below the axis, and above Mach 1, where the Mach planes on the upper and lower sides lean
differently relative to the model.

Any angle can be used, but the area rule and the wave drag D/q assume that the flow runs nearly
along the body. If alpha or beta is more than 15° in either direction, cadmetrics warns that the results are only a rough
reference; real cruise angles are a few degrees.

A flat base that is normal to X is no longer normal to the flow, so its area tapers to zero over
the last few planes instead of appearing at the last plane.

Lift is not included. With lift, the supersonic area rule adds a term from the lift distribution
to each equivalent body, which cadmetrics cannot know from the geometry.

How many roll angles
~~~~~~~~~~~~~~~~~~~~

The roll angles are spaced evenly around the full circle, which makes their average very
accurate. **16** is enough for most aircraft. Slender bodies such as rockets need fewer (8). Wide
spans, high Mach numbers, or nacelles and fins far from the axis may need 24 to 36. To check, run
again with twice as many roll angles: if the mean wave drag hardly changes, you have enough.

With ``Mirror-symmetric about XZ``, 16 roll angles take 9 calculations instead of 16.

The number of sections usually matters more than the number of roll angles. Keep at least about
100 for wave drag.

.. _sections-reading-the-results:

Reading the results
-------------------

.. list-table::
   :header-rows: 1

   * - value
     - meaning
   * - Max area, at x
     - The largest section area, and where it is.
   * - ∫S dx
     - The area integrated along x. For a closed model it equals the model volume, so a large difference points to a problem, such as a hole in the mesh. A blunt nose or base makes it slightly smaller, because the area jumps between two planes there.
   * - Wave drag D/q
     - The zero-lift wave drag divided by the dynamic pressure, from slender-body theory, in the square of the output unit. Above Mach 1 it is averaged over the roll angles. Divide by a reference area to get a drag coefficient.
   * - Sears-Haack
     - The minimum-wave-drag slender body for the same length and volume with zero area at both ends. Its area curve is the dashed line in the chart, and its D/q is shown for comparison.

The :ref:`Sears-Haack <glossary-sears-haack-body>` reference assumes zero area at both ends; see
:ref:`Area Rule Background <area-rule-background-sears-haack-end-conditions>` if your model has a
flat base.

The wave drag is an estimate for comparing designs, not a prediction of the real drag:

- It comes from linear slender-body theory, which assumes a slender, smooth body. It is most
  reliable for long, pointed shapes.
- It assumes a pointed nose. If the model starts with a blunt face, cadmetrics warns that the
  value is not meaningful.
- At Mach 1 it is the limit of the supersonic theory, useful as an index of how smooth the area
  distribution is.
- Engine intakes are not handled: the air flowing through an intake should be subtracted from
  the area, and cadmetrics measures solid geometry only.
- Only the wave drag at zero lift is included; skin friction and lift-dependent drag are not.

.. _sections-area-and-slope:

Area and slope
~~~~~~~~~~~~~~

The wave drag comes from how the *slope* of the area curve changes, not from the area itself.
cadmetrics fits a smooth sum of sine waves to the slope dArea/dX along the body (see
:ref:`Area Rule Background <area-rule-background-sine-series-wave-drag-formula>` for the formula).
Short, sharp changes in slope add much more drag than gentle ones, which is why kinks and narrow
bumps in the area curve matter more than a smooth difference from the dashed Sears-Haack line.

``Slope`` shows this directly:

.. list-table::
   :header-rows: 1

   * - line
     - meaning
   * - Fitted (colored)
     - The sine series the wave drag is computed from. It is smooth and zero at both ends.
   * - Differences (gray)
     - dArea/dX from neighbouring sections, as in the ``area_slope`` column. It shows every step and some mesh noise, and it is cut off at the edges of the chart where it runs far beyond the fitted line.
   * - Sears-Haack (dashed)
     - The slope of the matching Sears-Haack body, a single smooth wave.

What to look for:

.. list-table::
   :header-rows: 1
   :widths: 26 38 36

   * - what you see
     - what it means
     - effect on the wave drag
   * - A **step** in the slope
     - A kink in the area curve, for example where a wing root starts.
     - Adds wave drag.
   * - A **sharp swing** up and down
     - A narrow bump, for example a canopy or a wing over a short stretch of the body.
     - Adds wave drag; spreading the bump out along x lowers it.
   * - A **spike** in the differences
     - A jump in the area, such as a flat front face.
     - The most expensive shape there is.
   * - Fitted line ripples around a step or spike
     - The sine series cannot follow a shape that sharp.
     - Depends on the number of sections, so compare runs with the same ``Sections``.
   * - Fitted line follows the dashed one closely
     - The slope already matches the Sears-Haack reference there.
     - Little left to gain.

.. _sections-wave-drag-by-term:

Wave drag by term
~~~~~~~~~~~~~~~~~

``Terms`` shows the wave drag of each term n of the sine series as a bar; the bars add up to D/q.
Above Mach 1 they are averaged over the roll angles, unless ``Roll angle`` picks one.

.. list-table::
   :header-rows: 1

   * - terms
     - come from
     - to reduce them
   * - n = 1
     - The base area at the rear end.
     - A smaller base.
   * - n = 2
     - The overall size: how much volume the length holds. A Sears-Haack body has this term only; its D/q is the dashed outline.
     - Less maximum area, or a longer body.
   * - higher n
     - The local shape: kinks, narrow bumps, and steps, the higher the sharper.
     - Smoothing the shape where the slope chart shows steps and swings.

When the n = 2 bar is close to the dashed outline and most of the drag sits in higher terms,
the overall size is fine and the local shape is what to work on. When n = 2 dominates, smoothing
gains little; the body has to get slimmer or longer.

The highest terms can only follow features a few sections wide. A bar that is tall at the last
terms usually means a step or sharp kink that the series cannot resolve.

.. _sections-roll-angles-above-mach-1:

Roll angles above Mach 1
~~~~~~~~~~~~~~~~~~~~~~~~

Above Mach 1 each roll angle is its own equivalent body, and the wave drag is their weighted
mean. ``Roll angles`` plots the D/q of each roll angle against θ, with the D/q of its Sears-Haack
body (dashed) and the mean (gray). Click a point to choose that roll angle and show its largest
section. ``Roll angle`` lists each roll angle with its D/q and its share of the mean, and marks the
largest share. Improve those roll angles first.

Choose one roll angle to chart its line alone. Its Sears-Haack body, which has that roll angle's
length, can then be overlaid in ``Area`` and ``Slope``, and ``Terms`` shows that roll angle alone.
Selecting a table row of another roll angle switches the chart to that roll angle.

See :ref:`Why roll angles differ above Mach 1 <area-rule-background-why-roll-angles-differ-above-mach-1>`
for why some roll angles produce sharper bumps than others.

.. _sections-result-columns:

Result columns
--------------

Section results have their own CSV columns, one row per cutting plane:

.. list-table::
   :header-rows: 1

   * - column
     - meaning
   * - ``mach``
     - Mach number.
   * - ``alpha_deg``, ``beta_deg``
     - Angle of attack and sideslip of the flow the sections are cut relative to.
   * - ``theta_deg``
     - Roll angle; empty at Mach 1.
   * - ``theta_weight``
     - Weight of this roll angle in the mean wave drag. The weights add up to 1.
   * - ``station``
     - Number of the cutting plane, from 1.
   * - ``x``
     - Where the plane crosses the flow axis through the origin.
   * - ``area``
     - Section area, projected onto the plane normal to the flow.
   * - ``area_slope``
     - How fast the area changes, dArea/dX, from the neighbouring sections.
   * - ``fitted_area_slope``
     - dArea/dX of the smooth sine series the wave drag is computed from.
   * - ``sears_haack_area``
     - Area of the matching Sears-Haack body at this x.
   * - ``sears_haack_area_slope``
     - dArea/dX of the matching Sears-Haack body.
   * - ``wave_drag_area``
     - Wave drag D/q of this roll angle.
   * - ``sears_haack_drag_area``
     - D/q of the matching Sears-Haack body.
   * - ``mean_wave_drag_area``
     - D/q averaged over all roll angles.
   * - ``open_section``
     - ``True`` when the plane crosses a hole in the mesh, so the area may be too small.

The file, unit, axis map, component, mesh, method, version, and warning columns mean the same as in
:doc:`Result Columns <results>`.

Tips
----

- Sections are cut through the triangle mesh, so the :doc:`mesh settings <accuracy>` affect them
  the same way they affect projected area.
- The X axis must run from nose to tail. If your model uses other axes, set the
  :ref:`axis map <concepts-coordinate-system>`. Use ``Alpha`` and ``Beta`` for the flow direction, not
  the axis map.
- If you see a warning about shells facing opposite ways or parts sharing edges, check that every
  part's faces point outward and repair the mesh in your CAD or mesh tool if needed. You can
  ignore the shared-edges warning when every part already faces outward.
- A mesh with holes gives sections that cannot be closed (``open_section`` is ``True``). Their area
  is too small, and cadmetrics warns about them. Repair the mesh in your CAD or mesh tool.
