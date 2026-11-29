# Static gate: the numbers behind the tolerances

A snapshot of the gate as it ran with CalculiX 2.20 and gmsh 4.8.4 (native, the
same packages the Dockerfile installs), second-order tets:

| Case | Reference | Measured | Error | Tolerance | Gate | Elements | Time |
|---|---|---|---|---|---|---|---|
| cantilever_tip_deflection | 1.9048 mm | 1.9018 mm | 0.155 % | 2 % | pass | 434 | 0.1 s |
| cantilever_root_stress (x = L/2) | 300 MPa | 299.15 MPa | 0.284 % | 3 % | pass | 2359 | 0.7 s |
| bar_tension_stress | 100 MPa | 99.99 MPa | 0.010 % | 0.5 % | pass | 434 | 0.1 s |
| nafems_le10 (sigma_yy at D, top surface) | -5.38 MPa | -5.44 MPa | 1.129 % | 3 % | pass | 6382 | 2.3 s |

The whole gate takes about 4 s, which is what a cold start pays when
`FEA_GATE_ON_START` is left at its default.

## Why LE10 used to fail

The earlier version of this case read sigma_yy at the mid-thickness point
(2000, 0, 300) and reported -5.84 MPa against -5.38 MPa (8.6 %, inside the old
10 % tolerance). Tightening the tolerance exposed that the *model*, not the mesh,
was wrong:

1. **The outer face BCB'C' was never clamped.** The quarter plate only had the two
   symmetry faces (ux = 0 at x = 0, uy = 0 at y = 0) and z fixed along a line, so
   the plate was far softer than the benchmark's and the in-plane stress at D was
   not the one NAFEMS reports.
2. **D was read on the neutral plane.** For this model the plate spans z = 0 to
   600 mm and the loaded face is z = 600. NAFEMS's point D is on that loaded top
   surface; the mid-thickness value is a different quantity (it is -0.47 MPa here
   with the corrected model), which is why refinement "converged" to a number
   that had nothing to do with -5.38 MPa.
3. **The face selectors were tolerance-based** (`tol_mm` 40 on a face, 25 on a
   line), so a finer mesh could pick a different set of nodes and change the
   boundary conditions between runs. The corrected case selects the symmetry
   faces, the outer ellipse and the mid-thickness line by their geometry, so the
   same nodes are chosen at every mesh size.

With the benchmark's own boundary conditions (uy = 0 on DCD'C', ux = 0 on ABA'B',
ux = uy = 0 on BCB'C', z fixed along E-E' on BCB'C', 1 MPa on the top face) and D
read at (2000, 0, 600), the answer is **-5.44 MPa, 1.13 % from the reference**.
Abaqus's own C3D10 coarse mesh reports -5.44 MPa (+1.15 %) against the same
reference, so this is the expected accuracy of a second-order tet mesh at D, not
a lucky hit.

## The other three cases

- **Cantilever tip deflection** is the classic PL^3/3EI, read as the mean of the
  loaded end's nodes, and it lands within 0.2 %.
- **Cantilever root stress** is new and reads sigma_xx at x = L/2, not at the
  clamp: the clamp is a singularity whose value grows with every refinement. At
  mid-span the moment is F*(L - x) and the stress is M*c/I = 300 MPa. The
  element size drops to 1.5 mm in an 8 mm ball around the read point (the new
  `mesh.refine` request option), which is why it takes 2359 elements.
- **Bar tension** is P/A and carries the tightest tolerance, 0.5 %.

## A bug this exposed

A positive `pressure_mpa` used to pull the face outward: the load vector was
`p * A * n` with `n` the outward normal. It is now `-p * A * n`, the same
convention as CalculiX's `*DLOAD P`, so pressure on the top face of a box pushes
it down. `tests/test_fea_benchmarks.py` locks the direction in with a compression
box whose reaction must close.
