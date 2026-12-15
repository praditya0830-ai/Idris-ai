# API v1 for agents

The `/v1/*` surface is a thin alias layer over the handlers IDRIS already
ships. No handler logic is copied: `agent_ext` calls the same functions
`/design/job`, `/solve/*` and `/solvers/tools` use, then wraps the reply.

## Wrapping

Every `/v1` reply has this shape:

```json
{"api": "v1", "status": "<judged from the old reply, or unknown>", "data": <old reply>}
```

### `status`: the mapping (P11 of 14 Dec 2026)

`status` is the solver's own verdict, lifted one level. Nothing is invented.

| what the reply says | `status` |
| --- | --- |
| `verdict` = `PASS`, `PASSED`, `OK` | `pass` |
| `verdict` = `OK_WITH_WARNINGS`, `WARNING`, `WARN`, `WARNINGS` | `warning` |
| `verdict` = `RAN_NOT_JUDGED` | `not_judged` |
| `verdict` = `FAIL`, `FAILED`, `ERROR`, `REJECT`, `REJECTED` | `fail` |
| no verdict, but `status` is a word (`queued`, `done`, `pass`, `ok`, ...) | that word, with `ok`/`pass` → `pass`, `warning` → `warning`, `fail`/`error` → `fail` |
| no verdict, `ok`/`success` true (the call ran) | `unknown` **plus** `reason`: a call that ran is not a pass |
| no verdict, `ok`/`success` false (the call did not run) | `fail` **plus** the solver's errors |
| no verdict, no `status`, no `ok`/`success` | `unknown` **plus** `reason` |
| a verdict word this table does not hold | `unknown` **plus** `reason` |

So `OK_WITH_WARNINGS` (a guideline that did not pass) is never a `pass`:
the agent sees `warning`, and `data.outputs.verdict_warnings` lists the rows
with their numbers. A reply with `status: "unknown"` always carries `reason`, so
the agent can tell "the tool did not judge" from "the tool judged and failed".

### `RAN_NOT_JUDGED` (S2-2 of 15 Dec 2026)

Plain `OK` needs at least one `checks` row with a numeric value, a numeric
limit and a pass. A solver that only returns numbers or factors (no checks, or
only rows without a limit, or a watermarked screening row marked `not_checked`)
answers `RAN_NOT_JUDGED` with a top-level `reason` ("no limit/yield was given;
the numbers are returned, the result is not judged"). The v1 status is
`not_judged`: never `pass`. A solver that only returns factors
(`gear_tooth_form_iso`, ...) keeps sending its numbers under this verdict.
`fea_solid_block` always carries `method: "voxel screening"` and
`screening: true`; a `yield_MPa` / `required_sf` pair adds a stress row marked
`not_checked`, not a verdict. Strength verdicts come only from CalculiX
(`/part-check`).

## Routes

### GET /v1/capabilities

Returns the solver catalog the agent can call (`/solvers/tools`).

### GET /v1/jobs/{id}

Polls a design job. Same body as `GET /design/job/{id}`, wrapped.

### POST /v1/designs

Starts a design job. Same body and status codes as `POST /design/job`,
wrapped. Rate limited per IP like `/design/job` (it spends AI money).

Request body: `{"message": "...", "context": {...}, "measurements": {...},
"concept_count": 3, "parts": 1, "provider": "..."}`.

### POST /v1/solve/{tool}

Runs one solver. `tool` is a solver name from `/v1/capabilities`, **exactly as it
is written there**: the catalog names carry the `ace_` prefix (`ace_dfm_part`),
so both `ace_dfm_part` and `dfm_part` are accepted and run the same solver. Every
name in `/v1/capabilities` answers with something other than 404.

Body is the solver's input. Returns the solver result, wrapped.

```json
{"api": "v1", "status": "warning", "data": {"ok": true, "verdict": "OK_WITH_WARNINGS", "outputs": {"verdict_warnings": ["supported overhang: 31.6 % of the surface needs support"]}}}
```

## Authentication

Same as the rest of IDRIS: no per-agent token; rate limits apply per IP.
AI-spending routes (`/v1/designs`) are rate limited before the handler runs.
"""
