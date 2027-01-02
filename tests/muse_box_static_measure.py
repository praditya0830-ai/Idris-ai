"""Muse's regression case (ada10e6, retest 2 Jan 2027), solved once on a real worker, numbers printed.

Box 100 x 40 x 10 mm, S235 (IDRIS "steel"), support on the -X face, load on the +Y face, force Z -500 N, element size
left to the solver (as the Studio sends it). Muse read on the live worker v0.5.0: 12 886 C3D10, SF 4.83, von Mises
p99.5 41.5 / max 48.7 MPa, 0.096 mm, 60.6-104.7 s, and the label SCREENING on every run.

This script goes through the solver's own path (solvers.part_fea._calculix, with the budget the solver sends) and
prints whether the answer is a decision, the screening reason, both mesh sizes and the times, so CI shows what the
live worker does with this exact case. It asserts nothing unless MUSE_BOX_EXPECT_DECIDED=1.

    FEA_WORKER_URL=... FEA_WORKER_TOKEN=... python3 tests/muse_box_static_measure.py [label]
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def muse_box_payload():
    from assembly3d import build_box
    v, f = build_box(0.0, 100.0, 0.0, 40.0, 0.0, 10.0)
    return {"positions": [float(x) for x in v.reshape(-1)], "indices": [int(i) for i in f.reshape(-1)],
            "material": "steel",
            "supports": [{"where": {"plane": "x", "side": "min"}}],
            "loads": [{"force_N": [0.0, 0.0, -500.0], "where": {"plane": "y", "side": "max"}}],
            "design_factor": 2.0, "engine": "calculix"}


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "-"
    if not (os.environ.get("FEA_WORKER_URL") and os.environ.get("FEA_WORKER_TOKEN")):
        print("no FEA_WORKER_URL / FEA_WORKER_TOKEN: nothing was measured")
        return 0
    from solvers import part_fea as spart
    import fea3d
    t0 = time.time()
    got, note = spart._calculix(muse_box_payload(), lambda *a, **k: None)
    wall = time.time() - t0
    if got is None:
        print(f"MUSE BOX [{label}]: the worker did not answer after {wall:.1f} s: {note}")
        return 1 if os.environ.get("MUSE_BOX_EXPECT_DECIDED") == "1" else 0
    o = got["outputs"]
    conv = o.get("convergence") or {}
    row = {
        "label": label, "wall_s": round(wall, 1), "budget_s": max(30.0, fea3d.RUN_TIMEOUT_S - 15.0),
        "decided": o.get("decided"), "screening": o.get("screening"), "screening_reason": o.get("screening_reason"),
        "elements": o.get("elements"), "mesh_sizes_mm": o.get("mesh_sizes_mm"),
        "min_safety_factor": round(o["min_safety_factor"], 3), "max_von_mises_MPa": o.get("max_von_mises_MPa"),
        "von_mises_p995_MPa": o.get("von_mises_p995_MPa"), "max_displacement_mm": o.get("max_displacement_mm"),
        "convergence": {k: conv.get(k) for k in ("converged", "delta_disp_pct", "delta_p995_pct", "delta_stress_pct",
                                                 "reason", "first_mesh_s", "second_mesh_estimate_s", "levels")},
        "gate": o.get("gate"), "worker_seconds": o.get("solve_time_s"),
    }
    print(f"MUSE BOX MEASURED [{label}] (commit {(os.environ.get('GITHUB_SHA') or 'local')[:8]})")
    print(json.dumps(row, indent=1, sort_keys=True, default=str))
    if os.environ.get("MUSE_BOX_EXPECT_DECIDED") == "1":
        assert o.get("decided") is True, f"Muse's box is not a decision: {o.get('screening_reason')}"
        assert conv.get("converged") is True, conv
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
