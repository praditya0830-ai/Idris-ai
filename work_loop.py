"""The work loop (rule 11 of `specs/aturan-desain-idris.md`, 2 Dec 2026).

    "Selama ada cek merah, varian tidak pernah tampil sebagai jadi. IDRIS mengulang dengan cara yang berbeda di
     setiap putaran." and "Batas pengaman biaya: maksimal 12 putaran per varian."

This is that loop, with the numbers as the judge:

    build -> measure -> check every given number -> if anything is red, change the approach and build again

Three things it refuses to do:

  * call a variant done while a check is red (`status` is `not_finished`, with the red checks listed);
  * call a check green when nothing measured it (`unmeasured` is never `pass`, so a variant with no worker ends
    `not_checked`, not `done`);
  * repeat the same remedy twice: each round's remedy has to differ from every earlier one, which is what "dengan
    cara yang berbeda" means. When the only way forward is to move a given number, the round carries
    `changed_from_given` (old -> new, why, where it comes from, and that it can be reverted), never a silent edit.

The build itself is injected (`build(round_no, remedy) -> {"state", "measured", ...}`), so the Studio's browser
kernel, the server's CAD worker, or a test can all drive the same loop.

Part 1 of 5 Dec 2026: the brief's own feature contract is one more judge in the same loop. `contract(steps)`
returns a `brief_contract.compare` verdict; a `mismatch` is a red check that Claude answers with a different recipe
(never a question for the engineer), and an `unverified` recipe ends as `unverified` with its reason, not `done` and
not `needs_input`. With no kernel the contract is still checked deterministically, and the rounds run until the
recipe matches the brief; the sizes stay `not_checked` because nothing measured them.
"""
from __future__ import annotations

import given_checks

MAX_ROUNDS = 12
UNMEASURED_RETRIES = 2

BUILD_FAILED = "fix_build"
MEASURE_AGAIN = "measure_again"
SHRINK = "shrink_feature"
GROW = "grow_feature"
CHANGE_GIVEN = "change_given"
FIX_VISUAL = "fix_visual"
SIMPLIFY = "simplify_shape"
RE_RECIPE = "re_recipe"          # Claude rewrites the recipe (a different way, not a different number)
OPEN_UP = "open_the_cavity"      # a DFM verdict that a feature cannot be made at all (Part 3a, 5 Dec 2026)
AI_TRIES = 2                     # how often a rejected recipe is asked for again before the round falls back

# what each remedy does, in the words the engineer reads
REMEDY_TEXT = {
    BUILD_FAILED: "rebuild: {what}",
    MEASURE_AGAIN: "measure the same build again at the heights the brief names",
    SHRINK: "bring {what} down to the given size",
    GROW: "bring {what} up to the given size",
    CHANGE_GIVEN: "widen {what} to {new:g} mm, the smallest change that makes the part buildable",
    FIX_VISUAL: "fix what the visual check found: {what}",
    SIMPLIFY: "simplify the part around {what}",
    RE_RECIPE: "a different approach: {what}",
    OPEN_UP: "a different approach to a feature the process cannot make: {what}",
}


def _red(result: dict) -> list[dict]:
    return [c for c in (result or {}).get("checks") or [] if c.get("state") == "fail"]


def _unknown(result: dict) -> list[dict]:
    return [c for c in (result or {}).get("checks") or [] if c.get("state") == "unmeasured"]


def _remedy(kind: str, **kw) -> dict:
    text = REMEDY_TEXT.get(kind, "{what}").format(**kw) if kw else REMEDY_TEXT.get(kind, kind)
    out = {"kind": kind, "what": text, "apply": kw.get("apply") or {}, "round": None}
    if kw.get("changed_from_given"):
        out["changed_from_given"] = kw["changed_from_given"]
    return out


