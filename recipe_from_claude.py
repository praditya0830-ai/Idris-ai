"""A Studio feature recipe, written by Claude from the locked contract, and judged before anything is built.

Part 2 (and 2b) of the 6 Dec 2026 order. The recipe is in the Studio's own feature vocabulary (`STEP_TYPES` in
`cad_worker/builder.mjs`, read from `GET /capabilities`), every step names the contract items it satisfies, and a
contract item no step satisfies rejects the recipe before a build is spent on it.

What this module refuses, with the reason written down:

  * a step type the worker does not have -> `unsupported`, with the order's own words
    ("operation X not supported by the server kernel"); the shape is never quietly swapped for an easier one;
  * a contract item nobody satisfies -> `rejected`, with the item ids;
  * an `assumed` value with no reason or source -> `rejected`;
  * a design size taken from the process minimum (`wall_min` and friends): those are bounds to check, never a
    value to design to -> `rejected`;
  * a `satisfies` id that is not in the locked contract -> `rejected`.

The code fallback (Part 2b) is a decision, not a free-for-all: `should_use_code()` says yes only when a feature the
part needs is missing from the worker, or when three recipe rounds failed with a feature limitation rather than a
misread brief. The code is still measured, rendered and checked by the same contract (`contract_check.py`); the
fallback lowers "cannot be built", it never bypasses the judge.
"""
from __future__ import annotations

import re

DEFAULT_CAPABILITIES = ("sketch", "push", "extrude", "revolve", "hole", "wall", "fillet", "chamfer", "cut", "fuse",
                        "translate")

# A process bound is a check, not a design value. Designing a wall at exactly `wall_min` because the process allows
# it is the failure this list exists for.
LIMIT_KEYS = ("wall_min", "wall_min_mm", "min_wall", "min_wall_mm", "min_radius", "min_draft", "minimum_wall")

GEOMETRIC_KINDS = ("dimension", "count", "feature", "shape", "position")

RECIPE_SYSTEM = """You write ONE CAD feature recipe for IDRIS Studio, from a locked contract. Answer with one JSON
object, no prose:
{"approach": "one line: the shape and how it is made",
 "steps": [{"id": "s1", "type": "sketch", "satisfies": ["d1"], "p": {...}}],
 "assumed": [{"field": "bend_radius_mm", "value": 3, "why": "...", "label": "assumed", "source": "..."}],
 "notes": ""}

Rules, all checked by code:
- `type` MUST be one of the capability list you are given. A feature that is not there is never replaced
  silently: say so in `notes` and leave the shape as the contract asks.
- Every step names the contract item ids it satisfies in `satisfies`. Every geometric contract item must be
  satisfied by at least one step.
- A value the contract does not state is `assumed`: put it in `assumed` with `why` and `source`, and use the same
  value in the steps.
- Never design at a process minimum (`wall_min`, `min_radius`): those are bounds the finished part is checked
  against, not sizes to choose.
- Use exactly the contract's numbers for the items it states. Do not round, do not convert, do not re-read a
  bolt size: the hole diameter is the contract's `value_mm`.
- `p` uses the worker's own field names, one step per feature (the worker rejects a name it does not know):
  sketch: {"plane": "XY"|"XZ"|"YZ", "points": [[x, y], ...], "closed": true} or
          {"plane": "XY", "shape": "circle", "d": 20, "at": [x, y]} or {"shape": "rect", "w": 40, "h": 20};
  extrude/push: {"sketch": "s1", "depth": 40, "op": "add"|"cut"};
  revolve: {"sketch": "s1", "angle": 360};
  hole: {"d": 9, "at": [x, y], "through": true} (one hole per step, or "count" with "radius"/"pitch" on a circle);
  fillet: {"r": 4}; chamfer: {"d": 2}; translate: {"by": [x, y, z]}.
  A sketch has ONE profile: to cut a second outline, make another sketch and cut with it."""

