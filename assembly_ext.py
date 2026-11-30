"""Bagian E3/E4b: the assembly job — plan once, design the parts one at a time, show progress and the estimate.

POST /assembly/plan    {"request": "whole bicycle 170 cm, 700c"}      -> plan, estimate, questions (no job yet)
POST /assembly/design  {"request": ..., "plan": <confirmed plan>}     -> job_id, estimate
GET  /assembly/design/<job_id>                                        -> status, parts, eta_s, elapsed_s, assembly
POST /assembly/job/<job_id>/review  {"action": "approve"|"redesign"} -> the review gate: nothing is placed or
                                      assembled until every part is seen and approved (or skipped, which is recorded)

The gate is opt-in: POST /assembly/design runs the old flow (status done, assembly placed) unless it carries
"review_gate": true, which is what the Studio review panel will send. A gate that nobody can answer would leave
the Studio as it is today polling a job that never reaches done.

Parts are designed one at a time on purpose (one AI call per part, a small server): each part gets its own
needs and the interface sizes fixed in the skeleton, so two parts that meet never disagree. Each part goes
through the Bagian F ladder when cad_fallback is in this build, so a part that fails still becomes geometry
and the assembly still finishes.

Honest limit (E7): IDRIS does not analyse the assembly as a system. Geometry, interference and per-part
checks only; the reply carries "Not checked by IDRIS: ...".
"""
from __future__ import annotations

import json
import os
import threading
import time
import traceback
import uuid

import ai_budget
import assembly_plan
import design_rules as rules
import llm

JOB_TTL_S = 3600
REVIEW_TTL_S = 24 * 3600                # a review nobody answered is dropped; it would otherwise sit in memory
REVIEW_STATUS = "awaiting_review"      # every part is designed, nothing is assembled until a human says so
AWAIT_PART_CHOICE = "awaiting_part_choice"   # rule B: every part has its three variants, the engineer picks one
REVIEW_EXPIRED_ERROR = "review expired after 24 h, start the assembly again"
REVIEW_ACTIONS = ("approve", "redesign")
DEFAULT_MAX_JOBS = 1                    # review item 3: one assembly designs parts at a time by default
QUEUE_MAX = 2                           # a job that would be the third one waiting is refused (503), not queued
STORE_ENV = "IDRIS_ASSEMBLY_DIR"        # where a part is kept the moment it finishes (rule C)
_JOBS: dict = {}
_EXPIRED: dict = {}                     # job ids whose review ran out, so a GET can say why instead of "unknown"
_LOCK = threading.Lock()
_AVG = {"n": 0, "total": 0.0}          # running average design time of a part, in seconds
_RUNNING = {"n": 0}
_SLOTS = threading.Condition()          # one slot per job that is allowed to design parts right now


def max_jobs() -> int:
    """IDRIS_ASSEMBLY_MAX_JOBS: how many assembly jobs may design parts at the same time (default 1)."""
    try:
        return max(1, int(os.environ.get("IDRIS_ASSEMBLY_MAX_JOBS", DEFAULT_MAX_JOBS)))
    except (TypeError, ValueError):
        return DEFAULT_MAX_JOBS


def running_jobs() -> int:
    return _RUNNING["n"]


def queued_jobs() -> int:
    with _LOCK:
        return sum(1 for j in _JOBS.values() if j.get("status") == "queued")


def _is_expired(job: dict, now: float) -> bool:
    """A job that has waited at the gate longer than REVIEW_TTL_S is stale: nobody is going to answer it."""
    return (job.get("status") in (REVIEW_STATUS, AWAIT_PART_CHOICE) and job.get("review_since") is not None
            and now - job["review_since"] > REVIEW_TTL_S)


def _expire_reviews(now: float) -> None:
    """Drop stale gate jobs and remember why (review WAJIB 2). The caller holds _LOCK."""
    for old, j in list(_JOBS.items()):
        if _is_expired(j, now):
            _JOBS.pop(old, None)
            _EXPIRED[old] = now


def review_expired(job_id: str) -> bool:
    """True when this job was dropped because its review was never answered."""
    return job_id in _EXPIRED


def _acquire_slot() -> None:
    """Wait until fewer than max_jobs() assembly jobs are designing: each one spends AI money per part."""
    with _SLOTS:
        while _RUNNING["n"] >= max_jobs():
            _SLOTS.wait(timeout=1.0)
        _RUNNING["n"] += 1


def _release_slot() -> None:
    with _SLOTS:
        _RUNNING["n"] = max(0, _RUNNING["n"] - 1)
        _SLOTS.notify_all()

NOT_CHECKED = ("kinematics of the assembly, loads between parts, and the assembly as one system: IDRIS checks "
               "geometry, interference and each part on its own")
FRAME_CONTRACT = ("a part is placed at origin_mm and turned so its own +Z points along axis and its own +X along "
                  "x_axis; y_axis = axis x x_axis. x_axis_source says whether the plan chose x_axis or it was derived "
                  "(derived means the part could have been turned differently about axis)")


def average_s() -> float:
    return round(_AVG["total"] / _AVG["n"], 1) if _AVG["n"] else 60.0


# ------------------------------------------------------------------ the rule and its stages (29 Nov 2026)
# The assembly job is rule B (2-5 parts) or rule C (more than 5). Its stage table comes from the stages the job
# really reaches: the plan exists, the parts are designed, the review gate was shown. A stage the job does not run
# (simulation, dfm of the assembly) is `not_run`, which is the same thing the answer says in `not_checked`.
def rule_block(plan: dict) -> dict:
    """Rule B or C and its stage plan, from the number of parts the confirmed plan holds."""
    try:
        n = max(1, len((plan or {}).get("parts") or []))
    except TypeError:
        n = 1
    return rules.summary(rules.rule_for(n), n)


_RUN_STAGE = {rules.RULE_PART: "concept", rules.RULE_MINI: "part_design", rules.RULE_BIG: "part_design"}
_REVIEW_STAGE = {rules.RULE_PART: "show_and_choose", rules.RULE_MINI: "assembly_review",
                 rules.RULE_BIG: "subassembly_review"}
_DONE_STAGE = {rules.RULE_PART: "show_and_choose", rules.RULE_MINI: "outputs", rules.RULE_BIG: "outputs"}


def stage_of(job: dict) -> str | None:
    """Which stage of its rule the job is in, from its status. None for a job that has not started."""
    rule = rule_block(job.get("plan") or {})["rule"]
    status = job.get("status")
    if status in ("running", "queued", "paused", "redesigning"):
        return _RUN_STAGE.get(rule)
    if status == REVIEW_STATUS:
        return _REVIEW_STAGE.get(rule)
    if status == AWAIT_PART_CHOICE:
        return "part_design"                  # rule B waits here for the engineer's choice per part
    if status == "done":
        return _DONE_STAGE.get(rule)
    return None


