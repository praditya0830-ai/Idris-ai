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

import hashlib
import json

import contract_check
import recipe_from_claude as rfc
import read_contract

MAX_ROUNDS = 12
VIEWS = ("iso", "top", "front", "right")


def _hash(steps) -> str:
    return hashlib.sha256(json.dumps(steps, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _say(feed, **row) -> None:
    if isinstance(feed, list):
        feed.append(row)


def default_build(steps, sections=None, render=None) -> dict:
    """The real worker, through the solver's own client."""
    import cad_worker_client
    return cad_worker_client.build(steps, sections=sections, render=render)


def default_capabilities() -> list[str]:
    return list(rfc.DEFAULT_CAPABILITIES)


def _images(payload: dict) -> list:
    return [{"mime": "image/png", "data": b64} for b64 in (payload.get("views") or {}).values() if b64]


def default_ask_recipe(provider=None):
    """Claude writes the recipe, with the four views attached when the last round had them (rule 9, rule 11)."""
    import llm

    def ask(payload: dict):
        contract = payload.get("contract") or {}
        user = ("CAPABILITIES: " + ", ".join(payload.get("capabilities") or []) + "\n\n"
                + "CONTRACT: " + json.dumps(rfc.geometric_items(contract), ensure_ascii=False)[:14000]
                + "\n\n" + (payload.get("feedback") or "This is the first round."))
        images = _images(payload)
        if images:
            text, _ = llm.call_vision(provider, rfc.RECIPE_SYSTEM, user, images, max_tokens=16000, timeout=0,
                                      thinking="high")
        else:
            text, _ = llm.call_provider(provider, rfc.RECIPE_SYSTEM, user, max_tokens=16000, thinking="high")
        return llm.extract_json(text)
    return ask


def default_ask_code(provider=None):
    """Claude writes replicad code for the one part the feature tree cannot make (Part 2b)."""
    import llm

    def ask(payload: dict):
        contract = payload.get("contract") or {}
        user = ("CONTRACT: " + json.dumps(rfc.geometric_items(contract), ensure_ascii=False)[:14000]
                + "\n\n" + (payload.get("feedback") or "This is the first code round."))
        images = _images(payload)
        if images:
            text, _ = llm.call_vision(provider, rfc.CODE_SYSTEM, user, images, max_tokens=16000, timeout=0,
                                      thinking="high")
        else:
            text, _ = llm.call_provider(provider, rfc.CODE_SYSTEM, user, max_tokens=16000, thinking="high")
        return llm.extract_json(text)
    return ask


def feedback_block(round_no: int, result: dict, measured: dict | None) -> str:
    """What Claude is told after a red round: the failed items with their numbers, and what was measured."""
    lines = [f"Round {round_no} failed the contract. Fix exactly these, as a different recipe: "]
    for row in (result or {}).get("failed") or []:
        lines.append(f"- {row.get('id')} ({row.get('kind')}): the brief says {row.get('quote')!r}. "
                     f"The part measured {json.dumps(row.get('observed'), ensure_ascii=False)[:300]}. "
                     f"Why it is red: {row.get('reason')}")
    for row in (result or {}).get("unchecked") or []:
        lines.append(f"- {row.get('id')} ({row.get('kind')}): not checked yet - {row.get('reason')}")
    if measured:
        m = {k: measured.get(k) for k in ("bounds", "volume", "hole_counts", "bolt_circles") if measured.get(k) is not None}
        lines.append("Measured: " + json.dumps(m, ensure_ascii=False)[:800])
        views = contract_check.views(measured)
        if views.get("supplied"):
            lines.append("The four views are attached; look at them before choosing the next shape.")
    return "\n".join(lines)


def run(brief_text: str, *, provider=None, ask_read=None, ask_recipe=None, ask_code=None,
        build=None, capabilities=None, process=None, material=None, rounds: int = MAX_ROUNDS,
        feed: list | None = None) -> dict:
    """One part, from the brief to a judged result. -> {state, contract, rounds, result, measured, views, ...}.

    `state` is `done` only when every contract item passed. It is `not_finished` with the remaining items after
    `rounds`, `ai_unavailable` when Claude is not there, `read_failed` when the read produced no valid contract,
    or `conflict` when the brief itself states numbers that cannot both hold. It is never `done` by accident.
    """
    build = build or default_build
    caps = list(capabilities or default_capabilities())
    feed = feed if isinstance(feed, list) else []

    read = read_contract.read(brief_text, provider=provider, ask=ask_read)
    _say(feed, stage="read", state=read.get("state"), calls=read.get("calls"),
         error=read.get("error"))
    if read.get("state") != "locked":
        return {"state": "ai_unavailable" if read.get("state") == "ai_unavailable" else "read_failed",
                "contract": read.get("contract"), "error": read.get("error"), "feed": feed, "rounds": 0,
                "result": None, "measured": None, "views": None}
    contract = read["contract"]
    if contract.get("conflicts"):
        # Rule 11: a physical conflict is decided with a labelled, revertable change, or reported. This pipeline
        # reports it; it never deletes the number that does not fit.
        _say(feed, stage="conflict", conflicts=contract["conflicts"])
        return {"state": "conflict", "contract": contract, "rounds": 0, "feed": feed, "result": None,
                "measured": None, "views": None, "conflicts": contract["conflicts"],
                "error": "the brief states two numbers that cannot both hold; no build can make them both true"}

    tried, used_code, code_reason = set(), False, None
    last = None
    measured = None
    for round_no in range(1, max(1, int(rounds)) + 1):
        payload = {"round": round_no, "contract": contract, "capabilities": caps,
                   "measured": measured, "feedback": (feedback_block(round_no - 1, last, measured)
                                                     if last else None),
                   "tried": sorted(tried), "views": (measured or {}).get("png") or {}}
        if used_code:
            answer = ask_code(payload) if ask_code else None
            verdict = rfc.validate_code(answer or {}, contract)
            if verdict["state"] != "ok":
                _say(feed, stage="round", round=round_no, state="rejected", why=verdict.get("errors"))
                last = {"verdict": "rejected", "failed": [], "unchecked": [],
                        "items": [{"id": "-", "kind": "code", "quote": verdict.get("errors"),
                                   "reason": "the code answer was rejected"}]}
                continue
            try:
                measured = build({"code": (answer or {}).get("code"),
                                  "params": {k: v["value"] for k, v in (answer or {}).get("params", {}).items()
                                             if isinstance(v, dict)}},
                                 sections={}, render=list(VIEWS), code=True)
            except TypeError:
                measured = build({"code": (answer or {}).get("code"),
                                  "params": {k: v["value"] for k, v in (answer or {}).get("params", {}).items()
                                             if isinstance(v, dict)}}, {}, list(VIEWS))
            recipe = {"steps": [], "material": material, "process": process, "code": True,
                      "why": (answer or {}).get("why")}
            _say(feed, stage="round", round=round_no, state="built", path="code",
                 why=recipe.get("why"))
        else:
            recipe = ask_recipe(payload) if ask_recipe else None
            verdict = rfc.validate(recipe or {}, contract, caps)
            if verdict["state"] == "unsupported":
                used_code, code_reason = True, verdict.get("why")
                _say(feed, stage="round", round=round_no, state="unsupported", why=code_reason)
                continue
            if verdict["state"] != "ok":
                _say(feed, stage="round", round=round_no, state="rejected", why=verdict.get("why"))
                last = {"verdict": "rejected", "failed": [], "unchecked": [], "items": [
                    {"id": "-", "kind": "recipe", "quote": verdict.get("why"),
                     "reason": "the recipe was rejected before a build"}]}
                continue
            h = _hash(recipe.get("steps"))
            if h in tried:
                _say(feed, stage="round", round=round_no, state="rejected", why="the same recipe again")
                last = {"verdict": "rejected", "failed": [], "unchecked": [], "items": [
                    {"id": "-", "kind": "recipe", "quote": "the same recipe again",
                     "reason": "round 11 says a different way each round"}]}
                continue
            tried.add(h)
            try:
                measured = build(recipe["steps"], {}, list(VIEWS))
            except Exception as e:
                _say(feed, stage="round", round=round_no, state="build_failed", error=str(e)[:300])
                last = {"verdict": "build_failed", "failed": [], "unchecked": [], "items": [
                    {"id": "-", "kind": "build", "quote": str(e)[:200], "reason": "the kernel refused the recipe"}]}
                continue
            recipe = {**recipe, "material": recipe.get("material") or material, "process": recipe.get("process") or process}
            _say(feed, stage="round", round=round_no, state="built", path="features",
                 steps=len(recipe.get("steps") or []), approach=recipe.get("approach"))

        result = contract_check.check(contract, measured or {}, recipe)
        views = contract_check.views(measured or {}, worker_alive=(measured or {}).get("state") != "failed")
        _say(feed, stage="check", round=round_no, verdict=result["verdict"], done=result["done"],
             failed=[r.get("id") for r in result.get("failed") or []],
             unchecked=[r.get("id") for r in result.get("unchecked") or []], views=views.get("state"))
        last = result
        if result["done"]:
            return {"state": "done", "contract": contract, "rounds": round_no, "feed": feed, "result": result,
                    "measured": measured, "views": views, "recipe": recipe, "code_path": used_code,
                    "code_reason": code_reason}
        # An item nobody can measure will not become measurable by rebuilding: say so instead of burning rounds.
        if result.get("failed") == [] and result.get("unchecked"):
            return {"state": "not_finished", "contract": contract, "rounds": round_no, "feed": feed,
                    "result": result, "measured": measured, "views": views, "recipe": recipe,
                    "code_path": used_code, "code_reason": code_reason,
                    "error": "no check can measure these items yet: "
                             + ", ".join(str(r.get("id")) for r in result["unchecked"]),
                    "remaining": [r.get("id") for r in result["unchecked"]]}

    remaining = [r.get("id") for r in (last or {}).get("failed") or []]
    return {"state": "not_finished", "contract": contract, "rounds": rounds, "feed": feed, "result": last,
            "measured": measured, "views": contract_check.views(measured or {}), "recipe": recipe
            if 'recipe' in locals() else None, "code_path": used_code, "code_reason": code_reason,
            "error": f"{rounds} rounds done and these items are still red: {', '.join(map(str, remaining))}",
            "remaining": remaining}
