# The first CalculiX solve inside the design loop (P0-C, 12 Dec 2026, reviewed 13 Dec 2026)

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
| Mesh | gmsh, C3D10 (order 2), **1.5 mm**, two sizes for convergence | 1.5 mm = two elements through the 3 mm thickness; the review of 13 Dec 2026 set it, 4 mm gave less than one |

## The bands, and where each number comes from

| Quantity | Band | Basis |
|---|---|---|
| Tip deflection δ | **0.803 – 0.900 mm** | upper: beam 0.882 mm (`PL³/3EI`) + 2 %; lower: plate strip with `E/(1−ν²)`, 0.803 mm. A fully clamped edge restrains anticlastic bending, so the true answer lies between the two |
| von Mises at the top-surface node nearest **(50, 20, 3) mm** | **41.7 MPa ± 10 %** | `6F(L−x)/(b t²) = 6·50·50/(40·9)`. At mid-span the state is very nearly uniaxial bending about y, so von Mises ≈ \|σxx\|; the 10 % covers the small σyy and τ that are left. Read on the surface, away from the clamp, so no singularity |
| Max von Mises | reported, **not judged** | at a fully clamped edge the stress is singular: the value rises as the mesh is refined. Above 83 MPa would be expected and is not a failure |
| Reaction equilibrium | < 1 % | the reactions at x = 0 must sum to 50 N |
| Convergence of δ | < 5 % | the worker's own two-mesh comparison (1.5 mm and 1.05 mm) |

## What has been run, and what has not

- `tests/test_part_check_calculix_plate.py` holds the gate. The hand-calculation half (the band itself, and that
  the reading point is mid-span on the top surface) runs everywhere. The CalculiX half runs only where
  `FEA_WORKER_URL` and `FEA_WORKER_TOKEN` point at a worker with CalculiX and gmsh.
- Since 13 Dec 2026 the gate runs in CI, for real: the `FEA worker container` job in
  `.github/workflows/tests.yml` starts the worker image (token `dev`), sets `FEA_WORKER_URL` and
  `FEA_WORKER_TOKEN`, and runs the test with **`IDRIS_FEA_GATE_STRICT=1`, where a skip is a failure**. The job
  also runs `tests/plate_gate_measure.py`, which prints the measured numbers without asserting anything, so the
  log carries them even on a run where an assertion fails.
- **Status: measured, locally and in CI, on 13 Dec 2026.** Locally, CalculiX 2.24 and gmsh 4.15.2
  (conda-forge) ran in the worker on port 8099 and the gate passed over HTTP with `IDRIS_FEA_GATE_STRICT=1`
  (**3 passed**, 56.7 s). The numbers are from the worker code at commit `ad19a00` of
  `solver/p0b-partcheck-calculix-12des`.
- The first CI attempt failed before any solve, on two defects in the STL this path sends, both fixed in
  `ad19a00`: a header of NUL bytes (gmsh read the file as ASCII) and a surface that was never classified before
  `createGeometry` (gmsh: "Invalid exterior boundary mesh for parametrization").
- **Then CI ran it on the worker image and it passed.** Run 49070105038, job 150941440646, merge commit
  `dba5a6c` of PR #139, 13 Dec 2026, CalculiX 2.20 + gmsh 4.15.2 in the worker container, token `dev`:
  **3 passed in 42.4 s** with `IDRIS_FEA_GATE_STRICT=1`. The numbers below are from that run; the local run with
  CalculiX 2.24 gave the same values to four decimals.

## The measured numbers

CI run, 13 Dec 2026, worker image, CalculiX 2.20 + gmsh 4.15.2, 1.5 mm elements (the local run with CalculiX
2.24 agreed to four decimals):

| Quantity | Measured | Band | Verdict |
|---|---|---|---|
| δ (tip deflection), mm | **0.8535** | 0.803 – 0.900 | inside |
| von Mises at the top-surface node nearest (50, 20, 3), MPa | **40.88** (node exactly at 50.0, 20.0, 3.0) | 41.7 ± 10 % = 37.5 – 45.9 | inside, −1.97 % from the hand value |
| Max von Mises, MPa, and where | **87.98** at (1.16, 22.96, 0.0) mm | reported, not judged | at the clamp edge x ≈ 0, where the linear-elastic peak is singular |
| 99.5th percentile of the surface von Mises, MPa | 82.01 | — | the steadier number, away from the singular peak |
| Reactions, N | (0.0001, 0.0, 49.9999) | must sum to 50 N | 0.0003 % equilibrium error |
| Mesh sizes and element counts, mm | 1.5 → 20 624 elements; 1.05 → 56 675 elements | two sizes | Δδ 0.051 %, Δσ 1.889 %, both under 5 %, so converged |
| Screening | `screening: false`, `screening_reason: null` | — | the safety factor could decide |

Read as a whole: the deflection and the mid-span stress agree with the hand calculations, the reactions balance
the load, the two meshes agree, and the only large number (the peak at the clamp) is exactly the singular one that
must not be read as a failure. The SF shown to the engineer comes from that peak, so it is the conservative one.

## Why the plate, and not a bracket

The plate has a closed-form answer in two limits, so a wrong number is visible at once. A bracket has no such
answer, and a mesh that happens to agree with itself proves nothing. The bracket L 500 N from the earlier #135 note
belongs to P0-D, after this gate is shown to pass.

## What changes when the gate passes

1. `/part-check` keeps CalculiX as its engine, with the voxel engine as the labelled screening option (done, P0-B).
2. A result that did not converge, or whose reactions do not balance, is `not_checked` (done, P0-A).
3. #135 (FEA in the design loop) is rebased on `main` and reviews again (P0-D).