def stage_table(job: dict) -> list:
    """Every stage of the job's rule, with the evidence the job has for it (done, running, waiting, not_run)."""
    plan = job.get("plan") or {}
    rule = rule_block(plan)["rule"]
    parts = job.get("parts") or []
    designed = [p for p in parts if p.get("status") in ("done", "failed", "standard")]
    evidence = {
        "brief": bool(job.get("request")),
        "references": bool(job.get("research")),   # one research run for the assembly, shared with every part
        "assembly_plan": bool(plan.get("parts")),
        "concept_layout": bool(plan.get("parts")),
        "part_design": bool(parts) and len(designed) == len(parts),
        "joining_manufacturing": bool(plan.get("interfaces")) and bool(designed),
        "assembly_review": job.get("review") is not None,
        "subassembly_review": bool(job.get("subassemblies")),
        "simulation": False,                       # the assembly is not analysed as a system (NOT_CHECKED)
        "dfm": False,
        "outputs": job.get("status") == "done",
    }
    now = stage_of(job)
    status = job.get("status")
    rows = []
    for name in rules.stages(rule):
        if evidence.get(name):
            state = "done"
        elif name == now:
            state = "waiting" if status in (REVIEW_STATUS, "paused", AWAIT_PART_CHOICE) else "running"
        else:
            state = "not_run"
        rows.append({"stage": name, "state": state})
    return rows


# ------------------------------------------------------------------ rule C: sub-assembly checks
# A big assembly is designed part by part, so the moment the parts of a sub-assembly are all done is the moment
# that sub-assembly can be checked - before the rest of the product is designed on top of a fit nobody looked at.
# A sub-assembly is a connected group of parts in the interface graph (two parts joined by an interface belong
# together). The fit is checked from the numbers the plan itself states; interference and clearance in space are
# reported as unavailable, because that needs the kernel in the browser.
FIT_TOL_MM = 0.5


def subassembly_groups(plan: dict) -> list:
    """The sub-assemblies of a plan: connected groups of two or more parts through their interfaces."""
    parts = [p for p in (plan or {}).get("parts") or [] if isinstance(p, dict) and p.get("id")]
    ids = [p["id"] for p in parts]
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for itf in plan.get("interfaces") or []:
        pair = [str(x) for x in (itf.get("between") or [])][:2]
        if len(pair) == 2 and pair[0] in parent and pair[1] in parent:
            ra, rb = find(pair[0]), find(pair[1])
            if ra != rb:
                parent[rb] = ra
    by_id = {p["id"]: p for p in parts}
    groups = {}
    for pid in ids:
        groups.setdefault(find(pid), []).append(pid)
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue                        # one part on its own is not a sub-assembly
        group_interfaces = [x for x in plan.get("interfaces") or []
                            if len([m for m in (x.get("between") or []) if m in members]) == 2]
        out.append({"id": "sa_" + "_".join(sorted(members))[:60],
                    "name": " + ".join(str(by_id[m].get("name") or m) for m in members)[:120],
                    "parts": members, "interfaces": group_interfaces})
    return out


def _check_one(group: dict, by_id: dict) -> dict:
    """One sub-assembly: are its parts done, do the shared sizes agree, and what still needs the kernel?"""
    waiting = [m for m in group["parts"] if (by_id.get(m) or {}).get("status") not in ("done", "standard")]
    if waiting:
        return {**{k: group[k] for k in ("id", "name", "parts")},
                **rules.analysis_state(rules.NEEDS_INPUT, endpoint="/assembly/job/<id>",
                                       missing=[f"part {m} is not designed yet" for m in waiting]),
                "checked_at": None,
                "note": "a sub-assembly is checked as soon as all of its parts are done"}
    numbers, uncompared, mismatches = [], [], []
    for itf in group["interfaces"]:
        pair = [str(x) for x in (itf.get("between") or [])][:2]
        for k, want in (itf.get("params") or {}).items():
            if not isinstance(want, (int, float)) or isinstance(want, bool):
                continue
            vals = [(m, ((by_id.get(m) or {}).get("dims") or {}).get(k)) for m in pair]
            if any(v is None for _, v in vals):
                # the plan states the size on the interface but not on both parts: it is reported, and the other
                # interfaces of this sub-assembly can still be compared
                uncompared.append(f"{k} is stated on the interface between {pair[0]} and {pair[1]} but not on both "
                                  f"parts, so that fit was not compared")
                continue
            src = str((itf.get("param_sources") or {}).get(k) or "the request")
            numbers.append({**rules.label_for(src, float(want), "mm"), "k": k,
                            "between": pair})
            for m, v in vals:
                try:
                    if abs(float(v) - float(want)) > FIT_TOL_MM:
                        mismatches.append({"part": m, "k": k, "part_value": float(v), "interface_value": float(want),
                                           "tol_mm": FIT_TOL_MM})
                except (TypeError, ValueError):
                    continue
    if mismatches:
        return {**{k: group[k] for k in ("id", "name", "parts")},
                **rules.analysis_state(rules.RUNNING, numbers=numbers, endpoint="/assembly/job/<id>"),
                "fit": "mismatch", "mismatches": mismatches, "uncompared": uncompared,
                "geometry": rules.analysis_state(rules.UNAVAILABLE, endpoint="the CAD kernel in the browser",
                                                 reason="interference and clearance need the built geometry, which "
                                                        "runs in IDRIS Studio's browser"),
                "checked_at": time.time()}
    if not numbers and uncompared:
        return {**{k: group[k] for k in ("id", "name", "parts")},
                **rules.analysis_state(rules.NEEDS_INPUT, missing=uncompared, endpoint="/assembly/job/<id>"),
                "fit": None, "uncompared": uncompared, "geometry": None, "checked_at": time.time()}
    if not numbers:
        return {**{k: group[k] for k in ("id", "name", "parts")},
                **rules.analysis_state(rules.UNAVAILABLE, endpoint="/assembly/job/<id>",
                                       reason="the interfaces of this sub-assembly state no size to compare"),
                "fit": None, "uncompared": [], "geometry": None, "checked_at": time.time()}
    return {**{k: group[k] for k in ("id", "name", "parts")},
            **rules.analysis_state(rules.RUNNING, numbers=numbers, endpoint="/assembly/job/<id>"),
            "fit": "ok", "mismatches": [], "uncompared": uncompared,
            "geometry": rules.analysis_state(rules.UNAVAILABLE, endpoint="the CAD kernel in the browser",
                                             reason="interference and clearance need the built geometry, which runs "
                                                    "in IDRIS Studio's browser"),
            "checked_at": time.time()}


def check_subassemblies(plan: dict, parts: list) -> list:
    """Check every sub-assembly whose parts are all finished, and say what waits. -> one row per group.

    The sizes come from the plan's own part records (the slot only carries the status after design), so a fit is
    compared against the numbers the plan stands on, not against a design that dropped them.
    """
    plan_by = {p.get("id"): p for p in (plan or {}).get("parts") or [] if isinstance(p, dict)}
    slots = {p.get("id"): p for p in parts or [] if isinstance(p, dict)}
    by_id = {}
    for pid, pp in plan_by.items():
        slot = slots.get(pid) or {}
        by_id[pid] = {**pp, **{k: v for k, v in slot.items() if v is not None or k == "status"}}
    return [_check_one(g, by_id) for g in subassembly_groups(plan)]


