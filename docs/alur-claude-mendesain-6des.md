# Claude mendesain, Idris jadi mata dan hakim — 6 Des 2026

This document follows the order of 6 Dec 2026. It records what was built in each part, what was removed, and what
is still open. It is written in English because the code comments are; the order itself is in Indonesian.

## The layer that was wrong

The bug hunt (6 briefs) and the enclosure test all failed, and K1 (an L bracket) was a **false pass**. The cause
was not Claude's design ability but the layer in front of it: a regex Read that did not convert inches, read
`8 x M6` as 8 mm, let the summary replace the brief, used a template as a gate, and a contract that covered only
part of the brief. Reading the same briefs with Claude, whole and unsummarised, got 6 of 7 right and reported K4
honestly as a conflict.

## Part 1 — `read_contract.py`, the locked contract

`read_contract.read(brief_text)` sends **the whole brief** to Claude (one object, effort medium, room for the whole
JSON, at most two calls) and turns the answer into items. The brief is stored as `brief_text` and never replaced.

Code, not Claude, enforces every rule the order names:

| rule | where |
|---|---|
| `quote` is an exact substring of `brief_text` | `_item_error()` |
| the item's number appears in its quote | `_appears()` |
| unit conversion in / inch / " x25.4, ft x304.8, cm x10, m x1000 | `TO_MM`, `_convert()` |
| `count` never carries a length unit | `_item_error()` |
| fastener size -> clearance / tap drill, with its source | `_fastener()` -> `hole_sizes.resolve()` |
| every brief number covered, or `ignored` with a reason | `numbers_in()`, `validate()` |
| shapes the brief names are items of their own | `SHAPE_PATTERNS` |
| an obvious conflict is recorded, never deleted | `conflicts_of()` |
| material resolved by `materials.py`, missing grade labelled assumed | `_material_item()`, `validate()` |
| the reply language follows the brief | `validate()` (code writes the language item) |

A validated contract is **locked**: `digest()` hashes the brief and its items, and `verify_locked()` refuses a
contract whose items changed afterwards. Without Claude the answer is `ai_unavailable` and no design is made:
this module has no regex path.

Fixtures: `tests/fixtures/briefs/bughunt-6des-*.txt` (seven briefs, exact text) and
`tests/fixtures/claude_read/*.json`. The order requires the answers to be real Claude recordings. **The sandbox
this was built in has no `ANTHROPIC_API_KEY`, so they are marked `"source": "synthetic"`**; the recorder
(`tools/record_claude_fixtures.py`) replaces each one with a `claude-recording` carrying the date and model, and
`tests/test_read_contract_replay.py` only runs the seven-brief table on a real recording, skipping with that
reason otherwise. No green test claims a live read happened.

## Removed / not yet removed

- The regex Read is **not** the design path of the new pipeline (`design_pipeline.py`, Part 3): that pipeline takes
  its numbers only from the locked contract. `design_flow.read()` still exists for the old preview flow and is
  listed as open work in the final report; it is never called by the new pipeline.
- `brief_contract.from_brief()` (the regex contract) is not used by the new pipeline either; the contract that
  judges a build is the locked one plus `contract_check.py`.
- The template / "known-good template" gate: templates and proven designs are examples in the prompt only, never
  a gate. No code path in `design_pipeline.py` consults them to decide whether a part may be built.

## Part 2 — `recipe_from_claude.py`, a recipe judged before a build

Claude writes a recipe in the Studio's feature vocabulary (the list comes from `GET /capabilities`). Every step
names the contract items it satisfies, and `validate()` refuses the recipe before a build is spent:

| rule | result |
|---|---|
| a step type the worker does not have | `unsupported`, "operation sweep not supported by the server kernel" |
| a geometric contract item no step satisfies | `rejected`, with the item ids |
| an `assumed` value with no reason or source | `rejected` |
| a design value equal to a process minimum (`wall_min`, ...) | `rejected`: a bound is checked, never designed to |
| a `satisfies` id that is not in the contract | `rejected` |

`make_recipe()` asks at most twice, re-asking with every rejection; an unsupported feature is not asked again,
because a retry cannot add a feature the worker does not have.

### 2b — `cad_worker/code_runner.mjs`, the code fallback, in a sandbox

`should_use_code()` allows the code path only when a needed feature is missing from the worker, or when three
recipe rounds failed on a feature limitation (not on a misread brief). The code runs in its own process:

- empty environment, `fetch`/`WebSocket` removed, no `require`, no `import` (the vm context has only `R` and
  `params`), string code generation off so `new Function`/`eval` and the `constructor.constructor` route throw;
- 60 s on the code (`vm` timeout) and a hard kill on the whole process, `--max-old-space-size=512`;
- the result is measured and rendered by the server (`POST /code`) and checked by the same contract as a feature
  recipe: the fallback lowers "cannot be built", it never bypasses the judge.

Every code answer names the missing feature; `feature_gaps.py` counts it in
`docs/fitur-studio-yang-kurang.md`, so the next Studio feature comes from real need.

## Part 3 — `cad_worker/measure.mjs` + `contract_check.py` + `design_pipeline.py`, the judge

The worker now reads the built faces, not only a section at one height (`measureFaces()`):

