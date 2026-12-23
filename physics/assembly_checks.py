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


def variant_checks(v, method=None, seal=None):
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
            for r in seal_speed(d, sh["rpm"], seal):
                r["shaft"] = sh.get("name")
                rows.append(r)
    return {"verdict": summary(rows) if rows else "not_checked", "checks": rows,
            "assumed": [x for x in (None if method else "lubrication method splash (IDRIS oil-bath housing)",
                                    None if seal else f"lip seal {DEFAULT_SEAL} (IDRIS default)",
                                    "seal on the journal diameter") if x],
            "not_checked": ["R1 cover screw engagement (the variant does not carry the cover screws yet)",
                            "R4 heat balance, R5 mounting orientation, R6 bearing thrust (later items)"]}
