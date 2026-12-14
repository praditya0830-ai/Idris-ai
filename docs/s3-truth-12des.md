# K1–K3 of 12 Dec 2026: the keyway table, the process words, and a through hole that proves it

Follow-up to the P1–P7 fix (`docs/s3-fix-12des.md`), on `main` after PR #131 and #102 were merged. No model was
called: every result below comes from replaying the six recorded briefs of 11 Dec 2026 through the current gate and
the real kernel.

## K1 — the ANSI B17.1 table had the wrong column

`keyways.py` now holds ANSI B17.1-1967 (R1998) Tabel 1 as `{W, H_square, H_rect}` per shaft range, and DIN 6885-1
with its own `t1` shaft-depth column.

| Shaft (over – to incl.) | W | H square | H rectangular | Keyseat (square / rect) |
|---|---|---|---|---|
| 5/16–7/16 | 3/32 | 3/32 | — | 3/64 / — |
| 7/16–9/16 | 1/8 | 1/8 | 3/32 | 1/16 / 3/64 |
| 9/16–7/8 | 3/16 | 3/16 | 1/8 | 3/32 / 1/16 |
| 7/8–1-1/4 | 1/4 | 1/4 | 3/16 | 1/8 / 3/32 |
| 1-1/4–1-3/8 | 5/16 | 5/16 | 1/4 | 5/32 / 1/8 |
| 1-3/8–1-3/4 | 3/8 | 3/8 | 1/4 | 3/16 / 1/8 |
| 1-3/4–2-1/4 | 1/2 | 1/2 | 3/8 | 1/4 / 3/16 |
| 2-1/4–2-3/4 | 5/8 | 5/8 | 7/16 | 5/16 / 7/32 |
| 2-3/4–3-1/4 | 3/4 | 3/4 | 1/2 | 3/8 / 1/4 |

Rules now in the code:

* The keyseat accepted for a shaft is **half the height of the key that is used** — 1/4 in (6.35 mm) for the 1/2 in
  square key of a 2 in shaft, 3/16 in (4.7625 mm) for the rectangular key there. 3.175 mm used to pass; it no longer
  does.
* A width and a height are **two different numbers**: a 1/2 x 1/2 in key repeats the same number, and one 12.7 mm row
  can no longer answer both.
* Ranges read "over lo to hi incl.", so a shaft exactly on a boundary belongs to the lower row (1-3/4 in is the top
  of the 1-3/8–1-3/4 row).
* **DIN 6885-1** uses its own `t1` column, not `h / 2`: 8 x 7 → 4.0 mm, 10 x 8 → 5.0, 14 x 9 → 5.5 (checked against
  the standard's table, not guessed). 3.5 mm for an 8 x 7 key is refused.
* `assumed_why` names the key and the keyseat: "ANSI B17.1: poros 2 in -> pasak persegi 1/2 x 1/2 in, keyseat 1/4 in".
  The rejection reason lists every key type the standard allows for that shaft, with numbers in mm.

## K2 — a process is a word, not a substring

`_process` reads the brief's own words (`quote`, `target`, and a textual `value`; not the `note`, which is the reason
the row exists) and the recipe's process, and turns both into keywords: `cnc`, `3-axis`, `5-axis`, `milling`,
`turning`, `drilling`, `grinding`, `edm`, `sheet metal`, `3d printing`, `casting`, `forging`, `laser cutting`,
`waterjet`, `injection moulding`, `welding`.

The row passes only when **every** keyword of the brief is in the recipe's process, and the measured value shows the
recipe's whole process. The enclosure's `p1` used to pass with `{"recipe": "3"}` because the brief's value was the
3 in "3-axis" and `"3" in "3-axis CNC"` was true.

Also fixed at the source: `with_contract_words` copied a process row's `value` — the number 3 — into the recipe when
the writer left `process` empty, so the recipe then claimed a process it never stated. It now copies the contract's
own words (`quote`).

## K3 — a through hole is proved through

The through-hole row measures the hole's cylinder against the part's own thickness on that axis and shows both:
`{"span": 30, "thickness": 30, "through": true, "count": 1, "diameters": [15]}` ("30 mm · 30 mm · through: yes"). A
hole that stops inside the part is red with the two numbers in the reason ("it spans 10 mm of a 30 mm part, so it is
blind, not through").

The label: a feature row with no number of its own is now `given` when another of the brief's own rows states its
size ("a Ø15 mm through hole" is a Ø15 row and a "through hole" row). A feature with no sized row behind it
(brief 2's "keyway") is still `assumed`.

## Tests

`tests/test_s3_truth_12des.py` holds thirteen tests, one per rule above:

| Rule | Test |
|---|---|
| 2 in shaft, keyseat 6.35 | `test_a_2_in_shaft_takes_the_half_inch_square_key_and_a_quarter_inch_keyseat` |
| 2 in shaft, keyseat 3.175 refused | `test_a_3_175_mm_keyseat_on_a_2_in_shaft_is_refused` |
| rectangular key, 4.7625 | `test_the_rectangular_key_of_a_2_in_shaft_has_a_3_16_in_keyseat` |
| 2.5 in shaft, W 5/8 | `test_a_2_5_in_shaft_takes_a_5_8_in_wide_key` |
| both heights in one row | `test_the_row_keeps_both_heights_of_the_standard` |
| DIN 25 mm, 8 x 7, t1 4.0 | `test_a_25_mm_shaft_takes_an_8x7_key_and_the_din_t1_depth_of_4_mm` |
| the reason names the key | `test_the_assumed_row_names_the_key_and_the_keyseat` |
| 3-axis CNC passes | `test_a_three_axis_cnc_brief_is_answered_by_a_three_axis_cnc_recipe` |
| 5-axis CNC fails | `test_a_five_axis_recipe_does_not_answer_a_three_axis_brief` |
| "3" fails | `test_the_number_3_alone_is_not_a_process` |
| through hole shows span/thickness | `test_the_through_hole_row_shows_the_span_and_the_thickness_it_crossed` |
| blind hole fails | `test_a_blind_hole_10_mm_deep_in_a_30_mm_part_is_refused` |
| through-hole row is `given` | `test_the_through_hole_word_is_the_brief_s_own_so_the_row_is_given` |

Two earlier tests changed with the rule they checked: the P1 process test now uses a recipe that really names CNC,
and the P2 keyseat test expects 6.35 to pass and 3.175 to fail.

## The six recorded briefs, replayed

| Brief | Before K1–K3 | After | Rounds |
|---|---|---|---|
| 1 braket L (k1) | `done` | `done` | 1 |
| 2 poros + keyway (k2) | `done` | `done` | 2 |
| 3 konflik (k4) | `conflict` | `conflict` | 0 |
| 4 flange (k6) | `done` | `done` | 1 |
| 6 `bikin braket` (s2) | `done` | `done` | 3 |
| 7 enclosure | `done` | `done` | 1 |

Suite: 1864 passed, 11 skipped (no `ANTHROPIC_API_KEY`); `tests/test_e2e_real_kernel_7.py` 10 passed with the real
kernel. The golden job states were captured again from the same recordings.

## Worker

No change in `cad_worker`: no redeploy.
