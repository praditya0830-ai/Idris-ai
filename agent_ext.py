"""Bagian B1: v1 agent alias routes.

Aliases the v1 agent surface onto the handlers that already exist, so no handler
logic is copied. Every reply is wrapped as {"api":"v1","status":<judged from the
old reply>,"data":<old reply>}.

Routes:
  GET  /v1/capabilities   -> /solvers/tools (the solver catalog the agent can call)
  GET  /v1/jobs/{id}      -> design_job.status
  POST /v1/designs        -> /design/job (via design_job.handle_submit)
  POST /v1/solve/{tool}   -> /solve/{tool} (via ace_core.http_routes)
  POST /v1/judge          -> design_gate.run_job with an outside contract and recipe

L1 of 15 Dec 2026: /v1/judge lets an outside brain (Idris-ai) supply the locked
contract and the recipe. It calls the same design_gate.run_job door with those
two injected; no judgment path is copied. The route is not an AI route: it calls
no model and spends no ai_budget. The body is capped at 200 KB and the recipe at
400 steps.

J2 of 20 Dec 2026: the body may also carry `measured`, the geometry the Studio
kernel measured on the part it really built, in the same shape `contract_check`
reads in the chat path (the worker measurement after `cad_worker_client._flat` /
`contract_check.from_worker`: bounds, volume, area, solids, planes, cylinders
with kind/diameter/center/axis/length, angles, removed, bolt_circles,
hole_counts, sections, gear). When it is there, the gate judges the contract
rows against that measurement instead of rebuilding the recipe on the server,
so a correct recipe can pass and a wrong one fails on its measured numbers.
Without it the route behaves exactly as before (server build; rows nobody could
measure stay not_checked with their reason). Client measurements are labelled
"measured (Studio kernel)", never `given`: the brief's numbers keep their own
provenance, the measured numbers are the client's kernel speaking. Verdict
blocks a client could fake (dfm, png, state) are not accepted from the body.

K1 of 19 Dec 2026 (N1 trust label): every /v1/judge verdict summary carries
`contract_basis` — "client_measured" when the contract rows were judged from
the client's `measured`, "server_built" when the server built the recipe and
measured it itself, "none" when no measurement judged the rows. It is a label
only: it never changes pass/fail, so a pass that rests on numbers the client
supplied can never read as server-verified.

P11 of 14 Dec 2026: every name the catalog lists can be called exactly as written
(`ace_dfm_part` and `dfm_part` both work), and the solver verdict is lifted into
`status` with the mapping written down in docs/api-v1-agent.md:
ok/pass/OK -> pass, fail/FAIL/ERROR -> fail, a warning verdict -> warning.
`unknown` is used only when the reply carries no verdict at all, and then a
`reason` says so.
"""
from __future__ import annotations

import copy
import json

try:
    import solvers  # noqa: F401
    from ace_core import registry
    _TOOL_NAMES = [s.get("name") for s in registry.catalog() if s.get("name")]
except Exception:
    _TOOL_NAMES = []

POST_ROUTES = (("/v1/designs", "/v1/judge")
               + tuple("/v1/solve/" + n for n in _TOOL_NAMES)
               + tuple("/v1/solve/ace_" + n for n in _TOOL_NAMES))
AI_POST_ROUTES = ("/v1/designs",)
MAX_JUDGE_BYTES = 200 * 1024
MAX_JUDGE_STEPS = 400

# The verdict words a solver can send (ace_core.contract.envelope) and the v1 status each one means.
_VERDICT_STATUS = {
    "PASS": "pass", "PASSED": "pass", "OK": "pass",
    "OK_WITH_WARNINGS": "warning", "WARNING": "warning", "WARN": "warning", "WARNINGS": "warning",
    "RAN_NOT_JUDGED": "not_judged",
    "FAIL": "fail", "FAILED": "fail", "ERROR": "fail", "REJECT": "fail", "REJECTED": "fail",
    "CONFLICT": "conflict", "NEEDS_INPUT": "needs_input", "NOT_JUDGED": "not_judged",
    "RAN_NOT_JUDGED": "not_judged", "NOT_CHECKED": "not_checked",
}
_OK_WORDS = {"ok": "pass", "pass": "pass", "passed": "pass", "ok_with_warnings": "warning",
             "warning": "warning", "warn": "warning", "ran_not_judged": "not_judged",
             "fail": "fail", "failed": "fail", "error": "fail"}


