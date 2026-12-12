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

import json
import os
import re
from functools import lru_cache

_SCHEMA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cad_worker", "schema.json")
_EXAMPLES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cad_worker", "examples",
                              "proven_recipes.json")


@lru_cache(maxsize=1)
def schema_snapshot() -> dict:
    """The step schema as `cad_worker/builder.mjs` defines it, snapshotted at `cad_worker/schema.json`.

    This is the same object `GET /capabilities` serves (`build.schema`), and a worker test fails while the snapshot
    and the builder disagree - so the prompt is written from one list, not from prose that drifts.
    """
    try:
        with open(_SCHEMA_FILE, encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def capabilities_from(schema: dict | None) -> list[str]:
    """The step names a schema allows, in the order the worker lists them."""
    return [str(k) for k in (schema or {})]


@lru_cache(maxsize=1)
def examples() -> list[dict]:
    """The recipes that have been built on the real kernel, with the volume worked out by hand."""
    try:
        with open(_EXAMPLES_FILE, encoding="utf-8") as f:
            got = json.load(f)
        rows = got.get("recipes") if isinstance(got, dict) else None
        return [r for r in rows or [] if isinstance(r, dict) and r.get("steps")]
    except (OSError, ValueError):
        return []


def schema_text(schema: dict | None) -> str:
    """The worker's own words for every step and every parameter, as a block the model reads."""
    schema = schema if isinstance(schema, dict) and schema else schema_snapshot()
    if not schema:
        return "(the worker's schema could not be read)"
    lines = []
    for step, row in schema.items():
        row = row if isinstance(row, dict) else {}
        takes = row.get("takes") or {}
        aliases = row.get("aliases") or {}
        lines.append(f'{step}: ' + "; ".join(f'"{k}" = {v}' for k, v in takes.items()))
        if aliases:
            lines.append("  (also accepted: " + ", ".join(f"{a} = {b}" for a, b in aliases.items()) + ")")
    return "\n".join(lines)


def examples_text(limit: int = 4) -> str:
    """`limit` whole recipes that the kernel has built, so the model copies working shapes instead of guessing."""
    # four, so the enclosure example (vertical fillet, pocket from the top, corner holes) is always in front of
    # the model: the seven-brief enclosure recording of 7 Dec 2026 missed exactly those three words
    rows = examples()[:max(1, int(limit))]
    if not rows:
        return ""
    out = []
    for row in rows:
        out.append(json.dumps({"brief": row.get("brief"), "steps": row.get("steps")}, ensure_ascii=False,
                              indent=1))
    return "\n".join(out)


DEFAULT_CAPABILITIES = tuple(capabilities_from(schema_snapshot())) or ("sketch", "push", "extrude", "revolve",
                                                                       "hole", "wall", "fillet", "chamfer", "cut",
                                                                       "fuse", "translate")

# A process bound is a check, not a design value. Designing a wall at exactly `wall_min` because the process allows
# it is the failure this list exists for.
LIMIT_KEYS = ("wall_min", "wall_min_mm", "min_wall", "min_wall_mm", "min_radius", "min_draft", "minimum_wall")

GEOMETRIC_KINDS = ("dimension", "count", "feature", "shape", "position")

RECIPE_SYSTEM = """You write ONE CAD feature recipe for IDRIS Studio, from a locked contract. Answer with one JSON
object, no prose:
{"approach": "one line: the shape and how it is made",
 "material": "the contract's material family, in its own words",
 "process": "the contract's process, in its own words",
 "steps": [{"id": "s1", "type": "sketch", "satisfies": ["d1"], "p": {...}}],
 "assumed": [{"id": "a1", "kind": "dimension", "quote_or_name": "pelat tebal", "value": 5, "unit": "mm",
               "why": "...", "source": "..."}],
 "derived": [{"value": 7, "why": "posisi lubang = inset 7 dari tepi"}],
 "notes": ""}

Rules, all checked by code:
- `type` MUST be one of the capability list you are given. A feature that is not there is never replaced
  silently: say so in `notes` and leave the shape as the contract asks.
- Every step names the contract item ids it satisfies in `satisfies`. Every geometric contract item must be
  satisfied by at least one step.
- A value the contract does not state is `assumed`: put it in `assumed` with `id`, `kind`, `quote_or_name`, `value`,
  `unit`, `why` and `source`, and use the same value in the steps. Every overall size, thickness, hole diameter or
  count, pocket or keyway size, and the material, must be a contract item or a row here: the gate merges these rows
  into the contract and the judge measures them. A row without `kind` or `quote_or_name` rejects the recipe.
- EVERY size in the steps must be one of those numbers: the sketch outline, an extrude or cut depth, a hole
  diameter or blind depth, a pattern count, diameter, PCD or spacing, a fillet radius, a chamfer size, a wall
  thickness. A size the contract does not state goes in `assumed`; arithmetic that places a feature ("posisi lubang
  = inset 7 dari tepi") goes in `derived` as `{"value": 7, "why": "..."}`. A number in neither rejects the recipe
  before a build is spent. A placement (`at`, `origin`, `z`, `angle`) is not a size and is not checked.
- A keyway size the brief does not state comes from the standard table for that shaft: ANSI B17.1 for an inch shaft,
  DIN 6885-1 for a metric one. Name the table and the row in `source`; a size off the table fails.
- Never design at a process minimum (`wall_min`, `min_radius`): those are bounds the finished part is checked
  against, not sizes to choose.
- Use exactly the contract's numbers for the items it states. Do not round, do not convert, do not re-read a
  bolt size: the hole diameter is the contract's `value_mm`.
- `material` and `process` answer the contract's material and process items in the contract's own words (the family,
  not a grade you chose). A material or process item the recipe leaves empty is `not_checked`, and a job with any
  `not_checked` item is never `done`.
- `p` uses exactly the field names in FEATURE SCHEMA below, one step per feature. A parameter a step does not
  take is refused with an error, so read the schema before writing a step; `satisfies` is the recipe's own field,
  not a step parameter.
- A sketch has ONE profile: to cut a second outline, make another sketch and cut with it. A hole that is a ring of
  holes is a `pattern` step, never `count` on `hole`.
- The PROVEN RECIPES below were built on the worker; copy their shape, not only their syntax."""

CODE_SYSTEM = """You write replicad JavaScript for ONE part IDRIS Studio's feature tree cannot make. Answer with one
JSON object, no prose:
{"why": "which Studio feature is missing, and why the part needs it",
 "satisfies": ["d1", "d2"],
 "params": {"hole_d": {"value": 9.0, "item": "f1"}, "leg_h": {"value": 60, "item": "d2"}},
 "missing_features": [{"name": "involute gear tooth profile", "example": "20 teeth, module 2"}],
 "code": "// returns a replicad shape\\nreturn R.makeCylinder(params.hole_d/2, 10);"}

Rules, all checked:
- `satisfies` lists every geometric contract item id this part answers (each dimension, count, feature, shape and
  position). A code part that does not name an item is rejected before it runs, the same way a recipe is.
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
#
# The aliases are the step's own, read from `cad_worker/schema.json` (the worker's `STEP_SCHEMA`): `radius` is `r` on
# a fillet and means nothing on a hole, so a rename done without the step in hand hides the real error.
_PARAM_ALIASES = {"distance": "depth", "length": "depth", "diameter": "d", "dia": "d",
                  "width": "w", "height": "h"}


def aliases_for(step_type) -> dict:
    """The step's own alias table, from the worker's schema (with the shared spellings as a floor)."""
    row = schema_snapshot().get(str(step_type or "")) or {}
    got = row.get("aliases") if isinstance(row, dict) else None
    return {**_PARAM_ALIASES, **(got if isinstance(got, dict) else {})}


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
        aliases = aliases_for(step.get("type"))
        q = {}
        for k, v in p.items():
            q[k] = v
            if isinstance(k, str) and len(k) > 3 and k.endswith("_mm"):
                q.setdefault(k[:-3], v)
        for src, dst in aliases.items():
            for key in (src, src + "_mm"):
                if key in q and dst not in q:
                    q[dst] = q[key]
        size = q.get("size")
        if isinstance(size, (list, tuple)) and len(size) == 2:
            q.setdefault("w", size[0])
            q.setdefault("h", size[1])
        out.append({**step, "p": q})
    return out


def _numbers(node, out: list) -> None:
    """Every number inside a step's parameters, however it is nested."""
    if isinstance(node, dict):
        for v in node.values():
            _numbers(v, out)
    elif isinstance(node, (list, tuple)):
        for v in node:
            _numbers(v, out)
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        out.append(abs(float(node)))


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
    # A.4 of 11 Dec 2026: the name of the part is not a size, so a recipe may name it in `satisfies` and it is not
    # asked for. Before this the recorded enclosure recipe was refused ("satisfies ids that are not in the contract").
    names = {str(i.get("id")) for i in (contract or {}).get("items") or []
             if isinstance(i, dict) and i.get("kind") == "name"}
    # P4 of 12 Dec 2026: the recipe's own `assumed` rows are in the contract before this check (the pipeline merges
    # them first), so a step may name one in `satisfies` (s2 round 2 named `a1` and was refused). They are allowed,
    # and a row the steps never name is not asked for: the recipe chose it, it is not a brief size.
    # A row the recipe chose is `source: recipe` after the merge. The label alone is not enough: the reader also
    # labels a brief-side row `assumed` (the L bracket's shape, the M8 mapped to its clearance hole), and those are
    # still sizes the steps have to name.
    assumed_ids = {str(i.get("id")) for i in (contract or {}).get("items") or []
                   if isinstance(i, dict) and str(i.get("source") or "") == "recipe"}
    assumed_ids |= {str(r.get("id")) for r in (recipe.get("assumed") or []) if isinstance(r, dict)}
    # P3 of 12 Dec 2026: a row that is not a size (the part's name, an instruction to report, a property of the
    # output) is still a contract row, so a step may name it and it is not asked for. Before this the recorded
    # enclosure recipe was refused for naming `f1` and `r1`, which had become `output` and `report` rows.
    allowed_extra = {str(i.get("id")) for i in (contract or {}).get("items") or []
                     if isinstance(i, dict) and str(i.get("id")) not in items}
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
            if sid in names or sid in assumed_ids or sid in allowed_extra:
                continue                    # the part's name, the recipe's own assumed row, a report/output row
            if sid not in items:
                unknown_satisfies.append({"step": step.get("id") or n, "id": sid})
            else:
                satisfied.add(sid)
    # A size the writer put into a step's parameters is answered by that step even when the step does not name the
    # item: k1's 40 mm width rides in `depth`, k6's Ø6.6 rides in the pattern's `d`. The label exists so every stated
    # size is accounted for, and a parameter carrying the same number accounts for it; the judge still measures the
    # number on the built part. Names are preferred (they are what the feedback quotes), this is the fallback.
    by_param = {}
    for n, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        nums = []
        _numbers(step.get("p") or {}, nums)
        for sid, it in items.items():
            val = it.get("value_mm")
            if sid in satisfied or val is None:
                continue
            if any(abs(x - float(val)) <= 0.05 for x in nums):
                by_param.setdefault(sid, []).append(step.get("id") or n)
    satisfied |= set(by_param)

    # A row the recipe chose (merged from `assumed`, `source: recipe`) is not a size the brief states, so the steps
    # need not name it. A row the brief itself states - even one the reader labelled `assumed` (the M8 mapped to its
    # ISO 273 hole) - is still required.
    required = {i for i in items if items[i].get("source") != "recipe"}
    missing = [i for i in required if i not in satisfied]

    # A.5 of 11 Dec 2026: a brief that states a process needs a recipe that states it. Without it the process row was
    # skipped and the job could still be done without the process the brief asked for.
    process_row = next((i for i in (contract or {}).get("items") or []
                        if isinstance(i, dict) and i.get("kind") == "process"), None)
    missing_process = bool(process_row) and not str(recipe.get("process") or "").strip()

    # An assumed value has to be labelled with a reason and a source.
    assumed = assumed if isinstance(assumed, list) else recipe.get("assumed")
    unlabelled = []
    for row in assumed if isinstance(assumed, list) else []:
        if not isinstance(row, dict):
            unlabelled.append({"row": str(row)[:60], "why": "not an object"})
            continue
        # S1.4 of 11 Dec 2026: `assumed` is a list of contract rows. A row with no kind or no name cannot be
        # measured, and is refused here instead of being dropped by the merge.
        if not str(row.get("kind") or "").strip():
            unlabelled.append({"field": row.get("field") or row.get("quote_or_name"),
                               "why": "not a contract row: no kind"})
        if not str(row.get("quote_or_name") or row.get("name") or "").strip():
            unlabelled.append({"field": row.get("field"), "why": "not a contract row: no quote_or_name"})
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

           "design_from_minimum": from_minimum, "missing_process": missing_process,
           "counts": {"steps": len(steps), "items": len(items), "satisfied": len(satisfied),
                      "assumed": len(assumed) if isinstance(assumed, list) else 0}}
    if unsupported:
        out.update(state="unsupported",
                   why="the worker has no feature for this part: "
                       + "; ".join(sorted({u["why"] for u in unsupported})))
    elif missing:
        out.update(state="rejected",
                   why="no step satisfies " + ", ".join(missing))
    elif missing_process:
        out.update(state="rejected",
                   why=("the contract states a process and the recipe states none: write the contract's process "
                        "word in `process`"))
    elif unknown_satisfies or bad_steps or unlabelled or from_minimum:
        reasons = []
        if unknown_satisfies:
            reasons.append("satisfies ids that are not in the contract: "
                           + ", ".join(sorted({u["id"] for u in unknown_satisfies})))
        if bad_steps:
            reasons.append("; ".join(b["why"] for b in bad_steps)[:300])
        if unlabelled:
            reasons.append("an assumed row is not usable: "
                           + ", ".join(f"{u.get('field') or u.get('row') or '-'} ({u.get('why')})"
                                       for u in unlabelled))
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


