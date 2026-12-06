"""Rule 11's second half: when the cheap rule remedy cannot make the part pass, Claude writes a different recipe.

"IDRIS mengulang dengan cara yang berbeda di setiap putaran" is not "IDRIS moves the same number again". Shrinking a
feature to the given size is a cheap first step and it stays one (`work_loop.SHRINK` / `GROW` / `CHANGE_GIVEN`).
When that is not enough - the check stays red, the build fails, or the visual check finds a shape defect - the next
round has to change the *way*, and a rule table cannot do that: moving a cooling channel into the middle of a wall
is a recipe change, so this module asks Claude for it.

What Claude gets (the loop passes it in): the brief, every red check as `given` vs `measured`, the error of a build
that failed, the visual findings, and the recipes already tried with their hash and the approach each one took. What
Claude must give back: one JSON object with a short `approach` sentence and a complete `steps` recipe in the
Studio's feature vocabulary (`feature_recipe`), using a DIFFERENT approach than any listed.

The call is a design call (rule 8): `llm.call_provider(..., timeout=0, thinking="high")` - no total time limit, the
stall watchdog only, `output_config.effort: high`, and at least 16k tokens of room. An answer that cannot be read,
or that repeats a recipe already tried, is `state: "failed"` with the reason; the loop asks again and records the
rejection. Nothing here measures or approves a part: the kernel and `given_checks` still decide.
"""
from __future__ import annotations

import hashlib
import json

import llm

MIN_TOKENS = 16000          # rule 11: a recipe with a reasoning pass needs room; the review asks for >= 16k

SYSTEM = (
    "You are IDRIS's mechanical design engineer. A part you designed failed its checks. You rewrite the recipe.\n"
    "\n"
    "A recipe is an ordered list of feature steps for a parametric CAD kernel. The only step types are:\n"
    '  {"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 80, "Hh": 60, "plane": "XY", "u": 0, "v": 0}}\n'
    '  {"id": "base", "type": "sketch", "p": {"prof": "circle", "D": 70, "plane": "XY", "u": 0, "v": 0}}\n'
    '  {"id": "base", "type": "sketch", "p": {"prof": "ents", "ents": [{"t": "line", "a": [r1, z1], "b": [r2, z2]},'
    ' ...], "plane": "XZ"}}\n'
    '  {"id": "body", "type": "push", "p": {"sketch": "base", "dist": 8, "op": "add"}}\n'
    '  {"id": "body", "type": "revolve", "p": {"sketch": "base", "angle": 360, "axis": [0, 0, 1]}}\n'
    '  {"id": "hole1", "type": "hole", "p": {"D": 6, "x": 20, "y": 0, "depthMode": "thru"}}\n'
    '  {"id": "dress", "type": "edge", "p": {"mode": "fillet", "r": 2}}\n'
    "Order matters: one or more sketches, then their push/revolve, then the holes, then the dress-up. A hole is cut\n"
    "through the body in the sketch plane; a revolve turns the profile around its axis. Units are millimetres.\n"
    "For an enclosure made by machining, an internal pocket means a cavity open from one face (a shell, or a pocket\n"
    "cut in from the top). A pocket closed inside the body has no tool access, so the DFM check refuses it.\n"
    "\n"
    'Answer with ONE JSON object and nothing else: {"approach": "one sentence naming the different way you are '
    'using", "steps": [ ...the complete recipe... ]}. Use a different approach than any listed in "tried": change '
    "the shape, the feature structure or where a feature sits, not only a number. Do not repeat a recipe that is "
    "listed as tried, and do not invent a given number the engineer did not state."
)


def hash_steps(steps) -> str:
    """A recipe's identity for the loop's "never the same approach twice": its feature types and parameters."""
    canon = []
    for step in steps if isinstance(steps, list) else []:
        if not isinstance(step, dict):
            continue
        p = step.get("p") if isinstance(step.get("p"), dict) else {}
        canon.append([str(step.get("type") or ""),
                      {k: p[k] for k in sorted(p) if k not in ("id",)}])
    return hashlib.sha256(json.dumps(canon, sort_keys=True, default=str).encode()).hexdigest()[:32]


def _red_lines(checks) -> list:
    out = []
    for c in checks or []:
        if c.get("state") != "fail":
            continue
        got = c.get("observed")
        out.append(f"- {c.get('name')}: given {c.get('given')}, measured "
                   f"{'not read' if got is None else got}"
                   + (f" (delta {c.get('delta')})" if c.get("delta") is not None else "")
                   + (f" - {c.get('reason')}" if c.get("reason") else ""))
    for c in checks or []:
        if c.get("state") == "unmeasured":
            out.append(f"- {c.get('name')}: given {c.get('given')}, not measured ({c.get('reason') or 'no section'})")
    return out


