"""Assembly-level judges R1-R3 (specs: perintah hakim rakitan, 23 Dec 2026).

The gear rating is strong; the dangers found on the 23 Dec VTOL gearbox were at assembly level:
cover screws that did not reach the thread, dip lubrication at ~30 m/s, and an NBR lip seal past its
speed. Each function returns plain dicts: {"name", "status": pass | fail | not_checked, "value",
"limit", "unit", "message", "source", "fix"}. A limit without a source on file is never invented:
the check is then `not_checked` with the reason.

R1 fastener engagement: geometry only (does the screw reach the thread, does it bottom out, is it
   longer than what it clamps). Whether the engaged length is ENOUGH needs the minimum engagement of
   VDI 2230 Blatt 1, which is not on file: `not_checked`, with the practical rule of physics.catalog
   shown as information, never as the limit.
R2 lubrication method from the pitch-line velocity: splash needs at least 3 m/s (KHK Gear Technical
   Reference, 13.1, p. 705). The upper speed for splash is a chart in that reference (Table 13.1-1,
   p. 704) that is not on file as numbers, and AGMA 9005 / ISO/TR 13593 are not on file: without a
   limit given with its source, the upper check is `not_checked`.
R3 lip seal surface speed v = pi d n against the seal's catalogue limit: SKF HMS5 / HMSA10 (NBR RG,
   FKM V) up to 14 m/s (SKF PUB SE/P2 06234/5 EN, June 2013); SKF TR/5/ML/PTV (PTFE) 18 m/s at up to
   0.5 bar (SKF seal data sheet TR/5/ML/PTV). Shaft requirements of the same publication are a
   mandatory note.
"""
from __future__ import annotations

import math

from .bolted_joint import METRIC
from .catalog import ENGAGEMENT_D

ISO4762_LENGTHS = (6, 8, 10, 12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 80, 90, 100)


def _row(name, status, value, limit, unit, message, source, fix=None):
    return {"name": name, "status": status, "value": value, "limit": limit, "unit": unit,
            "message": message, "source": source, "fix": fix}


# -- R1 ----------------------------------------------------------------------------------------------
def fastener_engagement(size, screw_length_mm, clamp_mm, thread_depth_mm, washer_mm=0.0,
                        hole_material="aluminium", joint="bolted joint"):
    """Engaged thread length Le = screw length - clamped thickness - washer, against the tapped hole."""
    if size not in METRIC:
        raise ValueError(f"unknown screw size {size!r}")
    d = METRIC[size][0]
    Lb, tc, tw, Lt = float(screw_length_mm), float(clamp_mm), float(washer_mm), float(thread_depth_mm)
    Le = Lb - tc - tw
    src_geo = "geometry: Le = screw length - clamped thickness - washer"
    rows = []
    if Le <= 0:
        need = tc + tw + max(1.0, ENGAGEMENT_D.get(hole_material, 1.5)) * d
        # the fix length uses the practical engagement rule (physics.catalog, not a standard) as a target only
        fix = next((L for L in ISO4762_LENGTHS if L >= need and L - tc - tw <= Lt), None)
        rows.append(_row(f"{joint}: screw reaches the thread", "fail", round(Le, 3), 0.0, "mm",
                         f"the screw does not reach the thread (baut tidak mencapai ulir): {size}x{Lb:g} through "
                         f"{tc + tw:g} mm leaves {Le:.1f} mm in the tapped hole", src_geo,
                         {"screw": f"ISO 4762 {size}x{fix}",
                          "basis": "shortest ISO 4762 length giving the practical engagement rule (not a standard) "
                                   "without bottoming"} if fix else
                         {"note": "no ISO 4762 length fits both the clamp and the thread depth"}))
        return rows
    rows.append(_row(f"{joint}: screw reaches the thread", "pass", round(Le, 3), 0.0, "mm",
                     f"{Le:.1f} mm of thread engaged", src_geo))
    if Le > Lt:
        rows.append(_row(f"{joint}: screw does not bottom out", "fail", round(Le, 3), Lt, "mm",
                         f"the screw bottoms out: it needs {Le:.1f} mm of thread, the tapped hole has {Lt:.1f} mm",
                         "geometry: engaged length <= thread depth of the tapped hole",
                         {"screw": "shorter screw or deeper thread"}))
    else:
        rows.append(_row(f"{joint}: screw does not bottom out", "pass", round(Le, 3), Lt, "mm",
                         f"{Lt - Le:.1f} mm of thread left below the screw",
                         "geometry: engaged length <= thread depth of the tapped hole"))
    rule = ENGAGEMENT_D.get(hole_material)
    rows.append(_row(f"{joint}: engaged length is enough", "not_checked", round(Le, 3), None, "mm",
                     "the minimum engagement of VDI 2230 Blatt 1 is not on file, so this is not judged"
                     + (f"; the practical rule {rule:g}·d = {rule * d:.1f} mm in {hole_material} (not a standard) "
                        "is shown for information" if rule else ""),
                     "VDI 2230 Blatt 1 (minimum engagement) - not on file",
                     {"note": "steel thread insert if the aluminium thread is too short"}))
    return rows


