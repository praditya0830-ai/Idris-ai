# Builder tier 1a: reference planes and axes + circular feature pattern (13 Dec 2026)

**Branch:** `builder/tier1a-planepolar-13des`, stacked on `solver/p1c-weldments-13des` (#150).
**Studio pair:** `solver/p1c-weldments-13des` branch in Idris-studio, with `kernel/builder.mjs` + `builder.sha256`.
**Worker CAD perlu deploy ulang: ya** (one deploy after #142, #150 and this PR are merged).

## Steps added

| Step | Takes | What it does |
|---|---|---|
| `refplane` | `plane` (XY/XZ/YZ), `offset` (mm), `name` | a named construction plane; a later sketch says `refplane: "<name>"` and sits on it |
| `refaxis` | `dir` `[x,y,z]`, `point` `[x,y,z]`, `name` | a named construction axis; a circular pattern can turn about it |
| `pattern {feature:"last", kind:"circle"}` | `count`, `center` or `refaxis` | the preceding solid feature turned `360/count` about the axis |

A reference makes no geometry. A second reference with the same name is an error, and a sketch that names a
reference plane cannot also give its own `plane` or `origin` (the reference sets both) — a silent move of a later
step is exactly what this avoids.

## Numbers checked

| Case | Number | Why |
|---|---|---|
| plate 40 × 20 × 10 + boss 10 × 10 × 5 on `refplane` at z = 10 | **8500 mm³**, top at **z = 15** | 8000 + 500, and the boss starts where the plane is |
| plate 60 × 60 × 5 + 4 bosses 10 × 10 × 5, 90° apart about (30, 30, 5) | **20 000 mm³** | 18 000 + 4 × 500; also compared with four hand-built rotated solids (±0,1 %) |
| the same with a named `refaxis` and `count: 2` | **19 000 mm³** | 18 000 + 2 × 500 |

## Tests

`cad_worker/tests/parity_tier1a.test.mjs`, 6 tests: the plane and its offset, a duplicate name refused, a sketch that
also gives its own origin refused, the four-boss pattern against legacy construction, the pattern about a named
axis, and a named axis that does not exist. `npm test` in `cad_worker`: **103 passed**. The four-boss plate is a new
`examples/proven_recipes.json` entry, so it is built on every run and shown to the model.

## Not in this PR

`draft`, `rib` and a variable-radius fillet are tier 1 items that this kernel cannot do honestly: replicad exposes no
draft-angle operation, a rib needs the face pair it grows from (the Studio's own rib is a sketch-plus-thickness
move), and a variable fillet is not in the OCCT binding the worker uses. They stay listed as open, not passed.

## Studio

`kernel/builder.mjs` copied byte for byte, `kernel/builder.sha256` updated, `tests/one-builder.test.mjs` passes.