CODE_SYSTEM = """You write replicad JavaScript for ONE part IDRIS Studio's feature tree cannot make. Answer with one
JSON object, no prose:
{"why": "which Studio feature is missing, and why the part needs it",
 "params": {"hole_d": {"value": 9.0, "item": "f1"}, "leg_h": {"value": 60, "item": "d2"}},
 "missing_features": [{"name": "involute gear tooth profile", "example": "20 teeth, module 2"}],
 "code": "// returns a replicad shape\\nreturn R.makeCylinder(params.hole_d/2, 10);"}

Rules, all checked:
- `code` is the body of a function `(R, params) => shape`. Use only the replicad functions you are given. There is
  no network, no file system, no `require`, no `import`, no `process`.
- Every number you use that the contract states comes from `params`, and every entry in `params` names the
  contract item it comes from. The engineer must be able to change those numbers and rebuild.
- `why` and `missing_features` are read by an engineer: name the feature, not the workaround."""

_FORBIDDEN = re.compile(r"\b(?:require|import|process|globalThis|fetch|XMLHttpRequest|WebSocket|child_process|"
                        r"fs|net|http|https|eval|Function)\b")


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def geometric_items(contract: dict) -> list[dict]:
    """The contract items a recipe has to place in the geometry: sizes, counts, features, shapes, positions."""
    return [i for i in (contract or {}).get("items") or [] if str(i.get("kind")) in GEOMETRIC_KINDS]


def _walk(node, out, depth=0):
    if depth > 5:
        return
    if isinstance(node, dict):
        for v in node.values():
            _walk(v, out, depth + 1)
    elif isinstance(node, (list, tuple)):
        for v in node:
            _walk(v, out, depth + 1)
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        out.add(float(node))


def numbers_of(recipe: dict) -> set:
    out = set()
    _walk((recipe or {}).get("steps") or [], out)
    return out


# The recipe writer is Claude. It is told every size is a millimetre and it reads a contract whose own field is
# `value_mm`, so it writes `distance_mm`, `diameter_mm`, `points_mm`; the worker's builder reads `depth`, `d`,
# `points`. That is a spelling difference between two halves of the same pipeline, not a design error, and 7 Dec 2026
# it cost every brief in the seven-brief run its build ("an extrude needs a depth", "sketch s1 has no points"). It is
# normalised here, once, instead of being sent back to the model as a failed design.
_PARAM_ALIASES = {"distance": "depth", "length": "depth", "diameter": "d", "dia": "d",
                  "width": "w", "height": "h", "radius": "r", "thickness": "h"}


def worker_steps(steps) -> list:
    """The recipe's steps with each `p` in the spelling `cad_worker/builder.mjs` reads.

    Nothing is invented: an alias is only added when the worker's own key is absent, `_mm` keeps its short form next
    to the original, and every value stays the number the recipe wrote (so the contract's sizes are untouched).
    """
    out = []
    for step in steps or []:
        if not isinstance(step, dict):
            out.append(step)
            continue
        p = step.get("p") if isinstance(step.get("p"), dict) else {}
        shapes = p.get("shapes")
        if isinstance(shapes, list) and len(shapes) == 1 and isinstance(shapes[0], dict):
            # a writer that packed one profile into a list is still one sketch; the worker reads it from `p`
            p = {**{k: v for k, v in shapes[0].items() if k not in p}, **p}
            if "shape" not in p and "kind" in shapes[0]:
                p["shape"] = shapes[0]["kind"]
        q = {}
        for k, v in p.items():
            q[k] = v
            if isinstance(k, str) and len(k) > 3 and k.endswith("_mm"):
                q.setdefault(k[:-3], v)
        for src, dst in _PARAM_ALIASES.items():
            if src in q and dst not in q:
                q[dst] = q[src]
        size = q.get("size")
        if isinstance(size, (list, tuple)) and len(size) == 2:
            q.setdefault("w", size[0])
            q.setdefault("h", size[1])
        if "center" in q and "at" not in q:
            q["at"] = q["center"]
        out.append({**step, "p": q})
    return out