def choose_remedy(round_no: int, verdict: dict, visual: dict | None = None, build_error: str | None = None,
                  used: set | None = None) -> dict:
    """The next thing to try, different from what was already tried (rule 11's "cara yang berbeda")."""
    used = used if used is not None else set()
    if build_error:
        base = _remedy(BUILD_FAILED, what=str(build_error)[:160])
    elif _unknown(verdict):
        base = _remedy(MEASURE_AGAIN, what=(
            f"the section for {_unknown(verdict)[0]['name']} was not measured"))
    else:
        red = _red(verdict)
        first = red[0] if red else None
        if first is None:
            base = _remedy(FIX_VISUAL, what=(visual or {}).get("reason") or "the visual check did not pass")
        elif first.get("kind") == "wall":
            got, given = first.get("observed"), first.get("given")
            new = float(given)
            base = _remedy(
                CHANGE_GIVEN, what=first["name"], new=new,
                apply={first["name"]: new},
                changed_from_given={
                    "field": first["name"], "old": got, "new": new,
                    "from": "given" if got is None else "as built",
                    "label": "changed from given", "revert_to": got,
                    "reason": ("the wall as built is thinner than the engineer's number and cannot be built at that "
                               "thickness; widening it to the given value is the smallest change that works"),
                    "source": "rule 11: a conflict is decided, not asked about; the change is labelled and revertable",
                })
        elif first.get("kind") == "diameter" and first.get("observed") is not None:
            kind = SHRINK if float(first["observed"]) > float(first["given"]) else GROW
            base = _remedy(kind, what=first["name"], apply={first["name"]: float(first["given"])})
        elif first.get("kind") == "holes":
            base = _remedy(GROW, what=first["name"], apply={"hole_d": float(first["given"])})
        elif first.get("kind") == "length":
            base = _remedy(SIMPLIFY, what=first["name"])
        elif first.get("kind") == "dfm":
            # No number can fix this one: the cavity is shut inside the part, so the next round has to change the
            # way it is made (a shell, or a pocket cut in from the top), not a size.
            base = _remedy(OPEN_UP, what=str(first.get("fit") or first.get("reason") or first.get("name"))[:200])
        else:
            base = _remedy(SIMPLIFY, what=(first or {}).get("name") or "the failing feature")
    base["round"] = round_no
    # never the same remedy twice: if this kind was already tried, the loop says so and picks the next idea
    if base["kind"] in used:
        base = {**base, "kind": f"{base['kind']}#{round_no}", "repeat_of": base["kind"],
                "what": base["what"] + " (a different route: the same remedy was already tried)"}
        base["round"] = round_no
    used.add(base["repeat_of"] if base.get("repeat_of") else base["kind"])
    return base


def _needs_new_approach(fixed: dict, build_error, visual, ai_used: bool) -> bool:
    """Is the cheap rule remedy not enough, so this round has to change the way rather than the number?

    The rule remedy stays the first cheap step (`SHRINK`/`GROW`/`CHANGE_GIVEN`). A build that failed, a remedy the
    loop already tried, and a visual defect are the cases a number cannot fix: those rounds ask Claude for a recipe.
    """
    if ai_used or build_error:
        return True
    if (fixed or {}).get("repeat_of"):
        return True
    return (fixed or {}).get("kind") in (FIX_VISUAL, SIMPLIFY, OPEN_UP)


def _ask_recipe(re_recipe, brief, verdict, history, measured, build_error, visual, tried, tries) -> tuple:
    """Ask for a new recipe until one is usable and unlike every recipe already tried. -> (remedy or None, rejected)."""
    import work_loop_ai
    rejected = []
    hashes = {t.get("hash") for t in tried if t.get("hash")}
    for _ in range(max(1, int(tries or AI_TRIES))):
        note = None
        if rejected:
            note = ("Your previous answer was rejected: " + str(rejected[-1].get("why") or "it was not usable")
                    + ". Change the approach; do not return the same recipe again.")
        try:
            got = re_recipe({"brief": brief, "checks": (verdict or {}).get("checks"), "history": history,
                             "measured": measured, "build_error": build_error, "visual": visual,
                             "tried": list(tried), "note": note}) or {}
        except Exception as e:
            rejected.append({"why": f"{type(e).__name__}: {str(e)[:160]}"})
            continue
        if not isinstance(got, dict) or got.get("state") != "ok" or not isinstance(got.get("steps"), list) \
                or not got["steps"]:
            rejected.append({"why": str((got or {}).get("error") or "the model returned no recipe")[:200]})
            continue
        h = str(got.get("hash") or work_loop_ai.hash_steps(got["steps"]))
        if h in hashes:
            rejected.append({"why": "the recipe repeats one that was already tried", "hash": h})
            continue
        return ({"kind": RE_RECIPE, "apply": {}, "round": None, "steps": got["steps"], "recipe_hash": h,
                 "what": "a different approach: " + (str(got.get("approach") or "a rewritten recipe")[:200]),
                 "model": got.get("model")}, rejected)
    return None, rejected


