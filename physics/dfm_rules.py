"""Manufacturability (DFM) rules for free-form parts, as a table with a source per rule.

Bagian G2 step 4: the manufacturability check must come from a table in the code with its source, never
from the AI. Every number below is a published guideline; `check()` reports pass / fail / not checked and
carries the rule and the source next to each number, so a report can show where a limit comes from.

What this table cannot see: undercuts, tool access, overhang angle and inside corner radius need the
geometry, which lives in the browser kernel. Those checks are reported as `not_checked` with the reason,
never as a pass.
"""
from __future__ import annotations

# ------------------------------------------------------------------ minimum wall, per process and material (mm)
WALL_MIN_MM = {
    "cnc": {"aluminium": 0.8, "steel": 0.8, "stainless": 1.0, "titanium": 1.0, "brass": 0.8,
            "pla": 1.5, "abs": 1.5, "nylon": 1.5},
    "fdm": {"pla": 1.2, "abs": 1.2, "nylon": 1.2, "petg": 1.2,
            "aluminium": 1.2, "steel": 1.2, "stainless": 1.2, "titanium": 1.2, "brass": 1.2},
    "sheet": {"aluminium": 1.0, "steel": 0.5, "stainless": 0.5, "brass": 0.5,
              "pla": 1.0, "abs": 1.0, "nylon": 1.0},
    "weld": {"steel": 3.0, "stainless": 3.0, "aluminium": 2.0,
             "pla": 3.0, "abs": 3.0, "nylon": 3.0, "titanium": 3.0, "brass": 3.0},
    # v0.39 (DFM for any part): SLS and casting were missing, so a part made that way came back "no rule"
    # even though a workshop guideline exists. Both are named as guidelines, never as a standard.
    "sls": {"nylon": 0.8, "pla": 0.8, "abs": 0.8, "aluminium": 0.8, "steel": 0.8, "stainless": 0.8,
            "titanium": 0.8, "brass": 0.8},
    # Bagian 3 (4 Dec 2026): laser powder bed fusion of metals is its own process, not SLS. A metal lattice part
    # and a nylon SLS part do not share a wall limit, and a LPBF nozzle used to be read as SLS.
    "lpbf": {"aluminium": 0.3, "steel": 0.3, "stainless": 0.3, "titanium": 0.3, "brass": 0.3,
             "inconel": 0.3, "nylon": 0.3, "pla": 0.3, "abs": 0.3},
    "cast": {"cast_iron": 3.0, "aluminium": 2.5, "steel": 4.0, "stainless": 4.0, "brass": 1.5,
             "titanium": 2.5, "pla": 3.0, "abs": 3.0, "nylon": 3.0},
    # 21 Dec 2026 (Arya: "tambahkan fitur CAD yang belum ada"): plastic injection molding. Only the resins the
    # Protolabs table names and IDRIS knows as a material; PLA is not an injection resin in that table, so it has no
    # row and the wall is `not_checked`, never borrowed from FDM. See MOLD_RULES for the source.
    "mold": {"abs": 1.143, "nylon": 0.762},
}
# The upper end of the same injection-molding table: a wall thicker than this sinks and voids.
WALL_MAX_MM = {"mold": {"abs": 3.556, "nylon": 2.921}}
# Review of PR #5-#8, item 6: a source may only be quoted when it really contains the number. ISO 2553 is the
# standard for welding SYMBOLS and says nothing about a minimum fillet leg, so it is gone from this table.
# Where the document (and the table or clause) could be pinned down, the rule may fail a part; where it could
# not, the rule says so and its result is a warning, never a failure.
VERIFIED = "verified"
VERIFIED_SERIES = "standard series"
UNVERIFIED = "guideline, source not verified"

# ------------------------------------------------------------------ the tables' names, for a source that can be checked
# Part 3 of 5 Dec 2026: an assumed number must say where it came from in a way a reader can look up. The two tables
# below are IDRIS's own, so each row carries an id, and a report prints that id instead of pointing at a handbook
# page nobody verified: a source that names "Machinery's Handbook, 31st ed." without a table or a page cannot be
# checked, and a number behind it is not traceable.
WALL_TABLE_ID = "idris.dfm.wall_min"
WALL_TABLE_BASIS = ("IDRIS design table, physics/dfm_rules.py WALL_MIN_MM: values from published workshop "
                    "guidelines, each row carrying its own guideline text; a guideline, not a clause in a standard")
