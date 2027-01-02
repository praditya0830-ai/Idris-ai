# /v1/cad and the IDRIS MCP server (2 Jan 2027, Muse queue item 5)

An agent designs through IDRIS without the Studio and without writing CAD code. It sends the **Studio's own recipe**
and gets the numbers the Studio shows for it: the build runs the Studio's feature-tree code (`cad_worker/studio_build.mjs`,
a pinned verbatim copy of Idris-studio `kernel/build-worker.mjs`, checked by sha256 at load) on the server kernel.

## Routes

`Authorization: Bearer <IDRIS API key>` on every call. Keys are per user: `IDRIS_API_KEYS=label:sha256(key),…` on the
solver (only the hash is stored). Without it the routes answer **503, closed**. `IDRIS_API_RATE_PER_MIN` (default 60)
per key. The solver forwards to the CAD worker (`IDRIS_CAD_WORKER_URL`, `IDRIS_CAD_WORKER_TOKEN`).

| route | body | answer `data` |
|---|---|---|
| `POST /v1/cad/part` | `{"part": {name, material, params, features}, "export": "step"?}` | `volume_mm3`, `mass_g` (Studio material table), `material`, `bounds`, `steps` (each step ok/error/note), `step` (base64) |
| `POST /v1/cad/assembly` | `{"assembly": {params: [{name, value}], comps: [{name, part, t: [x, y, z] or expressions, rx, ry, rz}]}, "export": "step"?}` | `components` (placed volume, mass, `t`), `interference` (OpenCascade common volume per pair), `total_mass_g`, `bom`, `param_errors`, `step` |

`status`: `built` (every step of every part built), `fail` (with `reason`: the step or component), `unavailable` (no
worker). A built model is **not a pass**: strength comes from `/v1/solve` and `/v1/judge`.

Change a parameter = send the recipe again with the new value (the part's `params`, or the assembly's `params`, which
drive position expressions such as `"-gap/2"` and part fields such as `"gap+80"`).

## MCP server

`mcp/idris_mcp.mjs` (node ≥ 18, no dependencies, stdio JSON-RPC, MCP 2025-06-18):

```json
{"mcpServers": {"idris": {"command": "node", "args": ["/path/to/Idris-ai/mcp/idris_mcp.mjs"],
  "env": {"IDRIS_API_URL": "https://idris-ai-rwd6.onrender.com", "IDRIS_API_KEY": "<your key>"}}}}
```

Tools: `idris_build_part`, `idris_build_assembly` (both with optional `step_path` to write the STEP file),
`idris_solve`, `idris_capabilities`. Each is one /v1 call; `isError` is true for a refused key, a failed step or no worker.

## Proof

- `cad_worker/tests/studio_api.test.mjs`: the five-part assembly (gap 140 and 160) and the mitred frame give the
  numbers the Studio page measured (shaft 107 992.247 / 117 809.725 mm³, frame 1 527 360 mm³).
- `tests/test_v1_cad_mcp_live.py` (e2e-real-kernel job): main.py on a local port, the real CAD worker, the MCP server
  over stdio; keys checked, part + parameter change, assembly + interference + STEP, the same numbers through MCP.
- `tests/test_cad_v1_auth.py`: closed without keys, unknown key 401, no worker → `unavailable`.

## Deploy (Arya)

1. CAD worker: redeploy `idris-cad-worker` from main (it now carries `studio_build.mjs`).
2. Solver (Render): set `IDRIS_API_KEYS` (label:sha256 of each key you hand out) and make sure `IDRIS_CAD_WORKER_URL`
   and `IDRIS_CAD_WORKER_TOKEN` are set. Make a key: `python3 -c "import secrets,hashlib;k='idris_'+secrets.token_hex(16);print(k, hashlib.sha256(k.encode()).hexdigest())"` —
   give the key to the user, put only `label:<hash>` in Render.

## Live proof without a key in any chat (Muse, retest 6o)

1. Arya, once: make a key on his own machine (command above). Put **the key** in GitHub → Idris-ai → Settings →
   Secrets and variables → Actions → New repository secret `IDRIS_API_TEST_KEY`, and **only** `muse:<sha256>` in
   Render's `IDRIS_API_KEYS`. Redeploy the CAD worker and the solver.
2. Muse: GitHub → Idris-ai → Actions → **Live /v1 + MCP proof** → Run workflow. The log prints each check with the
   live number (key masked): 401 without/with a wrong key, five-part assembly gap 140 (Shaft 107 992.247 mm³, pedestals
   ±70, no interference, STEP), gap 160 (117 809.725 mm³, ±80), and the same through the MCP server over stdio with the
   STEP written to a file. Last line: `LIVE /v1 + MCP PROOF on …: 15/15 passed`.
3. To call it by hand (curl, an MCP client), Muse needs the key itself: Arya hands it over outside the chat (a
   password manager share), never pasted into a chat, a PR or a doc.