# -- R2 ----------------------------------------------------------------------------------------------
SPLASH_MIN_MS = 3.0
SPLASH_MIN_SOURCE = "KHK Gear Technical Reference, 13.1 Methods of Lubrication, p. 705: splash needs at least 3 m/s"


def lubrication_method(stages, method="splash", splash_limit_ms=None, splash_limit_source=None):
    """stages: [{"stage", "pitch_line_velocity_ms"}]; method: splash | jet | grease."""
    method = (method or "splash").lower()
    rows = []
    for st in stages:
        v = float(st["pitch_line_velocity_ms"])
        label = f"stage {st.get('stage', '?')} ({v:.1f} m/s)"
        if method == "splash":
            if v < SPLASH_MIN_MS:
                rows.append(_row(f"lubrication {label}: splash reaches the mesh", "fail", round(v, 3), SPLASH_MIN_MS,
                                 "m/s", f"{v:.1f} m/s is below the {SPLASH_MIN_MS:g} m/s splash needs",
                                 SPLASH_MIN_SOURCE, {"method": "grease or forced circulation"}))
            else:
                rows.append(_row(f"lubrication {label}: splash reaches the mesh", "pass", round(v, 3), SPLASH_MIN_MS,
                                 "m/s", f"{v:.1f} m/s >= {SPLASH_MIN_MS:g} m/s", SPLASH_MIN_SOURCE))
            if splash_limit_ms is not None and splash_limit_source:
                lim = float(splash_limit_ms)
                ok = v <= lim
                rows.append(_row(f"lubrication {label}: splash below its upper speed", "pass" if ok else "fail",
                                 round(v, 3), lim, "m/s",
                                 f"{v:.1f} m/s {'<=' if ok else '>'} {lim:g} m/s" + ("" if ok else
                                 ": splash is not adequate, use jet lubrication (pump, filter, nozzle at the mesh)"),
                                 str(splash_limit_source), None if ok else {"method": "jet"}))
            else:
                rows.append(_row(f"lubrication {label}: splash below its upper speed", "not_checked", round(v, 3), None,
                                 "m/s", "the upper speed for splash lubrication is not on file (KHK Table 13.1-1, p. 704, "
                                 "is a chart; AGMA 9005 / ISO/TR 13593 are not on file): give the limit with its source",
                                 "not on file"))
        elif method == "jet":
            rows.append(_row(f"lubrication {label}: jet oil flow", "not_checked", round(v, 3), None, "m/s",
                             "the minimum oil flow per mesh is not on file", "not on file"))
        else:
            rows.append(_row(f"lubrication {label}: {method}", "not_checked", round(v, 3), None, "m/s",
                             f"no rule on file for {method} lubrication", "not on file"))
    return rows