def _verdict_word(reply):
    """The solver's own verdict, as a word, or None."""
    v = reply.get("verdict") if isinstance(reply, dict) else None
    if isinstance(v, str) and v.strip():
        return v.strip()
    if isinstance(v, dict):
        for k in ("status", "result", "label", "verdict"):
            if isinstance(v.get(k), str) and v[k].strip():
                return v[k].strip()
        return ""
    return None


def _judge(reply):
    """(status, reason) for one old reply. Nothing is invented; a missing verdict gives unknown + reason."""
    if isinstance(reply, dict):
        word = _verdict_word(reply)
        if word is not None:
            mapped = _VERDICT_STATUS.get(word.upper())
            if mapped:
                return mapped, None
            return "unknown", f"solver verdict '{word}' is not in the v1 mapping"
        if isinstance(reply.get("status"), str) and reply.get("status"):
            word = str(reply["status"]).strip()
            return _OK_WORDS.get(word.lower(), word), None
        # Review 15 Dec: `ok` and `success` say the CALL worked (the solver ran), not that the design passed: a
        # bearing that misses its life still answers ok: true. Without a verdict they are never `pass`; a call that
        # did not run is still a failure of the call, reported as `fail` with the solver's own errors.
        ran = reply.get("ok") if isinstance(reply.get("ok"), bool) else reply.get("success")
        if ran is False:
            return "fail", "the call did not run: " + "; ".join(str(e) for e in (reply.get("errors") or [])[:3])
        if ran is True:
            return "unknown", "the solver ran but sent no verdict; read the checks in data before calling it a pass"
    return "unknown", "the reply carries no verdict, no ok flag and no status"


def _judge_status(old):
    """Judge a status from the old reply without inventing one (kept for callers of B1)."""
    return _judge(old)[0]


def _wrapped(code, data):
    status, reason = _judge(data)
    body = {"api": "v1", "status": status, "data": data}
    if reason:
        body["reason"] = reason
    return code, body


def handle_get(path):
    p = (path or "").split("?")[0].rstrip("/")
    if p == "/v1/capabilities":
        try:
            import ace_core.http_routes as ace
            res = ace.handle_get("/solvers/tools")
        except Exception:
            return None
        if res is None:
            return None
        code, body = res
        return _wrapped(code, body)
    if p.startswith("/v1/jobs/"):
        job_id = p[len("/v1/jobs/"):]
        try:
            import design_job
            body = design_job.status(job_id)
        except Exception:
            return None
        if body is None:
            return _wrapped(404, {"error": "unknown design job (it may have expired)"})
        return _wrapped(200, body)
    return None


def _solve(tool, params):
    """POST /solve/<tool>, and the same with the catalog's `ace_` prefix stripped (P11 alias)."""
    import ace_core.http_routes as ace
    res = ace.handle_post("/solve/" + tool, params or {})
    if res is not None and res[0] == 404 and tool.startswith("ace_"):
        res = ace.handle_post("/solve/" + tool[4:], params or {})
    return res


def _judge_fail(code, error, **extra):
    # K1: a refused call judged no rows from any measurement.
    data = {"success": False, "verdict": "FAIL", "status": "fail", "error": str(error), **extra,
            "brain": "external", "contract_basis": "none",
            "summary": {"verdict": "fail", "contract_basis": "none"}}
    code, body = _wrapped(code, data)
    body["data"] = data
    body["brain"] = "external"
    return code, body


MEASURED_SOURCE = "measured (Studio kernel)"
# The keys `contract_check` reads off a chat-path measurement. Anything else a client sends in
# `measured` (a dfm verdict, a render, a state) is dropped, never judged as if the server made it.
_MEASURED_KEYS = ("bounds", "volume", "area", "solids", "sections", "holes", "planes", "cylinders",
                  "angles", "removed", "gear", "bolt_circles", "hole_counts", "solid_count")


def _client_measured(raw):
    """(measured dict or None, error or None) for the body's optional `measured` field.

    None means the field is absent (or empty): the old server-build path. A present but malformed
    measurement is refused by name, so a broken client cannot turn into a silent not_checked.
    """
    if raw is None:
        return None, None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None, "`measured` must be the measured-geometry object, not text"
    if not isinstance(raw, dict):
        return None, "`measured` must be an object: the geometry the Studio kernel measured"
    if not raw:
        return None, None
    if isinstance(raw.get("faces"), dict):
        # The worker's nested spelling: the one adapter the chat path already uses.
        import contract_check
        raw = contract_check.from_worker(raw)
    measured = {k: copy.deepcopy(raw[k]) for k in _MEASURED_KEYS if raw.get(k) is not None}
    bounds = measured.get("bounds")
    if bounds is not None:
        ok = (isinstance(bounds, list) and len(bounds) == 2
              and all(isinstance(side, list) and len(side) == 3
                      and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in side)
                      for side in bounds))
        if not ok:
            return None, "`measured.bounds` must be [[minx, miny, minz], [maxx, maxy, maxz]] in mm"
    for key in ("planes", "cylinders", "angles", "removed", "bolt_circles", "hole_counts", "holes"):
        if measured.get(key) is not None and not isinstance(measured[key], list):
            return None, f"`measured.{key}` must be a list, the way the worker measurement carries it"
    if not measured:
        return None, ("`measured` carries none of the measured-geometry keys contract_check reads "
                      f"({', '.join(_MEASURED_KEYS)})")
    measured["state"] = "ok"
    measured["source"] = MEASURED_SOURCE
    return measured, None