# An enclosure whose brief names no process and no wall: no process row applies, so the number is IDRIS's own design
# default, with an id, and it says what it is.
ENCLOSURE_DEFAULT_WALL = {
    "id": "idris.enclosure.wall_default",
    "mm": 3.0,
    "basis": ("IDRIS design default for a machined enclosure: 3 mm is thick enough to hold M3 threads and to mill "
              "flat, and thin enough to keep the part light. It is a design default, not a clause in a standard, "
              "and the engineer can change it."),
    "status": UNVERIFIED,
    "reviewed": "2026-12-05",
}


# AWS D1.1/D1.1M:2025, Clause 7.13, Table 7.7 "Minimum Fillet Weld Sizes" (Table 5.8 in the 2015/2020
# editions), leg length against the base-metal thickness T: T <= 6 mm -> 3 mm, 6 < T <= 12 -> 5 mm,
# 12 < T <= 20 -> 6 mm, T > 20 mm -> 8 mm. T governs by the thicker part joined for a non-low-hydrogen single
# pass, by the thinner part for low-hydrogen processes, and the leg need not exceed the thinner part.
WELD_SOURCE = ("AWS D1.1/D1.1M:2025 Clause 7.13, Table 7.7 (Minimum Fillet Weld Sizes; Table 5.8 in the "
               "2015/2020 editions): minimum fillet leg 3 mm up to 6 mm base-metal thickness, 5 mm up to 12 mm, "
               "6 mm up to 20 mm, 8 mm above 20 mm. The leg need not exceed the thinner part joined.")
WELD_MIN_FILLET_MM = ((6.0, 3.0), (12.0, 5.0), (20.0, 6.0), (None, 8.0))

# P1w (13 Dec 2026): how much room the torch needs between the two faces it welds. No standard gives this number as
# a table for every process, so it is a workshop rule with its source named and its status marked: a narrow angle is
# reported, never failed.
WELD_ACCESS_RULE = {
    "id": "idris.weld.access_angle",
    "min_angle_deg": 45.0,
    "source": ("Welding workshop rule: the torch needs about 45 deg of open angle between the two faces to reach "
               "the root of a fillet; a narrower V cannot be welded from outside without gouging. Marks the torch "
               "access angle, not the included angle of a groove. A workshop rule, not a clause in a standard."),
    "status": UNVERIFIED,
}

WALL_SOURCE = {
    "cnc": {"text": "Machining guideline for thin walls: 0.8 mm aluminium/steel, 1.0 mm stainless/titanium. "
                     "No table or clause in a standard was found for these numbers, so it is a guideline.",
            "status": UNVERIFIED},
    "fdm": {"text": "FDM guideline: minimum wall = 3 x nozzle width (1.2 mm with a 0.4 mm nozzle). A rule of "
                     "thumb, not a clause in a standard.",
            "status": UNVERIFIED},
    "sheet": {"text": "Sheet-metal guideline: one thickness everywhere, minimum 0.5 mm steel/stainless, "
                       "1.0 mm aluminium. A workshop guideline, not a clause in a standard.",
              "status": UNVERIFIED},
    "weld": {"text": WELD_SOURCE, "status": VERIFIED},
    "sls": {"text": "SLS powder-bed guideline: 0.8 mm is the thinnest wall that sinters reliably; thicker is "
                      "needed on tall thin features. A machine-shop rule of thumb, not a clause in a standard.",
            "status": UNVERIFIED},
    # Bagian 3 (4 Dec 2026). The figures are a machine vendor's own design guide (BOLDseries Design Guide 2021: "
    # minimum wall 0.3 mm, minimum vertical hole 0.5 mm, minimum horizontal hole 0.8 mm, unsupported overhang above "
    # 45 deg needs no support), and the standard for the process (ISO/ASTM 52911-1:2019) gives the recommendations "
    # without printing a wall figure. So this is a guideline, marked as one, never a clause in a standard.
    "lpbf": {"text": "PBF-LB/M design guidance: unsupported walls 0.3 mm (0.6 mm when tall and unsupported), "
                      "vertical holes from 0.5 mm, horizontal holes from 0.8 mm; a closed cavity needs powder "
                      "removal holes and an unsupported overhang below 45 deg needs support. ISO/ASTM 52911-1:2019 "
                      "gives the design recommendations; the 0.3/0.6 mm figures are a machine vendor's design guide "
                      "(BOLDseries Design Guide 2021). A guideline, not a clause in a standard.",
            "status": UNVERIFIED},
    "mold": {"text": "Injection-molding guideline: recommended wall by resin, ABS 1.143-3.556 mm, nylon "
                      "0.762-2.921 mm (Protolabs design tip 'Solving Wall Thickness Issues in Molded Parts', "
                      "protolabs.com/resources/design-tips/solving-wall-thickness-issues-in-molded-parts, table "
                      "'Recommended Wall Thickness by Plastic Type', accessed 2026-12-21). A molder's guideline, not "
                      "a clause in a standard.",
             "status": UNVERIFIED},
    "cast": {"text": "Foundry guideline for minimum cast wall, by alloy: about 3 mm for grey cast iron, "
                      "2.5 mm aluminium, 4 mm steel, 1.5 mm brass. A foundry rule of thumb, not a clause in a "
                      "standard.",
             "status": UNVERIFIED},
}


