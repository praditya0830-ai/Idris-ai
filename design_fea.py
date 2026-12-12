"""Strength inside the design loop, only when the brief states a load (Phase 3, 12 Dec 2026).

A part that looks right is not a part that holds. Until now the one door judged the geometry and said "Strength: not
checked", because nothing carried a load from the brief to the FEA worker. This module joins the three ends:

    the brief      a `load` item (N, kN, kg, kgf) and a `safety_factor` item, read by `read_contract` as items
    the geometry   the worker's own mesh, the holes it measured, the faces it measured
    the worker     `fea3d.static_analysis` -> `POST /fea/static` (CalculiX)

and turns the answer into contract rows:

    fea:stress       max von Mises X MPa <= yield / FS = Y MPa     pass | fail
    fea:deflection   max deflection X mm <= the brief's limit      pass | fail (only when the brief gives a limit)

What it will not do: invent a load, a direction, a support or a safety factor. A load with no stated support or
position stops the job at `needs_input` with one question, before anything is solved. A worker that is not there is
`not_checked` with the worker's own reason (never a pass). A load is applied to the face farthest from the bolts, a
direction the brief does not give is assumed downward and labelled so, and the assumed safety factor 2.0 carries its
source. Every row says which of those it used.
"""
from __future__ import annotations

import math
import re

import contract_check
import design_dfm
import fea3d
import materials

FS_DEFAULT = 2.0
FS_SOURCE = ("IDRIS's own design default: a factor of safety of 2.0 on yield when the brief states none. It is an "
             "assumption with a source, not the brief's number, and the engineer can state their own.")
# Poisson's ratio per family, taken from the FEA worker's own table (`fea_worker/solvers/static_linear.MATERIALS`), so
# the two sides cannot drift. Young's modulus and yield strength come from IDRIS's material row for the exact grade.
NU_SOURCE = "Poisson's ratio from the FEA worker's material table (fea_worker/solvers/static_linear.MATERIALS)"
NU_BY_FAMILY = {"steel": 0.30, "stainless": 0.29, "aluminium": 0.33, "titanium": 0.34}

LOAD_TO_N = {"n": 1.0, "newton": 1.0, "newtons": 1.0, "kn": 1000.0, "kilo newton": 1000.0,
             "kg": 9.80665, "kgf": 9.80665, "g": 0.00980665}
MOMENT_UNITS = ("nm", "n m", "n.m", "n*m")

BOLT_WORDS = re.compile(r"\b(?:dibaut|diikat|bolted|bolts?|baut|screwed|screw|fastened)\b", re.I)
FIXED_WORDS = re.compile(r"\b(?:dijepit|diklem|clamped|clamp|fixed|cantilever|tertanam|welded|dilas)\b", re.I)
END_WORDS = re.compile(r"\b(?:ujung|tip|free end|at the end|the end|end face|one end)\b", re.I)
UP_WORDS = re.compile(r"\b(?:upward|upwards|ke atas|vertical up|tension)\b", re.I)
SIDE_WORDS = re.compile(r"\b(?:horizontal|sideways|lateral|ke samping|side load)\b", re.I)
DEFLECTION = re.compile(r"\b(?:deflection|lendutan|defleksi|sag)\b", re.I)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _unit(unit) -> str:
    return " ".join(str(unit or "").strip().lower().replace(".", " ").split())


def loads(contract: dict) -> tuple:
    """-> (the forces in N, rows for the loads this solver cannot apply). The brief's own numbers, converted once."""
    forces, unhandled = [], []
    for item in (contract or {}).get("items") or []:
        if not isinstance(item, dict) or str(item.get("kind")) != "load":
            continue
        value, unit = _num(item.get("value")), _unit(item.get("unit"))
        quote = str(item.get("quote") or "")
        if value is None:
            unhandled.append(_row("fea:load", "the load", None, None, "N", "not_checked",
                                  f"the load item {item.get('id')} has no number, so nothing was applied", quote))
            continue
        if unit in LOAD_TO_N:
            forces.append({"id": item.get("id"), "quote": quote, "unit": item.get("unit"),
                           "value": value, "value_n": round(value * LOAD_TO_N[unit], 3)})
        elif unit in MOMENT_UNITS:
            unhandled.append(_row(
                "fea:load", "the load", value, None, str(item.get("unit") or "Nm"), "not_checked",
                (f"the brief states a torque of {value:g} {item.get('unit')}; the linear static solver takes a force "
                 "on a face, not a torque, so this load was not applied and no strength was claimed for it"), quote))
        else:
            unhandled.append(_row(
                "fea:load", "the load", value, None, str(item.get("unit") or ""), "not_checked",
                (f"the load's unit {item.get('unit')!r} is not a force (N, kN, kg or kgf), so it was not applied"),
                quote))
    return forces, unhandled