def progress_of(job: dict) -> dict:
    """Visible progress in the engineer's words: which part of how many is being designed right now."""
    parts = job.get("parts") or []
    total = len(parts)
    finished = sum(1 for p in parts if p.get("status") in ("done", "failed", "standard"))
    current = next((p for p in parts if p.get("status") == "designing"), None)
    index = (parts.index(current) + 1) if current is not None else finished
    return {"parts_total": total, "parts_done": finished,
            "current_part": ({"id": current.get("id"), "name": current.get("name"), "index": index}
                             if current is not None else None),
            "text": (f"part {index} of {total}" if total else None)}


def _store_part(job_id, part: dict) -> bool:
    """Keep a part the moment it is designed, so a long assembly survives the process (rule C). -> stored?"""
    if not job_id or not isinstance(part, dict):
        return False
    try:
        out_dir = os.environ.get(STORE_ENV) or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                            "rounds_data", "assembly_parts")
        os.makedirs(out_dir, exist_ok=True)
        row = {"saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "job_id": job_id,
               "part_id": part.get("id"), "name": part.get("name"), "status": part.get("status"),
               "fidelity": part.get("fidelity"), "cad": part.get("cad"), "error": part.get("error")}
        with _LOCK:
            with open(os.path.join(out_dir, f"{job_id}.jsonl"), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True
    except (OSError, TypeError, ValueError):
        return False


def pause_until_resumed(job: dict):
    """The function the part loop calls between parts: a pause stops there, never in the middle of a design."""
    def wait(index: int, total: int, part: dict) -> None:
        if not job.get("paused"):
            return
        ev = job.get("resume") or threading.Event()
        job["resume"] = ev
        job.setdefault("events", []).append(
            {"t": round(time.time(), 2), "step": "pause",
             "message": f"Paused before part {index} of {total} ({part.get('name') or part.get('id')})",
             "part": part.get("id")})
        while job.get("paused"):
            ev.wait(0.1)
    return wait


def _record_part_time(seconds: float) -> None:
    _AVG["n"] += 1
    _AVG["total"] += max(0.1, float(seconds))


def _designer(prompt: str, provider=None, context=None) -> dict:
    """One part through the design ladder. Bagian F's ladder when it is in this build, else the full path.

    `context` carries the part_spec read from the plan (Tahap A1), so a part of an assembly is built from its own
    numbers by the feature rung instead of starting life as AI code.
    """
    try:
        import cad_fallback
        return cad_fallback.design(prompt, context, provider)
    except ImportError:                    # F not merged yet: the full path only, and it says so
        import cad_codegen
        r = cad_codegen.generate(prompt, {}, provider, None)
        return {**r, "fidelity": "full" if r.get("ok") else None, "validated": False,
                "not_checked": ["the Bagian F ladder is not in this build, so no placeholder was built"]}
    except llm.LLMError as e:
        return {"ok": False, "cad": None, "answer": str(e), "fidelity": None, "validated": False,
                "not_checked": []}


def _takes_context(fn) -> bool:
    """A designer written before this change takes two arguments; its part simply gets no spec."""
    try:
        import inspect
        params = list(inspect.signature(fn).parameters.values())
        return len([x for x in params
                    if x.kind in (x.POSITIONAL_ONLY, x.POSITIONAL_OR_KEYWORD)]) >= 3
    except (TypeError, ValueError):
        return False


# ------------------------------------------------------------------ rule A for every part (30 Nov 2026)
# Before this, a part of an assembly was one AI-written design per part (cad_fallback -> cad_codegen), with no
# research, no labelled numbers and no variants - the part of rule 5 that says a whole part is not written as code.
# Now every custom part runs rule A itself: the assembly's research is done once and shared, the interface sizes the
# plan locked come in as *given* numbers, and the part gets rules.variants_for(rule) variants built on the ladder
# (features -> one hybrid step -> code -> refused).
_RUNG_SCORE = {"features": 3, "hybrid": 2, "code": 1, "failed": 0}


def _rule_of(plan: dict) -> str:
    """Rule B for 2-5 parts, rule C for more (rule A never reaches here: one part is not an assembly)."""
    return rules.rule_for(max(1, len((plan or {}).get("parts") or [])))


def _assembly_request(plan: dict) -> str:
    """One sentence for the assembly's own research, from the plan the engineer confirmed."""
    named = ", ".join(str(p.get("name") or p.get("id")) for p in (plan or {}).get("parts") or [] if isinstance(p, dict))
    return str((plan or {}).get("request") or "").strip() or f"assembly of {named}"


def assembly_research(plan: dict, searcher=None) -> dict:
    """Rule B/C stage `references`: the research run ONCE for the assembly and shared with every part.

    A search that could not run is `unavailable` with its reason (design_flow.research), never an empty success, so
    a part's own basis says so instead of claiming references it does not have.
    """
    import design_flow
    request = _assembly_request(plan)
    return design_flow.research(request, design_flow.read(request), searcher=searcher)


def variant_score(row: dict) -> tuple:
    """How good one variant is: built first, then the rung that built it, then the fewer DFM failures.

    Rule C's recommendation and rule B's pre-ticked default both come from this order; a variant that did not build
    can never win, so "the recommended ones" is never a failed part.
    """
    dfm = row.get("dfm") if isinstance(row.get("dfm"), dict) else {}
    return (1 if row.get("ok") else 0, _RUNG_SCORE.get(str(row.get("rung") or "failed"), 0),
            -int(dfm.get("failed") or 0))


def _variant_row(row: dict, chosen: bool) -> dict:
    """One variant as the Studio and the choice route need it, with its cad kept so a choice can be applied."""
    dfm = row.get("dfm") if isinstance(row.get("dfm"), dict) else {}
    return {"variant": row.get("variant"), "name": row.get("name"), "idea": row.get("idea"),
            "ok": bool(row.get("ok")), "rung": row.get("rung"), "features": list(row.get("features") or [])[:12],
            "error": row.get("error"), "dfm": {"state": dfm.get("state"), "failed": int(dfm.get("failed") or 0),
                                               "warned": int(dfm.get("warned") or 0)},
            "score": list(variant_score(row)), "chosen": bool(chosen), "cad": row.get("cad")}


def design_part_rule_a(plan: dict, part: dict, provider=None, rule: str | None = None,
                       shared_research: dict | None = None, on_event=None) -> dict:
    """One custom part through rule A. -> {variants, recommended, chosen, cad, status, error}.

    The part's prompt states the interface sizes the plan locked, so they are read as *given* numbers (rule 3) and
    every variant is built from them; the variants differ in shape, never in those sizes. Rule B leaves `chosen`
    empty (the engineer picks), rule C pre-chooses the highest-scoring variant and keeps the other two as
    alternatives.
    """
    import design_flow
    import part_spec
    rule = rule or _rule_of(plan)
    count = rules.variants_for(rule)
    prompt = assembly_plan.part_prompt(plan, part)
    spec = part_spec.from_plan(part, plan) or None
    res = design_flow.run(prompt, {"part_spec": spec, "assembly_part": part.get("id")}, provider,
                          variant_count=count, shared_research=shared_research,
                          on_event=(lambda e: on_event("design", f"{part.get('name')}: stage {e.get('stage')}",
                                                       part.get("id")) if on_event else None))
    rows = [r for r in (res.get("variants") or []) if isinstance(r, dict)]
    best = max(range(len(rows)), key=lambda i: variant_score(rows[i])) if rows else None
    chosen = best if (rule == rules.RULE_BIG and best is not None) else None
    if rows and chosen is not None and not rows[chosen].get("ok"):
        chosen = None                        # never pre-choose a variant that did not build
    cad = (rows[chosen].get("cad") if chosen is not None else None)
    row_of = lambda r, i: _variant_row(r, i == chosen)     # noqa: E731 - one expression, read as a lambda
    out = {"variants": [row_of(r, i) for i, r in enumerate(rows)], "asked": count,
           "recommended": best, "chosen": chosen, "cad": cad, "basis": res.get("basis"),
           "given": [n.get("k") for n in ((res.get("basis") or {}).get("numbers") or [])
                     if n.get("label") == rules.GIVEN],
           "rungs": dict(res.get("rungs") or {}), "stages": res.get("stages")}
    if chosen is not None:
        out.update(status="done", fidelity=str(rows[chosen].get("rung") or "code"))
    elif rule == rules.RULE_MINI and any(r.get("ok") for r in rows):
        out.update(status=AWAIT_PART_CHOICE, fidelity=None)
    else:
        why = next((str(r.get("error") or "") for r in rows if r.get("error")), "")
        out.update(status="failed", fidelity=None,
                   error=why[:300] or "none of this part's variants could be built")
    return out


def _slot(variants: dict, part: dict) -> dict:
    """The job's slot for a part: the chosen variant's geometry, the three variants, and what is still needed."""
    return {"id": part["id"], "name": part["name"], "qty": part.get("qty", 1),
            "status": variants.get("status"), "fidelity": variants.get("fidelity"),
            "cad": variants.get("cad"), "error": variants.get("error"), "repaired": False,
            "variants": variants.get("variants") or [], "recommended": variants.get("recommended"),
            "chosen": variants.get("chosen"), "given": variants.get("given") or [],
            "rungs": variants.get("rungs") or {}}


def _design_parts_rule_a(plan: dict, provider=None, on_event=None, pause=None, on_part=None,
                         shared_research: dict | None = None) -> tuple:
    """Every custom part through rule A, one at a time, with the assembly's research shared."""
    rule = _rule_of(plan)
    shared = shared_research if shared_research is not None else assembly_research(plan)
    total = len(plan.get("parts") or [])
    parts = []
    for p in plan.get("parts") or []:
        parts.append({"id": p["id"], "name": p["name"], "qty": p.get("qty", 1),
                      "status": "queued" if not p.get("standard") else "standard",
                      "fidelity": None, "cad": None, "error": None, "repaired": False,
                      "variants": [], "chosen": None, "given": [], "rungs": {}})
    index = {x["id"]: x for x in parts}
    for p in plan.get("parts") or []:
        if p.get("standard"):
            continue
        slot = index[p["id"]]
        if pause is not None:
            pause(parts.index(slot) + 1, total, p)
        why = ai_budget.gate()
        if why:
            slot.update(status="failed", error=why)
            if on_event:
                on_event("design", f"{p['name']} not designed: {why}"[:200], p["id"])
            if on_part:
                on_part(slot)
            continue
        slot["status"] = "designing"
        if on_event:
            on_event("design", f"Designing {p['name']} ({rules.variants_for(rule)} variants, rule A)", p["id"])
        t0 = time.time()
        try:
            variants = design_part_rule_a(plan, p, provider, rule, shared, on_event)
        except Exception as e:
            traceback.print_exc()
            variants = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:300], "variants": []}
        _record_part_time(time.time() - t0)
        slot.update({k: v for k, v in _slot(variants, p).items() if k not in ("id", "name", "qty")})
        if on_event:
            n = len(slot.get("variants") or [])
            on_event("design", f"{p['name']}: {slot['status']}" + (f", {n} variants" if n else
                                                                 f" - {slot.get('error') or ''}"[:160]), p["id"])
        if on_part:
            on_part(slot)
    return parts, assembly_of(plan, parts)


