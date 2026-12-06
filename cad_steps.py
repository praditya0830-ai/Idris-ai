"""One recipe, two kernels: the Studio's feature steps in the CAD worker's vocabulary.

The Studio's feature tree (`feature_recipe.py`, `index.html` FEAT) and the server's kernel
(`cad_worker/builder.mjs`) describe the same features with different words:

    Studio                                worker
    sketch {prof: rect, W, Hh, u, v}      sketch {shape: "rect", w, h, at: [u, v]}
    sketch {prof: circle, D}              sketch {shape: "circle", d}
    sketch {prof: ents, ents: [...]}      sketch {points: [[u, v], ...]}
    push {dist, op: add}                  extrude {depth: dist}
    revolve {axis}                        revolve {axis}
    hole {D, x, y, depthMode: thru}       hole {d, at: [x, y], thru: true}
    edge {mode: fillet, r}                fillet {r}
    edge {mode: chamfer, r}               chamfer {d: r}

This module translates one to the other so the work loop (rule 11) can measure a recipe the Studio built, and
measure the recipe Claude rewrote, on the server kernel. It never guesses: a feature the worker cannot build is
refused with its name and the reason (`Unbuildable`), because a partly built part that looks finished is the one
failure the loop must not have. The analysis steps of `feature_recipe` (`motion`, `sizes`, `curv`) change no
geometry; they are reported as `dropped`, not built.
"""
from __future__ import annotations

import hole_sizes

# features the worker really builds (cad_worker/builder.mjs STEP_TYPES). Part 2a of 5 Dec 2026 added the cut extrude
# and hole patterns, so a pocket or a bolt circle is no longer refused here.
WORKER_TYPES = ("sketch", "push", "extrude", "revolve", "hole", "pattern", "fillet", "chamfer", "translate", "cut")

# feature_recipe's analysis steps: they read the part, they do not change it
ANALYSIS_TYPES = ("motion", "sizes", "curv")

ADDITIVE_OPS = ("none", "", "add", "new", "join", "fuse", "union")   # no op named means additive
CUT_OPS = ("cut", "subtract", "remove")                              # a pocket goes in from the top face
PATTERN_KINDS = ("circle", "circular", "pcd", "bolt_circle", "linear", "row", "corner", "corners")


class Unbuildable(Exception):
    """A recipe step the server kernel cannot build, named so the engineer can change that step."""


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


def _p(step: dict) -> dict:
    p = step.get("p")
    if not isinstance(p, dict):
        p = step.get("params") if isinstance(step.get("params"), dict) else {}
    return p


def _points(p: dict) -> list:
    """The profile's corner points, from `points` or from the Studio's line list (`ents`)."""
    pts = p.get("points") or p.get("pts")
    if isinstance(pts, list) and pts:
        return [[_num(q[0]), _num(q[1])] for q in pts if isinstance(q, (list, tuple)) and len(q) >= 2]
    ents = p.get("ents")
    out = []
    for e in ents if isinstance(ents, list) else []:
        a = (e or {}).get("a") if isinstance(e, dict) else None
        if isinstance(a, (list, tuple)) and len(a) >= 2:
            out.append([_num(a[0]), _num(a[1])])
    return out


def _hole_d(value, words: str = "", kind: str | None = None):
    """A hole size the recipe states, with a bolt size read as the hole it needs (Part 3c of 5 Dec 2026).

    A recipe says `d: 6.6` for a bolt hole and `d: 5` for a tapped M6; a recipe that says `d: "M6"` means the bolt,
    so the diameter comes from `hole_sizes` (ISO 273 medium clearance, or the tap drill when the step says tapped)
    instead of the bolt's own Ø6.
    """
    if hole_sizes.is_designation(value):
        got = hole_sizes.resolve(value, words, kind)
        return got["d_mm"] if got else None
    return _num(value)


def _at(p: dict) -> list:
    at = p.get("at")
    if isinstance(at, (list, tuple)) and len(at) >= 2 and _num(at[0]) is not None and _num(at[1]) is not None:
        return [_num(at[0]), _num(at[1])]
    return [_num(p.get("u")) or 0.0, _num(p.get("v")) or 0.0]


