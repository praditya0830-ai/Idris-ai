"""One design as a background job (Bagian G): plan -> code -> measure -> DFM -> review -> FEA -> repair.

Why a job: the HTTP path is cut at about 85 s by the proxy, and a design that is worth checking needs more
than that. This runs on the existing single-worker queue (`ace_core/jobs.py`), writes a readable log in
`events`, and is polled through `GET /design/job/<id>`.

Honest split of work, because the solver does not run the CAD kernel:
  * code      — the AI writes replicad code (`cad_codegen.generate`), the server checks it statically;
  * build     — the kernel runs in the browser. It counts as *checked* only when the client sends the kernel
                measurements with the request (`measurements`); otherwise the step says so;
  * review    — needs renders from the browser, so it is `not_checked` unless a reviewer is passed in;
  * FEA       — needs a mesh, so it runs only when a `fea` callable is passed in (Part Stress in the browser,
                or a test double); a step that did not run is never reported as a pass.
No number here is invented: every value in `checks` comes from `cad_codegen`, `physics/dfm_rules.py`, or the
caller's kernel/FEA numbers, and every limit carries its source.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time

from ace_core import jobs
import design_feed
import design_rules as rules
from physics import dfm_rules

import design_rules as rules

# Arya's rules of 29 Nov 2026: a design has no time limit. Both time defaults are 0, which means "no limit"; an
# operator can still set a positive value, and the only guard left is the provider call's stall watchdog
# (llm.stall_s). The line and round defaults stay finite, because those are about answer size, not design time.
DEFAULTS = {"IDRIS_CAD_CALL_S": 0.0, "IDRIS_PART_BUDGET_S": 0.0,
            "IDRIS_CAD_MAX_LINES": 200.0, "IDRIS_DESIGN_ROUNDS": 4.0}
STEPS = ("plan", "code", "build", "measure", "dfm", "review", "fea", "repair")

# ------------------------------------------------------------------ the stage plan (rules of 29 Nov 2026)
# Rule A is the one this job runs: one part, from reading the request to the variants the engineer chooses. Every
# real step is reported under the stage it belongs to, and a stage the job does not run is listed as `not_run`
# rather than drawn as if it happened.
#
# Correction after the review of #49: reading, researching and sizing are not the same work as building, and a
# build is not a calculation. `plan` reads, a sizing number is calculated, choosing the base shape is the concept,
# every code/build/measure of a variant belongs to `variants`, and DFM / FEA are the per-variant analysis shown at
# `show_and_choose` (rule 6). A repair rebuilds a variant.
STAGE_OF_STEP = {"plan": "read", "research": "research", "sizing": "calculate", "concept": "concept",
                 "code": "variants", "build": "variants", "measure": "variants", "repair": "variants",
                 "dfm": "show_and_choose", "review": "show_and_choose", "fea": "show_and_choose"}
_CONCEPT_STAGE = {"plan": "read", "research": "research", "sizing": "calculate", "concept": "concept",
                  "code": "variants"}
_TERMINAL_EVENT = ("pass", "fail", "warn", "not_checked")


def plan(parts: int = 1, concept_count: int | None = None) -> dict:
    """What the engine says before it starts: the rule, its stages and the variants per part.

    A design job writes one part, so what the job itself reports is rule A (see `stage_plan`); this is what the
    route tells the Studio, including the rule a brief with more than one part follows.
    """
    try:
        n = max(1, int(parts or 1))
    except (TypeError, ValueError):
        n = 1
    out = rules.summary(rules.rule_for(n), n, _variant_count(concept_count, rules.rule_for(n)))
    out["design_job_rule"] = rules.RULE_PART
    return out


def _variant_count(concept_count, rule: str = rules.RULE_PART):
    """How many variants: the rule's default (5 for a part), or the engineer's count when the rule allows it.

    Review of #49, item 2: `None` used to mean one design for a part, which contradicts rule A. It now means
    rule A's default of five, and 3/5/7/10 still work when the engineer asks for them.
    """
    if concept_count is None:
        return rules.variants_for(rule)
    try:
        return rules.variants_for(rule, concept_count)
    except ValueError:
        return concept_count


def stage_of(step: str, concept: bool = False) -> str | None:
    """Which rule stage a job step belongs to; None for a step the stage list does not name."""
    return (_CONCEPT_STAGE if concept else STAGE_OF_STEP).get(str(step or ""))


def stage_plan(rule: str, events: list) -> list:
    """The rule's stages, each with what the log proves: done, running, waiting, or not_run in this job."""
    seen: dict = {}
    for e in events or []:
        name = e.get("stage")
        if name:
            seen.setdefault(name, []).append(str(e.get("status") or ""))
    order = list(rules.stages(rule))
    rows = []
    for name in order:
        got = seen.get(name) or []
        if not got:
            state = "not_run"
        elif "waiting" in got:
            state = "waiting"
        elif any(s in _TERMINAL_EVENT for s in got):
            state = "done"
        else:
            state = "running"
        rows.append({"stage": name, "state": state})
    # Review of #49, item 1: a stage is never drawn as done because a later stage ran. Only its own terminal
    # event counts, so a stage that did not really run stays `not_run`.
    return rows


def stage_now(rows: list, events: list | None = None) -> str | None:
    """The stage the job is in: the one it waits at, else the stage of its last logged step.

    The last logged step answers it because the job does not walk the rule's list strictly (the code is written
    before it is measured), so the stage list alone cannot say where the work is.
    """
    for row in rows or []:
        if row.get("state") == "waiting":
            return row.get("stage")
    for e in reversed(events or []):
        if e.get("stage"):
            return e["stage"]
    for row in rows or []:
        if row.get("state") == "running":
            return row.get("stage")
    reached = [r["stage"] for r in (rows or []) if r.get("state") == "done"]
    return reached[-1] if reached else None

# Sent with every design request, digit-free so it can never be mistaken for an engineer's size: the workspace
# replays the build order, and the old "keep it short" habit is lifted by IDRIS_CAD_MAX_LINES (Bagian G1/G4).
_STEP_ASK = ("\n\nBuild order: the workspace builds the part one step at a time, so put one short comment before "
             "each feature: // step: base plate, // step: holes, // step: ribs (two to six steps). The server allows "
             "code up to the line limit in IDRIS_CAD_MAX_LINES, so do not cut the design short to stay small.")

_STORE: dict = {}
_LOCK = threading.Lock()
_DURATIONS: list = []                      # seconds per finished design, for the E4b/G1 estimate

# Review of PR #5-#8, item 8: the build, the renders and the strength numbers happen in the browser, so a
# round has to wait for them. The wait is bounded: a browser that never answers stops the job with a plain
# reason instead of leaving the round marked not checked forever.
FEEDBACK_ENV = "IDRIS_JOB_FEEDBACK_WAIT_S"
DEFAULT_FEEDBACK_WAIT_S = 600.0
_WAIT: dict = {}                           # job_id -> {round, need, event, data, since}


def setting(name: str) -> float:
    """A limit from the environment, with the loose default Bagian G asks for (never a crash on a typo)."""
    raw = os.environ.get(name)
    try:
        return float(raw) if raw not in (None, "") else DEFAULTS[name]
    except (TypeError, ValueError):
        return DEFAULTS[name]


def average_design_s() -> float:
    """Running average of a finished design, or 60 s before the first one (G1/E4b: an estimate, not a promise)."""
    with _LOCK:
        done = list(_DURATIONS)
    return round(sum(done) / len(done), 1) if done else 60.0


# Rule 8: the estimate is information, never a limit. Without measured history the initial ranges Arya set are used.
ESTIMATE_CLASSES = (("simple", 1.0, 3.0), ("moderately complex", 5.0, 15.0), ("very complex", 20.0, 60.0))


def complexity_for(parts: int = 1) -> str:
    """The three classes of rule 8, from how many parts the design needs (1 / 2-5 / more than 5)."""
    n = max(1, int(parts or 1))
    return "simple" if n == 1 else ("moderately complex" if n <= 5 else "very complex")


def estimate_s(unique_parts: int = 1, standard_parts: int = 0) -> dict:
    """What to tell the engineer before starting: a class, a range in minutes, and no limit at all.

    The range comes from finished designs when there are any (`basis: measured`), and otherwise from the initial
    ranges: 1-3 minutes simple, 5-15 moderately complex, 20-60 very complex.
    """
    unique_parts = max(0, int(unique_parts or 0))
    standard_parts = max(0, int(standard_parts or 0))
    cls = complexity_for(unique_parts + standard_parts)
    low, high = next((lo, hi) for name, lo, hi in ESTIMATE_CLASSES if name == cls)
    per = average_design_s()
    with _LOCK:
        measured = bool(_DURATIONS)
    if measured:
        low = high = round(per * max(1, unique_parts) / 60.0, 1)
    return {"parts_to_design": unique_parts, "standard_parts": standard_parts, "per_part_s": per,
            "estimate_s": round(unique_parts * per, 1), "class": cls,
            "minutes_low": low, "minutes_high": high, "limit": None,
            "basis": "measured designs" if measured else "initial range (no design measured yet)",
            "message": (f"This design is {cls}. Estimated about {low:g}-{high:g} minutes, so the result is "
                        f"accurate. You can keep working; I'll show each step.")}