# -- R3 ----------------------------------------------------------------------------------------------
SKF_HMS5 = "SKF Radial shaft seals HMS5 and HMSA10, PUB SE/P2 06234/5 EN, June 2013"
SHAFT_NOTE = ("shaft at the lip: tolerance h11, Ra 0.2-0.5 um, Rz 1.2-3 um, at least 45 HRC, plunge ground "
              "(no lead) - " + SKF_HMS5)
SEALS = {
    "HMS5 RG (NBR)": {"max_ms": 14.0, "max_bar": 0.5, "material": "NBR", "source": SKF_HMS5},
    "HMSA10 RG (NBR)": {"max_ms": 14.0, "max_bar": 0.5, "material": "NBR", "source": SKF_HMS5},
    "HMS5 V (FKM)": {"max_ms": 14.0, "max_bar": 0.5, "material": "FKM", "source": SKF_HMS5},
    "TR/5/ML/PTV (PTFE)": {"max_ms": 18.0, "max_bar": 0.5, "material": "PTFE",
                           "source": "SKF seal data sheet TR/5/ML/PTV: recommended max 0.5 bar, 18 m/s"},
}
DEFAULT_SEAL = "HMS5 RG (NBR)"


def seal_speed(shaft_d_mm, rpm, seal=None, submerged=False, below=None):
    """Surface speed at the lip against the seal's catalogue limit."""
    assumed = seal is None
    name = seal or DEFAULT_SEAL
    if name not in SEALS:
        return [_row("lip seal speed", "not_checked", None, None, "m/s",
                     f"no catalogue limit on file for seal {name!r}", "not on file")]
    s = SEALS[name]
    v = math.pi * float(shaft_d_mm) * float(rpm) / 60000.0
    ok = v <= s["max_ms"]
    fix = None
    if not ok:
        better = [k for k, x in SEALS.items() if x["max_ms"] >= v]
        fix = {"seal": better or ["no seal on file reaches this speed: a lower speed at the seal or a "
                                  "non-contact seal"], "note": "check the size is made in that design"}
    row = _row(f"lip seal Ø{shaft_d_mm:g} at {rpm:g} rpm", "pass" if ok else "fail", round(v, 3), s["max_ms"], "m/s",
               f"v = π·d·n = {v:.2f} m/s {'<=' if ok else '>'} {s['max_ms']:g} m/s for {name}"
               + (" (seal assumed: IDRIS default)" if assumed else ""), s["source"], fix)
    row["note"] = SHAFT_NOTE
    rows = [row]
    if submerged:
        rows.append(_row("lip seal below the oil level", "fail" if below else "not_checked", None, None, "",
                         "the seal sits under the oil: a leak goes straight onto "
                         + (str(below) if below else "the part below (name it to judge)"),
                         "mounting orientation (R5)"))
    return rows


def summary(rows):
    st = [r["status"] for r in rows]
    return "fail" if "fail" in st else ("not_checked" if "not_checked" in st else "pass")


def _seal_for(seal, shaft_name, v):
    """seal: one name for every shaft, or {shaft name: seal name}; default: the variant's housing_params.seals."""
    if isinstance(seal, dict):
        return seal.get(shaft_name)
    if seal:
        return seal
    return ((v.get("housing_params") or {}).get("seals") or {}).get(shaft_name)


