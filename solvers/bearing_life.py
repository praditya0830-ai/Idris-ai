"""ISO 281:2007 modified rating life solver (a_ISO)."""
from ace_core import SolverSpec, Benchmark, Check, register
from physics.bearing_life import a_iso, modified_life, E_C, nu1
from physics.bearings import DEEP_GROOVE


def _run_aiso(p):
    a, note = a_iso(p["kappa"], p["e_C"], p["Cu_kn"] * 1e3, p["P_kn"] * 1e3)
    return {"outputs": {"a_ISO": a, "note": note}, "warnings": [note] if note else []}


def _run_life(p):
    d, D, B, C, C0 = DEEP_GROOVE[p["designation"]]
    r = modified_life(d, D, C * 1e3, C0 * 1e3, p["radial_load_n"], p["rpm"], p["viscosity_mm2_s"],
                      p["contamination"], Fa_n=p.get("axial_load_n", 0.0))
    checks = []
    if p.get("required_life_h") and r["L_nm_h"] is not None:
        checks.append(Check("modified rating life L_nm", r["L_nm_h"], p["required_life_h"], "h", "min"))
    warns = [r["note"]] if r["note"] else []
    return {"outputs": {"designation": p["designation"], **r}, "checks": checks, "warnings": warns}


register(SolverSpec(
    name="bearing_aiso", version="0.1.0", domain="machine_elements", fidelity="L0",
    summary="ISO 281:2007 life modification factor a_ISO for radial ball bearings.",
    method="a_ISO = 0.1·[1 − (2.5671 − A/κ^B)^0.83·(e_C·C_u/P)^(1/3)]^−9.3, three κ ranges, a_ISO ≤ 50",
    schema={"kappa": {"type": "number", "exclusive_min": 0, "default": 1.0},
            "e_C": {"type": "number", "min": 0, "max": 1, "default": 0.5},
            "Cu_kn": {"type": "number", "exclusive_min": 0, "default": 0.5},
            "P_kn": {"type": "number", "exclusive_min": 0, "default": 2.0}},
    run=_run_aiso,
    benchmarks=[Benchmark("iso281-6206-example",
                          "Bearing 6206: κ = 0.8, e_C = 0.2078, C_u = 0.509 kN, P = 9.7 kN → a_ISO = 0.331 "
                          "(Evolution of rolling bearing life rating through the standardization, MTM 2020, Table 3)",
                          {"kappa": 0.8, "e_C": 0.2078, "Cu_kn": 0.509, "P_kn": 9.7}, {"outputs.a_ISO": 0.331}, 0.01)],
    limitations=["radial ball bearings", "κ < 0.1 not covered; κ > 4 treated as 4"],
    example={"kappa": 1.0, "e_C": 0.5, "Cu_kn": 0.5, "P_kn": 2.0},
))

register(SolverSpec(
    name="bearing_life_iso281", version="0.1.0", domain="machine_elements", fidelity="L0",
    summary="Modified rating life L_nm = a_ISO · L10 of a catalogue deep-groove ball bearing (90 % reliability), "
            "with the ISO 281 equivalent dynamic load P = X·Fr + Y·Fa when an axial load is given.",
    method="ISO 281:2007: P = X·Fr + Y·Fa with catalog e/X/Y vs Fa/C0 (Shigley 10e Table 11-1, X2 = 0.56; "
           "Fa/Fr <= e -> P = Fr), κ = ν/ν1, C_u = C0/22, e_C by cleanliness class, a_ISO (benchmarked in bearing_aiso)",
    schema={"designation": {"type": "string", "enum": sorted(DEEP_GROOVE), "default": "6206"},
            "radial_load_n": {"type": "number", "exclusive_min": 0, "default": 2000.0},
            "axial_load_n": {"type": "number", "min": 0, "default": 0.0,
                             "desc": "axial load Fa; P = X·Fr + Y·Fa with catalog e/X/Y from Fa/C0"},
            "rpm": {"type": "number", "exclusive_min": 0, "default": 3000.0},
            "viscosity_mm2_s": {"type": "number", "exclusive_min": 0, "default": 20.0},
            "contamination": {"type": "string", "enum": list(E_C), "default": "normal_cleanliness"},
            "required_life_h": {"type": "number", "exclusive_min": 0}},
    run=_run_life,
    benchmarks=[Benchmark("iso281-6206-cu",
                          "C_u of 6206 from C0 = 11.2 kN: C0/22 = 0.509 kN, as used in the MTM 2020 ISO 281 example",
                          {"designation": "6206", "radial_load_n": 9700.0, "rpm": 3000.0, "viscosity_mm2_s": 20.0},
                          {"outputs.Cu_n": 509.0}, 0.002),
                Benchmark("iso281-6205-axial-worked-example",
                          "Public worked example (cn-bearing.com, accessed 2026-12-19): 6205, Fr = 1.8 kN, "
                          "Fa = 0.7 kN, C0 = 7.8 kN -> Fa/C0 ≈ 0.09, e ≈ 0.31, Y ≈ 1.5, Fa/Fr > e, "
                          "P = 0.56·Fr + Y·Fa ≈ 2.06 kN",
                          {"designation": "6205", "radial_load_n": 1800.0, "axial_load_n": 700.0,
                           "rpm": 1200.0, "viscosity_mm2_s": 20.0},
                          {"outputs.P_n": 2060.0}, 0.02)],
    limitations=["catalogue C, C0 are approximate SKF values",
                 "e/X/Y are the generic deep-groove catalog table vs Fa/C0 (normal clearance); "
                 "maker-specific f0/clearance factors are not modelled",
                 "bearing temperature taken equal to the oil temperature"],
    example={"designation": "6209", "radial_load_n": 5000.0, "axial_load_n": 1000.0,
             "rpm": 3000.0, "viscosity_mm2_s": 20.0, "required_life_h": 10000.0},
))