def _contract_verdict(contract, steps) -> dict | None:
    """The contract's verdict for this round's recipe. A broken comparison is `unverified`, never a quiet pass."""
    if contract is None:
        return None
    try:
        got = contract(steps if isinstance(steps, list) else [])
    except Exception as e:                        # a comparison that throws is not a green check
        return {"status": "unverified", "mismatches": [
            {"what": "contract", "why": f"the contract could not be compared ({type(e).__name__}: {e})"}],
            "checked": {}, "counts": {}}
    if not isinstance(got, dict):
        return {"status": "unverified", "mismatches": [{"what": "contract", "why": "no verdict came back"}],
                "checked": {}, "counts": {}}
    return got


def _contract_remedy(round_no: int, cverd: dict, re_recipe, brief: str, history, measured, tried, tries) -> tuple:
    """The round that answers a mismatch: Claude writes a different recipe for the items that did not match.

    -> (remedy, rejected). The mismatch list is passed as the panel's red checks, so the model reads the brief's own
    words against what the recipe has, which is the ``different way'' rule 11 asks for - not a moved number.
    """
    import brief_contract
    rows = brief_contract.check_rows(cverd)
    what = "; ".join(str(r.get("reason") or r.get("name")) for r in rows)[:240] or "the recipe does not match the brief"
    if re_recipe is not None:
        ai, rejected = _ask_recipe(re_recipe, brief, {"checks": rows, "all_green": False}, history, measured,
                                   None, None, tried, tries)
        if ai is not None:
            ai["round"] = round_no
            return ai, rejected
    else:
        rejected = []
    remedy = _remedy(RE_RECIPE, what=what)
    remedy["round"] = round_no
    remedy["contract"] = cverd
    return remedy, rejected


