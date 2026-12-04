"""Rule 11 on the server: a variant the engineer picked is measured and checked on the CAD worker, round by round.

`POST /design/job/<id>/build` used to build a variant and show it, and the work loop was a second button pressed
after the part was already open. Arya's decision - "tidak ada hasil sebagian" - is the opposite: a variant is built
*and* checked, and only a variant whose every given number (and the visual check) is green is `done`.

This module puts the loop behind the build:

    building -> round n · retrying -> done | not_finished (after 12 rounds) | not_checked (no kernel on the server)

Every round goes into the job's activity feed (`round: n`). The cheap rule remedy is tried first; when it cannot
help, Claude rewrites the recipe (`work_loop_ai`). The three views for the visual check come from the worker's own
`/render`, so the check judges the shape the kernel really built. With no worker configured the answer is
`not_checked` and the reason is "server kernel unavailable" - never `done`.
"""
from __future__ import annotations

import base64
import os

import cad_steps
import design_check
import given_checks
import work_loop
import work_loop_ai

STATUS_BUILDING = "building"
STATUS_RETRYING = "retrying"
STATUS_DONE = "done"
STATUS_NOT_FINISHED = "not_finished"
STATUS_NOT_CHECKED = "not_checked"

NO_KERNEL = "server kernel unavailable"


def _worker():
    try:
        import cad_worker_client
        return cad_worker_client
    except ImportError:
        return None


def kernel_status(worker=None, timeout: float = 2.0) -> dict:
    """Is the server kernel awake? A worker scaling from zero (Cloud Run `--min-instances 0`) answers 503 while
    the wasm loads; that is a cold start, not a failure, and the feed says so instead of showing a red check."""
    worker = worker or _worker()
    if worker is None:
        return {"state": "unavailable", "reason": NO_KERNEL}
    try:
        got = worker.status(timeout=timeout)
    except Exception as e:
        return {"state": "unavailable", "reason": f"{type(e).__name__}: {str(e)[:160]}"}
    return got if isinstance(got, dict) else {"state": "unavailable", "reason": "no answer from the kernel"}


def _provider_ready(provider=None) -> bool:
    """Is there an AI provider to rewrite a recipe / look at three views? A missing key is a normal answer."""
    try:
        import llm
        if provider:
            return bool(os.environ.get(llm.KEY_ENV.get(provider, "")))
        return bool(llm.provider_order())
    except Exception:
        return False


def vision_for(brief: str, provider=None, worker=None, concept=None, review=None) -> callable:
    """`vision(measured, built)` for the loop: the worker renders iso/top/side, `design_check` looks at them."""
    worker = worker or _worker()

    def look(measured, built):
        steps = (built or {}).get("steps") or []
        try:
            wk = cad_steps.to_worker(steps)
        except cad_steps.Unbuildable as e:
            return {"ok": None, "state": "unavailable", "reason": f"the views could not be rendered: {e}", "defects": []}
        renders = []
        for view in design_check.VIEWS:
            got = worker.render(wk["steps"], view=view) if worker is not None else {"state": "unavailable"}
            if got.get("state") == "ok" and got.get("bytes"):
                renders.append({"view": view, "mime": str(got.get("content_type") or "image/png"),
                                "data": base64.b64encode(got["bytes"]).decode()})
        found = (review or design_check.review)({"title": (concept or {}).get("name") or "", "feature_tree": steps},
                                                brief, concept or {}, renders, provider)
        defects = list(found.get("defects") or [])
        if found.get("state") != "running":
            return {"ok": None, "state": found.get("state") or "unavailable", "defects": [], "views": found.get("views"),
                    "reason": found.get("reason") or "the visual check did not run"}
        return {"ok": bool(found.get("ok")) and not defects, "state": "running",
                "defects": defects, "reason": "; ".join(defects[:4]) or None, "views": found.get("views"),
                "source": found.get("source")}

    return look


def ai_for(brief: str, provider=None, ask=None) -> callable:
    """`re_recipe(context)` for the loop: Claude writes the new recipe, and a recipe the worker cannot build is
    rejected before a kernel call is spent."""
    ask = ask or work_loop_ai.ask

    def rewrite(ctx):
        got = ask(ctx.get("brief") or brief, ctx.get("checks"), ctx.get("history"), ctx.get("measured"),
                  ctx.get("build_error"), ctx.get("visual"), ctx.get("tried"), provider=provider,
                  note=ctx.get("note"))
        if got.get("state") != "ok":
            return got
        ok, why = cad_steps.rebuildable(got.get("steps"))
        if not ok:
            return {"state": "failed", "error": f"the recipe uses a feature the server kernel cannot build: {why}",
                    "steps": None}
        return got

    return rewrite


