"""Muse's retest of Studio 147aea5 (31 Dec 2026): the live CalculiX answer (SF 4.83, von Mises max 48.7 MPa) stayed
screening because the peak stress moved more than 5 % between the two meshes. This prints, for the solver's own box
example (a clamped cantilever, so a support edge carries the peak), what both meshes measured, so CI shows the numbers.

    FEA_WORKER_URL=... FEA_WORKER_TOKEN=... python3 tests/static_convergence_measure.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    if not (os.environ.get("FEA_WORKER_URL") and os.environ.get("FEA_WORKER_TOKEN")):
        print("no FEA_WORKER_URL / FEA_WORKER_TOKEN: nothing was measured")
        return 0
    from ace_core import registry
    from solvers.part_fea import BOX_EX
    r = registry.run("fea_part_3d", {**BOX_EX, "engine": "calculix", "design_factor": 2.0})
    o = r.get("outputs") or {}
    row = {"engine": o.get("engine"), "screening": o.get("screening"), "screening_reason": o.get("screening_reason"),
           "max_von_mises_MPa": o.get("max_von_mises_MPa"), "von_mises_p995_MPa": o.get("von_mises_p995_MPa"),
           "min_safety_factor": o.get("min_safety_factor"), "convergence": o.get("convergence"),
           "sf_status": next((c.get("status") for c in r.get("checks") or [] if str(c.get("name", "")).startswith("part safety factor")), None)}
    print("STATIC CONVERGENCE MEASURED")
    print(json.dumps(row, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
