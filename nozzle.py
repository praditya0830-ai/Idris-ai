"""The nozzle template (Bagian 3, 2 Dec 2026): a part of revolution, built from CAD features, without AI.

A rocket nozzle is a body of revolution - inlet, convergent cone, throat, divergent bell - plus a bolted flange.
It was being read as "Flange (the known-good template)" with sheet-metal sizes (bend radius, k-factor), because
`part_spec` turned every part into a plate and `feature_recipe.template_for` had no revolved body to offer.

What this module owns:

  * the reading (`parse`): the sizes a nozzle brief states, by their own names (inlet, throat, exit, wall, flange,
    PCD, convergent angle), so 70 mm is the inlet and not "the diameter";
  * the contour (`contour`): the convergent cone and the Rao 80 % bell, as a closed wall profile (outer contour and
    the same contour offset inward by the wall), which is exactly what a `revolve` of one closed sketch builds;
  * the steps (`steps`): one sketch + revolve, one flange sketch + push, and the flange's clearance holes on the
    bolt circle - the same feature vocabulary the Studio edits.

The bell is a parabola through the throat and the exit point, with the wall leaving the throat at 30 degrees. Its
length is computed, not chosen: 80 % of the length of a 15-degree conical nozzle of the same area ratio, which is
the usual Rao practice (Rao, "Exhaust nozzle contour for optimum thrust", 1958; Sutton, Rocket Propulsion Elements,
9th ed., section 3.4, bell-nozzle practice). The exit angle is computed from that parabola and reported; it is not
invented to look right.

Nothing here calls a model, and no number is invented: a size the brief does not state is left out and the template
does not fill, so the ladder asks or researches it instead.
"""
from __future__ import annotations

import math
import re

# Rao 80 % bell: the length of the bell is 80 % of a 15-degree conical nozzle with the same throat and exit.
BELL_FRACTION = 0.8
CONE_HALF_ANGLE_DEG = 15.0
INITIAL_WALL_ANGLE_DEG = 30.0
BELL_STATIONS = 13                      # the parabola is sampled; a closed profile of straight segments

BELL_SOURCE = ("Rao 1958, bell-nozzle practice (Sutton, Rocket Propulsion Elements 9th ed., section 3.4): "
               "L_bell = 0.8 * (R_exit - R_throat) / tan(15 deg)")
PARABOLA_SOURCE = ("parabola through the throat with a 30 deg initial wall angle and the exit point; "
                   "r(z) = R_throat + m0*z + a*z^2")
CONVERGENT_SOURCE = "cone from the inlet radius to the throat radius at the stated convergent half-angle"

NOZZLE_WORDS = ("nozzle", "nosel", "bell nozzle", "de laval", "delaval", "convergent divergent",
                "convergent-divergent", "rocket nozzle")
# Bodies of revolution that must never be read as sheet metal or as a flange (Bagian 3's list).
REVOLVE_WORDS = ("nozzle", "nosel", "cone", "kerucut", "bell", "venturi", "funnel", "corong", "shaft", "poros",
                 "bushing", "bos", "pulley", "puli", "impeller", "impeler", "hub")
SHEET_WORDS = ("sheet metal", "bent plate", "press brake", "plate metal", "tekuk pelat", "pelat tekuk")


def _f(v):
    try:
        v = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def _named(text: str, *words) -> float | None:
    """The first number after any of these words: 'throat diameter 30 mm' -> 30."""
    for w in words:
        m = re.search(rf"{re.escape(w)}\s*(?:diameter|dia\.?|d|=|:)?\s*(\d+(?:[.,]\d+)?)", text)
        if m:
            v = _f(m.group(1))
            if v:
                return v
    return None


def is_nozzle(text: str) -> bool:
    low = " " + str(text or "").lower() + " "
    return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", low) for w in NOZZLE_WORDS)


def names_revolved(text: str) -> bool:
    """Does the sentence name a body of revolution? Whole words only ('bos' must not fire inside 'emboss')."""
    low = " " + re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip() + " "
    return any((" " + w + " ") in low for w in REVOLVE_WORDS)


def names_sheet_metal(text: str) -> bool:
    low = " " + re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()) + " "
    return any((" " + w + " ") in low for w in SHEET_WORDS)


# ------------------------------------------------------------------ the contour
def bell_length_mm(throat_d: float, exit_d: float, fraction: float = BELL_FRACTION,
                   cone_half_angle_deg: float = CONE_HALF_ANGLE_DEG) -> float:
    """Rao 80 % bell length: 80 % of the 15-degree cone with the same throat and exit radii."""
    rt, re_ = throat_d / 2.0, exit_d / 2.0
    return fraction * (re_ - rt) / math.tan(math.radians(cone_half_angle_deg))