def weld_fillet_min_mm(thickness_mm: float) -> float:
    """The AWS D1.1 Table 7.7 minimum fillet leg for a base-metal thickness. No number is invented here."""
    for limit, leg in WELD_MIN_FILLET_MM:
        if limit is None or thickness_mm <= limit:
            return leg
    return WELD_MIN_FILLET_MM[-1][1]

# ------------------------------------------------------------------ sheet metal (P1s, 13 Dec 2026)
# Two rules the sheet-metal path needs, and neither is a clause in a standard: the bend radius and the hole's
# distance to the bend line are workshop practice. They carry their rule, an id and their status, so a reader can
# see that a failure would be a guideline -- which is why they warn and never fail a part.
SHEET_BEND_RULE = {
    "id": "idris.sheet.bend_radius",
    "ratio": 1.0,
    "source": ("Sheet-metal shop rule: the inside bend radius is at least the sheet thickness (R >= t). A bend "
               "tighter than that stretches the outer fibre past what the material takes and it cracks. A workshop "
               "rule, not a clause in a standard (DIN 6935 gives minimum bending radii as a multiple of the "
               "thickness per material; a shop that holds that table uses its own factor)."),
    "status": UNVERIFIED,
}
SHEET_HOLE_BEND_RULE = {
    "id": "idris.sheet.hole_to_bend",
    "source": ("Sheet-metal shop rule: a hole stays outside the zone the bend stretches, taken here as r + t from "
               "the bend line to the hole EDGE. A hole inside that zone pulls oval or tears as the material flows. "
               "A workshop rule with IDRIS's own clearance, not a clause in a standard, so it warns."),
    "status": UNVERIFIED,
}


def sheet_bend_min_mm(thickness_mm: float) -> float | None:
    """The smallest inside bend radius for a sheet thickness: r = 1.0 x t. None when the thickness is not known."""
    try:
        t = float(thickness_mm)
    except (TypeError, ValueError):
        return None
    return round(SHEET_BEND_RULE["ratio"] * t, 6) if t > 0 else None


def sheet_hole_bend_min_mm(thickness_mm: float, radius_mm: float) -> float | None:
    """The smallest distance from the hole edge to the bend line: r + t."""
    try:
        t, r = float(thickness_mm), float(radius_mm)
    except (TypeError, ValueError):
        return None
    return round(r + t, 6) if (t > 0 and r >= 0) else None


