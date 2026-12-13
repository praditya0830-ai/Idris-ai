# P1s: the sheet-metal rules, with their source (13 Dec 2026)

Scope: `physics/dfm_rules.py` (the rules) + `sheet_features.py` (where the thickness and the radius of a sheet
brief already live). Two rules, both workshop practice rather than a clause in a standard, so both **warn** and
neither stops a design.

## What changed

* `dfm_rules.SHEET_BEND_RULE` / `sheet_bend_min_mm(t)`: the inside bend radius must be at least the sheet
  thickness, `r >= 1.0 x t`. The factor is `ratio: 1.0` in the table, so a shop with a different rule changes one
  number.
* `dfm_rules.SHEET_HOLE_BEND_RULE` / `sheet_hole_bend_min_mm(t, r)`: the hole **edge** stays at least `r + t` from
  the bend line, the zone the bend stretches.
* `dfm_rules.sheet_checks(thickness_mm, bend_radius_mm, holes)`: the two rules as findings.
  * no thickness → the bend row is `not_checked`;
  * a thickness but no radius → `not_checked` with the minimum it would compare against (`limit`);
  * a hole distance given without a radius or a thickness → `not_checked`;
  * no hole distance at all → `not_checked` and says the distance is not guessed.
* `dfm_rules.check` runs `sheet_checks` for a sheet process (`sheet`, `sheet-metal`, `laser-cut`, `waterjet`) when
  the caller sends a `sheet` block: `{"thickness_mm": 2, "bend_radius_mm": 2, "holes": [{"to_bend_mm": 6}]}`.
* `sheet_features.parse` now returns `checks`: it already resolves the thickness and the radius (a typed `R3`, or
  the 1 x t shop rule), so the same two rules run on that part without a second input.

## Numbers and sources

| number | rule | source | status |
|---|---|---|---|
| inside bend radius | `r >= 1.0 t` | sheet-metal shop rule (DIN 6935 expresses minimum bending radii as a multiple of the thickness per material; this code uses 1.0 for every material until a shop supplies its table) | guideline, source not verified |
| hole edge to bend line | `>= r + t` | sheet-metal shop rule with IDRIS's own clearance | guideline, source not verified |

Neither number can fail a part: `dfm_rules.check` returns `ok: true` with the two rows in `warned`, which is the
rule the rest of the table already follows (`status: pass` only when the number holds, `warn` when a guideline is
missed).

## Measured on the tests

| part | bend radius | hole to bend |
|---|---|---|
| 2 mm sheet, R2 | pass (2 >= 2) | pass at 6 mm (>= 4 mm) |
| 2 mm sheet, R0.8 | warn (0.8 < 2) | warn at 3 mm (< 4 mm) |
| 2 mm sheet, no radius given | not_checked, limit 2 mm | not_checked |
| 2 mm sheet, no thickness | not_checked | not_checked |

## What is not checked, and why

* **The minimum radius of the actual material.** A soft aluminium, a 304 stainless and a mild steel do not share
  one minimum bend radius, and this code holds no verified table per alloy. The 1 x t rule is a workshop rule and
  is marked as one; a shop's own table is the input that would make it fail.
* **Springback, K-factor and the developed length** are unchanged: `sheet_features` already computes the bend
  allowance from the workshop K-factor, labelled `table:workshop K-factor`.
* **A hole that is not on the sheet's flat pattern.** The distance needs the hole position and the bend line; a
  caller that sends neither gets `not_checked`, not a number.

## Tests

`tests/test_sheet_rules.py` (8 tests):

```
python -m pytest -q tests/test_sheet_rules.py tests/test_sheet_features.py tests/test_dfm_part.py tests/test_design_job.py
```

59 passed, 35.7 s.
