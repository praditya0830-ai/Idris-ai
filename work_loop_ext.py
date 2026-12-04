"""POST /design/work-loop — the server runs rule 11's loop on a recipe the Studio built.

The Studio has the feature tree (the steps) and the brief; the CAD worker has the kernel; this route puts them
together and returns the loop's own report: every round, every check, what changed and why, and whether it is
`done`, `not_finished` (red checks after the 12-round safety limit) or `not_checked` (nothing measured it).

Request: {"brief": "...", "steps": [...], "max_rounds": 12, "density": 7.9, "provider": "claude"}
Answer:  the report from `work_loop.run` plus the worker's state.

The steps are the Studio's feature vocabulary (`feature_recipe`); `cad_steps` translates them into the words the
worker's kernel builds, so one recipe is measured by the same kernel that built the part. It never invents a
number, and it never calls a build done while a check is red.

What it does call, when the cheap rule remedy cannot make the part pass, is a model: Claude rewrites the recipe
(`work_loop_ai`, effort `high`, >= 16k tokens, a different approach than any tried), and the three views the worker
renders are reviewed by `design_check` at effort `medium`. With no provider configured those two steps are skipped
and the report says the visual check did not run, instead of claiming it passed.

A part whose variant was built by a design job does not need this route: `POST /design/job/<id>/build` runs the
same loop (`design_loop`) on its own, so a variant is never shown as done before it was checked.
"""
from __future__ import annotations

import cad_steps
import given_checks
import work_loop
import work_loop_ai

POST_ROUTES = ("/design/work-loop",)

MAX_STEPS = 400


def handle_get(path: str):
    """GET /design/proven: the library of designs that passed every given number."""
    if path.split("?")[0].rstrip("/") != "/design/proven":
        return None
    try:
        import proven_designs
        return 200, {"success": True, "designs": proven_designs.list_proven()}
    except Exception as e:
        return 200, {"success": True, "designs": [], "reason": f"the library could not be read ({type(e).__name__})"}


def _worker():
    """The solver's CAD worker client, or None when this build does not have it (it arrives with its own PR)."""
    try:
        import cad_worker_client
        return cad_worker_client
    except ImportError:
        return None


def _provider_ready(provider=None) -> bool:
    try:
        import llm
        import os
        if provider:
            return bool(os.environ.get(llm.KEY_ENV.get(provider, "")))
        return bool(llm.provider_order())
    except Exception:
        return False


def _build_with_worker(steps: list, checks: list, density: float | None):
    """The loop's `build` callable: this round's recipe (rule remedy or Claude's) built and measured on the worker.

    `current` is the recipe in play: a rule remedy changes the numbers of the recipe that was just built, so after
    Claude rewrote the recipe the next round still builds Claude's recipe (it does not fall back to the first one).
    """
    worker = _worker()
    current = {"steps": list(steps)}

    def build(round_no, remedy):
        this_round = work_loop.next_steps(current["steps"], remedy)
        sections = given_checks.sections_for(checks)
        try:
            wk = cad_steps.to_worker(this_round)
        except cad_steps.Unbuildable as e:
            return {"state": "failed", "error": str(e), "steps": this_round, "round": round_no}
        got = worker.build(wk["steps"], sections=sections, density=density)
        got = got if isinstance(got, dict) else {"state": "failed", "error": "the worker answered with no report"}
        if (got.get("state") or "failed") == "ok":
            current["steps"] = this_round            # the next round builds on what the kernel actually built
        return {"state": got.get("state", "failed"), "error": got.get("error") or got.get("reason"),
                "measured": got, "steps": this_round, "round": round_no}

    return build


def _ai(provider):
    """The loop's `re_recipe` callable, or None when no provider is configured."""
    if not _provider_ready(provider):
        return None

    def rewrite(ctx):
        got = work_loop_ai.ask(ctx.get("brief"), ctx.get("checks"), ctx.get("history"), ctx.get("measured"),
                               ctx.get("build_error"), ctx.get("visual"), ctx.get("tried"), provider=provider,
                               note=ctx.get("note"))
        if got.get("state") != "ok":
            return got
        ok, why = cad_steps.rebuildable(got.get("steps"))
        if not ok:
            return {"state": "failed", "error": f"the recipe uses a feature the server kernel cannot build: {why}"}
        return got

    return rewrite


def _vision(provider, brief):
    """The loop's `vision` callable: the worker renders the three views and `design_check` looks at them."""
    if not _provider_ready(provider):
        return None
    import design_loop
    return design_loop.vision_for(brief, provider)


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
    provider = str(params.get("provider") or "") or None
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
                           max_rounds=max_rounds, continue_url="/design/work-loop?brief=" + str(len(brief)),
                           re_recipe=_ai(provider), vision=_vision(provider, brief))
    # Bagian 3, PR 4: a design that passed every given number is kept as an example for its family; a design that
    # did not pass is not kept at all (proven_designs.store refuses it, and says why).
    kept = {"stored": False, "reason": "not run: the loop did not finish green", "key": None}
    try:
        import proven_designs
        import os
        used_steps = report.get("steps") or steps
        kept = proven_designs.store(brief, report, used_steps,
                                    params=params.get("params") if isinstance(params.get("params"), dict) else None,
                                    commit=os.environ.get("IDRIS_COMMIT") or None)
    except Exception as e:
        kept = {"stored": False, "reason": f"the library could not be written ({type(e).__name__})", "key": None}
    return 200, {"success": True, **report, "worker": worker.status(), "proven": kept}
