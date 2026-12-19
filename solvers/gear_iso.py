"""ISO 6336-3 tooth-form factors as an ACE solver (benchmark for the "iso6336" reference)."""
from ace_core import SolverSpec, Benchmark, Check, register
from physics.toothform import tooth_form, iso_closed_form
import materials


def _diam_row(name, value, requested):
    """A numeric diameter check only when a target is requested; no target is not a judgment."""
    v = round(float(value), 6)
    lim = round(float(requested), 6)
    tol = 1e-6 * max(1.0, abs(lim))
    if abs(v - lim) <= tol:
        return Check(name, v, lim, "mm", "max", "matches the requested diameter")
    kind = "max" if lim < v else "min"
    return Check(name, v, lim, "mm", kind, "module does not match the requested diameter (conflict)")


def _run(p):
    z = int(p["teeth"])
    t = tooth_form(z)
    outputs = {"YF": round(t["YF"], 4), "YS": round(t["YS"], 4), "YFS": round(t["YF"] * t["YS"], 4),
               "sFn_over_m": round(t["sFn"], 4), "hFe_over_m": round(t["hFe"], 4),
               "rhoF_over_m": round(t["rhoF"], 4)}
    checks = []
    if p.get("module_mm") is not None:
        m = float(p["module_mm"])
        pitch = m * z
        tip = m * (z + 2)
        root = m * (z - 2.5)
        outputs.update({"module_mm": m, "pitch_diameter_mm": round(pitch, 6), "tip_diameter_mm": round(tip, 6)})
        if p.get("face_width_mm") is not None:
            outputs["face_width_mm"] = float(p["face_width_mm"])
        if p.get("requested_pitch_diameter_mm") is not None:
            checks.append(_diam_row("pitch diameter Ø = m·z", pitch, p.get("pitch_diameter_mm")))
        if p.get("pitch_diameter_mm") is not None:
            checks.append(_diam_row("pitch diameter Ø = m·z", pitch, p.get("pitch_diameter_mm")))
        if p.get("tip_diameter_mm") is not None:
            checks.append(_diam_row("tip diameter Ø = m·(z+2)", tip, p.get("tip_diameter_mm")))
        if p.get("bore_mm") is not None:
            bore = float(p["bore_mm"])
            outputs["bore_mm"] = bore
            outputs["root_diameter_mm"] = round(root, 6)
            rim = (root - bore) / 2.0
            ht = 2.25 * m
            ratio = rim / ht if ht > 0 else None
            outputs["rim_mm"] = round(rim, 6)
            outputs["h_t_mm"] = round(ht, 6)
            if ratio is not None:
                outputs["rim_ratio"] = round(ratio, 6)
                # D1: ISO 6336-3 rim factor Y_B. Thresholds 1.2 and 0.5 are not quoted from a source read
                # in this repo, so the label is honestly assumed, not standard.
                label = ("assumed — ISO 6336-3 (Y_B): thresholds s_R/h_t 1.2 and 0.5 are from the brief; "
                         "the standard text was not read in this repo")
                outputs["rim_check_label"] = label
                if ratio >= 1.2:
                    rim_status = "pass"
                    rim_note = f"{label}; s_R/h_t = {ratio:.4f} >= 1.2, Y_B = 1"
                elif ratio >= 0.5:
                    rim_status = "warning"
                    rim_note = f"{label}; s_R/h_t = {ratio:.4f} in [0.5, 1.2), root strength falls (Y_B > 1)"
                else:
                    rim_status = "fail"
                    rim_note = f"{label}; s_R/h_t = {ratio:.4f} < 0.5, outside the ISO 6336-3 method range"
                checks.append(Check("rim thickness s_R/h_t (ISO 6336-3 Y_B)", round(ratio, 6), 1.2, "-", "min",
                                    rim_note, status=rim_status))
                if rim_status == "warning":
                    outputs.setdefault("verdict_warnings", []).append("rim thickness s_R/h_t: " + rim_note)
            # A4: bore is limited by the root diameter df = m·(z - 2.5), not the tip diameter.
            checks.append(Check("bore fits inside root diameter", round(bore, 6), round(root, 6), "mm", "max",
                                "bore < root diameter; rim = (df - bore)/2 is reported in outputs.rim_mm"))
    if p.get("material"):
        # PR M (brief 64): the material is named and resolved against the sourced catalog, but a tooth-form
        # factor is not a rating. Without torque/rpm/life no ISO 6336 rating is claimed.
        got = materials.from_text(str(p["material"])) or materials.resolve(str(p["material"]))
        outputs["material"] = str(p["material"])[:60]
        outputs["material_known"] = bool(got.get("known"))
        outputs["material_grade"] = got.get("grade")
        outputs["material_catalog"] = got.get("catalog")
        outputs["material_density_kg_m3"] = got.get("density_kg_m3")
        outputs["material_density_source"] = got.get("density_source")
        outputs["material_condition"] = got.get("condition")
        outputs["material_strength_source"] = got.get("strength_source")
        note = ("rating ISO 6336 belum dicek (not_checked): torsi/rpm/umur tidak disebut, jadi faktor bentuk gigi "
                "YF/YS bukan rating kekuatan; material " +
                (str(got.get("grade")) if got.get("known") else f"{p['material']} tidak ada di katalog material"))
        outputs.setdefault("verdict_warnings", []).append(note)
        checks.append(Check("gear rating ISO 6336", 0.0, 0.0, "-", "max", note, status="not_checked"))
    return {"outputs": outputs, "checks": checks}


