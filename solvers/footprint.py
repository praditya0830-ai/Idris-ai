"""IDRIS Footprint (#19, 22 Dec 2026): cradle-to-gate CO2e of a machined part, from factors the engineer gives.

Arya, 22 Dec 2026 (option a): IDRIS holds no default emission factor. Public figures for the same material differ
by several times between datasets and editions (ICE v3 vs v4 "aluminium general"), so a built-in number would be a
guess. The engineer gives the factor of the material actually bought (supplier EPD or a dataset with its edition)
and the grid factor of the shop's electricity; IDRIS does the arithmetic and shows each part of the sum.

    material   = stock mass * material factor              (the whole bar is bought, so the chips count)
    machining  = machine power * per-part time / 60 * grid factor
    credit     = chip mass * recycling credit  (only when the engineer gives one; module D, shown apart, not netted)

Masses and time come from IDRIS Costline (cnc_cost) on the same mesh and inputs. An estimate, never a verdict.
"""
import math

from ace_core import SolverSpec, Benchmark, register
from . import cnc_cost as C

_SRC = {"type": "string", "max_len": 200}


def _req(p, k):
    v = p.get(k)
    if v is None:
        raise ValueError(f"{k} is required: IDRIS holds no default emission factor (they differ by several times "
                         f"between datasets); give the figure for your material/electricity and its source")
    v = float(v)
    if not (math.isfinite(v) and v >= 0):
        raise ValueError(f"{k} must be zero or positive")
    return v


def _run(p, progress):
    try:
        f_mat = _req(p, "material_factor_kgco2e_per_kg")
        f_grid = _req(p, "grid_factor_kgco2e_per_kwh")
        power = _req(p, "machine_power_kw")
        credit = p.get("recycling_credit_kgco2e_per_kg")
        credit = None if credit is None else float(credit)
    except (ValueError, TypeError) as e:
        return {"ok": False, "errors": [str(e)]}
    keys = ("material_factor_kgco2e_per_kg", "grid_factor_kgco2e_per_kwh", "machine_power_kw",
            "recycling_credit_kgco2e_per_kg", "material_factor_source", "grid_factor_source")
    base = C._run({k: v for k, v in p.items() if k not in keys}, progress)
    if base.get("ok") is False:
        return base
    o = base["outputs"]
    stock, part = o["stock_kg"], o["part_kg"]
    chips = max(stock - part, 0.0)
    t = o["time_min"]["per_part"]
    mat = stock * f_mat
    kwh = power * t / 60.0
    mach = kwh * f_grid
    out = {"estimate": True, "co2e_kg_per_part": {"material": round(mat, 4), "machining": round(mach, 4),
                                                  "total": round(mat + mach, 4)},
           "co2e_kg_batch": round((mat + mach) * o["quantity"], 3),
           "stock_kg": stock, "part_kg": part, "chips_kg": round(chips, 4), "machining_kwh_per_part": round(kwh, 4),
           "factors": {"material_kgco2e_per_kg": f_mat, "material_source": p.get("material_factor_source"),
                       "grid_kgco2e_per_kwh": f_grid, "grid_source": p.get("grid_factor_source"),
                       "machine_power_kw": power},
           "costline": {"time_min": o["time_min"], "assumptions": o["assumptions"]}}
    if credit is not None:
        out["recycling_credit_kg_per_part"] = round(-chips * credit, 4)
    warnings = ["Estimate (cradle to gate, material + machining electricity). Transport, coolant, tooling and "
                "end of life are not included."] + base.get("warnings", [])[:1]
    for k in ("material_factor_source", "grid_factor_source"):
        if not p.get(k):
            warnings.append(f"{k} is empty: write where the factor comes from (EPD or dataset + edition), so the "
                            f"number can be checked")
    if credit is not None:
        warnings.append("The recycling credit is shown apart (module D) and is not subtracted from the total.")
    return {"outputs": out, "checks": [], "warnings": warnings}


EX = dict(C.PLATE, material_factor_kgco2e_per_kg=10.0, material_factor_source="example value, not a dataset",
          grid_factor_kgco2e_per_kwh=0.5, grid_factor_source="example value, not a dataset", machine_power_kw=10.0)

register(SolverSpec(
    name="footprint", version="0.1.0", domain="manufacturing", fidelity="L0",
    summary="IDRIS Footprint: cradle-to-gate CO2e of a CNC part - stock mass x the material factor plus machining "
            "electricity x the grid factor, with masses and time from IDRIS Costline. Factors are the engineer's; "
            "IDRIS holds none. An estimate, never a verdict.",
    method="CO2e = stock mass * material factor + machine power * time * grid factor; mass and time from cnc_cost",
    schema={**C.SPEC_SCHEMA,
            "material_factor_kgco2e_per_kg": {"type": "number", "min": 0, "max": 1000, "required": True},
            "grid_factor_kgco2e_per_kwh": {"type": "number", "min": 0, "max": 10, "required": True},
            "machine_power_kw": {"type": "number", "min": 0, "max": 1000, "required": True},
            "recycling_credit_kgco2e_per_kg": {"type": "number", "min": 0, "max": 1000},
            "material_factor_source": _SRC, "grid_factor_source": _SRC},
    run=_run, progress=True,
    benchmarks=[
        Benchmark("plate-footprint-arithmetic",
                  "Arithmetic self-check with example factors (not a dataset): 110 x 110 x 20 mm aluminium stock "
                  "(0.6534 kg) x 10 kgCO2e/kg = 6.534 kg",
                  EX, {"outputs.co2e_kg_per_part.material": 110 * 110 * 20 * 1e-9 * 2700 * 10.0}, 0.002),
    ],
    limitations=["no built-in emission factors: the engineer gives the material and grid factors and their source",
                 "cradle to gate: material and machining electricity only (no transport, coolant, tooling, end of "
                 "life); a recycling credit is shown apart, never netted",
                 "inherits the Costline estimate of time and stock"],
    example=EX,
))