def validate(recipe: dict, contract: dict, capabilities=None, assumed=None) -> dict:
    """Judge one recipe against the locked contract before a build. -> {state, ...}.

    `state` is `ok`, `rejected` or `unsupported`. `ok` means every rule above held; it does not mean the part is
    right - the measurement and the contract check decide that after the build.
    """
    caps = tuple(str(c).lower() for c in (capabilities or DEFAULT_CAPABILITIES))
    recipe = recipe if isinstance(recipe, dict) else {}
    steps = recipe.get("steps")
    if not isinstance(steps, list) or not steps:
        return {"state": "rejected", "why": "the recipe has no steps", "unsatisfied": [], "unsupported": []}
    items = {str(i.get("id")): i for i in geometric_items(contract)}
    unsatisfied, unknown_satisfies, unsupported, bad_steps = [], [], [], []
    satisfied = set()
    for n, step in enumerate(steps):
        if not isinstance(step, dict):
            bad_steps.append({"at": n, "why": "a step is not an object"})
            continue
        kind = str(step.get("type") or "").strip().lower()
        if not kind:
            bad_steps.append({"at": n, "why": "a step has no type"})
            continue
        if kind not in caps:
            unsupported.append({
                "step": step.get("id") or n, "type": kind,
                "why": f"operation {kind} not supported by the server kernel",
            })
            continue
        ids = step.get("satisfies")
        if not isinstance(ids, list) or not ids:
            bad_steps.append({"at": n, "why": f"step {step.get('id') or n} satisfies no contract item"})
            continue
        for sid in ids:
            sid = str(sid)
            if sid not in items:
                unknown_satisfies.append({"step": step.get("id") or n, "id": sid})
            else:
                satisfied.add(sid)
    missing = [i for i in items if i not in satisfied]

    # An assumed value has to be labelled with a reason and a source.
    assumed = assumed if isinstance(assumed, list) else recipe.get("assumed")
    unlabelled = []
    for row in assumed if isinstance(assumed, list) else []:
        if not isinstance(row, dict):
            unlabelled.append({"row": str(row)[:60], "why": "not an object"})
            continue
        if not str(row.get("why") or "").strip():
            unlabelled.append({"field": row.get("field"), "why": "no reason"})
        if not str(row.get("source") or "").strip():
            unlabelled.append({"field": row.get("field"), "why": "no source"})

    # A design size equal to a process minimum, for a size the contract does not state.
    stated = {round(float(i["value_mm"]), 6) for i in items.values() if i.get("value_mm") is not None}
    from_minimum = []
    for row in assumed if isinstance(assumed, list) else []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("field") or "").strip().lower()
        val = _num(row.get("value"))
        if any(k in key for k in LIMIT_KEYS) and val is not None:
            from_minimum.append({"field": row.get("field"), "value": val,
                                 "why": "a process minimum is a bound to check, never a design value"})

    out = {"state": "ok", "why": None, "unsatisfied": missing, "unknown_satisfies": unknown_satisfies,
           "unsupported": unsupported, "bad_steps": bad_steps, "unlabelled": unlabelled,
           "design_from_minimum": from_minimum,
           "counts": {"steps": len(steps), "items": len(items), "satisfied": len(satisfied),
                      "assumed": len(assumed) if isinstance(assumed, list) else 0}}
    if unsupported:
        out.update(state="unsupported",
                   why="the worker has no feature for this part: "
                       + "; ".join(sorted({u["why"] for u in unsupported})))
    elif missing:
        out.update(state="rejected",
                   why="no step satisfies " + ", ".join(missing))
    elif unknown_satisfies or bad_steps or unlabelled or from_minimum:
        reasons = []
        if unknown_satisfies:
            reasons.append("satisfies ids that are not in the contract: "
                           + ", ".join(sorted({u["id"] for u in unknown_satisfies})))
        if bad_steps:
            reasons.append("; ".join(b["why"] for b in bad_steps)[:300])
        if unlabelled:
            reasons.append("an assumed value has no reason/source: "
                           + ", ".join(str(u.get("field") or u.get("row")) for u in unlabelled))
        if from_minimum:
            reasons.append("a design value is a process minimum: "
                           + ", ".join(str(u.get("field")) for u in from_minimum))
        out.update(state="rejected", why="; ".join(reasons))
    return out


def should_use_code(verdict: dict | None, failed_rounds: int = 0, kinds: list | None = None,
                    rounds: int = 3) -> tuple:
    """Part 2b: is the code path allowed for this part? -> (bool, reason).

    Yes only when the worker has no feature for something the part needs, or when `rounds` recipe rounds failed
    because of a feature limitation rather than a misread brief. A part the feature tree can make never takes the
    code path, and one failed round is not a reason to give up on the feature tree.
    """
    v = verdict or {}
    if v.get("state") == "unsupported" or v.get("unsupported"):
        return True, "a feature this part needs is not in the worker: " + str(v.get("why") or "")[:200]
    feature_limits = [k for k in (kinds or []) if str(k).lower() in ("feature_limit", "unsupported", "kernel")]
    if failed_rounds >= max(1, int(rounds)) and feature_limits:
        return True, (f"{failed_rounds} recipe rounds failed on a feature limitation "
                      f"({', '.join(sorted(set(feature_limits)))}), not on a misread brief")
    return False, "the feature tree can make this part; the code path is the fallback, not the first choice"