# K1 (N1): the measurement keys that mean a part was really measured, the same
# evidence design_gate counts as built/measured. A failed build carries none.
_BASIS_KEYS = ("bounds", "volume", "area", "solids", "solid_count", "sections",
               "planes", "cylinders", "angles", "removed", "bolt_circles",
               "hole_counts", "holes", "gear")


def _contract_basis(job, client_measured):
    """K1 trust label for the verdict summary; a label only, never a verdict input.

    "client_measured" when the rows were judged from the client's `measured`
    (the measurement the gate actually used is in the job), "server_built"
    when the server built the recipe and measured it, "none" when the job
    carries no measurement (build failed, or the gate stopped before any
    measurement judged the rows).
    """
    measured = job.get("measured") if isinstance(job, dict) else None
    if not isinstance(measured, dict) or measured.get("state") == "failed":
        return "none"
    if not any(measured.get(k) not in (None, [], {}) for k in _BASIS_KEYS):
        return "none"
    return "client_measured" if client_measured else "server_built"


def _judge_reply(code, job, brief="", measured_source=None, client_measured=False):
    """Wrap a design_gate reply using the v1 verdict mapping already in this module.

    S3-2/L1b of 15 Dec 2026: every returned row is decorated with the one decision row format
    (measured, limit, origin, comparison, repairable_by, reason, suggestion_hint) and the same rows
    are exposed at data.items and data.result.items. No verdict from the check -> the existing mapping
    returns `unknown` with its reason; the route never turns a missing verdict into a pass.
    """
    result = job.get("result") if isinstance(job.get("result"), dict) else {}
    rows = result.get("items") if isinstance(result.get("items"), list) else []
    sanity = result.get("sanity") if isinstance(result.get("sanity"), list) else []
    all_rows = list(rows)
    try:
        import decision_format
        rows = decision_format.decorate(rows, brief)
        sanity = decision_format.decorate(list(sanity), brief)
        all_rows = ([r for r in rows if r.get("kind") != "sanity"] + sanity) if sanity else list(rows)
        if isinstance(result, dict) and result:
            result["items"] = rows
            result["sanity"] = sanity
    except Exception:
        pass
    if measured_source:
        # J2: the numbers these rows were judged against came from the client's kernel. That label
        # travels on every row; it never rewrites a row's origin/provenance (the brief's own numbers
        # stay `given`, a measured number is never labelled `given`).
        for r in all_rows:
            if isinstance(r, dict):
                r["measured_source"] = measured_source
    verdict = result.get("verdict") if isinstance(result, dict) else None
    probe = {"verdict": verdict} if isinstance(verdict, str) and verdict else {}
    code, body = _wrapped(code if code is not None else 200, probe)
    # K1 (N1): the trust label rides the verdict summary at every level a reader
    # already looks (data, data.result, data.summary, contract.check) so a pass
    # judged from client-supplied numbers cannot be read as server-verified.
    # It is written after the verdict is decided and changes no pass/fail.
    basis = _contract_basis(job, client_measured)
    summary = {"verdict": body.get("status"), "contract_basis": basis}
    if isinstance(result, dict) and isinstance(result.get("counts"), dict):
        summary["counts"] = result["counts"]
    data = {**job, "brain": "external", "items": all_rows,
            "contract_basis": basis, "summary": summary}
    if measured_source:
        data["measured_source"] = measured_source
    if isinstance(result, dict) and result:
        data["result"] = {**result, "items": rows, "sanity": sanity,
                          "contract_basis": basis, "summary": summary}
    contract = data.get("contract")
    if isinstance(contract, dict) and isinstance(contract.get("check"), dict):
        data["contract"] = {**contract, "check": {**contract["check"],
                                                  "contract_basis": basis}}
    body["data"] = data
    body["brain"] = "external"
    return code, body


