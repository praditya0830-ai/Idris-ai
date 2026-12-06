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
