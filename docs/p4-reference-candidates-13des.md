# P4: a standard IDRIS does not hold is a candidate reference (13 Dec 2026)

**Branch:** `solver/p4-reference-candidates-13des`, based on `main`.

A brief can name a standard this repository has no verified table for (`ASME B31.3`, `DIN 332`, `EN 1090-1`).
`design_refs.py` reads those codes, asks the existing reference lookup for stored candidates, and writes one
contract item per code IDRIS does not hold. The item is `kind: standard`, so `contract_check` records it as
**cited**: shown in the panel, labelled, and it never decides `done`.

## What the row says

* `note`: "<code> is not in IDRIS's verified tables, so no value from it is used." followed by
  `kandidat referensi: <title> (<url>)` for each stored candidate (up to three), or the reason there are none
  ("no reference was stored for this standard yet").
* The candidate's title and URL are the only things copied. No formula, value, limit or safety factor from a
  candidate reaches a check: a standard that is quoted cannot be measured on a build.
* Standards IDRIS does hold (`ISO 261`, `ISO 2306`, `ISO 4762`, `ISO 4032`, `ISO 7089`, `ISO 286`, `ISO 2768`,
  `ISO 15`, `ISO 3601`, `ISO 2553`, `ISO 281`, `ISO 6336`, `ISO 4210`, `ISO 898`, `DIN 6885`, `ANSI B17.1`,
  `AWS D1.1`, `EN 1999-1-1/-1-3`, `EN 1993-1-9`, `EN 573-3`, `EN 515`, `EN 10025`, `EN 10027`, `EN 10083`,
  `EN 10088`, `EN 1090-2`, `VDI 2230`) get **no** candidate row: their table is the answer.

## Where it is wired

`design_dfm.attach` adds the rows to the round's items once per id, before the process check, so a candidate row
appears even for a brief that names no process. `contract_check` now carries the item's note into the cited row's
reason, so the panel shows the candidates next to the row that was not judged.

## Tests

`tests/test_design_refs.py` (7 passed):

* the codes in a brief are read with their letters (`ASME B31.3`, not `31.3`);
* held vs unheld standards;
* a stored candidate becomes `kandidat referensi: <title> (<url>)` and a missing one says so;
* a brief that only names held standards gets no row;
* `contract_check.check` turns the row into `cited`, `counted: False` — it is not a pass and not a fail.

Regression: contract, session A, design job and DFM suites → **102 passed**.

## What it does not do

* It does not search the web. It reads the stored reference database (`research/reference_db`); a standard with
  nothing stored gets a row that says so, which is the honest state rather than an empty panel.
* It never converts a candidate into a number. That is the whole point of the label.

## Deploy

Worker CAD needs no redeploy: nothing under `cad_worker/` changed.
