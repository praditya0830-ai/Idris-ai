"""Bagian B1: v1 agent alias routes.

Aliases the v1 agent surface onto the handlers that already exist, so no handler
logic is copied. Every reply is wrapped as {"api":"v1","status":<judged from the
old reply>,"data":<old reply>}.

Routes:
  GET  /v1/capabilities   -> /solvers/tools (the solver catalog the agent can call)
  GET  /v1/jobs/{id}      -> design_job.status
  POST /v1/designs        -> /design/job (via design_job.handle_submit)
  POST /v1/solve/{tool}   -> /solve/{tool} (via ace_core.http_routes)

P11 of 14 Dec 2026: every name the catalog lists can be called exactly as written
(`ace_dfm_part` and `dfm_part` both work), and the solver verdict is lifted into
`status` with the mapping written down in docs/api-v1-agent.md:
ok/pass/OK -> pass, fail/FAIL/ERROR -> fail, a warning verdict -> warning.
`unknown` is used only when the reply carries no verdict at all, and then a
`reason` says so.
"""
from __future__ import annotations

try:
    import solvers  # noqa: F401
    from ace_core import registry
    _TOOL_NAMES = [s.get("name") for s in registry.catalog() if s.get("name")]
except Exception:
    _TOOL_NAMES = []

POST_ROUTES = (("/v1/designs",)
               + tuple("/v1/solve/" + n for n in _TOOL_NAMES)
               + tuple("/v1/solve/ace_" + n for n in _TOOL_NAMES))
AI_POST_ROUTES = ("/v1/designs",)

# The verdict words a solver can send (ace_core.contract.envelope) and the v1 status each one means.
_VERDICT_STATUS = {
    "PASS": "pass", "PASSED": "pass", "OK": "pass",
    "OK_WITH_WARNINGS": "warning", "WARNING": "warning", "WARN": "warning", "WARNINGS": "warning",
    "RAN_NOT_JUDGED": "not_judged",
    "FAIL": "fail", "FAILED": "fail", "ERROR": "fail", "REJECT": "fail", "REJECTED": "fail",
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


def handle_post(base, params):
    path = str(base or "").split("?")[0].rstrip("/")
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