def _judge_external(params):
    """POST /v1/judge {contract, recipe, rounds: 1, measured?} -> the gate runs with both injected.

    The contract and recipe come from the outside brain; `design_gate.run_job` still does the build, the
    measurement and `contract_check`. A step type the worker schema does not hold is refused by name,
    before any build is spent. J2: with `measured` (the Studio kernel's measurement of the part it
    built) the gate's build is that measurement, so contract rows are judged on the real geometry;
    without it the server builds the recipe as before.
    """
    if not isinstance(params, dict):
        return _judge_fail(400, "body must be a JSON object")
    try:
        size = len(json.dumps(params, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    except (TypeError, ValueError):
        return _judge_fail(400, "body must be JSON-serialisable")
    if size > MAX_JUDGE_BYTES:
        return _judge_fail(413, f"request is {size} bytes; the /v1/judge limit is {MAX_JUDGE_BYTES} bytes (200 KB)")
    contract = params.get("contract")
    recipe = params.get("recipe")
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except ValueError:
            contract = None
    if isinstance(recipe, str):
        try:
            recipe = json.loads(recipe)
        except ValueError:
            recipe = None
    if not isinstance(contract, dict):
        return _judge_fail(400, "send `contract`: the locked contract object")
    if not isinstance(recipe, dict):
        return _judge_fail(400, "send `recipe`: the recipe object")
    steps = recipe.get("steps")
    if not isinstance(steps, list) or not steps:
        return _judge_fail(400, "the recipe has no steps")
    if len(steps) > MAX_JUDGE_STEPS:
        return _judge_fail(400, f"the recipe has {len(steps)} steps; the /v1/judge limit is {MAX_JUDGE_STEPS} steps")
    try:
        import design_pipeline
        import recipe_from_claude as rfc
        schema = design_pipeline.capabilities_schema()
        caps = {str(c).lower() for c in (rfc.capabilities_from(schema) or rfc.DEFAULT_CAPABILITIES)}
    except Exception:
        caps = set()
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            return _judge_fail(200, f"step {i + 1} is not an object")
        typ = str(step.get("type") or "").strip().lower()
        sid = str(step.get("id") or f"step {i + 1}")
        if caps and typ not in caps:
            return _judge_fail(200, f"step {sid} uses type '{typ or '?'}' which is not in the worker schema",
                               step=sid, type=typ or None)
    measured, measured_error = _client_measured(params.get("measured"))
    if measured_error:
        return _judge_fail(400, measured_error)
    brief = str(contract.get("brief_text") or params.get("brief_text") or contract.get("brief") or "").strip()
    if not brief:
        return _judge_fail(400, "the contract needs `brief_text`: the brief the contract was locked from")
    answer = {"items": contract.get("items") or []}
    if isinstance(contract.get("ignored"), list) and contract.get("ignored"):
        answer["ignored"] = contract.get("ignored")

    def ask_read(system, user):
        return json.dumps(answer, ensure_ascii=False)

    def ask_recipe(payload):
        return copy.deepcopy(recipe)

    try:
        import design_gate
        # J2: with `measured` the part already exists in the Studio kernel and its measurement is
        # judged; without it the gate builds the recipe on the server exactly as before.
        job = design_gate.run_job(brief, ask_read=ask_read, ask_recipe=ask_recipe, rounds=1,
                                  measured=measured)
    except Exception as ex:
        return _judge_fail(500, f"{type(ex).__name__}: {ex}")
    return _judge_reply(200, job, brief, measured_source=MEASURED_SOURCE if measured is not None else None,
                        client_measured=measured is not None)


def handle_post(base, params):
    path = str(base or "").split("?")[0].rstrip("/")
    if path == "/v1/judge":
        return _judge_external(params if isinstance(params, dict) else {})
    if path == "/v1/designs":
        try:
            import design_job
            code, body = design_job.handle_submit(params or {})
        except Exception as ex:
            return 500, {"api": "v1", "status": "fail", "reason": "the design job handler raised",
                         "data": {"success": False, "error": f"{type(ex).__name__}: {ex}"}}
        return _wrapped(code, body)
    if path.startswith("/v1/solve/"):
        tool = path[len("/v1/solve/"):]
        try:
            res = _solve(tool, params)
        except Exception as ex:
            return 500, {"api": "v1", "status": "fail", "reason": "the solver handler raised",
                         "data": {"success": False, "error": f"{type(ex).__name__}: {ex}"}}
        if res is None:
            return 404, {"api": "v1", "status": "unknown", "reason": "unknown solver name",
                         "data": {"success": False, "error": "unknown solver"}}
        code, body = res
        return _wrapped(code, body)
    return None
