"""
Idris Core — POC Backend (Step 1: Geometry Kernel + API)
=========================================================

API server for the `/generate-housing` endpoint, per the original spec.

Environment note: FastAPI could not be installed here (no outbound access
to PyPI in this sandbox — see README.md for details), so this uses only
Python's built-in `http.server`. The API contract (route, JSON in/out) is
identical to what FastAPI would expose, so swapping to FastAPI later is a
drop-in change, not a redesign.

Run:
    python3 main.py

Then POST to http://localhost:8000/generate-housing — see README.md for a
curl example.
"""

from __future__ import annotations

import os
import re

# Render's free tier gives a fraction of one CPU. Multi-threaded BLAS (used by numpy) then
# fights the CPU quota and gets throttled hard (FEA ran ~50-400x slower than locally).
# One math thread per process is much faster there. Must be set BEFORE numpy is imported.
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import json
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from geometry.housing import generate_housing, export_mesh_to_stl
from physics.gears import Requirements
from physics.variants import generate_variants
from assembly3d import build_assembly

import numpy as np
import ai_status
import llm
import observe
from part_view import PART_VIEW_HTML

# ACE solver framework (ace_core/ + solvers/): /fea, /solve/<name>, /solvers, /verify.
# Guarded import: if anything in the solver packages is broken, the rest of the
# backend (chat, variants, assembly) keeps running and /verify reports the error.
try:
    from ace_core.http_routes import handle_get as ace_get, handle_post as ace_post, encode_json
    ACE_IMPORT_ERROR = None
except Exception as _e:  # pragma: no cover
    traceback.print_exc()
    ace_get = ace_post = encode_json = None
    ACE_IMPORT_ERROR = f"{type(_e).__name__}: {_e}"
from physics.references import (REFERENCES, BENDING_METHOD, LOSS_REFERENCES, resolve as resolve_reference,
                                basis as reference_basis)
try:
    from ace_core import SOLVER_VERSION
except Exception:  # pragma: no cover
    SOLVER_VERSION = "unknown"


def running_commit() -> str | None:
    """The commit this process was deployed from, or None.

    Bagian 2's deploy check: Render puts the commit it checked out in RENDER_GIT_COMMIT. Reporting it on /health lets
    a failed test be told apart from a deploy that never picked the fix up (the nozzle test's third possible cause).
    Never a made-up value: no variable, no commit.
    """
    for name in ("RENDER_GIT_COMMIT", "IDRIS_GIT_COMMIT", "GIT_COMMIT"):
        raw = str(os.environ.get(name) or "").strip()
        if raw:
            return raw[:40]
    return None

# Calculation references (references/<slug>.json on the reference-db branch): read once at start,
# refreshed at most every 10 minutes. Without a token, or with GitHub unreachable, the chat answers
# without the database and says the reference could not be stored.
try:
    from research import reference_db as _reference_db
    _reference_db.warm()
except Exception:      # never stop the server for a bookkeeping layer
    traceback.print_exc()

DEFAULT_INPUT_RPM = 6000.0            # assumption when the client does not send input_rpm
DEFAULT_GEAR_MATERIAL = "AMS6265"     # aerospace gear steel (VTOL actuator use case)

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", 8000))  # cloud hosts (Render/Railway/etc.) inject PORT
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "generated")
os.makedirs(OUTPUT_DIR, exist_ok=True)

REQUIRED_FIELDS = ["envelope_width", "envelope_height", "envelope_depth", "gear_ratio", "wall_thickness"]


def _occt_status():
    try:
        from physics.occt_export import status
        return status()
    except Exception as e:      # never break /health
        return {"available": False, "error": f"{type(e).__name__}: {e}"}


def _cad_worker_status():
    """Is the kernel on the server reachable (cad_worker/)?

    The check gets 30 s (Part 7, 6 Dec 2026), because a Cloud Run worker with `--min-instances 0` loads a 23 MB
    wasm before it answers and the old 2 s turned a cold start into `failed: timeout`. A worker that does not answer
    in that window is reported as `waking`, with the reason, not as a failed service; the design loop waits for it
    and says "Starting the CAD kernel…".
    """
    import cad_worker_client
    try:
        got = cad_worker_client.status(timeout=30.0)
    except Exception as e:      # never break /health
        got = {"state": "failed", "reason": f"{type(e).__name__}: {e}"}
    if str(got.get("state")) != "ok":
        reason = str(got.get("reason") or "")
        waking = any(w in reason.lower() for w in ("timeout", "timed out", "connection", "refused", "reset",
                                                   "loading", "starting", "unreachable"))
        return {"state": "waking" if waking else "failed", "kernel": got.get("kernel"),
                "reason": reason or "the worker did not answer yet", "url": got.get("url"),
                "note": "the CAD worker may be waking from a cold start; the design loop waits for it"
                        if waking else None}
    return got


GEAR_QV_INDUSTRIAL = 7     # hobbed / shaved gears
GEAR_QV_AEROSPACE = 10     # ground gears: the normal finish of an aircraft or VTOL transmission


def gear_quality_for(params) -> tuple:
    """-> (AGMA Q_v, basis). Arya, 22 Dec 2026: an aerospace brief starts at ground-gear accuracy (Q_v 10), every
    other brief at hobbed accuracy (Q_v 7). A Q_v the engineer states always wins. The basis travels with the result,
    so the default is never hidden: ground gears cost more, and the engineer can lower it."""
    v = params.get("gear_quality_qv")
    if v is not None:
        q = float(v)
        if q != int(q):
            raise ValueError("gear_quality_qv must be a whole number from 6 to 11")
        return int(q), "stated by the engineer"
    if str(params.get("application") or "").lower() == "aerospace":
        return GEAR_QV_AEROSPACE, ("aerospace default: ground gears, AGMA Q_v 10 (costs more than hobbed gears; "
                                   "state gear_quality_qv to change it)")
    return GEAR_QV_INDUSTRIAL, "industrial default: hobbed gears, AGMA Q_v 7 (state gear_quality_qv to change it)"


def _requirements_from(params):
    return Requirements(
        power_kw=float(params["power_kw"]),
        input_rpm=float(params.get("input_rpm", DEFAULT_INPUT_RPM)),
        gear_ratio=float(params["gear_ratio"]),
        env_w=float(params["envelope_width"]),
        env_h=float(params["envelope_height"]),
        env_d=float(params["envelope_depth"]),
        wall_thickness=float(params.get("wall_thickness", 4.0)),
        gear_material=str(params.get("gear_material", DEFAULT_GEAR_MATERIAL)),
        housing_material=str(params.get("housing_material", "Al7075-T6")),
        min_sf_bending=float(params.get("min_sf_bending", 1.4)),
        min_sf_contact=float(params.get("min_sf_contact", 1.1)),
        bending_method=BENDING_METHOD[resolve_reference(params.get("reference"))],
        gear_quality_qv=gear_quality_for(params)[0],
    )


def _assembly_summary(est: dict) -> str:
    """What the engineer is told before a part is designed: how many parts, how long. No promise of speed."""
    est = est if isinstance(est, dict) else {}
    per_min = max(1, round(float(est.get("seconds_per_part") or 60.0) / 60))
    minutes = max(1, round(float(est.get("eta_s") or 0) / 60))
    return (f"This assembly has {est.get('parts_total', 0)} parts: {est.get('parts_to_design', 0)} to design "
            f"(about {per_min} min each), {est.get('standard_parts', 0)} standard parts. Estimated time: about "
            f"{minutes} minutes.")


def _assembly_ask(est: dict, questions) -> str:
    """The reply before any job: the estimate, the open questions, and the Start? the engineer has to answer."""
    text = _assembly_summary(est)
    qs = [str(q) for q in (questions or []) if str(q).strip()][:3]
    if qs:
        return (text + " Before it can start: " + " ".join(qs)
                + " Answer it, correct the plan if needed, then send context.assembly_plan with "
                  "context.assembly_confirm: true.")
    return (text + " Start? Send context.assembly_plan back with context.assembly_confirm: true and the job "
                   "starts; each part is designed on its own and kept as it finishes.")


_ASSEMBLY_YES = ("yes", "yeah", "ok", "okay", "sure", "go", "start", "proceed", "confirm", "approved",
                 "lanjut", "mulai", "ya", "setuju")


def _assembly_confirming(msg: str, plan) -> bool:
    """True when this message is an answer to a plan that is already in the context, not a new request.

    A plan left in the context must not turn a later sentence ("make it lighter") into a question about a job that
    was never started, so only a short yes / start, or a plan that still has open questions or sizes without a
    source, is read back against it. Starting still needs context.assembly_confirm: true, never this message.
    """
    plan = plan if isinstance(plan, dict) else {}
    if plan.get("questions") or plan.get("unsourced"):
        return True
    text = (msg or "").strip()
    words = {w.strip(".,!?:;\"'") for w in text.lower().split()}
    return bool(text) and len(text) <= 80 and bool(words & set(_ASSEMBLY_YES))


def _shape_family_one_door(ctx) -> dict | None:
    """UI v65: what happened to the Studio's family hint, said honestly on the one door.

    `design_gate` reads the brief with Claude and writes the recipe from that reading; a `shape_family` hint is not
    passed to the recipe writer, so the answer must not claim it was applied. A hint that cannot be read is still
    rejected with its reason, exactly as before the route changed.
    """
    got = _shape_family_reply(ctx)
    if not got or not got.get("used"):
        return got
    return {**got, "used": False,
            "why": "the one door reads the brief and writes the recipe; a Studio family hint is not passed to it"}


def _clean_shape_family(ctx):
    """UI v65: `context.shape_family` = {name, principle, design_space}, the Studio's own family for one part.

    It is guidance for the CAD writer, so it is checked before it can reach a prompt: three fields, capped lengths,
    and a design space made of numbers, strings, booleans or lists of them. A hint that cannot be read is dropped
    and the reason travels in the answer (`shape_family: {used: false, why: ...}`) -- never half accepted.
    -> (context, reply block or None)
    """
    if not isinstance(ctx, dict) or ctx.get("shape_family") is None:
        return ctx, None
    import shape_family
    clean, errs = shape_family.parse(ctx["shape_family"])
    out = {k: v for k, v in ctx.items() if k != "shape_family"}
    if clean:
        out["shape_family"] = clean
        return out, shape_family.reply(clean)
    why = "; ".join(errs[:2]) or "shape_family could not be read"
    out["shape_family_error"] = why
    return out, shape_family.reply(None, why)


def _shape_family_reply(ctx):
    """What the answer says about the Studio's shape family: accepted (and unverified), rejected, or nothing sent."""
    import shape_family
    ctx = ctx if isinstance(ctx, dict) else {}
    sf = ctx.get("shape_family")
    if isinstance(sf, dict):
        return shape_family.reply(sf)
    why = ctx.get("shape_family_error")
    return shape_family.reply(None, str(why)) if why else None


CONCEPT_OPTIONS = (3, 5, 7, 10)


def _gearbox_sentence(text) -> bool:
    """Does the sentence ask for a gearbox? Then the requirements reader reads it and the colleague layer never does.

    v0.41 fix: while the AI router was away, "15 kW gearbox ratio 8" was answered by the colleague ("No project is
    open yet … What should we start with?"), so power and ratio were never read and the design never started.
    """
    try:
        import colleague
        return colleague.is_gearbox_message(text)
    except Exception:
        traceback.print_exc()
        return False


def _concepts_on() -> bool:
    """IDRIS_CONCEPTS=0 turns the concept question off for everyone (the one-design path is then used)."""
    return os.environ.get("IDRIS_CONCEPTS", "1").lower() not in ("0", "off", "false", "no")


def _concept_count(raw):
    """UI v66 B: how many concepts the engineer asked to compare. -> (count or None, error or None)."""
    msg = "concept_count must be an integer between 1 and 10"
    if raw in (None, ""):
        return None, None
    if isinstance(raw, bool):                    # True is not a count
        return None, msg
    if isinstance(raw, int):
        n = raw
    elif isinstance(raw, str) and raw.strip().isdigit():
        n = int(raw.strip())
    else:                                        # 3.5, "many", [3]
        return None, msg
    return (n, None) if 1 <= n <= 10 else (None, msg)


def _design_door_wins(cad_ctx, gear_ctx, is_prim, is_obj) -> bool:
    """Does this message get answered by building the part?

    Arya's rules of 29 Nov 2026: a design command is never refused or deflected by a keyword rule. The route comes
    from the router, where Claude reads the sentence; the keyword layer is only a labelled fallback for when that
    reading is unavailable. So a sentence read as a design is built even when it also carries a load or a stress
    word, and no sheet-metal exception is needed to open a door that is no longer shut.

    The bench keeps the messages that carry no design at all: no CAD context and nothing to build. There the
    answer is a number, not a part.
    """
    return bool(cad_ctx or (not gear_ctx and not is_prim and is_obj))