def sheet_checks(*, thickness_mm=None, bend_radius_mm=None, holes=None) -> list:
    """The two sheet-metal rules as findings. A number that was not given is `not_checked`, never a pass."""
    out = []
    t = sheet_bend_min_mm(thickness_mm)
    if t is None:
        out.append(_check("bend_radius", "inside bend radius against the sheet thickness", "not_checked",
                          message="no sheet thickness was given, so the bend radius cannot be judged"))
    else:
        try:
            r = float(bend_radius_mm)
        except (TypeError, ValueError):
            r = None
        if r is None:
            out.append(_check("bend_radius", "inside bend radius against the sheet thickness", "not_checked",
                              limit=t, unit="mm", source=SHEET_BEND_RULE["source"],
                              source_status=SHEET_BEND_RULE["status"],
                              message=f"the sheet is {float(thickness_mm):g} mm and no bend radius was given, so "
                                      f"the {t:g} mm minimum cannot be compared"))
        else:
            ok = r + 1e-9 >= t
            out.append(_check("bend_radius", "inside bend radius against the sheet thickness", "pass" if ok else "warn",
                              value=r, limit=t, unit="mm", source=SHEET_BEND_RULE["source"],
                              source_status=SHEET_BEND_RULE["status"],
                              message=(f"R{r:g} is at least the {t:g} mm sheet thickness" if ok else
                                       f"R{r:g} is below the {t:g} mm sheet thickness: the bend would crack the "
                                       f"outer fibre (a shop rule, so this warns)")))
    rows = []
    for h in (holes or []):
        if not isinstance(h, dict):
            continue
        lim = sheet_hole_bend_min_mm(thickness_mm, h.get("bend_radius_mm") if h.get("bend_radius_mm") is not None
                                     else bend_radius_mm)
        try:
            d = float(h.get("to_bend_mm"))
        except (TypeError, ValueError):
            continue
        if lim is None:
            out.append(_check("hole_to_bend", "hole edge to the bend line", "not_checked", value=d, unit="mm",
                              source=SHEET_HOLE_BEND_RULE["source"],
                              source_status=SHEET_HOLE_BEND_RULE["status"],
                              message=f"the hole sits {d:g} mm from the bend line, but the thickness or the bend "
                                      f"radius is missing, so no minimum can be applied"))
            continue
        ok = d + 1e-9 >= lim
        rows.append({"to_bend_mm": d, "min_mm": lim, "pass": ok})
    if holes is not None:
        if not rows:
            out.append(_check("hole_to_bend", "hole edge to the bend line", "not_checked",
                              source=SHEET_HOLE_BEND_RULE["source"],
                              source_status=SHEET_HOLE_BEND_RULE["status"],
                              message="no hole distance to a bend line was given: the distance needs the hole "
                                      "position and the bend line, so it is not guessed"))
        else:
            bad = [r for r in rows if not r["pass"]]
            out.append(_check("hole_to_bend", "hole edge to the bend line", "warn" if bad else "pass",
                              value=min(r["to_bend_mm"] for r in rows),
                              limit=sheet_hole_bend_min_mm(float(thickness_mm), float(bend_radius_mm)),
                              unit="mm", source=SHEET_HOLE_BEND_RULE["source"],
                              source_status=SHEET_HOLE_BEND_RULE["status"],
                              message=((f"every hole edge is at least {rows[0]['min_mm']:g} mm from its bend line")
                                       if not bad else
                                       (f"{len(bad)} hole(s) sit closer to the bend than the "
                                        f"{bad[0]['min_mm']:g} mm (r + t) zone: the hole pulls oval or tears "
                                        f"(a shop rule, so this warns)")),
                              extra={"holes": rows}))
    return out


# ------------------------------------------------------------------ drilled holes (mm)
# Manual test 21 Dec 2026: the earlier 33-size list missed most of the series (an ISO 273 clearance hole Ø6.6 for M6
# "failed" as having no standard drill). DIN 338 jobber drills are made in 0.05 mm steps to 2.45 mm and 0.1 mm steps
# from 2.5 to 10.0 mm, then 10.2 ... 13.0 mm (the size list of a full DIN 338 metric set, e.g. McMaster-Carr 118-piece
# DIN 338 set: 1.0-2.45 x 0.05, 2.5-10.0 x 0.1, 10.2, 10.5, 10.8, 11.0, 11.2, 11.5, 11.8, 12.0, 12.2, 12.5, 12.8, 13.0;
# Farnell data sheet LDS 1299 lists the same 0.1 mm steps). Above 13 mm the earlier sizes are kept.
DRILL_MM = tuple(sorted(set(
    [round(1.0 + 0.05 * i, 2) for i in range(30)]            # 1.00 ... 2.45
    + [round(2.5 + 0.1 * i, 1) for i in range(76)]           # 2.5 ... 10.0
    + [10.2, 10.5, 10.8, 11.0, 11.2, 11.5, 11.8, 12.0, 12.2, 12.5, 12.8, 13.0, 14.0, 16.0, 18.0, 20.0])))
