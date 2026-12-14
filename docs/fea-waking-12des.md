# F1–F3 of 12 Dec 2026: a waking FEA worker is not "not deployed"

Measured by Muse on 12 Dec 2026 07:57 CET: the `idris-fea` worker (Cloud Run, `min-instances 0`) takes **12.6 s**
to wake from sleep, benchmark gate included. This client waited **8 s** for `/capabilities`, so every page load
against a sleeping worker answered `{"deployed": false, ...TimeoutError}` and the Studio showed "The FEA worker is
not deployed" with the Solve button dead. Once the worker is warm the same call answers in under a second.

## F1 — the client (`fea3d.py`)

| Before | After |
|---|---|
| `CAP_TIMEOUT_S = 8.0` | `CAP_TIMEOUT_S = 30.0`, and a first call that times out is asked **once more** (`CAP_ATTEMPTS = 2`) |
| one `deployed: false` for every failure | three states: `not_configured` (URL or token empty), `waking` (timeout or dropped connection, `deployed: true`), `rejected` (HTTP 401) |
| no way to wake the worker | `GET /fea3d/wake` asks the worker's public `/health` with a 3 s wait: the request is what pulls the container out of sleep |
| a solve on a sleeping worker was a failure | a solve answers `200 {deployed: true, state: "waking", ok: false, reason}` while it boots |

The reason strings are the ones the Studio shows: `the FEA worker is starting (cold start); retry in a few seconds`,
and for a missing configuration `the FEA worker is not configured: set FEA_WORKER_URL and FEA_WORKER_TOKEN`.

Tests (`tests/test_fea3d_client.py`):

| Rule | Test |
|---|---|
| 12.6 s cold start fits the timeout | `test_the_capability_timeout_is_longer_than_the_measured_cold_start` |
| a slow first call is asked again | `test_a_worker_that_takes_12_s_is_deployed_not_missing` |
| an unanswering worker is `waking`, not missing | `test_a_worker_that_does_not_answer_is_waking_not_not_deployed` |
| empty env is `not_configured` | `test_no_env_reports_not_configured`, `test_route_answers_200_not_500_when_undeployed` |
| 401 is `rejected` | `test_rejected_token_is_a_reason_not_an_error` |
| a solve on a waking worker says so | `test_a_solve_on_a_waking_worker_says_so_without_a_failure` |
| `/fea3d/wake` calls `/health` | `test_wake_asks_the_public_health_route_without_waiting`, `test_wake_on_a_waking_worker_is_waking` |

## F2 — the Studio panel (`index.html`)

* The 3D FEA tab now calls `/fea3d/wake` first, then `/fea3d/capabilities`.
* `state: "waking"` shows "FEA worker is starting, about 15 seconds…" with a spinner, keeps Solve grey, and asks
  again every 5 s, at most 6 times. A **Retry** button does the same at once.
* Solve is enabled when the worker answers `state: "ok"`.
* "The FEA worker is not deployed" is shown only for `not_configured`; `rejected` says "FEA worker rejected the
  server's token".

Spec: `tests/f31-fea-waking.spec.mjs`, with a stub backend that answers waking, waking, then the capabilities the
worker really returned (`tests/fixtures/fea3d/capabilities.json`). It is in the gate list of
`.github/workflows/studio-tests.yml`.

## F3 — `gmsh_version` was an error message

`gmsh --version` is not a binary flag: it runs a Python script, and the worker image has no `python`, so the answer
was a traceback or "No such file or directory" and that text was reported as the gmsh version.

`fea_worker/capabilities.py` now reads the version from the Python module the worker already has
(`import gmsh; gmsh.__version__`), falls back to the CLI, and returns `null` plus `gmsh_version_note` when neither
answers. `version_from()` refuses any line that reads like an error. `tool_version()` applies the same rule to
`ccx`.

Tests (`tests/test_fea_worker.py`): `test_an_error_message_is_not_a_version`,
`test_a_missing_python_does_not_become_the_gmsh_version`, `test_the_gmsh_version_comes_from_the_module_the_worker_has`.

**The FEA worker needs a redeploy after F3** (Muse deploys `idris-fea`). Nothing else in `cad_worker` changed.
