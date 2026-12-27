# Geometry Internals

Implementation details behind the user-facing [Accuracy and Mesh Settings](../docs/accuracy.rst)
page. Keep user-visible behavior summarized there and the mechanisms here.

## STEP measurement backend

For STEP input (`cadmetrics[step]`, OCP/OpenCascade):

- volume uses `VolumePropertiesGK` after boolean-unioning multiple solids
- surface area uses the B-Rep model after boolean-unioning multiple solids
- base area uses B-Rep face area for exterior faces at cadmetrics-coordinate `Xmax`
- `--step-metrics mesh` instead calculates volume and surface area from the tessellated mesh after
  boolean union
- projected area always uses a tessellated mesh generated from the B-Rep
- component filters are applied to solids after loading and before boolean union

Before reporting STEP volume, cadmetrics validates that the shape contains valid closed solids
and no loose non-solid faces. Open, invalid, or surface-only STEP shapes report `volume=None` and
`is_watertight=False`; surface, base, and projected areas remain available when calculable.
OpenCascade's `BRepCheck_Analyzer.IsValid()` checks the entire shape including its
subshapes. Reuse that result only for an unchanged, accepted union. Check the final
shape after subtraction or adding non-solid faces. Shell closure and coverage of all
faces by solids are separate requirements even for a valid shape.

### STEP face areas

OpenCascade's default `SurfaceProperties` quadrature can overestimate a rational B-spline
ellipsoid's area by nearly 0.5%. Planes, cylinders, cones, spheres and tori still use that
routine. For shapes made entirely of these elementary surfaces, keep the whole-shape call so
the summation and rounding are unchanged. Mixed shapes, subtraction face sets and Xmax base
faces use the same per-face choice.

For other surfaces, `_surface_area.py` integrates the area density `J = |Su × Sv|` in the
surface's parameter space. By Green's theorem the area is the absolute value of the integral
of `(∫ from u0 to u of J(s, v) ds) dv` around the oriented trim curves, where `u0` is the
lower U bound. `BRepGProp_Face` supplies the unnormalized 3D normal. Traverse the boundary
of its forward face, including both seam sides, and apply each edge's orientation to the
2D curve derivative so inner wires subtract holes. This works without triangulation or
normalization at poles, including with `require_mesh=False`.

OCC can omit the part of a periodic 2D B-spline after its seam when computing both the
face bounds and the curve bounds. Make a nonperiodic copy of each such arc over the edge's
actual parameter range. Expand the face bounds to include its control points before asking
for surface knots. Reject a quadrature sample outside either parameter range beyond a
rounding allowance of 64 ulps at the scale of that axis (at least unit scale).

Use `GeomAbs_CN` continuity intervals from the restricted surface and 2D curve adaptors.
These include knots across periodic seams and expose the basis knots of spline offsets.
Split the inner integral at U knots. Split each trim curve at its own knots and at
intersections with horizontal V-knot lines. Linear interpolation suffices for lines.
For curved trims, include every crossing and both ends of each overlapping segment.

Count only the U and V spans within the face bounds. With at least 16 span pairs, start with
two Gauss-Legendre points per direction, then try three and five. Dense grids often converge
at these orders. Otherwise start with eight points. Beyond eight points, double the number of
subdivisions up to 16 per span.

Track each trim interval's contribution separately. Sum the absolute changes so errors on
different intervals cannot cancel. Stop when that sum is at most 2e-5 times the face area.
On each further pass, skip intervals whose combined estimated error costs at most half the
tolerance and retain their errors in the sum. This lets a few difficult patches receive more
samples without repeating the entire integral. The estimate does not bound the true error.

On dense grids two orders can miss the same narrow feature. Check for rough agreement
(1e-3 relative) with a separate grid of 16 points per direction spanning each entire edge
and U range. Use OCC's default integral for periodic or closed curves, periodic surfaces,
more than eight edges, or if the grid disagrees or exceeds the remaining budget.

If the two- and three-point rules agree but the independent check disagrees, try four points
on all intervals when twice the work so far still fits. Later orders already provide a
third sampling pattern. OCC's default can differ by 1.5% even on smooth fluted surfaces.
When the discrepancy exceeds 5%, try a finer independent grid with 512 points along U
and 16 per edge if the budget permits. Warn if all available checks still differ by more
than 5%. These checks never replace the refined area with a coarse estimate.

