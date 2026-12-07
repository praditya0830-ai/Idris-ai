# Claude read fixtures

`bughunt-6des-*.json` hold the answer the contract validator is tested against.

## The briefs are the order's exact text

Since Bagian 2 (6 Dec 2026) each `tests/fixtures/briefs/bughunt-6des-*.txt` holds the order's sentence, character
for character, one line: `tests/test_briefs_exact.py` compares every file to it. The longer briefs these fixtures
were first written against are kept beside them as `*-lengkap.txt`; they are extra material and never replace the
exact text.

## The answers are Claude recordings (K5 of 6 Dec 2026)

Every JSON here is now `"source": "claude-recording"`, recorded on **2026-12-07** with the production design model
**`claude-sonnet-5-5`** (`IDRIS_DESIGN_MODEL`), through `tools/record_claude_fixtures.py`. Each file keeps
`recorded_at`, `recorded_model`, `read_calls`, and the earlier synthetic answer under `"synthetic_answer"`, so the
old material is not lost. `tests/test_briefs_exact.py` fails if a synthetic file is ever labelled
`claude-recording` without a date and a model.

The recording command (the key comes from Freebuff Project Secrets, never from a file):

    ANTHROPIC_API_KEY=... python3 tools/record_claude_fixtures.py            # all seven
    ANTHROPIC_API_KEY=... python3 tools/record_claude_fixtures.py k4 s2      # only those

It asks the model once per brief and, because K4 lets the Read ask again when the code rejects an answer, it makes
the same correction the production Read makes (two corrections at most) and records the answer the read really ends
with. Every call is counted by `ai_budget` (K7), and the tool prints the calls, tokens and estimated cost of the
run. The runs that produced these seven recordings made 42 calls and about **$0.15** in total, including the
discarded answers of the first passes.

## What the recordings showed about K4

The first answers wrote `"value": null` for `shape` items ("braket L" was quoted, the value was empty), and two
briefs carried a `position` value the code rejected (`"20, 25"` and `"center"` against those exact quotes). With
the retry in place all seven lock:

| brief | items | Read calls | state |
| --- | --- | --- | --- |
| k1 | 8 | 2 | locked, shape value `L bracket` beside the quote `braket L` |
| k2 | 5 | 2 | locked, 2 in / 10 in converted to 50,8 / 254 mm |
| k4 | 9 | 2 | locked, one conflict kept (Ø200 hole in a 100x60x5 plate) |
| k6 | 9 | 2 | locked, M6 resolved to the Ø6,6 clearance hole |
| s1 | 6 | 2 | locked, two parts (gear wheel, housing box) |
| s2 | 2 | 2 | locked, `braket` -> `bracket`, language `id` |
| enclosure | 16 | 2 | locked, R5, Ø15, pocket and four corner holes |

`tests/test_read_contract.py` runs the validator against whatever the file holds;
`tests/test_read_contract_replay.py` only runs the locked contract table when a file really is a recording, and
skips with that reason otherwise. A green validator test therefore never claims a live Claude read happened.