def design_parts(plan: dict, designer=None, provider=None, on_event=None, pause=None, on_part=None,
                 shared_research: dict | None = None) -> tuple:
    """Rule A for every custom part of the assembly, one at a time. -> (parts, assembly).

    `pause(index, total, part)` is called at every part boundary (rule C: a pause stops between parts), and
    `on_part(slot)` once a part is finished, so the caller can keep it right away.

    `designer` is injected by tests and by the review's redesign path; the DEFAULT is rule A
    (`design_part_rule_a`), not the old one-design cad_fallback/cad_codegen path.
    """
    if designer is None:
        return _design_parts_rule_a(plan, provider, on_event, pause, on_part, shared_research)
    return _design_parts_with(plan, designer, provider, on_event, pause, on_part)


def _design_parts_with(plan: dict, designer, provider=None, on_event=None, pause=None, on_part=None) -> tuple:
    """The injected-designer loop: one design per part. Only a test or an old caller passes its own designer."""
    to_design = [p for p in plan.get("parts") or [] if not p.get("standard")]
    total = len(plan.get("parts") or [])
    parts = []
    for p in plan.get("parts") or []:
        parts.append({"id": p["id"], "name": p["name"], "qty": p.get("qty", 1),
                      "status": "queued" if not p.get("standard") else "standard",
                      "fidelity": None, "cad": None, "error": None, "repaired": False})
    index = {x["id"]: x for x in parts}
    for p in to_design:
        slot = index[p["id"]]
        if pause is not None:
            pause(parts.index(slot) + 1, total, p)
        why = ai_budget.gate()             # review item 7b: a job stops, with the reason, when AI is capped
        if why:
            slot.update(status="failed", fidelity=None, cad=None, error=why)
            if on_event:
                on_event("design", f"{p['name']} not designed: {why}"[:200], p["id"])
            if on_part:
                on_part(slot)
            continue
        slot["status"] = "designing"
        if on_event:
            on_event("design", f"Designing {p['name']}", p["id"])
        t0 = time.time()
        import part_spec
        spec = part_spec.from_plan(p, plan)
        pctx = {"part_spec": spec, "assembly_part": p.get("id")} if spec else None
        try:
            if _takes_context(designer):
                r = designer(assembly_plan.part_prompt(plan, p), provider, pctx) or {}
            else:
                r = designer(assembly_plan.part_prompt(plan, p), provider) or {}
        except Exception as e:                     # one broken part must not stop the assembly
            traceback.print_exc()
            r = {"ok": False, "cad": None, "answer": f"{type(e).__name__}: {e}"}
        _record_part_time(time.time() - t0)
        cad = r.get("cad") if isinstance(r.get("cad"), dict) else None
        if r.get("ok") and cad:
            slot.update(status="done", fidelity=r.get("fidelity") or "full", cad=cad)
        else:
            fixed, changed = assembly_plan.repair_return(str((cad or {}).get("code") or ""))
            slot.update(status="failed", fidelity=r.get("fidelity"), cad=cad,
                        repaired=changed,
                        error=(r.get("answer") or "the part could not be designed")
                              + (" (IDRIS added the missing return statement locally, so the browser can build "
                                 "this code again)" if changed else ""))
            if changed and cad is not None:
                cad = {**cad, "code": fixed}
                slot["cad"] = cad
            if on_event:
                on_event("design", f"{p['name']}: {slot['error'][:160]}", p["id"])
            if on_part:
                on_part(slot)
            continue
        if on_event:
            on_event("design", f"{p['name']} ready ({slot['fidelity']})", p["id"])
        if on_part:
            on_part(slot)
    return parts, assembly_of(plan, parts)