def variant_checks(v, method=None, seal=None, thrust_n=None, target_h=5000.0):
    """R2 and R3 on a generated variant (R1 needs the cover screws, which the variant does not carry yet).

    Lubrication: the IDRIS housing is an oil bath, so splash is the method unless one is given (shown as
    assumed). Seals: one lip seal where the input and the output shaft leave the housing, on the journal
    diameter (the stub the coupling sits on is not modelled separately), the IDRIS default seal unless given.
    """
    rows = []
    stages = [s for s in (v.get("stages_detail") or []) if s.get("pitch_line_velocity_ms") is not None]
    if stages:
        rows += lubrication_method(stages, method or "splash")
    shafts = v.get("shafts") or []
    for sh in (shafts[0], shafts[-1]) if len(shafts) > 1 else shafts:
        d = sh.get("journal_diameter_mm") or sh.get("diameter_in_model_mm")
        if d and sh.get("rpm"):
            for r in seal_speed(d, sh["rpm"], _seal_for(seal, sh.get("name"), v)):
                r["shaft"] = sh.get("name")
                rows.append(r)
    if v.get("thermal_screen"):
        used = sorted({_seal_for(seal, sh.get("name"), v) or DEFAULT_SEAL for sh in shafts}) or [DEFAULT_SEAL]
        hb = heat_balance(v["thermal_screen"], used[0])
        rows += hb
        for extra in used[1:]:
            rows += [r for r in heat_balance(v["thermal_screen"], extra) if r["name"].startswith("oil temperature at the seal")]
    if thrust_n:
        out_sh = shafts[-1] if shafts else {}
        # the thrust is carried by the locating bearing (A); the floating bearing takes radial load only
        locating = [b for b in out_sh.get("bearings") or [] if b.get("position", "A") == "A"] or (out_sh.get("bearings") or [])[:1]
        for br in locating:
            rows += bearing_thrust(br.get("designation"), br.get("radial_load_n") or 0.0, float(thrust_n),
                                   out_sh.get("rpm") or 0.0, target_h)
    return {"verdict": summary(rows) if rows else "not_checked", "checks": rows,
            "assumed": [x for x in (None if method else "lubrication method splash (IDRIS oil-bath housing)",
                                    None if seal else f"lip seal {DEFAULT_SEAL} (IDRIS default)",
                                    "seal on the journal diameter") if x],
            "not_checked": [x for x in ("R1 cover screws and R5 mounting orientation: judged on the assembly "
                                        "(/generate-assembly)", None if thrust_n else
                                        "R6 bearing thrust: no output thrust given (goals.output_thrust_n)") if x]}


# -- R4 ----------------------------------------------------------------------------------------------
SEAL_TEMP_C = {"HMS5 RG (NBR)": (100.0, 120.0), "HMSA10 RG (NBR)": (100.0, 120.0), "HMS5 V (FKM)": (100.0, 120.0)}
SEAL_TEMP_SOURCE = SKF_HMS5 + ": -40 to +100 C, short periods up to 120 C (no separate FKM range is printed)"


def heat_balance(thermal_screen, seal=None):
    """R4 from the existing lumped screen (goal_engine.thermal_screen): no second heat model.

    Natural convection within the oil limit passes. Above it, the screen's own cooling measure (fan, fins,
    oil cooler) is part of the answer: with a measure that brings the oil within the limit the check passes
    and names the measure as required; with none it fails (no cooling, still air). The oil temperature
    that results is also held against the continuous temperature of the seal (SKF HMS5 publication).
    """
    if not thermal_screen:
        return [_row("heat balance", "not_checked", None, None, "C", "no thermal screen on this variant", "-")]
    t_nat = float(thermal_screen["oil_temp_natural_c"])
    lim = float(thermal_screen.get("limit_c"))
    meas = thermal_screen.get("measure") or {}
    src = "goal_engine.thermal_screen (" + str(thermal_screen.get("heat_basis", "")) + ")"
    if t_nat <= lim:
        t = t_nat
        rows = [_row("oil temperature (heat balance)", "pass", round(t, 1), lim, "C",
                     f"steady oil {t:.0f} C <= {lim:g} C at natural convection", src)]
    elif meas.get("oil_temp_c") is not None and float(meas["oil_temp_c"]) <= lim:
        t = float(meas["oil_temp_c"])
        rows = [_row("oil temperature (heat balance)", "pass", round(t, 1), lim, "C",
                     f"{t_nat:.0f} C at natural convection; with {meas.get('label')} {t:.0f} C <= {lim:g} C "
                     "(the measure is required)", src, {"required": meas.get("label")})]
    else:
        t = t_nat
        rows = [_row("oil temperature (heat balance)", "fail", round(t, 1), lim, "C",
                     f"steady oil {t:.0f} C > {lim:g} C and no allowed cooling measure brings it within the limit",
                     src, {"measure": "oil cooler, fins or forced air (allow cooling), or a lower loss"})]
    name = seal or DEFAULT_SEAL
    if name not in SEAL_TEMP_C:
        rows.append(_row(f"oil temperature at the seal ({name})", "not_checked", round(t, 1), None, "C",
                         f"the continuous temperature of {name} is not on file", "not on file"))
    if name in SEAL_TEMP_C:
        cont = SEAL_TEMP_C[name][0]
        rows.append(_row(f"oil temperature at the seal ({name})", "pass" if t <= cont else "fail", round(t, 1), cont, "C",
                         f"{t:.0f} C {'<=' if t <= cont else '>'} {cont:g} C continuous", SEAL_TEMP_SOURCE,
                         None if t <= cont else {"seal": "a seal rated hotter (check the catalogue) or cooling"}))
    return rows


