# P3: the analytic solvers reach the design loop (13 Dec 2026)

**Branch:** `solver/p3-analytic-loop-13des`, based on `main`.

`design_calc.py` reads the physics a brief states and runs the solver that already exists for it. The result is a
contract item of kind `calc`, judged by a new `_calc` branch in `contract_check.judge`: a pass/fail from the
solver's own check, a `not_checked` row when the solver could not judge, and a `needs_input` row when the brief
does not give an input. Nothing is computed twice and nothing is guessed.

## Families wired

| Brief says | Solver | Row |
|---|---|---|
| a bearing, a load, a speed, a life | `bearing_life_iso281` | modified rating life against the required `h` |
| a heat path (thickness, area, k, temperatures, h, limit) | `thermal_lumped` | hot-surface temperature against the brief's `maks … C` |
| a pipe, a flow, a length | `pipe_flow_darcy` | pressure drop against the brief's `maks … bar/Pa` (else `reported`) |
| gears (`roda gigi`, `gear`, `pinion`, `gearbox`) | `gear_pair_iso6336` | the solver's own safety-factor check; the tooth and load numbers it lacks become `needs_input` |

Inputs come from the contract first (`value_mm` / `value` of an item whose id, target or quote names it), then from
the brief's own words (`beban radial 500 N`, `1500 rpm`, `umur 10000 jam`). A number written before its own word
wins, so `1500 rpm` is the speed and not the life written after the word in the next clause.

## Numbers checked

| Case | Value | Check |
|---|---|---|
| thermal wall, 5 mm, k 200, A 0,05 m², h 20 / 10, 80 → 25 °C | q = **18,33 W**, hot surface **61,67 °C** | hand: R = 1/1,0 + 0,0005 + 2,0 = 3,0005 K/W, q = 55/R; the brief's `maks 60 C` makes the row **fail** |
| pipe, water, 20 mm, 2 m, 1 m³/h | v = 0,884 m/s, Re = 17 616, Δp ≈ **1102 Pa** | hand: Darcy-Weisbach with Swamee-Jain f; the solver's value is compared to it within 5 % |
| bearing 6205, 500 N, 1500 rpm, 10 000 h | solver's modified life | the solver's own benchmark `iso281-6206-cu` passes |
| bearing 6205, 40 000 N, 1500 rpm, 10 000 h | below the required life | the row is **fail**, so the job is not done |

Every solver used is also checked by `ace_core.registry.verify(name)` in the tests: `bearing_life_iso281`,
`thermal_lumped`, `pipe_flow_darcy`, `gear_pair_iso6336` all pass their own benchmark.

## What it does not do

* **Assumed, never hidden** (Arya, 13 Dec 2026). A missing bearing life (20 000 h), `K_Hbeta` (1.3), gear material (through-hardened, `sigma_Hlim1` 750 MPa, `material_type` through_hardened) or fluid (water 20 °C) is assumed on the safe side, with its source, listed on the row and in the answer ("Angka yang saya asumsikan: …"), so the engineer can state another number. A load, a speed, a size or a tooth count is never assumed: the row asks for it. A lone tooth count is never copied into a 1:1 pair. "air" is water in an Indonesian brief and air in an English one. The gear row is judged on pitting S_H of both gears (ISO 6336-2) from the solver's outputs, and tooth counts are passed as integers.
* The gear pair needs `mn`, `z1`, `z2`, `b`, the torque and the speed; a brief that only says "desain roda gigi
  reduksi" gets a `needs_input` row that names them. It does not invent a gear.
* The beam/bracket, bolted joint, shaft and modal families are not wired yet: their solvers exist and their rows
  are the next step, so they are reported here, not passed off as done.

## Tests

`tests/test_design_calc.py`: 8 passed (two hand calculations, four solver benchmarks, the `needs_input` gear row, the
one-row-per-job rule). Contract and session-A regression: **108 passed**.

## Deploy

Worker CAD needs no redeploy: nothing under `cad_worker/` changed.
