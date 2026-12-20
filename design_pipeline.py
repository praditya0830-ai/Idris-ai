"""The pipeline of 6 Dec 2026: the whole brief -> a locked contract -> a recipe -> the worker -> the judge -> rounds.

This is the order's flow, without the layer that was wrong:

    Read (Claude, the whole brief) -> contract locked
    Recipe (Claude, Studio features, each step says what it satisfies)
    Worker: build -> measure -> render -> check every contract item
    red item -> Claude writes a different recipe, with the failed items, the measured numbers and the pictures
    at most 12 rounds -> `not_finished` with the items that are still red (never `done`)

The build is injected (`build(steps, sections, render) -> measured`), so the tests drive the loop with recorded
answers and the real run uses `cad_worker_client`. Nothing here reads the brief with a regex, and nothing here
calls a variant done: `contract_check.check()` is the only thing that can say the part is the part.
"""
from __future__ import annotations
import sanity_bridge

import hashlib
import inspect
import json
import os
import time

import assembly_contract
import contract_assumed
import geometry_sensitivity
import contract_check
import design_dfm
import recipe_from_claude as rfc
import read_contract

MAX_ROUNDS = 12
VIEWS = ("iso", "top", "front", "right")

# Part 3 of 10 Dec 2026: every AI call is at most 90 s (llm.ai_call_timeout_s) with one retry, and one job is at
# most 15 minutes. A job that passes its own limit ends `not_finished` with the round it reached and the items that
# are still open - it never spins, and it never calls itself done.
JOB_LIMIT_ENV = "IDRIS_JOB_LIMIT_S"
DEFAULT_JOB_LIMIT_S = 900.0


def job_limit_s() -> float:
    """The total limit of one design job: IDRIS_JOB_LIMIT_S, else 900 s (15 minutes)."""
    try:
        v = float(os.environ.get(JOB_LIMIT_ENV, "") or DEFAULT_JOB_LIMIT_S)
    except (TypeError, ValueError):
        return DEFAULT_JOB_LIMIT_S
    return v if v > 0 else DEFAULT_JOB_LIMIT_S


def _limited_ask(ask, stage: str):
    """Wrap a reader the caller injected, so it cannot hang the job either."""
    if ask is None:
        return None

    def wrapped(*args, **kwargs):
        import llm
        return llm.call_with_limit(lambda: ask(*args, **kwargs), stage=stage)

    return wrapped


def _ask_limited(fn, stage: str, feed=None):
    """One writer call: at most the AI call limit, and one retry when it failed before using that limit.

    A call that used its whole 90 s is not retried (the limit is spent); a provider that refuses fast is tried
    once more. A timeout raises `llm.LLMTimeout` with the stage, so the job can say `ai_timeout` and where.
    """
    import llm
    for attempt in (0, 1):
        try:
            return llm.call_with_limit(fn, stage=stage)
        except llm.LLMTimeout:
            raise
        except Exception as e:                      # noqa: BLE001 - retried once, then given to the caller
            if attempt:
                raise
            _say(feed, stage="ai", state="retrying", why=f"{stage}: {type(e).__name__}: {str(e)[:160]}")