DRILL_SOURCE = ("DIN 338 / ISO 235 twist-drill (jobber) sizes as sold in a full metric DIN 338 set: 1.0-2.45 mm in 0.05 mm steps, "
                "2.5-10.0 mm in 0.1 mm steps, then 10.2-13.0 mm (McMaster-Carr DIN 338 118-piece set listing; "
                "Farnell LDS 1299 DIN 338 data sheet), and 14/16/18/20 mm. The rule that a hole outside it needs "
                "reaming or milling is a design guideline built on the series.")
DRILL_SOURCE_STATUS = VERIFIED_SERIES
DRILL_TOL_MM = 0.01   # sizes are given to 0.01 mm; the series now steps 0.05/0.1 mm (21 Dec 2026)

# ------------------------------------------------------------------ checks that need the model, not the params
NOT_CHECKED_FROM_PARAMS = (
    ("undercuts", "an undercut needs the mesh; from parameters there is nothing to measure. P1a measures it "
                  "from a triangle mesh in physics/dfm_part.py"),
    ("tool_access", "tool access needs the mesh and the tool axis; it is measured from a triangle mesh in "
                    "physics/dfm_part.py, never from parameters"),
    ("overhang", "overhang angle needs the solid; the CAD kernel is in the browser"),
    ("inside_corner_radius", "the inside corner radius is in the sketch, not in the parameter list"),
)
INSIDE_CORNER_MIN_MM = 3.0                     # radius of a 3 mm cutter: the smallest inside corner CNC can make
INSIDE_CORNER_SOURCE = ("Milling guideline, source not verified: the smallest inside corner radius equals the "
                        "cutter radius (3 mm end mill -> 3 mm). Only the rule is used; the radius itself is read "
                        "from the sketch, so this check stays not_checked.")


def _check(cid: str, name: str, status: str, *, value=None, limit=None, unit: str | None = None,
           source: str | None = None, source_status: str | None = None, message: str = "",
           extra: dict | None = None) -> dict:
    # v0.39.1: the default used to be "mm", which put millimetres on a hole COUNT. A check now states the unit
    # of what it measured: mm for a length, count for a number of features, none when nothing was measured.
    out = {"id": cid, "check": name, "status": status, "unit": unit, "message": message}
    if value is not None:
        out["value"] = value
    if limit is not None:
        out["limit"] = limit
    if source:
        out["source"] = source
    if source_status:
        out["source_status"] = source_status
    if extra:
        out.update(extra)                       # fields a check carries beyond the shared envelope
    return out


