"""IDRIS Layup (#16, 21 Dec 2026): classical lamination theory (CLT) and first-ply failure of a flat laminate.

Units: moduli and stresses in MPa, thickness in mm, line forces N in N/mm, line moments M in N*mm/mm.

Sources (formulas as written in the textbooks):
  * Reduced stiffness Q and transformed Q-bar: Kaw, Mechanics of Composite Materials, 2nd ed. (2006), eq. 2.93 and
    2.104; Jones, Mechanics of Composite Materials, 2nd ed. (1999), sec. 2.6.
  * ABD matrices: Kaw eq. 4.28-4.29 (A = sum Qbar (z_k - z_k-1), B = 1/2 sum Qbar (z_k^2 - z_k-1^2),
    D = 1/3 sum Qbar (z_k^3 - z_k-1^3)), z measured from the mid-plane.
  * Failure: maximum stress, Tsai-Hill and Tsai-Wu (Kaw sec. 2.8). Tsai-Wu F12 = -1/2 sqrt(F11 F22) (Tsai & Hahn
    1980), an assumption named in the result.

Validity: thin flat laminate, plane stress, perfect bonding, linear elastic plies, first-ply failure. Not covered:
interlaminar and free-edge stress, temperature and moisture strain, progressive failure, curvature of a shell.
"""
import math

import numpy as np

# T300/5208 carbon/epoxy (Tsai & Hahn 1980; the material of Kaw's worked examples): E1, E2, G12 in MPa.
MATERIALS = {
    "T300/5208": {"E1": 181000.0, "E2": 10300.0, "G12": 7170.0, "nu12": 0.28,
                  "Xt": 1500.0, "Xc": 1500.0, "Yt": 40.0, "Yc": 246.0, "S": 68.0,
                  "source": "Tsai & Hahn (1980), as tabulated in Kaw (2006) Table 2.1/2.3"},
    "E-glass/epoxy": {"E1": 38600.0, "E2": 8270.0, "G12": 4140.0, "nu12": 0.26,
                      "Xt": 1062.0, "Xc": 610.0, "Yt": 31.0, "Yc": 118.0, "S": 72.0,
                      "source": "Scotchply 1002 (Tsai & Hahn 1980), as tabulated in Kaw (2006) Table 2.1/2.3"},
}
STRENGTH_KEYS = ("Xt", "Xc", "Yt", "Yc", "S")


def ply_material(spec) -> dict:
    """A preset name or a dict with E1, E2, G12, nu12 (and optionally strengths). Raises ValueError."""
    if isinstance(spec, str):
        if spec not in MATERIALS:
            raise ValueError(f"unknown ply material '{spec}'; known: {', '.join(MATERIALS)} (or give E1, E2, G12, nu12)")
        return dict(MATERIALS[spec], name=spec)
    if not isinstance(spec, dict):
        raise ValueError("material must be a preset name or an object with E1, E2, G12, nu12")
    m = {}
    for k in ("E1", "E2", "G12", "nu12"):
        if spec.get(k) is None:
            raise ValueError(f"material: '{k}' is required")
        m[k] = float(spec[k])
        if not math.isfinite(m[k]) or m[k] <= 0:
            raise ValueError(f"material: '{k}' must be a positive number")
    if m["nu12"] ** 2 * m["E2"] / m["E1"] >= 1.0:
        raise ValueError("material: nu12^2 * E2/E1 must be below 1 (otherwise the ply is not physically stable)")
    for k in STRENGTH_KEYS:
        if spec.get(k) is not None:
            v = abs(float(spec[k]))
            if not math.isfinite(v) or v <= 0:
                raise ValueError(f"material: strength '{k}' must be a positive number")
            m[k] = v
    m["name"] = str(spec.get("name") or "custom")
    m["source"] = str(spec.get("source") or "given by the engineer")
    return m


def q_matrix(m) -> np.ndarray:
    """Reduced stiffness of a ply in its own axes (1 = fibre)."""
    nu21 = m["nu12"] * m["E2"] / m["E1"]
    d = 1.0 - m["nu12"] * nu21
    return np.array([[m["E1"] / d, m["nu12"] * m["E2"] / d, 0.0],
                     [m["nu12"] * m["E2"] / d, m["E2"] / d, 0.0],
                     [0.0, 0.0, m["G12"]]])


def q_bar(Q, theta_deg) -> np.ndarray:
    """Transformed reduced stiffness of a ply at angle theta (Kaw eq. 2.104)."""
    c, s = math.cos(math.radians(theta_deg)), math.sin(math.radians(theta_deg))
    Q11, Q12, Q22, Q66 = Q[0, 0], Q[0, 1], Q[1, 1], Q[2, 2]
    c2, s2, c4, s4 = c * c, s * s, c ** 4, s ** 4
    b11 = Q11 * c4 + Q22 * s4 + 2 * (Q12 + 2 * Q66) * s2 * c2
    b12 = (Q11 + Q22 - 4 * Q66) * s2 * c2 + Q12 * (c4 + s4)
    b22 = Q11 * s4 + Q22 * c4 + 2 * (Q12 + 2 * Q66) * s2 * c2
    b16 = (Q11 - Q12 - 2 * Q66) * c ** 3 * s - (Q22 - Q12 - 2 * Q66) * s ** 3 * c
    b26 = (Q11 - Q12 - 2 * Q66) * c * s ** 3 - (Q22 - Q12 - 2 * Q66) * c ** 3 * s
    b66 = (Q11 + Q22 - 2 * Q12 - 2 * Q66) * s2 * c2 + Q66 * (s4 + c4)
    return np.array([[b11, b12, b16], [b12, b22, b26], [b16, b26, b66]])


