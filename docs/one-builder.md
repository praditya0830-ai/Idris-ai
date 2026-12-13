# One builder for the server and the Studio (10 Dec 2026)

The server and the Studio build a recipe with **one** builder. There is no second executor for a recipe that came from
the server.

| Where | What | Who builds it |
|---|---|---|
| Idris-ai `cad_worker/builder.mjs` | the source of truth: `sketch`, `push`, `extrude`, `revolve`, `hole`, `pattern` (holes and linear repetition of the last feature), `wall`, `fillet`, `chamfer`, `cut`, `fuse`, `translate`, `mirror` | the CAD worker (`POST /build`) |
| Idris-studio `kernel/builder.mjs` | a byte-for-byte copy of the same file | the Studio's browser (preview while editing) |

## The recorded hash

The copy is checked by its hash: `cad_worker/builder.sha256` (Idris-ai) and `kernel/builder.sha256` (Idris-studio)
hold the same value, and a test in each repo fails when its file stops matching it.

    sha256: ad0cf1afa571bcef6038d2b8d38f4c18ec21b1f59b84c33d2547acd6a1384097

To update the builder, change `cad_worker/builder.mjs` in Idris-ai, copy it over `kernel/builder.mjs` in
Idris-studio, and write the new hash into both files in the same PR pair.

## Why the old Studio executor is not the path

The Studio's own `buildPart` (`index.html`) speaks an older vocabulary (`shape`, `push {dist}`, `hole {x, y, type}`,
`edge {which}`). A recipe that passed on the server was rebuilt in the browser with those words and failed: "Distance
cannot be 0", "cut is not supported", "pattern is not supported". That executor is kept only for a part an engineer
draws by hand in the Studio; a recipe from the server never enters it.

## The mesh

`POST /build` answers `mesh: {format: "stl", b64, triangles, bytes}` when the request says `mesh: true`
(`IDRIS_BUILD_MESH`, on by default). The job stores that mesh, with the bounds the worker measured, on the variant
row. The Studio draws it, so the picture on screen is the solid the judge measured.
