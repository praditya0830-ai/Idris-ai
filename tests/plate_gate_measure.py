"""Solve the cantilever-plate gate once and print what it measured (P0-C, 13 Dec 2026).

`tests/test_part_check_calculix_plate.py` asserts the bands. This script does the same solve without the
assertions, so the CI log carries the numbers the document quotes - delta, von Mises at (50, 20, 3), the peak and
where it is, the reactions and both mesh sizes - even on a run where an assertion failed.

It runs only where a worker answers; otherwise it prints the reason and exits 0, because a measurement that could
not be taken is not a passed gate (the gate itself is the pytest step, with IDRIS_FEA_GATE_STRICT=1).

    FEA_WORKER_URL=... FEA_WORKER_TOKEN=... python3 tests/plate_gate_measure.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    url = (os.environ.get("FEA_WORKER_URL") or "").strip()
    token = (os.environ.get("FEA_WORKER_TOKEN") or "").strip()
    if not url or not token:
        print("no FEA_WORKER_URL / FEA_WORKER_TOKEN: nothing was measured")
        return 0
    from tests.test_part_check_calculix_plate import (ELEMENT_MM, READ_AT, SIGMA_X50_MPA, TIP_MAX, TIP_MIN,
                                                      _plate_payload, _von_mises_at)
    from solvers import part_fea as spart

    got, note = spart._calculix(_plate_payload(), lambda *a, **k: None)
    if got is None:
        print("the worker did not answer, so nothing was measured: " + str(note))
        return 0
    o = got["outputs"]
    vm, at, distance = _von_mises_at(o["surface"], READ_AT)
    row = {
        "plate_mm": [100.0, 40.0, 3.0], "material": "S235", "element_size_mm": ELEMENT_MM,
        "tip_deflection_mm": o["max_displacement_mm"], "tip_band_mm": [TIP_MIN, TIP_MAX],
        "von_mises_at_50_20_3_mm": round(vm, 3), "read_at_mm": at, "node_distance_mm": round(distance, 3),
        "sigma_xx_hand_mpa": SIGMA_X50_MPA, "band_pct": 10,
        "max_von_mises_mpa": o["max_von_mises_MPa"], "max_von_mises_at_mm": o["max_von_mises_at_mm"],
        "von_mises_p995_mpa": o["von_mises_p995_MPa"],
        "reaction_n": o["reaction_N"], "equilibrium_error_pct": round(o["equilibrium_error"] * 100.0, 4),
        "mesh_sizes_mm": o["mesh_sizes_mm"], "convergence": o["convergence"],
        "elements": o["elements"], "nodes": o["nodes"], "element_type": o["element_type"],
        "engine": o["engine"], "screening": o["screening"], "seconds": o["solve_time_s"],
    }
    print("PLATE GATE MEASURED (commit %s, %s)" % ((os.environ.get("GITHUB_SHA") or "local")[:8],
                                                  os.environ.get("GITHUB_RUN_ID") or "-"))
    print(json.dumps(row, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
