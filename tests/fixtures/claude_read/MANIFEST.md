# Claude read fixtures

`bughunt-6des-*.json` hold the answer the contract validator is tested against. **They are synthetic, not
recordings of Claude** (`"source": "synthetic"`), because the sandbox this was written in has no
`ANTHROPIC_API_KEY`: no live Claude call could be made or recorded.

The real recording is one command away where a key is available:

    ANTHROPIC_API_KEY=... python3 tools/record_claude_fixtures.py

It asks Claude once per brief in `tests/fixtures/briefs/bughunt-6des-*.txt`, writes the answer back into the same
file with `"source": "claude-recording"`, `"recorded_at"` and the model name, and keeps the synthetic answer under
`"synthetic_answer"` so nothing is lost. `tests/test_read_contract.py` runs the validator against whatever the file
holds; `tests/test_read_contract_replay.py` only runs the locked-contract table when a file really is a recording,
and skips with that reason otherwise. A green validator test therefore never claims a live Claude read happened.
