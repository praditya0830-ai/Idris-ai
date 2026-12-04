# Nightly scoreboard

`qa/scoreboard.py` runs the gates below against `main` and keeps a table of what still works. It is not a second CI:
it answers "did anything get worse since yesterday", with the numbers (a row that changed, not a surprise a week
later).

| gate | what it proves |
| --- | --- |
| `fast-tests` | the suite CI runs on every push still passes on `main` |
| `uji-a` | a real Uji A brief through the deployed solver's `/chat` comes back with a feature tree of at least 5 steps and numbers that all carry a `given` / `computed` / `assumed` label, and no refusal |
| `health` | the deployed solver answers `/health` |

## Run it by hand

```bash
python -m pip install pytest numpy scipy
IDRIS_SOLVER_URL=https://idris-ai-rwd6.onrender.com python -m qa.scoreboard
```

It writes `qa/scoreboard.json` (machine) and `qa/SCOREBOARD.md` (the table), prints the table, and exits non-zero only
when a gate failed.

## What a colour means

- **pass** — the gate ran and held.
- **fail** — the gate ran and something broke. The run fails.
- **skip** — the gate could not run (no `IDRIS_SOLVER_URL` in this environment, or no key). It is **not** counted as
  a pass: the scoreboard never reports what it did not measure.

The nightly workflow (`.github/workflows/nightly-scoreboard.yml`) runs at 01:00 WIB, writes the table into the run's
summary and keeps the JSON as an artifact for 30 days. To have the `uji-a` gate really run there, add the deployed
solver's URL as the repository secret `IDRIS_SOLVER_URL`; without it, the two live gates say `skip` and the table says
so.

## Adding a gate

Append to `GATES` in `qa/scoreboard.py` with a `kind` the runner knows (`pytest`, `scenario`, `http`), and add a test
in `tests/test_scoreboard.py` that drives it with an injected runner — no network, no key.