def check(cad: dict) -> dict:
    """-> {checks: [...], ok: bool, failed: [...], not_checked: [...]}.

    `ok` is False only when a check that could be made failed; a check that cannot be made is never a pass.
    """
    cad = cad or {}
    process = str(cad.get("process") or "")
    material = str(cad.get("material") or "")
    checks: list[dict] = []

    # 1) minimum wall: every parameter the AI marked as a wall has to hold the process minimum
    walls = [p for p in (cad.get("params") or []) if isinstance(p, dict) and p.get("wall")]
    limit = (WALL_MIN_MM.get(process) or {}).get(material)
    rule = WALL_SOURCE.get(process) or {}
    for p in walls:
        try:
            value = float(p.get("value"))
        except (TypeError, ValueError):
            continue
        label = str(p.get("label") or p.get("k") or "wall")
        if process == "weld":
            # item 6: the minimum fillet leg depends on the base-metal thickness (AWS D1.1 Table 7.7), not on
            # one fixed number; the wall in the parameter list plays that thickness here.
            leg = weld_fillet_min_mm(value)
            ok = value + 1e-9 >= leg
            checks.append(_check("min_wall", f"minimum fillet leg ({label})", "pass" if ok else "fail",
                                 value=value, limit=leg, unit="mm", source=WELD_SOURCE, source_status=VERIFIED,
                                 message=(f"{value:g} mm wall takes at least a {leg:g} mm fillet leg "
                                          f"(AWS D1.1 Table 7.7)" if ok else
                                          f"{value:g} mm wall needs at least a {leg:g} mm fillet leg; this leg "
                                          f"is below the AWS D1.1 Table 7.7 minimum")))
            continue
        if limit is None:
            checks.append(_check("min_wall", f"minimum wall ({label})", "not_checked", value=value, unit="mm",
                                 message=f"no minimum-wall rule for process '{process or 'unknown'}' and "
                                         f"material '{material or 'unknown'}'; not guessed"))
            continue
        ok = value + 1e-9 >= limit
        status = "pass" if ok else ("fail" if rule.get("status") == VERIFIED else "warn")
        message = (f"{value:g} mm >= {limit:g} mm for {process} {material}" if ok else
                   f"{value:g} mm is below the {limit:g} mm "
                   f"{'minimum' if status == 'fail' else 'guideline'} for {process} {material}")
        if status == "warn":
            message += "; the guideline's source is not verified, so this is a warning, not a failure"
        checks.append(_check("min_wall", f"minimum wall ({label})", status, value=value, limit=limit, unit="mm",
                             source=rule.get("text"), source_status=rule.get("status"), message=message))
    if not walls:
        checks.append(_check("min_wall", "minimum wall", "not_checked",
                            message="no parameter was marked as a wall, so no wall can be checked"))

    # 2) drilled holes: a hole diameter that is not in the drill series needs a mill or a reamer
    holes = [h for h in (cad.get("holes") or []) if isinstance(h, dict)]
    if holes:
        # X1b: the check says which diameters it looked at and which drill covers each, so a pass is not just
        # the count signed off -- the engineer can see 6.0 mm -> 6.0 mm drill next to the result.
        checked, by_d = [], {}
        for h in holes:
            try:
                d = round(float(h.get("d")), 3)
            except (TypeError, ValueError):
                continue
            row = by_d.get(d)
            if row is None:
                near = min(DRILL_MM, key=lambda x: abs(x - d))
                row = {"d_mm": d, "standard_drill_mm": near,
                       "in_series": bool(abs(d - near) <= DRILL_TOL_MM), "holes": 0}
                by_d[d] = row
                checked.append(row)
            row["holes"] += 1
        # Manual test 21 Dec 2026: a Ø30 bore failed as "no standard drill for 30 mm", but this table ends at
        # 20 mm; above its end the series says nothing, so such a hole is not judged against it (warned, with the
        # usual way to make it), never failed by a table that does not reach it.
        top = DRILL_MM[-1]
        # Above 13 mm the table holds only 14/16/18/20 of a range that suppliers make in finer steps, so a size
        # between them is warned like one above the table, never failed by a list that does not hold it.
        for row in checked:
            row["above_series"] = (row["d_mm"] > top + DRILL_TOL_MM) or (row["d_mm"] > 13.0 + DRILL_TOL_MM and not row["in_series"])
            if row["above_series"]:
                row["in_series"] = None
        above = [row["d_mm"] for row in checked if row["above_series"]]
        odd = [row["d_mm"] for row in checked if row["in_series"] is False]
        listed = ", ".join(f"{row['d_mm']:g}" for row in checked)
        if not odd and above:
            checks.append(_check("drill_size", "hole diameters in the drill series", "warn",
                                 value=sorted(set(above)), unit="mm", source=DRILL_SOURCE,
                                 source_status=DRILL_SOURCE_STATUS,
                                 message=(f"Ø{', '.join(f'{d:g}' for d in sorted(set(above)))} mm is above 13 mm, where this "
                                          f"drill table holds only 14/16/18/20 mm, so it is not judged as a drilled "
                                          f"hole: check the supplier's large-drill range, or bore or mill it"),
                                 extra={"diameters_mm": checked}))
        elif odd:
            checks.append(_check("drill_size", "hole diameters in the drill series", "fail",
                                 value=sorted(set(odd)), unit="mm", source=DRILL_SOURCE,
                                 source_status=DRILL_SOURCE_STATUS,
                                 message=f"no standard drill for {', '.join(f'{d:g}' for d in sorted(set(odd)))} mm; "
                                         f"mill or ream it, or use the nearest drill diameter",
                                 extra={"diameters_mm": checked}))
        else:
            checks.append(_check("drill_size", "hole diameters in the drill series", "pass",
                                 value=len(holes), unit="count", source=DRILL_SOURCE,
                                 source_status=DRILL_SOURCE_STATUS,
                                 message=f"{len(holes)} hole(s) take a standard drill diameter ({listed} mm)",
                                 extra={"diameters_mm": checked}))
    else:
        checks.append(_check("drill_size", "hole diameters in the drill series", "not_checked",
                             message="no holes were declared, so there is nothing to check"))

    # 3) inside corner radius: known from the process rule, but not measurable from the parameters
    if process == "cnc":
        checks.append(_check("inside_corner_radius", "inside corner radius", "not_checked",
                             limit=INSIDE_CORNER_MIN_MM, unit="mm", source=INSIDE_CORNER_SOURCE,
                             message="the corner radius lives in the sketch; the rule is at least 3 mm for a 3 mm "
                                     "cutter, but it is not measured here"))
    else:
        for cid, why in NOT_CHECKED_FROM_PARAMS[1:]:
            checks.append(_check(cid, cid.replace("_", " "), "not_checked", message=why))

    # 4) sheet metal (P1s): the bend radius and the hole's distance to the bend line, when the caller declares
    #    a sheet block. Both are workshop rules, so they warn: `ok` is unchanged by them.
    if process in ("sheet", "sheet-metal", "sheet_metal", "laser-cut", "waterjet"):
        sh = cad.get("sheet") if isinstance(cad.get("sheet"), dict) else {}
        checks.extend(sheet_checks(thickness_mm=sh.get("thickness_mm"),
                                   bend_radius_mm=sh.get("bend_radius_mm"),
                                   holes=sh.get("holes")))

    failed = [c for c in checks if c["status"] == "fail"]
    warned = [c for c in checks if c["status"] == "warn"]
    return {"checks": checks, "ok": not failed, "failed": failed, "warned": warned,
            "not_checked": [c for c in checks if c["status"] == "not_checked"]}


