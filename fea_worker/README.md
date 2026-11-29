# IDRIS FEA worker

CalculiX (solver) and gmsh (mesher) behind one small HTTP service, deployed to
Google Cloud Run and called by the IDRIS solver through `fea3d.py`.

| Method | Path | Auth | Answer |
|---|---|---|---|
| GET | `/health` | none | `{"ok": true}` — Cloud Run's probe |
| GET | `/capabilities` | bearer | what this build can run, versions, limits |
| GET | `/verify` | bearer | re-runs the benchmark gate and returns it |
| POST | `/fea/static` | bearer | linear static 3D (phase 1) |
| POST | `/fea/thermal` | bearer | steady thermal 3D (phase 2) |

Everything except `/health` requires `Authorization: Bearer $FEA_WORKER_TOKEN`.
A wrong or missing token is `401`; the token is never logged.

`/capabilities` is the only source of truth about features: a solver reports
`available: true` only when its module is in this build and its binaries exist,
and `validated: true` only when its benchmark gate ran here and passed. The Studio
greys out what is not available and shows the `reason` string.

## Run locally

```bash
FEA_WORKER_TOKEN=dev PORT=8080 python3 -m fea_worker.app
curl -s localhost:8080/health
curl -s -H "Authorization: Bearer dev" localhost:8080/capabilities
```