OPEN_DESIGN_KEYS = ("cad_error", "pending_cad", "current_cad")


def _open_design(ctx) -> dict:
    """The part the context says is open (a repair, a pending answer, or the design itself), or {}."""
    ctx = ctx if isinstance(ctx, dict) else {}
    for key in OPEN_DESIGN_KEYS:
        blk = ctx.get(key)
        if isinstance(blk, dict) and blk:
            return blk
    return {}


def _open_text(ctx) -> str:
    """The words that name the open part, from whatever the Studio sent about it."""
    blk = _open_design(ctx)
    # stripped: joining three empty fields gives "  ", which is truthy, and that whitespace made every context look
    # like an open design (a sentence naming any object then counted as a new brief and started a job).
    return " ".join(str(blk.get(k) or "") for k in ("request", "title", "object", "name")).strip()


def _objects_named(text: str) -> set:
    """Every object word in a sentence, by `cad_codegen.OBJECT_WORDS` (the list the design door already uses).

    Long words may sit inside compounds (German "Handyhalter"); short ones must be whole words ("pot" != "potong").
    """
    import re

    import cad_codegen
    m = " " + str(text or "").lower() + " "
    return {w for w in cad_codegen.OBJECT_WORDS
            if (re.escape(w) in m if len(w) >= 6 else re.search(rf"(?<!\w){re.escape(w)}(?!\w)", m))}


def _repair_turn(ctx) -> bool:
    """Is this message an answer to the open part (a repair, or the missing size), not a new brief?

    Those turns keep their track: the router is not asked to re-read "80 mm" as a design, because it is not one.
    """
    ctx = ctx if isinstance(ctx, dict) else {}
    pend = ctx.get("pending_cad") if isinstance(ctx.get("pending_cad"), dict) else None
    return bool(isinstance(ctx.get("cad_error"), dict) or (pend and pend.get("missing")))


def _new_design_message(message: str, ctx) -> bool:
    """Does this sentence ask for a NEW part, even though a design is open?

    Fallback only: the router (Claude) decides "change the open part" vs "a new design" whenever it answers at all.
    When it does not, this leans to a new design when the sentence names an object that is not the open one, or
    when it is a full brief (a design verb and a stated size) instead of a change to the open shape.
    """
    import re

    import cad_codegen
    from physics.simple_part import looks_like_part_request
    msg = str(message or "").strip()
    if not msg:
        return False
    open_text = _open_text(ctx)
    if not open_text:
        return False                              # nothing open: the caller is already on the job door
    named = _objects_named(msg)
    open_named = _objects_named(open_text)
    looks = cad_codegen.looks_like_object_request(msg) or looks_like_part_request(msg)
    verb = any(re.search(rf"(?<!\w){re.escape(v)}(?!\w)", msg.lower()) for v in
               ("design", "desain", "rancang", "rancangkan", "buatkan", "bikin", "create"))
    # A design verb is required. "make the holes M10" is a change to the open part: it names a feature of that part
    # (a hole), not a new one, and treating it as a brief started a second job for every edit (chat_trace caught it).
    if not (verb and looks):
        return False
    if re.search(r"\d+(?:[.,]\d+)?\s*(?:mm|cm|m\b|inch)", msg.lower()):
        return True                                   # a design verb and a size: a brief, not a change
    return bool(named and not (named & open_named))    # no size: only a part the open one does not name


_POWER = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:kw|kilowatt|hp|ps)\b", re.I)
_SPEED_OR_RATIO = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:rpm|min-1|1/min)\b|\b(?:ratio|rasio|i\s*=)\s*\d|\b\d+(?:[.,]\d+)?\s*:\s*1\b", re.I)


def _gearbox_requirements_sentence(text) -> bool:
    """A gearbox asked for with its numbers: the gearbox word, a power, and a speed or a ratio."""
    t = str(text or "")
    return bool(_gearbox_sentence(t) and _POWER.search(t) and _SPEED_OR_RATIO.search(t))


def design_route(message: str, ctx=None) -> dict:
    """The only two routes a chat message has (7 Dec 2026): a design brief, or not a design brief.

    The router no longer chooses between a part library, a primitive, the template ladder and a free design: every
    brief - a bracket, a gearbox, a whole assembly - is the same door, `design_gate`, and the gate's own `classify`
    is what tells a brief from a question. A part name routes nowhere.

    `route` keeps the name `free_design` because the Studio and the job door already read it; it now means "the one
    gate" and never "write code in the chat".
    """
    # Arya, 21 Dec 2026: the one exception to the one door. A sentence that asks for a gearbox and gives its power
    # with a speed or a ratio goes to the deterministic gearbox solver (requirements -> /generate-variants), never to
    # the AI recipe gate, which is not the gearbox solver (the 19 Dec demo failed there). "a gearbox housing
    # 120 x 80 x 60" has no power, so it stays a part brief at the gate.
    if _gearbox_requirements_sentence(message):
        return {"route": "gearbox", "kind": "gearbox", "library_id": None, "query": {}, "concepts": [],
                "reason": "a gearbox with its power and speed or ratio: the gearbox solver", "read_by": "design_route", "gate": False}
    import design_gate
    got = design_gate.classify(message)
    if got.get("kind") == "brief":
        return {"route": "free_design", "kind": "part", "library_id": None, "query": {}, "concepts": [],
                "reason": got.get("why"), "read_by": "design_gate.classify", "gate": True}
    return {"route": "other", "kind": "question", "library_id": None, "query": {}, "concepts": [],
            "reason": got.get("why"), "read_by": "design_gate.classify", "gate": True}


def _concept_decision(routed, ctx, concept_count, message: str = "") -> str:
    """What a message that would write CAD code must do (rule A; Bagian 2 of 2 Dec 2026).

    -> "job" (rule A runs in the background: read -> research -> calculate -> concept -> variants -> show_and_choose)
    or "cad" (the one-design/feature path).

    A FRESH part design is a job, always. `main` now reads the router for every fresh sentence, even when the Studio
    sent `current_cad` / `pending_cad` / `cad_error`: the 2 Dec nozzle test sent its brief with a context from an
    earlier session, the router was never asked (`if not (gear_ctx or cad_ctx)`), so a 10-step flange recipe was
    written by `_chat_cad` and no job, no stage bar and no variants were ever produced. The open design is no longer
    a reason to skip the reading.

    "cad" stays for the work that is about the design already open - an edit ("make the holes M10"), a repair
    (`cad_error`) and an answer to a missing size (`pending_cad`) - and for the routes with their own door
    (gearbox, assembly, a library part that fits). `IDRIS_CONCEPTS=0` keeps the one-design path for an operator.
    """
    if not _concepts_on():
        return "cad"
    routed = routed if isinstance(routed, dict) else {}
    route = str(routed.get("route") or "")
    if route in ("gearbox", "assembly"):
        return "cad"                                # their own doors read these, never rule A
    if route == "library" and routed.get("library_id"):
        return "cad"                                # a standard part that fits is answered from its table
    if route in ("free_design", "brief", "primitive"):
        # without a sentence there is nothing to tell a new brief from a change; the open part keeps its door
        if not str(message or "").strip() and _open_design(ctx):
            return "cad"
        # beside an open design, a sentence that is not a new brief is a change to that part: the edit door, exactly
        # as before #74. The router reads every fresh sentence (that is this PR's point) but its route cannot tell an
        # edit from a brief, so the fallback decides and only a real brief starts rule A's job.
        if _open_design(ctx) and not _new_design_message(message, ctx):
            return "cad"
        return "job"
    # The reader gave nothing usable (None = off, unreachable or an unreadable answer) or read "other". With no
    # sentence to read, the old contract stands (an open design is an edit). With a sentence, the fallback decides.
    if not str(message or "").strip():
        return "cad"
    # nothing is open: the sentence the door already read as a design is rule A's brief, whatever the fallback rules
    # say (the nozzle test's own path). Beside an open design only a real new brief is a job, as above.
    if not _open_design(ctx):
        return "job"
    if _new_design_message(message, ctx):
        return "job"
    return "cad"


def _design_job_reply(msg: str, ctx, provider=None, concept_count=None) -> dict | None:
    """Rule A's chat door: start the design job and return the reply the Studio polls.

    -> the chat payload, or None when the design queue is full (the route then answers 503). The payload names
    the route `design_job`, the job, the six stages and the estimate, so the Studio can draw the stage bar from
    the moment the engineer presses enter - no chip and no second question.
    """
    import design_job as _dj
    # Rule A shows 3/5/7/10 variants; a count outside that list is not a reason to refuse the brief, so the job
    # takes rule A's default instead of failing here.
    count = int(concept_count) if concept_count in CONCEPT_OPTIONS else None
    job_id = _dj.submit(msg, context=ctx, provider=provider, concept_count=count)
    if job_id is None:
        return None
    planned = _dj.plan(1, count)
    est = _dj.estimate_s(1, 0)
    return {"success": True, "intent": "discuss", "actions": [], "params": {}, "rejected": [], "select": None,
            "compare": None, "cad": None, "concepts": [], "route": "design_job",
            "read_by": "the design router (a part brief)", "job_id": job_id, "status": "queued",
            "poll": f"/design/job/{job_id}", "plan": planned, "stages": planned.get("stages"),
            "stage_count": planned.get("stage_count"),
            "concept_count": planned.get("variants_per_part"),
            "concept_options": list(CONCEPT_OPTIONS), "concept_default": 5,
            "estimate": est, "eta_s": est.get("estimate_s"),
            "answer": ("Rule A runs this brief as a job: " + " -> ".join(planned.get("stages") or []) + ". "
                       + str(est.get("message") or "") + " "
                       + f"{planned.get('variants_per_part')} variants are built and measured on the server and "
                         "shown for you to choose; every one is judged against the same locked contract.")}


def _fault(e: Exception) -> str:
    """One line a screenshot can carry: what failed and where. No secrets: type, short message, file and line."""
    tb = traceback.extract_tb(e.__traceback__)
    where = f"{os.path.basename(tb[-1].filename)}:{tb[-1].lineno}" if tb else "?"
    return f"{type(e).__name__}: {str(e)[:160]} at {where}"


def _brief_fallback(b, miss, kind, lang, berr=None) -> dict:
    """No usable AI answer: the fixed local questions, so the engineer is still asked and nothing is built.

    This is the one place the old silent fallback is gone: a failed brief never reaches the planner or codegen.
    `brief_error` carries provider, model, stop reason, answer length and its first 300 characters, and the same
    summary is written to the server log so the cause is visible without asking the engineer to reproduce it.
    """
    import brief as B
    import sys
    w = B.fallback_questions(b, miss, lang)
    b = {**b, "asked": True, "source": "fallback questions (AI unavailable)"}
    out = B.brief_answer(b, w, kind, lang)
    out["brief"] = b
    out["questions"] = w["questions"]
    if berr:
        out["brief_error"] = berr
        try:
            sys.stderr.write("[brief] AI questions unavailable: " + json.dumps(
                {k: berr.get(k) for k in ("provider", "model", "stop_reason", "chars", "head", "error")},
                ensure_ascii=False) + "\n")
            sys.stderr.flush()
        except Exception:
            pass
    return {"continue": False, "brief": b, "out": out}