# -- R5 ----------------------------------------------------------------------------------------------
PORT_TOL_MM = 10.0     # geometric criterion: a port within 10 mm of the highest / lowest point of the oil space


def mounting_orientation(ports, interior, gravity=None, shaft_axis=(0, 0, 1), bearings_height=None,
                         lubrication="splash"):
    """ports: {"breather": xyz, "drain": xyz, "level": xyz} (missing = None); interior: [[x0,y0,z0],[x1,y1,z1]].

    gravity is the direction of g in the model frame; not given -> (0, -1, 0), shown as assumed.
    """
    import numpy as np
    assumed = gravity is None
    g = np.array(gravity if gravity is not None else (0.0, -1.0, 0.0), float)
    g = g / np.linalg.norm(g)
    up = -g
    lo, hi = np.array(interior[0], float), np.array(interior[1], float)
    corners = [np.array([a, b, c]) for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])]
    hs = [float(up @ c) for c in corners]
    top, bottom = max(hs), min(hs)
    tag = " (orientation assumed: gravity along -y, shafts horizontal)" if assumed else ""
    src = f"geometry: port within {PORT_TOL_MM:g} mm of the highest / lowest point of the oil space"
    rows = []
    b = ports.get("breather")
    if b is None:
        rows.append(_row("breather", "fail", None, None, "mm", "no breather: the housing cannot vent" + tag, src,
                         {"port": "breather at the highest point"}))
    else:
        hb = float(up @ np.array(b, float))
        ok = hb >= top - PORT_TOL_MM
        rows.append(_row("breather at the highest point", "pass" if ok else "fail", round(top - hb, 2), PORT_TOL_MM, "mm",
                         (f"breather {top - hb:.0f} mm below the top of the oil space" if hb < top else
                          "breather at the top of the oil space") + tag, src,
                         None if ok else {"port": "move the breather to the top in this orientation"}))
    d = ports.get("drain")
    if d is None:
        rows.append(_row("drain", "fail", None, None, "mm", "no drain plug" + tag, src, {"port": "drain at the lowest point"}))
    else:
        hd = float(up @ np.array(d, float))
        ok = hd <= bottom + PORT_TOL_MM
        rows.append(_row("drain at the lowest point", "pass" if ok else "fail", round(hd - bottom, 2), PORT_TOL_MM, "mm",
                         f"drain {hd - bottom:.0f} mm above the sump" + tag, src,
                         None if ok else {"port": "move the drain to the lowest point in this orientation"}))
    ax = np.array(shaft_axis, float)
    vertical = abs(float(ax @ g)) / np.linalg.norm(ax) > 0.9
    if vertical and lubrication == "splash" and bearings_height:
        top_b = max(float(up @ np.array(p, float)) for p in bearings_height)
        rows.append(_row("top bearing reaches the oil", "fail", round(top_b - bottom, 1), None, "mm",
                         "shafts are vertical: the top bearing sits above the oil bath and splash does not reach it",
                         "geometry: vertical shafts with an oil bath", {"lubrication": "jet to the top bearing, or "
                                                                          "grease-lubricated sealed bearings there"}))
    return rows


