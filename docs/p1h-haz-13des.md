# P1h: the HAZ strength of a welded alloy (13 Dec 2026)

**Branch:** `solver/p1h-haz-13des`, stacked on `solver/p1w-weld-loop-13des` (#144), which carries #140.
**Result:** the HAZ column exists and is sourced, and it stays empty — the row is `not_checked` with a reason,
never a guessed number. That is the outcome the instruction allows: "kalau sumbernya tidak bisa dipastikan,
kolom itu kosong dan baris HAZ menjadi `not_checked`. **Jangan menebak angka.**"

## What the standard asks for

EN 1999-1-1:2007 (Eurocode 9) judges a welded aluminium part by a **softening factor** `rho_haz` applied to the
proof strength `fo` of the base alloy in the heat-affected zone (clause 6.3.3, factor values in Table 6.2). So the
column the instruction asks for is `rho_haz x fo`, and the one number it needs from the standard is `rho_haz` per
alloy and weld type.

## Why the column is empty

This repository holds no copy of EN 1999-1-1, and a value for 6061-T6 or 6082-T6 cannot be confirmed from a
secondary summary (a handbook table or a web page) with the certainty the rules demand. Writing 0,5 from memory
would put a plausible number in a strength check that FEA then compares against — the one thing rule 4 forbids.

So `physics/haz.py` ships:

* `SOURCES`: the exact place the value lives (EN 1999-1-1:2007, 6.3.3 and Table 6.2), plus EN 573-3 / EN 515 for
  the alloy and temper names;
* `HAZ_SOFTENING = {}` — empty on purpose;
* `softening(alloy)` and `strength_mpa(alloy, proof_mpa)` — they return **no** factor and **no** strength, with a
  message that names the table to read;
* a fill-in path: one entry `{"rho_haz": <value>, "page": "EN 1999-1-1:2007 Table 6.2", "note": "..."}`. A row
  without a page is refused and treated as missing, so the table cannot be half-filled from memory.

## What is wired

* `physics/weld_check.haz_check(material=..., proof_mpa=...)` now looks the alloy up and carries
  `haz_softening_factor`, `haz_strength_mpa` and `haz_note` on the HAZ row. With the table empty those are `None`,
  the row keeps `status = not_checked`, and the note says which table to read.
* The design loop (`design_weld.rows`) already emits the HAZ row for a welded brief; it says the value is not held
  and why. Nothing in the loop turns a weld into a pass on the strength of a missing HAZ value.

## Numbers checked

| Item | Value | Where it comes from |
|---|---|---|
| soft factor for 6061-T6 / 6082-T6 | **none** | no verified copy of EN 1999-1-1 Table 6.2 is held |
| HAZ strength of the same | **none** | follows: no factor, so no product |
| plumbing check (test only, made-up page) | 0,5 x 276 MPa = **138 MPa** | `tests/test_haz.py`, with a `monkeypatch` row marked "test only" |

The last row is the arithmetic proof, not a design value: no test asserts a real `rho_haz`.

## Tests

`tests/test_haz.py` (8 tests) plus the existing weld suites: **31 passed**.

* the table is empty and every lookup names EN 1999-1-1 6.3.3 / Table 6.2;
* the alloy names this repository resolves (`AlMgSi1 F31`, `EN AW-6082 T6`, `Aluminium 6061-T6`) land on the two
  keys a row could use;
* no strength without a factor, even when `fo = 276 MPa` is known;
* with a verified row present the product is `rho_haz x fo` and the source is the page;
* a row without a page is ignored;
* `haz_check` carries the alloy, the empty column, and the reason; even with a verified row it stays
  `not_checked` until a WPS limit exists, because a strength is not a verdict.

## What this does not do (and must not be read as doing)

* No HAZ strength is compared with an FEA stress yet. `P1` item 6 asks for that comparison; it needs the factor
  first, so it stays open and reported, not silently passed.
* No fatigue class (EN 1999-1-3 / EN 1993-1-9) is added: same reason, no verified table.

## Deploy

Worker CAD need not be redeployed: nothing under `cad_worker/` changed in this PR.