def assembly_of(plan: dict, parts: list) -> dict:
    """Place every part at its frame. A pile of parts is not an analysis: the note says what was not checked.

    Every placed part carries the full orientation (origin_mm + axis/x_axis/y_axis as unit vectors), not just a
    direction, so the Studio can rotate a part as well as move it; see assembly_plan.basis for where x_axis comes
    from and why a missing one is marked "derived".
    """
    frames = {f["part_id"]: f for f in plan.get("frames") or []}
    placed = []
    for p in parts:
        fr = assembly_plan.placed_frame(frames.get(p["id"]) or {})
        placed.append({"id": p["id"], "name": p["name"], "status": p["status"],
                       "fidelity": p.get("fidelity"), "chosen": p.get("chosen"), **fr})
    return {"parts": placed, "interfaces": plan.get("interfaces") or [],
            "frames_complete": all(p["id"] in frames for p in parts),
            "frame_contract": FRAME_CONTRACT,
            "not_checked": NOT_CHECKED}


def _rung_of(part: dict) -> str:
    """Which rung really produced this part: features, code, failed — or standard (bought, not designed)."""
    if part.get("status") == "standard":
        return "standard"
    if part.get("status") == "failed":
        return "failed"
    cad = part.get("cad") if isinstance(part.get("cad"), dict) else {}
    if cad.get("feature_tree"):
        return "features"
    if cad.get("code"):
        return "code"
    return "failed"


def _plan_part(plan: dict, part_id: str) -> dict:
    for p in plan.get("parts") or []:
        if p.get("id") == part_id:
            return p
    return {}


def _part_review(plan: dict, part: dict) -> dict:
    """One part as the engineer sees it at the gate: rung, the sizes with their source, the assumptions, the report."""
    import part_spec
    ppart = _plan_part(plan, part.get("id"))
    spec = part_spec.from_plan(ppart, plan) if ppart else {}
    rung = _rung_of(part)
    out = {"id": part["id"], "name": part.get("name"), "qty": part.get("qty", 1), "rung": rung,
           "dims": [{"k": n.get("k"), "value": n.get("value"), "unit": n.get("unit"),
                     "source": n.get("source"), "method": n.get("method")}
                    for n in (spec.get("numbers") or [])][:8],
           "assumptions": [str(a) for a in (ppart.get("assumptions") or [])][:6],
           "questions": [str(q.get("question") or q.get("k")) for q in (spec.get("questions") or [])][:4],
           "chosen": part.get("chosen"),
           "variants": [{"variant": v.get("variant"), "name": v.get("name"), "rung": v.get("rung"),
                         "ok": bool(v.get("ok")), "chosen": bool(v.get("chosen")),
                         "dfm": v.get("dfm"), "error": v.get("error"),
                         "features": list(v.get("features") or [])[:6]}
                        for v in (part.get("variants") or [])],
           "failed_report": None}
    if rung == "failed":
        out["failed_report"] = {"error": part.get("error") or "the part could not be designed",
                                "repaired": bool(part.get("repaired"))}
    return out


def review_of(job: dict) -> dict:
    """The gate payload: one row per part, and the list of failed parts that still block assembly."""
    skipped = list(job.get("skipped") or [])
    rows = [_part_review(job.get("plan") or {}, p) for p in job.get("parts") or []]
    blocked = [r["id"] for r in rows if r["rung"] == "failed" and r["id"] not in skipped]
    subs = job.get("subassemblies") or []
    # Only a fit that disagrees blocks the gate. A sub-assembly still waiting for a part, or one whose interface
    # states no size, is reported in the review and does not stop an assembly the engineer already approved: the
    # missing number is a question on the plan, not a wrong part.
    blocked_by_sub = [s["id"] for s in subs if s.get("fit") == "mismatch"]
    return {"parts": rows, "blocked": blocked, "subassemblies": subs, "blocked_by_subassembly": blocked_by_sub,
            "can_assemble": not blocked and not blocked_by_sub, "skipped": skipped,
            "redesigns": job.get("redesigns") or [],
            "note": "No part is placed and the assembly is not built until this review is approved.",
            "how_to_continue": ("POST /assembly/job/<job_id>/review with action approve (add \"skip\": [part ids] "
                                "to accept a failed part, which is written into the report), or action "
                                "redesign with part_id and changes {\"dims\": {\"length_mm\": 130}}")}


def _job_public(job: dict) -> dict:
    elapsed = round((job.get("finished") or time.time()) - job["started"], 1)
    remaining = [p for p in job["parts"] if p["status"] in ("queued", "designing")]
    rule = rule_block(job.get("plan") or {})
    rows = stage_table(job)
    return {"success": True, "job_id": job["id"], "status": job["status"], "request": job["request"],
            "plan": job["plan"], "parts": job["parts"], "assembly": job.get("assembly"),
            "review": job.get("review"), "skipped": job.get("skipped") or [],
            "subassemblies": job.get("subassemblies") or [],
            "review_gate": bool(job.get("review_gate")),
            "events": job["events"][-40:], "elapsed_s": elapsed,
            "eta_s": round(len(remaining) * average_s(), 1), "seconds_per_part": average_s(),
            "not_checked": [NOT_CHECKED],
            "rule": rule["rule"], "rule_parts": rule["parts"], "stages": rows, "stage": stage_of(job),
            "variants_per_part": rule["variants_per_part"], "variant_roles": rule["variant_roles"],
            "needs_approval": rule["needs_approval"],
            "progress": progress_of(job), "paused": bool(job.get("paused")), "stored": int(job.get("stored") or 0),
            "choice_needed": list(job.get("choice_needed") or []),
            "how_to_choose": (f"POST /assembly/job/{job['id']}/choose with {{\"part_id\": ..., \"variant\": 1..3}} "
                              f"per part, or {{\"action\": \"recommended\"}} for the best-scoring variant of each"),
            "error": job.get("error"), "stopped": job.get("stopped")}


