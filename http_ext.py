"""Route hook: routes that live in their own small module register themselves here.

Why: main.py is large and every section of the task document that adds a route would otherwise edit the same
lines (the /health list and the POST_ROUTES tuple), so two open pull requests would always conflict. main.py
asks this module first, and a section adds one small file instead:

    shape_ext.py      Bagian H  (goals -> measurable objectives, shape families)
    assembly_ext.py   Bagian E  (POST /assembly/design)
    report_ext.py     Bagian D  (POST /report/part, 2D drawings, STEP in)

A module may define `POST_ROUTES` (a tuple of paths it answers), `handle_get(path)` and
`handle_post(base, params)`, each returning `(status, payload)` or None. A missing module is simply skipped, so
the order in which the pull requests are merged does not matter.
"""
from __future__ import annotations

import contextvars
import importlib

MODULES = ("design_ext", "shape_ext", "assembly_ext", "report_ext", "vision_ext", "design_report",
           "fea3d_ext", "work_loop_ext", "trace_ext", "account_ext", "agent_ext", "shaft_api", "cad_v1_ext")
# trace_ext sits before account_ext: account_ext answers every /v1/account/designs/<id> path, and the history and
# diff routes (/v1/account/designs/<id>/versions, /diff) must reach trace_ext first.

# Review of PR #5-#8, item 7a: module routes that can call a paid provider. main.py rate limits these per IP
# before it hands the request over, exactly like /chat. A module may also name its own with AI_POST_ROUTES.
AI_POSTS = ("/assembly/plan", "/assembly/design", "/shape/families", "/vision/read", "/vision/job")

# The request headers of the current HTTP request (lower-case keys). ThreadingHTTPServer handles one request
# per thread and contextvars are per thread, so a module route can read the Authorization header without
# changing every handle_get/handle_post signature.
_REQUEST_HEADERS = contextvars.ContextVar("idris_request_headers", default={})


def set_request_headers(headers) -> None:
    _REQUEST_HEADERS.set({str(k).lower(): str(v) for k, v in dict(headers or {}).items()})


def request_headers() -> dict:
    return _REQUEST_HEADERS.get() or {}


def _mods():
    """Yield the modules that exist in this checkout (a section that is not merged yet is skipped)."""
    for name in MODULES:
        try:
            yield importlib.import_module(name)
        except ImportError:
            continue


def calls_ai(base: str) -> bool:
    """True when a module route can spend AI money: the caller rate limits it per IP first."""
    if base in AI_POSTS or is_design_build(base):
        return True
    return any(base in tuple(getattr(m, "AI_POST_ROUTES", ())) for m in _mods())


def is_design_feedback(base: str) -> bool:
    """True for /design/job/<id>/feedback (review of PR #5-#8, item 8): the browser posts a round's results."""
    p = str(base or "").rstrip("/")
    return p.startswith("/design/job/") and p.endswith("/feedback")


def is_design_choice(base: str) -> bool:
    """True for /design/job/<id>/choose: rule A's show-and-choose stage ends there."""
    p = str(base or "").rstrip("/")
    return p.startswith("/design/job/") and p.endswith("/choose")


def is_design_build(base: str) -> bool:
    """True for /design/job/<id>/build: rule 10 builds only the variant the engineer picked."""
    p = str(base or "").rstrip("/")
    return p.startswith("/design/job/") and p.endswith("/build")


def is_design_variants(base: str) -> bool:
    """True for /design/job/<id>/variants: the count, while the Variants stage has not started."""
    p = str(base or "").rstrip("/")
    return p.startswith("/design/job/") and p.endswith("/variants")


def is_design_stop(base: str) -> bool:
    """True for /design/job/<id>/stop: rule 9's Stop, which keeps the variants already made."""
    p = str(base or "").rstrip("/")
    return p.startswith("/design/job/") and p.endswith("/stop")


def is_design_recheck(base: str) -> bool:
    """True for /design/job/<id>/recheck: the edited feature tree, built, measured and judged again.

    Review r23 of 10 Dec 2026: this route had a handler in `design_job` but no entry here, so main.py's gate
    answered 404 before the handler could run, and the Studio's contract panel never got a recheck row.
    """
    p = str(base or "").rstrip("/")
    return p.startswith("/design/job/") and p.endswith("/recheck")


def is_assembly_review(base: str) -> bool:
    """True for /assembly/job/<id>/review: the review gate before a job assembles anything."""
    p = str(base or "").rstrip("/")
    return p.startswith("/assembly/job/") and p.endswith("/review")


def is_assembly_control(base: str) -> bool:
    """True for /assembly/job/<id>/pause and /resume: rule C's pause between parts."""
    p = str(base or "").rstrip("/")
    return p.startswith("/assembly/job/") and (p.endswith("/pause") or p.endswith("/resume"))


def is_assembly_choice(base: str) -> bool:
    """True for /assembly/job/<id>/choose: rule B's per-part choice and rule C's swap."""
    p = str(base or "").rstrip("/")
    return p.startswith("/assembly/job/") and p.endswith("/choose")


def known_post(base: str) -> bool:
    """True when one of the modules answers this POST path: main.py's route gate asks this first."""
    if (is_design_feedback(base) or is_design_choice(base) or is_design_build(base)
            or is_design_variants(base) or is_design_stop(base) or is_design_recheck(base)
            or is_assembly_review(base) or is_assembly_control(base) or is_assembly_choice(base)):
        return True
    for m in _mods():
        if base in tuple(getattr(m, "POST_ROUTES", ())):
            return True
    return False


def handle_get(path: str):
    for m in _mods():
        fn = getattr(m, "handle_get", None)
        if fn is None:
            continue
        res = fn(path)
        if res is not None:
            return res
    return None


def handle_post(base: str, params: dict):
    if is_design_feedback(base):
        import design_job                  # the job owns its feedback route
        return design_job.handle_feedback(base, params)
    if is_design_choice(base):
        import design_job                  # rule A's show-and-choose stage
        return design_job.handle_choice(base, params)
    if is_design_build(base):
        import design_job                  # rule 10: build the picked variant only
        return design_job.handle_build(base, params)
    if is_design_variants(base):
        import design_job                  # rule A: the count, before the Variants stage starts
        return design_job.handle_variants(base, params)
    if is_design_stop(base):
        import design_job                  # rule 9: stop, and keep what is already made
        return design_job.handle_stop(base, params)
    if is_design_recheck(base):
        import design_job                  # Bagian 4: an edited tree, built and judged on the server
        return design_job.handle_recheck(base, params)
    if is_assembly_review(base) or is_assembly_control(base) or is_assembly_choice(base):
        import assembly_ext                # the assembly job owns its review gate, its pause and its choice
        return assembly_ext.handle_post(base, params)
    for m in _mods():
        fn = getattr(m, "handle_post", None)
        if fn is None:
            continue
        res = fn(base, params)
        if res is not None:
            return res
    return None