class Handler(BaseHTTPRequestHandler):
    server_version = "IdrisCorePOC/0.1"

    def _cors_headers(self) -> None:
        # Needed so a Lovable-hosted frontend (a different origin/domain) is
        # allowed by the browser to call this API with fetch().
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

    def parse_request(self):
        ok = super().parse_request()
        if ok:
            observe.set_route(self.command, self.path)     # Sentry tag: method + path, never the query
        return ok

    def _send_json(self, status: int, payload: dict) -> None:
        observe.report_status(status)                       # a 5xx is reported with its route (no-op without DSN)
        if isinstance(payload, dict):
            payload = {**payload, "solver_version": SOLVER_VERSION}
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status: int, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_ace(self, status: int, payload: dict) -> None:
        """JSON reply for ACE routes: compact, gzip when the browser accepts it (FEA surfaces are large)."""
        if isinstance(payload, dict):
            payload = {**payload, "solver_version": SOLVER_VERSION}
        body, extra = encode_json(payload, self.headers.get("Accept-Encoding", ""))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for k, v in extra.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self._cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def _ace_unavailable(self, path: str) -> bool:
        """If the solver framework failed to import, answer ACE paths with a clear error."""
        p = path.split("?")[0]
        if ACE_IMPORT_ERROR and (p in ("/fea", "/modal", "/cfd", "/review", "/part-check", "/weldment-check", "/dfm/part", "/solvers", "/solvers/tools", "/verify", "/selfcheck")
                                 or p.startswith(("/fea/", "/modal/", "/cfd/", "/review/", "/part-check/", "/weldment-check/", "/dfm/", "/solve/", "/verify/"))):
            self._send_json(503, {"success": False, "ok": False,
                                  "error": f"Solver framework failed to load: {ACE_IMPORT_ERROR}"})
            return True
        return False

    def do_OPTIONS(self):
        # CORS preflight request — browsers send this before the real POST
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def log_message(self, fmt, *args):  # quieter default logging
        print("[idris-core-backend]", fmt % args)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/health"):
            self._send_json(200, {
                "service": "idris-core-backend",
                "status": "ok",
                "endpoints": {
                    "POST /generate-variants": "requirements in -> up to 5 physics-checked, scored gearbox variants",
                    "POST /generate-assembly": "full manufacturable 3D assembly of one variant as separate STL parts + BOM (CSV); body \"export_step\": true or ?step=1 adds a faceted STEP file; \"solid\": true adds the OCCT solids (STL, drawings, exact STEP, AP242)",
                    "POST /generate-housing": "generate a parametric gearbox housing shell",
                    "POST /chat": "free-text message -> structured requirements via Claude/Gemini/OpenAI (validated; falls back to the built-in parser)",
                    "GET /chat/providers": "which AI providers are configured on this server",
                    "GET /design-part?q=kubus 50 mm": "sentence -> simple part (cube/box with holes, cylinder/tube, sphere): STEP + STL, volume, mass",
                    "POST /chat (any object, e.g. 'holder hp', 'roket model')": "AI writes replicad CAD code -> field `cad` (params, code, expect, missing, variants); the browser builds and checks it; context.cad_error = repair (max 2), context.pending_cad = answers to missing sizes",
                    "POST /cad/review": "AI 'eyes': {request, cad, images:[{view, png(base64)}], measurements, round} -> verdict ok | revise (+ improved cad), max 2 rounds",
                    "GET /catalog, /catalog/fastener?size=M6, /catalog/bearings?d_min=8, /catalog/hole?d=5.5": "standard parts (ISO 273 clearance, ISO 261/2306, ISO 4762, ISO 4032, ISO 7089, bearings) with sources",
                    "POST /part-check": "static FEA of any part: {positions, indices | stl_base64, material, supports:[{where}], loads:[{force_N | pressure_MPa (CalculiX worker only, positive into the surface), where}], convergence_study} -> job (poll GET /part-check/<job_id>): von Mises contour, displacement, safety factor",
                    "GET /library, /library/part?id=hex_bolt&size=M6&length=20": "mechanical parts library (ISO 4762/4017/4032/7089, bearings, DIN 6885 keys, ISO 3601 O-rings, spacers): table sizes -> `cad` (replicad code) the browser builds",
                    "POST /catalog/bolt-check": "bolt <-> hole check for Auto Assembly: clearance/tap size, bolt length, thread engagement",
                    "GET /cad/try?q=...": "QA: same `cad` JSON as /chat for one sentence",
                    "GET /part-view": "browser page: type a sentence, see the part in 3D, download STEP/STL",
                    "GET /chat/ping?provider=nvidia": "diagnostic: one tiny real call per model of that provider, with the exact error",
                    "POST /edit-variant": "change one parameter of a variant (wall, face width, material) -> new fully re-checked variant + before/after diff + allowed_range",
                    "GET /design-methods": "how the design is shaped: parametric (available), topology optimisation and computational engineering (planned)",
                    "GET /references": "calculation references the engineer can choose (lewis, iso6336) and their status",
                    "GET /references/db": "calculation-reference database stored on the reference-db branch: slug, topic, title, status, url",
                    "GET /references/db/<slug>": "one stored reference in full: formula exactly as the source prints it, units, valid range, worked example, status",
                    "GET /references/status": "one door to check the reference lookup: is web search configured (provider name only, never the key), can the reference-db branch be read, how many references are stored",
                    "GET /references/selftest": "runs the same reference lookup as POST /chat (no final AI answer) for ?q=..., at most once a minute: mode, topic, solvers, notes, item labels, how many were stored",
                    "POST /design/job": "start a design as a background job (code -> measure -> DFM -> review -> FEA -> repair, in rounds) so the ~85 s HTTP limit never cuts it: returns job_id",
                    "GET /design/job/<job_id>": "design job: status, stage, events (what is happening now), the checks with their source, the trust label (Validated / Geometry only / Not validated) and cad.steps",
                    "POST /chat (calculation reference)": "solver first (named with its benchmark), then the stored candidates, then the web, stored as a CANDIDATE that may not produce any number",
                    "GET /chat/selftest": "QA: 5 bait questions to the live AI with a real thermal result as context",
                    "GET /download/<filename>": "download a previously generated file (STL, BOM CSV, drawing)",
                    "POST /fea": "3D static FEA of the housing for one variant (job: poll GET /fea/<job_id>)",
                    "POST /modal": "natural frequencies + mode shapes of the housing (job: poll GET /modal/<job_id>)",
                    "POST /cfd": "thermal analysis: oil and housing temperatures (job: poll GET /cfd/<job_id>)",
                    "POST /review": "design review: interference, fits, DFM, assembly findings (job: poll GET /review/<job_id>)",
                    "POST /solve/<name>": "run any ACE solver (see GET /solvers)",
                    "GET /solvers": "catalog of ACE solvers: fidelity, input schema, benchmarks, limitations",
                    "GET /selfcheck": "end-to-end check: 3 demo scenarios × generate, assembly, review, FEA, modal, thermal, timed (background; ?refresh=1)",
                    "GET /occt/selftest": "optional OpenCascade kernel: import, exact solids, STEP write/read, volumes, memory (stage 1)",
                    "GET /ai/usage": "AI spend guard: AI calls and tokens today, estimated cost today and this month, and how much of the daily call cap and the monthly budget is left (no key, no user data)",
                    "GET /verify": "solver benchmarks vs published reference values (runs in background, cached; ?refresh=1)",
                },
                "solver_version": SOLVER_VERSION,
                "commit": running_commit(),      # the deploy check: which commit is really running
                "ace_solvers": "ok" if not ACE_IMPORT_ERROR else f"failed to load: {ACE_IMPORT_ERROR}",
                "occt": _occt_status(),
                "cad_worker": _cad_worker_status(),
                # Bagian 4 (4 Dec 2026): which AI would answer, whether a key is present, and the last error - so a
                # job that stopped without previews can be told apart from a missing key without reading the logs.
                # A boolean and a status code only: /health never carries a key, a prompt or a user.
                "ai": ai_status.health(),
            })
            return
        if self.path.split("?")[0].rstrip("/") == "/ai/usage":
            # Review item 7d: what the AI guard has spent. Counts and money only, never a key or a user.
            import ai_budget
            # P5 (14 Dec 2026): the same one provider and its status as /health, so the spend page cannot say the
            # brain is fine while the job that spent the calls came back `ai_unavailable`.
            self._send_json(200, {"success": True, **ai_budget.usage(), "ai": ai_status.health(),
                                  "solver_version": SOLVER_VERSION})
            return

        # P6 of 14 Dec 2026 (Tim solver): one page that says what IDRIS really builds, which tables the numbers come
        # from, and the DFM rules with their sources. The solver declarations of GET /solvers/tools are under
        # `solvers`, so an agent needs one address. /v1 is the alias the agent API uses; both answer the same body.
        if self.path.split("?")[0].rstrip("/") in ("/capabilities", "/v1/capabilities"):
            import capabilities
            self._send_json(200, {"success": True, **capabilities.get()})
            return

        if self.path.split("?")[0] == "/occt/selftest":
            try:
                from physics.occt_export import selftest
                self._send_json(200, selftest())
            except Exception as e:
                self._send_json(200, {"pass": False, "error": f"{type(e).__name__}: {e}"})
            return

        import http_ext                    # Bagian F onward: a route that lives in its own small module
        http_ext.set_request_headers(dict(self.headers.items()))
        res = http_ext.handle_get(self.path)
        if res is not None:
            self._send_json(*res)
            return

        if self.path.split("?")[0].startswith(("/geometry/", "/engineer/")):
            import engine_routes          # geometry contract, kernel status, engine selftest, materials
            res = engine_routes.handle_get(self.path)
            if res is not None:
                self._send_json(*res)
                return

        if self._ace_unavailable(self.path):
            return
        if ace_get is not None:
            res = ace_get(self.path)
            if res is not None:
                self._send_ace(*res)
                return

        if self.path.split("?")[0] in ("/design-part", "/part-view"):
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            q = (qs.get("q") or [""])[0].strip()
            if self.path.split("?")[0] == "/part-view":
                self._send_html(200, PART_VIEW_HTML)
                return
            if not q:
                self._send_json(400, {"success": False, "error": "add ?q=your sentence, e.g. /design-part?q=kubus 50 mm"})
                return
            try:
                ip = llm.client_ip(self.headers, self.client_address)
                llm.check_rate(ip)
            except llm.LLMError as e:
                self._send_json(429, {"success": False, "error": str(e)})
                return
            try:
                r = self._design_part(q, (qs.get("provider") or [None])[0])
                self._send_json(200 if r["ok"] else 422, {"success": r["ok"], **r})
            except Exception as e:
                traceback.print_exc()
                self._send_json(500, {"success": False, "error": f"part failed: {e}"})
            return

        if self.path.split("?")[0] in ("/library", "/library/part"):
            from urllib.parse import urlparse, parse_qs
            from physics import parts_library as plib
            qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            if self.path.split("?")[0] == "/library":
                self._send_json(200, {"success": True, "parts": plib.catalog_index()})
            else:
                r = plib.resolve(qs.pop("id", ""), qs)
                self._send_json(200 if r["ok"] else 422, {"success": r["ok"], **r})
            return

        if self.path.split("?")[0].startswith("/catalog"):
            from urllib.parse import urlparse, parse_qs
            from physics import catalog
            path, qs = self.path.split("?")[0], parse_qs(urlparse(self.path).query)
            one = lambda k: (qs.get(k) or [None])[0]
            if path == "/catalog":
                self._send_json(200, {"success": True, **catalog.index()})
            elif path == "/catalog/fastener":
                f = catalog.fastener(one("size"))
                self._send_json(200 if f else 404, {"success": bool(f), **(f or {"error": "unknown size, e.g. ?size=M6"})})
            elif path == "/catalog/bearings":
                num = lambda k: float(one(k)) if one(k) else None
                self._send_json(200, {"success": True, "bearings": catalog.bearings(num("d_min"), num("d_max"))})
            elif path == "/catalog/hole":
                self._send_json(200, {"success": True, "matches": catalog.size_for_hole(float(one("d") or 0))})
            else:
                self._send_json(404, {"success": False, "error": "unknown catalog endpoint"})
            return

        if self.path.split("?")[0] == "/cad/try":
            # QA from a tablet: /cad/try?q=holder hp tebal 9 tinggi 160 -> the same `cad` JSON /chat would return
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            q = (qs.get("q") or [""])[0].strip()[:llm.MAX_MSG]
            if not q:
                self._send_json(400, {"success": False, "error": "add ?q=your sentence"})
                return
            try:
                llm.check_rate(llm.client_ip(self.headers, self.client_address))
            except llm.LLMError as e:
                self._send_json(429, {"success": False, "error": str(e)})
                return
            try:
                self._send_json(200, self._chat_cad(q, None, (qs.get("provider") or [None])[0], (qs.get("lang") or [None])[0]))
            except Exception as e:                    # before v0.34.1 a fault here closed the connection: Render showed 502
                traceback.print_exc()
                self._send_json(500, {"success": False, "error": "cad/try failed", "detail": _fault(e),
                                      "solver_version": SOLVER_VERSION})
            return

        if self.path.split("?")[0] == "/chat/ping":
            # Diagnostic (costs one tiny AI call per model): /chat/ping?provider=nvidia
            from urllib.parse import urlparse, parse_qs
            prov = (parse_qs(urlparse(self.path).query).get("provider") or ["nvidia"])[0]
            try:
                llm.check_rate(llm.client_ip(self.headers, self.client_address))
            except llm.LLMError as e:
                self._send_json(429, {"success": False, "error": str(e)})
                return
            self._send_json(200, {"success": True, **llm.ping(prov)})
            return

        if self.path.split("?")[0] == "/chat/providers":
            self._send_json(200, {"success": True, "providers": llm.configured(),
                                  "models": {p: llm.model_for(p) for p in llm.PROVIDERS}})
            return

        if self.path.split("?")[0] == "/design-methods":
            from physics.design_methods import DESIGN_METHODS, DEFAULT_METHOD
            self._send_json(200, {"success": True, "default": DEFAULT_METHOD, "methods": DESIGN_METHODS,
                                  "note": "Send \"design_method\" to POST /generate-variants. Only methods with "
                                          "status 'available' generate designs; the others are planned."})
            return

        if self.path.split("?")[0].rstrip("/") == "/references/status":
            # v0.36.2: booleans and a provider name only, so a key can never leak through this route
            from research import reference_flow as rflow
            self._send_json(200, {"success": True, **rflow.status(), "solver_version": SOLVER_VERSION})
            return

        if self.path.split("?")[0].rstrip("/") == "/references/selftest":
            # v0.36.2: the real lookup, no final AI answer. Rate-limited inside reference_flow (60 s).
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            from research import reference_flow as rflow
            out = rflow.selftest((qs.get("q") or [""])[0], (qs.get("provider") or [None])[0] or None)
            self._send_json(200 if out.get("ok") else 429, {"success": bool(out.get("ok")), **out})
            return

        if self.path.split("?")[0].rstrip("/") == "/references/db":
            from research import reference_db as rdb
            self._send_json(200, {"success": True, **rdb.public_list()})
            return

        if self.path.split("?")[0].startswith("/references/db/"):
            from research import reference_db as rdb
            slug = self.path.split("?")[0][len("/references/db/"):].strip("/")
            rec = rdb.public_one(slug)
            if rec is None:
                self._send_json(404, {"success": False, "error": f"unknown reference '{slug[:80]}' "
                                                              f"(see GET /references/db)"})
            else:
                self._send_json(200, {"success": True, **rec})
            return

        if self.path.split("?")[0].rstrip("/").startswith("/design/job/") and \
                self.path.split("?")[0].rstrip("/").endswith("/events"):
            # rule 9: the activity feed, polled with ?after=<n>; a tablet needs no long connection
            import design_job
            from urllib.parse import urlparse, parse_qs
            job_id = self.path.split("?")[0].rstrip("/")[len("/design/job/"):-len("/events")].strip("/")
            qs = parse_qs(urlparse(self.path).query)
            self._send_json(*design_job.events_after(job_id, (qs.get("after") or ["0"])[0]))
            return

        if self.path.split("?")[0].rstrip("/").startswith("/design/job/"):
            # Bagian G1: the design runs in the background; this is what the workspace polls
            import design_job
            job_id = self.path.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
            body = design_job.status(job_id)
            if body is None:
                self._send_json(404, {"success": False, "error": "unknown design job (it may have expired)"})
                return
            self._send_json(200, {"success": body.get("status") != "failed", **body})
            return

        if self.path.split("?")[0] == "/references":
            self._send_json(200, {"success": True, "references": REFERENCES, "loss_references": LOSS_REFERENCES,
                                  "note": "Send \"reference\": \"lewis\" | \"iso6336\" to POST /generate-variants; "
                                          "send \"loss_model\": \"constant\" | \"iso14179_load\" to POST /cfd."})
            return

        if self.path.split("?")[0] == "/chat/selftest":
            # Browser-friendly QA check (Q-018): S1 Variant B thermal result from the real solver as context,
            # then the five bait questions to the configured AI. Costs 5 AI calls.
            try:
                from ace_core.analysis import handle_post as _ap
                from solvers._example import EXAMPLE_VARIANT
                code, b = _ap("/cfd?sync=1", {**EXAMPLE_VARIANT, "power_kw": 11.19, "input_rpm": 6000})
                r = b.get("result") or {}
                advice = {"topic": "thermal", "status": r.get("verdict"), "oil_temp_c": r.get("oil_temp_c"),
                          "limit_c": r.get("oil_limit_c"), "heat_w": r.get("heat_generated_w"),
                          "surface_area_m2": r.get("surface_area_m2"), "cooling": "natural", "air_speed_ms": 0,
                          "ambient_c": 25, "variant": "Variant B",
                          "options": [{k: o.get(k) for k in ("kind", "label", "change", "oil_temp_c", "pass",
                                                             "added_mass_kg", "assumption")}
                                      for o in (r.get("options") or [])[:8]]}
                ip = llm.client_ip(self.headers, self.client_address)
                res = llm.selftest({"advice": advice}, ip)
                self._send_json(200, {"success": True, "context_used": advice, "results": res,
                                      "how_to_read": "numbers_verified=false means the AI said a number that is "
                                                     "not in the solver context; the answer then carries a note."})
            except Exception as e:
                traceback.print_exc()
                self._send_json(500, {"success": False, "error": f"selftest failed: {type(e).__name__}: {e}"})
            return

        if self.path.startswith("/chat/try"):
            # Browser-friendly smoke test:  /chat/try?provider=claude&q=15 kW gearbox ratio 8
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            try:
                ip = llm.client_ip(self.headers, self.client_address)
                llm.check_rate(ip)
                res = llm.interpret((qs.get("provider") or [None])[0], (qs.get("q") or [""])[0])
                self._send_json(200, {"success": True, **res})
            except llm.LLMError as e:
                self._send_json(e.status, {"success": False, "error": str(e), "attempts": e.attempts, "fallback": True})
            return

        if self.path.startswith("/download/"):
            filename = self.path[len("/download/"):]
            filename = os.path.basename(filename)  # prevent path traversal
            filepath = os.path.join(OUTPUT_DIR, filename)
            if not os.path.isfile(filepath):
                self._send_json(404, {"success": False, "error": f"file not found: {filename}"})
                return
            with open(filepath, "rb") as f:
                data = f.read()
            self.send_response(200)
            ctype = {".csv": "text/csv; charset=utf-8", ".step": "application/step", ".stp": "application/step",
                     ".svg": "image/svg+xml", ".pdf": "application/pdf"}.get(os.path.splitext(filename)[1].lower(),
                                                                                "model/stl")
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(data)))
            self._cors_headers()
            self.end_headers()
            self.wfile.write(data)
            return

        self._send_json(404, {"success": False, "error": "not found"})

    def _handle_edit(self, params: dict) -> None:
        """POST /edit-variant: requirements (as /generate-variants) + variant + change -> new re-checked variant."""
        from physics.edit_variant import edit_variant
        v = params.get("variant")
        if not isinstance(v, dict) or not isinstance(v.get("design"), dict):
            self._send_json(400, {"success": False, "error": "variant (one entry of /generate-variants variants) is required"})
            return
        missing = [f for f in ("power_kw", "gear_ratio", "envelope_width", "envelope_height", "envelope_depth")
                   if f not in params]
        if missing:
            self._send_json(400, {"success": False, "error": f"missing required fields: {missing} "
                                                             "(send the same requirements as /generate-variants)"})
            return
        try:
            req = _requirements_from(params)
        except (TypeError, ValueError) as e:
            self._send_json(400, {"success": False, "error": f"invalid parameter type: {e}"})
            return
        goals = params.get("goals") if isinstance(params.get("goals"), dict) else None
        try:
            code, body = edit_variant(req, v, params.get("change"), str(params.get("envelope_basis", "housing")),
                                      goals, float(params.get("ambient_c", 25.0)))
        except ValueError as e:
            code, body = 422, {"success": False, "error": str(e)}
        except Exception as e:
            traceback.print_exc()
            code, body = 500, {"success": False, "error": f"edit failed: {e}"}
        self._send_json(code, body)

    def _handle_variants(self, params: dict) -> None:
        """POST /generate-variants: requirements in -> up to 5 scored, physics-checked design variants out."""
        required = ["power_kw", "gear_ratio", "envelope_width", "envelope_height", "envelope_depth"]
        missing = [f for f in required if f not in params]
        if missing:
            self._send_json(400, {"success": False, "error": f"missing required fields: {missing}"})
            return
        try:
            req = _requirements_from(params)
            reference = resolve_reference(params.get("reference"))
        except (TypeError, ValueError) as e:
            self._send_json(400, {"success": False, "error": f"invalid parameter type: {e}"})
            return
        from physics.design_methods import resolve as resolve_method, DESIGN_METHODS
        method, method_err = resolve_method(params.get("design_method"))
        if method_err:
            self._send_json(422 if method else 400, {"success": False, "error": method_err,
                                                     "design_method": method,
                                                     "available_methods": [k for k, m in DESIGN_METHODS.items()
                                                                           if m["status"] == "available"]})
            return
        goals = params.get("goals")
        if goals is not None and not isinstance(goals, dict):
            self._send_json(400, {"success": False, "error": "goals must be an object, e.g. {\"oil_temp_max_c\": 90}"})
            return
        basis = str(params.get("envelope_basis", "housing"))
        try:
            out = generate_variants(req, envelope_basis=basis, goals=goals or None,
                                    ambient_c=float(params.get("ambient_c", 25.0)),
                                    compare_basis=bool(params.get("compare_basis", True)))
        except ValueError as e:
            self._send_json(422, {"success": False, "error": str(e)})
            return
        except Exception as e:
            traceback.print_exc()
            self._send_json(500, {"success": False, "error": f"variant generation failed: {e}"})
            return

        alt_vs = [v for op in ((out.get("envelope_choice") or {}).get("options") or []) for v in (op.get("variants") or [])]
        for v in out["variants"] + alt_vs:             # QA Q-016: the reference on every stress number
            v["reference"] = reference
            if isinstance(v.get("stress"), dict):
                v["stress"]["basis"] = reference_basis(reference)
        used_defaults = [k for k in ("input_rpm", "gear_material", "housing_material", "wall_thickness",
                                     "min_sf_bending", "min_sf_contact", "reference", "gear_quality_qv")
                         if k not in params]
        qv_basis = gear_quality_for(params)[1]
        self._send_json(200, {
            "success": True,
            "requirements": {
                "power_kw": req.power_kw, "input_rpm": req.input_rpm, "gear_ratio": req.gear_ratio,
                "envelope_mm": {"width": req.env_w, "height": req.env_h, "depth": req.env_d},
                "wall_thickness_mm": req.wall_thickness, "gear_material": req.gear_material,
                "housing_material": req.housing_material,
                "min_sf_bending": req.min_sf_bending, "min_sf_contact": req.min_sf_contact,
                "reference": reference,
                "application": params.get("application") or "industrial",
                "gear_quality_qv": req.gear_quality_qv, "gear_quality_basis": qv_basis,
            },
            "reference": {"key": reference, **REFERENCES[reference]},
            "design_method": method,
            "output_level": "screening",
            "assumed_defaults": used_defaults,
            "variants": out["variants"],
            "diagnostics": out["diagnostics"],
            "suggestions": out["suggestions"],
            "repairs": out.get("repairs", []),
            "envelope_basis": out.get("envelope_basis", "housing"),
            "envelope_note": out.get("envelope_note"),
            "envelope_choice": out.get("envelope_choice"),
            "goal_summary": out.get("goal_summary"),
            "disclaimer": ("Screening-level results from closed-form formulas (Lewis bending, Hertz contact, "
                           "AGMA-style load factors; shafts: Shigley fatigue, deflection, critical speed; bearings: "
                           "ISO 281 L10; oil temperature: L1 lumped thermal screen) with representative material data. "
                           "Not a certified analysis. Housing stress, vibration and temperature: run /fea, /modal "
                           "and /cfd on a chosen variant."),
        })


    def _base_url(self) -> str:
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        proto = self.headers.get("X-Forwarded-Proto") or ("https" if host.endswith(".onrender.com") else "http")
        return f"{proto}://{host}" if host else ""

    def _design_part(self, message: str, provider=None) -> dict:
        """Sentence -> simple part (box/cube, cylinder/tube, sphere). AI reads the sentence, the solver builds."""
        from physics.simple_part import design_from_message
        self._cleanup_old_files()
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        ai = (lambda m: llm.parse_part(m, provider)) if llm.provider_order() else None
        return design_from_message(message, OUTPUT_DIR, uuid.uuid4().hex[:8], ai, self._base_url())

    def _chat_brief(self, msg: str, ctx, routed, provider=None, reply_language=None) -> dict:
        """v0.40 design brief: ask like an engineer until the sentence says enough, then ask how many concepts.

        -> {"continue": True, "brief", "message", "kind"} when the design path may go on (the brief says enough and
        the engineer said start, or the AI is away and the old path is the honest fallback), or
        {"continue": False, "out"} with the brief reply. No codegen and no assembly planner runs in this method.
        """
        import brief as B
        prev = B.from_context(ctx)
        b = B.merge(prev or B.blank(routed.get("kind")), routed.get("brief") or {}, msg)
        kind = (b.get("kind") if b.get("kind") in ("part", "assembly") else (routed.get("kind") or "part"))
        b["kind"] = kind
        lang = B.language(msg, reply_language)
        # "just design it with your assumptions": continue now, and every gap is written down as assumed
        if B.wants_assumptions(msg) and any(b.get(k) for k in ("object", "purpose", "key_sizes", "envelope")):
            b = B.with_assumptions(b)
            return {"continue": True, "brief": b, "message": B.as_request(b), "kind": kind}

        def _built(b, dec, extra=None, w=None):
            """Rule 4: the brief is enough, so the design starts now; a remaining question rides beside the result."""
            b2 = {**b, "assumptions": dec.get("assumptions") or [], "ready": True, "asked": False}
            suggested = (w or {}).get("suggestions") or []
            if suggested:
                # the chips the reader wrote stay in the brief, so a click is matched by id on the next turn
                b2["suggested"] = [{"id": s["id"], "text": s["text"]} for s in suggested][:3]
            asked = list(dec.get("questions") or []) + [q for q in (extra or []) if isinstance(q, dict)]
            plain = (not prev and not dec.get("assumptions") and not asked)
            out = {"continue": True, "brief": b2, "message": msg if plain else B.as_request(b2), "kind": kind}
            if asked:
                out["questions"] = asked
            return out

        # Rule 4 (29 Nov 2026, tightened 1 Dec): build first, ask alongside. Asking before building is kept for an
        # unclear product and a human-safety load nobody stated; a missing size starts the job, whose research and
        # calculate stages fill it as assumed. Research the chat already has is handed over when it exists, so a
        # size it found is used here instead of waiting for the job to search again.
        refs = (ctx or {}).get("references") if isinstance(ctx, dict) else None
        research = refs if isinstance(refs, dict) and refs.get("sources") else None
        dec = B.build_decision(b, research)
        miss = B.missing(b)
        if dec["build"] and not miss:
            return _built(b, dec)                  # nothing is open: no reader call, no question, design starts
        w, berr = B.write_detail(msg, b, miss, provider, lang)
        if w is None:
            if dec["build"]:
                # rule 4: the design starts anyway; the fixed questions ride beside the result, not in front of it
                return _built(b, dec, B.fallback_questions(b, miss, lang)["questions"])
            # the AI could not write the questions: ask them here instead of sliding silently into the design path
            return _brief_fallback(b, miss, kind, lang, berr)
        b = B.merge(b, w.get("brief") or {}, msg)
        dec = B.build_decision(b, research)
        if dec["build"]:
            # the reader's own questions are kept: they matter even though the design starts anyway
            return _built(b, dec, w.get("questions"), w)
        if not w.get("questions"):
            # the reader filled some fields but asked nothing while the brief is still open: the fixed questions
            return _brief_fallback(b, miss, kind, lang, berr)
        b = {**b, "asked": True}
        if w.get("suggestions"):
            # the chips are kept in the brief, so a click can be matched by id on the next turn
            b["suggested"] = [{"id": s["id"], "text": s["text"]} for s in w["suggestions"]][:3]
        return {"continue": False, "brief": b, "out": B.brief_answer(b, w, kind, lang)}

    def _chat_assembly(self, msg: str, ctx, provider=None, reply_language=None) -> dict:
        """Bagian E in /chat: "design whole bicycle" -> a plan of parts, then one job that designs the parts.

        The first message starts nothing: it only asks the planner (`POST /assembly/plan`), and the reply is the
        parts, where every interface size comes from, the open questions and the estimate, ending in "Start?". The
        job starts on a later message, and only when it carries both `context.assembly_plan` and
        `context.assembly_confirm: true`; a plan sent back without that flag is read back, never started.

        The confirmed message goes through `assembly_ext.handle_post("/assembly/design", ...)`, the same door as
        the route the browser uses, so its guards decide and none is skipped: a size without a source holds the job
        back, a full queue is answered instead of queued silently, and a spent AI budget stops it. A part-by-part
        job can be dozens of paid AI calls, so that is the point of the confirmation.
        """
        import ai_budget
        import assembly_ext
        import assembly_plan
        base = {"success": True, "intent": "assembly", "actions": [], "params": {}, "rejected": [], "select": None,
                "compare": None, "provider": provider, "language": None}
        ctx = ctx if isinstance(ctx, dict) else {}
        sf = _shape_family_reply(ctx)          # never silently dropped: the answer says it was not applied
        if sf is not None:
            base["shape_family"] = ({"used": False, "why": "an assembly is planned part by part, so a Studio shape "
                                                            "family is not applied to it; send it with the request "
                                                            "for one part"} if sf.get("used") else sf)
        given = ctx.get("assembly_plan") if isinstance(ctx.get("assembly_plan"), dict) else None
        flag = ctx.get("assembly_confirm")
        confirmed = flag is True or str(flag).strip().lower() in ("1", "true", "yes", "ya", "start")
        request = str(ctx.get("assembly_request") or msg or "").strip()[:llm.MAX_MSG]
        not_checked = [assembly_ext.NOT_CHECKED]
        if given and not confirmed:
            # the plan came back without the engineer's yes: read it, ask what is still open, start nothing
            plan, errors = assembly_plan.validate(given)
            if errors:
                return {**base, "answer": ("The plan cannot be used, so no job was started: "
                                           + "; ".join(errors[:4])),
                        "assembly": {"plan": plan, "questions": [], "estimate": None, "job_id": None,
                                     "poll": None, "eta_s": None, "errors": errors, "not_checked": not_checked}}
            est = assembly_plan.estimate(plan)
            return {**base, "answer": _assembly_ask(est, plan.get("questions")),
                    "assembly": {"plan": plan, "questions": plan.get("questions") or [], "estimate": est,
                                 "job_id": None, "poll": None, "eta_s": est["eta_s"],
                                 "how_to_continue": "send context.assembly_plan with context.assembly_confirm: true",
                                 "not_checked": not_checked}}
        why = ai_budget.gate()             # review item 7b: no plan and no job when the AI budget is spent
        if why:
            return {**base, "answer": "No assembly plan was written and no job was started. " + why,
                    "assembly": {"plan": given, "questions": [], "estimate": None, "job_id": None, "poll": None,
                                 "eta_s": None, "budget": why, "not_checked": not_checked}}
        payload = {"request": request, "provider": provider}
        if given:
            payload["plan"] = given
            if ctx.get("assembly_confirm_dims"):
                payload["confirm"] = ctx.get("assembly_confirm_dims")
        status, out = assembly_ext.handle_post("/assembly/design" if given else "/assembly/plan", payload)
        out = out if isinstance(out, dict) else {}
        plan = out.get("plan") if isinstance(out.get("plan"), dict) else given
        est = out.get("estimate") if isinstance(out.get("estimate"), dict) else (
            assembly_plan.estimate(plan) if plan else None)
        if status == 503:
            # the job limit (IDRIS_ASSEMBLY_MAX_JOBS / the queue) is answered, never waited out invisibly
            return {**base, "answer": ("Another assembly is being designed right now, so this one was not started. "
                                       "Try again in a few minutes. " + _assembly_summary(est)).strip(),
                    "assembly": {"plan": plan, "questions": [], "estimate": est, "job_id": None, "poll": None,
                                 "eta_s": None, "busy": out, "not_checked": not_checked}}
        if status != 200 or not out.get("success", True):
            return {**base, "answer": ("IDRIS could not turn this into a part-by-part plan, so no job was started: "
                                       + str(out.get("error") or "the plan was empty")),
                    "assembly": {"plan": plan, "questions": [], "estimate": est, "job_id": None, "poll": None,
                                 "eta_s": None, "errors": out.get("errors") or [], "not_checked": not_checked}}
        if not out.get("job_id"):
            # the route answered "need confirmation": a size with no source, or a question the plan still has
            questions = out.get("questions") or (plan or {}).get("questions") or []
            return {**base, "answer": _assembly_ask(est, questions),
                    "assembly": {"plan": plan, "questions": questions, "estimate": est, "job_id": None,
                                 "poll": None, "eta_s": (est or {}).get("eta_s"),
                                 "unsourced": out.get("unsourced") or (plan or {}).get("unsourced") or [],
                                 "how_to_continue": out.get("how_to_continue")
                                                    or "send context.assembly_plan with context.assembly_confirm: true",
                                 "not_checked": not_checked}}
        return {**base, "answer": (_assembly_summary(est)
                                   + " The job has started: each part is designed on its own and kept as it finishes, "
                                     "and IDRIS does not analyse the assembly as one system."),
                "assembly": {"plan": plan, "questions": [], "estimate": est, "job_id": out["job_id"],
                             "status": out.get("status"),
                             "poll": out.get("poll") or f"/assembly/design/{out['job_id']}",
                             "eta_s": (est or {}).get("eta_s"), "not_checked": not_checked}}

    def _chat_cad(self, msg: str, ctx, provider=None, reply_language=None) -> dict:
        """One part in the chat reply: the design ladder features -> hybrid -> code -> failed report.

        Since 30 Nov 2026 this is the EDIT door, not the design door: a fresh part brief goes to rule A's job
        (`_concept_decision` -> "job"), and _chat_cad answers a change to the part that is already open ("make the
        holes M10"), a repair, or a labelled fallback when the job cannot be started. It is therefore not cut by
        the old 85 s HTTP budget: a design has no time limit (rule 8), and the only guard left is the provider's
        stall watchdog in `llm`.

        UI v65: `context.shape_family` is checked here too, so every door that writes CAD code with a context
        (`/chat`, `/cad/try`) reads the same contract and the answer always says what happened to the hint.
        """
        import design_gate
        import part_spec
        ctx, _sf = _clean_shape_family(ctx)
        # Bagian 2 (2 Dec 2026): this door no longer answers a fresh part brief. A sentence that asks for a new
        # part, beside a design that is open, starts rule A's job instead; the edit and repair turns stay here.
        if _concepts_on() and _new_design_message(msg, ctx):
            job = _design_job_reply(msg, ctx, provider)
            if job is not None:
                job["route"] = "design_job"
                job["routed"] = {"route": "free_design", "kind": "part", "library_id": None, "query": {},
                                 "concepts": [], "reason": "a new brief beside an open design",
                                 "read_by": "fallback rules"}
                return job
        # A1: the sizes in the engineer's own sentence become the spec the ladder builds from. Without this the
        # feature rung only ever saw an empty part_spec, so a plate with four holes fell to AI code every time.
        ctx = dict(ctx or {})
        if not isinstance(ctx.get("part_spec"), dict):
            spec = part_spec.from_message(msg, ctx)
            if spec:
                ctx["part_spec"] = spec
        base = {"success": True, "intent": "discuss", "actions": [], "params": {}, "rejected": [], "select": None,
                "compare": None}
        # Rule 8: no deadline on a design path. The 85 s value this used to read from the environment cut a real
        # design in half; the only limit now is the stall watchdog of one provider call.
        #
        # One door (7 Dec 2026): an edit or a repair is still a design request, so it runs `design_gate` too - the
        # sentence is read together with the words of the part already open, the contract is locked again and the
        # worker builds and judges it. Nothing here writes CAD code in the chat any more, and no old design module
        # runs on a request.
        request = str(msg or "").strip()
        # The open part's words are the request, title, object and name the Studio sent, so the same word can arrive
        # twice ("Design an L bracket" + the title "bracket"); a sentence made of repeated words is not a brief.
        open_text = " ".join(dict.fromkeys((_open_text(ctx) or "").split()))
        if open_text and open_text.lower() not in request.lower():
            request = f"{open_text}. {request}"
        out = design_gate.run_job(request, provider=provider, previews=1)
        variant = next((v for v in out.get("variants") or [] if v.get("cad") or v.get("built")),
                       (out.get("variants") or [{}])[0])
        return {**base, "answer": out.get("answer"), "cad": variant.get("cad"),
                "provider": "IDRIS design gate",
                "language": "en" if llm.want_english(reply_language) else None,
                "route": {"route": "design_gate", "of": "edit", "kind": "part",
                          "reason": "every design request goes through the one gate",
                          "read_by": "design_gate"},
                "contract": out.get("contract"), "checks": out.get("checks") or [],
                "variants": out.get("variants") or [], "label": out.get("label"),
                "missing": [], "fidelity": None, "rung": "contract pipeline",
                "numbers": [], "design_shape_class": None, "recipe": out.get("recipe"),
                "part_spec": ctx.get("part_spec"), "cad_attempts": [], "validated": False,
                "shape_family": _shape_family_one_door(ctx),
                "not_checked": out.get("not_checked") or []}

    def _cleanup_old_files(self, max_age_s: int = 3600) -> None:
        now = time.time()
        try:
            for fn in os.listdir(OUTPUT_DIR):
                fp = os.path.join(OUTPUT_DIR, fn)
                if fn.endswith((".stl", ".csv", ".step", ".svg", ".pdf")) and now - os.path.getmtime(fp) > max_age_s:
                    os.remove(fp)
        except OSError:
            pass

    def _handle_assembly(self, params: dict) -> None:
        """POST /generate-assembly: one variant (as returned by /generate-variants) -> separate STL parts."""
        missing = [k for k in ("design", "kinematics", "shaft", "housing_params") if not isinstance(params.get(k), dict)]
        if missing:
            self._send_json(400, {"success": False, "error": f"missing or invalid fields: {missing}"})
            return
        try:
            asm = build_assembly(params["design"], params["kinematics"], params["shaft"], params["housing_params"],
                                 params.get("materials") if isinstance(params.get("materials"), dict) else
                                 ({"housing": params["housing_material"]} if params.get("housing_material") else None))
        except (KeyError, TypeError) as e:
            self._send_json(400, {"success": False, "error": f"invalid variant data: {e}"})
            return
        except ValueError as e:
            self._send_json(422, {"success": False, "error": str(e)})
            return
        except Exception as e:
            traceback.print_exc()
            self._send_json(500, {"success": False, "error": f"assembly failed: {e}"})
            return

        self._cleanup_old_files()
        tag = uuid.uuid4().hex[:8]
        parts_out, all_v, all_f, offset = [], [], [], 0
        for i, part in enumerate(asm["parts"]):
            fname = f"asm_{tag}_{i}.stl"
            export_mesh_to_stl(part["verts"], part["faces"], os.path.join(OUTPUT_DIR, fname), name=part["name"])
            meta = {k: v for k, v in part.items() if k not in ("verts", "faces", "name", "kind")}
            parts_out.append({"name": part["name"], "kind": part["kind"], "triangles": int(part["faces"].shape[0]),
                              "download_url": f"/download/{fname}", "meta": meta})
            all_v.append(part["verts"])
            all_f.append(part["faces"] + offset)
            offset += part["verts"].shape[0]
        bom_name = f"asm_{tag}_bom.csv"
        from physics.bom import bom_csv
        with open(os.path.join(OUTPUT_DIR, bom_name), "w", encoding="utf-8", newline="") as fh:
            fh.write(bom_csv(asm.get("bom") or []))
        step_out = None
        if params.get("export_step") or "step=1" in self.path:
            from physics.step_export import write_step, check_step
            step_name = f"asm_{tag}.step"
            txt, _stats = write_step(asm["parts"], title="Idris gearbox")
            ok_step, msg = check_step(txt)
            with open(os.path.join(OUTPUT_DIR, step_name), "w", encoding="ascii") as fh:
                fh.write(txt)
            step_out = {"filename": step_name, "download_url": f"/download/{step_name}", "self_check": msg,
                        "self_check_ok": ok_step,
                        "note": "Faceted STEP AP214: solid bodies with planar faces (round surfaces faceted, "
                                "overlapping solids of one part not united). Exact-geometry STEP needs an "
                                "OpenCascade kernel (planned)."}
        drawings_out = None
        gdt_out = None
        if params.get("drawings", True):
            try:
                from physics.drawing import make_drawings
                from physics.variant_shafts import shaft_plan as _sp
                plan_ = _sp({"design": params["design"], "kinematics": params["kinematics"], "shaft": params["shaft"],
                             "housing_params": params["housing_params"], "loads": {},
                             "materials": params.get("materials") or {}})
                drawings_out = []
                from physics.gdt import gearbox_tolerances as _gt
                gdt_out = _gt(plan_, params.get("design"), params.get("gear_iso_grade"))
                for sheet, svg in make_drawings(asm, plan_, params.get("materials"), design=params.get("design"),
                                                iso_grade=params.get("gear_iso_grade")).items():
                    fn = f"asm_{tag}_{sheet}.svg"
                    with open(os.path.join(OUTPUT_DIR, fn), "w", encoding="utf-8") as fh:
                        fh.write(svg)
                    drawings_out.append({"sheet": sheet, "filename": fn, "download_url": f"/download/{fn}"})
            except Exception as e:          # never block the assembly on the drawings
                traceback.print_exc()
                drawings_out = {"error": f"drawings unavailable: {e}"}
        solid_out = self._solid_gearbox(params, tag) if params.get("solid") else None   # opt-in: the OCCT build takes time
        combined = f"asm_{tag}_all.stl"
        export_mesh_to_stl(np.vstack(all_v), np.vstack(all_f), os.path.join(OUTPUT_DIR, combined), name="idris_assembly")
        self._send_json(200, {
            "success": True,
            "parts": parts_out,
            "combined": {"filename": combined, "download_url": f"/download/{combined}",
                         "triangles": int(sum(p["triangles"] for p in parts_out))},
            "bbox_mm": asm["bbox"],
            "layout": asm["layout"],
            "warnings": asm["warnings"],
            "notes": list(asm.get("notes", [])) + [
                "Tooth profile: standard 20 deg involute, no root fillet. Bearings, seals, cover bolts and oil plugs "
                "are drawn as simplified envelopes (catalogue size, no balls or threads); keyways and fillets are not drawn."],
            "housing_params": asm.get("housing_params"),
            "bom": asm.get("bom"),
            "step": step_out,
            "drawings": drawings_out,
            "gdt": gdt_out,
            "bom_csv": {"filename": bom_name, "download_url": f"/download/{bom_name}"},
            "solid": solid_out,
        })

    def _solid_gearbox(self, params, tag):
        """The same variant as OCCT solids (geometry/gearbox_occt.py), next to the mesh parts: one STL per solid,
        the working drawings cut from the solids (housing, covers, shafts), the exact STEP and the AP242 files with
        GD&T. The mesh path stays: it also carries the seals, O-rings and oil plugs the solid model does not.
        Without cadquery-ocp the answer says so and nothing is approximated."""
        from geometry import kernel as _k
        if not _k.available():
            return {"available": False, "reason": "this server has no cadquery-ocp: only the mesh parts are given"}
        try:
            import base64 as _b64
            import engine_routes as _er
            from geometry import gearbox_occt as GO
            variant = {k: params.get(k) for k in ("design", "kinematics", "shaft", "housing_params", "materials")}
            gb = GO.build_gearbox(variant)
            checks = GO.check_gearbox(gb, sweep_steps=2)
            parts, all_v, all_f, off = [], [], [], 0
            for i, m in enumerate(GO.solid_meshes(gb, deflection=float(params.get("solid_deflection") or 0.1))):
                v = np.asarray(m["positions"], dtype=float).reshape(-1, 3)
                f = np.asarray(m["indices"], dtype=np.int64).reshape(-1, 3)
                fn = f"asm_{tag}_solid_{i}.stl"
                export_mesh_to_stl(v, f, os.path.join(OUTPUT_DIR, fn), name=m["name"])
                parts.append({"name": m["name"], "kind": m["kind"], "triangles": int(f.shape[0]),
                              "download_url": f"/download/{fn}"})
                all_v.append(v)
                all_f.append(f + off)
                off += v.shape[0]
            comb = f"asm_{tag}_solid_all.stl"
            export_mesh_to_stl(np.vstack(all_v), np.vstack(all_f), os.path.join(OUTPUT_DIR, comb), name="idris_solid")
            step_fn = f"asm_{tag}_exact.step"
            st = GO.gearbox_step(gb, os.path.join(OUTPUT_DIR, step_fn))
            hm = (params.get("housing_params") or {}).get("housing_material") or (params.get("materials") or {}).get("housing") or "Al7075-T6"
            sheets = []
            for d in GO.drawings(gb, hm):
                fn = f"asm_{tag}_solid_{d['sheet']}.svg"
                with open(os.path.join(OUTPUT_DIR, fn), "w", encoding="utf-8") as fh:
                    fh.write(d["svg"])
                sheets.append({"sheet": d["sheet"], "title": d["title"], "filename": fn, "download_url": f"/download/{fn}",
                               "ok": d.get("ok", True)})
            ap = []
            for a in _er.solid_ap242(GO, gb):
                if a.get("ok"):
                    fn = f"asm_{tag}_{a['filename']}"
                    with open(os.path.join(OUTPUT_DIR, fn), "wb") as fh:
                        fh.write(_b64.b64decode(a.pop("step_base64")))
                    a["download_url"] = f"/download/{fn}"
                ap.append(a)
            ok = not checks["interferences"] and all(h["ok"] for h in checks["holes"]) and all(s["match"] for s in checks["sections"])
            return {"available": True, "ok": ok, "parts": parts,
                    "combined": {"filename": comb, "download_url": f"/download/{comb}",
                                 "triangles": int(sum(p["triangles"] for p in parts))},
                    "step": {"filename": step_fn, "download_url": f"/download/{step_fn}", **{k: v for k, v in st.items() if k != "path"}},
                    "drawings": sheets, "ap242": ap,
                    "checks": {"interferences": checks["interferences"], "holes_ok": all(h["ok"] for h in checks["holes"]),
                               "sections_ok": all(s["match"] for s in checks["sections"]), "ratio": checks["ratio"]},
                    "notes": gb["notes"] + ["The solid model has no seals, O-rings or oil plugs: those stay in the mesh parts.",
                                            f"Modelled backlash {gb['backlash_mm']} mm (assumed)."]}
        except Exception as e:                       # the mesh answer still goes out; the reason is given
            traceback.print_exc()
            return {"available": True, "ok": False, "error": f"solid model failed: {type(e).__name__}: {e}"}

    def do_POST(self):
        POST_ROUTES = ("/generate-housing", "/generate-variants", "/generate-assembly", "/chat", "/edit-variant",
                       "/catalog/bolt-check", "/cad/review", "/cad/explore", "/cad/rank", "/design/job",
                       "/model/validate", "/model/build", "/assembly/manifest", "/assembly/node",
                       "/exchange/step", "/exchange/step-ap242", "/exchange/solidworks-macro", "/exchange/defeature", "/exchange/gearbox-occt",
                       "/engineer/solve", "/engineer/verify")
        import http_ext                     # Bagian F onward: routes owned by a small module of their own
        base = self.path.split("?")[0]
        is_ace = base in ("/fea", "/modal", "/cfd", "/review", "/part-check", "/weldment-check",
                        "/dfm/part") or base.startswith("/solve/")
        # every route handled below must be listed here (tests/test_routes.py checks it); a module registered in
        # http_ext keeps its own route list, so two sections never have to edit the same tuple
        if base not in POST_ROUTES and not is_ace and not http_ext.known_post(base):
            self._send_json(404, {"success": False, "error": "unknown endpoint"})
            return

        try:
            length = int(self.headers.get("Content-Length", 0))
            if base == "/v1/judge" and length > 200 * 1024:
                self._send_json(413, {"success": False, "error": "request larger than 200 KB (/v1/judge limit)"})
                return
            if length > 8_000_000:
                self._send_json(413, {"success": False, "error": "request larger than 8 MB (send renders at about 768 px)"})
                return
            raw = self.rfile.read(length) if length > 0 else b"{}"
            params = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:
            self._send_json(400, {"success": False, "error": f"invalid JSON body: {e}"})
            return

        # Review item 7a: every POST route that can call a paid provider is rate limited per IP before it
        # starts, exactly like /chat; http_ext / the modules name their own AI routes. The calls themselves are
        # counted in ai_budget (llm._post), which also covers the calls a background job makes later.
        if base == "/design/job" or http_ext.calls_ai(base):
            try:
                llm.check_rate(llm.client_ip(self.headers, self.client_address))
            except llm.LLMError as e:
                self._send_json(429, {"success": False, "error": str(e), "fallback": True})
                return

        http_ext.set_request_headers(dict(self.headers.items()))
        res = http_ext.handle_post(base, params)
        if res is not None:
            self._send_json(*res)
            return

        if is_ace:
            if self._ace_unavailable(self.path):
                return
            res = ace_post(self.path, params)
            if res is None:
                self._send_json(404, {"success": False, "error": "unknown endpoint"})
            else:
                self._send_ace(*res)
            return

        if base.startswith(("/model/", "/assembly/", "/exchange/", "/engineer/")):
            import engine_routes          # feature graph, assembly manifest, STEP in
            res = engine_routes.handle_post(base, params)
            if res is None:
                self._send_json(404, {"success": False, "error": "unknown endpoint"})
            else:
                self._send_json(*res)
            return

        # /design/job/<id>/recheck and /design/job/<id>/choose are handled by http_ext, which owns both routes
        # (`known_post` names them, so the gate above lets them through). The duplicate block that used to sit here
        # was unreachable: http_ext answers first, and an edit here never ran. `tests/test_routes_ui.py` proves
        # every route the Studio posts to is reachable, and that every handler in http_ext has its own entry.

        if base == "/design/job":
            # Bagian G1: a design is not cut off by the ~85 s HTTP limit, so it runs as a job
            import design_job
            status, payload = design_job.handle_submit(params)
            self._send_json(status, payload)
            return

        if base == "/chat":
            try:
                ip = llm.client_ip(self.headers, self.client_address)
                llm.check_rate(ip)
                ctx = params.get("context") if isinstance(params.get("context"), dict) else None
                ctx, _sf = _clean_shape_family(ctx)   # UI v65: the Studio's shape family, checked before any prompt
                concept_count, cc_error = _concept_count(params.get("concept_count"))   # UI v66 B
                if cc_error:
                    self._send_json(400, {"success": False, "error": cc_error, "ask": {
                        "k": "concept_count", "options": list(CONCEPT_OPTIONS), "default": 3}})
                    return
                from physics.simple_part import looks_like_part_request
                import cad_codegen
                import chat_trace as _CT
                msg = str(params.get("message") or "")[:llm.MAX_MSG]
                # v0.41 answers an unmatched sentence in the colleague layer, which sits before llm.interpret and so
                # before that function's own 400s. These guards keep the /chat contract: an empty message and a
                # provider name that does not exist are client errors, not a conversation to answer.
                if not msg.strip():
                    self._send_json(400, {"success": False, "error": "empty message"})
                    return
                if params.get("provider") not in (None, "", "auto") and params.get("provider") not in llm.PROVIDERS:
                    self._send_json(400, {"success": False, "error": "unknown provider",
                                          "providers": list(llm.PROVIDERS)})
                    return
                # What this turn really does, in the order it happens. Every answer below carries it; a step that
                # never ran is not in the list, so the Studio never draws a pretend thinking process.
                trace = _CT.Trace()
                trace.add(_CT.STEP_READ, f'"{str(params.get("message") or "")[:160]}"', "the message")
                _plain_send = self._send_json
                self._send_json = lambda code, payload: _plain_send(code, _CT.attach(payload, trace))
                # A new sentence about a different product must not inherit the open design (a table, then a plane).
                # Only a sentence that NAMES a product can reset; "make it lighter" and "80 mm" are about the design
                # that is open. The reason travels back as `context_reset` so the Studio can say "New design started".
                import cad_router as _CR
                ctx_reset = _CR.topic_reset(msg, ctx)
                if ctx_reset:
                    # The old project is kept in `context_reset.previous`, so nothing is thrown away silently; only the
                    # design blocks are dropped. A gearbox or engineering context runs on its own track and is never
                    # deleted by a new topic (review of PR #31, item 5).
                    keep = ("engineering", "advice", "pending_question", "given", "references")
                    ctx = {k: ctx[k] for k in keep if isinstance(ctx, dict) and k in ctx}

                def _send(code, out):
                    try:
                        if code == 200 and isinstance(out, dict) and ctx_reset:
                            out = {**out, "context_reset": ctx_reset}
                        # Rule 4: a question the brief still has travels beside the design result, once.
                        qs = (ctx or {}).pop("brief_questions", None) if isinstance(ctx, dict) else None
                        if qs and isinstance(out, dict):
                            out = {**out, "brief_questions": qs}
                    except Exception:
                        pass
                    self._send_json(code, out)
                # the bench answers what can be computed; the language layer may only quote those numbers
                eng, eng_verify = None, None
                try:
                    from ai import engineer as _ENG
                    given = ctx.get("given") if isinstance(ctx, dict) and isinstance(ctx.get("given"), dict) else None
                    eng = _ENG.solve(msg, given)
                    eng_verify = _ENG.verify
                    if eng.get("claims") or eng.get("missing"):
                        ctx = dict(ctx or {})
                        ctx["engineering"] = _ENG.chat_block(eng)
                except Exception:
                    traceback.print_exc()
                    eng, eng_verify = None, None
                # the bench already answered part of the question: this is a discussion, not a CAD request
                eng_ctx = bool(eng and (eng.get("claims") or eng.get("missing")))
                gear_ctx = bool(ctx and (ctx.get("advice") or ctx.get("pending_question")))
                cad_ctx = bool(ctx and (isinstance(ctx.get("cad_error"), dict) or isinstance(ctx.get("pending_cad"), dict)
                                        or isinstance(ctx.get("current_cad"), dict)))
                rl = params.get("reply_language")
                has_gearbox = bool(params.get("current") or params.get("variants"))
                from physics import parts_library as plib
                # v0.40.3 (doc 2, "the brief forgets the topic"): while a brief is open and its design has not
                # started, THIS message is a brief answer first. It is merged into the brief and the brief writes the
                # next question; the router is never asked, so a free answer ("pick up truck, electric actuator,
                # straight blade") cannot be read as a gearbox requirement. Two exceptions keep it a conversation: a
                # Studio chip fills a feature (or records a decline) with no AI, and a general engineering question is
                # answered as chat with the brief sent back untouched.
                import brief as _BRIEF
                open_brief = _BRIEF.is_open(ctx)
                bt = (_BRIEF.turn(open_brief, msg, ctx)
                      if open_brief and not (gear_ctx or cad_ctx or eng_ctx) else {"action": "none"})
                trace.add(_CT.STEP_BRIEF,
                          (f'open brief: {str(open_brief.get("object") or "the project")[:60]}, '
                           f'{"ready to design" if open_brief.get("ready") else "still asking"}')
                          if isinstance(open_brief, dict) else
                          "no open brief: this turn is read from the message alone", "brief.py")
                brief_turn = False
                if bt["action"] == "chip":
                    ctx = {**(ctx or {}), "brief": _BRIEF.merge(open_brief, bt["merge"], msg)}
                    brief_turn = True                 # the brief asks its next question in the block below
                elif bt["action"] == "chat":
                    # answered as an engineer; the brief is not touched and travels back whole, so the next message
                    # still continues it instead of starting from scratch
                    res = llm.discuss(params.get("provider"), msg, params.get("current"), params.get("variants"),
                                      params.get("selected"), {**(ctx or {}), "brief": open_brief}, rl)
                    res.update({"brief": open_brief, "brief_turn": True,
                                "route": {"route": "brief", "of": None,
                                          "reason": "a question while the brief is open, the brief is kept"}})
                    trace.add(_CT.STEP_ROUTE, 'route "brief" · a question while the brief is open; the brief is kept',
                              "brief.py")
                    _send(200, res)
                    return
                elif bt["action"] == "answer":
                    brief_turn = True
                # Bagian E: a plan is already in the context, and this message answers it. Nothing starts here:
                # without context.assembly_confirm the reply is the plan and the question "Start?", so a costly
                # part-by-part job never begins on its own.
                if (isinstance(ctx, dict) and isinstance(ctx.get("assembly_plan"), dict)
                        and _assembly_confirming(msg, ctx.get("assembly_plan"))):
                    trace.add(_CT.STEP_ROUTE, 'route "assembly" · this message answers the part-by-part plan',
                              "assembly")
                    _send(200, self._chat_assembly(msg, ctx, params.get("provider"), rl))
                    return
                hit = None
                # v0.40: a brief that is ready and an explicit "start" wins over the router: the design path gets the
                # decided brief, not a fresh reading of the sentence "3" or "ya".
                resumed = None
                # Rule 1 (Arya, 1 Dec 2026): the bench finding a number in the sentence ("3 kN", "AGMA 2001") is not
                # a reason to skip the reader. The router reads every fresh sentence; the bench's own numbers still
                # travel beside the answer. Only an open gearbox/repair keeps its track without a new reading.
                _repair = _repair_turn(ctx)
                if not (gear_ctx or cad_ctx):
                    try:
                        resumed = _BRIEF.resume(ctx, msg, concept_count)
                    except Exception:
                        traceback.print_exc()
                        resumed = None
                # v0.34: for a fresh sentence the AI reads first and picks the route; keyword rules are the fallback
                routed = None
                if resumed:
                    concept_count = resumed.get("concept_count") or concept_count
                    msg = resumed["message"]
                    ctx = dict(ctx or {})
                    ctx["brief"] = resumed["brief"]
                    routed = {"route": "assembly" if resumed["kind"] == "assembly" else "free_design",
                              "kind": resumed["kind"], "library_id": None, "query": {}, "concepts": [],
                              "reason": "design brief", "read_by": "design brief"}
                elif brief_turn:
                    # an open brief, and this message answers it: no route is read, no keyword rule decides
                    routed = {"route": "brief", "kind": (open_brief or {}).get("kind") or "part", "brief": {},
                              "library_id": None, "query": {}, "concepts": [],
                              "reason": "an open brief: this message answers it", "read_by": "design brief (open)"}
                elif not _repair:
                    # Bagian 2 (2 Dec 2026): an open design no longer skips the reading. The nozzle test sent its
                    # brief beside a `current_cad` from an earlier session, so this condition was false, no route
                    # was read, and `_chat_cad` wrote a flange recipe inside the chat request. A repair or an
                    # answer to a missing size is still not re-read (it is not a design sentence).
                    try:
                        # The route is a question or a brief, decided by the gate's own classifier; no library,
                        # primitive, ladder or gearbox route can catch a design brief before the gate sees it.
                        routed = design_route(msg, ctx)
                    except Exception as e:
                        traceback.print_exc()
                        ai_status.note(params.get("provider"), None, f"{type(e).__name__}: {e}")
                        routed = None
                # the reader is off or gave nothing usable: a whole product still never becomes one solid
                if not routed and not (gear_ctx or cad_ctx or eng_ctx):
                    routed = _CR.product_route(msg, None) or routed
                _route_name = (routed or {}).get("route") if isinstance(routed, dict) else None
                trace.add(_CT.STEP_ROUTE,
                          (f'route "{_route_name}" · {str((routed or {}).get("reason") or "the reader gave no reason")[:140]}'
                           if _route_name else
                           "no design route: this message is answered as a conversation"),
                          str((routed or {}).get("read_by") or "cad_router")[:80])
                # Bagian 1.1 (v0.40): the router said the sentence is not enough to start. The brief is written by
                # the engineer's next answers; no code, no planner, no job is started here.
                if routed and routed.get("route") == "brief":
                    br = self._chat_brief(msg, ctx, routed, params.get("provider"), rl)
                    if not br.get("continue"):
                        trace.add(_CT.STEP_ROUTE, 'route "brief" · the brief asks for the next answer; no design yet',
                                  "brief.py")
                        _send(200, {**br["out"], "brief_turn": True} if brief_turn else br["out"])
                        return
                    ctx = dict(ctx or {})
                    ctx["brief"] = br["brief"]
                    if br.get("questions"):
                        # rule 4: these questions are shown next to the design, not instead of it
                        ctx["brief_questions"] = br["questions"]
                    msg = br["message"]
                    kind = br.get("kind") or "part"
                    concept_count = br.get("concept_count") or concept_count
                    routed = {"route": "assembly" if kind == "assembly" else "free_design", "kind": kind,
                              "library_id": None, "query": {}, "concepts": [], "reason": "design brief",
                              "read_by": "design brief"}
                # Bagian E: the router read a whole product ("whole bicycle", "seluruh sepeda") -- the fat
                # single-solid path is never taken for it. The reply is the plan and the question "Start?".
                if routed and routed.get("route") == "assembly":
                    out = self._chat_assembly(msg, ctx, params.get("provider"), rl)
                    out["route"] = routed
                    trace.add(_CT.STEP_ROUTE, 'route "assembly" · the message names a whole product, so IDRIS plans it',
                              "assembly")
                    _send(200, out)
                    return
                # v0.36.2: a formula question is still looked up while a design is open; only a request that
                # changes or repairs that design (cad_error, or an answer to a missing size) is skipped. A design
                # request (whatever route the router picked), a greeting and a message that never asks for a
                # formula are skipped too. The solver registry wins (nothing is browsed), then the stored
                # candidates, then the web (a CANDIDATE that may not produce any number).
                pend = ctx.get("pending_cad") if ctx and isinstance(ctx.get("pending_cad"), dict) else None
                design_change = bool(isinstance((ctx or {}).get("cad_error"), dict) or (pend and pend.get("missing")))
                refs, _ref = None, None
                try:
                    from research import reference_flow as _REF
                    refs = _REF.for_chat(msg, eng, params.get("provider"), (routed or {}).get("route"),
                                         design_change=design_change)
                    _ref = _REF if refs is not None else None
                    if isinstance(refs, dict):
                        _items = refs.get("items") if isinstance(refs.get("items"), list) else []
                        trace.add(_CT.STEP_REFERENCES,
                                  f'mode "{refs.get("mode") or "-"}" · {len(_items)} item(s) · query "{msg[:80]}"',
                                  "/references/design")
                    if refs and refs.get("block"):
                        ctx = dict(ctx or {})
                        ctx["references"] = refs["block"]
                except Exception:
                    traceback.print_exc()
                    refs, _ref = None, None
                # v0.41: a message that asks no solver is answered by the colleague layer, with the session history
                # and the open project in hand. Before this, route "other" fell through to the gearbox language
                # template, so "cuy" on a snow plow project asked for power, input RPM and gear ratio.
                _prim_chk = looks_like_part_request(msg)
                _obj_chk = cad_codegen.looks_like_object_request(msg, has_gearbox=has_gearbox)
                if (not (gear_ctx or cad_ctx or eng_ctx) and not _prim_chk and not _obj_chk
                        and params.get("message") and not _gearbox_sentence(params.get("message"))
                        and (routed is None or routed.get("route") == "other")):
                    try:
                        import colleague
                        out = colleague.answer(params.get("provider"), str(params.get("message") or ""),
                                               params.get("history"), ctx, params.get("current"),
                                               params.get("variants"), params.get("selected"), rl)
                        if routed:
                            out["route"] = routed
                        if ctx and isinstance(ctx.get("brief"), dict):
                            out["brief"] = ctx["brief"]
                        self._send_json(200, out)
                        return
                    except Exception:
                        traceback.print_exc()
                if routed and routed["route"] == "library":
                    hit = (routed["library_id"], routed["query"])
                elif routed and routed["route"] in ("free_design", "gearbox", "primitive"):
                    hit = None
                elif not (gear_ctx or eng_ctx or (ctx and isinstance(ctx.get("cad_error"), dict))):
                    hit = (plib.follow_up(str(pend.get("request") or ""), msg, pend.get("missing")) if pend
                           else plib.match_sentence(msg))
                is_prim = looks_like_part_request(msg)
                is_obj = cad_codegen.looks_like_object_request(msg, has_gearbox=has_gearbox)
                if routed and routed["route"] != "other":
                    is_prim, is_obj = routed["route"] == "primitive", routed["route"] == "free_design"
                if hit:
                    tid, q = hit
                    r = plib.resolve(tid, q)
                    if not r.get("ok") and r.get("errors") and not r.get("missing") and cad_codegen.cad_order():
                        # not in the library table (e.g. bearing 6310, M6x21): IDRIS designs it with the CAD tools
                        why = "; ".join(r["errors"])
                        out = self._chat_cad(msg if not pend else f"{pend.get('request')} {msg}", None,
                                             params.get("provider"), rl)
                        out["answer"] = (f"Not in the IDRIS standard library ({why}), so IDRIS designs it as a custom "
                                         f"part. Dimensions are not from a standard table.\n" + out["answer"])
                        out["library"] = {"id": tid, "query": q, "ok": False, "errors": r["errors"],
                                          "suggest": r.get("suggest"), "fallback": "custom_cad"}
                        if out.get("cad"):
                            out["cad"]["kind"] = "functional"
                        _CT.record_build(trace, out)
                        _send(200, out)
                        return
                    cad = r.get("cad")
                    if not r.get("ok") and r.get("missing"):
                        cad = {"title": plib.TEMPLATES[tid]["name"], "kind": "interface", "process": None,
                               "material": "steel", "params": [], "code": None, "expect": [], "variants": [],
                               "missing": r["missing"], "holes": [], "read_by": "IDRIS library (standard table)",
                               "library": {"id": tid, "query": q}}
                    _send(200, {"success": True, "intent": "discuss", "answer": plib.chat_answer(tid, r),
                                          "actions": [], "params": {}, "rejected": [], "select": None, "compare": None,
                                          "cad": cad, "library": {"id": tid, "query": q, "ok": r.get("ok"),
                                                                  "errors": r.get("errors", []),
                                                                  "suggest": r.get("suggest")},
                                          "provider": "IDRIS library", "language": "en", "route": routed})
                    return
                # Arya's rules of 29 Nov 2026: the design door has no keyword veto. A sheet-metal request, a
                # sentence with a load or a stress word, all of it builds when the router read it as a design;
                # only a message with nothing to build stays with the bench.
                if _design_door_wins(cad_ctx, gear_ctx, is_prim, is_obj):
                    decision = _concept_decision(routed, ctx, concept_count, msg)
                    if decision == "job":
                        if not routed:
                            # no router reading: the fallback rules named a design, and the answer says so
                            routed = {"route": "free_design", "kind": "part", "library_id": None, "query": {},
                                      "concepts": [], "reason": "intent from fallback rules",
                                      "read_by": "intent from fallback rules"}
                            trace.update(_CT.STEP_ROUTE, 'route "free_design" · intent from fallback rules',
                                         source="fallback rules")
                        # Rule A is the design door now: the brief starts a job (read -> research -> calculate ->
                        # concept -> five variants -> choose), so the answer carries the estimate, the six stages
                        # and the poll route. The concept question that used to stand here is gone: a job with
                        # rule A's five variants starts at once, and `concept_count` only picks 3/5/7/10.
                        out = _design_job_reply(msg, ctx, params.get("provider"), concept_count)
                        if out is None:
                            self._send_json(503, {"success": False,
                                                  "error": "The design queue is full. Please retry in a minute."})
                            return
                        out["routed"] = routed          # the router's own reading, kept beside route "design_job"
                        if ctx and isinstance(ctx.get("brief"), dict):
                            out["brief"] = ctx["brief"]
                        trace.add("Started rule A", (f"job {out['job_id']} · {out['stage_count']} stages · "
                                                     f"{out['concept_count']} variants · estimate "
                                                     f"{out['eta_s']} s"), "design_job.py")
                        _CT.record_build(trace, out)
                        _send(200, out)
                        return
                    out = self._chat_cad(msg, ctx, params.get("provider"), rl)
                    _CT.record_build(trace, out)
                    if routed:
                        out["route"] = routed
                    if ctx and isinstance(ctx.get("brief"), dict):
                        out["brief"] = ctx["brief"]
                    _send(200, out)
                    return
                if not gear_ctx and not eng_ctx and is_prim:
                    part = self._design_part(str(params.get("message"))[:600], params.get("provider"))
                    _send(200, {"success": True, "intent": "discuss", "answer": part["answer"], "actions": [],
                                          "params": {}, "rejected": [], "select": None, "compare": None,
                                          "part": part, "provider": part["read_by"]})
                    return
                res = llm.interpret(params.get("provider"), params.get("message"), params.get("current"),
                                    params.get("variants"), params.get("selected"), ctx, rl)
                if eng and eng_verify:
                    res["engineering"] = {"topic": eng.get("topic"), "claims": eng.get("claims"),
                                          "missing": eng.get("missing"), "notes": eng.get("notes"),
                                          "advice": eng.get("advice"), "review": eng.get("review"),
                                          "review_summary": eng.get("review_summary")}
                    res["unverified"] = eng_verify(res.get("answer") or "", eng)
                if refs and _ref:
                    res["references"] = {k: refs.get(k) for k in ("mode", "topic", "solvers", "items", "saved",
                                                                 "notes", "reasons", "branch", "error", "searched")}
                    # the label is shown even when the model forgets it: a candidate is never a result
                    note = _ref.reply_note(refs)
                    if note and note not in (res.get("answer") or ""):
                        res["answer"] = ((res.get("answer") or "").rstrip() + "\n\n" + note)[:2400]
                # v0.34: an object in a language the keyword list does not know is already caught above -- by the
                # AI router (cad_router.route) and by looks_like_object_request / looks_like_part_request. This used
                # to be a second chance for such sentences: anything the gearbox reader could not read went to the
                # CAD designer, so a greeting or a plain question with no gearbox loaded came back as "IDRIS could
                # not get valid CAD code" instead of an answer. Only a positive signal may start a design now; when
                # the AI returns nothing usable, the sanitized reply is the honest answer.
                _send(200, {"success": True, **res})
            except llm.LLMError as e:
                self._send_json(e.status, {"success": False, "error": str(e), "attempts": e.attempts, "fallback": True})
            except Exception as e:
                traceback.print_exc()
                self._send_json(500, {"success": False, "error": "chat failed", "detail": _fault(e), "fallback": True,
                                      "solver_version": SOLVER_VERSION})
            return
        if base == "/catalog/bolt-check":
            from physics import catalog
            self._send_json(200, {"success": True, **catalog.bolt_check(params)})
            return
        if base == "/cad/rank":
            # rank checked concepts / variants: meets the targets first, then lightest; no FEA result -> not ranked
            import cad_explore
            try:
                res = params.get("results") if isinstance(params.get("results"), list) else []
                r = cad_explore.rank(res, params.get("targets") if isinstance(params.get("targets"), dict) else {})
                if not any(x["status"] in ("pass", "fail") for x in r["ranking"]):
                    r["summary"] = ("No strength result yet, so the concepts are not ranked. Give the load and where "
                                    "the part is held, then run the strength check on each concept.")
                self._send_json(200, {"success": True, **r})
            except Exception as e:
                traceback.print_exc()
                self._send_json(400, {"success": False, "error": "rank failed", "detail": _fault(e)})
            return
        if base == "/cad/explore":
            # ACE for free-form parts: which variants to build next + ranking of the FEA-checked ones. No AI call.
            import cad_explore
            try:
                targets = {**(params.get("targets") if isinstance(params.get("targets"), dict) else {})}
                req = (params.get("cad") or {}).get("requirements") if isinstance(params.get("cad"), dict) else None
                if isinstance(req, dict):
                    targets.setdefault("design_factor", req.get("design_factor"))
                    targets.setdefault("max_deflection_mm", req.get("max_deflection_mm"))
                r = cad_explore.plan(params.get("cad") if isinstance(params.get("cad"), dict) else {}, targets,
                                     params.get("results") if isinstance(params.get("results"), list) else None,
                                     params.get("max_variants") or 8, params.get("round") or 1,
                                     bool(params.get("free_user_params")))
                self._send_json(200, {"success": True, **r})
            except Exception as e:
                traceback.print_exc()
                self._send_json(400, {"success": False, "error": f"explore failed: {e}"})
            return
        if base == "/cad/review":
            # Browser sends renders of the built part; AI looks and returns verdict ok / revise (+ new cad).
            try:
                ip = llm.client_ip(self.headers, self.client_address)
                llm.check_rate(ip)
            except llm.LLMError as e:
                self._send_json(429, {"success": False, "error": str(e)})
                return
            import cad_codegen
            try:
                r = cad_codegen.review(params.get("request"), params.get("cad"), params.get("images"),
                                       params.get("measurements"), int(params.get("round") or 1), params.get("provider"),
                                       params.get("reply_language"))
                self._send_json(200, {"success": r["ok"], **r})
            except Exception as e:
                traceback.print_exc()
                self._send_json(500, {"success": False, "error": f"review failed: {e}"})
            return
        if base == "/generate-variants":
            self._handle_variants(params)
            return
        if base == "/edit-variant":
            self._handle_edit(params)
            return
        if base == "/generate-assembly":
            self._handle_assembly(params)
            return

        missing = [f for f in REQUIRED_FIELDS if f not in params]
        if missing:
            self._send_json(400, {"success": False, "error": f"missing required fields: {missing}"})
            return

        try:
            envelope_width = float(params["envelope_width"])
            envelope_height = float(params["envelope_height"])
            envelope_depth = float(params["envelope_depth"])
            gear_ratio = float(params["gear_ratio"])
            wall_thickness = float(params["wall_thickness"])
            bore_diameter = float(params["bore_diameter"]) if params.get("bore_diameter") is not None else None
        except (TypeError, ValueError) as e:
            self._send_json(400, {"success": False, "error": f"invalid parameter type: {e}"})
            return

        try:
            result = generate_housing(
                envelope_width=envelope_width,
                envelope_height=envelope_height,
                envelope_depth=envelope_depth,
                gear_ratio=gear_ratio,
                wall_thickness=wall_thickness,
                bore_diameter=bore_diameter,
            )
        except ValueError as e:
            self._send_json(422, {"success": False, "error": str(e)})
            return
        except Exception as e:
            traceback.print_exc()
            self._send_json(500, {"success": False, "error": f"generation failed: {e}"})
            return

        filename = f"housing_{uuid.uuid4().hex[:8]}.stl"
        filepath = os.path.join(OUTPUT_DIR, filename)
        export_mesh_to_stl(result.verts_mm, result.faces, filepath, name=filename)

        self._send_json(200, {
            "success": True,
            "input_parameters": {
                "envelope_width_mm": envelope_width,
                "envelope_height_mm": envelope_height,
                "envelope_depth_mm": envelope_depth,
                "gear_ratio": gear_ratio,
                "wall_thickness_mm": wall_thickness,
            },
            "computed": {
                "bore_diameter_mm": round(result.bore_diameter_mm, 3),
                "volume_mm3": round(result.volume_mm3, 3),
                "bounding_box_mm": {k: round(v, 3) for k, v in result.bbox_mm.items()},
                "triangle_count": int(result.faces.shape[0]),
            },
            "file": {
                "filename": filename,
                "format": "STL (binary)",
                "server_path": filepath,
                "download_url": f"/download/{filename}",
            },
        })


def main():
    if observe.init():                                       # SENTRY_DSN set and sentry_sdk installed
        print("Sentry error reporting on (errors only, scrubbed; see observe.py)")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Idris Core POC backend running on http://{HOST}:{PORT}")
    print(f"Generated files are saved to: {OUTPUT_DIR}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Shutting down.")
        server.shutdown()


if __name__ == "__main__":
    main()