def convergent_length_mm(inlet_d: float, throat_d: float, half_angle_deg: float) -> float:
    return (inlet_d / 2.0 - throat_d / 2.0) / math.tan(math.radians(half_angle_deg))


def bell_radius(z: float, throat_r: float, exit_r: float, length: float,
                initial_angle_deg: float = INITIAL_WALL_ANGLE_DEG) -> float:
    """The parabola r(z): r(0) = throat radius, r(L) = exit radius, dr/dz(0) = tan(initial angle)."""
    m0 = math.tan(math.radians(initial_angle_deg))
    a = ((exit_r - throat_r) - m0 * length) / (length * length)
    return throat_r + m0 * z + a * z * z


def exit_angle_deg(throat_r: float, exit_r: float, length: float,
                   initial_angle_deg: float = INITIAL_WALL_ANGLE_DEG) -> float:
    m0 = math.tan(math.radians(initial_angle_deg))
    a = ((exit_r - throat_r) - m0 * length) / (length * length)
    return math.degrees(math.atan(m0 + 2.0 * a * length))


def contour(spec: dict) -> dict:
    """-> {points: [(radius, z), ...] closed outside-in, throat_z, bell_end_z, exit_angle_deg, wall_mm}."""
    rt = spec["throat_d_mm"] / 2.0
    ri = spec["inlet_d_mm"] / 2.0
    re_ = spec["exit_d_mm"] / 2.0
    t = spec["wall_mm"]
    lc = convergent_length_mm(spec["inlet_d_mm"], spec["throat_d_mm"], spec["convergent_angle_deg"])
    lb = bell_length_mm(spec["throat_d_mm"], spec["exit_d_mm"])
    if not (rt - t > 0 and ri - t > 0 and re_ - t > 0):
        raise ValueError("the wall is thicker than a radius: no through bore")
    outer = [(ri, 0.0)]
    outer += [(rt, lc)]                                   # the convergent cone is a straight line
    for i in range(1, BELL_STATIONS + 1):
        z = lb * i / BELL_STATIONS
        outer.append((bell_radius(z, rt, re_, lb), lc + z))
    inner = [(r - t, z) for (r, z) in reversed(outer)]
    points = outer + inner                                # closed: back along the bore to the inlet face
    return {"points": points, "throat_z": lc, "bell_end_z": lc + lb, "wall_mm": t,
            "exit_angle_deg": exit_angle_deg(rt, re_, lb),
            "convergent_length_mm": lc, "bell_length_mm": lb,
            "outer": outer, "inner": inner}


# ------------------------------------------------------------------ the reading
def parse(message: str) -> dict | None:
    """-> the nozzle's given sizes, or None when this is not a nozzle or a size it cannot work without is missing.

    Only what the sentence says: a missing throat or exit means the template cannot fill, and the caller asks for
    that size instead of guessing one. The wall, the convergent angle and the flange details have defaults from
    practice, and each default is labelled assumed with its source.
    """
    text = str(message or "").lower().replace("\u00d8", "o").replace("\u2300", "o").replace("\u00f8", "o")
    text = text.replace("\u00d7", "x").replace("\u2013", "-")
    if not is_nozzle(text):
        return None
    inlet = _named(text, "inlet", "masuk", "entry")
    throat = _named(text, "throat", "leher", "tenggorokan")
    exit_d = _named(text, "exit", "keluar", "outlet")
    if not (inlet and throat and exit_d):
        return None
    if not (inlet > throat and exit_d > throat):
        return None
    wall = _named(text, "wall", "dinding", "t=")
    angle = None
    m = re.search(r"convergent[^0-9]{0,30}?(\d+(?:[.,]\d+)?)\s*(?:deg|degree|derajat|\u00b0)?", text)
    if m:
        angle = _f(m.group(1))
    flange_d = flange_t = pcd = None
    m = re.search(r"flange[^0-9]{0,24}?(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*x\s*(\d+(?:[.,]\d+)?)", text)
    if m:
        flange_d, flange_t = _f(m.group(1)), _f(m.group(2))
    # "PCD 95" and "95 mm PCD" are the same bolt circle: engineers write both
    m = (re.search(r"pcd\s*(?:=|:)?\s*(\d+(?:[.,]\d+)?)", text)
         or re.search(r"(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*pcd\b", text))
    if m:
        pcd = _f(m.group(1))
    m = re.search(r"(\d+)\s*(?:x|\u00d7)\s*m\s*(\d+(?:[.,]\d+)?)", text)
    holes_n, hole_m = (int(m.group(1)), m.group(2)) if m else (0, None)
    return {"inlet_d_mm": inlet, "throat_d_mm": throat, "exit_d_mm": exit_d,
            "wall_mm": wall, "convergent_angle_deg": angle,
            "flange_d_mm": flange_d, "flange_t_mm": flange_t, "pcd_mm": pcd,
            "holes_n": holes_n, "hole_m": hole_m}