Limit quadrature to 500,000 evaluations per face and 16 million per model, shared across
base, retained and newly exposed faces. Trim intervals and curved-edge intersection queries
also count against this budget. If refinement fails or reaches a limit,
warn once and keep the last complete positive finite estimate. Use `SurfaceProperties` if no
pass completed, including for faces reached after the model budget runs out.

### STEP units

OpenCascade is kept in its standard millimetre system regardless of the input unit, because its
geometric tolerances are expressed in kernel coordinates and become unreliable for very small
models if the kernel itself is switched to metres or feet. Coordinates are scaled to the requested
input unit afterwards. An explicit `--unit` for a STEP file reinterprets the file's numbers in that
unit instead of the declared one.

Multi-file STEP input loads every file's solids into one compound before the same union step. With
`--unit auto`, all detected units must match; otherwise loading fails.

## Mesh volume and surface area

The metric mesh is welded in input coordinates (kernel millimetres for STEP). Welding can
collapse an edge at a sphere pole. Triangles with repeated vertex indices contribute zero
area and are omitted from the topology and volume checks. The model mesh keeps its original
indices for display, projection and sectioning. A mesh with no remaining triangles is
not watertight, even when loaded alongside a closed part.

STL assemblies sum the individual files' surface areas and, when all volumes are available,
their volumes. Closed parts remain closed even if welding across files would create
non-manifold edges. For open parts the combined mesh is still checked for watertightness in
input units. Even if it closes, missing component volumes leave the assembly volume unset.

For a closed, consistently wound mesh, group faces connected by shared edges. The
component labelling routine also serves section preparation, which connects vertices
instead. Label each component by its smallest index and sort stably, so both shell
order and the face order within each shell match the original traversal. The first
face determines the volume reference point and one of the containment probes.
For opposing orientations, compute each shell's bounds once and compare one potential
parent at a time against all child boxes. Only strictly enclosed boxes need solid-angle
tests. Record confirmed parents and reject ambiguous nesting when a child's parents
do not enclose one another.

## Base area

`base_area` is the sum of exterior face areas whose coordinates lie on `Xmax` after applying the
axis map. Faces count when they are within `max(bounding-box diagonal * base_tolerance, 1e-12)`
of `Xmax` in the output length unit. Curved bodies that only touch `Xmax` at a point or line
report `0` with a warning. STL input approximates the same definition by summing triangle faces on
the `Xmax` plane. If the exact B-Rep base-area calculation fails, a tessellated mesh fallback is
used with a warning.

For STEP, compute the selected shape's optimal bounds once. Use the unrounded kernel
coordinates for the diagonal, mesh deflection and base target, before scaling and
cleaning the reported bounds. A loose `BRepBndLib.Add` box without triangulation can
exclude a face entirely outside the base band. For every remaining face, including
when the loose box fails, check both optimal bounds against the target.

On closed solids only faces whose outward normal has a positive X component count.
This excludes the front of a thin plate and the risers of nearby steps. For valid STEP
solids, OpenCascade supplies the oriented face normal at the centre of the face's parameter
bounds. This single normal may be unrepresentative if an unusually wide tolerance includes
an entire curved face, such as a cylinder wrapping through 360 degrees.

The viewer and mesh measurements share a triangle mask. When any candidate lies off the
Xmax plane, exact vertex welding and shared edges identify the shells. Each shell's signed
volume and nesting depth give the outward direction, including reversed solids and cavities.
As for volume and sections, shells that all face the same way are solids even when nested.
Shells touching at just a vertex remain separate. Open or inconsistently wound meshes and
meshes with unresolved shell orientation keep the position-only test.

In STEP `subtract` mode, surfaces newly exposed by subtraction are excluded from `base_area`. The
Xmax position still comes from the final subtracted shape; if all faces at that position are newly
exposed, `base_area` is `0` and cadmetrics does not search inward for another plane. If
OpenCascade cannot provide usable face history, `surface_area` (or `base_area`) is left unset with
a warning instead of silently including generated faces.

## Boolean union checks