# ------------------------------------------------------------------ browser feedback (item 8)
def feedback_wait_s() -> float:
    """IDRIS_JOB_FEEDBACK_WAIT_S: how long one round waits for the browser (0 = never wait)."""
    raw = os.environ.get(FEEDBACK_ENV)
    try:
        wait = float(raw) if raw not in (None, "") else DEFAULT_FEEDBACK_WAIT_S
    except (TypeError, ValueError):
        return DEFAULT_FEEDBACK_WAIT_S
    return max(0.0, wait)


# The cad contract the Studio needs to build a round: the shapes and sizes, without the server's own bookkeeping.
CAD_KEYS = ("title", "kind", "process", "material", "params", "code", "expect", "requirements", "steps",
            "concept", "variants", "warnings")


def cad_contract(cad: dict | None) -> dict | None:
    """The `cad` object of one round, as the browser builds it (steps included). None when there is no code yet."""
    if not isinstance(cad, dict) or not cad.get("code"):
        return None
    return {k: cad[k] for k in CAD_KEYS if k in cad}


def cad_hash(cad: dict | None) -> str | None:
    """sha256 of the round's code, so the Studio can tell a new round from the one it already built."""
    code = str((cad or {}).get("code") or "")
    return hashlib.sha256(code.encode("utf-8")).hexdigest() if code else None


def waiting_for(job_id: str | None) -> dict | None:
    """What this job waits for right now: {need, round, since, cad, cad_hash}, or None.

    `cad` is the contract of the round being waited for (params, code, expect, requirements, steps, concept):
    without it the Studio knows that it must build something but not what.
    """
    if not job_id:
        return None
    with _LOCK:
        box = _WAIT.get(job_id)
        if box is None or box["event"].is_set():
            return None
        return {"need": box["need"], "round": box["round"], "since": box["since"],
                "cad": box.get("cad"), "cad_hash": box.get("cad_hash")}


def browser_feedback(job_id: str | None):
    """The callable a round uses to ask the browser for its half of the circle, then wait for it."""
    def ask(rnd: int, need: str, cad: dict | None = None) -> dict:
        wait_s = feedback_wait_s()
        if not job_id or wait_s <= 0:
            return {"skipped": True}
        box = {"round": rnd, "need": need, "event": threading.Event(), "data": {}, "since": time.time(),
               "cad": cad_contract(cad), "cad_hash": cad_hash(cad)}
        with _LOCK:
            _WAIT[job_id] = box
            store = _STORE.setdefault(job_id, {"events": [], "result": None, "created": time.time()})
            store["waiting_for"] = need
            store["waiting_round"] = rnd
        try:
            answered = box["event"].wait(wait_s)
        finally:
            with _LOCK:
                _WAIT.pop(job_id, None)
                store = _STORE.get(job_id) or {}
                store.pop("waiting_for", None)
                store.pop("waiting_round", None)
        if not answered:
            return {"timeout": True, "waited_s": round(time.time() - box["since"], 1), "need": need}
        return dict(box["data"] or {})
    return ask


def accept_feedback(job_id: str, rnd=None, measurements=None, review_images=None, part_check=None,
                    cad_hash_given=None) -> tuple:
    """POST /design/job/<id>/feedback: one round's build, renders and strength numbers, from the browser.

    `cad_hash_given` is optional but checked: a browser that measured a different round must not have its
    numbers counted for this one, so a mismatch is refused (409) with the hash it should have built.
    """
    with _LOCK:
        box = _WAIT.get(job_id)
        target = box["round"] if box else None
        need = box["need"] if box else None
        want_hash = box.get("cad_hash") if box else None
    if box is None:
        return 404, {"success": False,
                     "error": f"job '{str(job_id)[:40]}' is not waiting for the browser right now (it may be "
                              f"finished, or it has not written code yet)"}
    try:
        got_round = int(rnd) if rnd is not None else target
    except (TypeError, ValueError):
        got_round = target
    if got_round != target:
        return 409, {"success": False, "error": f"the job is waiting for round {target}, not {got_round}",
                     "round": target, "waiting_for": need, "waiting_cad_hash": want_hash}
    given_hash = str(cad_hash_given or "").strip().lower()
    if given_hash and want_hash and given_hash != want_hash:
        return 409, {"success": False,
                     "error": ("these numbers were measured on a different code than the round the job is waiting "
                               "for, so they were not counted; build the cad of round "
                               f"{target} (waiting_cad on GET /design/job/{job_id}) and send its hash"),
                     "round": target, "waiting_for": need, "waiting_cad_hash": want_hash}
    data = {"measurements": measurements if isinstance(measurements, dict) else None,
            "review_images": [im for im in review_images if isinstance(im, dict)]
                            if isinstance(review_images, list) else None,
            "part_check": part_check if isinstance(part_check, dict) else None}
    given = [k for k, v in data.items() if v]
    if not given:
        return 400, {"success": False,
                     "error": "send at least one of measurements, review_images or part_check"}
    with _LOCK:
        box["data"] = data
    box["event"].set()
    return 200, {"success": True, "job_id": job_id, "round": target, "accepted": given,
                 "cad_hash": want_hash, "poll": f"/design/job/{job_id}"}


def handle_feedback(base: str, params: dict):
    """Route hook: /design/job/<id>/feedback (http_ext asks this, so main.py needs no new route line)."""
    p = str(base or "").rstrip("/")
    if not (p.startswith("/design/job/") and p.endswith("/feedback")):
        return None
    job_id = p[len("/design/job/"):-len("/feedback")].strip("/")
    return accept_feedback(job_id, params.get("round"), params.get("measurements"),
                           params.get("review_images"), params.get("part_check"), params.get("cad_hash"))


_BUILDS: dict = {}                       # (job_id, variant) -> "building" | "round n · retrying" | loop status


def _run_work_loop(job_id: str, index: int, got: dict, brief: str, feed, key=None,
                   read_out: dict | None = None) -> dict:
    """Rule 11 behind the build: measure and check the variant on the server kernel, and only then call it done.

    -> the variant row with `status`, `exportable` and `work_loop`. A variant whose geometry built but whose checks
    are red (or were never measured because no kernel is configured) is never `done`: it is `not_finished` or
    `not_checked`, with the reason, and the preview and geometry are kept so the engineer can see what happened.
    """
    if not got.get("built"):
        return _with_statuses(got)
    try:
        import design_loop
    except ImportError:                     # an older build without the loop still returns the built variant
        return _with_statuses(got)
    cad = got.get("cad") if isinstance(got.get("cad"), dict) else {}
    steps = [s for s in (cad.get("feature_tree") or []) if isinstance(s, dict)]
    if not steps:
        # Part 5: "built (code), 0 feature steps" still goes through the one status, so it cannot show as built.
        return _with_statuses(got)
    if key is not None:
        with _LOCK:
            _BUILDS[key] = "building"
    # a worker that is still waking up (Cloud Run with `--min-instances 0`) is a cold start, not a failure
    if feed is not None and design_loop.kernel_status().get("state") != "ok":
        feed.add("variants", "note", "Starting the CAD kernel…",
                 "the server kernel is waking up (cold start); the first round waits for it, and the number it "
                 "reports is still measured, never guessed", variant=index + 1)
    if feed is not None:
        feed.add("variants", "build", f"Variant {index + 1}: checking it against every given number",
                 "the work loop runs on the server kernel, round by round", variant=index + 1)

    def each(entry):
        if key is None:
            return
        with _LOCK:
            _BUILDS[key] = f"round {entry.get('n')} · retrying"
            # X40 of 10 Dec 2026: the row the Studio polls says what the build is doing, and which round it is on,
            # instead of showing yesterday's status until the loop ends.
            box = _STORE.get(job_id) or {}
            rows = ((box.get("result") or {}).get("variants") if isinstance(box.get("result"), dict) else None)
            if isinstance(rows, list) and 0 < index <= len(rows) and isinstance(rows[index - 1], dict):
                rows[index - 1] = {**rows[index - 1], "status": "retrying",
                                   "round": int(entry.get("n") or 0)}
                box["result"]["variants"] = rows

    # Part 1 (5 Dec 2026): the brief's contract is the reading's own features when the reader named them, so the
    # loop judges the recipe against the part the engineer asked for - and retries it, instead of asking.
    report = design_loop.run_variant(brief=brief, steps=steps, feed=feed, variant=index + 1, on_round=each,
                                     read_out=read_out if isinstance(read_out, dict) else None,
                                     material=str(cad.get("material") or "") or None)
    state = design_loop.apply(report)
    out = {**got, "status": state["status"], "exportable": state["exportable"],
           "work_loop": {**state, "checks": report.get("checks"), "red": report.get("red"),
                         "changed_from_given": report.get("changed_from_given"),
                         "steps": report.get("steps"), "history": report.get("history")}}
    if feed is not None:
        feed.add("variants", "pass" if state["status"] == "done" else "check",
                 f"Variant {index + 1}: {state['label']}", str(state.get("message") or "")[:400],
                 variant=index + 1, round=state.get("round"))
    return _with_statuses(out)


