# Where a number came from: the provenance enum (13 Dec 2026)

Arya's rule 1: the origin of every number in a design contract is an enum decided by code, never free text.

| `provenance` | Meaning |
|---|---|
| `given` | the engineer wrote it in the brief (digits, or a count as a word: "dua", "two") |
| `standard:<name>` | read from a standard's table IDRIS holds: ISO 273 (bolt holes), ANSI B17.1 / DIN 6885 (keyways), AWS D1.1 (welds), ... |
| `catalog:<source>` | read from a catalogue or the IDRIS materials table |
| `assumed` | chosen without a table behind it; the row says why |
| `computed` | worked out by a solver, the kernel or a rule |

`provenance.py` decides it from the row's structured fields: `bolt` + `d_source`, `keyway`, `resolved` (material),
`solver` / `derived`, and the brief text. Two rules hold whatever the row's own `label` says:

1. a number a table gave is never `given`;
2. `given` needs the brief: every number the row states is written there (or, for a row without a number, its quote).

`contract_check.check` stamps every row and turns a contradicted `given` into `assumed`, with `label_was` and
`label_fixed_why` so the correction is visible. `design_dfm.attach` stamps the rows added after the judge (calc, DFM,
weld, references, look).

Regression: `tests/test_provenance.py` replays session A's briefs 1, 2 and 6 and pins the enum.
