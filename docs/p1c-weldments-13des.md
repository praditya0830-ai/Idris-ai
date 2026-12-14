# P1c: weldments in the shared builder (13 Dec 2026)

**Branch:** `solver/p1c-weldments-13des` (Idris-ai) + `solver/p1c-weldments-13des` (Idris-studio, the paired
`kernel/builder.mjs` copy). **Worker CAD perlu deploy ulang: ya.**

The Studio already had weldments by hand; the builder the AI design loop uses (`cad_worker/builder.mjs`) had none.
This PR ports the Studio's own functions instead of writing new ones.

## What was ported (from `index.html`)

| Studio | Here |
|---|---|
| `WELD_PROFILES` | `cad_worker/weldments.mjs` (same six profiles, same A and kg/m, same standard cited) |
| `weldArea`, `weldWidth` | same file |
| `weldMemberSolid` | same file (SHS, CHS, L, UPN, IPE; sharp corners, no root radius) |
| `weldBeadSolid`, `weldGussetSolid`, `weldCorner`, `weldFaceCorner` | same file |
| `weldCutList` | same file, now returning the mass in grams from table A |
| `ft.type === 'member' / 'endcap' / 'gusset' / 'weld' / 'weldtrim'` | new steps in `builder.mjs` |

The step list is in `STEP_TYPES` and `STEP_SCHEMA`, so `/capabilities` serves it and the recipe prompt teaches it.
`weldCutList` is a **result** of the build: `record.cutlist` and `record.section`, and both appear in the summary.

## Numbers checked (hand, not the code's own output)

| Case | Number | Where it comes from |
|---|---|---|
| SHS 40×40×3, table section | A = **421 mm²**, 3,30 kg/m | EN 10219-2 (the Studio's table row) |
| frame 400 × 300, cut list | 2 × 400 mm = **1321,94 g**, 2 × 300 mm = **991,46 g** | A × length × 7,85 kg/dm³ |
| frame mass | **4626,8 g** | the two rows above |
| kernel section of the same profile | **444 mm²** (40² − 34²), **+5,5 %** against the table's 421 | simplified section, reported, not hidden |
| fillet bead, leg 6 mm, 90°, 40 mm along | ½ · 6² · sin 90° · 40 = **720 mm³** | the triangle the kernel extrudes |
| frame + 4 beads | kernel volume **613 656 mm³** | the shape above (overlaps at the corners are real) |
| miter trim at shared corners | 400 → **360**, 300 → **260** | half the 40 mm profile back from each end |
| gusset 40 × 30 × 4 mm | ½ · 40 · 30 · 4 = **2400 mm³** | the same triangle rule |

## Tests

`cad_worker/tests/parity_weldments.test.mjs`, 5 tests, on the real kernel: the table cut list and mass, the miter
trim, four beads at 720 mm³ each, an end cap plus a gusset at 2400 mm³, and a weldtrim that must not split the frame.
`npm test` in `cad_worker`: **96 passed**. The new frame recipe is in `examples/proven_recipes.json`, so it is built
on every run and shown to the model.

## Limits, written in the schema

* A weldment step runs along straight **lines on XY** (`lines: [[[x0, y0], [x1, y1]], ...]`) at `origin` z. That is
  the Studio's own `member` limit, kept and stated, not hidden.
* A fillet **bead** needs two flat faces at a right angle: SHS only. A **gusset** needs a flat face: not CHS.
* A weldment step is not a "last feature": after it, `pattern {feature: "last"}` has nothing to copy and says so,
  because copying a frame would copy the whole part.
* The kernel's section is simplified (sharp corners). The cut list and the mass use the table's A; the summary shows
  both and the delta.

## Studio

`kernel/builder.mjs` and the new `kernel/weldments.mjs` are copied byte for byte, and `kernel/builder.sha256` is
updated. `tests/one-builder.test.mjs` passes. **Worker CAD needs one deploy after this and #142 are merged.**