# -- R6 ----------------------------------------------------------------------------------------------
def bearing_thrust(designation, Fr_n, Fa_n, rpm, target_h):
    """Life of a deep-groove ball bearing under radial + axial load (ISO 281 / Shigley eq. 11-12)."""
    from .bearings import DEEP_GROOVE, equivalent_load, life_hours, XY_BASIS
    if designation not in DEEP_GROOVE:
        return [_row(f"bearing {designation} with thrust", "not_checked", None, None, "h",
                     f"{designation} is not in the deep-groove catalogue on file", "-")]
    d, D, B, C_kn, C0_kn = DEEP_GROOVE[designation]
    r = float(Fa_n) / (C0_kn * 1000.0)
    if r > 0.56:
        return [_row(f"bearing {designation} with thrust", "not_checked", round(r, 4), 0.56, "Fa/C0",
                     f"Fa/C0 = {r:.3f} is beyond the X/Y table (0.56): a deep-groove bearing is outside its range",
                     XY_BASIS, {"bearing": "angular contact or tapered roller pair"})]
    eq = equivalent_load(float(Fr_n), float(Fa_n), C0_kn * 1000.0)
    L = life_hours(C_kn * 1000.0, eq["P"], float(rpm))
    ok = L >= float(target_h)
    return [_row(f"bearing {designation} with thrust {Fa_n:g} N", "pass" if ok else "fail", round(L, 0), float(target_h), "h",
                 f"P = {eq['X']:.2f}·Fr + {eq['Y']:.2f}·Fa = {eq['P']:.0f} N, L10 = {L:.0f} h "
                 f"{'>=' if ok else '<'} {target_h:g} h", XY_BASIS,
                 None if ok else {"bearing": "angular contact ball bearing pair or tapered roller bearings for the thrust"})]


# -- automatic replacement (Arya, 23 Dec 2026: "kenapa gak diganti dengan yang bisa?") ---------------------
def auto_fix(v, thrust_n=None, target_h=5000.0, method=None):
    """Run the checks; where a failure is only a wrong catalogue part and a sourced part on file passes, put that
    part in and check again. Today: the lip seal (R3) -> the lowest-rated seal on file whose speed limit covers
    the lip speed. Bearings under thrust are chosen with the thrust by the shaft design itself (variant_shafts).
    Nothing else is replaced: heat without allowed cooling, splash below 3 m/s and the screws stay failures for the
    engineer. -> {"checks": <variant_checks>, "fixes": [...], "seals": {shaft: seal}}"""
    seals = dict(((v.get("housing_params") or {}).get("seals") or {}))
    fixes = []
    for _ in range(3):
        res = variant_checks(v, method=method, seal=seals or None, thrust_n=thrust_n, target_h=target_h)
        changed = False
        for r in res["checks"]:
            if r["status"] != "fail" or not r["name"].startswith("lip seal Ø") or not r.get("shaft"):
                continue
            vel = float(r["value"])
            ok = sorted((x["max_ms"], k) for k, x in SEALS.items() if x["max_ms"] >= vel)
            if not ok:
                continue
            new = ok[0][1]
            old = seals.get(r["shaft"]) or DEFAULT_SEAL
            if new == old:
                continue
            seals[r["shaft"]] = new
            fixes.append({"what": "lip seal", "shaft": r["shaft"], "from": old, "to": new,
                          "why": f"{vel:.2f} m/s at the lip > {r['limit']:g} m/s for {old}",
                          "limit_after": SEALS[new]["max_ms"], "source": SEALS[new]["source"],
                          "note": "max 0.5 bar at the lip; " + SHAFT_NOTE})
            changed = True
        if not changed:
            return {"checks": res, "fixes": fixes, "seals": seals}
    return {"checks": res, "fixes": fixes, "seals": seals}