def prompt(brief: str, checks, history=None, measured=None, build_error: str | None = None,
           visual=None, tried=None, note: str | None = None) -> str:
    """What Claude reads: the brief, what is red, what failed, what was seen, and what was already tried."""
    lines = [f"Brief: {str(brief or '')[:1200]}", "", "Red checks (the numbers are the judge):"]
    red = _red_lines(checks)
    lines += red or ["- none measured"]
    secs = (measured or {}).get("sections") if isinstance(measured, dict) else None
    if isinstance(secs, dict) and secs:
        lines += ["", "Measured sections:"]
        for name, s in list(secs.items())[:8]:
            if not isinstance(s, dict):
                continue
            outer = (s.get("outer_diameter") or {}).get("value") if isinstance(s.get("outer_diameter"), dict) else None
            inner = (s.get("inner_diameter") or {}).get("value") if isinstance(s.get("inner_diameter"), dict) else None
            wall = (s.get("wall") or {}).get("value") if isinstance(s.get("wall"), dict) else None
            lines.append(f"- {name}: outer {outer}, inner {inner}, wall {wall}, loops {s.get('loops')}")
    if build_error:
        lines += ["", f"The build failed: {str(build_error)[:600]}"]
    if visual:
        defects = visual.get("defects") or []
        if defects or visual.get("reason"):
            lines += ["", "Visual check on the three views:"]
            lines += [f"- {d}" for d in defects[:8]] or [f"- {visual.get('reason')}"]
    tried = list(tried or [])
    if tried:
        lines += ["", "Tried (a different approach is required for each new round):"]
        for t in tried[-12:]:
            lines.append(f"- {t.get('approach') or t.get('what') or t.get('kind')} (hash {t.get('hash') or '?'})")
    rounds = [h for h in (history or []) if isinstance(h, dict)]
    if rounds:
        lines += ["", "Rounds so far:"]
        for h in rounds[-6:]:
            r = h.get("remedy") or {}
            lines.append(f"- round {h.get('n')}: {r.get('what') or r.get('kind') or 'first build'}")
    if note:
        lines += ["", f"Note from IDRIS: {str(note)[:400]}"]
    lines += ["", "Rewrite the recipe now. One JSON object: {approach, steps}."]
    return "\n".join(lines)


def read_answer(text: str) -> dict:
    """-> {state: ok|failed, steps, approach, hash, error} from the model's answer. Never trusts it blindly."""
    d = llm.salvage_json(text) or {}
    if not isinstance(d, dict) or not d:
        return {"state": "failed", "error": "the answer could not be read as JSON", "steps": None}
    steps = d.get("steps") or (d.get("recipe") or {}).get("steps") if isinstance(d.get("recipe"), dict) else d.get("steps")
    if not isinstance(steps, list) or not steps:
        return {"state": "failed", "error": "the answer carries no `steps` recipe", "steps": None}
    clean = []
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            return {"state": "failed", "error": f"step {i + 1} is not an object", "steps": None}
        kind = str(s.get("type") or s.get("name") or "").strip().lower()
        p = s.get("p") if isinstance(s.get("p"), dict) else (s.get("params") if isinstance(s.get("params"), dict) else {})
        if not kind:
            return {"state": "failed", "error": f"step {i + 1} has no type", "steps": None}
        clean.append({"id": str(s.get("id") if s.get("id") is not None else i + 1), "type": kind, "p": p})
    return {"state": "ok", "steps": clean, "hash": hash_steps(clean),
            "approach": str(d.get("approach") or d.get("why") or "").strip()[:300], "error": None}


def ask(brief: str, checks, history=None, measured=None, build_error=None, visual=None, tried=None,
        provider=None, call=None, note=None) -> dict:
    """One call to Claude: -> the read recipe, with the provider's answer kept in `model`.

    `call` is injectable so a test never reaches a provider. Everything else is a real design call (rule 8).
    """
    prov = provider or (llm.provider_order() or [None])[0]
    text = prompt(brief, checks, history, measured, build_error, visual, tried, note)
    fn = call or llm.call_provider
    try:
        got = fn(prov, SYSTEM, text, MIN_TOKENS, 0, "high")
    except TypeError as e:                  # an older build without the effort parameter
        if "thinking" not in str(e):
            return {"state": "failed", "error": f"{type(e).__name__}: {str(e)[:200]}", "steps": None}
        try:
            got = fn(prov, SYSTEM, text, MIN_TOKENS, 0)
        except Exception as e2:
            return {"state": "failed", "error": f"{type(e2).__name__}: {str(e2)[:200]}", "steps": None}
    except Exception as e:
        return {"state": "failed", "error": f"{type(e).__name__}: {str(e)[:200]}", "steps": None}
    answer, model = got if isinstance(got, tuple) else (got, prov)
    out = read_answer(answer)
    out["model"] = model
    out["provider"] = prov
    return out