def _hash(steps) -> str:
    return hashlib.sha256(json.dumps(steps, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _say(feed, **row) -> None:
    if isinstance(feed, list):
        feed.append(row)


MESH_ENV = "IDRIS_BUILD_MESH"


def want_mesh() -> bool:
    """Ask the worker for the built mesh: on by default (Part 1 of 10 Dec 2026), off with IDRIS_BUILD_MESH=0."""
    return (os.environ.get(MESH_ENV, "1") or "1").strip().lower() not in ("0", "false", "no")


def default_build(steps, sections=None, render=None, mesh=None, dfm=None) -> dict:
    """The real worker, through the solver's own client.

    A dict payload is a code part (`{"code": ..., "params": {...}}`): it goes to `POST /code`, where the isolated
    runner executes it and the worker measures the STEP it returns, so the same judge sees both paths.

    The answer carries the worker's own mesh (`mesh`), so the job stores one solid per variant and the Studio can
    draw exactly what was measured.
    """
    import cad_worker_client
    if isinstance(steps, dict) and steps.get("code"):
        return cad_worker_client.code(steps.get("code"), steps.get("params"), render=render)
    return cad_worker_client.build(steps, sections=sections, render=render,
                                   mesh=(want_mesh() if mesh is None else bool(mesh)), dfm=dfm)


def _takes_dfm(fn) -> bool:
    """Does this build accept the worker's DFM request? A test's own build has the older three arguments."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return "dfm" in params or any(p.kind == p.VAR_KEYWORD for p in params.values())


def _build_with_dfm(build, steps, render, dfm) -> dict:
    """Build with the DFM request when this build takes one; without a process word nothing is asked for."""
    if dfm and _takes_dfm(build):
        return build(steps, {}, list(render), dfm=dfm)
    return build(steps, {}, list(render))


def capabilities_schema() -> dict:
    """The step schema the worker serves (`GET /capabilities` -> `build.schema`).

    Part 2 of 7 Dec 2026: the recipe prompt is written from this object, never from a list written by hand. With no
    worker configured (or one that cannot answer) it is the snapshot the builder keeps, `cad_worker/schema.json`;
    a worker test fails while that snapshot and `builder.mjs` disagree, so neither copy can drift.
    """
    try:
        import cad_worker_client
        got = cad_worker_client.capabilities()
        schema = ((got.get("build") or {}).get("schema")) if got.get("state") == "ok" else None
        if isinstance(schema, dict) and schema:
            return schema
    except Exception:
        pass
    return rfc.schema_snapshot()


def default_capabilities(schema: dict | None = None) -> list[str]:
    return list(rfc.capabilities_from(schema or capabilities_schema()) or rfc.DEFAULT_CAPABILITIES)


def code_runner_configured() -> bool:
    """The code path is only offered when its runner is configured: without one, `needs_feature` is the truth."""
    import os
    return bool((os.environ.get("IDRIS_CODE_RUNNER_URL") or "").strip())


def _ai_budget_spent():
    """The daily AI budget's refusal, or None. A budget that cannot be read is not spent."""
    try:
        import ai_budget
        return ai_budget.gate()
    except Exception:
        return None


def _begin_brief() -> None:
    """S3 of 11 Dec 2026: one brief has its own money counter, from the read to the last round."""
    try:
        import ai_budget
        ai_budget.begin_brief()
    except Exception:
        pass


def _brief_money() -> tuple:
    """-> (spent on this brief, what one brief may spend). A counter that cannot be read does not stop a job."""
    try:
        import ai_budget
        return float(ai_budget.brief_spent()), float(ai_budget.brief_budget_usd())
    except Exception:
        return 0.0, 0.0


def _images(payload: dict) -> list:
    return [{"mime": "image/png", "data": b64} for b64 in (payload.get("views") or {}).values() if b64]


def default_ask_recipe(provider=None, hard: bool = False):
    """Claude writes the recipe, with the four views attached when the last round had them (rule 9, rule 11).

    `hard=True` writes with the escalated design model (K6): the same face and the same rules, a stronger model, and
    only after the judge has rejected this part twice. The system prompt is `recipe_from_claude.system_prompt`,
    which carries the worker's own schema and the proven recipes (Part 2 of 7 Dec 2026).
    """
    import llm

    def ask(payload: dict):
        contract = payload.get("contract") or {}
        system = rfc.system_prompt(payload.get("schema"))
        user = ("CONTRACT: " + json.dumps(rfc.geometric_items(contract), ensure_ascii=False)[:14000]
                + "\n\n" + (payload.get("feedback") or "This is the first round."))
        images = _images(payload)
        prov = provider or (llm.provider_order() or ["claude"])[0]
        model = llm.design_model(prov, hard=hard)      # K6: the recipe is design work, not a label
        if images:
            text, _ = llm.call_vision(prov, system, user, images, max_tokens=16000, timeout=0,
                                      thinking="high", model=model)
        else:
            # Rule 8 holds here too: a 16k-token recipe does not fit in the 25 s a plain call gets by default, and
            # a design has no total time limit (the streaming path is what the vision call above already uses).
            text, _ = llm.call_provider(prov, system, user, max_tokens=16000, timeout=0,
                                        thinking="high", model=model)
        return llm.extract_json(text)
    ask.default = True                  # this is the pipeline's own writer, not one a test injected
    ask.hard = bool(hard)
    return ask


def default_ask_code(provider=None, hard: bool = False):
    """Claude writes replicad code for the one part the feature tree cannot make (Part 2b).

    `hard=True` uses the escalated design model (K6): a code round reached after two failed recipe rounds is exactly
    the moment the order asks for the stronger model.
    """
    import llm

    def ask(payload: dict):
        contract = payload.get("contract") or {}
        user = ("CONTRACT: " + json.dumps(rfc.geometric_items(contract), ensure_ascii=False)[:14000]
                + "\n\n" + (payload.get("feedback") or "This is the first code round."))
        images = _images(payload)
        prov = provider or (llm.provider_order() or ["claude"])[0]
        model = llm.design_model(prov, hard=hard)
        if images:
            text, _ = llm.call_vision(prov, rfc.CODE_SYSTEM, user, images, max_tokens=16000, timeout=0,
                                      thinking="high", model=model)
        else:
            text, _ = llm.call_provider(prov, rfc.CODE_SYSTEM, user, max_tokens=16000, thinking="high",
                                        model=model)
        return llm.extract_json(text)
    return ask


def feedback_block(round_no: int, result: dict, measured: dict | None) -> str:
    """What Claude is told after a red round (Part 2 of 7 Dec 2026).

    Four things, and nothing it has to guess: the contract items that failed with the brief's own words against
    what the part measured, what each step really built, the kernel's error as the kernel wrote it, and the four
    views (attached beside this text).
    """
    lines = [f"Round {round_no} failed the contract. Fix exactly these, as a different recipe: "]
    for row in (result or {}).get("failed") or []:
        want = {k: row.get(k) for k in ("value", "value_mm", "unit", "target") if row.get(k) is not None}
        lines.append(f"- {row.get('id')} ({row.get('kind')}): the brief says {row.get('quote')!r} "
                     f"{json.dumps(want, ensure_ascii=False) if want else ''}. "
                     f"The part measured {json.dumps(row.get('observed'), ensure_ascii=False)[:300]}. "
                     f"Why it is red: {row.get('reason')}")
    for row in (result or {}).get("sanity") or []:
        if row.get("state") in ("conflict", "fail", "warning"):
            lines.append(f"- sanity {row.get('id')}: {row.get('check')}: measured {row.get('measured')} vs limit {row.get('limit')} "
                         f"({row.get('comparison')}); {row.get('reason')}; repairable_by={row.get('repairable_by')} "
                         f"inputs={json.dumps(row.get('inputs') or [], ensure_ascii=False)}")
    for row in (result or {}).get("unchecked") or []:
        lines.append(f"- {row.get('id')} ({row.get('kind')}): not checked yet - {row.get('reason')}")
    for row in (result or {}).get("items") or []:
        if row.get("kind") in ("build", "recipe", "code"):
            lines.append(f"- {row.get('kind')}: {row.get('quote')} ({row.get('reason')})")
    # S3-3 of 15 Dec 2026: sanity rows are feedback too, with who may repair them and the direction only.
    for row in (result or {}).get("items") or []:
        if row.get("kind") == "sanity" and row.get("state") in ("fail", "conflict", "warning"):
            lines.append(f"- sanity {row.get('id')} ({row.get('state')}): measured {row.get('measured')} "
                         f"vs limit {row.get('limit')}; repair by {row.get('repairable_by')}; "
                         f"{row.get('reason') or ''}. Hint: {row.get('suggestion_hint') or ''}")
    if measured and measured.get("built_summary"):
        lines.append("What the worker built, step by step: " + str(measured.get("built_summary"))[:1500])
    if measured and measured.get("state") == "failed":
        lines.append("The kernel refused the recipe as written: " + str(measured.get("error") or "")[:400])
    if measured:
        m = {k: measured.get(k) for k in ("bounds", "volume", "hole_counts", "bolt_circles") if measured.get(k) is not None}
        lines.append("Measured: " + json.dumps(m, ensure_ascii=False)[:800])
        views = contract_check.views(measured)
        if views.get("supplied"):
            lines.append("The four views are attached; look at them before choosing the next shape.")
    return "\n".join(lines)


def _add_assumed_rejections(result: dict, rejected: list) -> None:
    """A recipe choice that is not a standard size is a red row, not a silent pass (B.3 of 11 Dec 2026)."""
    for row in rejected or []:
        result.setdefault("items", []).append({
            "id": "assumed", "kind": "assumed", "quote": str((row or {}).get("row") or "")[:120],
            "value": None, "value_mm": None, "unit": None, "label": "assumed", "assumed_why": None,
            "target": None, "counted": True, "state": "fail", "observed": None, "observed_display": None,
            "check": "assumed row", "how": None, "reason": str((row or {}).get("why") or "")[:300]})
        result["done"] = False
        result["verdict"] = "fail"


def _attach_sanity(result: dict, rows: list) -> None:
    """S3-2/S3-1: append sanity rows to the round result and refresh counts/verdict without touching numbers."""
    if not rows:
        return
    contract_items = list(result.get("items") or [])
    # S3-1: all sanity rows live in result["sanity"] (with measured/limit/state/reason); the round result items
    # list keeps contract rows plus the sanity rows that decide the round (pass/conflict/fail), so the old
    # contract-only records (all items pass on K1) stay exact while conflicts/fails are visible in items/failed.
    result["sanity"] = list(rows)
    result["items"] = contract_items + [r for r in rows if r.get("state") in ("pass", "conflict", "fail")]
    # counts stays the contract-check counts (items/pass/...), as the Sesi 1-2 records assert.
    old_unchecked = list(result.get("unchecked") or [])
    sanity_bad = [r for r in rows if r.get("state") in ("fail", "conflict")]
    bad = list(result.get("failed") or [])
    for r in sanity_bad:
        if r not in bad:
            bad.append(r)
    result["failed"] = bad
    result["unchecked"] = old_unchecked
    if sanity_bad:
        result["done"] = False
        result["verdict"] = "conflict" if any(r.get("state") == "conflict" for r in sanity_bad) else "fail"
    elif not result.get("done"):
        pass
    return


def run(brief_text: str, *, provider=None, ask_read=None, ask_recipe=None, ask_code=None,
        build=None, capabilities=None, schema: dict | None = None, process=None, material=None,
        rounds: int = MAX_ROUNDS, feed: list | None = None, assembly_check=None,
        contract: dict | None = None, decision: dict | None = None,
        measured: dict | None = None) -> dict:
    """One part, from the brief to a judged result. -> {state, contract, rounds, result, measured, views, ...}.

    `state` is `done` only when every contract item passed. It is `not_finished` with the remaining items after
    `rounds`, `ai_unavailable` when Claude is not there, `read_failed` when the read produced no valid contract,
    or `conflict` when the brief itself states numbers that cannot both hold. It is never `done` by accident.

    A brief that names two parts or more is an assembly (Bagian 2a, 6 Dec 2026): the same judge runs on each part,
    the sizes the parts share are interfaces, and the worker's `POST /assembly` says whether the parts interfere.
    """
    real_build = build is None
    real_writer = ask_recipe is None      # a recorded recipe means a replay (the e2e gate), not a live design
    build = build or default_build
    # The prompt's schema and the capability list come from the worker itself (Part 2, 7 Dec 2026), not from a list
    # kept beside it: a word the model is shown is a word the kernel reads.
    schema = schema if isinstance(schema, dict) and schema else capabilities_schema()
    caps = list(capabilities or default_capabilities(schema))
    feed = feed if isinstance(feed, list) else []
    # The recipe writer defaults to the design model (K6). Without this a real run had no writer at all: `_run_part`
    # saw `ask_recipe is None`, wrote no recipe and reported "the recipe has no steps" for three rounds, so the one
    # door could only ever design when a test injected a writer. The CODE writer is not defaulted here: a feature
    # the tree has not got stays `needs_feature` until an operator wires the code path, and is never quietly
    # replaced by a different kind of part.
    ask_recipe = ask_recipe or default_ask_recipe(provider)
    # Part 3 of 7 Dec 2026: the code path is a writer the pipeline owns, and only when its runner is configured. A
    # caller that injects a build (a test) brings its own code writer or none, so the loop stays as the test set it.
    if ask_code is None and real_build and real_writer and code_runner_configured():
        ask_code = default_ask_code(provider)

    # The daily AI budget is checked before anything is asked: a spent budget is `ai_budget_reached`, which is not
    # the same answer as "Claude is not configured", and it is never a reason to design from a regex.
    _begin_brief()                    # S3 of 11 Dec 2026: this brief's own money counter starts here
    spent = _ai_budget_spent() if (ask_read is None and provider is None) else None
    if spent:
        _say(feed, stage="read", state="ai_budget_reached", error=spent)
        return {"state": "ai_budget_reached", "contract": None, "error": spent, "rounds": 0, "feed": feed,
                "result": None, "measured": None, "views": None}

    if isinstance(contract, dict) and contract.get("state") == "locked":
        # Bagian 3 of 10 Dec 2026: a variant of a job that is already gated is built against THAT job's locked
        # contract, not against a second reading of the same brief. The contract is locked, so a second reading
        # could only produce a different set of items for one brief.
        read = {"state": "locked", "contract": contract, "calls": 0, "reused": True, "error": None}
        _say(feed, stage="read", state="locked", reused=True)
    else:
        read = read_contract.read(brief_text, provider=provider, ask=_limited_ask(ask_read, "read"))
    _say(feed, stage="read", state=read.get("state"), calls=read.get("calls"),
         error=read.get("error"))
    if read.get("state") != "locked":
        state = str(read.get("state") or "read_failed")
        return {"state": "ai_unavailable" if state == "ai_unavailable" else
                "ai_timeout" if state == "ai_timeout" else "read_failed",
                "contract": read.get("contract"), "error": read.get("error"), "feed": feed, "rounds": 0,
                "stage": read.get("stage") or "read",
                "result": None, "measured": None, "views": None}
    contract = read["contract"]
    if decision:
        # D.2/D.3 of 11 Dec 2026: the engineer's choice is written into the contract as a labelled change, and the
        # conflict it answers is recomputed. The brief's own number stays in `changed_from_given`.
        import contract_decision
        contract = contract_decision.apply(contract, decision)
    if contract.get("conflicts"):
        # Rule 11: a physical conflict is decided with a labelled, revertable change, or reported. This pipeline
        # reports it; it never deletes the number that does not fit.
        _say(feed, stage="conflict", conflicts=contract["conflicts"])
        return {"state": "conflict", "contract": contract, "rounds": 0, "feed": feed, "result": None,
                "measured": None, "views": None, "conflicts": contract["conflicts"],
                "error": "the brief states two numbers that cannot both hold; no build can make them both true"}
    parts, _loose = assembly_contract.parts_of(contract)
    if measured is not None and len(parts) >= 2:
        # J2: one measured part cannot judge an assembly contract part by part; say so, never guess.
        why = "the measured geometry is one part; an assembly contract is judged part by part, not from one measurement"
        row = {"id": "contract:assembly", "kind": "contract", "quote": why, "state": "not_checked",
               "reason": why, "label": "assumed"}
        return {"state": "not_finished", "contract": contract, "rounds": 0, "feed": feed,
                "result": {"verdict": "not_checked", "done": False, "items": [row], "sanity": [],
                           "counts": {"items": 1, "not_checked": 1}, "failed": [], "unchecked": [row]},
                "measured": measured, "views": contract_check.views(measured or {}, worker_alive=False),
                "error": why}
    if len(parts) >= 2:
        return run_assembly(contract, parts=parts, assembly_check=assembly_check, provider=provider,
                            ask_recipe=ask_recipe, ask_code=ask_code, build=build, capabilities=caps,
                            schema=schema, process=process, material=material, rounds=rounds, feed=feed,
                            record_gaps=real_build and real_writer)
    return _run_part(contract, ask_recipe=ask_recipe, ask_code=ask_code, build=build, capabilities=caps,
                     schema=schema, provider=provider, record_gaps=real_build and real_writer,
                     process=process, material=material, rounds=rounds, feed=feed, measured=measured)


def _run_part(contract: dict, *, ask_recipe=None, ask_code=None, build=None, capabilities=None,
              schema: dict | None = None, process=None, material=None, rounds: int = MAX_ROUNDS,
              feed: list | None = None, provider=None, record_gaps: bool = False,
              measured: dict | None = None) -> dict:
    """One locked contract: recipe (or code) -> the worker -> the judge, for at most `rounds` rounds.

    Round 3 is the escalation (K6): two rounds on this part have been rejected, so the next one is written with the
    hard design model. When a code writer is configured (Part 3 of 7 Dec 2026), round 3 is also the round that takes
    the code path - two feature rounds failed, so the next attempt is replicad code, still measured and judged here.
    """
    caps = list(capabilities or default_capabilities(schema))
    feed = feed if isinstance(feed, list) else []
    # Phase 2 of 12 Dec 2026: the brief's own process word decides whether the worker runs a DFM rule at all.
    dfm_req = design_dfm.request(contract)
    tried, used_code, code_reason = {}, False, None
    prev_red_sig = None
    last = None
    # J2 of 20 Dec 2026: a part the Studio kernel already built and measured. The measurement is the
    # build, so the gates that guard a brain's recipe before build spend (validate / orphan numbers /
    # pre-build sanity) do not apply: the executor's recipe names its own feature ids and its wrong
    # sizes are exactly what the contract rows must fail on. contract_check + post-build sanity decide.
    measured_override = measured if isinstance(measured, dict) and measured else None
    measured = None
    code_rejects = 0
    refused = {"why": None, "n": 0}
    prev_sanity_sig = None
    sens_tries = {}
    started = time.monotonic()
    limit = job_limit_s()

    def _refused(why: str, round_no: int, recipe) -> dict | None:
        """The same refusal twice running: asking again will not fix it (P5 of 12 Dec 2026).

        A recipe the checker refuses with exactly the reason it gave last round is not a design the writer is
        iterating on; it is a rule the writer keeps breaking the same way. Two rounds are the proof, and the job
        stops there with the reason said plainly, instead of ten more rounds and the escalated model.
        """
        why = str(why or "")
        refused["n"] = refused["n"] + 1 if why and why == refused["why"] else 1
        refused["why"] = why
        if refused["n"] < 2:
            return None
        remaining = [r.get("id") for r in (last or {}).get("failed") or []]
        _say(feed, stage="round", round=round_no, state="not_fixable", why=why[:300])
        return {"state": "not_finished", "contract": contract, "rounds": round_no, "feed": feed,
                "result": last, "measured": measured, "views": contract_check.views(measured or {}),
                "recipe": recipe, "code_path": used_code, "code_reason": code_reason,
                "not_fixable": True, "remaining": remaining,
                "error": f"the recipe cannot fix this: {why[:300]}"}

    for round_no in range(1, max(1, int(rounds)) + 1):
        # S3 of 11 Dec 2026: one brief may spend a set amount (IDRIS_DESIGN_BRIEF_BUDGET_USD, 0.30 USD by default)
        # and then it stops. The count includes the read, because it starts when the brief starts.
        spent, cap = _brief_money()
        if cap > 0 and spent >= cap:
            _say(feed, stage="round", round=round_no, state="ai_budget_reached",
                 spent_usd=round(spent, 4), cap_usd=cap)
            return {"state": "ai_budget_reached", "contract": contract, "rounds": round_no - 1, "feed": feed,
                    "result": last, "measured": measured, "views": contract_check.views(measured or {}),
                    "recipe": recipe if "recipe" in locals() else None, "code_path": used_code,
                    "code_reason": code_reason, "spent_usd": round(spent, 4), "cap_usd": cap,
                    "error": (f"this brief has spent about ${spent:.2f} of its ${cap:.2f} AI budget; it stopped "
                              "there instead of spending more")}
        # The job's own limit (Part 3 of 10 Dec 2026): a round is not started when the 15 minutes are gone.
        if time.monotonic() - started > limit:
            remaining = [r.get("id") for r in (last or {}).get("failed") or []]
            _say(feed, stage="round", round=round_no, state="job_timeout", limit_s=limit, remaining=remaining)
            return {"state": "not_finished", "contract": contract, "rounds": round_no - 1, "feed": feed,
                    "result": last, "measured": measured, "views": contract_check.views(measured or {}),
                    "recipe": recipe if "recipe" in locals() else None, "code_path": used_code,
                    "code_reason": code_reason, "limit_s": limit, "remaining": remaining,
                    "error": f"the job passed its {limit:g} s limit at round {round_no}; "
                             f"still open: {', '.join(map(str, remaining)) or 'nothing listed'}"}
        if ask_code is not None and not used_code and round_no >= 3:
            # Part 3: the feature tree has had two rounds on this part and the judge rejected both, so this round is
            # a code part. The reason is recorded and shown; the code is measured and judged by the same contract.
            import llm
            prov = provider or (llm.provider_order() or ["claude"])[0]
            used_code = True
            code_reason = (f"two feature recipe rounds on this part failed the contract, so round {round_no} is "
                           "written as replicad code (Part 3, 7 Dec 2026)")
            if getattr(ask_code, "default", False):
                ask_code = default_ask_code(provider, hard=True)
            _say(feed, stage="recipe", round=round_no, state="escalated", path="code",
                 model=llm.design_model(prov, hard=True), why=code_reason)
        elif round_no == 3 and getattr(ask_recipe, "default", False) and not getattr(ask_recipe, "hard", False):
            # K6 (7 Dec 2026): two rounds on the same part have now been rejected by the judge, so the next recipe is
            # written by the hard design model. A writer a test injected is never swapped, and the feed says so.
            import llm
            prov = provider or (llm.provider_order() or ["claude"])[0]
            ask_recipe = default_ask_recipe(provider, hard=True)
            _say(feed, stage="recipe", round=round_no, state="escalated",
                 model=llm.design_model(prov, hard=True),
                 why="the judge rejected this part twice; the hard design model writes the next recipe")
        payload = {"round": round_no, "contract": contract, "capabilities": caps, "schema": schema,
                   "measured": measured, "feedback": (feedback_block(round_no - 1, last, measured)
                                                     if last else None),
                   "tried": sorted(tried), "views": (measured or {}).get("png") or {}}
        if used_code:
            try:
                answer = _ask_limited(lambda: ask_code(payload), f"code round {round_no}", feed) if ask_code else None
            except Exception as e:                 # noqa: BLE001 - a timeout is a job state, not a crash
                import llm
                if not isinstance(e, llm.LLMTimeout):
                    raise
                return _ai_timeout(contract, round_no, feed, measured, last, e, True, code_reason)
            verdict = rfc.validate_code(answer or {}, contract)
            if verdict["state"] != "ok":
                code_rejects += 1
                why = "; ".join(str(e) for e in verdict.get("errors") or [])[:400]
                _say(feed, stage="round", round=round_no, state="rejected", why=why)
                last = {"verdict": "rejected", "failed": [], "unchecked": [],
                        "items": [{"id": "-", "kind": "code", "quote": why,
                                   "reason": "the code answer was rejected"}]}
                if code_rejects >= 2:
                    # Two code answers the checker refused will not become one it accepts by asking again: say what
                    # was wrong and stop, instead of burning ten more rounds (and the budget) on the same refusal.
                    return {"state": "needs_feature", "contract": contract, "rounds": round_no, "feed": feed,
                            "result": None, "measured": None, "views": None, "recipe": None,
                            "code_path": True, "code_reason": code_reason, "needs_feature": "code path",
                            "error": f"the code answer was rejected twice: {why}"}
                continue
            try:
                measured = build({"code": (answer or {}).get("code"),
                                  "params": {k: v["value"] for k, v in (answer or {}).get("params", {}).items()
                                             if isinstance(v, dict)}}, {}, list(VIEWS))
            except Exception as e:
                measured = {"state": "failed", "error": f"the code part could not be built ({str(e)[:200]})"}
            if str((measured or {}).get("state")) == "failed":
                # No runner, or a code part that did not run, is said plainly: `needs_feature` with the reason, never
                # a silent fall back to the feature tree and never a design that was not built.
                why = str((measured or {}).get("error") or "the code path could not run")[:400]
                _say(feed, stage="round", round=round_no, state="needs_feature", why=why)
                return {"state": "needs_feature", "contract": contract, "rounds": round_no, "feed": feed,
                        "result": None, "measured": None, "views": None, "recipe": None,
                        "code_path": True, "code_reason": code_reason, "needs_feature": "code path",
                        "error": why}
            recipe = {"steps": [], "material": material, "process": process, "code": True,
                      "why": (answer or {}).get("why")}
            merged, assumed_rejected = contract_assumed.merge(contract, recipe)
            _say(feed, stage="round", round=round_no, state="built", path="code",
                 why=recipe.get("why"))
            if record_gaps:
                # A live run names the feature that made code necessary, in the one document that chooses the next
                # Studio feature (Part 3 of 7 Dec 2026). A test's injected answer never writes the repo.
                try:
                    import feature_gaps
                    feature_gaps.record_answer(answer or {}, part=str(contract.get("brief_text") or "")[:80])
                except Exception:
                    pass
        else:
            try:
                recipe = rfc.with_contract_words(
                    _ask_limited(lambda: ask_recipe(payload), f"recipe round {round_no}", feed)
                    if ask_recipe else None, contract)
            except Exception as e:                 # noqa: BLE001 - a timeout is a job state, not a crash
                import llm
                if not isinstance(e, llm.LLMTimeout):
                    raise
                return _ai_timeout(contract, round_no, feed, measured, last, e, False, code_reason)
            # P4 of 12 Dec 2026: the recipe's own `assumed` rows are merged into the contract before it is judged,
            # so a step may name one in `satisfies` (s2 round 2 named `a1` and was refused). The merge's own
            # rejections are the next thing said, with the row and the reason.
            merged, assumed_rejected = (contract, []) if measured_override else contract_assumed.merge(contract, recipe)
            if assumed_rejected:
                why = "; ".join(str(r.get("why") or "") for r in assumed_rejected)[:400]
                _say(feed, stage="round", round=round_no, state="rejected", why=why)
                last = {"verdict": "rejected", "failed": [], "unchecked": [], "items": [
                    {"id": "-", "kind": "recipe", "quote": why,
                     "reason": "an assumed row is not a contract row"}]}
                stop = _refused(why, round_no, recipe)
                if stop:
                    return stop
                continue
            verdict = ({"state": "ok", "why": None} if measured_override
                       else rfc.validate(recipe or {}, merged, caps, assumed=recipe.get("assumed")))
            if verdict["state"] == "unsupported":
                need = sorted({str(r.get("type")) for r in verdict.get("unsupported") or [] if r.get("type")})
                if ask_code is None:
                    # No code writer is configured, so this part cannot be made at all: say which feature is missing
                    # instead of trying the same impossible recipe for twelve rounds.
                    _say(feed, stage="round", round=round_no, state="needs_feature", features=need)
                    return {"state": "needs_feature", "contract": contract, "rounds": round_no, "feed": feed,
                            "result": None, "measured": measured, "views": None, "recipe": None,
                            "needs_feature": ", ".join(need) or "an operation outside the feature tree",
                            "error": "the feature tree has no operation for this part and no code writer is "
                                     "configured: " + (", ".join(need) or "unknown operation")}
                used_code, code_reason = True, verdict.get("why")
                _say(feed, stage="round", round=round_no, state="unsupported", why=code_reason)
                continue
            if verdict["state"] != "ok":
                why = str(verdict.get("why") or "")
                _say(feed, stage="round", round=round_no, state="rejected", why=why)
                last = {"verdict": "rejected", "failed": [], "unchecked": [], "items": [
                    {"id": "-", "kind": "recipe", "quote": why,
                     "reason": "the recipe was rejected before a build"}]}
                stop = _refused(why, round_no, recipe)
                if stop:
                    return stop
                continue
            # S1 (B.4): every size in the steps is a contract number, an `assumed` row, or arithmetic the recipe
            # states in `derived`. A recipe with a number nobody can source is refused before a build is spent.
            import recipe_numbers
            orphan = [] if measured_override else recipe_numbers.orphans(recipe, contract)
            if orphan:
                why = recipe_numbers.feedback(orphan)
                _say(feed, stage="round", round=round_no, state="rejected", why=why)
                last = {"verdict": "rejected", "failed": [], "unchecked": [], "items": [
                    {"id": "-", "kind": "recipe", "quote": why,
                     "reason": "a size in the recipe has no source"}]}
                stop = _refused(why, round_no, recipe)
                if stop:
                    return stop
                continue
            h = _hash(recipe.get("steps"))
            if h in tried:
                # Part 2 of 7 Dec 2026: an identical recipe is refused before a build is spent, and still counts as
                # a round. The writer is told which round it is copying, so "try again" is not the only feedback.
                why = f"round {round_no} is the same recipe as round {tried[h]}; use another way"
                _say(feed, stage="round", round=round_no, state="rejected", why=why, same_as=tried[h])
                last = {"verdict": "rejected", "failed": [], "unchecked": [], "items": [
                    {"id": "-", "kind": "recipe", "quote": why,
                     "reason": "every round has to be a different way of making the part (rule 11)"}]}
                stop = _refused(why, round_no, recipe)
                if stop:
                    return stop
                continue
            tried[h] = round_no
            # S3-1 of 15 Dec 2026: deterministic sanity before the kernel. A feature larger than its parent
            # (or a negative wall / through pocket) is a conflict before a build is spent; the numbers are never edited.
            pre_rows = [] if measured_override else sanity_bridge.rows(
                "pre", recipe=recipe, measured=measured or {},
                brief=str((merged or contract).get("brief_text") or ""), contract=merged or contract)
            pre_block = [r for r in pre_rows if r.get("state") in ("conflict", "fail")]
            if pre_block:
                why = "; ".join(str(r.get("reason") or r.get("check") or "") for r in pre_block)[:400]
                counts = {}
                for r in pre_rows:
                    counts[r.get("state")] = counts.get(r.get("state"), 0) + 1
                result = {"verdict": "conflict" if any(r.get("state") == "conflict" for r in pre_block) else "fail",
                          "done": False, "items": pre_rows, "sanity": pre_rows, "counts": counts,
                          "failed": [r for r in pre_rows if r.get("state") in ("conflict", "fail")],
                          "unchecked": [r for r in pre_rows if r.get("state") == "not_checked"]}
                # C9: pre-build stops at once only when every bad row belongs to the engineer (given inputs).
                # Any brain-owned row becomes feedback for the next round, without building the kernel.
                all_engineer = all(r.get("repairable_by") == "engineer" for r in pre_block)
                if all_engineer:
                    _say(feed, stage="sanity", round=round_no, state="conflict", why=why,
                         failed=[r.get("id") for r in pre_block], repairable_by="engineer")
                    return {"state": "conflict", "contract": merged or contract, "rounds": round_no, "feed": feed,
                            "result": result, "measured": measured, "views": contract_check.views(measured or {}),
                            "recipe": recipe, "code_path": used_code, "code_reason": code_reason,
                            "conflicts": [{"id": r.get("id"), "reason": r.get("reason")} for r in pre_block],
                            "error": why}
                sig = tuple(sorted((str(r.get("id")), str(r.get("state")), str(r.get("measured")),
                                    str(r.get("reason"))) for r in pre_block))
                _say(feed, stage="sanity", round=round_no, state="brain_retry", why=why,
                     failed=[r.get("id") for r in pre_block], repairable_by="brain",
                     inputs=[r.get("inputs") for r in pre_block])
                if sig and sig == prev_sanity_sig:
                    rem = [r.get("id") for r in pre_block]
                    _say(feed, stage="round", round=round_no, state="repeated",
                         why="the same violation came back twice", remaining=rem)
                    return {"state": "not_finished", "contract": merged or contract, "rounds": round_no, "feed": feed,
                            "result": result, "measured": measured, "views": contract_check.views(measured or {}),
                            "recipe": recipe, "code_path": used_code, "code_reason": code_reason,
                            "remaining": rem, "stopped": "same_violation_twice",
                            "error": "the same sanity violation came back twice; stopping honestly: " + ", ".join(map(str, rem))}
                prev_sanity_sig = sig
                last = result
                continue
            try:
                # the worker's own spelling (see `recipe_from_claude.worker_steps`): a name difference is not a
                # failed design
                if measured_override:
                    import copy as _copy
                    measured = _copy.deepcopy(measured_override)
                else:
                    measured = _build_with_dfm(build, rfc.worker_steps(recipe["steps"]), VIEWS, dfm_req)
            except Exception as e:
                _say(feed, stage="round", round=round_no, state="build_failed", error=str(e)[:300])
                last = {"verdict": "build_failed", "failed": [], "unchecked": [], "items": [
                    {"id": "-", "kind": "build", "quote": str(e)[:200], "reason": "the kernel refused the recipe"}]}
                continue
            recipe = {**recipe, "material": recipe.get("material") or material, "process": recipe.get("process") or process}
            _say(feed, stage="round", round=round_no, state="built", path="features",
                 steps=len(recipe.get("steps") or []), approach=recipe.get("approach"))

        # B.2 of 11 Dec 2026: the recipe's own choices are rows of the contract before anything is judged, so a
        # brief with no sizes ("bikin braket") is measured on the sizes the recipe really used. The merge happens
        # before the build (S1); a red keyway row is still listed here.
        result = contract_check.check(merged, measured or {}, recipe)
        # Phase 2 of 12 Dec 2026: every rule the worker judged becomes a row of this round, and a failed rule makes
        # the round red; a rule nobody could judge is `not_checked` and does not decide `done`.
        result = design_dfm.attach(result, measured or {}, merged,
                                   request_sent=not used_code and not measured_override)
        if dfm_req:
            _say(feed, stage="dfm", round=round_no, state=(result.get("dfm") or {}).get("state"),
                 process=(result.get("dfm") or {}).get("process"),
                 failed=[r.get("id") for r in (result.get("dfm") or {}).get("failed") or []])
        _add_assumed_rejections(result, assumed_rejected)
        # S3-1 of 15 Dec 2026: deterministic sanity after the build, from the kernel measurement. Warning rows
        # are shown but do not block done; a conflict/fail sanity row blocks done and makes the verdict red.
        post_rows = sanity_bridge.rows("post", recipe=recipe, measured=measured or {},
                                       brief=str((merged or contract).get("brief_text") or ""),
                                       contract=merged or contract)
        _attach_sanity(result, post_rows)
        # S3-3 of 15 Dec 2026: a red row whose origin is the engineer (given, or a standard/catalog named in the
        # brief) is a conflict at once: the brain never edits a given number (Session A brief 3 unchanged).
        # C9: the post-build engineer conflict applies to sanity rows (the deterministic judge).
        # Contract rows red from a wrong fake/flat build keep the S3-3 retry loop so Session 1-2 tests stay green.
        engineer_rows = [r for r in (result.get("failed") or [])
                         if r.get("kind") == "sanity" and r.get("repairable_by") == "engineer"]
        if engineer_rows:
            why = "; ".join(str(r.get("reason") or r.get("id")) for r in engineer_rows)[:400]
            result["verdict"] = "conflict"
            result["done"] = False
            _say(feed, stage="conflict", round=round_no, state="conflict", why=why,
                 conflicts=[{"id": r.get("id"), "reason": r.get("reason")} for r in engineer_rows])
            return {"state": "conflict", "contract": contract, "rounds": round_no, "feed": feed,
                    "result": result, "measured": measured,
                    "views": contract_check.views(measured or {}, worker_alive=(measured or {}).get("state") != "failed"),
                    "recipe": recipe, "code_path": used_code, "code_reason": code_reason,
                    "conflicts": [{"id": r.get("id"), "reason": r.get("reason")} for r in engineer_rows],
                    "error": why}
        # S3-3: the brain gets one chance per distinct violation. If the same red rows come back a second time,
        # stop honestly instead of burning rounds on the same answer.
        # S3-3: only the same sanity violation twice stops early; old contract-only rounds keep their own loop.
        san_bad = [r for r in (result.get("failed") or []) if r.get("kind") == "sanity"]
        sig = tuple(sorted((str(r.get("id")), str(r.get("state")), str(r.get("measured")),
                            str(r.get("reason"))) for r in san_bad))
        if sig and sig == prev_red_sig:
            rem = [r.get("id") for r in (result.get("failed") or [])]
            _say(feed, stage="round", round=round_no, state="repeated", why="the same violation came back twice",
                 remaining=rem)
            return {"state": "not_finished", "contract": contract, "rounds": round_no, "feed": feed,
                    "result": result, "measured": measured,
                    "views": contract_check.views(measured or {}, worker_alive=(measured or {}).get("state") != "failed"),
                    "recipe": recipe, "code_path": used_code, "code_reason": code_reason,
                    "error": "the same violation came back twice; stopping honestly: " + ", ".join(map(str, rem)),
                    "remaining": rem, "stopped": "same_violation_twice"}
        prev_red_sig = sig
        views = contract_check.views(measured or {}, worker_alive=(measured or {}).get("state") != "failed")
        _say(feed, stage="check", round=round_no, verdict=result["verdict"], done=result["done"],
             failed=[r.get("id") for r in result.get("failed") or []],
             unchecked=[r.get("id") for r in result.get("unchecked") or []], views=views.get("state"))
        # L3 of 15 Dec 2026: assumed thickness and radius are tried at the ends of their range by rebuilding
        # with that one number changed and re-running the same check. A verdict that moves in the range is
        # `needs_input`; a verdict that holds keeps the assumption and records the range. Probe attempts are
        # capped at two per assumed row per job.
        sens = ({"state": "skipped"} if measured_override else geometry_sensitivity.analyse(
            contract=contract, merged=merged, recipe=recipe, result=result, measured=measured or {},
            build=build, views=VIEWS, tries=sens_tries))
        if sens.get("state") == "needs_input":
            question = str(sens.get("question") or "an assumed geometry value decides the result")
            _say(feed, stage="sensitivity", round=round_no, state="needs_input", why=question)
            return {"state": "needs_input", "contract": sens["contract"], "rounds": round_no, "feed": feed,
                    "result": sens["result"], "measured": measured, "views": views,
                    "recipe": sens["recipe"], "code_path": used_code, "code_reason": code_reason,
                    "question": question,
                    "questions": [{"k": "needs_input", "kind": "needs_input", "reason_code": "needs_input",
                                   "question": question,
                                   "values": [{"id": sens["sensitivity"].get("row")}],
                                   "free_text": True}],
                    "sensitivity": sens.get("sensitivity"), "error": question}
        contract = sens.get("contract", contract)
        recipe = sens.get("recipe", recipe)
        result = sens.get("result", result)
        last = result
        if result["done"]:
            return {"state": "done", "contract": contract, "rounds": round_no, "feed": feed, "result": result,
                    "measured": measured, "views": views, "recipe": recipe, "code_path": used_code,
                    "code_reason": code_reason}
        # An item nobody can measure will not become measurable by rebuilding: say so instead of burning rounds.
        # P5 of 12 Dec 2026: this is not a design failure, so it never reaches the escalated model either.
        if result.get("failed") == [] and result.get("unchecked"):
            why = "no check can measure these items yet: " + ", ".join(str(r.get("id")) for r in result["unchecked"])
            _say(feed, stage="round", round=round_no, state="not_fixable", why=why)
            return {"state": "not_finished", "contract": contract, "rounds": round_no, "feed": feed,
                    "result": result, "measured": measured, "views": views, "recipe": recipe,
                    "code_path": used_code, "code_reason": code_reason, "not_fixable": True,
                    "error": f"the recipe cannot fix this: {why}",
                    "remaining": [r.get("id") for r in result["unchecked"]]}

    remaining = [r.get("id") for r in (last or {}).get("failed") or []]
    return {"state": "not_finished", "contract": contract, "rounds": rounds, "feed": feed, "result": last,
            "measured": measured, "views": contract_check.views(measured or {}), "recipe": recipe
            if 'recipe' in locals() else None, "code_path": used_code, "code_reason": code_reason,
            "error": f"{rounds} rounds done and these items are still red: {', '.join(map(str, remaining))}",
            "remaining": remaining}


def _ai_timeout(contract, round_no, feed, measured, last, err, on_code, code_reason) -> dict:
    """The honest answer when Claude passes its 90 s limit: `ai_timeout`, with the stage and the open items."""
    import llm
    stage = getattr(err, "stage", None) or ("code" if on_code else "recipe")
    remaining = [r.get("id") for r in (last or {}).get("failed") or []]
    _say(feed, stage="round", round=round_no, state="ai_timeout", why=str(err)[:300], stage_name=stage)
    return {"state": "ai_timeout", "contract": contract, "rounds": max(0, round_no - 1), "feed": feed,
            "result": last, "measured": measured, "views": contract_check.views(measured or {}),
            "recipe": None, "code_path": on_code, "code_reason": code_reason,
            "stage": stage, "remaining": remaining,
            "error": f"Claude did not answer within {llm.ai_call_timeout_s():g} s at {stage}; "
                     f"IDRIS stopped there and did not retry a call that used its whole limit"}


def run_variants(brief_text: str, *, count: int = 5, provider=None, ask_read=None, ask_recipe=None,
                 build=None, capabilities=None, schema: dict | None = None, process=None, material=None,
                 feed=None, decision: dict | None = None) -> dict:
    """Rule 10's previews on the new path: `count` different designs of one brief, each built, previewed and judged.

    The read happens once, so every design answers the same locked contract. A repeated recipe is refused, each
    design is built and measured by the worker, and the first one whose every contract item passes is the selected
    design. The others are still returned with their own measurement and preview, because the engineer chooses from
    pictures; none of them is called done unless its own measurement says so.
    """
    build = build or default_build
    schema = schema if isinstance(schema, dict) and schema else capabilities_schema()
    caps = list(capabilities or default_capabilities(schema))
    feed = feed if isinstance(feed, list) else []
    ask_recipe = ask_recipe or default_ask_recipe(provider)     # the five designs are written by the design model
    _begin_brief()                    # S3 of 11 Dec 2026: this brief's own money counter starts here
    spent = _ai_budget_spent() if (ask_read is None and provider is None) else None
    if spent:
        _say(feed, stage="read", state="ai_budget_reached", error=spent)
        return {"state": "ai_budget_reached", "contract": None, "error": spent, "variants": [], "feed": feed}
    read = read_contract.read(brief_text, provider=provider, ask=_limited_ask(ask_read, "read"))
    _say(feed, stage="read", state=read.get("state"), calls=read.get("calls"),
         error=read.get("error"))
    if read.get("state") != "locked":
        state = str(read.get("state") or "read_failed")
        return {"state": "ai_unavailable" if state == "ai_unavailable" else
                "ai_timeout" if state == "ai_timeout" else "read_failed",
                "contract": read.get("contract"), "error": read.get("error"), "variants": [], "feed": feed,
                "stage": read.get("stage") or "read"}
    contract = read["contract"]
    if decision:
        import contract_decision
        contract = contract_decision.apply(contract, decision)
    if contract.get("conflicts"):
        _say(feed, stage="conflict", conflicts=contract["conflicts"])
        return {"state": "conflict", "contract": contract, "variants": [], "feed": feed,
                "conflicts": contract["conflicts"],
                "error": "the brief states two numbers that cannot both hold; no build can make them both true"}

    rows, tried, selected = [], set(), None
    for i in range(1, max(1, int(count)) + 1):
        payload = {"round": 1, "variant": i, "contract": contract, "capabilities": caps, "schema": schema,
                   "measured": None,
                   "feedback": (None if i == 1 else
                                f"This is design {i} of {count}: a different approach from the earlier ones."),
                   "tried": sorted(tried), "views": {}}
        try:
            recipe = rfc.with_contract_words(
                _ask_limited(lambda: ask_recipe(payload), f"variant {i}", feed) if ask_recipe else None, contract)
        except Exception as e:                     # noqa: BLE001 - a timeout ends the job honestly
            import llm
            if not isinstance(e, llm.LLMTimeout):
                raise
            _say(feed, stage="variant", variant=i, state="ai_timeout", why=str(e)[:300])
            return {"state": "ai_timeout", "contract": contract, "variants": rows, "feed": feed,
                    "stage": getattr(e, "stage", None) or f"variant {i}", "selected": selected,
                    "error": f"Claude did not answer for design {i} within {llm.ai_call_timeout_s():g} s; "
                             f"the job stopped there instead of spinning"}
        # P4 of 12 Dec 2026: merged first, then judged, so a step may name the recipe's own `assumed` row.
        merged, assumed_rejected = contract_assumed.merge(contract, recipe)
        if assumed_rejected:
            why = "; ".join(str(r.get("why") or "") for r in assumed_rejected)[:400]
            _say(feed, stage="variant", variant=i, state="rejected", why=why)
            rows.append({"variant": i, "recipe": recipe, "state": "rejected", "measured": None, "result": None,
                         "error": why, "preview": {"state": "unavailable",
                                                     "reason": "an assumed row is not a contract row"}})
            continue
        verdict = rfc.validate(recipe or {}, merged, caps, assumed=recipe.get("assumed"))
        if verdict["state"] != "ok":
            _say(feed, stage="variant", variant=i, state="rejected", why=verdict.get("why"))
            rows.append({"variant": i, "recipe": recipe, "state": "rejected", "measured": None, "result": None,
                         "error": verdict.get("why"),
                         "preview": {"state": "unavailable",
                                     "reason": "the recipe was rejected before a build"}})
            continue
        import recipe_numbers
        orphan = recipe_numbers.orphans(recipe, contract)
        if orphan:
            why = recipe_numbers.feedback(orphan)
            _say(feed, stage="variant", variant=i, state="rejected", why=why)
            rows.append({"variant": i, "recipe": recipe, "state": "rejected", "measured": None, "result": None,
                         "error": why, "preview": {"state": "unavailable",
                                                     "reason": "a size in the recipe has no source"}})
            continue
        h = _hash(recipe.get("steps"))
        if h in tried:
            _say(feed, stage="variant", variant=i, state="rejected", why="the same recipe again")
            rows.append({"variant": i, "recipe": recipe, "state": "rejected", "measured": None, "result": None,
                         "error": "the same recipe again",
                         "preview": {"state": "unavailable", "reason": "the same recipe again"}})
            continue
        tried.add(h)
        try:
            measured = _build_with_dfm(build, recipe["steps"], VIEWS, design_dfm.request(merged))
        except Exception as e:
            _say(feed, stage="variant", variant=i, state="build_failed", error=str(e)[:300])
            rows.append({"variant": i, "recipe": recipe, "state": "build_failed", "measured": None, "result": None,
                         "error": str(e)[:300],
                         "preview": {"state": "unavailable", "reason": "the kernel refused the recipe"}})
            continue
        recipe = {**recipe, "material": recipe.get("material") or material,
                  "process": recipe.get("process") or process}
        result = contract_check.check(merged, measured or {}, recipe)
        # Phase 2 of 12 Dec 2026: each of the five designs is judged with the DFM rule the brief's process names.
        result = design_dfm.attach(result, measured or {}, merged)
        _add_assumed_rejections(result, assumed_rejected)
        png = (measured or {}).get("png") or {}
        rows.append({"variant": i, "recipe": recipe, "state": "done" if result.get("done") else "not_finished",
                     "measured": measured, "result": result,
                     "preview": {"state": "ok" if png.get("iso") else "unavailable",
                                 "reason": None if png.get("iso") else "the worker supplied no view"}})
        _say(feed, stage="variant", variant=i, state=rows[-1]["state"], done=result.get("done"),
             failed=[r.get("id") for r in result.get("failed") or []])
        if result.get("done") and selected is None:
            selected = i
    built = [v for v in rows if v.get("measured")]
    state = "done" if selected is not None else ("not_finished" if built else "read_failed")
    if selected is None:                # Sentry (no-op without DSN): a design job that ended with no design
        import observe
        observe.message(f"design job ended without a design: {state}, {len(rows)} variant(s), {len(built)} built")
    return {"state": state, "contract": contract, "variants": rows, "selected": selected, "count": len(rows),
            "feed": feed,
            "error": None if selected is not None else f"none of the {len(rows)} designs passed every contract item"}


def default_assembly_check(parts: list[dict]) -> dict:
    """The worker's `POST /assembly`: the volume of two parts' intersection, the gaps, the interface axes.

    A worker that is not configured, or cannot be reached, is not a pass: the check comes back `ok: false` with
    the reason, so an assembly is never called done without having been checked.
    """
    try:
        import cad_worker_client
        return cad_worker_client.assembly(parts)
    except Exception as e:
        return {"ok": False, "clashes": [], "gaps": [], "axes": [], "checked": False,
                "reason": f"the assembly check could not run ({str(e)[:200]})"}


def is_assembly(contract: dict) -> bool:
    """True when the locked contract names two parts or more, which is what makes the brief an assembly."""
    parts, _loose = assembly_contract.parts_of(contract or {})
    return len(parts) >= 2


# Bagian 2 of 9 Dec 2026: a gear in an assembly arrives with no size of its own (S1: "a gear wheel and a
# matching housing box 120x80x60"). Every size is then an IDRIS assumption with a source, and the sizes are chosen
# so the gear fits inside the 120 x 80 x 60 housing with more than the 3 mm clearance (module 2, 30 teeth -> tip 64).
GEAR_ASSUMED = (
    {"suffix": "teeth", "kind": "count", "value": 30, "value_mm": None, "target": "gear teeth",
     "quote": "assumed", "label": "assumed",
     "source": "ISO 54: module 2 with 30 teeth gives a tip diameter of 2 x (30 + 2) = 64 mm; chosen so a O64 gear "
               "fits inside the 120 x 80 x 60 housing with more than the 3 mm assembly clearance"},
    {"suffix": "tip", "kind": "dimension", "value": 64, "value_mm": 64, "target": "gear tip diameter",
     "quote": "assumed", "label": "assumed", "source": "ISO 54: tip diameter = module x (teeth + 2) = 2 x 32"},
    {"suffix": "face", "kind": "dimension", "value": 20, "value_mm": 20, "target": "gear face width",
     "quote": "assumed", "label": "assumed",
     "source": "IDRIS's own choice: a 20 mm face keeps the gear's box 64 x 64 x 20 inside the housing with "
               "clearance on every side"},
)


def assumed_part_items(part: dict) -> list[dict]:
    """The labelled assumptions a part needs when the brief gives none of its sizes."""
    name = str((part or {}).get("name") or "")
    items = list((part or {}).get("items") or [])
    if "gear" not in name.lower():
        return []
    words = " ".join(str(i) for i in items).lower()
    sizes = [v for v in (part.get("sizes") or []) if v is not None]
    if "teeth" in words or sizes:
        return []
    return [dict(row, id=f"{name}-{row['suffix']}", assumed=True) for row in GEAR_ASSUMED]


def part_contract(contract: dict, part: dict) -> dict:
    """The contract's items that belong to one part, with everything else about the contract kept."""
    ids = {str(i) for i in part.get("items") or []}
    out = {k: v for k, v in (contract or {}).items() if k not in ("items", "conflicts")}
    out["items"] = [i for i in (contract or {}).get("items") or [] if str(i.get("id")) in ids]
    out["items"] += assumed_part_items(part)
    out["conflicts"] = [c for c in (contract or {}).get("conflicts") or []
                        if ids & {str(x) for x in c.get("items") or []}]
    return out


def run_assembly(contract: dict, *, parts: list[dict], assembly_check=None, provider=None, ask_recipe=None,
                 ask_code=None, build=None, capabilities=None, schema: dict | None = None, process=None,
                 material=None, rounds: int = MAX_ROUNDS, feed: list | None = None,
                 record_gaps: bool = False) -> dict:
    """An assembly, through the same judge: each part is designed and judged, then the parts are checked together.

    `assembly_contract.run` owns what is an assembly's own work: the interfaces (a size two parts must share), and
    the rule that only the part that is wrong is designed again. This function supplies the part runner - the
    pipeline above, on that part's own items - and the worker's assembly check.
    """
    feed = feed if isinstance(feed, list) else []
    build = build or default_build
    schema = schema if isinstance(schema, dict) and schema else capabilities_schema()
    caps = list(capabilities or default_capabilities(schema))
    per_part: dict = {}

    def run_part(part: dict, feedback=None, attempt: int = 1) -> dict:
        sub = part_contract(contract, part)
        _say(feed, stage="part", part=part.get("name"), attempt=attempt, items=len(sub.get("items") or []),
             why=feedback)
        out = _run_part(sub, ask_recipe=ask_recipe, ask_code=ask_code, build=build, capabilities=caps,
                        schema=schema, provider=provider, record_gaps=record_gaps,
                        process=process, material=material, rounds=rounds, feed=feed)
        per_part[part.get("name")] = out
        return {"state": out.get("state"), "measured": out.get("measured"),
                "steps": (out.get("recipe") or {}).get("steps") or [],
                "error": out.get("error"), "result": out.get("result"), "recipe": out.get("recipe"),
                "views": out.get("views"), "rounds": out.get("rounds")}

    check = assembly_check if assembly_check is not None else default_assembly_check
    got = assembly_contract.run(contract, run_part=run_part, assembly_check=check, feed=feed)
    state = got["state"] if got.get("state") in ("done", "not_finished") else "not_finished"
    rounds_used = max([(per_part.get(name) or {}).get("rounds") or 0 for name in per_part] or [0])
    unfinished = [p["name"] for p in got.get("part_list") or []
                  if ((got.get("parts") or {}).get(p["name"]) or {}).get("state") != "done"]
    _say(feed, stage="assembly", state=state, parts=len(got.get("part_list") or []),
         interfaces=len(got.get("interfaces") or []), repeated=got.get("repeated"),
         assembly=(got.get("assembly") or {}).get("reason"))
    return {"state": state, "assembly": True, "contract": contract, "parts": got.get("parts") or {},
            "part_list": got.get("part_list") or [], "interfaces": got.get("interfaces") or [],
            "checks_assembly": got.get("assembly"), "repeated": got.get("repeated") or [],
            "rounds": rounds_used, "feed": feed, "result": None, "measured": None, "views": None,
            "recipe": None, "code_path": False, "error": got.get("reason"), "remaining": unfinished}
