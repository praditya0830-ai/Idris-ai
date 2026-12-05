"""Rule 5 (29 Nov 2026): an AI code step is a feature IDRIS does not have yet.

A part is built from IDRIS Studio's CAD features, so every step can be seen and edited in the feature tree. A shape
those features cannot make (an internal teardrop channel, an organic surface) is the only part written as one named
"AI code step" in the same tree - and that step is recorded here with the shape it stands for and a small example of
the geometry the missing feature would have to accept.

This module records; it never decides the route. `design_ladder` asks for a record only when the code rung is the
one that built the part, and the record travels with the design as `ai_code_step` (and `cad["ai_code_step"]`).
"""
from __future__ import annotations

import time

# The shapes rule 5 names, recognised by the words an engineer uses. A shape that matches nothing is recorded with
# the shape class the ladder read, never with an invented name.
SHAPE_HINTS = (
    # Bagian 3: the nozzle's helix is the shape the features cannot make, so it is the one named AI code step.
    ("internal helical cooling channel", ("helix cooling", "helical cooling", "cooling helix", "helical channel",
                                          "saluran pendingin")),
    ("internal teardrop channel", ("teardrop", "internal channel")),
    ("organic surface", ("organic", "lattice", "gyroid", "sculpted", "aerodynamic", "airfoil", "fairing",
                         "moldboard", "double curve", "double-curved", "freeform", "free-form", "impeller",
                         "blade", "helmet", "nose cone", "bodyshell", "body shell", "saddle", "spoiler")),
    ("threaded or knurled solid", ("thread", "knurl", "ulir")),
    ("swept or helical form", ("helical spring", "helix spring", "sweep", "spring", "worm", "auger",
                               "screw conveyor")),
)


def shape_of(message: str = "", shape_class: str | None = None) -> dict:
    """-> {shape, why}. The named shape when the words name one, else the shape class the ladder read."""
    low = " ".join(str(x or "") for x in (message, shape_class)).lower()
    for name, words in SHAPE_HINTS:
        if any(w in low for w in words):
            return {"shape": name, "why": f"no CAD feature in IDRIS Studio makes a {name}"}
    return {"shape": str(shape_class or "free-form"),
            "why": "the feature rung of the ladder made no recipe for this shape, so the part needed code"}


def missing_shapes(message: str = "", shape_class: str | None = None) -> list:
    """The shapes the sentence names that no CAD feature in IDRIS Studio makes, in a stable order.

    Rule 5 needs this list to decide what is a feature and what is one AI code step: a bracket with an internal
    teardrop channel keeps every plate, hole and fillet as features and gives only the channel to code.
    """
    low = " ".join(str(x or "") for x in (message, shape_class)).lower()
    return [name for name, words in SHAPE_HINTS if any(w in low for w in words)]


def write_step(shape: str, message: str = "", spec: dict | None = None, provider=None, writer=None,
               why: str | None = None) -> dict:
    """One AI code step for the one shape the features cannot make.

    `writer(shape, message, spec) -> code|None` is injectable, so a test never calls a provider. Without a code
    the step is `needs_input` with what is missing; with code that fails the static check it is `unavailable`
    with the reason. It is never reported as built.
    """
    got = shape_of(message, None)
    shape = str(shape or got.get("shape") or "free-form")
    code, reason = None, None
    if writer is not None:
        try:
            code = writer(shape, message, spec or {})
        except Exception as e:
            reason = f"the step writer failed: {type(e).__name__}: {e}"[:200]
    else:
        code, reason = _ask(shape, message, spec or {}, provider)
    if not code:
        return {"type": "ai_code_step", "shape": shape, "state": "needs_input",
                "why": str(why or got.get("why"))[:300],
                "missing": [f"the code for the {shape}: " + (reason or "no provider wrote it")],
                "note": "the rest of the part is built from features; only this shape waits for its one step"}
    import cad_codegen
    issues = cad_codegen.check_code(code)
    if issues:
        return {"type": "ai_code_step", "shape": shape, "state": "unavailable",
                "why": str(why or got.get("why"))[:300], "reason": "; ".join(issues)[:300],
                "note": "the code for this shape was refused by the static check, so it is not in the tree"}
    return {"type": "ai_code_step", "shape": shape, "state": "running", "code": code,
            "why": str(why or got.get("why"))[:300],
            "editable": "one named AI code step in the same feature tree; every other step stays a CAD feature"}


def _ask(shape: str, message: str, spec: dict, provider=None) -> tuple:
    """Ask the model for just this shape, as a snippet that returns the body. -> (code, reason)."""
    try:
        import llm
        order = [provider] if provider and provider != "auto" else llm.provider_order()
        if not order:
            return None, "no AI provider is configured on the server"
        system = ("You write ONE small replicad snippet for a CAD feature that IDRIS does not have yet. Return only "
                  "JavaScript, no prose and no markdown fence. The body already exists as `body`; return { body } "
                  "with the new shape added or cut. Use only replicad calls, no imports, no eval, no DOM.")
        user = (f"Shape needed: {shape}.\nRequest: {str(message)[:500]}\nGiven sizes: "
                f"{', '.join(f'{k}={v}' for k, v in list((spec or {}).items())[:8])}")
        # 900 was lifted to the thinking floor (16000) inside the provider call anyway, so the request says what it
        # really asks for; a cut-off answer is reported, never returned as a short snippet (Bagian 0).
        text, _used = llm.call_provider(order[0], system, user, 16000, timeout=0, thinking="high")
        code = str(text or "").strip()
        if code.startswith("```"):
            code = code.split("```")[1]
            code = code.split("\n", 1)[1] if "\n" in code else code
        return (code.strip()[:6000] or None), (None if code.strip() else "the model returned nothing")
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"[:200]


def record(message: str = "", cad: dict | None = None, why: str | None = None, example=None) -> dict:
    """One AI code step, as the feature IDRIS does not have yet.

    The example is the first few real lines of the code that built the part (comments dropped), so the future
    feature can be judged against geometry that exists instead of a description.
    """
    cad = cad if isinstance(cad, dict) else {}
    got = shape_of(message, cad.get("shape_class"))
    code = str(cad.get("code") or "")
    lines = [ln.strip() for ln in code.splitlines() if ln.strip() and not ln.strip().startswith("//")]
    return {"type": "ai_code_step", "id": "ai_code_step", "shape": got["shape"],
            "why": str(why or got["why"])[:300],
            "example": list(example or lines[:6] or ["// the code that built this part"]),
            "code_lines": len(lines),
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "editable": "the step stays in the feature tree as one named AI code step; the rest of the part is features",
            "note": "recorded as a feature IDRIS does not have yet (rule 5 of 29 Nov 2026)"}


def in_tree(cad: dict | None) -> list:
    """The AI code steps that sit in one part's feature tree, in tree order."""
    cad = cad if isinstance(cad, dict) else {}
    out = []
    for step in cad.get("feature_tree") or []:
        if isinstance(step, dict) and str(step.get("op") or step.get("type") or "") == "ai_code_step":
            out.append(step)
    return out


def records(results) -> list:
    """The AI code steps among a list of design results (an assembly has one per part that needed code)."""
    out = []
    for r in results or []:
        step = (r or {}).get("ai_code_step") if isinstance(r, dict) else None
        if isinstance(step, dict):
            out.append(step)
    return out