# ------------------------------------------------------------------ a closed internal cavity (Part 3a, 5 Dec 2026)
# The review of #95-#98 found the enclosure brief run to `done` with an "internal pocket" built as a void shut inside
# the body. For a machined part that is not a part: no cutter reaches it. The rule is not in the parameter table
# above because it needs the solid - `cad_worker/dfm.mjs` reads the built mesh - but its numbers and its words live
# here, so the solver has one place to quote and the worker is sent the same ones (`cavity_request`).
CAVITY_RULE = {
    "id": "idris.dfm.closed_cavity",
    "check": "closed internal cavity",
    "no_tool_access": {
        "message": "closed internal cavity cannot be machined: no tool access",
        "processes": ("cnc", "cnc-3-axis", "3-axis", "cnc-5-axis", "5-axis", "turning", "milling", "drilling",
                      "sheet", "sheet-metal", "laser-cut", "waterjet", "cast", "casting"),
        "source": ("Machining, sheet-metal and core-less casting guidelines: a pocket is made from an open face. A "
                   "closed internal cavity has no tool access, so it cannot be machined (turning, 3-axis or 5-axis "
                   "milling), formed from sheet, or cast without a core. A workshop rule, not a clause in a standard."),
        "fit": "open the cavity from one face: a shell, or a pocket cut in from the top",
    },
    "powder_bed": {
        "message": "closed cavity without powder escape hole",
        "processes": ("lpbf", "slm", "dmls", "pbf-lb", "metal-am"),
        # The same LPBF row `design_flow.LPBF_LIMITS` already carries, and the 0.5 mm figure from WALL_SOURCE["lpbf"].
        "powder_escape_min_mm": 0.5,
        "source": ("ISO/ASTM 52911-1:2019 (design recommendations, powder removal) and Ceccanti et al., IOP Conf. "
                   "Ser. Mater. Sci. Eng. 1038 (2021) 012065: every closed cavity in a PBF-LB/M part needs powder "
                   "exit holes. The smallest hole PBF-LB/M prints reliably is 0.5 mm (WALL_SOURCE[\"lpbf\"])."),
        "fit": "add a powder escape hole of at least 0.5 mm from the cavity to the outside",
    },
    "status": UNVERIFIED,
}


def cavity_request(process: str | None, assumed: bool = False) -> dict:
    """What the CAD worker is asked for, so both sides judge with the same numbers (Part 3a).

    `assumed` is True when the brief named no process and the default (a machined part) is what applies; the worker
    says so in the check's message instead of presenting a default as the engineer's word.
    """
    return {"process": str(process or "cnc"), "assumed": bool(assumed),
            "powder_escape_min_mm": CAVITY_RULE["powder_bed"]["powder_escape_min_mm"]}