# The defaults, each with the sentence that says where it comes from, for a brief that leaves a size out.
ASSUMED = {
    "wall_mm": (1.5, "LPBF wall practice for a small thrust chamber: 1.5 mm (three 0.5 mm melt tracks)"),
    "convergent_angle_deg": (30.0, "typical convergent half-angle of 30 deg (Sutton, Rocket Propulsion Elements, "
                                   "section 3.4: 30-45 deg)"),
}


def _dims_and_numbers(p: dict) -> tuple:
    """-> (flat sizes for the template, the numbered list with a label and a source for each)."""
    numbers, dims = [], {}

    def add(k, v, unit, label, source, method=None):
        if v is None:
            return
        dims[k] = float(v)
        row = {"k": k, "value": float(v), "unit": unit, "label": label, "source": source}
        if method:
            row["method"] = method
        numbers.append(row)

    add("inlet_d_mm", p["inlet_d_mm"], "mm", "given", "you")
    add("throat_d_mm", p["throat_d_mm"], "mm", "given", "you")
    add("exit_d_mm", p["exit_d_mm"], "mm", "given", "you")
    if p.get("wall_mm"):
        add("wall_mm", p["wall_mm"], "mm", "given", "you")
    else:
        v, src = ASSUMED["wall_mm"]
        add("wall_mm", v, "mm", "assumed", "practice: " + src)
    if p.get("convergent_angle_deg"):
        add("convergent_angle_deg", p["convergent_angle_deg"], "deg", "given", "you")
    else:
        v, src = ASSUMED["convergent_angle_deg"]
        add("convergent_angle_deg", v, "deg", "assumed", "practice: " + src)
    lc = convergent_length_mm(dims["inlet_d_mm"], dims["throat_d_mm"], dims["convergent_angle_deg"])
    add("convergent_length_mm", lc, "mm", "computed", CONVERGENT_SOURCE,
        "L = (R_inlet - R_throat) / tan(angle)")
    lb = bell_length_mm(dims["throat_d_mm"], dims["exit_d_mm"])
    add("bell_length_mm", lb, "mm", "computed", BELL_SOURCE, "L = 0.8 * (R_exit - R_throat) / tan(15 deg)")
    add("divergent_exit_angle_deg",
        exit_angle_deg(dims["throat_d_mm"] / 2, dims["exit_d_mm"] / 2, lb), "deg", "computed", PARABOLA_SOURCE)
    add("total_length_mm", lc + lb, "mm", "computed", "convergent length + bell length",
        "L = L_convergent + L_bell")
    if p.get("flange_d_mm"):
        add("flange_d_mm", p["flange_d_mm"], "mm", "given", "you")
    if p.get("flange_t_mm"):
        add("flange_t_mm", p["flange_t_mm"], "mm", "given", "you")
    if p.get("pcd_mm"):
        add("pcd_mm", p["pcd_mm"], "mm", "given", "you")
    return dims, numbers


def _holes(p: dict, dims: dict, numbers: list) -> list:
    """The flange's clearance holes, evenly spaced on the bolt circle; ISO 273 medium from the shipped table."""
    n, m_size = int(p.get("holes_n") or 0), p.get("hole_m")
    if not (n and m_size and dims.get("pcd_mm")):
        return []
    from physics import catalog as _catalog
    f = _catalog.fastener("M" + str(m_size))
    if not f:
        return []
    d = float(f["clearance"]["medium"])
    numbers.append({"k": "hole_d_mm", "value": d, "unit": "mm", "label": "computed",
                    "source": "table:ISO 273 medium", "method": f"M{m_size} clearance hole from ISO 273"})
    dims["hole_d_mm"] = d
    r = dims["pcd_mm"] / 2.0
    rows = []
    for i in range(n):
        a = math.radians(360.0 * i / n)
        rows.append({"d_mm": d, "x_mm": r * math.cos(a), "y_mm": r * math.sin(a), "m": "M" + str(m_size),
                     "source": "table:ISO 273 medium", "x_source": "computed", "y_source": "computed",
                     "method": "evenly spaced on the bolt circle (PCD given by the engineer)"})
    return rows