Without `ccx` or `gmsh` on PATH the worker still starts: it reports both versions
as `null`, every analysis as unavailable, and the reason names the missing binary.

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8080` | set by Cloud Run |
| `FEA_WORKER_TOKEN` | (empty) | shared secret with the solver; empty means every protected route answers 401 |
| `FEA_MAX_BODY` | `20971520` | request body limit, bytes |
| `FEA_MAX_ELEMENTS` | `200000` | element limit; larger meshes are refused with a message |
| `FEA_TIMEOUT_S` | `240` | CalculiX wall-clock limit per request |
| `FEA_RUN_BENCHMARKS` | `1` | `0` skips the startup benchmark gate (CI smoke build); capabilities then report `validated: false` |

## Linear static (`POST /fea/static`)

```json
{
  "geometry": {"box_mm": [100, 10, 10]},
  "mesh": {"size_mm": 5, "order": 2},
  "material": "steel",
  "constraints": [{"face": {"point": [0, 0, 0], "normal": [-1, 0, 0]}}],
  "loads": [{"face": {"point": [100, 0, 0], "normal": [1, 0, 0]}, "force_n": [0, -1000, 0]}]
}
```

`geometry` is `box_mm`, or `step_b64` / `stl_b64` of a solid. A face is picked by
a point on it plus its normal: the worker keeps the triangles within 1 % of the
diagonal of the plane and floods through shared edges from the nearest one, so
the whole face is loaded rather than a disc around the click. Loads are
`force_n` (total, in newtons) or `pressure_mpa`, and a positive pressure pushes
into the face (the same convention as CalculiX's `*DLOAD P`), so pressure on the
top face of a box pushes it down. `mesh.refine` is optional and takes one ball or
a list of them, `{"point": [x, y, z], "size_mm": 1.5, "radius_mm": 8}`, to put
smaller elements where a stress is read without refining the whole part. Constraints take an optional
`dofs` subset of `[1, 2, 3]`, and a `line` selector instead of `face` for an
edge condition. Units are mm, N, MPa.

The answer carries more than the peak numbers: `equilibrium` compares the
reactions at the supports with the applied load (a solve that does not close to
0.5 % is flagged), `convergence` re-solves at 0.7x the element size and reports
how far the peak moved, `safety_factor` divides yield by max von Mises against
the NASA-STD-5001 factor of 1.5, and `not_checked` lists what the analysis does
not cover.

## Steady thermal (`POST /fea/thermal`)

```json
{
  "geometry": {"box_mm": [100, 10, 10]},
  "mesh": {"size_mm": 5, "order": 2},
  "material": "steel",
  "constraints": [
    {"face": {"point": [0, 0, 0], "normal": [-1, 0, 0]}, "temperature_c": 100},
    {"face": {"point": [100, 0, 0], "normal": [1, 0, 0]}, "temperature_c": 0}
  ],
  "loads": []
}
```

A `conditions` list is also accepted, one entry per face:

```json
{"conditions": [
  {"face": {"point": [0, 0, 0], "normal": [-1, 0, 0]}, "type": "temperature", "T_C": 100},
  {"face": {"point": [100, 0, 0], "normal": [1, 0, 0]}, "type": "convection",
   "correlation": "air_natural", "T_inf_C": 20}
]}
```

`type` is `temperature` (`T_C`), `heat_flux` (`q_W_m2`) or `convection`
(`h_W_m2K` or a named `correlation`, plus `T_inf_C`). The correlations are the
four printed rows of Incropera's Table 1.1 (`air_natural`, `liquid_natural`,
`air_forced`, `liquid_forced`), and a named one gives the geometric mean of its
range, exactly as `solvers/thermal_lumped.py` does; the answer repeats which
source was used. `material` is a name from the table or
`{"k_w_mk": 45, "source": "..."}`, and the material's `source` is echoed in the
answer.

`constraints` hold a temperature (`temperature_c`, CalculiX dof 11) on a face, or
on a `line` instead of a `face`. `loads` take `heat_flux_w_m2` on a face,
`film: {"h_w_m2k": ..., "sink_c": ...}` for convection, or
`heat_generation_w_m3` for volumetric heating. A wall held at two different
temperatures is a complete problem and needs no load; one temperature alone is
refused, because nothing would set the level.

Units in the request are the engineer's (W/m2, W/m2K, W/m3, degC); the deck is
written in mm, tonne, s, where heat is mW and conductivity in mW/(mm K) is
numerically the same number as W/(m K), which is why the material table carries
the handbook values unchanged. A Celsius scale is fine as long as the film sink
uses it too: the problem is linear, so the offset cancels.

`*DFLUX` and `*FILM` act on an *element face*, not on a node set, so the worker
resolves the picked surface back to the tets that own it. The face label was
measured against CalculiX 2.24 rather than assumed: S1 = nodes 1-2-3, S2 =
1-2-4, S3 = 2-3-4, S4 = 1-3-4 (`Mesh.element_faces`).

The answer carries `max_temperature_c` and `min_temperature_c` with their
coordinates, `delta_temperature_c`, `energy_balance` (heat in from flux,
generation and film against the heat the fixed temperatures carried away),
`convergence` (the hot spot at 0.7x the element size) and `not_checked`
(radiation, transient, temperature-dependent properties, thermal stress, contact
conductance, conjugate convection). `surface` is the nodal temperature field for
the viewer.

### Thermal benchmark gate

Measured with CalculiX 2.20 and gmsh 4.8.4 (the packages the Dockerfile installs):

| Case | Reference | Measured | Error | Tolerance |
|---|---|---|---|---|
| 100 mm wall, h = 25 to 100 degC and h = 10 to 20 degC, hot surface | 77.46 degC | 77.46 degC | 0.00 % | 1 % |
| 100 x 10 x 10 mm bar fin, base 100 degC, h = 20 to 20 degC, tip (Table 3.4 A) | 59.61 degC | 60.74 degC | 1.89 % | 2 % |
| 100 mm steel wall, 100 degC to 0 degC, mid-thickness | 50.0 degC | 50.0 degC | 0.00 % | 2 % |
| 100 mm steel wall, 100 degC held, h = 1000 W/m2K to 0 degC | 33.33 degC | 33.33 degC | 0.00 % | 3 % |
| 100 mm steel wall, 0 degC held, 10 kW/m2 in | 20.0 degC | 20.0 degC | 0.00 % | 3 % |

The first two are the cases the brief asks for; the three wall cases exercise the
flux and film paths separately. The fin misses by 1.9 % because its reference is
Incropera's corrected-length form `Lc = L + t/2`, an approximation of the tip
convection the mesh actually models, not because the solve is off by 1.9 %.

The exact match is expected: every case is one-dimensional and the mesh is
second-order, so the linear field is represented exactly. The cases exist to
prove that the three paths are wired to the right surface — in particular that
the element face label is the one CalculiX means, which is the mistake that
would otherwise show up as a plausible but wrong temperature on a real part.

## Benchmark gate

`probe` reports `validated: true` only after these cases ran in this container
and met their tolerance; `/verify` re-runs them. Measured here with CalculiX
2.24 and gmsh 4.15.2:

| Case | Reference | Measured | Error | Tolerance |
|---|---|---|---|---|
| 100 x 10 x 10 mm cantilever, 1 kN tip load, tip deflection | 1.9048 mm | 1.9018 mm | 0.15 % | 2 % |
| same cantilever read at x = L/2, sigma_xx = M*c/I | 300.0 MPa | 300.91 MPa | 0.30 % | 3 % |
| 100 x 10 x 10 mm bar, 10 kN tension, P/A | 100.0 MPa | 99.99 MPa | 0.01 % | 0.5 % |
| NAFEMS LE10 thick plate, 1 MPa, sigma_yy at D on the top surface | -5.38 MPa | -5.375 MPa | 0.09 % | 3 % |

LE10 is rebuilt from the published definition (two ellipses, 600 mm thick,
E = 210 GPa, nu = 0.3, quarter model with the benchmark's own symmetry and
clamp conditions) rather than from an original mesh file. The plate spans
z = -300..300 mm and is cut at the mid-thickness plane, so E-E' is a real curve
of nodes exactly at z = 0; `uz` is fixed there and nowhere else. The 1 MPa top
load is a `*SURFACE` + `*DLOAD P` pressure, integrated by CalculiX with the face
shape functions (a 6-node triangle gets 0 at its corners and p*A/3 at its
midside nodes, not an equal split). D is the point at (2000, 0, 300) mm on the
loaded top surface, read as the global SYY component from the .frd. The gate
runs 180, 120 and 80 mm elements with a 40 mm local size around D and reports
all three, so convergence is visible: -5.405 -> -5.395 -> -5.375 MPa, with the
reactions closing to 0.005 %. The cantilever's root stress is read at mid-span
rather than at the clamp, which is a singularity: at x = L/2 the bending moment
is F*(L-x) and the stress is M*c/I = 300 MPa. The gate failing is reported as
`validated: false` with the case that missed, never as a pass.

## Deploy

`DEPLOY.md` has the click-by-click path through the Cloud Run console, written for
someone on a tablet. `LICENSES.md` records the GPL programs this runs and the
subprocess boundary that keeps them out of IDRIS code.