def summary(dfm: dict) -> str:
    """One line for the answer and the report: what the table decided, with the rule that decided it."""
    if not isinstance(dfm, dict):
        return "Manufacturability: not checked."
    failed = dfm.get("failed") or []
    warned = dfm.get("warned") or []
    parts = []
    if failed:
        parts.append("FAILED — " + "; ".join(f"{c['check']}: {c['message']}" for c in failed[:3]))
    if warned:
        parts.append(f"{len(warned)} warning(s) — " + "; ".join(f"{c['check']}: {c['message']}" for c in warned[:3]))
    if parts:
        return "Manufacturability: " + "; ".join(parts)
    passed = [c for c in (dfm.get("checks") or []) if c["status"] == "pass"]
    return (f"Manufacturability: {len(passed)} rule(s) passed"
            + (f", {len(dfm.get('not_checked') or [])} not checked" if dfm.get("not_checked") else "") + ".")


# ------------------------------------------------------------------ plastic injection molding (21 Dec 2026)
# Every number here is a molder's published guideline, named with its page, so each rule WARNS and never fails a
# part. The wall range itself is WALL_MIN_MM["mold"] / WALL_MAX_MM["mold"] with WALL_SOURCE["mold"].
# IDRIS Castcheck (#9, 22 Dec 2026): sand/die casting rows beside the existing wall minimum and draft.
CAST_RULES = {
    "inside_corner": {
        "id": "idris.cast.inside_radius", "ratio_of_thicker": 1.0 / 3.0,
        "source": ("eFunda, Sand Casting Design (efunda.com/processes/metal_processing/sand_casting_design.cfm, "
                   "accessed 2026-12-22): where sections change, use a transition radius of 1/3 of the thicker "
                   "section. Taken here as 1/3 of the 75th-percentile measured wall. A foundry guideline, not a "
                   "clause in a standard."),
    },
    "uniform_wall": {
        "id": "idris.cast.wall_spread",
        "source": ("Casting guides ask for uniform walls and gradual transitions (Engineers Edge, Design for Sand "
                   "Casting; TFG USA, Sand Casting Design Guide, accessed 2026-12-22) but give no numeric ratio, so "
                   "the measured spread is reported and not judged."),
    },
    "core": {
        "id": "idris.cast.straight_pull",
        "source": ("Two-part mold read from the mesh: a face neither mold half reaches along the pull direction "
                   "needs a core or a loose piece. Geometric definition; a core is normal practice in casting but "
                   "adds cost, so it warns."),
    },
    "status": UNVERIFIED,
}

MOLD_RULES = {
    "draft": {
        "id": "idris.mold.draft", "min_deg": 0.5,
        "source": ("Protolabs design tip 'Solving Wall Thickness Issues in Molded Parts' (accessed 2026-12-21): "
                   "include at least 0.5 deg of draft on all vertical faces; deep features may need up to 2 deg. "
                   "A molder's guideline, not a clause in a standard."),
    },
    "uniform_wall": {
        "id": "idris.mold.wall_ratio", "max_ratio": 3.0,
        "source": ("Fictiv injection-molding specifications (fictiv.com/specifications/injection-molding, accessed "
                   "2026-12-21): keep the wall uniform; wall transitions at most 3:1, core out thick areas. Taken "
                   "here as the 75th- over the 25th-percentile measured wall. A molder's guideline, not a clause in "
                   "a standard."),
    },
    "inside_corner": {
        "id": "idris.mold.inside_radius", "ratio_of_wall": 0.5,
        "source": ("Protolabs 'A Beginner's Guide to Injection Moulding' (accessed 2026-12-21): radii of 0.5-1 x "
                   "the wall thickness at all inside corners. A molder's guideline, not a clause in a standard."),
    },
    "undercut": {
        "id": "idris.mold.straight_pull",
        "source": ("Straight-pull two-part mold, read from the mesh: a face the mold can release has a line of "
                   "sight out of the part along the pull direction or against it; a face neither half reaches is "
                   "an undercut that needs a side action or a redesign. Geometric definition; whether a side action "
                   "is acceptable is the molder's decision, so it warns."),
    },
    "status": UNVERIFIED,
}