def run_job(job: dict, designer=None, provider=None) -> None:
    """The worker body. Kept separate so a test can run it without a thread.

    A job waits here for a free slot (review item 3): the maximum number of jobs designing parts at once is
    IDRIS_ASSEMBLY_MAX_JOBS, so several costly assemblies cannot run together by accident.
    """
    _acquire_slot()
    try:
        with _LOCK:
            # A job that was paused before its first part waits at the boundary (rule C), so it is not "running".
            job.update(status="paused" if job.get("paused") else "running",
                       started=job.get("started") or time.time())
        def keep(part: dict) -> None:
            """Rule C: a part is kept the moment it is designed, not at the end of a long assembly."""
            if _store_part(job.get("id"), part):
                job["stored"] = int(job.get("stored") or 0) + 1
            # Rule C: a sub-assembly is checked the moment all of its own parts are done, not at the end.
            seen = job.setdefault("designed", {})
            seen[part.get("id")] = part
            rows = [{**p, "status": (seen.get(p.get("id")) or {}).get("status", "queued")}
                    for p in job.get("plan", {}).get("parts") or [] if isinstance(p, dict)]
            job["subassemblies"] = check_subassemblies(job.get("plan") or {}, rows)
            for sub in job["subassemblies"]:
                if sub.get("state") == rules.NEEDS_INPUT:
                    continue                   # still waiting for its other parts
                job["events"].append({"t": round(time.time(), 2), "step": "subassembly",
                                      "message": (f"Sub-assembly {sub['name']}: "
                                                  + ("fit ok" if sub.get("fit") == "ok" else
                                                     "fit mismatch" if sub.get("fit") == "mismatch" else
                                                     str(sub.get("reason") or "no size to compare")))[:200]})

        try:
            shared = job.get("research")
            if designer is None and shared is None:
                shared = job["research"] = assembly_research(job["plan"])
            parts, asm = design_parts(job["plan"], designer, provider,
                                      on_event=lambda step, msg, pid=None: job["events"].append(
                                          {"t": round(time.time(), 2), "step": step, "message": msg, "part": pid}),
                                      pause=pause_until_resumed(job), on_part=keep, shared_research=shared)
            job["parts"] = parts
            rule = _rule_of(job["plan"])
            waiting = [p for p in parts if p.get("status") == AWAIT_PART_CHOICE]
            if rule == rules.RULE_MINI and waiting:
                # Rule B: every part has its three variants and nothing is placed until the engineer picks one per
                # part. The job waits here, and the stage table says part_design is waiting, not stuck.
                with _LOCK:
                    job["choice_needed"] = [p["id"] for p in waiting]
                    job["review_since"] = time.time()
                    job["status"] = AWAIT_PART_CHOICE
                job["events"].append({"t": round(time.time(), 2), "step": "choose",
                                      "message": ("Every part has its variants. Choose one per part: "
                                                  + ", ".join(p.get("name") or p["id"] for p in waiting)
                                                  + " (or use the recommended ones).")})
            elif job.get("review_gate") and any(p.get("status") != "standard" for p in parts):
                # The gate: every part is designed, nothing is assembled yet. The assembly is built on approve,
                # so a failed part cannot be quietly placed into a rack of parts nobody looked at.
                with _LOCK:
                    job["review"] = review_of(job)
                    job["review_since"] = time.time()
                    job["status"] = REVIEW_STATUS
                job["events"].append({"t": round(time.time(), 2), "step": "review",
                                      "message": ("Every part is designed. Review them before assembly: "
                                                  + ("all parts are ready" if job["review"]["can_assemble"]
                                                     else "blocked by " + ", ".join(job["review"]["blocked"])))})
            else:
                job.update(assembly=asm, status="done", finished=time.time(), stopped=ai_budget.gate())
        except Exception as e:
            traceback.print_exc()
            job.update(status="failed", error=f"{type(e).__name__}: {e}", finished=time.time())
    finally:
        _release_slot()


def start_job(request: str, plan: dict, provider=None, designer=None, review_gate: bool = False):
    """-> job_id, or None when the queue is full (the route answers 503; nothing is designed).

    review_gate=False keeps the flow the live Studio already polls (status done + assembly); the gate is opt-in
    until the Studio review panel is in production.
    """
    if queued_jobs() >= QUEUE_MAX:
        return None
    job_id = uuid.uuid4().hex[:12]
    job = {"id": job_id, "request": request, "plan": plan, "parts": [], "events": [], "status": "queued",
           "started": time.time(), "finished": None, "error": None, "assembly": None, "stopped": None,
           "provider": provider, "designer": designer, "review": None, "skipped": [], "redesigns": [],
           "review_gate": bool(review_gate), "review_since": None, "paused": False, "resume": None,
           "stored": 0}
    with _LOCK:
        now = time.time()
        _JOBS[job_id] = job
        _expire_reviews(now)
        for old, j in list(_JOBS.items()):
            if j.get("finished") and now - j["finished"] > JOB_TTL_S:
                _JOBS.pop(old, None)
        for old, t in list(_EXPIRED.items()):
            if now - t > JOB_TTL_S:
                _EXPIRED.pop(old, None)
    t = threading.Thread(target=run_job, args=(job, designer, provider), daemon=True)
    t.start()
    return job_id


def _job(job_id: str):
    with _LOCK:
        _expire_reviews(time.time())
        return _JOBS.get(job_id)


def status(job_id: str):
    job = _job(job_id)
    return None if job is None else _job_public(job)


def _clean_changes(changes) -> tuple:
    """-> (dims, error). A changed size is a number the engineer stands behind, so it is sourced \"you\"."""
    raw = changes if isinstance(changes, dict) else {}
    flat = raw.get("dims") if isinstance(raw.get("dims"), dict) else raw
    source = str(raw.get("source") or "you").strip()
    if source != "you":
        return {}, f"a size changed by hand is sourced \"you\", not '{source}'"
    dims = {}
    for k, v in (flat or {}).items():
        if str(k) in ("source", "dims"):
            continue
        try:
            dims[str(k)] = float(v)
        except (TypeError, ValueError):
            return {}, f"{k} is not a number: '{v}'"
    return dims, None


def _unknown_job(job_id: str) -> dict:
    """404 body: an expired review says so, because "unknown job" would send the engineer looking for a bug."""
    if review_expired(job_id):
        return {"success": False, "expired": True, "error": REVIEW_EXPIRED_ERROR}
    return {"success": False, "error": f"unknown assembly job '{job_id[:40]}' (jobs are kept one hour)"}


def pause_job(job_id: str, params: dict):
    """POST /assembly/job/<id>/pause and /resume: a pause stops between parts, never inside one.

    The part being designed is not interrupted (its AI call is already paid for and its numbers are half done);
    the loop in `design_parts` waits at the next part boundary until the engineer resumes. Neither action loses
    a designed part: every finished part is kept on disk (rule C).
    """
    job = _job(job_id)
    if job is None:
        return 404, _unknown_job(job_id)
    with _LOCK:
        if job.get("status") in ("done", "failed"):
            return 409, {"success": False, "status": job.get("status"),
                         "error": f"the job is {job.get('status')}: there is nothing left to pause"}
        want = params.get("paused", True)
        paused = want is True or str(want).strip().lower() in ("1", "true", "yes", "on", "pause")
        job["paused"] = paused
        ev = job.get("resume")
        if ev is None:
            ev = threading.Event()
            job["resume"] = ev
        if paused:
            job.setdefault("status_before_pause", job.get("status"))
            ev.clear()
            if job.get("status") in ("running", "queued"):
                job["status"] = "paused"
            message = ("Paused: the part being designed now finishes, then the job waits before the next part. "
                       f"POST /assembly/job/{job_id}/resume to continue.")
        else:
            if job.get("status") == "paused":
                job["status"] = job.pop("status_before_pause", None) or "running"
            ev.set()
            message = "Resumed: the next part starts now."
        job.setdefault("events", []).append({"t": round(time.time(), 2), "step": "pause", "message": message})
    return 200, _job_public(job)


def _choose_one(part: dict, index: int) -> None:
    """Apply one variant to a part: its geometry becomes the part, and the rest stay as alternatives."""
    options = part.get("variants") or []
    row = options[index]
    for i, v in enumerate(options):
        v["chosen"] = i == index
    part.update(chosen=index, cad=row.get("cad"), fidelity=row.get("rung"), status="done", error=None)