_NO_WORD = ("not stated", "not specified", "unspecified", "unknown", "none", "n/a", "-", "tidak disebutkan")


def with_contract_words(recipe: dict, contract: dict) -> dict:
    """The recipe's `material` and `process`, or the contract's own words for them.

    A writer that leaves them out is not making a design decision: the brief said "stainless steel, CNC" and the
    contract locked that family. Copying the contract's own word is what makes the material and process rows
    checkable; inventing one would not be. Nothing else is touched.
    """
    out = dict(recipe or {})
    for kind in ("material", "process"):
        word = str(out.get(kind) or "").strip().lower()
        # A writer that has nothing to say sometimes says so ("not stated in the contract"). That is not a word the
        # brief used, so it is treated as absent - the same as leaving the field out.
        if word and not any(p in word for p in _NO_WORD):
            continue
        out.pop(kind, None)
        for item in (contract or {}).get("items") or []:
            if not isinstance(item, dict) or item.get("kind") != kind:
                continue
            resolved = item.get("resolved") or {}
            # P1 of 12 Dec 2026: the contract's own word is in `value`, or - when the reader left `value` empty -
            # in `quote` (k6's process row is {quote: "CNC", value: null}). Reading only `value` copied nothing, so
            # "CNC" never reached the recipe and the recipe was refused twelve times.
            # K2 of 12 Dec 2026: a process row's `value` is often the number the reader kept ("3" from "3-axis CNC"),
            # and copying that number makes the recipe say a process it never claimed. The contract's own words for
            # a process are its quote; a material keeps its resolved family, then its value, then its quote.
            word = (item.get("quote") or item.get("value")) if kind == "process" else (
                resolved.get("family") or item.get("value") or item.get("quote"))
            if word:
                out[kind] = word
            break
    return out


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


