# P1: a fillet weld checked against its table, and the HAZ said for what it is (13 Dec 2026)

Scope: the joining stage of the solver (`joining.py`). The studio already builds welded frames from standard
profiles (P1d); this is the solver side of the same stage, which had the weld leg written down but never checked.

## What changed

* `physics/weld_check.py` (new) holds three things:
  * `leg_limit_mm(t_a, t_b)`: the AWS D1.1/D1.1M:2025 Clause 7.13, Table 7.7 minimum fillet leg for the pair of
    base thicknesses that meet. The table governs by the thicker part, and the leg need not exceed the thinner
    part; both halves are applied, so the limit is `min(table(thicker), thinner)` and the message shows both.
  * `leg_check(t_a, t_b, leg_mm)`: one check row. No leg on the drawing is `not_checked`; a leg below the table is
    `fail`. The thickness comes from each part's declared volume (smallest bounding-box side), so the row says
    `fidelity: estimate` next to the number.
  * `haz_check(...)`: the heat-affected zone. `arc_energy_kj_mm` computes Q = 60 x U x I / (1000 x v) with no
    efficiency factor invented. With a WPS heat-input limit the arc energy is compared with it (the WPS is the
    source). Without one, the row is `not_checked` and names the missing inputs.
* `joining.joints_for` accepts `params.leg_mm` on a weld interface, so a leg from the plan is the leg that is
  checked against the table.
* `weld_size_check(kind, ...)`: dispatches on the joint kind. A fillet weld goes through `leg_check`. A butt weld
  is `not_checked` with the reason that Table 7.7 sizes fillet welds only and a butt weld is sized by its joint
  preparation (CJP/PJP), which only the drawing states. No leg is compared for a butt weld.
* `joining.outputs` puts the check on every weld row: `size_mm`, `size_limit_mm`, `size_status`, `size_check`,
  `haz_status`, `haz`.
* `joining.plan` adds the weld checks to `checks`, and a failed leg makes the stage fail (`ok: false`), like every
  other failed check. `weld_checks` is returned on its own too.

## Numbers and sources

| number | value | source |
|---|---|---|
| fillet leg, base metal <= 6 mm | 3 mm | AWS D1.1/D1.1M:2025 Cl. 7.13, Table 7.7 |
| fillet leg, 6 < T <= 12 mm | 5 mm | same table |
| fillet leg, 12 < T <= 20 mm | 6 mm | same table |
| fillet leg, T > 20 mm | 8 mm | same table |
| leg need not exceed the thinner part | rule | same clause, read in `leg_limit_mm` |
| arc energy | Q = 60 U I / (1000 v) kJ/mm | definition, no efficiency factor |

## What is not checked, and why

* **Butt welds.** Not judged: Table 7.7 is fillet-only, and the depth of a CJP/PJP preparation is on the drawing,
  not in a table this code holds. The row is `not_checked` and says why.
* **HAZ width and softened strength.** Neither follows from the drawing. They need the process, the filler metal,
  the heat input and the base-metal temper, and the strength of the softened zone for each alloy is a measured
  property of that alloy and filler, not a table this code holds. The module reports `not_checked` with those
  names, and does not print a derating factor.
* **Weld strength.** Still needs a load from the engineer (`joint_strength` stays `not_checked`).
* **Fit-up** is unchanged: `analyse` already checks the 0-0.5 mm contact gap at every welded joint.

## Tests

`tests/test_weld_check.py` (14 tests) plus the existing `tests/test_joining.py`:

```
python -m pytest -q tests/test_weld_check.py tests/test_joining.py
```

30 passed. The new tests cover the table steps (6 mm -> 3 mm, 8/10 mm -> 5 mm), the thinner-part rule
(12 mm + 2 mm -> 2 mm), an unknown thickness (not checked, never a pass), a 2 mm leg on 6 mm plate failing and a
3 mm leg passing, the arc-energy definition (24 V, 200 A, 300 mm/min -> 0.96 kJ/mm), the HAZ without a WPS, the
HAZ against a WPS limit (pass at 1.0 kJ/mm, fail at 0.5), and a plan whose declared 2 mm leg on 8 mm plate stops
the stage with `limit = 5 mm`. Two more cover the butt weld: `weld_size_check("butt_weld", ...)` is `not_checked`
with no limit and names CJP/PJP, while the fillet path still goes to the table; and a butt weld row in
`joining.outputs` keeps `size_status: not_checked`, `size_limit_mm: null`, `leg_mm: null`.

```
python -m pytest -q tests/test_weld_check.py tests/test_joining.py
```

32 passed.
