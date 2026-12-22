"""IDRIS Geartrain (#5): rating of one simple planetary stage (spur). See physics/planetary.py for the sources."""
import math

from ace_core import SolverSpec, Benchmark, Check, register
from physics import gears as G
from physics import planetary as P


def _run(p):
    m, zs, zp, n = float(p["module_mm"]), int(p["z_sun"]), int(p["z_planet"]), int(p["planets"])
    b = float(p["face_width_mm"])
    try:
        r = P.rate(float(p["power_kw"]), float(p["sun_rpm"]), m, zs, zp, n, b,
                   material=p.get("material", "AMS6265"), q_v=int(p.get("gear_quality_qv", 7)),
                   k_gamma=float(p.get("k_gamma", 1.15)), clearance_mm=float(p.get("planet_clearance_mm", 1.0)))
    except (ValueError, KeyError) as e:
        return {"ok": False, "errors": [str(e)]}
    geo = r["geometry"]
    sfb_min = float(p.get("min_sf_bending", 1.4))
    sfh_min = float(p.get("min_sf_contact", 1.1))
    checks = [
        Check("equal planet spacing ((z_s + z_r) / N whole)", 1.0 if geo["equal_spacing"] else 0.0, 1.0, "-", "min",
              note=f"(z_s + z_r)/N = {geo['spacing_value']:g}"),
        Check("gap between neighbouring planets", geo["neighbour_gap_mm"], geo["clearance_mm"], "mm", "min",
              note="2 a sin(pi/N) - d_a,planet"),
    ]
    warnings = []
    nc = "" if r["kv_valid"] else "not_checked"
    why = ("" if r["kv_valid"] else f"mesh speed {r['mesh_velocity_ms']:.1f} m/s is above the AGMA K_v validity "
           f"limit {r['kv_velocity_limit_ms']:.1f} m/s for Q_v {r['q_v']}: raise gear_quality_qv")
    if why:
        warnings.append(why)
    sp, pr = r["meshes"]
    checks += [
        Check("contact SF sun-planet (ISO 6336-2)", sp["sf_contact"], sfh_min, "-", "min", note=why, status=nc),
        Check("contact SF planet-ring (ISO 6336-2)", pr["sf_contact"], sfh_min, "-", "min", note=why, status=nc),
        Check("bending SF sun (ISO 6336-3)", sp["sf_bending_sun"], sfb_min, "-", "min", note=why, status=nc),
        Check("bending SF planet, reversed load Y_M 0.7 (ISO 6336-3)", sp["sf_bending_planet"], sfb_min, "-", "min",
              note=why, status=nc),
        Check("bending SF ring", 0.0, sfb_min, "-", "min",
              note="internal tooth form factor not implemented", status="not_checked"),
        Check("scuffing (ISO/TS 6336-20)", 0.0, 1.0, "-", "min",
              note="flash/integral temperature method not implemented", status="not_checked"),
    ]
    if p.get("k_gamma") is None:
        warnings.append("Mesh load factor K_gamma 1.15 is an assumption (load sharing between planets depends on "
                        "the floating member and accuracy, ISO 6336-1 / AGMA 6123); give k_gamma.")
    warnings.append("Spur planets, standard gears (no profile shift). Not covered: helical planets, ring bending, "
                    "scuffing, planet bearing life, ring rim thickness - those rows are not_checked.")
    ratio_target = p.get("ratio")
    if ratio_target:
        err = geo["ratio"] / float(ratio_target) - 1.0
        checks.append(Check("ratio error", abs(err) * 100, float(p.get("max_ratio_error_pct", 3.0)), "%", "max",
                            note=f"actual ratio {geo['ratio']:.4f}"))
    out = {**r, "ratio": geo["ratio"]}
    return {"outputs": out, "checks": checks, "warnings": warnings}


EX = {"power_kw": 60.0, "sun_rpm": 12000.0, "module_mm": 1.5, "z_sun": 24, "z_planet": 36, "planets": 3,
      "face_width_mm": 30.0, "material": "AMS6265", "gear_quality_qv": 10, "k_gamma": 1.15, "ratio": 5.0}
# hand values for the example
_zr = 24 + 2 * 36
_a = 1.5 * (24 + 36) / 2

register(SolverSpec(
    name="planetary_stage", version="0.1.0", domain="mechanical", fidelity="L1",
    summary="IDRIS Geartrain: one simple planetary stage (sun in, ring fixed, carrier out, spur) - ratio, "
            "assembly conditions, load per planet, ISO 6336 contact on both meshes and bending of sun and planet "
            "(planet as idler, Y_M 0.7), AGMA K_v with its speed limit. Ring bending and scuffing not_checked.",
    method="Willis ratio; Lynwander assembly conditions; ISO 6336-2/-3 basic forms as physics/gears.py; AGMA "
           "2001-D04 K_v in the carrier frame",
    schema={
        "power_kw": {"type": "number", "exclusive_min": 0, "max": 50000, "required": True},
        "sun_rpm": {"type": "number", "exclusive_min": 0, "max": 100000, "required": True},
        "module_mm": {"type": "number", "min": 0.3, "max": 30, "required": True},
        "z_sun": {"type": "integer", "min": 12, "max": 200, "required": True},
        "z_planet": {"type": "integer", "min": 12, "max": 200, "required": True},
        "planets": {"type": "integer", "min": 2, "max": 12, "required": True},
        "face_width_mm": {"type": "number", "exclusive_min": 0, "max": 1000, "required": True},
        "material": {"type": "string", "enum": list(G.GEAR_MATERIALS), "default": "AMS6265"},
        "gear_quality_qv": {"type": "integer", "min": 6, "max": 11, "default": 7},
        "k_gamma": {"type": "number", "min": 1.0, "max": 2.0},
        "planet_clearance_mm": {"type": "number", "min": 0, "max": 50, "default": 1.0},
        "min_sf_bending": {"type": "number", "min": 0.8, "max": 5, "default": 1.4},
        "min_sf_contact": {"type": "number", "min": 0.8, "max": 5, "default": 1.1},
        "ratio": {"type": "number", "exclusive_min": 1},
        "max_ratio_error_pct": {"type": "number", "min": 0, "max": 50, "default": 3.0},
    },
    run=_run,
    benchmarks=[
        Benchmark("willis-and-assembly",
                  "Exact geometry (textbook identities, not a published case): z_s 24, z_p 36, N 3, m 1.5 -> "
                  "z_r = 96, ratio = 1 + 96/24 = 5, a = 45 mm, neighbour gap = 2*45*sin(60 deg) - 1.5*38 = 20.94 mm",
                  dict(EX, ratio=5.0),
                  {"outputs.geometry.z_ring": _zr, "outputs.ratio": 1 + _zr / 24,
                   "outputs.geometry.neighbour_gap_mm": 2 * _a * math.sin(math.pi / 3) - 1.5 * 38}, 1e-4),
    ],
    limitations=["one simple stage, ring fixed, spur gears, standard (no profile shift)",
                 "ring bending, scuffing (ISO/TS 6336-20), planet bearings and rim thickness are not_checked",
                 "K_gamma (load sharing) is the engineer's or a labelled assumption",
                 "internal-mesh Z_eps uses the external contact ratio of the same teeth (conservative)"],
    example=EX,
))
