# P1w: welding inside the AI design loop (13 Dec 2026)

Scope: `design_weld.py` (new), `design_dfm.py`, `design_gate.py`, one rule added to `physics/dfm_rules.py`. It builds
on #140's `physics/weld_check.py`, so this branch is stacked on `solver/p1-weld-haz-13des` and is based there.

The gap: #140 checked a fillet weld in the **joining stage** of the solver, but a brief that asks for a welded
bracket came back from the AI design loop with no weld row at all. `design_dfm` only asked the CAD worker for its
closed-cavity rule.

## What changed

* `design_weld.needs_weld(text)`: does the brief ask for welding? Words: weld, welded, welding, weldment, dilas,
  dilaskan, TIG, MIG, MAG, rangka, frame tube, tube frame. Matched as whole words, so "kelas" and "alas" are not
  "las". A brief with none of them gets no weld row (the order: when in doubt, do not switch it on).
* `design_weld.rows(contract)` -> weld findings as contract rows (`kind: "dfm"`, label `derived`):
  * **`dfm:weld_size`** — the leg against AWS D1.1/D1.1M:2025 Table 7.7 through
    `dfm_rules.weld_fillet_min_mm`. The base thickness is the brief's declared sheet/tube thickness (`kind:
    thickness`, or a target that says thickness/wall/tebal). A leg the drawing states and that is below the table
    is a **fail** (the table is a clause). No leg on the drawing is `not_checked`, and the row carries the minimum
    it would be compared with plus the ISO 2553 symbol (`z` = that leg).
  * **`dfm:weld_access`** — the angle between the joined faces against `dfm_rules.WELD_ACCESS_RULE` (45 deg). The
    45 deg is a workshop rule with an unverified source, so a narrow opening is reported and **never failed**.
  * **`dfm:haz`** — always `not_checked` today: `weld_check.haz_check` names the inputs a HAZ needs, and no
    strength from EN 1999-1-1 is held in this code, so none is used.
* `design_weld.item(contract)`: the **post-weld heat treatment** as a contract item — label `given` when the brief
  names it (heat treatment, PWHT, post-weld, anneal, solution treatment, ageing), otherwise `assumed` with the
  source line that says what "assumed" means (the strength used is the as-welded one).
* `design_weld.iso2553(leg)`: the drawing symbol — standard ISO 2553, symbol `fillet`, `z_mm`, all-round false,
  with the note that ISO 2553 is the symbol standard and never the size.
* `design_dfm.attach`: a brief that names welding gets its weld rows **even when it names no machining process**,
  because the part is made by welding. A failed weld row turns the round red like any other failed rule; a weld
  rule nobody could judge is `not_checked` and does not block `done`.
* `design_gate`: the DFM text now knows the three weld rules by id, so a reply says "1 rule checked (fillet weld
  leg (AWS D1.1 Table 7.7))" and, in Indonesian, "ukuran las". A welded round says the rest of the CNC and weld
  set was not part of the check, instead of the old "Other CNC rules ... do not exist in IDRIS yet".

## Numbers and sources

| number | value | source | status |
|---|---|---|---|
| fillet leg, base metal <= 6 mm | 3 mm | AWS D1.1/D1.1M:2025 Cl. 7.13, Table 7.7 | verified clause |
| fillet leg, 6 < T <= 12 mm | 5 mm | same | verified clause |
| weld access angle | >= 45 deg | workshop rule (`idris.weld.access_angle`) | guideline, source not verified |
| HAZ strength, 6061-T6 / 6082-T6 | none used | EN 1999-1-1 names the property; no value verified from it is held here | `not_checked` |
| ISO 2553 symbol | type + z, all-round | ISO 2553:2013 | standard for the symbol only |

## Measured on the tests

| case | result |
|---|---|
| brief "pelat baja 3 mm dilas", no leg | `dfm:weld_size` not_checked, limit 3 mm, ISO 2553 z 3 mm |
| same, leg 2 mm | `fail` (below 3 mm), round red |
| same, leg 3 mm | `pass`, ISO 2553 z 3 mm |
| welded brief with no thickness | `not_checked`, reason names the thickness |
| weld opening 30 deg | `not_checked`, limit 45 deg, "never failed" |
| weld opening 60 deg | `pass` |
| heat treatment not named / named | item `assumed` + source / item `given` |

## What is not checked, and why

* **HAZ strength and width.** No verified EN 1999-1-1 value in this code (P1h will add one only if it can be pinned
  to a table), so the row names what is missing. It never becomes a pass.
* **Joint strength and fatigue detail class** (EN 1999-1-3 / EN 1993-1-9). Both need a load and a detail
  catalogue; neither is in the loop, so neither is claimed.
* **Weld to weld spacing.** The order asks for it; no number was given with a source, and a distance guessed from
  the brief would be a number nobody can check. It stays unjudged, and the row above says torch access is the only
  weld access question answered.
* **The builder step for a weld bead.** `cad_worker/builder.mjs` is Manus's area (P1c): the design loop has no weld
  step to build, so the weld rows are judged from the brief's numbers, not from a built bead.

## Tests

```
python -m pytest -q tests/test_weld_in_loop.py tests/test_dfm_in_loop.py tests/test_dfm_honest_text.py tests/test_weld_check.py
```

36 passed. Worker CAD deploy needed: **no** (no `cad_worker/` file changed).