OpenCascade's general fuse can return a shape that passes its own validity checks but has a
badly wrong volume. This is known to happen where curved solids touch tangentially, for example
a torus resting against a cylinder. cadmetrics guards the union in two ways:

- The fuse runs with an absolute fuzzy tolerance of `1e-5` mm (in the kernel's millimetre units),
  which handles these near-coincidences. Gaps and overlaps smaller than this between solids may be
  treated as touching. The tolerance does not grow with the model size, so adding a distant part
  does not close real gaps between nearby parts.
- The result must pass OpenCascade's shape validity check and is then compared with the input
  solids at a few points per solid. Each solid contributes up to two points that its own classifier
  puts inside it. They are found along lines through points on its faces, so thin walls are
  sampled too. The union is rejected if it loses all of a solid's interior points, or if no
  interior point can be found for a solid. Each solid also contributes four random points in its
  bounding box, compared against all inputs, and more than 1% disagreement overall rejects the
  union. If either check fails or cannot run, the union is retried once with `1e-4` mm. If that
  also fails, the solids are measured without the union, with a "Could not boolean-union" warning:
  volume and surface area may then double-count overlaps. In `subtract` mode the load fails
  instead.

The check is probabilistic. Each solid is probed at only a few points, so the check reliably
catches a solid that disappears from the union and large misclassified regions, but it cannot prove
the union is exact. A solid that is only partly lost, small misclassified regions, or a
surface-area-only change such as faces wrongly merged across a gap below the fuzzy tolerance can
pass. It does not bound the measurement error.

## Projected area numerics

Positive projected polygons are retained without an absolute area cutoff, including areas
below `1e-15` in the output area unit. Degenerate projections report zero area and no centroid.
Angles that are exact multiples of 90 degrees use exact sine/cosine values, so axis-aligned
edge-on projections agree with equivalent explicit direction vectors. Nearby angles and small
nonzero vector components are not snapped to an axis; their positive projected areas are kept.
This does not remove floating-point precision limits or change STL import's vertex merging,
which can collapse very small features before projection.

### Contours and winding

`_prepare_projection` welds vertices by exact coordinates, removes triangles with repeated
corners and indexes each triangle's three edges. Each edge has a canonical direction from
the lower vertex index to the higher one. A sweep shares the read-only arrays across its
workers. A standalone call prepares its own mesh. For small models far from the origin,
projection uses local 3D coordinates and adds the projected offset back to the centroid.

For each direction, orient every non-degenerate projected triangle counterclockwise.
`bincount` sums signed uses of each edge. Opposite traversals cancel. The remaining
segments carry integer multiplicities, including when separate layers overlap. This
works for open meshes and flipped faces because the winding of each projected triangle
is one inside it and zero outside. Their sum counts the layers at any off-edge point.

Use `shapely.union_all` on the lines to split them at intersections with OverlayNG,
then `polygonize` to build cells. Avoid `shapely.node` here. GEOS's iterative noder
can spend minutes and gigabytes repeatedly splitting almost coincident edges, such
as the end rings of a tilted tube seen edge-on. A check after noding cannot stop it.
OverlayNG can still return incorrect linework, so check both attempts below.

Sample one interior point per cell and count signed ray crossings. Sum the areas and
first moments of cells with positive winding once each. For large arrangements, sort
the rays by height and consider only rays in each segment's half-open height interval.
Switch to vertical rays if that reduces a large candidate count. Process at most
131,072 pairs per batch.

Above 128 segments, combine coincident projections before noding. A grid of long
crossing bars can produce quadratically many cells. Estimate that cost by multiplying
the total absolute spans along each axis, each divided by the corresponding view
extent. Above 1.5 times the larger of the triangle and segment counts, go directly
to the checked triangle union. This empirical cutoff avoids building large
arrangements on regular grids and nearly edge-on perforated sheets.
Clustering or parallel edges can make the estimate inaccurate.

### Contour checks

- An edge-on face can project to a sliver with a noisy winding sign. To avoid
  generating thousands of spurious intersections, omit triangles with area at most
  twice machine epsilon times the summed unsigned triangle area from the contour
  only. Keep all triangles in the reference integrals and available for fallback.
- A representative must lie strictly inside its cell and farther from the boundary
  than eight machine epsilons times the largest absolute contour coordinate, or one
  grid cell on retry, whichever is larger. Points in one-ulp strips can round onto
  an edge and give compensating winding errors. The combined area of omitted
  triangles and uncertain cells must be at most `1e-12` of the resulting silhouette
  area. The remaining cells must be valid and their windings nonnegative.
- Weight each cell by its winding. Its contribution now includes every layer, so the
  summed area and first moments must agree with those of the original projected
  triangles. The area allowance is `1e-11` times their total unsigned area. For moments
  multiply that allowance by the coordinate scale, since a moment can be nearly zero
  by cancellation. This leaves room for rounded intersections, summation and the
  retry grid while remaining two orders below the `1e-9` comparison target.

On failure or a GEOS exception, centre the contour and retry the line union with
`grid_size` set to `2**-44` times its largest half-extent. This snaps intersections
as well as endpoints. Cast rays against the original centred edges because rounding
them can reverse a thin triangle. Repeat the checks against the original triangle
integrals. These checks cannot prove correctness. Errors can cancel, and heavily
overlapping layers can make the total triangle area much larger than the silhouette.
If neither attempt passes, use the checked triangle union.

### Checked triangle union

For this fallback alone, if the original directed edges balance, triangles of either
projected winding cover the silhouette. Use the smaller side when available.

Nearly coincident edges can make GEOS return an invalid MultiPolygon with nested shells.
The shells cover the right points but count their overlap twice. After each
`shapely.union_all`, `_union_polygons` checks validity first. Even a valid outline can lose
or gain area, so it then checks coverage in both directions.

- The outline must cover 13 points per triangle. Test the centroid and the points a quarter
  of the way from it to each vertex to detect spurious holes. Also sample near the midpoint
  and both ends of each edge to detect missing strips and corners. These probes sit slightly
  inside the triangle to avoid testing points on a rounded boundary.
- Inside the outline, the centres of a 10 by 10 grid over its bounds must fall on input
  triangles. An STRtree indexes the triangles for these queries. For disjoint parts or an
  empty sample, also try an interior point per part.

The distance allowance is eight times machine epsilon times the maximum of the outline's
width, height and absolute bound coordinates. This accounts for intersections rounding to
the precision of coordinates far from the origin. A snapped retry adds two grid cells
because successive overlays can move a boundary more than once. If a probe rounds outside
its own triangle, its distance from that triangle is also allowed. Snapping can erase
isolated slivers. The sum of the areas of all triangles with unexplained misses must be
at most `1e-12` of the outline area.
This limit applies only to the check. No small triangles are discarded from the union.

A failed check or GEOS exception triggers snap-rounding in coordinates centred on the
projected bounds. Grid sizes are `2**-44` and then `2**-34` times the largest half-extent.
Each retry is checked against the unsnapped triangles and measured in the centred frame.
Only the centroid is translated back. Translating the outline itself can round distinct
vertices to the same coordinate and invalidate a good result far from the origin.
If snapping erases the whole outline or no attempt passes, projection raises
`ProjectionUnionError`. Sampling can miss errors between probes and does not bound the
error in the final area or centroid.

The 3D centroid marker (`centroid_x/y/z`) is the projected 2D centroid placed on the projection
plane through the model center.

## Cross sections

`cadmetrics.sections` cuts the same triangle mesh that projected area uses. The user-facing
description is in [Cross Sections and the Area Rule](../docs/sections.rst).

### Cutting planes

Everything below works in wind axes. `prepare_section_mesh` rotates the vertices with
`wind_axes(alpha, beta)`, which is `orientation.rotation_matrix` for roll 0: its first row is the
projection direction for the same alpha and beta, its third row the lift direction. Rotating
before welding is safe because equal input coordinates rotate to equal output coordinates, and a
rotation keeps areas and face orientation. Outlines are rotated back with `q @ axes`. With both
angles at 0 the vertices are used as they are, so results are bit-identical to the unrotated
code. Mirror symmetry about XZ survives a rotation about Y, so `symmetric` needs only beta = 0.

The planes are `n . p = x0` with `n = (1, -beta cos(theta), -beta sin(theta))` and
`beta = sqrt(M^2 - 1)`, so `x0` is where a plane crosses the X axis and Mach 1 gives planes normal
to X. A section's area is measured in YZ coordinates, which is the oblique cut projected along X
as Jones' supersonic area rule requires. Projection along X is a shear with unit Jacobian, so the
integral of every roll angle's S(x0) equals the model volume; the tests use that as a check.

The planes are spaced evenly from the smallest to the largest `n . p` on the mesh. A vertex
exactly on a plane counts as lying past it, which is symbolic perturbation of the plane toward
smaller `x0`. Every crossed triangle then has exactly one lone vertex and cuts exactly two edges,
coplanar faces are never cut, the first plane is empty, and the last plane gives the section just
in front of a flat base.

### Building a section

Vertices are welded by exact coordinates first (OCC's per-face triangulations share identical
boundary coordinates, as the projection edge table also relies on). Each crossing
point is computed from its edge with the edge's vertices in a fixed order, so both neighbouring
triangles produce bit-identical points. Count forward and backward uses of each indexed edge
to check that every directed edge has a matching reverse.

For all planes of one roll angle at once, the code finds each triangle's range of crossed planes
with `searchsorted` on the per-face minimum and maximum, and expands them into (face, plane)
pairs. Each pair gives one segment between the crossing points on the two cut edges, oriented
from the triangle's winding: from the edge after the lone vertex to the edge before it when the
lone vertex lies past the plane, the other way otherwise. For a closed mesh with outward
counter-clockwise faces, that runs the section boundary counter-clockwise around +X.

Consistent winding inside each shell does not make separate shells face the same way: a
multi-file STL can combine an outward part with an inside-out one. `_orient_shells` finds the
shells (connected vertex components, by root hooking and pointer jumping in NumPy) and their
signed volumes. When the signs are mixed it takes each shell's nesting depth from
`_mesh_io._shell_depths`, the same rule the STL volume uses: an even depth is a solid, an odd
depth a cavity. Shells whose sign disagrees with their depth are turned around, so outward
solids, inside-out solids, and cavities all fill correctly. When the nesting is unclear
(shells that cross, a zero-volume shell), the mesh is filled by even-odd parity with a warning
instead, so an inside-out part is not dropped as a whole. Parts that touch along shared edges
(or repeat each other) are one vertex component, so their signed volumes cancel and an
inside-out part among them cannot be turned around. Telling such parts apart would need the
source shells before welding, so instead any edge used by more than two faces sets
`shared_edges` and a warning.

For a closed, oriented mesh without shared edges, each crossed edge has one incoming
and one outgoing segment. Follow the edge IDs to trace rings, even when several edges
meet at the same point on the plane. Build a polygon per ring without holes. If the
resulting polygon or multipolygon is valid, the rings are simple and their interiors
are disjoint. In that case sum only the areas of rings running counter-clockwise after
the orientation correction. This is exactly the region with winding at least one.
When returning the outline, remove consecutive duplicate points at mesh vertices.
Rings that share a border, cross or nest fail the validity test. Very thin rings also
take the general path to keep the original summation order when cancellation matters.

For the general path, node the traced rings with `shapely.union_all` and split the linework
into faces with `polygonize_full`. Use the original segments if tracing was unavailable
or if coordinate rounding times boundary length exceeds 1e-12 of the signed area.
If the rounding margin at the first point exceeds 1e-12 of the section's span relative
to that point, centre the closed section before the first overlay as well.

- On closed, oriented meshes, count signed ray crossings at an interior point of each
  face. Batch the rays to test about 131,072 ray and edge pairs at a time, with a
  minimum of one ray. Fill faces with winding at least one after correcting for
  orientation. Overlapping bodies count once and cavity walls subtract the enclosed
  region.
- Otherwise, use the even-odd crossing count against the closed linework, with GEOS's
  dangles and cut edges removed. Sections with loose ends are flagged `open_section`
  and counted in a warning. If parity excludes any polygonized region, it may be an
  overlap or a cavity. The result warns about omitted overlaps once, including in the
  open-section warning when applicable.

Use a face centroid for winding only if it lies strictly inside the face and farther
from its boundary than the rounding margin. That margin is eight times machine epsilon
times the largest absolute coordinate, or one grid step if larger. If the centroid
fails, try `point_on_surface`. If that also fails, because its horizontal search line
crossed a narrow neck, triangulate the face's vertices and take the triangle centre
farthest from the boundary. Skip faces without a reliable probe only if their combined
area is at most 1e-9 of the total face area, plus one grid step times boundary length on
a snapped retry. Slivers between nearly coincident parts need this allowance.

For closed meshes, check the sum of each face area times its winding against the signed
shoelace sum of the segments. Allow 1e-11 of the larger of the absolute signed area and
the sum of the absolute weighted areas, plus the rounding margin times the sum of the
absolute coordinate differences along the boundary, plus the skipped area times one more
than the largest winding. Equal areas can hide opposite winding errors. Also compare the
first moments of the weighted faces and the signed triangles formed by joining each
segment to the first point. Measure both moments from that point and multiply the area
tolerance by the largest coordinate displacement.

If the check still fails or GEOS cannot node the lines, centre the section and retry
with the original segments on a binary grid of 256 ulps of the half-extent. Snap only
the overlay, allow one grid step of boundary movement, and translate any requested
outline back. If the retry fails, return the absolute signed area and warn that
overlaps were not removed.

### Wave drag

`wave_drag_area` uses von Karman's slender-body formula in Fourier form: with
`x = L (1 - cos phi) / 2` and `S'(x) = sum A_n sin(n phi)`, `D/q = pi/4 sum n A_n^2`. The
coefficients are fitted to S(x) by least squares using the integrated basis, so S itself is
fitted and no numerical derivative is taken. The basis forces S(0) = 0 and zero slope at both
ends but allows a base area (A_1). The series is truncated at `min(30, (N - 1) / 4)` terms:
term n is weighted by n, so the truncation is what keeps tessellation noise out of the result.
A Sears-Haack body sampled on 101 stations reproduces `128 V^2 / (pi L^4)` to about 1e-5, and a
128-segment revolved Sears-Haack mesh to about 1e-3.

A nose whose second plane already has a quarter of the largest area is reported as blunt,
because the formula assumes a pointed nose.

## Tessellation

The `auto` linear deflection uses the actual STEP bounding-box diagonal, even when every model
dimension is smaller than one input unit. The value is expressed in the selected output length
unit and only the final deflection is floored at `1e-9`. Angular deflection is an angular
tolerance and is not scaled with model size.

With `--angular-deflection auto`, the angle follows the selected preset, and is `0.3` when
`--mesh-deflection` is an explicit number. `auto-fast` is accepted as an alias for `auto`.

### Speed and accuracy benchmark

Projection time depends on both triangle count and contour complexity. In the reference benchmark
below, the angular limit, not the linear one, set the triangle count: changing only the linear
factor from `1e-4` to `1e-3` did not change it. This is an observation for that model, not a rule
for every curved surface, but it is why the default preset mainly relaxes the angle.

Reference measurements on a synthetic 64-part curved assembly, per projection direction, against
a fine reference mesh. They describe that model and those conditions only; they are not a general
error bound:

| angular deflection | triangles | projected-area error |
|---:|---:|---:|
| `0.1` (`auto-precise`) | about 800k | about 0.04% |
| `0.3` (`auto`) | 100k to 160k | 0.2% to 0.4% |
| `0.5` | about 40k | about 1% |

The error comes from approximating curved surfaces and edges with chords, and its sign depends on
the shape and attitude. In the benchmark above, and for a convex solid such as a sphere, the chords
cut inside the outline and projected area is underestimated. Around a curved hole the chords cut
into the opening instead, so the material's projected area is overestimated: for a 10 x 10 x 1 mm
plate with a 4 mm radius through hole viewed along the hole axis, `auto-precise` reported
`+0.024%` and `auto` `+0.24%` against the exact `100 - 16π` mm².

Earlier versions used diagonal * `1e-4` and `0.1` rad for `auto`; that preset is now
`auto-precise`. On the user's own production models, the largest projected-area difference
observed between the new and the old `auto` was `0.12%`.

### STEP B-Rep vs mesh volume and surface area

Representative local comparisons of `--step-metrics mesh` against B-Rep values:

| sample | mesh deflection | volume difference | surface-area difference |
|---|---:|---:|---:|
| cube / box / frame | `auto` to coarse explicit values | about `0%` | about `0%` |
| `sphere_r1` | `D*1e-4` (`auto-precise`) | `-0.0507%` | `-0.0272%` |
| `sphere_r1` | `D*3e-5` | `-0.0153%` | `-0.0083%` |
| `sphere_r1` | `D*1e-5` | `-0.0051%` | `-0.0028%` |
| `cylinder_x_r1_l2` | `D*1e-4` (`auto-precise`) | `-0.0230%` | `-0.0115%` |
| `cylinder_x_r1_l2` | `D*3e-5` | `-0.0069%` | `-0.0034%` |
| `satellite` | `D*1e-4` (`auto-precise`) | `-0.0379%` | `-0.0148%` |
| `satellite` | `D*3e-5` | `-0.0130%` | `-0.0052%` |

## When tessellation runs

Large STEP files with curved faces can spend most of their load time in tessellation, so
cadmetrics avoids it when B-Rep values are enough. `measure` and CLI `inspect` skip STEP mesh
generation with `--step-metrics brep`; volume, surface area, base area, and coordinate bounds then
come from the B-Rep shape, and `inspect` reports `0` vertices and faces.

Mesh generation is still required for:

- `project` and `sweep`, because projected area is mesh-based
- `--step-metrics mesh`
- GUI model display
- the rare exact base-area fallback

The GUI reuses the loaded display model for `Run Sweep`, so it does not reload and tessellate the
same model again. The GUI's component preview meshes are tessellated once at load from copies of
the components, much more coarsely than the measurement mesh (about a twentieth of the triangles
on curved parts). They are never used for measurements and their time is not included in
`load_elapsed_sec`.

## Benchmarks

### Contour projection compared with checked triangle union

Wall time in milliseconds on macOS arm64, Python 3.12.12, Shapely 2.1.2 and GEOS
3.13.1, compared with `872a9d0`. Both columns include projection setup, excluding model
loading. A single `projected_metrics` call used alpha 13°, beta 7°. The `sweep_model`
columns cover all eight directions together with eight workers, alpha 13° through 62°
in 7° steps and beta 7°. Times are medians of 15 runs for the cube and three for the
satellite and sphere. Other rows are single runs. These timings are machine-specific.

| Model | Triangles | Single, union | Single, contour | Sweep, union | Sweep, contour |
|---|---:|---:|---:|---:|---:|
| Unit cube STL | 12 | 0.157 | 0.150 | 2.80 | 2.48 |
| Satellite STEP | 358 | 1.11 | 0.429 | 7.80 | 3.74 |
| Sphere STEP, precise | 29,086 | 134 | 8.17 | 285 | 14.6 |
| Torus STEP, precise | 46,872 | 270 | 17.3 | 490 | 31.4 |
| 16-part STEP assembly | 27,141 | 172 | 12.7 | 331 | 35.0 |
| 64-part STEP assembly, precise | 810,825 | 14,945 | 345 | 25,886 | 623 |
| Open plate, 1,600 square holes | 9,922 | 136 | 29.3 | 249 | 101 |
| 50 × 100 separate unit cubes | 60,000 | 531 | 105 | 1,063 | 405 |

The plate uses an 81 × 81 grid of unit squares in YZ, omitting squares with two odd
indices. The boxes have centre spacing 3 in Y and Z. For the 64-part assembly,
process peak RSS including STEP loading was 1,929 MiB with union and 1,280 MiB with
contours after one direction, then 6,887 MiB and 2,032 MiB after the sweep.
For many separate contours, line overlay can use more memory. Peak RSS during the
eight-worker sweep rose from 489 to 632 MiB on the boxes and from 158 to 198 MiB
on the perforated plate.

### Benchmark scripts

Projection performance can be measured reproducibly from a checkout with:

```bash
uv run python scripts/benchmark_projection.py samples/satellite/satellite.step
```

The JSON result includes mesh vertex/triangle counts, median and minimum duration, peak Python
memory observed by `tracemalloc`, and projected area. `scripts/benchmark_step_load.py` measures
STEP loading.
