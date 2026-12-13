# P2: the standard tables reach the contract (13 Dec 2026)

**Branch:** `solver/p2-tables-13des`, based on `main`.

The tables were in the repository and no code asked them anything. A brief that said `lubang tap M6`,
`baut M6`, `Ø20 H7`, `dudukan bearing 6204`, `O-ring 20 x 2,5` or `ISO 2768-m` came back with no row for any of
them. `physics/standards_rows.py` reads those words and writes the table's own item, labelled `assumed`, with the
table as its source; `contract_assumed.merge` adds them to the contract once, so the judge sees them in the same
round as the brief's own numbers.

## Which item kind, and why

| Kind | What it means here | Which tables |
|---|---|---|
| `dimension` | a size the part must have, so the judge **measures** it | the tap drill of a tapped hole (ISO 261 pitch, ISO 2306 = nominal − pitch) |
| `standard` | a table value that is **quoted, not measured**; the contract shows it with its table and never claims the part meets it | ISO 4762 head, ISO 4032 nut, ISO 7089 washer, ISO 286 fit, ISO 2768 note, ISO 15 bearing, ISO 3601-1 O-ring |

A tolerance is not something a nominal model can be measured against, so the ISO 286 item carries the range
(`+0,021 / 0` for Ø20 H7) and a note saying exactly that. The judge measures the nominal diameter; the tolerance is
for the drawing. The ISO 2768 item is the drawing note itself, for the size ranges the brief uses.

## Numbers, and where each one comes from

| Brief | Item | Value | Source |
|---|---|---|---|
| `lubang tap M6` | tap drill | **5,0 mm** (pitch 1,0) | ISO 261 coarse pitch; ISO 2306 tap drill (6 − 1) |
| `baut M6` | head dk / k / key | **10,22 / 6 / 5 mm** | ISO 4762 (`catalog.SHCS_ISO4762`, dk max) |
| `baut M6` | nut m / s | **5,2 / 10 mm** | ISO 4032 (`catalog.NUT_ISO4032`) |
| `baut M6` | washer d1 / d2 / h | **6,4 / 12 / 1,6 mm** | ISO 7089 (`catalog.WASHER_ISO7089`) |
| `Ø20 H7` | limits | **20,000 … 20,021 mm** | ISO 286-1/-2, IT7 for 18–30 mm = 21 µm |
| `Ø20 h6` | limits | **19,987 … 20,000 mm** | ISO 286-1/-2, IT6 for 18–30 mm = 13 µm |
| `ISO 2768-m`, sizes 6–30 | general tolerance | **±0,2 mm** | ISO 2768-1 (`physics/iso2768.py`) |
| `bearing 6204` | d / D / B | **20 / 47 / 14 mm** | ISO 15:2017 boundary dimensions (added to `catalog.BEARINGS`) |
| `O-ring 20 x 2,5` | nearest cord size | **id 20,29 mm, w 2,62 mm** | ISO 3601-1 (`physics/data/o-ring_parameters.csv`) |

The 6204 load ratings are **not** held (C and C0 stay `None`); the row says the dimensions are ISO 15 and the
ratings are not, instead of borrowing the 6203 or 6205 numbers.

## Regression

* `tests/test_standards_rows.py`: 10 tests (the tap drill is a measured dimension; the rest are quoted; a fit is a
  range and says it cannot be measured; an unknown bearing adds nothing; the merge adds each row once).
* Contract suites: `test_contract_check`, `test_contract_from_read`, `test_brief_contract`, `test_contract_in_loop`,
  `test_assembly_contract`, `test_contract_panel`, `test_read_contract` → **87 passed**.
* Session A / seven briefs: `test_briefs_exact`, `test_one_door`, `test_one_status_source` → **47 passed**; the six
  briefs still give what they gave before, because none of them names a table and so none gains a row.

## Not connected, and why

* No table is used to *size* a part: these rows state what the standard says, not what the design should choose.
  A recipe still decides the geometry, and the judge measures it.
* The O-ring row is the nearest ISO 3601-1 cord to the size asked for, and says how far it moved; if the design
  needs an exact cord, the brief has to state one that exists in the table.

## Deploy

Worker CAD needs no redeploy: nothing under `cad_worker/` changed.
