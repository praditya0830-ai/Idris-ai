# S3 fix round, 12 Dec 2026: the three briefs the live run left red

> Follow-up: the keyway table and the process check this round left in place were corrected on the same day, in
> `docs/s3-truth-12des.md` (K1–K3).

The 11 Dec 2026 live run (PR #130) was the first real Claude run of the new path. Six briefs, three of them red:
brief 2 (shaft + keyway), brief 4 (flange), brief 7 (enclosure). None of the three was a design error by Claude; every
one was a rule in this repo. This round fixes the rules and proves each fix by replaying the **same recordings**, with
no model call.

## What changed

| Item | Rule that was wrong | Fix | Proof |
|---|---|---|---|
| P1 | `recipe_from_claude.with_contract_words` copied `item["value"]` only. k6's process row is `{quote: "CNC", value: null}`, so "CNC" never reached the recipe and the recipe was refused 12 times (and $0.18 of Opus). | The contract's own word is `value`, else `quote`. | k6 replay → `done`, 1 round |
| P2 | `contract_assumed.merge` matched each `assumed` row on its own, so k2's width row and depth row were each "wrong". | All keyway rows of one recipe are one set of sizes, matched once against the table row for that shaft. A depth row matches the key's height or the keyseat depth (`height_mm / 2`, DIN 6885-1 / ANSI B17.1). | k2 replay → `done`, 2 rounds |
| P3.1 | A report sentence ("Report which dimensions were modeled…") was a `feature` row no checker could measure. | Reader kind `report`: shown, never counted in `done`; the reply carries the three lists (A.7). | k1/k6/k4/s2/enclosure + `test_s3_fixes_12des.py` |
| P3.2 | "editable" was a `feature` row with no value → `not_checked` forever. | Reader kind `output`: passes when the variant carries the feature tree, fails when it does not. | enclosure replay → `done`, 1 round |
| P3.3 | The `assumed` material row of the enclosure recipe had `value: null` and the name "enclosure material", so the table was asked about a placeholder. | `materials.resolve` is asked about the contract's own word (or the recipe's `material`) when the row writes none; a parenthetical aside no longer hides a name. | enclosure replay → `done`, `a1` pass |
| P4 | `rfc.validate` ran before the rows were merged, so a step naming `a1` was refused. | Merge first, judge after; an `assumed` id is an allowed `satisfies` target and is never required. | s2 replay → `done`, 3 rounds (was 5) |
| P5 | A refusal that cannot be fixed by a recipe was asked again up to 12 rounds, then on Opus. | The same refusal twice running stops the job: `not_finished`, `error: "the recipe cannot fix this: …"`, `not_fixable: true`, no escalation. A job whose only open rows have no checker stops at round 1 the same way. | `test_s3_fixes_12des.py` |
| P6 | The streaming path sent `usage` nowhere: a whole brief was counted as $0.00, so the $20/month and 300/day limits could not be trusted. | `message_start` (input) and `message_delta` (output) are recorded like the plain path; prices are the exact model's own; `IDRIS_DESIGN_BRIEF_BUDGET_USD` (default 0.30) stops one brief. | `test_s3_fixes_12des.py` |
| P7 | 24 `rounds_data/assembly_parts/*.jsonl` files from test runs were committed. | The folder is gitignored, `conftest.py` points a test run at a temporary folder, and the files are gone. | `test_s3_fixes_12des.py` |
| extra | `_position` read "8 x M6 holes on a Ø95 mm circle" as "95 mm from a datum", so k6 failed on a real bolt circle of Ø95. | A row that names a circle is checked against the measured bolt circle's own diameter (`bolt_circles[].pcd`). | k6 replay → `done`, 1 round |

## Prices (P6)

`ai_budget.MODEL_PRICES`, USD per 1M tokens (input, output), from Anthropic's public pricing page, read 12 Dec 2026:

| Model | Input | Output |
|---|---|---|
| `claude-sonnet-5-5` | $2 | $10 |
| `claude-opus-5-5` | $4 | $20 |
| `claude-haiku-5-5` | $0.10 | $0.50 |

A model id with a date suffix matches its family. A model that is not in the table falls back to the provider tier,
and `usage()` says so for that row.

## The S3 money, counted again

The recordings kept the tokens, not the price. Two bounds, from those tokens:

| Brief | Calls | Input | Output | All Sonnet | All Opus |
|---|---|---|---|---|---|
| 1 k1 | 2 | 848 | 422 | $0.0059 | $0.0118 |
| 2 k2 | 13 | 836 | 235 | $0.0040 | $0.0080 |
| 3 k4 | 1 | 842 | 590 | $0.0076 | $0.0152 |
| 4 k6 | 13 | 102 130 | 15 240 | $0.3567 | $0.7133 |
| 6 s2 | 6 | 38 829 | 10 516 | $0.1828 | $0.3656 |
| 7 enclosure | 13 | 109 369 | 28 187 | $0.5006 | $1.0012 |
| **total** | 48 | 252 854 | 55 190 | **$1.0576** | **$2.1152** |

The truth is between the two columns: k2, k6, s2 and enclosure each escalated to Opus at round 3 (10, 10, 3 and 10
rounds), and the recording does not split the tokens per call, because the streaming path did not record `usage` (that
is P6). The old counter wrote **$0.5288** for the same tokens - its tier price of $1 / $5 is neither model's price.

## Replay of the six recordings, after the fixes

No model call: the recorded read and the recorded recipes, on the same worker and the same judge.

| Brief | Before (11 Dec) | After (12 Dec) | Rounds |
|---|---|---|---|
| 1 L bracket (k1) | `done` | `done` | 1 |
| 3 conflict (k4) | `conflict` + two options | `conflict` + two options | 0 |
| 6 `bikin braket` (s2) | `done`, 7 assumed rows | `done`, assumed rows pass | 3 (was 5) |
| 2 shaft + keyway (k2) | `not_finished` | **`done`** | 2 |
| 4 flange (k6) | `not_finished` | **`done`** | 1 |
| 7 enclosure | `not_finished` | **`done`** | 1 |

The fixtures (`tests/fixtures/gate_recipes/*.json`) keep their live read and recipes (`recorded_live: true`, 11 Dec
2026); only `expect` was written again, by the replay itself (`tools/run_gate_live.py --fixture-from-run`), never by
hand. The golden fixtures (`tests/fixtures/golden/`) were captured again from those recordings.
