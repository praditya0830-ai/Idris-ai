# Static gate: the numbers behind the tolerances

A snapshot of the gate as it ran in the development container (CalculiX 2.24, gmsh 4.15.2, second-order tets):

| Case | Reference | Measured | Error | Tolerance | Gate | Elements |
|---|---|---|---|---|---|---|
| cantilever_tip_deflection | 1.9048 mm | 1.9018 mm | 0.154 % | 2 % | pass | 433 |
| bar_tension_stress | 100 MPa | 99.989 MPa | 0.012 % | 0.5 % | pass | 433 |
| cantilever_root_stress (x = L/2) | 300 MPa | 306.93 MPa | 2.309 % | 3 % | pass | 3586 |
| nafems_le10 (sigma_yy at D) | -5.38 MPa | -5.841 MPa | 8.571 % | 3 % | **fail** | 6383 |

So the static gate now reports `validated: false` and names `nafems_le10`. That is the honest state, not a regression hidden behind a loose number.

## Why LE10 fails, and what was tried

Reading at the mid-thickness point (2000, 0, 300) with a global 140 mm mesh gives -5.841 MPa. Refining changed the answer in both directions instead of converging:

| Mesh | Elements | sigma_yy at D | Error |
|---|---|---|---|
| global 140 mm | 6383 | -5.841 MPa | 8.57 % |
| global 90 mm | 21876 | -3.422 MPa | 36.4 % |
| ball refinement 40 mm at D, base 140 mm | 8494 | +2.837 MPa | 153 % |
| ball refinement 40 mm at D, base 90 mm | 23396 | +2.477 MPa | 146 % |
| ball refinement 25 mm at D, base 90 mm | 32680 | +8.405 MPa | 256 % |

A value that flips sign under refinement is not a mesh-size problem, so the next step is the point definition itself, not the tolerance:

- The tolerance-based constraint selectors (`tol_mm` 40 on the faces, 25 on the mid-thickness line) can pick a different set of nodes on a finer mesh, which changes the boundary conditions between runs. That has to be made mesh-independent first.
- Reading at the top surface (2000, 0, 600) as the specification asks returns -162.97 MPa in this model, because that node sits on the constrained symmetry face next to the loaded face; the reference -5.38 MPa corresponds to the mid-thickness point as this model is built.

Until one of those is settled, the case stays in the gate, fails, and marks the analysis unvalidated.