def validate_code(answer: dict, contract: dict) -> dict:
    """Check the code answer before it reaches the sandbox: parameters named, all of them linked to contract items."""
    answer = answer if isinstance(answer, dict) else {}
    code = str(answer.get("code") or "")
    params = answer.get("params")
    items = {str(i.get("id")): i for i in geometric_items(contract)}
    errors = []
    if not code.strip():
        errors.append("no code")
    bad = _FORBIDDEN.search(re.sub(r"//.*|/\*.*?\*/", "", code, flags=re.S))
    if bad:
        errors.append(f"the code uses '{bad.group(0)}', which the sandbox does not provide")
    if not isinstance(params, dict) or not params:
        errors.append("no named parameters: the engineer could not change a number and rebuild")
        params = {}
    unlinked = []
    for name, row in params.items():
        if not isinstance(row, dict):
            unlinked.append({"param": name, "why": "not an object with value and item"})
            continue
        if _num(row.get("value")) is None:
            unlinked.append({"param": name, "why": "no numeric value"})
        if str(row.get("item") or "") not in items:
            unlinked.append({"param": name, "why": f"item {row.get('item')!r} is not in the contract"})
        if not re.search(r"\b" + re.escape(str(name)) + r"\b", code):
            unlinked.append({"param": name, "why": "the code never uses this parameter"})
    if unlinked:
        errors.append("parameters not linked to the contract: "
                      + ", ".join(f"{u['param']} ({u['why']})" for u in unlinked))
    satisfies = [str(s) for s in (answer.get("satisfies") or [])]
    missing = [i for i in items if i not in satisfies and items[i].get("kind") in ("dimension", "shape", "feature")]
    return {"state": "ok" if not errors and not missing else "rejected",
            "errors": errors,
            "unsatisfied": missing,
            "params": list(params) if isinstance(params, dict) else [],
            "missing_features": answer.get("missing_features") or [],
            "why": str(answer.get("why") or "")[:300],
            "label": "built from code, not a feature tree",
            "note": ("this part was made with code because the feature tree has no feature for it; the code is "
                     "measured and checked by the same contract as any other part")}


def make_recipe(contract: dict, ask, capabilities=None, examples: str = "", calc: str = "",
                assumed=None, tries: int = 2) -> dict:
    """Ask Claude for a recipe and judge it, re-asking with every rejection at most `tries` times."""
    import json
    caps = list(capabilities or DEFAULT_CAPABILITIES)
    system = RECIPE_SYSTEM
    user = (f"CAPABILITIES: {', '.join(caps)}\n\nCONTRACT (locked; {len(geometric_items(contract))} geometric "
            f"items):\n{json.dumps(geometric_items(contract), ensure_ascii=False, indent=1)[:12000]}\n\n"
            f"CALCULATE: {calc or '(none)'}\n\nEXAMPLES (examples only, never a gate): {examples or '(none)'}")
    last = None
    for attempt in range(1, max(1, int(tries)) + 1):
        got = ask(system, user if attempt == 1 else user + "\n\n" + str(last))
        recipe = got if isinstance(got, dict) else None
        if recipe is None:
            last = "Your answer was not a JSON object. Answer with the JSON object only."
            continue
        verdict = validate(recipe, contract, caps, assumed if assumed is not None else recipe.get("assumed"))
        if verdict["state"] == "ok":
            return {"state": "ok", "recipe": recipe, "verdict": verdict, "calls": attempt}
        last = ("Your recipe was rejected: " + str(verdict.get("why") or "") +
                ". Fix exactly that and answer again.")
        if verdict["state"] == "unsupported":
            # Retrying cannot add a feature the worker does not have.
            return {"state": "unsupported", "recipe": recipe, "verdict": verdict, "calls": attempt}
    return {"state": "rejected", "recipe": recipe, "verdict": verdict, "calls": max(1, int(tries)),
            "error": last}
