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

# what each remedy does, in the words the engineer reads
REMEDY_TEXT = {
    BUILD_FAILED: "rebuild: {what}",
    MEASURE_AGAIN: "measure the same build again at the heights the brief names",
    SHRINK: "bring {what} down to the given size",
    GROW: "bring {what} up to the given size",
    CHANGE_GIVEN: "widen {what} to {new:g} mm, the smallest change that makes the part buildable",
    FIX_VISUAL: "fix what the visual check found: {what}",
    SIMPLIFY: "simplify the part around {what}",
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


def run(brief: str, build, checks=None, vision=None, max_rounds: int = MAX_ROUNDS,
        continue_url: str | None = None, on_round=None) -> dict:
    """Loop until every given number holds. -> the report the engineer sees.

    `build(round_no, remedy) -> {"state": "ok"|"failed", "measured": {...}, "error": ...}`; `measured` is the CAD
    worker's answer (or the Studio's, in the same shape). `vision(measured, build_result)` is optional and returns
    `{"ok": bool, "reason": str}`.
    """
    brief = str(brief or "")
    checks = list(checks if checks is not None else given_checks.checks_from_brief(brief))
    if not checks:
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
    for n in range(1, max_rounds + 1):
        try:
            built = build(n, remedy) or {}
        except Exception as e:                     # a build that throws is a failed round, not a crashed loop
            built = {"state": "failed", "error": f"{type(e).__name__}: {str(e)[:200]}"}
        built = built if isinstance(built, dict) else {"state": "failed", "error": "the build returned no report"}
        measured = built.get("measured") if isinstance(built.get("measured"), dict) else {}
        build_error = None
        if built.get("state") == "failed" or not measured:
            build_error = built.get("error") or "no measurement came back"
        if built.get("state") == "unavailable":
            # no kernel on the server: retrying cannot measure anything, so stop and say why (never a pass)
            verdict = given_checks.run(checks, {"state": "unavailable", "reason": build_error})
            return {"status": "not_checked", "rounds": n, "max_rounds": max_rounds,
                    "history": history, "red": _unknown(verdict), "changed_from_given": [], "checks": verdict,
                    "continue_url": continue_url,
                    "message": ("Not checked: " + str(build_error) + ". Nothing measured this part, so nothing "
                                "is claimed about its sizes.")}
        verdict = given_checks.run(checks, measured)
        visual = None
        if vision is not None and not build_error:
            try:
                visual = vision(measured, built) or {}
            except Exception as e:
                visual = {"ok": False, "reason": f"the visual check could not run ({type(e).__name__}: {e})"}
        entry = {"n": n, "remedy": remedy, "built": {k: v for k, v in built.items() if k != "measured"},
                 "checks": verdict, "visual": visual}
        history.append(entry)
        if on_round is not None:
            try:
                on_round(entry)
            except Exception:
                pass
        last = verdict
        if remedy and remedy.get("changed_from_given"):
            changed.append({**remedy["changed_from_given"], "round": n})
        green_checks = bool(checks) and verdict.get("all_green")
        green_visual = visual is None or bool(visual.get("ok"))
        if not build_error and green_checks and green_visual:
            return {
                "status": "done", "rounds": n, "max_rounds": max_rounds, "history": history, "red": [],
                "changed_from_given": changed, "checks": verdict, "continue_url": None,
                "message": f"All {len(checks)} given number(s) held on round {n}.",
            }
        if build_error is None and not _red(verdict) and verdict.get("unmeasured") and not green_checks:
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
        if n == max_rounds:
            break
    red = _red(last or {}) + _unknown(last or {})
    return {
        "status": "not_finished", "rounds": max_rounds, "max_rounds": max_rounds, "history": history,
        "red": red, "changed_from_given": changed, "checks": last, "continue_url": continue_url,
        "message": (f"Not finished after {max_rounds} rounds (the safety limit, not a time limit). "
                    + given_checks.summary(last or {})
                    + " Continue working to take it further; nothing is shown as done."),
    }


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