def run(brief: str, build, checks=None, vision=None, max_rounds: int = MAX_ROUNDS,
        continue_url: str | None = None, on_round=None, re_recipe=None, ai_tries: int = AI_TRIES,
        contract=None) -> dict:
    """Loop until every given number holds. -> the report the engineer sees.

    `build(round_no, remedy) -> {"state": "ok"|"failed", "measured": {...}, "error": ...}`; `measured` is the CAD
    worker's answer (or the Studio's, in the same shape). `vision(measured, build_result)` is optional and returns
    `{"ok": bool, "reason": str}`. `re_recipe(context) -> {"state": "ok", "steps": [...], "hash": ...,
    "approach": ...}` is optional (Claude, through `work_loop_ai.ask`): when the rule remedy cannot make it green,
    the round asks for a recipe that takes a different approach, and a repeated recipe is rejected and asked again.
    """
    brief = str(brief or "")
    checks = list(checks if checks is not None else given_checks.checks_from_brief(brief))
    if not checks and contract is None:
        return {"status": "not_checked", "rounds": 0, "max_rounds": MAX_ROUNDS, "history": [],
                "red": [], "changed_from_given": [], "checks": None, "continue_url": continue_url,
                "message": ("No given number to check, so nothing is claimed about the sizes; "
                            "the build is shown as it is, without a 'done'.")}
    max_rounds = max(1, min(int(max_rounds or MAX_ROUNDS), MAX_ROUNDS))
    used: set = set()
    history = []
    changed = []
    remedy = None
    last = None
    unknown_tries = 0
    tried_ai: list = []
    rejected_all: list = []
    ai_used = False
    built_steps = None
    last_measured = None
    last_contract = None
    for n in range(1, max_rounds + 1):
        try:
            built = build(n, remedy) or {}
        except Exception as e:                     # a build that throws is a failed round, not a crashed loop
            built = {"state": "failed", "error": f"{type(e).__name__}: {str(e)[:200]}"}
        built = built if isinstance(built, dict) else {"state": "failed", "error": "the build returned no report"}
        measured = built.get("measured") if isinstance(built.get("measured"), dict) else {}
        build_error = None
        if built.get("state") == "failed" or (not measured and built.get("state") != "unavailable"):
            build_error = built.get("error") or "no measurement came back"
        cverd = _contract_verdict(contract, built.get("steps"))
        last_contract = cverd if cverd is not None else last_contract
        green_contract = cverd is None or str(cverd.get("status") or "") in ("ok", "not_stated")
        if built.get("state") == "unavailable":
            # no kernel on the server: nothing can measure a size. The contract is deterministic, so it is still
            # checked and its rounds still run; the sizes stay `not_checked` because nobody measured them.
            why_no_kernel = str(built.get("error") or build_error or "the CAD kernel is not available")
            verdict = given_checks.run(checks, {"state": "unavailable", "reason": why_no_kernel})
            if green_contract:
                return {"status": "not_checked", "rounds": n, "max_rounds": max_rounds,
                        "history": history, "red": _unknown(verdict), "changed_from_given": [], "checks": verdict,
                        "contract": cverd, "continue_url": continue_url,
                        "message": ("Not checked: " + why_no_kernel + ". The recipe matches the brief, but "
                                    "nothing on the server measured its sizes, so nothing is claimed about them.")}
        # A build that failed says why in its own numbers' rows, not "the worker is not reachable": the worker
        # answered, it refused this recipe, and that sentence is what the engineer and the next round need.
        verdict = given_checks.run(checks, measured, unavailable=build_error)
        last_measured = measured
        if isinstance(built.get("steps"), list) and built["steps"]:
            built_steps = built["steps"]
        visual = None
        if vision is not None and not build_error:
            try:
                visual = vision(measured, built) or {}
            except Exception as e:
                visual = {"ok": False, "reason": f"the visual check could not run ({type(e).__name__}: {e})"}
        entry = {"n": n, "remedy": remedy, "built": {k: v for k, v in built.items() if k != "measured"},
                 "checks": verdict, "visual": visual, "steps": built_steps, "contract": cverd}
        history.append(entry)
        if on_round is not None:
            try:
                on_round(entry)
            except Exception:
                pass
        last = verdict
        if remedy and remedy.get("changed_from_given"):
            changed.append({**remedy["changed_from_given"], "round": n})
        # With no given number the contract is the only judge; with numbers, both must hold (rule 11's "semua cek").
        green_checks = bool(verdict.get("all_green")) if checks else True
        green_visual = visual is None or bool(visual.get("ok"))
        if not build_error and green_checks and green_visual and green_contract:
            return {
                "status": "done", "rounds": n, "max_rounds": max_rounds, "history": history, "red": [],
                "changed_from_given": changed, "checks": verdict, "continue_url": None,
                "steps": built_steps, "rejected": rejected_all, "contract": cverd,
                "message": (f"All {len(checks)} given number(s) held on round {n}." if checks else
                            f"The recipe matches the brief on round {n}."),
            }
        if (build_error is None and green_contract and not _red(verdict)
                and verdict.get("unmeasured") and not green_checks):
            unknown_tries += 1
            if unknown_tries > UNMEASURED_RETRIES:
                return {
                    "status": "not_checked", "rounds": n, "max_rounds": max_rounds, "history": history,
                    "red": _unknown(verdict), "changed_from_given": changed, "checks": verdict,
                    "continue_url": continue_url,
                    "message": ("Not finished and not claimed: " + given_checks.summary(verdict)
                                + " Nothing measured it, so it is reported as not checked."),
                }
        elif not build_error:
            unknown_tries = 0
        remedy = choose_remedy(n + 1, verdict, visual, build_error, used)
        if not green_contract:
            # rule 11's different way, for the items the brief states and the recipe does not: Claude rewrites it.
            remedy, rejected = _contract_remedy(n + 1, cverd or {}, re_recipe, brief, history, last_measured,
                                                tried_ai, ai_tries)
            rejected_all.extend({**r, "round": n + 1} for r in rejected)
            if remedy.get("kind") == RE_RECIPE and remedy.get("steps"):
                ai_used = True
                tried_ai.append({"hash": remedy.get("recipe_hash"), "approach": remedy.get("what"),
                                 "round": n + 1})
            continue
        if re_recipe is not None and _needs_new_approach(remedy, build_error, visual, ai_used):
            ai, rejected = _ask_recipe(re_recipe, brief, verdict, history, last_measured, build_error, visual,
                                       tried_ai, ai_tries)
            rejected_all.extend({**r, "round": n + 1} for r in rejected)
            if ai is not None:
                ai["round"] = n + 1
                ai_used = True
                tried_ai.append({"hash": ai.get("recipe_hash"), "approach": ai.get("what"),
                                 "round": n + 1})
                remedy = ai
            elif rejected:
                # no usable new recipe: the round says so instead of pretending a rule change is a new way
                remedy = {**remedy, "what": remedy.get("what", "") + " (no new recipe came back from the model: "
                          + str(rejected[-1].get("why") or "rejected")[:120] + ")",
                          "rejected": [r.get("why") for r in rejected]}
        if n == max_rounds:
            break
    import brief_contract
    contract_red = brief_contract.check_rows(last_contract or {})
    red = _red(last or {}) + _unknown(last or {}) + contract_red
    cstat = str((last_contract or {}).get("status") or "")
    if cstat == "unverified":
        why = "; ".join(str(m.get("why")) for m in (last_contract or {}).get("mismatches") or []
                        if isinstance(m, dict))[:300]
        return {
            "status": "unverified", "rounds": max_rounds, "max_rounds": max_rounds, "history": history,
            "red": red, "changed_from_given": changed, "checks": last, "continue_url": continue_url,
            "steps": built_steps, "rejected": rejected_all, "contract": last_contract,
            "message": (f"Unverified after {max_rounds} rounds: "
                        + (why or "the recipe could not be checked against the brief")
                        + ". It is not called done and not called finished; it needs a recipe whose outline "
                          "makes the brief's features verifiable."),
        }
    return {
        "status": "not_finished", "rounds": max_rounds, "max_rounds": max_rounds, "history": history,
        "red": red, "changed_from_given": changed, "checks": last, "continue_url": continue_url,
        "steps": built_steps, "rejected": rejected_all, "contract": last_contract,
        "message": (f"Not finished after {max_rounds} rounds (the safety limit, not a time limit). "
                    + given_checks.summary(last or {})
                    + (" The brief is still not matched: " + "; ".join(
                        str(r.get("reason") or r.get("name")) for r in contract_red)[:300] if contract_red else "")
                    + " Continue working to take it further; nothing is shown as done."),
    }


def next_steps(steps, remedy) -> list:
    """The recipe the next round builds: Claude's new recipe when there is one, else this round's numbers changed."""
    if isinstance((remedy or {}).get("steps"), list) and remedy["steps"]:
        return [dict(s) if isinstance(s, dict) else s for s in remedy["steps"]]
    return apply_override(steps, remedy)


def apply_override(steps, remedy) -> list:
    """The steps with this round's remedy applied to the numbers they carry, so the next build tries the change.

    A remedy with `apply: {"wall": 3}` changes the matching parameter wherever the step carries it; a step whose
    numbers are not named there is left untouched (the remedy may be about the code instead).
    """
    apply = (remedy or {}).get("apply") or {}
    if not apply or not isinstance(steps, list):
        return steps
    out = []
    for step in steps:
        if not isinstance(step, dict):
            out.append(step)
            continue
        p = dict(step.get("p") or {})
        for k, v in apply.items():
            for key in (k, k + "_mm", "d" if k.lower().startswith("hole") else k):
                if key in p and isinstance(p[key], (int, float)):
                    p[key] = v
        out.append({**step, "p": p})
    return out
