"""Bagian B1: v1 agent alias routes.

Aliases the v1 agent surface onto the handlers that already exist, so no handler
logic is copied. Every reply is wrapped as {"api":"v1","status":<status judged
from the old reply, or "unknown">,"data":<old reply>}.

Routes:
  GET  /v1/capabilities   -> /solvers/tools (the solver catalog the agent can call)
  GET  /v1/jobs/{id}      -> design_job.status
  POST /v1/designs        -> /design/job (via design_job.handle_submit)
  POST /v1/solve/{tool}   -> /solve/{tool} (via ace_core.http_routes)
"""
from __future__ import annotations

try:
    import solvers  # noqa: F401
    from ace_core import registry
    _TOOL_NAMES = [s.get("name") for s in registry.catalog() if s.get("name")]
except Exception:
    _TOOL_NAMES = []

POST_ROUTES = ("/v1/designs",) + tuple("/v1/solve/" + n for n in _TOOL_NAMES)
AI_POST_ROUTES = ("/v1/designs",)


def _judge_status(old):
    """Judge a status from the old reply without inventing one."""
    if isinstance(old, dict):
        if isinstance(old.get("status"), str) and old.get("status"):
            return old["status"]
        if old.get("success") is True:
            return "ok"
        if old.get("success") is False:
            return "error"
    return "unknown"


def _wrapped(code, data):
    return code, {"api": "v1", "status": _judge_status(data), "data": data}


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


def handle_post(base, params):
    path = str(base or "").split("?")[0].rstrip("/")
    if path == "/v1/designs":
        try:
            import design_job
            code, body = design_job.handle_submit(params or {})
        except Exception as ex:
            return 500, {"api": "v1", "status": "error",
                         "data": {"success": False, "error": f"{type(ex).__name__}: {ex}"}}
        return _wrapped(code, body)
    if path.startswith("/v1/solve/"):
        tool = path[len("/v1/solve/"):]
        try:
            import ace_core.http_routes as ace
            res = ace.handle_post("/solve/" + tool, params or {})
        except Exception as ex:
            return 500, {"api": "v1", "status": "error",
                         "data": {"success": False, "error": f"{type(ex).__name__}: {ex}"}}
        if res is None:
            return 404, {"api": "v1", "status": "unknown",
                         "data": {"success": False, "error": "unknown solver"}}
        code, body = res
        return _wrapped(code, body)
    return None
