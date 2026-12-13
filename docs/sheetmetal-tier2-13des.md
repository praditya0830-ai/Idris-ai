# Sheet metal tier 2: the forming tool (13 Dec 2026)

**Branch:** `builder/sheetmetal-tier2-13des`, stacked on tier 1a (#151).
**Studio pair:** the same branch in Idris-studio. **Worker CAD perlu deploy ulang: ya** (one deploy after #142,
#150, #151 and this PR).

## The step

`form` — the Studio's forming tool, ported:

| Parameter | Meaning |
|---|---|
| `kind` | `emboss` (default) or `lance` |
| `d` | punch diameter, mm |
| `depth` | forming depth, mm; must be less than `d/2` |
| `at` | `[x, y]` where the punch sits; must be fully on the sheet |
| `z` | the face it stands on; default the body's top face |

The punch radius is not a free parameter: `Rs = (d²/4 + depth²) / (2 depth)`, the sphere through the punch rim and
the depth. The cap above the sheet is `V = π h² (3Rs − h) / 3`. A lance is that cap with one half cut away.

## Numbers checked

| Case | Number | Why |
|---|---|---|
| sheet 60 × 40 × 3 + emboss Ø20 × 2, at (30, 20) | **7518,35 mm³** (7200 + 318,35) | `Rs = 26`, `π·4·76/3 = 318,35` |
| the same as a lance | **7359,18 mm³** (7200 + 159,17) | half the cap |
| depth 12 on Ø20 | refused | deeper than the radius (`d/2 = 10`) |
| punch at (2, 2) on a 60 × 40 sheet | refused, with the sheet's X and Y range | not fully on the sheet |

## Tests

`tests/parity_sheetmetal_tier2.test.mjs` 4 passed: the emboss against the cap formula (0,5 %), the lance against
half of it (1 %), the two refusals, and a form with no sheet. `npm test` → **108 passed**. The embossed sheet is a
new `examples/proven_recipes.json` entry, so it is built on every run.

## Not in this PR, and why

* `hem` and `jog` need a fold on a stated edge with a bend allowance and a relief at each end. The kernel in this
  worker can bend a sheet (`bend`), but a hem is a 180° return whose flat length depends on the bend table, and a jog
  is two opposite bends offset by a step. Porting them without the table would print a flat length nobody verified,
  so they stay open.
* `miter flange` needs the two edges it mitres, which the Studio picks from the selection; the worker has no
  selection model, only coordinates.

## Studio

`kernel/builder.mjs` copied byte for byte, `kernel/builder.sha256` updated, `tests/one-builder.test.mjs` passes.

## Merge order and the builder hash

`cad_worker/builder.sha256` and the hash line in `docs/one-builder.md` must match the `builder.mjs` the branch ships,
so each stacked builder PR records its own hash. Merge #142, #150, #151 and this PR in that order and keep **this**
branch's hash files when git reports a conflict: after this PR the shipped builder is the one with `form`, and the
hash in this branch is that file's.
