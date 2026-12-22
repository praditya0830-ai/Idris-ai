"""IDRIS Geartrain (#5, 22 Dec 2026): one simple planetary stage - sun in, ring fixed, carrier out. Spur gears.

Sources:
  * Ratio (Willis): i = 1 + z_r / z_s with the ring fixed (Müller, Epicyclic Drive Trains, 1982, ch. 2).
  * Assembly conditions for standard gears of one module (Lynwander, Gear Drive Systems, 1983, ch. 5; KHK
    Technical Reference "planetary gear" conditions):
      coaxial           z_r = z_s + 2 z_p
      equal spacing     (z_s + z_r) / N is a whole number
      neighbours        2 a sin(pi / N) > d_a,planet + clearance,  a = m (z_s + z_p) / 2,  d_a = m (z_p + 2)
  * Contact stress ISO 6336-2 (basic form, as physics/gears.py): sigma_H = Z_H Z_E Z_eps sqrt(K F_t / (b d_1)
    (u +/- 1)/u), "+" external (sun-planet), "-" internal (planet-ring), d_1 = the smaller gear of the mesh.
  * Bending ISO 6336-3 (as physics/gears.py, "iso" method): sigma_F = F_t K / (b m) Y_F Y_S Y_eps. A planet is
    loaded on both flanks (an idler), so its permissible bending stress is multiplied by Y_M = 0.7 (ISO 6336-3,
    mean stress influence factor for fully reversed loading).
  * Load per planet: F_t = 2000 T_sun / (d_sun N) * K_gamma; K_gamma (mesh load factor, ISO 6336-1 / AGMA 6123) is
    given by the engineer or a labelled assumption.
  * Dynamic factor K_v: AGMA 2001-D04 with its validity limit, in the carrier frame (the mesh speed is the
    sun's speed relative to the carrier).

Not covered (said in the result): helical planets, profile shift, ring bending (internal tooth form factor),
scuffing (ISO/TS 6336-20 flash/integral temperature), planet bearing life, ring rim thickness.
"""
import math

from . import gears as G
from .toothform import tooth_form

Y_M_IDLER = 0.7


def kv_agma(v_ms: float, q_v: int) -> float:
    B = 0.25 * (12 - q_v) ** (2.0 / 3.0)
    A = 50.0 + 56.0 * (1.0 - B)
    return ((A + math.sqrt(200.0 * v_ms)) / A) ** B


def kv_limit(q_v: int) -> float:
    B = 0.25 * (12 - q_v) ** (2.0 / 3.0)
    A = 50.0 + 56.0 * (1.0 - B)
    return (A + (q_v - 3)) ** 2 / 200.0


def geometry(m, zs, zp, n_planets, clearance_mm=1.0):
    zr = zs + 2 * zp
    a = m * (zs + zp) / 2.0
    da_p = m * (zp + 2)
    spacing = (zs + zr) / n_planets
    neighbour_gap = 2.0 * a * math.sin(math.pi / n_planets) - da_p
    return {"z_ring": zr, "ratio": 1.0 + zr / zs, "center_distance_mm": a, "d_sun_mm": m * zs,
            "d_planet_mm": m * zp, "d_ring_mm": m * zr, "da_planet_mm": da_p,
            "equal_spacing": abs(spacing - round(spacing)) < 1e-9, "spacing_value": spacing,
            "neighbour_gap_mm": neighbour_gap, "neighbours_clear": neighbour_gap > clearance_mm,
            "clearance_mm": clearance_mm}


def rate(power_kw, n_sun_rpm, m, zs, zp, n_planets, b, material="AMS6265", q_v=7, k_gamma=1.15,
         k_a=G.K_A, k_hbeta=G.K_M, clearance_mm=1.0):
    gm = G.GEAR_MATERIALS[material]
    geo = geometry(m, zs, zp, n_planets, clearance_mm)
    zr = geo["z_ring"]
    t_sun = 9549.0 * power_kw / n_sun_rpm
    n_carrier = n_sun_rpm / geo["ratio"]
    n_rel = n_sun_rpm - n_carrier                          # sun relative to the carrier
    v = math.pi * geo["d_sun_mm"] * n_rel / 60000.0
    v_max = kv_limit(q_v)
    kv = kv_agma(v, q_v)
    k = k_a * kv * k_hbeta * k_gamma
    ft = 2000.0 * t_sun / (geo["d_sun_mm"] * n_planets)    # per planet, before K_gamma (K_gamma is in k)
    out = {"geometry": geo, "sun_torque_nm": t_sun, "carrier_rpm": n_carrier, "carrier_torque_nm":
           t_sun * geo["ratio"], "mesh_velocity_ms": v, "kv": kv, "kv_velocity_limit_ms": v_max,
           "kv_valid": v <= v_max + 1e-9, "q_v": q_v, "k_gamma": k_gamma, "ft_per_planet_N": ft,
           "planet_rpm_relative": n_rel * zs / zp, "meshes": []}
    lim_h = gm["sigma_H_lim"]
    lim_f = gm["sigma_F_lim"] * G.Y_ST
    # sun - planet (external): the smaller gear is the "pinion"
    z1, z2 = (zs, zp) if zs <= zp else (zp, zs)
    u = z2 / z1
    eps = G.contact_ratio(m, z1, z2)
    z_eps = G.contact_ratio_factor(eps)
    sh = G.ZE * G.ZH * z_eps * math.sqrt(k * ft / (b * m * z1) * (u + 1.0) / u)
    y_eps = 0.25 + 0.75 / eps
    ts, tp = tooth_form(zs), tooth_form(zp)
    sf_sun = ft * k / (b * m) * ts["YF"] * ts["YS"] * y_eps
    sf_pl = ft * k / (b * m) * tp["YF"] * tp["YS"] * y_eps
    out["meshes"].append({"mesh": "sun-planet", "type": "external", "u": u, "contact_ratio": eps,
                          "sigma_H_MPa": sh, "sf_contact": lim_h / sh,
                          "sigma_F_sun_MPa": sf_sun, "sf_bending_sun": lim_f / sf_sun,
                          "sigma_F_planet_MPa": sf_pl, "sf_bending_planet": lim_f * Y_M_IDLER / sf_pl})
    # planet - ring (internal): contact with (u - 1)/u, u = z_r / z_p. Internal contact ratio is not in gears.py,
    # so the external ratio of the same tooth numbers is used for Z_eps (conservative: internal meshes have a
    # larger contact ratio, which lowers Z_eps).
    u_r = zr / zp
    sh_r = G.ZE * G.ZH * z_eps * math.sqrt(k * ft / (b * m * zp) * (u_r - 1.0) / u_r)
    out["meshes"].append({"mesh": "planet-ring", "type": "internal", "u": u_r, "sigma_H_MPa": sh_r,
                          "sf_contact": lim_h / sh_r, "sf_bending_ring": None,
                          "ring_bending": "not_checked: the internal tooth form factor is not implemented"})
    out["sf_contact_min"] = min(x["sf_contact"] for x in out["meshes"])
    out["sf_bending_min"] = min(out["meshes"][0]["sf_bending_sun"], out["meshes"][0]["sf_bending_planet"])
    return out
