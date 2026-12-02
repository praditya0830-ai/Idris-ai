"""POST /design/work-loop — the server runs rule 11's loop on a recipe the Studio built.

The Studio has the feature tree (the steps) and the brief; the CAD worker has the kernel; this route puts them
together and returns the loop's own report: every round, every check, what changed and why, and whether it is
`done`, `not_finished` (red checks after the 12-round safety limit) or `not_checked` (nothing measured it).

Request: {"brief": "...", "steps": [...], "max_rounds": 12, "density": 7.9}
Answer:  the report from `work_loop.run` plus the worker's state.

The route is honest with no worker configured: it returns `not_checked` with the reason instead of a build that was
never measured. It never calls an AI model.
"""
from __future__ import annotations

import given_checks
import work_loop

POST_ROUTES = ("/design/work-loop",)

MAX_STEPS = 400


def _worker():
    """The solver's CAD worker client, or None when this build does not have it (it arrives with its own PR)."""
    try:
        import cad_worker_client
        return cad_worker_client
    except ImportError:
        return None


def _build_with_worker(steps: list, checks: list, density: float | None):
    """The loop's `build` callable: apply this round's remedy to the steps and measure it on the CAD worker."""
    worker = _worker()

    def build(round_no, remedy):
        this_round = work_loop.apply_override(steps, remedy)
        sections = given_checks.sections_for(checks)
        got = worker.build(this_round, sections=sections, density=density)
        got = got if isinstance(got, dict) else {"state": "failed", "error": "the worker answered with no report"}
        return {"state": got.get("state", "failed"), "error": got.get("error") or got.get("reason"),
                "measured": got, "steps": this_round, "round": round_no}

    return build


def handle_post(base: str, params: dict):
    if base.rstrip("/") != "/design/work-loop":
        return None
    params = params if isinstance(params, dict) else {}
    brief = str(params.get("brief") or "")
    steps = params.get("steps")
    if not isinstance(steps, list) or not steps:
        return 400, {"success": False, "error": "send `steps` (the feature tree the Studio built) and `brief`"}
    if len(steps) > MAX_STEPS:
        return 400, {"success": False, "error": f"{len(steps)} steps is over the {MAX_STEPS} this route runs"}
    try:
        max_rounds = int(params.get("max_rounds") or work_loop.MAX_ROUNDS)
    except (TypeError, ValueError):
        max_rounds = work_loop.MAX_ROUNDS
    checks = given_checks.checks_from_brief(brief)
    if not checks:
        return 200, {"success": True, "status": "not_checked", "rounds": 0, "checks": None,
                     "message": ("No given number in the brief, so nothing is claimed about the sizes. "
                                 "Send the numbers the engineer gave to have them checked.")}
    worker = _worker()
    if worker is None:
        return 200, {"success": True, "status": "not_checked", "rounds": 0, "checks": None,
                     "message": ("The CAD worker client is not in this build yet, so nothing on the server measured "
                                 "this part. Nothing is claimed about its sizes.")}
    if not worker.configured():
        report = work_loop.run(brief, lambda n, r: {"state": "unavailable", "error": "no CAD worker configured"},
                               checks=checks, max_rounds=max_rounds)
        return 200, {"success": True, **report, "worker": worker.status()}
    try:
        density = float(params["density"]) if params.get("density") is not None else None
    except (TypeError, ValueError):
        density = None
    report = work_loop.run(brief, _build_with_worker(steps, checks, density), checks=checks,
                           max_rounds=max_rounds, continue_url=f"/design/work-loop?brief={len(brief)}")
    return 200, {"success": True, **report, "worker": worker.status()}