| read | how |
|---|---|
| cylindrical faces | diameter from the circle through three points on the face's circular edge (a quarter-round's bbox is r, not 2r); axis and centre from its box; **kind from a point probe on the axis** (material there = boss, none = hole), never from face orientation |
| flat faces | centre, normal, area, and the angle between every pair of large faces |
| holes | count per diameter; for a ring of equal holes, the bolt circle's PCD, centre and angular spacing |
| removed material | the complement of the solid inside its own bounding box, scanned in z columns; each block has a bbox, a volume, and `enclosed` (a pocket) or open (a keyway/slot) |
| views | the four renders (`iso`, `top`, `front`, `right`) the server already produced with its depth buffer |

`cad_worker/tests/faces.test.mjs` checks the instrument against known shapes to ±0.1%: a box minus a Ø15
cylinder, a boss, R5 corners from `drawRoundedRectangle`, 8 holes on a Ø95 PCD at 45°, an L profile, a pocket and
a keyway.

`contract_check.check()` maps each contract item to one measured check (dimension → a box side, a diameter, a
section or the gap between parallel faces; count → holes of that diameter; position → a hole's centre against the
datum; shape L → two large faces at 90°; keyway → an open block narrow in two directions; pocket → an enclosed
block; fillet → a cylindrical face of that radius). An item nobody can measure is `not_checked` with its reason.
**`done` is true only when every row is `pass`** — one `not_checked`, `fail`, `missing` or `conflict` and the job
is not done. K4 is `conflict`, and no build can make it done.

`design_pipeline.run()` is the loop: read → recipe → build → measure → render → check, and on a red item Claude
writes a *different* recipe with the failed items, the measured numbers and the four pictures (vision, effort
high, no design timeout). At most 12 rounds, then `not_finished` with the remaining ids. A recipe that repeats an
earlier one is rejected. An item no check can measure stops the loop at once instead of burning rounds.

`scripts`/tests: `tests/test_contract_check.py` (the judge) and `tests/test_design_pipeline.py` (flat plate first
is red, the L is then done; 12 red rounds end `not_finished`; K4 never builds; the code path is still judged).

## Part 4 — `assembly_contract.py` + `POST /assembly`, the check between parts

An assembly's locked contract is split without inventing anything: a part is a name the brief uses (gear, housing,
bracket…) with two or more geometric items under it, and a size that only one name carries is an interface. S1's
housing keeps 120 × 80 × 60; "shaft and bore Ø25" is one size two parts share, so it becomes the interface, and
so does any size both parts state.

Each part is designed by Part 2–3 as before (`design_pipeline.run`), then:

* an interface a part does not have is that part's fault: it is designed again with the reason,
* `POST /assembly` builds every part and measures the assembly: the volume of each pair's intersection (0), each
  pair's gap against IDRIS's assumed minimum (parts may touch, told with its source, never overlap), and interface
  holes of the same diameter on the same axis,
* an interference repeats only the parts named in it, once.

The failure reason always names a part and its number (`gear has no measured Ø25`, `two parts interfere`), never the
old "None of this part's variants could be built". Tests: `tests/test_assembly_contract.py` (6) and
`cad_worker/tests/assembly.test.mjs` (4), including a Ø10 hole through a 10 mm plate, whose axis comes from the
circle's plane normal rather than a box side that is 10 mm in all three directions.

## Part 5 — `variant_status.py`, one status for the event, the root job and the UI

`variant_status.apply(row)` is now the only thing that decides what a variant is: the six fields, the reasons, and
one `built`. `built` is true only when the kernel returned a solid **and** measured a number on it; a row that says
`built: true, 0 feature steps` keeps `kernel_built: true` and gets `built: false` with the reason. `event_fields()`
takes an event's statuses from that same row, so an event can never contradict the root, and
`variant_status.root(rows)` gives the job's `state`, its `built` count and its reason from the variants alone:
`done` only when every variant was built and measured and nothing is left `not_checked`; `ai_unavailable`,
`not_finished`, `stopped` and `not_checked` are their own honest states.

`design_job._with_statuses` writes `built` and `kernel_built` through `apply`, including the early return for a
build with no feature steps (that path used to skip the statuses entirely — the exact "built (code), 0 feature
steps" bug). `design_flow`'s root puts `variant_status.root` in `one_status` and takes its `built` count from it.
Tests: `tests/test_one_status.py` (6), plus the two updated acceptance tests, which now hand the build its kernel
measurement the way the browser does.

## Part 7 — live smoke, the acceptance gate, deploy and `/health`

* `tools/live_smoke.py` runs the seven fixture briefs against `IDRIS_URL` (at most two variants each), classifies each
  job as correct / honest not-finished / **false pass** / error, and exits 1 on the first false pass. A pass claim
  while a contract item is `not_checked`, or while nothing was built, is a false pass by definition. The
  `.github/workflows/live-smoke.yml` run is manual and daily; without the `IDRIS_URL` secret it says it skipped.
* `design-flow-acceptance.yml` no longer filters on paths, so "Design flow acceptance (Uji 01-05)" runs on every pull
  request instead of sitting at "Expected".
* `cad_worker/cloudbuild.yaml` replaces the non-existent `gcloud builds submit --tag ... --file`; `DEPLOY.md` has one
  copy-paste block from project to running service, and no `--no-allow-unauthenticated`: the `x-idris-token` guard is
  what protects the worker.
* `/health`'s worker check gets 30 s and answers `waking` (with the reason) for a cold start instead of
  `failed: timeout`.
* `qa/briefs-100.md` is the next stage's list of 100 briefs, in the same format, not run yet.
