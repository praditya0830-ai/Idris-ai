# API v1 for agents

The `/v1/*` surface is a thin alias layer over the handlers IDRIS already
ships. No handler logic is copied: `agent_ext` calls the same functions
`/design/job`, `/solve/*` and `/solvers/tools` use, then wraps the reply.

## Wrapping

Every `/v1` reply has this shape:

```json
{"api": "v1", "status": "<judged from the old reply, or unknown>", "data": <old reply>}
```

`status` is taken from the old reply's `status` field when it is a string;
otherwise it is `ok` when `success` is true, `error` when false, and
`unknown` when neither is present. Nothing is invented.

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

Runs one solver. `tool` is a solver name from `/v1/capabilities`. Body is
the solver's input. Returns the solver result, wrapped.

## Authentication

Same as the rest of IDRIS: no per-agent token; rate limits apply per IP.
AI-spending routes (`/v1/designs`) are rate limited before the handler runs.
"""
