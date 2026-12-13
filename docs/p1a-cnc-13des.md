# P1a: the CNC checks the mesh can answer (13 Dec 2026)

Scope: `physics/dfm_part.py` and the `dfm_part` solver (POST /dfm/part). Three of the four P1a questions were
already answered by measurement: the minimum wall from the real geometry (exact ray cast, v0.39.1) and the hole
diameters against the DIN 338 / ISO 235 drill series (`drill_size`). This adds the two that were still
`not_checked`: undercuts / 3-axis tool access, and the inside corner radius. The fourth, the depth-to-radius ratio
of a pocket, is not added; the reason is below.

## What changed

* `dfm_part.tool_access6(tri)`: tool access from the six directions a mill can hold a part in (+Z, -Z, +X, -X,
  +Y, -Y). A face is reachable from an axis when it does not look away from that axis and a ray from it along the
  axis leaves the part. A face **no** axis reaches is a true undercut and fails; a face another axis reaches means
  the part needs a setup, not a redesign. The fewest axes that reach every face (greedy, largest area first) is
  reported as the setup count, with a note that it is a line-of-sight count: the cutter length is the reach row.
  A caller that declares `tool_axis` gets that single setup judged instead, as before.
* `dfm_part.tool_access(tri, axis=(0,0,1))`: an undercut for one fixed tool axis, measured two ways.
  * A face that looks **away** from the tool axis (a downward face for +Z) has to be cut from the other side.
  * A face with **material directly above it** is blocked: a ray from the face along the axis hits the part again.
  * The face that rests on the table is the setup face and is exempt; it is not an undercut.
  * Every triangle is tested on a small mesh; above 8000 triangles an area-weighted sample is tested and its size
    is reported. The result carries the area, the fraction of the surface, the two face counts (away / blocked),
    the worst blocked distance and the point.
* `dfm_part.concave_folds(tri)`: an inside corner is an edge whose two triangles fold **toward** each other. The
  neighbour's far vertex on the outward side of the first triangle's plane is the test; the fold angle is the angle
  between the two face normals.
* `dfm_part.inside_corner_radius(tri, tool_radius_mm)`:
  * a single crease of **60 deg or more** is a sharp corner, measured as `R0`, and the row is `warn` with the tool
    radius it cannot be cut by;
  * a smaller fold means the corner is already rounded or faceted, and then the radius cannot be separated from the
    facet size at the mesh's own tolerance, so the row is `not_checked` and says so;
  * no concave fold at all means the part has no inside corner: `not_checked` with that reason.
* `dfm_part.pocket_reach(tri, axis)`: how far the tool must reach. Every up-facing surface below the top plane is
  ray-cast down from above; the distance to the first surface the ray meets is that surface's depth below the top
  face, and the deepest one is the reach. A plate whose only up-facing surface is its top face has no reach and
  reports no depth. The check compares reach / cutter diameter with 4 (see the numbers table).
* When a row is a `warn`, the solver's panel check carries `status: not_checked` (value and limit visible, no
  PASS or FAIL), so a guideline never turns the verdict into FAIL.
* `dfm_part.winding(tri)`: a mesh whose two faces traverse a shared edge the same way is not wound consistently.
  A normal there does not say which side the material is on, so both checks are `not_checked` and name the count.
  A mesh that cannot be read is never a failure.
* `measure()` returns `tool_access`, `pocket_reach` and `winding` beside `wall`, and the `dfm_part` solver (1.2.0) accepts
  `tool_axis` and `tool_radius_mm`. The tool axis defaults to `[0, 0, 1]`.

## Numbers and sources

| number | value | source |
|---|---|---|
| face counts as an undercut | a face more than ~1.1 deg off perpendicular to the axis (n.b < -0.02) | geometric definition of a 3-axis setup |
| undercut fraction that fails a part | 0.1 % of the surface | tolerance in this code, so one stray facet is not a red part |
| sharp inside corner | fold >= 60 deg in a single crease | measured fold; a 45 deg chamfer is not called sharp |
| smallest inside corner a cutter leaves | the cutter radius (default 3 mm) | machining guideline, `dfm_rules.INSIDE_CORNER_SOURCE`, source **not verified** |
| drill series | DIN 338:2006-09 / ISO 235 | unchanged from before (P1a `drill_size`) |
| pocket depth / cutter diameter | usual <= 4 | shop practice for a standard end mill, quoted by published machining design guides (SSG Manufacturing: depth-to-diameter "usual <= 4"; NexGen Tooling: beyond 4 x diameter a necked tool is used). A guideline, so it **warns** |

Two verdicts follow from the tables above, and they are different on purpose:

* A **true** undercut (no axis of the six reaches the face) is a **fail**: no setup can cut it, so the fix is a
  redesign. A face that another axis reaches is only another setup, and the row says so.
* The setup count is `not_checked` with a value: it is a count of directions, not a verdict.
* A sharp inside corner is a **warn**: a round cutter leaves a radius, but the 3 mm figure comes from a guideline
  whose source is not verified, so it may not fail a part.

## Measured on real fixtures (tests)

| fixture | undercut | inside corner |
|---|---|---|
| 20 x 20 x 2 plate | pass, fraction 0.0 | `not_checked`: no concave fold |
| 80 x 60 x 60 L-bracket, 5 mm walls | pass, fraction 0.0 | `warn`, R0, fold 90 deg at (5, *, 5) |
| 60 x 40 C-bracket, opening down | pass from +Y, 1 setup by line of sight (from +Z alone: **fail**, 32.4 %) | `warn`, R0, fold 90 deg |
| 20 mm box shut inside a 40 mm box | **fail**: a true undercut, no axis reaches the inner walls | - |
| L-bracket with an R10 inside fillet (8 facets) | pass | `not_checked`, sharpest fold 11.25 deg |
| one triangle of a plate turned inside out | `not_checked`: 3 of 18 shared edges wound the same way | `not_checked`: same reason |

The C-bracket is the case the rule is for: its top arm's underside faces down, and the material of the arm is
directly above the notch floor. A second setup (or a design change) is the fix, and the message says so.

## What is not checked, and why

* **The pocket itself is not recognised.** The reach is measured per surface (how far down the tool goes at that
  point), not by naming a pocket, its walls and its opening. A step and a pocket give the same measurement, which
  is what the cutter sees.
* **The radius of an already rounded corner.** The mesh's facets do not carry the CAD radius: an R10 fillet and an
  R8 fillet can be tessellated with the same facet size. The fold angle is reported; the radius is not claimed.
* **A second setup.** The check judges one axis. A part that fails here is not scrap: it needs another setup, a
  4th axis, or a design change, and the message says exactly that.
* **Corner radius in the parametric path.** `dfm_rules.check` still reports `inside_corner_radius` as
  `not_checked`: it reads a parameter list, and the radius lives in the solid.

## Tests

`tests/test_dfm_part.py` (41 tests, 11 of them new for P1a):

```
python -m pytest -q tests/test_dfm_part.py
```

41 passed. The tool-access tests: a plate needs 1 setup (+Z); a C-bracket whose opening runs along Y passes with
1 side setup (and fails from +Z alone, 32.4 %); a 20 mm box shut inside a 40 mm box is a true undercut and fails.
The reach tests: an L-bracket whose notch floor sits 55 mm below the top (9.2 x a 6 mm cutter -> `warn`), a warning
that reaches the panel as `not_checked` with no FAIL verdict, and a plate that has no reach to measure.