def _settle_choices(job: dict) -> None:
    """After a choice: if every custom part is chosen, leave the choice stage for the review (or done)."""
    still = [p for p in job.get("parts") or [] if p.get("status") == AWAIT_PART_CHOICE]
    job["choice_needed"] = [p["id"] for p in still]
    if job.get("status") != AWAIT_PART_CHOICE or still:
        return
    job["choice_since"] = None
    if job.get("review_gate") and any(p.get("status") != "standard" for p in job.get("parts") or []):
        job["review"] = review_of(job)
        job["review_since"] = time.time()
        job["status"] = REVIEW_STATUS
    else:
        job.update(assembly=assembly_of(job.get("plan") or {}, job.get("parts") or []), status="done",
                   finished=time.time())


def choose_variants(job_id: str, params: dict):
    """Rule B: choose one variant per part (or the recommended ones); rule C: swap a part for an alternative.

    POST /assembly/job/<id>/choose {"part_id": "lid", "variant": 2} or {"action": "recommended"}.
    A variant that did not build cannot be chosen: it is shown with its reason, never used.
    """
    job = _job(job_id)
    if job is None:
        return 404, _unknown_job(job_id)
    with _LOCK:
        if job.get("status") not in (AWAIT_PART_CHOICE, REVIEW_STATUS):
            return 409, {"success": False,
                         "error": (f"the job is {job.get('status')}, so there is no choice to make"
                                   if job.get("status") != AWAIT_PART_CHOICE else "no choice is open"),
                         "status": job.get("status")}
        action = str(params.get("action") or "").strip().lower()
        picked = []
        if action in ("recommended", "use_recommended", "use the recommended ones", "all"):
            for part in job.get("parts") or []:
                if part.get("status") != AWAIT_PART_CHOICE and job.get("status") != REVIEW_STATUS:
                    continue
                if job.get("status") == REVIEW_STATUS and part.get("chosen") is not None:
                    continue                    # a swap is one part, never "all"
                index = part.get("recommended")
                if index is None or not (part.get("variants") or [])[index].get("ok"):
                    return 400, {"success": False, "error": f"{part.get('name') or part['id']} has no built "
                                                              "variant to recommend; choose one by hand",
                                 "part_id": part["id"]}
                _choose_one(part, index)
                picked.append({"part_id": part["id"], "variant": index + 1})
            if not picked:
                return 409, {"success": False, "error": "every part already has a chosen variant"}
        else:
            part_id = str(params.get("part_id") or "").strip()
            part = next((p for p in job.get("parts") or [] if p.get("id") == part_id), None)
            if part is None:
                return 400, {"success": False, "error": "part_id is required and must name a part of this job"}
            if part.get("status") == "standard":
                return 400, {"success": False, "error": f"{part_id} is a standard part: it is bought, not chosen"}
            options = part.get("variants") or []
            try:
                index = int(params.get("variant")) - 1
            except (TypeError, ValueError):
                return 400, {"success": False, "error": "variant must be 1, 2 or 3 (the variants shown for the part)"}
            if not 0 <= index < len(options):
                return 400, {"success": False, "error": f"{part_id} shows {len(options)} variant(s); "
                                                        f"variant must be 1..{len(options)}"}
            if not options[index].get("ok"):
                return 400, {"success": False,
                             "error": ("that variant did not build, so it cannot be used: "
                                       + str(options[index].get("error") or "no geometry")[:200]),
                             "variant": index + 1}
            _choose_one(part, index)
            picked.append({"part_id": part_id, "variant": index + 1})
        _settle_choices(job)
        job["events"].append({"t": round(time.time(), 2), "step": "choose",
                              "message": ("Chosen: " + ", ".join(f"{p['part_id']} variant {p['variant']}"
                                                               for p in picked))[:200],
                              "part": picked[0]["part_id"] if picked else None})
        body = _job_public(job)
        body["chosen"] = picked
        body["how_to_continue"] = ("choice open for " + ", ".join(body["choice_needed"]) if body["choice_needed"]
                                   else (f"POST /assembly/job/{job_id}/review with action approve"
                                         if job.get("status") == REVIEW_STATUS else "nothing else is needed"))
        return 200, body


def review_job(job_id: str, params: dict):
    """The gate's door: approve (and assemble) at once; a redesign answers 202 and comes back to the gate."""
    job = _job(job_id)
    if job is None:
        return 404, _unknown_job(job_id)
    action = str(params.get("action") or "").strip().lower()
    if action not in REVIEW_ACTIONS:
        return 400, {"success": False, "error": "action must be \"approve\" or \"redesign\""}
    with _LOCK:
        if job.get("status") != REVIEW_STATUS:
            return 409, {"success": False, "error": f"the job is {job.get('status')}, not {REVIEW_STATUS}",
                         "status": job.get("status")}
        skip = params.get("skip") or []
        if isinstance(skip, str):
            skip = [skip]
        skip = [str(s) for s in skip]
        known = {p["id"] for p in job.get("parts") or []}
        unknown = [s for s in skip if s not in known]
        if unknown:
            return 400, {"success": False, "error": "skip names a part this job does not have",
                         "unknown": unknown}
        job["skipped"] = sorted(set(job.get("skipped") or []) | set(skip))
        review = review_of(job)
        if action == "approve":
            if review["blocked"]:
                return 409, {"success": False, "blocked": review["blocked"], "review": review,
                             "error": ("These parts failed and were not skipped: "
                                       + ", ".join(review["blocked"])
                                       + ". Redesign them, or approve again with \"skip\": [their ids] to "
                                         "accept them and record that in the report.")}
            job["status"] = "assembling"
            job["assembly"] = assembly_of(job["plan"], job["parts"])
            job["finished"] = time.time()
            job["status"] = "done"
            job["stopped"] = ai_budget.gate()
            job["review"] = review_of(job)
            job["events"].append({"t": round(time.time(), 2), "step": "review",
                                  "message": "Approved: the parts are placed and the assembly is built"
                                             + (f"; skipped {', '.join(job['skipped'])}" if job["skipped"] else "")})
            return 200, _job_public(job)
        # redesign: one part, with the engineer's own sizes, then back to the gate
        part_id = str(params.get("part_id") or "").strip()
        part = next((p for p in job.get("parts") or [] if p["id"] == part_id), None)
        if part is None:
            return 400, {"success": False, "error": "part_id is required and must name a part of this job"}
        ppart = _plan_part(job["plan"], part_id)
        if ppart.get("standard"):
            return 400, {"success": False, "error": f"{part_id} is a standard part: it is bought, not redesigned"}
        dims, err = _clean_changes(params.get("changes"))
        if err:
            return 400, {"success": False, "error": err}
        if not dims:
            return 400, {"success": False, "error": "changes must carry at least one size to redesign with"}
        ppart["dims"] = {**(ppart.get("dims") if isinstance(ppart.get("dims"), dict) else {}), **dims}
        ppart["sources"] = {**(ppart.get("sources") if isinstance(ppart.get("sources"), dict) else {}),
                            **{k: "you" for k in dims}}
        job["status"] = "redesigning"
        part.update(status="designing", error=None, repaired=False)
        job["events"].append({"t": round(time.time(), 2), "step": "review",
                              "message": (f"Redesigning {part.get('name') or part_id} with the engineer's sizes"),
                              "part": part_id})
    # Review WAJIB 3: the design runs off the request thread, in its own assembly slot, so a slow designer cannot
    # hang the HTTP call and a hand redesign cannot race an assembly that is already spending AI money.
    threading.Thread(target=_redesign_worker,
                     args=(job, part, ppart, part_id, dims, job.get("designer"), job.get("provider")),
                     daemon=True).start()
    return 202, {**_job_public(job),
                 "how_to_continue": f"poll GET /assembly/design/{job_id} until status is {REVIEW_STATUS}"}