STATUS_FIELDS = ("preview_ready", "recipe_validated", "geometry_built", "geometry_measured",
                 "dfm_status", "fea_status")


def _with_statuses(row: dict) -> dict:
    """Add the six separate statuses to a variant row (Part 3 of 5 Dec 2026).

    One word could not say both `built: true` and `not_checked`. These six say exactly which step produced which
    fact, and `status_why` carries the reason for every one that is not true, so the Studio can write "belum
    dicek" with its reason instead of "failed".
    """
    try:
        import variant_status
    except ImportError:
        return row
    out = dict(row or {})
    st = variant_status.apply(out)          # Part 5: one `built`, from the kernel solid and its measurements
    for k in STATUS_FIELDS:
        out[k] = st[k]
    out["kernel_built"] = st["kernel_built"]
    out["built"] = st["built"]
    out["status_why"] = st["why"]
    out["status_not_checked"] = st["not_checked"]
    return out


def _variant_index(params: dict, count: int):
    raw = (params or {}).get("variant", (params or {}).get("index"))
    try:
        if isinstance(raw, bool):
            raise ValueError
        index = int(raw)
    except (TypeError, ValueError):
        return None, (400, {"success": False, "error": "send variant: the 1-based number of the variant you pick",
                            "variants": count})
    if not 1 <= index <= count:
        return None, (400, {"success": False, "error": f"variant must be between 1 and {count}",
                            "variants": count})
    return index, None


def pipeline_build_fn(job_id: str):
    """The `build_fn` a design-gate job uses (Bagian 3, 10 Dec 2026).

    A variant that was not built yet goes through `design_pipeline`: the job's own locked contract, a recipe from
    Claude, the worker's builder, and `contract_check` as the judge. `design_flow.build_variant` is the old path and
    is never called for a job the gate produced: two build paths is how a variant's picture and its numbers came
    apart (audit X21/X36).
    """
    def fn(row, basis, read, brief, index):
        import design_gate
        import design_pipeline
        with _LOCK:
            result = ((_STORE.get(job_id) or {}).get("result") or {})
        out = design_pipeline.run(str(brief or ""), contract=_locked_contract(result),
                                  feed=feed_for(job_id))
        got = design_gate._variant(out, str(brief or ""))
        got["variant"] = index
        return got
    return fn


