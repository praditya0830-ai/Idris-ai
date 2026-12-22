"""IDRIS Glance (#21): an instant FEA preview while the part is being edited.

A coarse voxel solve (physics/part_fea) that answers in well under a second, so the
Studio can redraw the stress picture after every edit. It is a preview:

* it is always labelled `screening` and never gives a verdict: there are no checks,
  so the contract answers RAN_NOT_JUDGED, never pass (#137);
* the official result is the CalculiX run (Part check, engine calculix) that follows;
* the voxel size is the part's smallest bounding-box side divided by VOXELS_ACROSS,
  so that side is cut into whole voxels. Measured 22 Dec 2026 on the 100 x 10 x 10 mm
  steel cantilever (1000 N at the tip): 3, 4, 5, 6 voxels across gave tip deflections
  0.16, 0.28, 0.35, 0.39 % from the CalculiX gate value 1.901832 mm (C3D10, 5 mm), in
  0.01-0.24 s. A voxel size that does not divide the section was measured 23-34 % off
  (2.2-2.9 mm voxels on the 10 mm side), which is why the size is not left free.
"""
import time

import numpy as np

from ace_core import SolverSpec, Benchmark, register
from physics import part_fea as pf

VOXELS_ACROSS = 4
CALCULIX_CANTILEVER_TIP_MM = 1.901832   # FEA worker gate, cantilever_tip_deflection, CI 22 Dec 2026 (measured)
PREVIEW_LIMIT_PCT = 1.0                  # from the measurement above (worst 0.39 %), with margin
MAX_ELEMENTS = 20000


def voxel_size(tri):
    ext = tri.reshape(-1, 3).max(axis=0) - tri.reshape(-1, 3).min(axis=0)
    smallest = float(np.min(ext[ext > 0]))
    return smallest / VOXELS_ACROSS


def _run(p, progress):
    started = time.perf_counter()
    try:
        tri = pf.triangles_from_input(p)
        h = voxel_size(tri)
        q = dict(p, element_size_mm=h, _max_elements=MAX_ELEMENTS)
        r = pf.run(q)
    except (ValueError, TypeError) as e:
        return {"ok": False, "errors": [str(e)]}
    o = r.get("outputs", r)
    out = {"level": "screening", "preview": True,
           "max_von_mises_MPa": o.get("max_von_mises_MPa", o.get("max_von_mises_mpa")),
           "max_displacement_mm": o.get("max_displacement_mm"),
           "element_size_mm": round(h, 4), "voxels_across": VOXELS_ACROSS,
           "seconds": round(time.perf_counter() - started, 3),
           "official": "run Part check (engine calculix) for the result that is judged"}
    for k in ("surface", "von_mises_field", "positions", "indices", "von_mises"):
        if k in o:
            out[k] = o[k]
    return {"outputs": out, "checks": [],
            "warnings": ["Preview (screening): a coarse voxel solve, never a verdict. The CalculiX run decides."]}


EX = {"positions": [0, 0, 0, 100, 0, 0, 100, 10, 0, 0, 10, 0, 0, 0, 10, 100, 0, 10, 100, 10, 10, 0, 10, 10],
      "indices": [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6,
                  3, 0, 4, 3, 4, 7],
      "material": "steel", "E_MPa": 210000, "nu": 0.3,
      "supports": [{"where": {"plane": "x", "side": "min"}}],
      "loads": [{"where": {"plane": "x", "side": "max"}, "force_N": [0, -1000, 0]}]}

register(SolverSpec(
    name="glance", version="0.1.0", domain="structural", fidelity="L1",
    summary="IDRIS Glance: instant voxel FEA preview while editing; screening only, never a verdict. The CalculiX "
            "Part check follows and decides.",
    method="voxel hex FEA (physics/part_fea) at the part's smallest side / 4",
    schema={"positions": {"type": "array"}, "indices": {"type": "array"}, "stl_base64": {"type": "string"},
            "material": {"type": "string"}, "E_MPa": {"type": "number", "min": 1, "max": 1e7},
            "nu": {"type": "number", "min": 0, "max": 0.5},
            "supports": {"type": "array", "required": True}, "loads": {"type": "array", "required": True}},
    run=_run, progress=True,
    benchmarks=[
        Benchmark("cantilever-preview-vs-calculix",
                  "100 x 10 x 10 mm steel cantilever, 1000 N: preview tip deflection against the CalculiX gate "
                  "value 1.901832 mm, within the measured %g %%" % PREVIEW_LIMIT_PCT,
                  EX, {"outputs.max_displacement_mm": CALCULIX_CANTILEVER_TIP_MM}, PREVIEW_LIMIT_PCT / 100.0),
    ],
    limitations=["screening only: no safety factor verdict, no pass",
                 "voxel stair steps: a feature that does not line up with the voxel grid can differ by tens of "
                 "percent (measured 23-34 % when the section was not cut into whole voxels)",
                 "force loads only (a pressure needs the CalculiX run)"],
    example=EX,
))
