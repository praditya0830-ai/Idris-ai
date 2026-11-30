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
    ("internal teardrop channel", ("teardrop", "internal channel", "cooling channel", "saluran pendingin")),
    ("organic surface", ("organic", "lattice", "gyroid", "sculpted", "aerodynamic", "airfoil", "fairing",
                         "moldboard", "double curve", "double-curved", "freeform", "free-form", "impeller",
                         "blade", "helmet", "nose cone", "bodyshell", "body shell", "saddle", "spoiler")),
    ("threaded or knurled solid", ("thread", "knurl", "ulir")),
    ("swept or helical form", ("helix", "helical", "sweep", "spring", "worm", "auger", "screw conveyor")),
)


def shape_of(message: str = "", shape_class: str | None = None) -> dict:
    """-> {shape, why}. The named shape when the words name one, else the shape class the ladder read."""
    low = " ".join(str(x or "") for x in (message, shape_class)).lower()
    for name, words in SHAPE_HINTS:
        if any(w in low for w in words):
            return {"shape": name, "why": f"no CAD feature in IDRIS Studio makes a {name}"}
    return {"shape": str(shape_class or "free-form"),
            "why": "the feature rung of the ladder made no recipe for this shape, so the part needed code"}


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


def records(results) -> list:
    """The AI code steps among a list of design results (an assembly has one per part that needed code)."""
    out = []
    for r in results or []:
        step = (r or {}).get("ai_code_step") if isinstance(r, dict) else None
        if isinstance(step, dict):
            out.append(step)
    return out
