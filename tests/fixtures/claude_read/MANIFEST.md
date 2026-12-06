# Claude read fixtures

`bughunt-6des-*.json` hold the answer the contract validator is tested against.

## The briefs are the order's exact text

Since Bagian 2 (6 Dec 2026) each `tests/fixtures/briefs/bughunt-6des-*.txt` holds the order's sentence, character
for character, one line: `tests/test_briefs_exact.py` compares every file to it. The longer briefs these fixtures
were first written against are kept beside them as `*-lengkap.txt`; they are extra material and never replace the
exact text.

## The answers are synthetic, and say so

Every JSON here has `"source": "synthetic"` and `recorded_at`/`recorded_model` = null, because the session that
wrote them had no `ANTHROPIC_API_KEY`: no live Claude call could be made. `"note"` says in the file itself that it
is **not** a recording of Claude. `tests/test_briefs_exact.py` fails if a synthetic file is ever labelled
`claude-recording` without a date and a model.

The real recording is one command away where the key is available (Freebuff Project Secrets, never in a file):

    ANTHROPIC_API_KEY=... python3 tools/record_claude_fixtures.py            # all seven
    ANTHROPIC_API_KEY=... python3 tools/record_claude_fixtures.py k4 s2      # only those

It asks Claude once per brief, writes `"source": "claude-recording"`, `"recorded_at"` and the model into the same
file, and keeps the synthetic answer under `"synthetic_answer"` so nothing is lost. `tests/test_read_contract.py`
runs the validator against whatever the file holds; `tests/test_read_contract_replay.py` only runs the locked
contract table when a file really is a recording, and skips with that reason otherwise. A green validator test
therefore never claims a live Claude read happened.
