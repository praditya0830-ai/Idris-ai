# P6: the designer's eye is a report (13 Dec 2026)

**Branch:** `solver/p6-aesthetic-13des`, based on `main`.

A brief that asks for a look ("rapi", "proporsional", "clean lines", "modern look") used to get no row, which
implies the look was met. `design_aesthetic.py` gives it one row, and that row is a **report**:

* kind `aesthetic` → `contract_check` records it as `reported` with `counted: False`, so it is shown, labelled, and
  never decides `done`;
* it is never `pass` and never `fail`, whatever the brief says;
* the note lists the words the brief used and what a designer look judges (proportion, alignment, continuity,
  surface, edges), so the reader sees what was **not** measured.

## Vision

`look(image, provider)` is the optional vision check. With no image, or no provider, it returns `not_checked` and
says so. With a provider it returns `reported` and an empty `text`: a reading, when one comes, is kept in the report
as text, never as a number the judge compares. In the tests, the vision path is mocked; no model is called.

## Tests

`tests/test_design_aesthetic.py` (6 passed): the words are read from the brief, a brief with no look gets no row,
the row is `reported` and not a pass or a fail, an aesthetic row alone never makes a job done, the vision path is
optional and never a verdict, and `design_dfm.attach` adds the row once.

Regression: contract, seven briefs, one-door and design job suites → **72 passed**.

## What this does not do

* It does not judge the look. There is no aesthetic verdict anywhere in the contract, and a brief that asks for one
  is answered with a report and with the design itself.
* It does not call a model in CI. A live look is one image, capped at $0.50, and only when a key is present — it is
  not run by this PR.

## Deploy

Worker CAD needs no redeploy: nothing under `cad_worker/` changed.