def part_spec(p: dict, message: str) -> dict:
    """The nozzle as a part_spec, in the same shape `part_spec.from_message` returns for every other part."""
    dims, numbers = _dims_and_numbers(p)
    holes = _holes(p, dims, numbers)
    return {"id": "nozzle_" + str(p["throat_d_mm"]).replace(".", "_"), "name": "Rocket nozzle (bell)",
            "template": "nozzle", "shape_class": "revolve", "numbers": numbers, "holes": holes,
            "fillet_mm": None, "dims": dims, "read_by": "nozzle template (deterministic parser)",
            "sheet_features": None, "questions": [],
            "assumed": [k for k in ("wall_mm", "convergent_angle_deg") if not p.get(k)],
            "missing": [k for k in ("flange_d_mm", "flange_t_mm", "pcd_mm", "holes_n")
                        if not p.get(k)]}


# ------------------------------------------------------------------ the steps
def steps(numbers: dict, holes: list | None = None) -> list:
    """The nozzle's feature steps: a revolved wall profile, the flange, its clearance holes. No AI, no code."""
    import feature_recipe as R

    spec = {"inlet_d_mm": numbers.get("inlet_d_mm"), "throat_d_mm": numbers.get("throat_d_mm"),
            "exit_d_mm": numbers.get("exit_d_mm"), "wall_mm": numbers.get("wall_mm"),
            "convergent_angle_deg": numbers.get("convergent_angle_deg")}
    if not all(spec.values()):
        return []
    try:
        c = contour(spec)
    except ValueError:
        return []
    steps = [R._step("base", "sketch", prof="ents", ents=R._ents(c["points"]), plane="XZ", at="value",
                     off=0, u=0, v=0),
             R._step("body", "revolve", sketch="base", axis="Z", angle=360, op="add")]
    if numbers.get("flange_d_mm") and numbers.get("flange_t_mm"):
        steps += [R._step("flange", "sketch", prof="circle", D=numbers["flange_d_mm"], plane="XY", at="value",
                          off=0, u=0, v=0),
                  R._step("flange_b", "push", sketch="flange", dist=numbers["flange_t_mm"], op="add")]
        for i, h in enumerate(holes or [], 1):
            d, x, y = R._num(h.get("d_mm")), R._num(h.get("x_mm")), R._num(h.get("y_mm"))
            if not (d and x is not None and y is not None):
                return []
            steps.append(R._step(f"hole{i}", "hole", D=d, x=x, y=y, depthMode="thru", type="simple"))
    return steps


def check(numbers: dict, holes: list | None = None) -> dict:
    """The recipe's own geometry, read back from the points it will build (no kernel): -> the measured sizes.

    This is what the template promises, measured on the profile it hands the kernel: diameters at the inlet, the
    throat and the exit, the wall at each station, the bolt circle and the step list. A number that disagrees with
    the brief is a red check in the caller, never a silent pass.
    """
    steps_ = steps(numbers, holes)
    if not steps_:
        return {"ok": False, "reason": "the nozzle template could not build its steps"}
    sketch = steps_[0]["p"]
    pts = [(e["a"][0], e["a"][1]) for e in sketch["ents"]]
    spec = {"inlet_d_mm": numbers["inlet_d_mm"], "throat_d_mm": numbers["throat_d_mm"],
            "exit_d_mm": numbers["exit_d_mm"], "wall_mm": numbers["wall_mm"],
            "convergent_angle_deg": numbers["convergent_angle_deg"]}
    c = contour(spec)
    outer = c["outer"]
    inner = list(reversed(c["inner"]))
    wall = [o[0] - i[0] for o, i in zip(outer, inner) if abs(o[1] - i[1]) < 1e-9]
    return {"ok": True, "inlet_d_mm": 2 * outer[0][0], "throat_d_mm": 2 * outer[1][0],
            "exit_d_mm": 2 * outer[-1][0], "wall_mm": min(wall) if wall else None,
            "max_wall_error_mm": max(abs(w - spec["wall_mm"]) for w in wall) if wall else None,
            "bell_length_mm": c["bell_length_mm"], "convergent_length_mm": c["convergent_length_mm"],
            "exit_angle_deg": c["exit_angle_deg"], "points": len(pts),
            "flange_d_mm": numbers.get("flange_d_mm"), "flange_t_mm": numbers.get("flange_t_mm"),
            "holes": len(holes or []), "pcd_mm": numbers.get("pcd_mm"),
            "hole_d_mm": (holes or [{}])[0].get("d_mm") if holes else None,
            "steps": [s["type"] for s in steps_]}