def _redesign_worker(job: dict, part: dict, ppart: dict, part_id: str, dims: dict, designer, provider) -> None:
    """Redesign one part with the engineer's sizes, then put the job back at the gate.

    It waits for an assembly slot like a whole job does: what spends AI money is the number of designs running
    at once, and a redesign is a design.
    """
    _acquire_slot()
    try:
        spec = None
        try:
            import part_spec
            spec = part_spec.from_plan(ppart, job["plan"])
        except Exception:
            spec = None
        ctx = {"part_spec": spec, "assembly_part": part_id} if spec else None
        t0 = time.time()
        try:
            if designer is None:
                # No injected designer: a redesign is rule A again (three variants from the new sizes), and the best
                # built one is used, so a part never falls back to the one-design cad_fallback path.
                got = design_part_rule_a(job["plan"], ppart, provider, _rule_of(job["plan"]), job.get("research"))
                rows = got.get("variants") or []
                ok_rows = [i for i, v in enumerate(rows) if v.get("ok")]
                best = max(ok_rows, key=lambda i: variant_score(rows[i])) if ok_rows else None
                r = {"ok": best is not None, "cad": rows[best].get("cad") if best is not None else None,
                     "answer": got.get("error") or "", "fidelity": rows[best].get("rung") if best is not None else None}
                part["variants"], part["recommended"] = rows, got.get("recommended")
                part["chosen"] = best
            elif _takes_context(designer):
                r = designer(assembly_plan.part_prompt(job["plan"], ppart), provider, ctx) or {}
            else:
                r = designer(assembly_plan.part_prompt(job["plan"], ppart), provider) or {}
        except Exception as e:                 # a broken redesign returns to the gate with the reason
            traceback.print_exc()
            r = {"ok": False, "cad": None, "answer": f"{type(e).__name__}: {e}"}
        _record_part_time(time.time() - t0)
        cad = r.get("cad") if isinstance(r.get("cad"), dict) else None
        if r.get("ok") and cad:
            part.update(status="done", fidelity=r.get("fidelity") or "full", cad=cad)
        else:
            part.update(status="failed", fidelity=r.get("fidelity"), cad=cad, repaired=False,
                        error=r.get("answer") or "the part could not be redesigned")
        with _LOCK:
            job["redesigns"].append({"part_id": part_id, "changes": dims, "source": "you",
                                      "rung": _rung_of(part), "error": part.get("error")})
            job["review"] = review_of(job)
            job["status"] = REVIEW_STATUS
            job["review_since"] = time.time()
            job["events"].append({"t": round(time.time(), 2), "step": "review",
                                  "message": (f"{part.get('name') or part_id} redesigned with "
                                              + ", ".join(f"{k} = {v:g} mm" for k, v in dims.items())
                                              + "; back at the review gate"), "part": part_id})
    finally:
        _release_slot()


# ------------------------------------------------------------------ routes
POST_ROUTES = ("/assembly/plan", "/assembly/design")


def is_choice(base: str) -> bool:
    """True for /assembly/job/<id>/choose: rule B's per-part choice and rule C's swap."""
    p = str(base or "").rstrip("/")
    return p.startswith("/assembly/job/") and p.endswith("/choose")


def handle_get(path: str):
    p = path.split("?")[0].rstrip("/")
    if p.startswith("/assembly/job/"):
        job_id = p[len("/assembly/job/"):]
    elif p.startswith("/assembly/design/"):
        job_id = p[len("/assembly/design/"):]
    else:
        return None
    st = status(job_id)
    if st is None:
        return 404, _unknown_job(job_id)
    return 200, st


def handle_post(base: str, params: dict):
    p = str(base or "").rstrip("/")
    if p.startswith("/assembly/job/") and p.endswith("/review"):
        return review_job(p[len("/assembly/job/"):-len("/review")], params)
    if p.startswith("/assembly/job/") and p.endswith("/choose"):
        return choose_variants(p[len("/assembly/job/"):-len("/choose")], params)
    if p.startswith("/assembly/job/") and (p.endswith("/pause") or p.endswith("/resume")):
        job_id = p[len("/assembly/job/"):].rsplit("/", 1)[0].strip("/")
        return pause_job(job_id, {"paused": p.endswith("/pause")})
    if base == "/assembly/plan":
        request = str(params.get("request") or "").strip()
        if not request:
            return 400, {"success": False, "error": "request is required (one sentence describing the assembly)"}
        out = assembly_plan.plan_for(request, provider=params.get("provider"))
        return (200 if out["ok"] else 422), {"success": out["ok"], **out}

    if base == "/assembly/design":
        request = str(params.get("request") or "").strip()
        if not request:
            return 400, {"success": False, "error": "request is required (one sentence describing the assembly)"}
        plan_raw = params.get("plan")
        if plan_raw is None:
            out = assembly_plan.plan_for(request, provider=params.get("provider"))
            if not out["ok"]:
                return 422, {"success": False, "need": "plan", "error": out["error"],
                             "errors": out["errors"], "plan": out["plan"],
                             "how_to_continue": "confirm or correct the plan with POST /assembly/design "
                                                "and the plan object, or split the request"}
            return 200, {"success": True, "need": "confirmation", "plan": out["plan"],
                         "estimate": out["estimate"], "questions": out["plan"].get("questions") or [],
                         "how_to_continue": "send the same request with this plan to start the job"}
        plan, errs = assembly_plan.validate(plan_raw if isinstance(plan_raw, dict) else {})
        if errs:
            return 422, {"success": False, "error": "; ".join(errs[:4]), "errors": errs}
        if params.get("confirm"):
            plan = assembly_plan.confirm(plan, params.get("confirm"))
        if plan.get("unsourced"):
            # review item 4: a size without a source is never accepted silently, so the job does not start
            return 200, {"success": True, "need": "confirmation", "plan": plan,
                         "unsourced": plan["unsourced"], "questions": plan.get("questions") or [],
                         "how_to_continue": "send the same request with \"confirm\": [the ids you accept], or "
                                            "send the plan again with a source for each size (user, "
                                            "standard: <name>, default: <reason>)"}
        job_id = start_job(request, plan, params.get("provider"),
                           review_gate=bool(params.get("review_gate")))
        if job_id is None:
            return 503, {"success": False, "error": "The assembly queue is full. Please retry in a minute.",
                         "running": running_jobs(), "max_jobs": max_jobs(), "queued": queued_jobs()}
        return 200, {"success": True, "job_id": job_id, "status": "queued", "plan": plan,
                     "estimate": assembly_plan.estimate(plan),
                     "poll": f"/assembly/design/{job_id}"}
    return None