def run_variant(*, brief: str, steps, provider=None, feed=None, variant: int | None = None, density=None,
                max_rounds: int = work_loop.MAX_ROUNDS, worker=None, ai=None, vision=None,
                review=None, on_round=None) -> dict:
    """The automatic loop for one variant. -> {status, rounds, checks, history, message, steps, exportable}.

    `worker`, `ai` and `vision` are injectable so a test runs the whole loop with no kernel, provider or network.
    """
    worker = worker or _worker()
    steps = [s for s in (steps if isinstance(steps, list) else []) if isinstance(s, dict)]
    if worker is None or not worker.configured():
        return {"status": STATUS_NOT_CHECKED, "rounds": 0, "max_rounds": max_rounds, "checks": None, "history": [],
                "red": [], "changed_from_given": [], "steps": steps, "exportable": False,
                "worker": {"state": "unavailable", "reason": NO_KERNEL},
                "message": (f"Not checked: {NO_KERNEL}. Nothing on the server measured this variant, so it is not "
                            "shown as done.")}
    checks = given_checks.checks_from_brief(brief)
    if not checks:
        return {"status": STATUS_NOT_CHECKED, "rounds": 0, "max_rounds": max_rounds, "checks": None, "history": [],
                "red": [], "changed_from_given": [], "steps": steps, "exportable": False,
                "message": ("No given number in the brief, so nothing is claimed about the sizes; the variant is "
                            "shown as it is, without a 'done'.")}
    sections = given_checks.sections_for(checks)

    current = {"steps": list(steps)}                 # the recipe in play: a rule remedy changes the last recipe built

    def build(round_no, remedy):
        this_round = work_loop.next_steps(current["steps"], remedy)
        try:
            wk = cad_steps.to_worker(this_round)
        except cad_steps.Unbuildable as e:
            return {"state": "failed", "error": str(e), "steps": this_round, "round": round_no}
        got = worker.build(wk["steps"], sections=sections, density=density)
        got = got if isinstance(got, dict) else {"state": "failed", "error": "the worker answered with no report"}
        if (got.get("state") or "failed") == "ok":
            current["steps"] = this_round            # the next round builds on what the kernel actually built
        return {"state": got.get("state") or "failed", "error": got.get("error") or got.get("reason"),
                "measured": got, "steps": this_round, "round": round_no}

    look = vision if vision is not None else (
        vision_for(brief, provider, worker, review=review) if _provider_ready(provider) else None)
    rewrite = ai if ai is not None else (ai_for(brief, provider) if _provider_ready(provider) else None)
    seen = {"last": None}

    def each_round(entry):
        seen["last"] = entry
        if on_round is not None:
            on_round(entry)
        if feed is not None:
            try:
                checks_now = entry.get("checks") or {}
                verdict = "every given number held" if checks_now.get("all_green") else \
                    f"{checks_now.get('failed', 0)} red, {checks_now.get('unmeasured', 0)} not measured"
                feed.add("variants", "round", f"Round {entry.get('n')}: {verdict}",
                         given_checks.summary(checks_now)[:400], variant=variant, round=entry.get("n"))
            except Exception:
                pass

    report = work_loop.run(brief, build, checks=checks, vision=look, max_rounds=max_rounds,
                           continue_url=f"/design/work-loop", on_round=each_round, re_recipe=rewrite)
    last_visual = (seen["last"] or {}).get("visual")
    visual_state = (last_visual or {}).get("state") if isinstance(last_visual, dict) else None
    out = {**report, "exportable": report.get("status") == STATUS_DONE,
           "worker": {"state": "ok"}}
    if visual_state and visual_state != "running":
        out["visual_check"] = last_visual
        out["message"] = (str(out.get("message") or "").rstrip()
                          + " The visual check did not run: " + str((last_visual or {}).get("reason")
                                                                    or "no three views were reviewed") + ".")
    elif isinstance(last_visual, dict):
        out["visual_check"] = last_visual
    return out


def apply(report: dict) -> dict:
    """The variant's own status words, from the loop's report: what the Studio and the feed show."""
    r = report or {}
    status = str(r.get("status") or STATUS_NOT_CHECKED)
    rounds = int(r.get("rounds") or 0)
    if status == STATUS_DONE:
        label = "All checks pass"
    elif status == STATUS_NOT_FINISHED:
        label = f"Not finished after {rounds} round(s) - a cek is still red"
    elif status == STATUS_NOT_CHECKED:
        label = "Not checked: " + str(r.get("message") or NO_KERNEL)[:160]
    else:
        label = status
    return {"status": status, "round": rounds, "label": label, "exportable": bool(r.get("exportable")),
            "message": r.get("message")}