def safety_factor(contract: dict) -> dict:
    """The brief's safety factor, or the assumed 2.0 with its source written down."""
    for item in (contract or {}).get("items") or []:
        if isinstance(item, dict) and str(item.get("kind")) == "safety_factor":
            value = _num(item.get("value"))
            if value and value > 0:
                return {"value": value, "label": "given", "source": None,
                        "quote": str(item.get("quote") or "")}
    return {"value": FS_DEFAULT, "label": "assumed", "source": FS_SOURCE, "quote": None}


def deflection_limit(contract: dict):
    """The deflection limit the brief states, in mm, or None. Only a stated limit is checked."""
    for item in (contract or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        words = " ".join(str(item.get(k) or "") for k in ("quote", "target", "note"))
        if not DEFLECTION.search(words):
            continue
        mm = _num(item.get("value_mm")) or _num(item.get("value"))
        if mm and mm > 0:
            return {"value_mm": mm, "quote": str(item.get("quote") or ""), "id": item.get("id")}
    return None


def given_words(contract: dict) -> str:
    """Every word the brief wrote (its items' quotes), for the support and position rules below."""
    quotes = " ".join(str(i.get("quote") or "") for i in (contract or {}).get("items") or [] if isinstance(i, dict))
    return (str((contract or {}).get("brief_text") or "") + " " + quotes).strip()


def held(contract: dict):
    """-> ("bolt_holes" | "fixed_face" | None, "far_face" | None). Only what the brief's own words say."""
    words = given_words(contract)
    support = ("bolt_holes" if BOLT_WORDS.search(words) else
               "fixed_face" if FIXED_WORDS.search(words) else None)
    point = "far_face" if END_WORDS.search(words) else None
    return support, point


def question(contract: dict) -> dict | None:
    """The one question this job has to ask before a strength analysis: a support or a load position nobody stated."""
    forces, _unhandled = loads(contract)
    if not forces:
        return None
    support, point = held(contract)
    missing = []
    if support is None:
        missing.append("how the part is held (for example 'bolted through the two M8 holes' or 'fixed at one end')")
    if point is None:
        missing.append("where the load acts (for example 'at the tip' or 'on the top face')")
    if not missing:
        return None
    ask = ("The brief states a load, so a strength analysis is needed, but it does not say "
           + " or ".join(missing) + ". IDRIS does not invent a support or a load position: state it and the "
           "design runs again.")
    return {"k": "fea_support", "kind": "needs_input", "reason_code": "needs_input", "blocking": True,
            "question": ask, "missing": missing}


def _load_direction(brief: str) -> tuple:
    """-> (force direction, whether it was assumed, the reason). A brief that gives no direction gets -Z, labelled."""
    if UP_WORDS.search(brief):
        return [0.0, 0.0, 1.0], False, "the brief's own word (upward)"
    if SIDE_WORDS.search(brief):
        return [0.0, -1.0, 0.0], False, "the brief's own word (horizontal)"
    return [0.0, 0.0, -1.0], True, ("the brief gives the load's size but not its direction; a downward vertical "
                                    "load (-Z) is assumed and marked as an assumption, not as the brief's word")


def material_of(name, contract: dict) -> dict:
    """The elastic and yield data the worker is sent, from IDRIS's row for the exact grade. -> {material|reason}."""
    if not name:
        for item in (contract or {}).get("items") or []:
            if isinstance(item, dict) and str(item.get("kind")) == "material":
                name = item.get("value") or item.get("quote")
                break
    got = materials.resolve(str(name or ""))
    props = materials.properties(got) or {}
    E, sy = _num(props.get("E_mpa")), _num(props.get("sy_mpa"))
    nu = NU_BY_FAMILY.get(str(got.get("family") or ""))
    if not (E and sy and nu is not None):
        return {"reason": (f"the material {got.get('grade') or name or 'the brief names'} has no elastic or yield "
                           "row in IDRIS's table, so no strength analysis ran")}
    return {"material": {"name": str(got.get("grade") or name), "E_mpa": E, "nu": nu, "yield_mpa": sy},
            "nu_source": NU_SOURCE, "material_source": props.get("source") or got.get("source")}


def _bolt_faces(holes: list) -> list:
    """One face per measured hole, on its bore, so the solver can fix the material around each bolt."""
    faces = []
    for h in holes:
        c, axis, d = h.get("center"), str(h.get("axis") or "z").lower()[:1], _num(h.get("d") or h.get("diameter"))
        if not isinstance(c, list) or len(c) != 3 or not d or d <= 0:
            continue
        idx = {"x": 0, "y": 1, "z": 2}.get(axis)
        if idx is None:
            continue
        e = [0.0, 0.0, 0.0]
        e[0 if idx != 0 else 1] = 1.0
        point = [round(float(c[i]) + (d / 2.0) * e[i], 4) for i in range(3)]
        faces.append({"point": point, "normal": [round(v, 4) for v in e]})
    return faces


def _load_face(planes: list, holes: list) -> dict | None:
    """The face farthest from the bolts: the brief says the load is at the end, and the bolts hold the other end."""
    if not planes:
        return None
    centres = [h.get("center") for h in holes if isinstance(h.get("center"), list) and len(h.get("center")) == 3]
    if centres:
        ref = [sum(float(c[i]) for c in centres) / len(centres) for i in range(3)]
    else:
        ref = [0.0, 0.0, 0.0]

    def far(p):
        c = p.get("center") or []
        if len(c) != 3:
            return -1.0
        return math.dist([float(v) for v in c], ref)

    best = max(planes, key=lambda p: (far(p), _num(p.get("area")) or 0.0))
    c = best.get("center") or []
    n = best.get("normal") or []
    if len(c) != 3 or len(n) != 3:
        return None
    return {"point": [round(float(v), 4) for v in c], "normal": [round(float(v), 4) for v in n]}


def payload(contract: dict, measured: dict, material=None, fs=None) -> dict:
    """The worker's request, or ValueError with the reason it cannot be built. Every number is from the brief or the
    measured solid; the one assumption (a direction the brief does not give) is named in `note`."""
    mesh = measured.get("mesh") if isinstance(measured, dict) else None
    b64 = (mesh or {}).get("b64") if isinstance(mesh, dict) else None
    if not b64:
        raise ValueError("the worker returned no solid for this part, so there is nothing to mesh for FEA")
    holes = contract_check.holes(measured)
    planes = contract_check.planes(measured)
    support, point = held(contract)
    faces = _bolt_faces(holes)
    if support == "bolt_holes" and not faces:
        raise ValueError("the brief says the part is bolted, but the worker measured no hole on it")
    if support == "fixed_face":
        face = _load_face(planes, holes) or None
        if face is None:
            raise ValueError("the brief says the part is fixed, but the worker measured no face to fix")
        # The fix is the face at the other end of the part: the load is far from it.
        fix = dict(face)
        constraints = [{"face": fix, "dofs": [1, 2, 3]}]
    else:
        constraints = [{"face": f, "dofs": [1, 2, 3]} for f in faces]
    load_face = _load_face(planes, holes) if point == "far_face" else None
    if load_face is None:
        raise ValueError("the brief says where the load acts in words, but no face was measured to put it on")
    forces, _unhandled = loads(contract)
    total = sum(f["value_n"] for f in forces)
    direction, assumed, why = _load_direction(given_words(contract))
    force = [round(total * v, 4) for v in direction]
    ext = contract_check.extents(measured)
    size = (max(ext) / 40.0) if ext else None
    if not size or size <= 0:
        raise ValueError("the worker measured no bounds, so no mesh size can be set for FEA")
    mat = material_of(material, contract)
    if not mat.get("material"):
        raise ValueError(mat["reason"])
    fs = fs or safety_factor(contract)
    return {
        "stl_b64": b64,
        "mesh": {"size_mm": round(size, 3), "order": 2},
        "material": mat["material"],
        "constraints": constraints,
        "loads": [{"face": load_face, "force_n": force}],
        "options": {"fos_required": float(fs["value"]), "yield_mpa": float(mat["material"]["yield_mpa"])},
        "note": {
            "load_n": total, "direction": "assumed" if assumed else "given", "direction_why": why,
            "support": ("the holes the brief's bolts go through" if support == "bolt_holes" else
                        "the far face, fixed, because the brief says the part is held" if support == "fixed_face"
                        else "from the brief's own words"),
            "load_face": "the face farthest from the bolts, because the brief puts the load at the end",
            "safety_factor": fs, "material": mat["material"], "nu_source": mat["nu_source"],
            "mesh_size_mm": round(size, 3), "mesh_why": "one fortieth of the part's largest dimension",
        },
    }


def _row(cid, name, value, limit, unit, state, reason, quote=None, **extra) -> dict:
    return {"id": cid, "kind": "fea", "quote": quote, "name": name, "value": value, "value_mm": None,
            "unit": unit, "limit": limit, "label": "derived", "counted": state != "not_checked", "state": state,
            "observed": value, "observed_display": reason, "check": name,
            "how": "CalculiX static analysis on the worker (POST /fea/static)" if state in ("pass", "fail") else None,
            "reason": reason if state != "pass" else None, **extra}


def analyse(contract: dict, measured: dict, material=None) -> dict:
    """Run the strength analysis the brief asks for. -> {state, rows, reason, ...}. Never a pass without a solve."""
    forces, unhandled = loads(contract)
    if not forces:
        return {"state": "not_checked", "rows": list(unhandled), "solved": False,
                "reason": "the brief states no load, so no strength analysis ran"}
    ask = question(contract)
    if ask:
        return {"state": "needs_input", "rows": list(unhandled), "solved": False,
                "reason": ask["question"], "question": ask}
    fs = safety_factor(contract)
    try:
        body = payload(contract, measured, material, fs)
    except ValueError as e:
        rows = list(unhandled) + [_row("fea:stress", "maximum stress", None, None, "MPa", "not_checked",
                                       f"the strength analysis did not run: {e}")]
        return {"state": "not_checked", "rows": rows, "solved": False, "reason": str(e)}
    _code, answer = fea3d.static_analysis(body)
    note = body["note"]
    if not answer.get("deployed") or answer.get("state") in ("not_configured", "rejected", "waking") \
            or not answer.get("ok"):
        why = str(answer.get("reason") or answer.get("error") or "the FEA worker did not answer")
        rows = list(unhandled) + [_row(
            "fea:stress", "maximum stress", None, None, "MPa", "not_checked",
            f"the strength analysis did not run: {why}")]
        return {"state": "not_checked", "rows": rows, "solved": False, "reason": why, "worker": answer,
                "note": note}
    yield_mpa = _num((answer.get("material") or {}).get("yield_mpa")) or float(body["material"]["yield_mpa"])
    stress = _num(answer.get("max_von_mises_mpa"))
    limit = round(yield_mpa / float(fs["value"]), 3)
    if stress is None:
        rows = list(unhandled) + [_row("fea:stress", "maximum stress", None, limit, "MPa", "not_checked",
                                       "the worker solved the part but returned no maximum stress")]
        return {"state": "not_checked", "rows": rows, "solved": True, "reason": "no maximum stress in the answer",
                "worker": answer, "note": note}
    ok = stress <= limit
    why = (f"max von Mises {stress:g} MPa <= yield / FS = {limit:g} MPa "
           f"({yield_mpa:g} / {float(fs['value']):g})" if ok else
           f"max von Mises {stress:g} MPa is above yield / FS = {limit:g} MPa "
           f"({yield_mpa:g} / {float(fs['value']):g})")
    rows = list(unhandled) + [_row("fea:stress", "maximum stress", stress, limit, "MPa",
                                   "pass" if ok else "fail", why)]
    limit_mm = deflection_limit(contract)
    disp = _num(answer.get("max_disp_mm"))
    if limit_mm and disp is not None:
        dok = disp <= float(limit_mm["value_mm"])
        rows.append(_row("fea:deflection", "maximum deflection", disp, limit_mm["value_mm"], "mm",
                         "pass" if dok else "fail",
                         (f"max deflection {disp:g} mm <= the brief's limit {limit_mm['value_mm']:g} mm" if dok else
                          f"max deflection {disp:g} mm is above the brief's limit {limit_mm['value_mm']:g} mm"),
                         quote=limit_mm.get("quote")))
    failed = [r for r in rows if r["state"] == "fail"]
    return {"state": "fail" if failed else "pass", "rows": rows, "solved": True, "note": note,
            "max_von_mises_mpa": stress, "yield_mpa": yield_mpa, "safety_factor": fs,
            "fs_value": answer.get("safety_factor") or {}, "max_disp_mm": disp,
            "mesh": answer.get("mesh"), "convergence": answer.get("convergence"),
            "warnings": answer.get("warnings") or [], "seconds": answer.get("seconds"),
            "reason": (failed[0]["reason"] if failed else None)}


def attach(result: dict, fea: dict) -> dict:
    """Put the strength rows into the round's judgement: a failed row makes the variant not done; a missing worker
    leaves a `not_checked` row with its reason and does not decide `done`."""
    if not isinstance(result, dict):
        return result
    rows = [r for r in (fea or {}).get("rows") or [] if isinstance(r, dict)]
    result.setdefault("items", []).extend(rows)
    result["fea"] = fea or {"state": "not_checked", "rows": []}
    return design_dfm.recount(result)