def sketch(p: dict) -> list:
    prof = str(p.get("prof") or p.get("shape") or "").lower()
    plane = str(p.get("plane") or "XY").upper()
    if prof in ("rect", "rectangle", "box") or (p.get("w") is not None and p.get("prof") is None):
        w, h = _num(p.get("w") if p.get("w") is not None else p.get("W")), _num(p.get("h") if p.get("h") is not None else p.get("Hh"))
        if not w or not h:
            raise Unbuildable("a rectangle sketch needs its width and height")
        return [{"type": "sketch", "p": {"shape": "rect", "w": w, "h": h, "plane": plane, "at": _at(p)}}]
    if prof in ("circle", "disc"):
        d = _num(p.get("d") if p.get("d") is not None else p.get("D"))
        if not d:
            raise Unbuildable("a circle sketch needs its diameter")
        return [{"type": "sketch", "p": {"shape": "circle", "d": d, "plane": plane, "at": _at(p)}}]
    if prof in ("ents", "poly", "polygon", "line", ""):
        pts = _points(p)
        if len(pts) < 3:
            raise Unbuildable("a profile sketch needs at least three corner points")
        return [{"type": "sketch", "p": {"points": pts, "plane": plane}}]
    raise Unbuildable(f"the server kernel has no '{prof}' sketch (it draws rect, circle and corner-point profiles)")


def one(step: dict) -> list:
    """One Studio feature step -> the worker steps that build it (a sketch stays pending for its push/revolve)."""
    kind = str(step.get("type") or step.get("name") or "").lower()
    p = _p(step)
    if kind == "sketch":
        return sketch(p)
    if kind in ("push", "extrude"):
        op = str(p.get("op") or "add").lower()
        depth = _num(p.get("depth") if p.get("depth") is not None else (p.get("d") if p.get("d") is not None else p.get("dist")))
        if depth is None:
            raise Unbuildable("an extrude needs its depth")
        if op in CUT_OPS:
            # A Studio pocket is the sketch on the top plane pushed in by -depth: the worker cuts from the top face
            # by `depth`, so the floor is where the recipe says, not where a sign happens to land. A recipe that
            # states where the cut starts keeps that: `z: 6` is a pocket cut from z = 6 upward, which leaves a lid
            # over it - the closed cavity Part 3a of 5 Dec 2026 is about. Forcing `top` here made every pocket open
            # and hid that case from the DFM check.
            z = p.get("z", p.get("at_z"))
            if isinstance(z, (int, float)) and not isinstance(z, bool):
                return [{"type": "push", "p": {"depth": abs(depth), "op": "cut", "z": float(z)}}]
            return [{"type": "push", "p": {"depth": abs(depth), "op": "cut", "z": "top"}}]
        if op not in ADDITIVE_OPS:
            raise Unbuildable(f"operation '{op}' not supported by the server kernel (a push adds or cuts)")
        return [{"type": "extrude", "p": {"depth": abs(depth)}}]
    if kind == "revolve":
        axis = p.get("axis") if isinstance(p.get("axis"), list) else [0, 0, 1]
        axis = [(_num(axis[i]) if i < len(axis) and _num(axis[i]) is not None else 0.0) for i in range(3)]
        return [{"type": "revolve", "p": {"axis": axis}}]
    if kind == "hole":
        how = "tapped" if (str(p.get("kind") or "").lower() in ("tapped", "thread", "ulir") or p.get("thread")) else None
        d = _hole_d(p.get("d") if p.get("d") is not None else p.get("D"),
                    str(p.get("note") or p.get("why") or ""), how)
        x, y = _num(p.get("x")) or 0.0, _num(p.get("y")) or 0.0
        if not d:
            raise Unbuildable("a hole needs its diameter")
        mode = str(p.get("depthMode") or "thru").lower()
        thru = mode in ("thru", "through", "thruall", "all")
        out = {"type": "hole", "p": {"d": d, "at": [x, y], "thru": thru}}
        if not thru:
            depth = _num(p.get("depth"))
            if depth is None:
                raise Unbuildable("a blind hole needs its depth")
            out["p"]["depth"] = depth
        return [out]
    if kind in ("pattern", "hole_pattern", "bolt_pattern"):
        return _pattern(p)
    if kind == "cut":
        # A Studio cut carries its own profile and the depth it goes in by; the sketch before it is not reused.
        depth = _num(p.get("depth") if p.get("depth") is not None else (p.get("d") if p.get("d") is not None else p.get("dist")))
        if not depth:
            raise Unbuildable("a cut needs its depth")
        out = [{"type": "cut", "p": {"depth": abs(depth), "z": "top"}}]
        if p.get("prof"):
            out = sketch(p) + out
        return out
    if kind == "edge":
        mode = str(p.get("mode") or "fillet").lower()
        r = _num(p.get("r") if p.get("r") is not None else p.get("d"))
        if not r:
            raise Unbuildable(f"an edge {mode} needs its size")
        which = str(p.get("which") or "vertical").lower()
        return ([{"type": "fillet", "p": {"r": r, "which": which}}] if mode == "fillet"
                else [{"type": "chamfer", "p": {"d": r}}])
    if kind == "fillet":
        r = _num(p.get("r") if p.get("r") is not None else p.get("radius"))
        if not r:
            raise Unbuildable("a fillet needs its radius")
        return [{"type": "fillet", "p": {"r": r, "which": str(p.get("which") or "vertical").lower()}}]
    if kind == "chamfer":
        d = _num(p.get("d") if p.get("d") is not None else p.get("size"))
        if not d:
            raise Unbuildable("a chamfer needs its size")
        return [{"type": "chamfer", "p": {"d": d}}]
    if kind == "translate":
        by = p.get("by") if isinstance(p.get("by"), list) else [0, 0, 0]
        return [{"type": "translate", "p": {"by": [(_num(by[i]) or 0.0) if i < len(by) else 0.0 for i in range(3)]}}]
    if kind == "wall":
        t = _num(p.get("t") if p.get("t") is not None else (p.get("thickness") or p.get("wall_t")))
        if not t:
            raise Unbuildable("a wall needs its thickness")
        return [{"type": "wall", "p": {"t": t, "open": str(p.get("open") or "top").lower()}}]
    if kind in ("smbase", "smedge", "smmiter", "hem", "jog", "form", "weldtrim", "surfbound", "repeat"):
        raise Unbuildable(f"operation '{kind}' not supported by the server kernel yet "
                          f"(the Studio builds it; the worker report says so instead of skipping it)")
    raise Unbuildable(f"operation '{kind}' not supported by the server kernel")


