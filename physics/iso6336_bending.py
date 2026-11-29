"""ISO 6336-3 tooth-root bending rating for the pair that ISO 6336-2 pitting already rated.

The point of this module is composition, not a new method: `physics.iso6336.rate_pair` computes the loads
(F_t), the geometry (eps_alpha, eps_beta, beta_b, z_n) and the load factors (K_A, K_v, K_Fbeta, K_Falpha),
and this module applies ISO 6336-3 to the same numbers:

    sigma_F0 = F_t / (b mn) * Y_F * Y_S * Y_eps * Y_beta          (nominal root stress)
    sigma_F  = sigma_F0 * K_A * K_v * K_Fbeta * K_Falpha          (root stress)
    sigma_FP = sigma_Flim * Y_ST * Y_NT * Y_drelT * Y_RrelT * Y_X  (permissible)
    S_F      = sigma_FP / sigma_F

Y_F and Y_S come from the generated tooth flank (`physics.toothform`), on the virtual spur gear at z_n, and
that module is bencharked against the ISO 6336-3 closed-form equations (within 0.5 % for z = 17..200). The
remaining factors are the standard's: Y_ST = 2.0 (reference test gear), Y_eps = 0.25 + 0.75/eps_alpha_n,
Y_beta = 1 - eps_beta * beta / 120 (eps_beta capped at 1), Y_B = 1 (solid blank), Y_DT = 1 (no deep tooth),
Y_drelT = Y_RrelT = Y_X = 1 unless the engineer says otherwise.

What this is NOT: a copy of ISO/TR 6336-30 Annex A's printed S_F. That table is not transcribed here, so the
benchmark in tests/test_gear_pair_bending.py is (a) the ISO 6336-3 closed-form factor equations, (b) the
stress/safety identities recomputed independently in the test, and (c) the unchanged pitting results of the
existing ISO/TR 6336-30 Example 1 check. A user who wants the TR's own S_F should read it beside this answer.
"""
from __future__ import annotations

import math

from .toothform import tooth_form, iso_closed_form

Y_ST = 2.0          # ISO 6336-3: stress correction factor of the reference test gear
Y_B = 1.0           # solid gear blank
Y_DT = 1.0          # no deep tooth (s_R > 0.5 h_t assumed, as the solver's limitations say)


def _factors(zn: float, x: float = 0.0) -> dict:
    """Y_F and Y_S at the virtual tooth count; the integer z the generator needs is reported, not hidden."""
    z_use = max(7, int(round(zn)))
    gen = tooth_form(z_use)
    ref = iso_closed_form(z_use)
    return {"z_used": z_use, "Y_F": gen["YF"], "Y_S": gen["YS"],
            "Y_F_iso_closed_form": ref["YF"], "Y_S_iso_closed_form": ref["YS"],
            "Y_F_error_pct": (gen["YF"] - ref["YF"]) / ref["YF"] * 100.0,
            "Y_S_error_pct": (gen["YS"] - ref["YS"]) / ref["YS"] * 100.0}


def rate_bending(p: dict, contact: dict) -> dict:
    """Add the bending section to a `rate_pair` answer. `p` carries the pair and the bending inputs."""
    g = contact["outputs"]["geometry"]
    f = contact["outputs"]["factors"]
    ft = contact["outputs"]["loads"]["F_t"]
    b, mn = float(p["b"]), float(p["mn"])
    beta_deg = float(p.get("beta_deg", 0.0))
    e_a, e_b = g["eps_alpha"], g["eps_beta"]

    # Y_eps uses the virtual contact ratio: eps_alpha_n = eps_alpha / cos^2(beta_b)
    bb = math.radians(g["beta_b_deg"])
    e_an = e_a / (math.cos(bb) ** 2)
    y_eps = 0.25 + 0.75 / max(e_an, 1e-9)
    # Y_beta: ISO 6336-3 for helical gears; eps_beta is capped at 1, and the result is floored at 0.75
    y_beta_raw = 1.0 - min(e_b, 1.0) * beta_deg / 120.0
    y_beta = max(0.75, y_beta_raw)

    pin = _factors(g["z_n1"], p.get("x1", 0.0))
    wheel = _factors(g["z_n2"], p.get("x2", 0.0))
    k = f["K_A"] * f["K_v"] * f["K_Fbeta"] * f["K_Falpha"]

    def one(row, s_flim, y_nt, y_extra):
        s_f0 = ft / (b * mn) * row["Y_F"] * row["Y_S"] * y_eps * y_beta
        s_f = s_f0 * k
        s_fp = s_flim * Y_ST * y_nt * y_extra
        return {"sigma_F0_MPa": round(s_f0, 3), "sigma_F_MPa": round(s_f, 3),
                "sigma_FP_MPa": round(s_fp, 3), "S_F": round(s_fp / s_f, 4) if s_f > 0 else None}

    s_flim1 = float(p["sigma_Flim1"])
    s_flim2 = float(p.get("sigma_Flim2", s_flim1))
    y_nt1 = float(p.get("Y_NT1", 1.0))
    y_nt2 = float(p.get("Y_NT2", y_nt1))
    y_extra = float(p.get("Y_deltaRelT", 1.0)) * float(p.get("Y_RrelT", 1.0)) * float(p.get("Y_X", 1.0))
    s_fmin = float(p.get("S_Fmin", 1.0))

    p1, p2 = one(pin, s_flim1, y_nt1, y_extra), one(wheel, s_flim2, y_nt2, y_extra)
    out = {"sigma_Flim1_MPa": s_flim1, "sigma_Flim2_MPa": s_flim2,
           "Y_ST": Y_ST, "Y_NT1": y_nt1, "Y_NT2": y_nt2, "Y_eps": round(y_eps, 4),
           "Y_beta": round(y_beta, 4), "Y_beta_raw": round(y_beta_raw, 4), "Y_B": Y_B, "Y_DT": Y_DT,
           "eps_alpha_n": round(e_an, 4), "K": round(k, 4),
           "pinion": {**{kk: (round(vv, 5) if isinstance(vv, float) else vv) for kk, vv in pin.items()}, **p1},
           "wheel": {**{kk: (round(vv, 5) if isinstance(vv, float) else vv) for kk, vv in wheel.items()}, **p2},
           "S_Fmin": s_fmin, "ok": min(p1["S_F"], p2["S_F"]) >= s_fmin}
    return out
