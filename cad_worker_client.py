"""The solver's door to the CAD worker (the kernel on the server, `cad_worker/`).

`IDRIS_CAD_WORKER_URL` + `IDRIS_CAD_WORKER_TOKEN` turn this on. Unset, unreachable or not ready is a normal answer:
the design keeps going in the Studio's browser, and every number that needed the server kernel is reported as
unmeasured, with the reason. It never guesses a measurement.

Every call returns a dict. `state` is `ok`, `unavailable` (no worker configured) or `failed` (worker said no, with
`error`), so a caller can say what happened without catching exceptions.
"""
import json
import os
import urllib.error
import urllib.request

URL_ENV = "IDRIS_CAD_WORKER_URL"
TOKEN_ENV = "IDRIS_CAD_WORKER_TOKEN"
TIMEOUT_ENV = "IDRIS_CAD_WORKER_TIMEOUT_S"
DEFAULT_TIMEOUT_S = 300.0          # a cold kernel is ~20 s, a big build a few minutes; not a design limit


def url() -> str:
    return (os.environ.get(URL_ENV) or "").strip().rstrip("/")


def configured() -> bool:
    return bool(url())


def _timeout() -> float:
    try:
        got = float(os.environ.get(TIMEOUT_ENV) or DEFAULT_TIMEOUT_S)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_S
    return got if got > 0 else DEFAULT_TIMEOUT_S


def _call(path: str, body: dict | None = None, raw: bool = False, timeout: float | None = None) -> dict:
    base = url()
    if not base:
        return {"state": "unavailable", "reason": f"{URL_ENV} is not set, so nothing was measured on the server"}
    headers = {"content-type": "application/json"}
    token = os.environ.get(TOKEN_ENV) or ""
    if token:
        headers["x-idris-token"] = token
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data, headers, method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout or _timeout()) as r:
            payload = r.read()
            if raw:
                return {"state": "ok", "bytes": payload, "content_type": r.headers.get("content-type")}
            got = json.loads(payload.decode() or "{}")
            got.setdefault("state", "ok")
            return got
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = (json.loads(e.read().decode() or "{}").get("error") or "")[:300]
        except Exception:
            pass
        return {"state": "failed", "http": e.code, "error": detail or f"the worker answered HTTP {e.code}"}
    except Exception as e:
        return {"state": "failed", "error": f"the CAD worker could not be reached ({type(e).__name__}: {str(e)[:180]})"}


def _flat(got: dict) -> dict:
    """The worker's `faces` block, lifted to the top level where the judge reads it.

    `contract_check.cylinders()` reads `measured["cylinders"]`, `planes()` reads `measured["planes"]` and the rest,
    while `/build` answers `faces: {cylinders, planes, hole_counts, bolt_circles, removed}`. Nothing joined the two,
    so through this client every shape and count check saw no face at all: the seven-brief run of 7 Dec 2026
    reported "the kernel found 0" holes on parts whose `holes` list held all eight. The fix is here, once, at the
    adapter, and the nested block is kept for the UI.
    """
    if not isinstance(got, dict):
        return got
    faces = got.get("faces")
    if isinstance(faces, dict):
        for key in ("cylinders", "planes", "angles", "hole_counts", "bolt_circles", "removed", "gear"):
            if key in faces and key not in got:
                got[key] = faces[key]
    return got


def health(timeout: float | None = None) -> dict:
    return _call("/health", timeout=timeout)


def capabilities(timeout: float | None = None) -> dict:
    """`GET /capabilities`: the steps the worker builds and the schema of every step's parameters."""
    return _call("/capabilities", timeout=timeout)


def code(source: str, params: dict | None = None, render=None, timeout: float | None = None) -> dict:
    """`POST /code`: one replicad part run in the isolated runner, then measured and rendered by the worker.

    The worker measures the STEP the runner returns, so this answer carries the same `volume`, `bounds`, `faces` and
    `sections` a feature recipe's build does - the contract is judged on the numbers, whichever path built them.
    """
    body = {"code": str(source or ""), "params": {k: v for k, v in (params or {}).items()}}
    if render:
        body["render"] = list(render)
    return _flat(_call("/code", body, timeout=timeout))


def build(steps, sections=None, probes=None, density=None, render=None, dfm=None, mesh=False) -> dict:
    """Build a recipe and measure it. -> {state, volume, sections, holes, probes, dfm?, png?, mesh?}

    `dfm` (Part 3a of 5 Dec 2026) is `{"process": ..., "powder_escape_min_mm": ...}` from `physics.dfm_rules`:
    the worker then judges the built solid with the rules that need geometry (a closed internal cavity), and its
    `dfm.checks` come back beside the measurements. Without it no DFM rule runs and nothing is claimed.

    `mesh` (Part 1 of 10 Dec 2026) asks for the built solid as a binary STL (`{format, b64, triangles, bytes}`). The
    Studio draws that mesh; it never builds the recipe again in the browser.
    """
    if not isinstance(steps, list) or not steps:
        return {"state": "failed", "error": "the recipe has no steps"}
    measure = {}
    if sections:
        measure["sections"] = sections
    if probes:
        measure["probes"] = probes
    if density:
        measure["density"] = density
    body = {"steps": steps, "measure": measure}
    if render:
        body["render"] = list(render)
    if dfm:
        body["dfm"] = dict(dfm)
    if mesh:
        body["mesh"] = True
    return _flat(_call("/build", body))


def measure(steps, sections=None, probes=None, density=None, dfm=None) -> dict:
    body = {"steps": steps, "measure": {}}
    if sections:
        body["measure"]["sections"] = sections
    if probes:
        body["measure"]["probes"] = probes
    if density:
        body["measure"]["density"] = density
    if dfm:
        body["dfm"] = dict(dfm)
    return _flat(_call("/measure", body))


def render(steps, view="iso") -> dict:
    """-> {state, bytes: PNG}"""
    return _call("/render", {"steps": steps, "view": view}, raw=True)


def step_file(steps) -> dict:
    """-> {state, base64, bytes}"""
    return _call("/step", {"steps": steps})


def status(timeout: float = 2.0) -> dict:
    """One line for the health endpoint: is the server kernel there, and what does it build.

    Short timeout on purpose: `/health` must not hang for minutes because a worker is down.
    """
    got = health(timeout=timeout)
    if got.get("state") != "ok":
        return {"state": got.get("state"), "reason": got.get("reason") or got.get("error") or "", "url": url() or None}
    return {"state": "ok", "kernel": got.get("kernel"), "commit": got.get("commit"), "url": url(),
            "uptime_s": got.get("uptime_s")}


def assembly(parts, gap_min=None) -> dict:
    """`POST /assembly`: do the parts interfere, how far apart are they, are the interface holes on one axis?

    Each part is `{"name": ..., "steps": [...]}`. The volume of two parts' intersection must be 0; the worker
    measures that on the built solids, so an assembly is checked where the parts are built.
    """
    body = {"parts": [{"name": str(p.get("name")), "steps": p.get("steps") or []} for p in (parts or [])]}
    if gap_min is not None:
        body["gap_min"] = gap_min
    return _call("/assembly", body)
