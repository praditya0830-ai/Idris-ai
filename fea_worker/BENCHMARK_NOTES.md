# Static gate: the numbers behind the tolerances

A snapshot of the gate as it ran with CalculiX 2.24 and gmsh 4.15.2, second-order
tets:

| Case | Reference | Measured | Error | Tolerance | Gate | Elements | Time |
|---|---|---|---|---|---|---|---|
| cantilever_tip_deflection | 1.9048 mm | 1.9018 mm | 0.154 % | 2 % | pass | 433 | 0.2 s |
| cantilever_root_stress (x = L/2) | 300 MPa | 300.91 MPa | 0.304 % | 3 % | pass | 2323 | 0.7 s |
| bar_tension_stress | 100 MPa | 99.99 MPa | 0.012 % | 0.5 % | pass | 433 | 0.1 s |
| nafems_le10 (sigma_yy at D, top surface) | -5.38 MPa | -5.375 MPa | 0.093 % | 3 % | pass | 33251 | 36.6 s |

The whole gate takes about 37 s, which is what a cold start pays when
`FEA_GATE_ON_START` is left at its default. LE10 is the slow case because it runs
three meshes by design.

## LE10, round 2: the model, not the mesh

Round 1 read -5.44 MPa at 140 mm and was declared passing. The review of round 2
was right that a number which does not move toward the reference when the mesh is
refined is a modelling error, not an accuracy question. Two things were still
wrong:

1. **Pressure was turned into nodal forces by hand.** Even with the 0 / p*A/3
   midside split, the load path was `*CLOAD`, so the load was only as accurate as
   the hand-written weight calculation, and any indexing slip in it moved load to
   the wrong nodes. It now goes through `*SURFACE, TYPE=ELEMENT` + `*DLOAD P`, so
   CalculiX integrates the pressure with the face shape functions itself. This is
   the same path an engineer's `pressure_mpa` load uses, not a benchmark special
   case.
2. **`uz` was fixed on "the nearest nodal layer"** — a 35 mm band around the
   mid-thickness height, because the mesh had no nodes exactly at mid-thickness.
   That is a different support from the benchmark's line E-E': it clamps a strip
   of the outer face that should be free to warp. The geometry is now built as
   two volumes (z = -300..0 and 0..300) that are fragmented together, so the mesh
   has a real nodal plane at z = 0. E-E' is selected as the intersection of that
   plane with the outer ellipse (all nodes within 1e-6 mm of z = 0 and within
   0.1 mm of the ellipse), and `uz` is fixed only there.

D is the point at (2000, 0, 300) mm on the loaded top surface. It is read from
the .frd as the global SYY component at the node nearest D, together with its
one-element neighbours, at three element sizes with a 40 mm local size around D:

| Element size | Elements | sigma_yy at D | Error | D node distance |
|---|---|---|---|---|
| 180 mm | 4164 | -5.4053 MPa | 0.470 % | 0.000 mm |
| 120 mm | 11165 | -5.3947 MPa | 0.273 % | 0.000 mm |
| 80 mm | 33251 | -5.3750 MPa | 0.094 % | 0.000 mm |

The sequence moves in one direction toward -5.38 MPa instead of wandering, and
the reactions close to **0.005 %** (5,448,699.7 N carried against 5,448,425.7 N
applied; the 0.005 % is the chordal area of the curved outer edge in the applied
total).

sigma_yy at the one-element neighbours of D on the 80 mm mesh:

| Node | sigma_yy |
|---|---|
| D (2000, 0, 300) | -5.375 MPa |
| (1998.4, 39.6, 300) | -5.324 MPa |
| (1999.3, 27.3, 273.5) | -5.172 MPa |
| (2000.0, 0.0, 263.1) | -5.140 MPa |
| (2028.5, 29.6, 300) | -4.814 MPa |
| (2039.9, 0, 300) | -4.665 MPa |
| (2025.4, 0, 275.2) | -4.718 MPa |

D sits at the inner hole edge where the stress peaks locally, which is why it is
sharper than its neighbours.

## The boundary-triangle bug

`mesh.traction_weights` could hit an `IndexError` when gmsh returned more than one
surface element block: the corner triangles and the 6-node triangles were taken
from whichever block happened to come first, so a triangle index valid in the
1425-row corner list pointed past the end of the 944-row quadratic list. The two
are now built from the same blocks (all TRI6 blocks are concatenated, or all TRI3
blocks when the mesh is linear) and their lengths are checked before either is
indexed.

The unit test pins the weights on a 10 mm cube: 1 MPa on one face is 100 N total
to 1e-9 relative, 0 at the three corners of every triangle and exactly A/3 at each
midside node.

## The equilibrium check was reading load as reaction

CalculiX writes RF at every node of the load vector, not only at the supports. A
node that is fixed in `x` only still carries the pressure's `z` share in RF, so
summing every constrained node reported a 3 % imbalance on LE10 even though the
reactions were exact. The check now sums each dof only over the nodes fixed in
that dof, and subtracts the load applied at those nodes, which gives 0.005 % on
LE10 and exactly 0 % on a pressure-loaded box.

## The other three cases

- **Cantilever tip deflection** is the classic PL^3/3EI, read as the mean of the
  loaded end's nodes, and it lands within 0.2 %.
- **Cantilever root stress** reads sigma_xx at x = L/2, not at the clamp: the
  clamp is a singularity whose value grows with every refinement. At mid-span the
  moment is F*(L - x) and the stress is M*c/I = 300 MPa. The element size drops to
  1.5 mm in an 8 mm ball around the read point (the `mesh.refine` request option),
  which is why it takes 2323 elements.
- **Bar tension** is P/A and carries the tightest tolerance, 0.5 %.