def build(job_id: str, params: dict, build_fn=None, wait: bool = True):
    """POST /design/job/<id>/build: build ONE variant the engineer picked (rule 10).

    -> (status, payload). A variant that is already built is returned as it is (`reused: true`) and is never
    built twice. Only the picked variant runs the ladder; the others stay previews. With `wait=False` the build
    runs on a thread and the answer is 202, which is what the route does so the HTTP request is short.
    """
    with _LOCK:
        box = _STORE.get(job_id)
        if not box:
            return 404, {"success": False, "error": f"unknown design job '{str(job_id)[:40]}'"}
        result = box.get("result") or {}
        rows = list(result.get("variants") or [])
        status_ = (jobs.status(job_id) or {}).get("status")
    if not rows:
        return 409, {"success": False, "error": "this job has no variants yet; it is still reading the brief",
                     "job_id": job_id, "status": status_}
    index, bad = _variant_index(params, len(rows))
    if bad:
        return bad
    row = rows[index - 1]
    if row.get("built"):
        return 200, {"success": True, "job_id": job_id, "variant": index, "reused": True,
                     "row": row, "note": "this variant is already built; picking it again opens it"}
    key = (job_id, index)
    with _LOCK:
        if _BUILDS.get(key) == "building":
            return 202, {"success": True, "job_id": job_id, "variant": index, "status": "building",
                         "note": "this variant is already being built"}
        _BUILDS[key] = "building"
        # X40: the row the Studio polls says it is building from the first second.
        if (isinstance(result.get("variants"), list) and 0 < index <= len(result["variants"])
                and isinstance(result["variants"][index - 1], dict)):
            result["variants"][index - 1] = {**result["variants"][index - 1], "status": "building", "round": 0}

    def work():
        feed = feed_for(job_id)
        try:
            fn = build_fn                     # a local name, so the outer parameter is never shadowed
            if fn is None and str(result.get("path") or "") == "design_gate":
                # Bagian 3: a gate job builds through the pipeline, never through the old `design_flow` path.
                fn = pipeline_build_fn(job_id)
            if fn is not None:
                got = fn(row, result.get("basis") or {}, result.get("read") or {},
                         str((result.get("read") or {}).get("request") or ""), index)
            else:
                import design_flow
                got = design_flow.build_variant(
                    row, result.get("basis") or {}, result.get("read") or {},
                    str((result.get("read") or {}).get("request") or ""), feed=feed,
                    renders=(params or {}).get("views") or (params or {}).get("renders"))
            got = got if isinstance(got, dict) and got else {**row, "built": False,
                                                             "error": "the build returned nothing"}
        except Exception as e:                  # the preview stays; the reason goes next to it
            got = {**row, "built": False, "ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
        got["preview"] = row.get("preview")     # a failed build never loses its picture
        # Rule 11 (Bagian 3 of 3 Dec 2026): the build runs the work loop, so a variant is never shown as done
        # before it has been measured and checked. `building` -> `round n · retrying` -> `done` | not_finished |
        # not_checked; every round goes into the activity feed.
        got = _run_work_loop(job_id, index, got, str((result.get("read") or {}).get("request") or ""), feed, key,
                             read_out=result.get("read") or {})
        with _LOCK:
            result["variants"][index - 1] = got
            # Part 1 (5 Dec 2026): a recipe that does not match the brief never parks the job at `needs_input`.
            # Rules 4 and 11: IDRIS fixes the part itself, and the work loop already retried it with a different
            # recipe. When it still does not match, the job says `not_finished` (or `unverified`) with the
            # contract's own list - never `done`, and never a question the engineer has to answer.
            loop_status = str((got.get("work_loop") or {}).get("status") or "")
            if loop_status in ("not_finished", "unverified"):
                result["job_status"] = loop_status
                result["job_reason"] = str((got.get("work_loop") or {}).get("message")
                                           or "the brief is not matched yet")[:400]
                result["needs_input"] = False
            # the Studio reads `concepts`; a build must show up there too, or the card it just built still looks
            # like a preview (problem 2 of the review of 1 Dec 2026)
            concepts = result.get("concepts")
            if isinstance(concepts, list) and 0 < index <= len(concepts) and isinstance(concepts[index - 1], dict):
                keep = {k: concepts[index - 1].get(k) for k in ("name", "idea")}
                built_row = {k: got.get(k) for k in (
                    "ok", "rung", "cad", "features", "feature_count", "ai_code_step", "error", "read_by",
                    "built", "preview", "dfm", "measure", "strength", "checks", "visual_check",
                    "visual_note", "build", "spec", "status", "exportable", "work_loop",
                    "recipe_validated", "recipe_status", "contract", "preview_ready",
                    "geometry_built", "geometry_measured", "dfm_status", "fea_status",
                    "status_why", "status_not_checked",
                    # Part 1 of 10 Dec 2026: the worker's mesh and its size stay on the row the Studio opens.
                    "mesh", "bbox", "kernel")}
                concepts[index - 1] = {**concepts[index - 1], **keep, **built_row}
            result["built"] = len([v for v in result["variants"] if v.get("built")])
            box["result"] = result
            loop_status = (got.get("work_loop") or {}).get("status")
            _BUILDS[key] = str(loop_status or ("done" if got.get("built") else "failed"))
        return got

    if not wait:
        threading.Thread(target=work, daemon=True, name=f"idris-build-{index}").start()
        return 202, {"success": True, "job_id": job_id, "variant": index, "status": "building",
                     "preview": row.get("preview"), "poll": f"/design/job/{job_id}"}
    got = work()
    return 200, {"success": bool(got.get("built")), "job_id": job_id, "variant": index, "row": got,
                 "preview": row.get("preview"), "status": "built" if got.get("built") else "failed",
                 "error": got.get("error")}


def stop(job_id: str):
    """POST /design/job/<id>/stop: stop at the next safe point and keep every variant already made."""
    with _LOCK:
        box = _STORE.get(job_id)
    if not box:
        return 404, {"success": False, "error": f"unknown design job '{str(job_id)[:40]}'"}
    feed = feed_for(job_id)
    feed.stop()
    feed.add("variants", "note", "Stop requested",
             "the job stops at the next safe point; the variants already made are kept")
    with _LOCK:
        box["stopped"] = True
    return 200, {"success": True, "job_id": job_id, "stopped": True,
                 "note": "the job stops between steps; the variants already made are kept"}


def handle_stop(base: str, params: dict):
    """Route hook: /design/job/<id>/stop."""
    p = str(base or "").rstrip("/")
    if not (p.startswith("/design/job/") and p.endswith("/stop")):
        return None
    return stop(p[len("/design/job/"):-len("/stop")].strip("/"))


def set_variant_count(job_id: str, params: dict):
    """POST /design/job/<id>/variants: the count, while the Variants stage has not started.

    -> (status, payload). Once that stage started, the count a running job uses can no longer be rewritten
    honestly, so the answer is 409 and says the count applies to the next design instead.
    """
    with _LOCK:
        box = _STORE.get(job_id)
    if not box:
        return 404, {"success": False, "error": f"unknown design job '{str(job_id)[:40]}'"}
    raw = (params or {}).get("concept_count", (params or {}).get("count"))
    try:
        if isinstance(raw, bool):
            raise ValueError
        count = rules.variants_for(rules.RULE_PART, int(raw))
    except (TypeError, ValueError):
        return 400, {"success": False, "error": "send concept_count: 3, 5, 7 or 10",
                     "options": list(rules.PART_VARIANTS_ALLOWED)}
    feed = feed_for(job_id)
    if feed.stage in ("variants", "choose") or box.get("result"):
        return 409, {"success": False, "applied": False, "job_id": job_id, "concept_count": count,
                     "error": "the Variants stage already started; the count applies to the next design"}
    with _LOCK:
        box["variant_count"] = count
    feed.add("read", "note", f"Variants set to {count}",
             "the Variants stage has not started, so this job uses it")
    return 200, {"success": True, "applied": True, "job_id": job_id, "concept_count": count}


def handle_variants(base: str, params: dict):
    """Route hook: /design/job/<id>/variants."""
    p = str(base or "").rstrip("/")
    if not (p.startswith("/design/job/") and p.endswith("/variants")):
        return None
    return set_variant_count(p[len("/design/job/"):-len("/variants")].strip("/"), params)


def handle_build(base: str, params: dict):
    """Route hook: /design/job/<id>/build."""
    p = str(base or "").rstrip("/")
    if not (p.startswith("/design/job/") and p.endswith("/build")):
        return None
    job_id = p[len("/design/job/"):-len("/build")].strip("/")
    return build(job_id, params, wait=False)


def choose(job_id: str, params: dict, build_fn=None):
    """POST /design/job/<id>/choose: build the picked variant and select it (rule 10, "build dan pilih").

    -> (status, payload). A variant that is already built is only selected; one that is still a preview is built
    first. Nothing else is built: the other variants stay previews they can build later.
    """
    with _LOCK:
        box = _STORE.get(job_id)
    if not box:
        return 404, {"success": False, "error": f"unknown design job '{str(job_id)[:40]}'"}
    result = box.get("result") or {}
    concepts = [c for c in (result.get("concepts") or []) if isinstance(c, dict)]
    if not concepts:
        return 409, {"success": False, "error": "this job has no variants to choose from; it is a single design",
                     "job_id": job_id, "status": box.get("status")}
    index, bad = _variant_index(params, len(concepts))
    if bad:
        return bad
    status_, built = build(job_id, {"variant": index}, build_fn=build_fn, wait=True)
    if status_ == 404:
        return status_, built
    with _LOCK:
        concept = concepts[index - 1]
        chosen = {"variant": index, "name": str(concept.get("name") or ""), "chosen_at": time.time(),
                  "of": len(concepts)}
        box["chosen"] = chosen
    ok = bool(built.get("success"))
    return (200 if ok else 502), {"success": ok, "job_id": job_id, "variant": index,
                                  "of": len(concepts), "concept": concept, "chosen": chosen,
                                  "built": built.get("status"), "row": built.get("row"),
                                  "error": built.get("error"),
                                  "note": ("the chosen variant was built and is the design; the other variants "
                                           "stay previews you can build later")}


def handle_choice(base: str, params: dict):
    """Route hook: /design/job/<id>/choose (http_ext asks this before its own modules)."""
    p = str(base or "").rstrip("/")
    if not (p.startswith("/design/job/") and p.endswith("/choose")):
        return None
    job_id = p[len("/design/job/"):-len("/choose")].strip("/")
    return choose(job_id, params)


def _locked_contract(result: dict) -> dict | None:
    """The job's contract, wherever the job kept it: the top level, or the reading it came from."""
    for got in ((result or {}).get("contract"), ((result or {}).get("read") or {}).get("contract"),
                ((result or {}).get("pipeline") or {}).get("contract")):
        if isinstance(got, dict) and got.get("state") == "locked":
            return got
    return None


def recheck(job_id: str, params: dict, build_fn=None) -> tuple:
    """POST /design/job/<id>/recheck: the edited feature tree, built, measured and judged again (Bagian 4).

    The Studio sends the tree the engineer just edited, as the worker builds it (`steps`). The worker builds and
    measures it, `contract_check` judges every locked item, and the rows go back (and into the job) so the panel can
    mark exactly the items the edit broke. Nothing here can edit the contract: a contract whose items no longer
    match its lock is refused with the reason.
    """
    import contract_check
    import read_contract

    with _LOCK:
        box = _STORE.get(job_id or "-")
    if not box:
        return 404, {"success": False, "error": f"unknown design job '{str(job_id)[:40]}'"}
    result = box.get("result") or {}
    contract = _locked_contract(result)
    if contract is None:
        return 409, {"success": False, "error": "this job has no locked contract, so an edit cannot be judged",
                     "job_id": job_id}
    if not read_contract.verify_locked(contract):
        return 409, {"success": False, "error": "the job's contract no longer matches its lock; it is not "
                                                  "re-judged against an edited contract", "job_id": job_id}
    steps = params.get("steps")
    if not isinstance(steps, list) or not steps:
        return 400, {"success": False, "error": "send `steps`: the edited feature tree in the worker's own "
                                                  "vocabulary", "job_id": job_id}
    step_limit = 400
    if len(steps) > step_limit:
        return 400, {"success": False, "error": f"{len(steps)} steps; the worker builds up to {step_limit}"}
    if build_fn is None:
        import design_pipeline
        build_fn = design_pipeline.default_build
    recipe = {"steps": steps, "material": params.get("material"), "process": params.get("process")}
    try:
        got = build_fn(steps, {}, ["iso"])
    except TypeError:
        got = build_fn(steps, {}, ["iso"])
    if not isinstance(got, dict) or got.get("state") in ("failed", "unavailable"):
        error = str((got or {}).get("error") or (got or {}).get("reason") or "the worker did not answer")[:300]
        with _LOCK:
            result["recheck"] = {"state": "build_failed", "error": error, "at": time.time()}
            box["result"] = result
        return 502, {"success": False, "error": f"the edited tree was not measured: {error}", "job_id": job_id,
                     "state": "build_failed"}
    check = contract_check.check(contract, contract_check.from_worker(got), recipe)
    rows = [{"id": r.get("id"), "kind": r.get("kind"), "quote": r.get("quote"), "state": r.get("state"),
             "observed": r.get("observed"), "reason": r.get("reason"), "check": r.get("check")}
            for r in check.get("items") or []]
    broken = [r["id"] for r in rows if r["state"] != "pass"]
    with _LOCK:
        contract["check"] = {"items": check.get("items") or [], "done": check.get("done"),
                            "verdict": check.get("verdict"), "counts": check.get("counts"),
                            "at": time.time(), "source": "recheck of the edited feature tree"}
        result["contract"] = contract
        result["recheck"] = {"state": "done" if check.get("done") else "not_done", "broken": broken,
                            "at": time.time(), "steps": len(steps)}
        box["result"] = result
        box.setdefault("events", []).append({
            "t": round(time.time() - float(box.get("created") or time.time()), 2), "step": "check",
            "stage": "variants", "status": "pass" if check.get("done") else "fail", "round": 0,
            "message": ("the edited tree passed every contract item" if check.get("done") else
                        "the edited tree broke: " + ", ".join(str(x) for x in broken)),
        })
    return 200, {"success": bool(check.get("done")), "ok": bool(check.get("done")), "job_id": job_id,
                 "contract": contract, "check": {"items": rows, "done": check.get("done"),
                                                   "verdict": check.get("verdict"), "broken": broken,
                                                   "counts": check.get("counts")},
                 "measured": {"bounds": got.get("bounds"), "volume": got.get("volume")},
                 "note": "built and measured by the worker, judged by the locked contract; the contract itself "
                         "was not edited"}


def handle_recheck(base: str, params: dict):
    """Route hook: /design/job/<id>/recheck."""
    p = str(base or "").rstrip("/")
    if not (p.startswith("/design/job/") and p.endswith("/recheck")):
        return None
    job_id = p[len("/design/job/"):-len("/recheck")].strip("/")
    return recheck(job_id, params)


def _image_review(request: str, cad: dict, images: list, rnd: int, provider=None):
    """The browser's renders -> the AI reviewer, when the job was not given one (item 8)."""
    def look(cad_now: dict) -> dict:
        import cad_codegen
        r = cad_codegen.review(request, cad_now or cad, images, None, rnd, provider, None) or {}
        verdict = r.get("verdict") or ("ok" if r.get("ok") else "revise")
        note = str(r.get("answer") or r.get("error") or "").strip()
        return {"verdict": verdict, "notes": [note] if note else []}
    return look


# ------------------------------------------------------------------ the log (G3)
def _append(job_id, event: dict, on_event=None) -> None:
    if job_id:
        with _LOCK:
            box = _STORE.setdefault(job_id, {"events": [], "result": None, "created": time.time()})
            box["events"].append(event)
    if on_event:
        on_event(event)


# ------------------------------------------------------------------ build order (G4)
_STEP_LINE = re.compile(r"^\s*//\s*step\s*:\s*(.+?)\s*$", re.M)


def split_steps(code: str) -> list:
    """`// step: name` markers -> [{name, code_until_here}], the order the workspace replays.

    Text before the first marker becomes its own step, so a part with no markers still has one step and never
    looks empty. The code is cumulative: each entry builds everything up to that point.
    """
    code = str(code or "")
    if not code.strip():
        return []
    marks = [(m.start(), m.group(1)[:40]) for m in _STEP_LINE.finditer(code)]
    if not marks:
        return [{"name": "part", "code_until_here": code}]
    steps = []
    if code[:marks[0][0]].strip():
        steps.append({"name": "setup", "code_until_here": code[:marks[0][0]].strip("\n")})
    for i, (pos, name) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(code)
        steps.append({"name": name, "code_until_here": code[:end].rstrip("\n")})
    return steps


# ------------------------------------------------------------------ step 3: measure
def measure_check(cad: dict, measurements: dict | None = None) -> dict:
    """Engineer sizes must be in the model; the built solid is measured by the kernel.

    Without a kernel measurement the answer says so (`not_checked`) instead of claiming the size matches.
    """
    expect = [e for e in (cad.get("expect") or []) if isinstance(e, dict)]
    user = [p for p in (cad.get("params") or []) if isinstance(p, dict) and p.get("source") == "user"]
    checks = [{"id": "engineer_sizes", "check": "engineer sizes in the model", "status": "pass",
               "value": len(user), "unit": "size(s)", "source": "the request",
               "message": f"{len(user)} size(s) from the engineer are in the model and are never rewritten"}]
    if not isinstance(measurements, dict) or not measurements:
        if expect:
            checks.append({"id": "kernel_size", "check": "measured size", "status": "not_checked",
                           "message": "no kernel measurement was sent, so the built solid was not measured here"})
        return {"checks": checks, "ok": True, "failed": []}
    bad = []
    for e in expect:
        axis, want = e.get("axis"), e.get("value")
        got = measurements.get(axis)
        if axis not in ("x", "y", "z") or want is None or got is None:
            continue
        tol = float(e.get("tol") or 0.5)
        try:
            if abs(float(got) - float(want)) > tol:
                bad.append({"label": str(e.get("label") or axis), "want": float(want),
                            "got": round(float(got), 3), "tol": tol})
        except (TypeError, ValueError):
            continue
    checks.append({"id": "kernel_size", "check": "measured size", "status": "fail" if bad else "pass",
                   "value": len(expect), "unit": "size(s)", "source": "the CAD kernel in the browser",
                   "message": ("measured " + ", ".join(f"{b['label']} {b['got']:g} mm vs {b['want']:g} mm"
                                                       for b in bad) if bad else
                               f"{len(expect)} engineer size(s) match the built solid")})
    return {"checks": checks, "ok": not bad, "failed": bad}


# ------------------------------------------------------------------ step 7: the label (G3)
# Review item C: every number in the checks table carries rule 3's label. The map is per check, because the
# source text alone cannot say it: "the CAD kernel in the browser" is computed, "the request" is given, and a
# visual verdict is not a number at all.
CHECK_LABELS = {
    "engineer_sizes": (rules.GIVEN, "the size came from the engineer's request"),
    "kernel_size": (rules.COMPUTED, "the built solid was measured by the CAD kernel in the browser"),
    "min_wall": (rules.COMPUTED, "the wall was compared with the DFM table's limit"),
    "weld_fillet": (rules.COMPUTED, "the fillet leg was compared with AWS D1.1 Table 7.7"),
    "drill_series": (rules.COMPUTED, "the hole diameter was compared with the DIN 338 / ISO 235 series"),
    "inside_corner_radius": (rules.COMPUTED, "the corner radius was compared with the cutter guideline"),
    "hole_spacing": (rules.COMPUTED, "the spacing was compared with the DFM table"),
    "fea": (rules.COMPUTED, "the safety factor came from the FEA solver, with its own source"),
    "review": (None, "a visual verdict is not a number, so it carries no number label"),
}


def label_checks(checks: list) -> tuple:
    """-> (checks with `label`, the rows that could not be labelled). Never guesses a label.

    A check with no number gets no label and is not a problem. A check WITH a number must be labelable: the
    per-check map decides first, then the engine's own source string. Anything else is listed as unlabelled, so
    a table can show the gap instead of printing an unlabelled number as if it were proven.
    """
    out, unlabelled = [], []
    for c in checks or []:
        row = dict(c)
        has_value = row.get("value") is not None
        label, why = CHECK_LABELS.get(str(row.get("id") or ""), (None, None))
        if has_value and label is None:
            try:
                label = rules.label_for(str(row.get("source") or ""))["label"]
                why = "the check's own source string decides it"
            except rules.UnlabelledNumber as e:
                why = str(e)
        if has_value and label:
            row["label"] = label
            row["label_why"] = why
        elif has_value:
            unlabelled.append({"id": row.get("id"), "check": row.get("check"), "reason": why or "no label"})
        out.append(row)
    return out, unlabelled


def trust_label(checks: list, load_given: bool, fea_ran: bool) -> str:
    """Validated / Geometry only / Not validated — decided from the checks that actually ran."""
    if any(c.get("status") == "fail" for c in checks):
        return "Not validated"
    if load_given:
        return "Validated" if fea_ran else "Not validated"
    return "Geometry only"


def not_checked_text(checks: list) -> list:
    """Everything IDRIS did not check, in one place, so a report can print it without guessing."""
    return [f"{c['check']}: {c.get('message') or 'not checked'}"
            for c in checks if c.get("status") == "not_checked"]


# ------------------------------------------------------------------ one design, in rounds
def run(request: str, context: dict | None = None, provider: str | None = None, review=None, fea=None,
        fea_trial=None, cad_fn=None, measurements: dict | None = None, on_event=None, job_id=None,
        feedback=None, concept_count: int | None = None, searcher=None, variant_count: int | None = None,
        runner=None, decision: dict | None = None) -> dict:
    """One part design. Rule A's six stages run in `design_flow`; a single writer (a test double) runs here.

    Review of #49: a part gets five variants by default, so a job with a real AI writer is rule A's pipeline
    (read -> research -> calculate -> concept -> variants -> show_and_choose). `cad_fn` is the one-part writer a
    test injects; that path runs the validation circle below, and its stages are reported as they really ran
    (research / calculate / concept stay `not_run`).

    `fea(cad)` -> {"sf": number, "numbers": {...}} and `fea_trial(cad, target)` -> {"param","from","to","sf"}
    are injected because FEA needs a mesh (the browser builds it); without them the step is honestly
    `not_checked`. `review(cad)` -> {"verdict": "ok"|"revise", "notes": [...]} likewise needs renders.
    """
    if cad_fn is None:
        # The one door (7 Dec 2026): a job is `design_gate`, which reads the whole brief with Claude, writes the
        # recipe, builds it on the worker and judges every contract item. `design_flow`, the ladder and the rules
        # reader are no longer on this path; they stay in the repo for their own unit tests and are deleted after
        # 23 December. `runner` is still injectable so a test can drive the job's own work.
        import design_gate
        feed = feed_for(job_id)
        previews = int(concept_count or variant_count or rules.variants_for(rules.RULE_PART))
        common = dict(variant_count=previews, job_id=job_id, on_event=on_event, searcher=searcher,
                      measurements=measurements)
        if runner is None:
            got = design_gate.run_job(request, provider=provider, previews=previews, feed=feed,
                                      on_event=on_event, decision=decision)
        else:
            got = runner(request, context, provider, **common)
        with _LOCK:
            box = _STORE.setdefault(job_id or "-", {"events": [], "result": None, "created": time.time()})
            box["events"] = list(got.get("events") or [])
            box["result"] = got
            box["feed"] = feed
            if job_id:
                _DURATIONS.append(got.get("elapsed_s") or 0.0)
        return got
    rounds = max(1, int(setting("IDRIS_DESIGN_ROUNDS")))
    budget = setting("IDRIS_PART_BUDGET_S")
    start = time.time()
    ctx = dict(context or {})
    msg_for_ai = str(request) + _STEP_ASK
    events, checks, cad = [], [], None
    label, answer, proposal = "Not validated", "", None
    rnd, prev_user = 0, None
    rounds_data: list = []                 # UI v66 A: one summary per round, no code (except the last result)
    prev_params: dict = {}                 # parameter values of the previous round, to name what a repair changed
    last_why = None                        # the failed-check/FEA reason the next round is answering

    def event(step: str, **kw) -> None:
        e = {"t": round(time.time() - start, 2), "step": step, "round": rnd, "stage": stage_of(step)}
        e.update(kw)
        events.append(e)
        _append(job_id, e, on_event)

    # The plan event is the read stage: what the job read from the request. It is terminal, because the reading
    # itself is finished; the research and calculate stages are not run on this path and stay `not_run`.
    event("plan", status="pass", message=f"request read: {str(request)[:160]}",
          numbers={"rounds_max": rounds, "budget_s": budget, "call_s": setting("IDRIS_CAD_CALL_S")},
          source="IDRIS design job")

    for rnd in range(1, rounds + 1):
        if budget > 0 and time.time() - start > budget:
            # only an operator's explicit budget can stop a design (rule 8); the default is no limit
            event("code", status="fail", message=f"the {budget:g} s budget was used up before round {rnd}")
            break
        got = cad_fn(msg_for_ai, ctx, provider)
        cad = got.get("cad") if isinstance(got, dict) else None
        if not cad or not got.get("ok"):
            message = str((got or {}).get("answer") or "the AI could not write code that builds")[:300]
            event("code", status="fail", message=message, round=rnd)
            answer = message
            break
        user_now = {p.get("k"): p.get("value") for p in (cad.get("params") or [])
                    if isinstance(p, dict) and p.get("source") == "user"}
        changed = []
        if prev_user:
            for k, was in prev_user.items():
                now = user_now.get(k)
                try:
                    if now is not None and abs(float(now) - float(was)) > 1e-9:
                        changed.append(f"{k} {float(was):g} -> {float(now):g} mm")
                except (TypeError, ValueError):
                    continue
        prev_user = user_now
        if changed:
            # Bagian G2: a repair may never change a size the engineer gave; stop and ask instead
            why = "a repair tried to change an engineer size: " + ", ".join(changed)
            checks.append({"id": "engineer_sizes", "check": "engineer sizes kept", "status": "fail",
                           "message": why, "source": "the request"})
            event("repair", status="fail", message=why, numbers={"changed": len(changed)},
                  source="IDRIS design job")
            label = "Not validated"
            answer = (why + ". IDRIS will not change it on its own: say the new size, or let IDRIS change "
                              "something that is not yours.")
            break
        cad["steps"] = split_steps(cad.get("code"))
        this_params = {p.get("k"): p.get("value") for p in (cad.get("params") or []) if isinstance(p, dict)}
        changed_params = []
        for k, now in this_params.items():
            was = prev_params.get(k)
            try:
                if was is not None and abs(float(now) - float(was)) > 1e-9:
                    changed_params.append({"param": k, "from": was, "to": now, "why": last_why or ""})
            except (TypeError, ValueError):
                continue
        prev_params = this_params
        event("code", status="pass", message=f"{len(cad['steps'])} step(s), {len(cad.get('params') or [])} parameter(s)",
              numbers={"steps": len(cad["steps"]), "lines": len(str(cad.get("code") or "").splitlines()),
                       "max_lines": int(setting("IDRIS_CAD_MAX_LINES"))},
              source=str(cad.get("read_by") or "AI"))

        # 2) build: the kernel is the browser's, so this is only known when a measurement came with the request.
        # Review item 8: on the browser path the job asks for that measurement and waits for it, and a wait
        # nobody answers stops the job with a plain reason instead of leaving the round not checked forever.
        images = part_check = None
        if feedback is not None and measurements is None:
            got = feedback(rnd, "browser_build", cad)
            if got.get("timeout"):
                answer = (f"waiting for the browser timed out after {got.get('waited_s')} s in round {rnd}: the "
                          "build, the renders and the strength numbers were never sent, so no check could run. "
                          "Nothing is reported as a pass.")
                event("build", status="not_checked", message=answer, source="the CAD kernel in the browser")
                break
            if not got.get("skipped"):
                measurements = got.get("measurements") or measurements
                images = got.get("review_images")
                part_check = got.get("part_check")
            event("build", status="pass" if measurements else "not_checked",
                  message=(f"the browser sent the kernel measurements for round {rnd}" if measurements else
                           "the browser answered without measurements, so the build is not confirmed here"),
                  source="the CAD kernel in the browser")
        else:
            event("build", status="pass" if measurements else "not_checked",
                  message=("kernel measurements were sent with the request" if measurements else
                           "the CAD kernel runs in the browser; no measurement was sent, so the build is not "
                           "confirmed here"), source="the CAD kernel in the browser")
        if images and review is None:
            review = _image_review(request, cad, images, rnd, provider)

        # 3) measure against what the engineer asked for
        measured = measure_check(cad, measurements)
        checks = list(measured["checks"])
        event("measure", status="fail" if measured["failed"] else
              ("pass" if measurements else "not_checked"),
              message="; ".join(c["message"] for c in measured["checks"])[:300],
              numbers={"failed": len(measured["failed"])}, source="the CAD kernel in the browser")

        # 4) DFM, from the table with a source per rule
        dfm = dfm_rules.check(cad)
        checks.extend(dfm["checks"])
        event("dfm", status="fail" if dfm["failed"] else
              ("warn" if dfm.get("warned") else
               ("pass" if any(c["status"] == "pass" for c in dfm["checks"]) else "not_checked")),
              message=dfm_rules.summary(dfm)[:300],
              numbers={"rules": len(dfm["checks"]), "failed": len(dfm["failed"])},
              source="physics/dfm_rules.py (table with a source per rule)")

        # 5) visual review: renders come from the browser
        if review is not None:
            try:
                rv = review(cad) or {}
            except Exception as e:                       # a review that cannot run is not a pass
                rv = {"verdict": "not_checked", "notes": [f"review could not run: {type(e).__name__}"]}
            status = {"ok": "pass", "revise": "fail"}.get(str(rv.get("verdict")), "not_checked")
            checks.append({"id": "review", "check": "visual review", "status": status,
                           "message": "; ".join(str(n) for n in (rv.get("notes") or []))[:300] or
                                      f"verdict: {rv.get('verdict')}", "source": "/cad/review"})
            event("review", status=status, message=f"verdict: {rv.get('verdict')}",
                  source="/cad/review")
        else:
            checks.append({"id": "review", "check": "visual review", "status": "not_checked",
                           "message": "the review reads renders of the built part, which the browser has",
                           "source": "/cad/review"})
            event("review", status="not_checked", message="no renders were supplied", source="/cad/review")

        # 6a) review item 8: Part Stress in the browser produces the safety factor; ask for it once, and stop
        # honestly when it never comes (the load and the support were given, so this is not a pass either way).
        req0 = cad.get("requirements") if isinstance(cad.get("requirements"), dict) else None
        if (feedback is not None and req0 and req0.get("loads") and fea is None
                and not (isinstance(part_check, dict) and part_check.get("sf") is not None)):
            got = feedback(rnd, "fea", cad)
            if got.get("timeout"):
                answer = (f"waiting for the browser to run the strength check timed out after "
                          f"{got.get('waited_s')} s in round {rnd}; the check did not run, so it is not a pass.")
                event("fea", status="not_checked", message=answer, source="/part-check")
                break
            part_check = got.get("part_check") or part_check
        if isinstance(part_check, dict) and part_check.get("sf") is not None and fea is None:
            fea = lambda cad_now: part_check          # Part Stress in the browser: its number, its source

        # 6) strength, only when the engineer gave a load
        req = cad.get("requirements") if isinstance(cad.get("requirements"), dict) else None
        load_given = bool(req and req.get("loads"))
        fea_ran, fea_out = False, None
        if not load_given:
            checks.append({"id": "fea", "check": "strength (FEA)", "status": "not_checked",
                           "message": "no load was given, so no strength check was run",
                           "source": "/part-check"})
            event("fea", status="not_checked", message="no load in the request; no strength check",
                  source="/part-check")
        elif fea is None:
            checks.append({"id": "fea", "check": "strength (FEA)", "status": "not_checked",
                           "message": "FEA needs the mesh the browser builds; none was supplied",
                           "source": "/part-check"})
            event("fea", status="not_checked", message="no mesh was supplied, so FEA did not run",
                  source="/part-check")
        else:
            try:
                fea_out = fea(cad) or {}
                fea_ran = fea_out.get("sf") is not None
            except Exception as e:                       # a failed analysis never becomes a pass
                fea_out = {"error": f"{type(e).__name__}: {e}"}
                fea_ran = False
            target = req.get("design_factor")
            sf = fea_out.get("sf")
            screening = _screening_text(fea_out)
            ok = bool(fea_ran and screening is None and (target is None or float(sf) >= float(target)))
            checks.append({"id": "fea", "check": "strength (FEA)",
                           "status": "not_checked" if fea_ran and screening else ("pass" if ok else "fail"),
                           "value": sf, "limit": target, "unit": "safety factor",
                           "message": (("screening, not a decision: " + screening) if fea_ran and screening else
                                       f"SF {sf:g}" + (f" >= target {float(target):g}" if target is not None else ""))
                           if fea_ran else str(fea_out.get("error") or "FEA produced no safety factor")[:200],
                           "source": str(fea_out.get("source") or "/part-check (fea_part_3d)")})
            event("fea", status="not_checked" if fea_ran and screening else ("pass" if ok else "fail"),
                  message=((f"screening (SF {sf:g}, not a decision)") if fea_ran and screening else
                           (f"SF {sf:g}" if fea_ran else str(fea_out.get("error"))[:200])),
                  numbers={"sf": sf, "target": target}, source=str(fea_out.get("source") or "/part-check"))

            if fea_ran and not screening and not ok and fea_trial is not None:
                # a concrete proposal, only with the numbers of an FEA that really ran
                try:
                    trial = fea_trial(cad, target) or {}
                except Exception as e:
                    trial = {"error": f"{type(e).__name__}: {e}"}
                if trial.get("sf") is not None:
                    proposal = (f"SF {float(sf):g} < {float(target):g}; {trial.get('param') or 'the wall'} "
                                f"{trial.get('from')} -> {trial.get('to')} gives SF {float(trial['sf']):g} "
                                f"according to FEA round {rnd}. Change it?")
                    event("repair", status="waiting", message=proposal,
                          numbers={"sf": float(sf), "trial_sf": float(trial["sf"]),
                                   "from": trial.get("from"), "to": trial.get("to")},
                          source="FEA, trial run")

        checks, unlabelled_checks = label_checks(checks)
        label = trust_label(checks, load_given, fea_ran)
        # UI v66 A: what this round was, in one entry the Studio can show without the code of every round
        rounds_data.append({"round": rnd, "cad_hash": cad_hash(cad), "label": label,
                            "checks": [{k: c.get(k) for k in ("id", "check", "status", "value", "limit", "unit",
                                                              "message", "label")} for c in checks],
                            "unlabelled_checks": unlabelled_checks, "changed": changed_params})
        with _LOCK:
            store = _STORE.setdefault(job_id or "-", {"events": [], "result": None, "created": time.time()})
            store["rounds_data"] = list(rounds_data)
        if not any(c["status"] == "fail" for c in checks) or proposal:
            break

        # a failed check that a code change can fix: repair, but never touch a size the engineer gave
        if rnd == rounds:
            break
        why = "; ".join(f"{c['check']}: {c.get('message')}" for c in checks if c["status"] == "fail")[:600]
        before = {p.get("k"): p.get("value") for p in (cad.get("params") or [])
                  if isinstance(p, dict) and p.get("source") == "user"}
        ctx = dict(ctx or {})
        # cad_codegen's own counter stays at two repairs; the job's rounds (IDRIS_DESIGN_ROUNDS) decide how many
        # rounds a design gets, so the attempt handed to it never pushes it over its own guard.
        ctx["cad_error"] = {"error": why, "code": cad.get("code"), "params": cad.get("params"),
                            "attempt": min(rnd, 2)}
        event("repair", status="running", message=f"round {rnd} failed: {why[:200]}",
              numbers={"rounds_left": rounds - rnd, "engineer_sizes": len(before)},
              source="IDRIS design job")
        last_why = why[:300]

    checks, unlabelled_checks = label_checks(checks)
    result = {"ok": bool(cad) and label != "Not validated", "fidelity": "full", "cad": cad,
              "checks": checks, "unlabelled_checks": unlabelled_checks,
              "label": label, "rounds": rnd, "rounds_data": rounds_data, "events": events,
              "elapsed_s": round(time.time() - start, 1), "proposal": proposal,
              "not_checked": not_checked_text(checks), "budget_s": budget,
              "stop_reason": str(answer).strip() or None,
              "rule": rules.RULE_PART, "stage_count": rules.stage_count(rules.RULE_PART),
              "variants_per_part": rules.variants_for(rules.RULE_PART)}
    rows = stage_plan(rules.RULE_PART, events)
    result["stages"] = rows
    result["stage"] = stage_now(rows, events)
    result["variant_count"] = 1          # this path writes one part; rule A's five variants are design_flow
    result.setdefault("questions", [])
    # Review item 7b: when a round stopped early (the AI budget, a rejected design), the reason comes first in
    # the answer; the table below it stays the same.
    result["answer"] = ((str(answer).strip() + "\n") if answer else "") + answer_text(result)
    with _LOCK:
        box = _STORE.setdefault(job_id or "-", {"events": [], "result": None, "created": time.time()})
        box["result"] = result
        if job_id:
            _DURATIONS.append(result["elapsed_s"])
    return result


def _screening_text(fea_out: dict):
    """Why this strength answer is screening only, or None when it can carry a pass or a fail (P0-A, 12 Dec 2026).

    A browser `/part-check` used to hand its voxel safety factor straight to the job as pass/fail, although the
    voxel model is too stiff for a thin plate and its peak stress is mesh dependent. Two facts make an answer
    screening: it says so itself (`screening = true`), or it carries no convergence study at all - an answer with
    no second mesh was never shown to be converged, so it cannot decide a design.
    """
    if not isinstance(fea_out, dict):
        return None
    if fea_out.get("screening") is True:
        return str(fea_out.get("screening_reason") or "the solver marked this result as screening")
    if fea_out.get("screening_reason"):
        return str(fea_out.get("screening_reason"))
    conv = fea_out.get("mesh_convergence", fea_out.get("convergence"))
    if not conv:
        return ("this strength answer carries no mesh-convergence study, so it is a screening number, not a "
                "decision")
    return None


def answer_text(result: dict) -> str:
    """The answer an engineer reads: the validation table, the label, and what was not checked."""
    cad = (result or {}).get("cad") or {}
    lines = []
    title = cad.get("title") or "Part"
    if result.get("proposal"):
        lines.append(result["proposal"])
    lines.append(f"{title}: {result.get('label')} ({result.get('rounds')} round(s), "
                 f"{result.get('elapsed_s')} s).")
    rows = []
    for c in result.get("checks") or []:
        val = "" if c.get("value") is None else f" {c['value']:g}" if isinstance(c["value"], (int, float)) else f" {c['value']}"
        lim = "" if c.get("limit") is None else f" (limit {c['limit']})"
        lab = f" [{c['label']}]" if c.get("label") else ""
        rows.append(f"- {c['check']}: {c['status']}{val}{lim}{lab} — {c.get('message') or ''}".strip())
    if rows:
        lines.append("Checks:")
        lines.extend(rows[:12])
    missing = result.get("not_checked") or []
    if missing:
        lines.append("Not checked by IDRIS: " + "; ".join(missing[:6]))
    if (cad.get("steps") or []) and result.get("label") != "Validated":
        lines.append("Build order: " + ", ".join(s["name"] for s in cad["steps"][:8]) + ".")
    return "\n".join(lines)


# ------------------------------------------------------------------ job plumbing
def submit(request: str, interactive: bool | None = None, **kw) -> str | None:
    """Start a design on the shared worker. -> job_id, or None when the queue is full.

    `interactive` (review item 8): ask the browser for each round's build, renders and strength numbers and
    wait for them. None means "ask when this job writes its own code", so a job with an injected writer (a
    test double) never waits; IDRIS_JOB_FEEDBACK_WAIT_S=0 turns the wait off for everyone.
    """
    gate = threading.Event()
    holder: dict = {}

    def runner(_progress):
        gate.wait(30)                      # the id is handed over right after submit()
        job_id = holder.get("id")
        wants_browser = (kw.get("cad_fn") is None) if interactive is None else bool(interactive)
        return run(request, job_id=job_id, feedback=browser_feedback(job_id) if wants_browser else None,
                   **kw), None

    job_id = jobs.submit("/design/job", runner)
    if job_id is None:
        gate.set()
        return None
    holder["id"] = job_id
    with _LOCK:
        _STORE[job_id] = {"events": [], "result": None, "created": time.time(), "request": str(request)[:300]}
    feed_for(job_id)                       # a poll in the first second already finds the feed
    gate.set()
    return job_id


def feed_for(job_id: str | None) -> design_feed.Feed:
    """The activity feed of one job, created with the job so a poll from the first second already works."""
    if not job_id:
        return design_feed.Feed()
    with _LOCK:
        box = _STORE.setdefault(job_id, {"events": [], "result": None, "created": time.time()})
        feed = box.get("feed")
        if not isinstance(feed, design_feed.Feed):
            feed = design_feed.Feed(start=box.get("created"))
            box["feed"] = feed
        return feed


def events_after(job_id: str, after: int = 0) -> tuple:
    """GET /design/job/<id>/events?after=<n>: only the rows the Studio has not seen yet.

    Polling this is what keeps a tablet working: no SSE, no long connection, and `after` makes the answer small.
    """
    with _LOCK:
        box = _STORE.get(job_id)
    if not box:
        return 404, {"success": False, "error": f"unknown design job '{str(job_id)[:40]}'"}
    feed = feed_for(job_id)
    try:
        after_n = max(0, int(after or 0))
    except (TypeError, ValueError):
        after_n = 0
    rows = feed.after(after_n)
    last = feed.last()
    # X30 of 10 Dec 2026: the event stream carries the SAME status `GET /design/job/<id>` answers, so the feed and
    # the panel can never disagree about what the job is. It used to read the queue's own word.
    now = status(job_id) or {}
    return 200, {"success": True, "job_id": job_id, "events": rows, "count": len(rows),
                 "next_after": feed.next_after(), "last": last,
                 "elapsed_s": feed.elapsed_s(), "status": now.get("status"),
                 "one_status": ((now.get("result") or {}).get("one_status") if isinstance(now.get("result"), dict)
                                else None)}


def status(job_id: str) -> dict | None:
    """What the workspace polls: status, stage, the log so far, and the result once it is done."""
    job = jobs.status(job_id)
    with _LOCK:
        box = dict(_STORE.get(job_id) or {})
    if job is None and not box:
        return None
    stored = box.get("result") if isinstance(box.get("result"), dict) else None
    status_ = ((job or {}).get("status")
               or (stored or {}).get("job_status")
               or ("done" if box.get("result") else "queued"))
    # Part 1 of 5 Dec 2026: a build that ended in a brief/recipe mismatch changes what the job is waiting for. The
    # worker thread said `done` before that build, so the stored state wins while it is open.
    if (stored or {}).get("job_status") in ("needs_input", "failed", "not_finished", "unverified", "not_checked",
                                           "ai_timeout", "ai_budget_reached", "ai_unavailable", "stopped") \
            and status_ in ("done", "queued", "running"):
        status_ = stored["job_status"]
    events = box.get("events") or []
    body = {"job_id": job_id, "status": status_, "stage": (job or {}).get("stage"),
            "progress": (job or {}).get("progress"), "events": events,
            "elapsed_s": round(time.time() - box["created"], 1) if box.get("created") else None}
    # G6 of 11 Dec 2026: one source for the time. Before this the route answered the wall clock since the job was
    # queued (335 s) while the answer and the Studio showed the design's own elapsed_s (86 s). Once the job ends,
    # `elapsed_s` is the number the result carries; the wall clock stays beside it as `elapsed_wall_s`.
    if (stored or {}).get("elapsed_s") is not None and status_ not in ("queued", "running"):
        body["elapsed_wall_s"] = body.get("elapsed_s")
        body["elapsed_s"] = (stored or {}).get("elapsed_s")
    # Rule A's stage plan, from the events that really ran (never from the steps a part design does not take).
    rows = stage_plan(rules.RULE_PART, events)
    body["rule"] = rules.RULE_PART
    body["stages"] = rows
    body["stage"] = stage_now(rows, events) or body.get("stage")
    body["stage_count"] = rules.stage_count(rules.RULE_PART)
    body["variants_per_part"] = rules.variants_for(rules.RULE_PART)
    if box.get("chosen"):
        body["chosen"] = box["chosen"]
    if status_ in ("done", "needs_input", "not_finished", "not_checked", "ai_timeout", "stopped", "unverified"):
        # the box wins: a variant built after the job finished lives here, not in the queue's snapshot. A job the
        # gate left `not_finished` still has a contract, its variants and the items that did not pass, and the
        # Studio draws them from this result, so it is returned too.
        body["result"] = box.get("result") or (job or {}).get("result")
        # P7 of 14 Dec 2026: the material the solver resolved (grade, standard, density and their sources) travels
        # with each variant's cad, so the Studio reads one block instead of matching the brief's words against its
        # own nine-row catalogue ("baja (steel plate)" matched nothing there, and the mass printed as 0.0 g).
        try:
            import material_props
            body["result"] = material_props.attach(body["result"], (body.get("result") or {}).get("contract"))
        except Exception:
            pass                       # a missing block is shown as "not checked" by the Studio, never as 0 g
    if status_ in ("failed", "needs_input", "ai_timeout", "unverified", "not_finished", "not_checked"):
        # Bagian 4: a job that did not finish says why, and the Studio shows it yellow (needs_input) or red.
        # X34 of 10 Dec 2026: `unverified` needed this too, so the Studio can write "Tidak terverifikasi" with the
        # server's own reason instead of an empty banner.
        body["error"] = (job or {}).get("error") or (stored or {}).get("job_reason")
        body["job_reason"] = (stored or {}).get("job_reason") or (job or {}).get("error")
        body["finished"] = False
    if status_ == "needs_input":
        body["needs_input"] = True
        body["questions"] = [{"k": q.get("k"), "question": q.get("question")}
                             for q in ((stored or {}).get("questions") or []) if isinstance(q, dict)][:3]
    if box.get("request"):
        body["request"] = box["request"]
    rounds_data = box.get("rounds_data")
    if rounds_data:
        body["rounds_data"] = rounds_data
    if box.get("stopped"):
        body["stopped"] = True
    feed = box.get("feed")
    if isinstance(feed, design_feed.Feed):
        # rule 9: the same rows the /events route serves, so one poll still shows the whole picture
        body["activity"] = feed.after(0)[-200:]
        body["next_after"] = feed.next_after()
    wait = waiting_for(job_id)             # review item 8: what the Studio has to send right now
    if wait:
        body["waiting_for"] = wait["need"]
        body["waiting_round"] = wait["round"]
        body["waiting_s"] = round(time.time() - wait["since"], 1)
        # UI v66 A: the contract of the round being waited for -- the Studio cannot build what it was not sent
        body["waiting_cad"] = wait.get("cad")
        body["waiting_cad_hash"] = wait.get("cad_hash")
        body["how_to_continue"] = (f"POST /design/job/{job_id}/feedback with round {wait['round']}, "
                                   f"{'measurements' if wait['need'] == 'browser_build' else 'part_check'} "
                                   f"and cad_hash {wait.get('cad_hash')}")
    return body


def handle_submit(params):
    """Callable form of the /design/job handler (Bagian B1).

    Returns (status_code, payload). The logic lives here so /design/job and the
    /v1/designs alias share one implementation instead of copying it.
    """
    import main as _main  # lazy: main.py imports design_job at runtime
    msg = str(params.get("message") or params.get("request") or "")[:_main.llm.MAX_MSG]
    if not msg.strip():
        return 400, {"success": False, "error": "send a message: what should IDRIS design?"}
    ctx = params.get("context") if isinstance(params.get("context"), dict) else None
    ctx, _sf = _main._clean_shape_family(ctx)
    meas = params.get("measurements") if isinstance(params.get("measurements"), dict) else None
    concept_count, cc_error = _main._concept_count(params.get("concept_count"))
    if cc_error:
        return 400, {"success": False, "error": cc_error}
    try:
        unique_parts = max(1, int(params.get("parts") or concept_count or 1))
    except (TypeError, ValueError):
        unique_parts = 1
    est = estimate_s(unique_parts)
    # D.2 of 11 Dec 2026: the engineer answered a conflict. The choice travels with the job and is written
    # into the contract as a labelled change, so the brief's own number is kept in the row.
    dec = params.get("decision") if isinstance(params.get("decision"), dict) else None
    job_id = submit(msg, context=ctx, provider=params.get("provider"), measurements=meas,
                    **({"concept_count": concept_count} if concept_count else {}),
                    decision=dec)
    if job_id is None:
        return 503, {"success": False, "error": "The design queue is full. Please retry in a minute."}
    return 202, {"success": True, "status": "queued", "job_id": job_id, "estimate": est,
                 "plan": plan(unique_parts, concept_count),
                 "note": "IDRIS designs in the background and logs every step; poll "
                         "GET /design/job/<job_id> for the events, the checks and the label."}