def system_prompt(schema: dict | None = None) -> str:
    """The recipe writer's system prompt: the rules, then the worker's own schema and proven recipes.

    The schema is the object `GET /capabilities` serves (`build.schema`); without a worker it is the snapshot the
    builder keeps. Nothing in here is written by hand, so a word the model is shown is a word the kernel reads.
    """
    return (RECIPE_SYSTEM
            + "\n\nFEATURE SCHEMA (exactly what the worker takes; a parameter outside it is an error):\n"
            + schema_text(schema)
            + "\n\nPROVEN RECIPES (built on the worker, with the volume measured):\n"
            + (examples_text() or "(none)"))


def make_recipe(contract: dict, ask, capabilities=None, schema: dict | None = None, examples: str = "",
                calc: str = "", assumed=None, tries: int = 2) -> dict:
    """Ask Claude for a recipe and judge it, re-asking with every rejection at most `tries` times."""
    caps = list(capabilities or capabilities_from(schema or schema_snapshot()) or DEFAULT_CAPABILITIES)
    system = system_prompt(schema)
    user = (f"CONTRACT (locked; {len(geometric_items(contract))} geometric "
            f"items):\n{json.dumps(geometric_items(contract), ensure_ascii=False, indent=1)[:12000]}\n\n"
            f"CALCULATE: {calc or '(none)'}\n\nEXAMPLES (from the brief's own process, never a gate): "
            f"{examples or '(none)'}")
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
