# The first CalculiX solve inside the design loop (P0-C, 12 Dec 2026)

This page writes down one gate: a cantilever plate that has a hand answer, solved through the same path
`/part-check` uses. It exists because the voxel solver under-reads a thin plate (deflection −32 %, von Mises
−41 % on the same plate), and a safety factor from it was being used as a pass/fail verdict.

## The case

| Item | Value | Source |
|---|---|---|
| Plate | 100 × 40 × 3 mm | the gate in `keputusan-fea-partstress-p0-baru-12des.md` |
| Material | S235: E 210 000 MPa, ν 0.3, ReH 235 MPa | EN 10025-2, `physics/part_fea.MATERIALS["steel"]` |
| Support | face x = 0, clamped (dofs 1, 2, 3) | — |
| Load | 50 N in −Z, spread over the face at x = 100 | — |
| Mesh | gmsh, C3D10 (order 2), 4 mm, two sizes for convergence | `fea_worker/solvers/static_linear.py` |

## The bands, and where each number comes from

| Quantity | Band | Basis |
|---|---|---|
| Tip deflection δ | **0.803 – 0.900 mm** | upper: beam 0.882 mm (`PL³/3EI`) + 2 %; lower: plate strip with `E/(1−ν²)`, 0.803 mm. A fully clamped edge restrains anticlastic bending, so the true answer lies between the two |
| σxx at x = 50 mm, mid-line | **41.7 MPa ± 10 %** | `6F(L−x)/(b t²) = 6·50·50/(40·9)`; far from the clamp, so no singularity |
| Max von Mises | reported, **not judged** | at a fully clamped edge the stress is singular: the value rises as the mesh is refined. Above 83 MPa would be expected and is not a failure |
| Reaction equilibrium | < 1 % | the reactions at x = 0 must sum to 50 N |
| Convergence of δ | < 5 % | the worker's own two-mesh comparison |

## What has been run, and what has not

- `tests/test_part_check_calculix_plate.py` holds the gate. The hand-calculation half (the band itself) runs
  everywhere. The CalculiX half runs only where `FEA_WORKER_URL` and `FEA_WORKER_TOKEN` point at a worker with
  CalculiX and gmsh; where they do not, it **skips** with that reason.
- **Status: not yet run on this machine.** CalculiX and gmsh are not installed here, and no worker was configured,
  so there is no recorded result yet. Nothing on this page is a measured result: the bands are hand calculations.
- σxx at x = 50 mm is **not checked by the gate as written**: the worker returns the surface von Mises field, not a
  stress tensor at a chosen point. That column stays open until the worker can probe a point (or a probe line), and
  it is named here instead of being claimed.

## Why the plate, and not a bracket

The plate has a closed-form answer in two limits, so a wrong number is visible at once. A bracket has no such
answer, and a mesh that happens to agree with itself proves nothing. The bracket L 500 N from the earlier #135 note
belongs to P0-D, after this gate is shown to pass.

## What changes when the gate passes

1. `/part-check` keeps CalculiX as its engine, with the voxel engine as the labelled screening option (done, P0-B).
2. A result that did not converge, or whose reactions do not balance, is `not_checked` (done, P0-A).
3. #135 (FEA in the design loop) is rebased on `main` and reviews again (P0-D).