def _t_stress(theta_deg) -> np.ndarray:
    """Global (x, y, xy) stress -> ply (1, 2, 12) stress."""
    c, s = math.cos(math.radians(theta_deg)), math.sin(math.radians(theta_deg))
    return np.array([[c * c, s * s, 2 * s * c], [s * s, c * c, -2 * s * c], [-s * c, s * c, c * c - s * s]])


def abd(plies, mats) -> dict:
    """plies: [{angle, thickness}] from the bottom (z = -h/2) to the top. mats: one material dict per ply."""
    h = sum(p["thickness"] for p in plies)
    z = [-h / 2.0]
    for p in plies:
        z.append(z[-1] + p["thickness"])
    A, B, D = np.zeros((3, 3)), np.zeros((3, 3)), np.zeros((3, 3))
    qbars = []
    for k, (p, m) in enumerate(zip(plies, mats)):
        Qb = q_bar(q_matrix(m), p["angle"])
        qbars.append(Qb)
        A += Qb * (z[k + 1] - z[k])
        B += Qb * (z[k + 1] ** 2 - z[k] ** 2) / 2.0
        D += Qb * (z[k + 1] ** 3 - z[k] ** 3) / 3.0
    return {"A": A, "B": B, "D": D, "z": z, "h": h, "qbars": qbars}


def _tsai_wu_terms(m):
    F1 = 1 / m["Xt"] - 1 / m["Xc"]
    F2 = 1 / m["Yt"] - 1 / m["Yc"]
    F11, F22, F66 = 1 / (m["Xt"] * m["Xc"]), 1 / (m["Yt"] * m["Yc"]), 1 / m["S"] ** 2
    F12 = -0.5 * math.sqrt(F11 * F22)
    return F1, F2, F11, F22, F66, F12


def strength_ratios(sig, m) -> dict:
    """Strength ratio R (the load multiplier at which the ply fails, R >= 1 means it holds) per criterion.

    For max stress and Tsai-Hill R follows directly; for Tsai-Wu it is the positive root of a R^2 + b R - 1 = 0.
    """
    s1, s2, t12 = sig
    out = {}
    lims = [(m["Xt"] if s1 >= 0 else m["Xc"], s1), (m["Yt"] if s2 >= 0 else m["Yc"], s2), (m["S"], t12)]
    ratios = [lim / abs(v) for lim, v in lims if abs(v) > 1e-12]
    out["max_stress"] = min(ratios) if ratios else math.inf
    X = m["Xt"] if s1 >= 0 else m["Xc"]
    Y = m["Yt"] if s2 >= 0 else m["Yc"]
    th = (s1 / X) ** 2 - s1 * s2 / X ** 2 + (s2 / Y) ** 2 + (t12 / m["S"]) ** 2
    out["tsai_hill"] = 1 / math.sqrt(th) if th > 1e-24 else math.inf
    F1, F2, F11, F22, F66, F12 = _tsai_wu_terms(m)
    a = F11 * s1 ** 2 + F22 * s2 ** 2 + F66 * t12 ** 2 + 2 * F12 * s1 * s2
    b = F1 * s1 + F2 * s2
    if a > 1e-24:
        out["tsai_wu"] = (-b + math.sqrt(b * b + 4 * a)) / (2 * a)
    elif b > 1e-24:
        out["tsai_wu"] = 1 / b
    else:
        out["tsai_wu"] = math.inf
    return out


def analyse(plies, mats, N=(0.0, 0.0, 0.0), M=(0.0, 0.0, 0.0)) -> dict:
    lam = abd(plies, mats)
    A, B, D, z = lam["A"], lam["B"], lam["D"], lam["z"]
    K = np.block([[A, B], [B, D]])
    load = np.concatenate([np.asarray(N, float), np.asarray(M, float)])
    sol = np.linalg.solve(K, load)
    eps0, kap = sol[:3], sol[3:]
    a = np.linalg.inv(A)
    h = lam["h"]
    eff = {"Ex_MPa": 1 / (h * a[0, 0]), "Ey_MPa": 1 / (h * a[1, 1]), "Gxy_MPa": 1 / (h * a[2, 2]),
           "nuxy": -a[0, 1] / a[0, 0]}
    rows = []
    for k, (p, m) in enumerate(zip(plies, mats)):
        T = _t_stress(p["angle"])
        for where, zz in (("bottom", z[k]), ("top", z[k + 1])):
            eps = eps0 + zz * kap
            sxy = lam["qbars"][k] @ eps
            s12 = T @ sxy
            row = {"ply": k + 1, "angle_deg": p["angle"], "position": where, "z_mm": zz,
                   "stress_global_MPa": sxy.tolist(), "stress_ply_MPa": s12.tolist()}
            if all(key in m for key in STRENGTH_KEYS):
                row["strength_ratio"] = strength_ratios(s12, m)
            rows.append(row)
    return {"A": A, "B": B, "D": D, "h": h, "z": z, "midplane_strain": eps0, "curvature_per_mm": kap,
            "effective": eff, "plies": rows, "symmetric": bool(np.allclose(B, 0.0, atol=1e-9 * max(1.0, np.abs(A).max())))}