def _pattern(p: dict) -> list:
    """A hole group -> the worker's own `pattern` step (circle, line, or the four corners of the body)."""
    kind = str(p.get("kind") or p.get("pattern") or "circle").lower()
    if kind not in PATTERN_KINDS:
        raise Unbuildable(f"operation 'pattern {kind}' not supported by the server kernel")
    how = "tapped" if (str(p.get("kind") or "").lower() in ("tapped", "thread", "ulir") or p.get("thread")) else None
    d = _hole_d(p.get("d") if p.get("d") is not None else p.get("D"),
                str(p.get("note") or p.get("why") or ""), how)
    if not d:
        raise Unbuildable("a hole pattern needs its diameter")
    out = {"kind": "linear" if kind in ("linear", "row") else ("corner" if kind in ("corner", "corners") else "circle"),
           "d": d, "count": int(_num(p.get("count")) or (4 if kind in ("corner", "corners") else 1))}
    for key in ("pcd", "pcd_mm"):
        if _num(p.get(key)):
            out["pcd"] = _num(p[key])
    if out["kind"] == "circle" and not out.get("pcd"):
        raise Unbuildable("a circular hole pattern needs its PCD")
    holes = p.get("holes")
    if isinstance(holes, list) and holes:
        # A group whose centres are stated one by one is cut as separate holes; a pattern would have to infer them.
        out["count"] = len(holes)
    at = p.get("at")
    if isinstance(at, (list, tuple)) and len(at) >= 2 and _num(at[0]) is not None:
        out["at"] = [_num(at[0]), _num(at[1])]
    elif _num(p.get("x")) is not None or _num(p.get("y")) is not None:
        out["at"] = [_num(p.get("x")) or 0.0, _num(p.get("y")) or 0.0]
    for key in ("dx", "dy", "inset", "start_deg"):
        if _num(p.get(key)) is not None:
            out[key] = _num(p[key])
    mode = str(p.get("depthMode") or "thru").lower()
    if mode in ("blind", "buta"):
        depth = _num(p.get("depth"))
        if not depth:
            raise Unbuildable("a blind pattern needs its depth")
        out["thru"] = False
        out["depth"] = depth
    else:
        out["thru"] = True
    return [{"type": "pattern", "p": out}]


def to_worker(steps) -> dict:
    """A whole recipe -> {steps: worker steps, dropped: analysis steps, error: None}.

    Raises `Unbuildable` (with the step's id and type) as soon as one step cannot be built, so nothing is measured
    for a recipe that would only be partly built.
    """
    out, dropped = [], []
    for i, step in enumerate(steps if isinstance(steps, list) else []):
        if not isinstance(step, dict):
            raise Unbuildable(f"step {i + 1} is not a feature step")
        kind = str(step.get("type") or step.get("name") or "").lower()
        sid = str(step.get("id") if step.get("id") is not None else i + 1)
        if kind in ANALYSIS_TYPES:
            dropped.append({"id": sid, "type": kind})
            continue
        try:
            out.extend(one(step))
        except Unbuildable as e:
            raise Unbuildable(f"step {sid} ({kind}): {e}") from e
    if not out:
        raise Unbuildable("the recipe has no step the server kernel can build")
    return {"steps": out, "dropped": dropped, "error": None}


def rebuildable(steps) -> tuple:
    """-> (True, None) when the worker can build this recipe, (False, reason) when it cannot. Never raises."""
    try:
        to_worker(steps)
        return True, None
    except Unbuildable as e:
        return False, str(e)
