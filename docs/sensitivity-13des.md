# Sensitivity of assumptions (13 Dec 2026, rule 2)

An assumed input is tried at the ends of its reasonable range. If the pass/fail verdict moves inside that range, the
assumption decides the result: the row becomes `needs_input` and asks the engineer, naming the input, the assumed
value and the result at each end. If the verdict holds, the assumption is kept and the range is recorded on the row
(`sensitivity`).

| Input | Assumed | Range tried | Basis |
|---|---|---|---|
| `required_life_h` (bearing) | 20 000 h | 10 000 and 40 000 h | SKF guideline lives for machines in daily use |
| `K_Hbeta` (gear) | 1.3 | 1.1 and 1.6 | enclosed gear units: stiff and centred to overhung |
| `sigma_Hlim1` (gear material) | 750 MPa | 650 and 850 MPa | through-hardened alloy steel, about 250-350 HV, ISO 6336-5 MQ |
| `fluid` (pipe) | water 20 °C | water and oil ISO VG 46 | the liquids a pipe brief most often means |

A value the brief states is not swept. Scope today: the physics rows of `design_calc` (bearing, gear, pipe, thermal).
Assumed geometry (a recipe's assumed thickness or radius) needs a rebuild per probe and is the next step.
| thickness (recipe `assumed`) | e.g. 3 mm | nearest standard plate size below and above: 2 and 4 mm | stock plate series (0.5, 0.8, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 25, 30 mm, ...); one standard size each way |
| radius (recipe `assumed`) | e.g. R4 | R2 and R6 | half and one and a half times the assumed radius (radius ±50%) |

L3 (15 Dec 2026): assumed geometry also comes from a recipe's `assumed` rows. Each probe rebuilds the recipe
with that one thickness or radius changed and re-runs the same `contract_check.check`; there is no second judge.
To bound the cost, geometry probing runs only when the check has a `pass` or `fail` row in the last 20% of its
tolerance boundary, and each assumed row is probed at most twice (the two ends of its range) per job. If the
verdict moves inside the range, the row becomes `needs_input` with a question; if it holds, the assumption is kept
and the range is recorded in the row's `sensitivity`.