_ref = {z: iso_closed_form(z) for z in (17, 20, 50, 100)}

register(SolverSpec(
    name="gear_tooth_form_iso", version="0.3.0", domain="machine_elements", fidelity="L0",
    summary="Tooth form factor Y_F and stress correction factor Y_S of a spur gear (load at the tooth tip), "
            "from the trochoid root generated by the ISO 53 basic rack (x = 0).",
    method="Numerical trochoid of the rack tip (ρfP = 0.38 m, hfP = 1.25 m, α = 20°), 30° tangent critical section, "
           "ISO 6336-3 Y_F and Y_S formulas; with module_mm, cross-checks pitch Ø = m·z and tip Ø = m·(z+2)",
    schema={"teeth": {"type": "integer", "min": 12, "max": 400, "required": True},
            "module_mm": {"type": "number", "exclusive_min": 0, "max": 100,
                          "desc": "module m in mm; adds pitch Ø = m·z and tip Ø = m·(z+2) checks"},
            "face_width_mm": {"type": "number", "exclusive_min": 0, "max": 1000},
            "bore_mm": {"type": "number", "exclusive_min": 0, "max": 2000},
            "pitch_diameter_mm": {"type": "number", "exclusive_min": 0, "max": 100000,
                                  "desc": "requested pitch diameter; a mismatch with m·z fails the check"},
            "tip_diameter_mm": {"type": "number", "exclusive_min": 0, "max": 100000,
                                "desc": "requested tip diameter; a mismatch with m·(z+2) fails the check"},
            "material": {"type": "string",
                         "desc": "gear material as written (e.g. 4140); resolved against the sourced catalog, "
                                 "rating stays not_checked without torque/rpm"}},
    run=_run,
    benchmarks=[Benchmark(f"iso6336-3-closed-form-z{z}",
                          f"ISO 6336-3:2006 §6 closed-form equations (independent implementation), z = {z}, x = 0; "
                          "consistent with the standard's Y_Fa/Y_Sa charts (e.g. z = 20: Y_Fa ≈ 2.80, Y_Sa ≈ 1.55)",
                          {"teeth": z}, {"outputs.YF": round(_ref[z]["YF"], 4), "outputs.YS": round(_ref[z]["YS"], 4)},
                          0.02) for z in _ref],
    limitations=["profile shift x = 0 only", "no protuberance / grinding notch", "spur gears (β = 0)",
                 "rim thickness s_R/h_t uses the brief's assumed ISO 6336-3 Y_B thresholds 1.2 and 0.5; not quoted from the standard here"],
    warn_verdict=True,
    example={"teeth": 20},
))
