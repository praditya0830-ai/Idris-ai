# IDRIS CAD worker

The same kernel the Studio uses (replicad 1.2.1 + OpenCascade's wasm), running on the server, so that a build, its
measurements and its renders happen where the solver, the design check and the work loop can see them.

Why it exists: rules 5 and 11 of `specs/aturan-desain-idris.md` say the result is checked against the numbers the
engineer gave, and that a variant with a red check is never shown as done. That check used to depend on the Studio's
browser: no browser open, no measurement. This service makes the kernel an ordinary HTTP dependency.

## What it answers

| route | what it does |
| --- | --- |
| `GET /health` | `{ok, kernel: "ready"|"loading"|"failed", commit, uptime_s}` — 503 until the wasm is loaded |
| `GET /capabilities` | the step vocabulary, what is measured, the render views and size, units (mm) |
| `POST /build` | `{steps, measure: {sections, probes, density}, render: ["iso"]}` → volume, area, bounds, sections, holes, probes, PNGs as base64 |
| `POST /measure` | the same measurements without renders |
| `POST /render` | `{steps, view}` → `image/png`, 900×675, orthographic, fixed angle per view |
| `POST /step` | `{steps}` → base64 STEP |

`x-idris-token` is required when `IDRIS_CAD_WORKER_TOKEN` is set.

## The recipe

`{steps: [{id, type, p}]}`, the Studio's feature tree vocabulary:

- `sketch` — `{plane: "XY"|"XZ"|"YZ", points: [[x,y],…], closed}` (or `{shape:"circle", d}` / `{shape:"rect", w, h}`)
- `push` / `extrude` — `{depth}`
- `revolve` — `{}` (sketch drawn in `XZ`: x is the radius, y the height, revolve about Z)
- `hole` — `{d, at: [x, y], thru}` or `{d, at, depth, z}`
- `fillet` / `chamfer` — `{r}` / `{d}`
- `translate` — `{by: [x, y, z]}`: moves the body **and** the preceding solid feature, so a later
  `pattern {feature: "last"}` or `mirror` copies the moved feature

A step the worker does not build is refused by id and type (`step 3 (wall): …`), never skipped: a part that is
missing a feature but reports a volume would be the worst possible answer.

## Measuring

`measure.sections` is `{name: {z, axis}}`. The mesh is cut at that height, the cut is joined into closed loops, and
each loop gives:

- `outer_diameter` — max radius of the outermost loop × 2;
- `diameter` — mean radius × 2;
- `inner_diameter` — the inner loop's mean radius × 2 (a hole);
- `wall` — outer mean radius minus the nearest inner loop's mean radius;
- `at_center` — where the section sits.

This reads a single-wall section directly and reports every loop when there are more, so a check can say which one
it used. `source` names the kernel, so a number never looks like it came from the recipe.

## Tests

```bash
cd cad_worker && npm ci && npm test
```

Ten tests on the real kernel: a 50 mm cube (125 000 mm³), a hole measured from the section, a revolved tube's wall at
two heights, a tapered revolve at two heights, an unknown step refused by name, three PNG views, the PNG encoder, a
STEP file and the health/capabilities contract. `tests/recipes.json` holds the same recipes the container job posts to
a running container, so the unit tests and the container check the same three parts.
