# Bagian 2b — the behaviour the old path carried, and the test that now holds it

Bagian 2d deletes `brief_contract.py`, `design_ladder.py`, `cad_fallback.py`, `ai_code_steps.py`,
`design_loop.py`, `cad_codegen.py`, `_read_by_rules` and the router's library/primitive/free_design doors, together
with the tests that only exercised them. That is only honest if every behaviour an engineer still needs has a test
**on the new path first**. This document is that list: one row per behaviour, the old test that held it, and the new
test that holds it now (`tests/test_new_path_behaviour.py`, plus `tests/test_pipeline_assembly.py` for S1).

| Behaviour | Old test (deleted with its module in 2d) | New test (on the one door) | What the new test holds |
| --- | --- | --- | --- |
| Units are converted by code (cm / in / m), the brief's own number and unit kept | `test_brief_contract.py` (unit cases), `test_cad_codegen.py` (unit cases) | `test_units_are_converted_by_code_and_the_briefs_own_unit_is_kept`, `test_inches_and_metres_are_converted_too` | 30 cm reads as 300 mm with `value` 30 and `unit` `cm` kept; 2 in → 50,8 mm and 0,5 m → 500 mm |
| A count with no size is still a count | `test_cad_codegen.py::test_pending_cad_answer_counts_as_user_numbers`, count cases in `test_brief_contract.py` | `test_a_count_with_no_size_is_still_a_count` | "dua lubang" passes against two measured holes and is red with three, with the brief's number in the reason |
| A bolt size is its ISO 273 clearance hole, and the hole is measured | `test_bolt_hole_clearance.py::test_a_bolt_circle_of_m6_holes_is_eight_clearance_holes`, `::test_the_reader_s_m6_is_resolved_too` | `test_a_bolt_size_is_the_iso_273_clearance_hole_the_worker_measures` | M8 → Ø9 with `label: assumed` and a source; a measured Ø9 passes, Ø8 is red |
| The material's grade is honoured, a different material is red | grade cases in `test_brief_contract.py`, `test_design_flow.py` | `test_the_material_grade_is_honoured_and_a_different_material_is_red` | the contract resolves S235JR to the steel family and the grade; a steel recipe passes, an aluminium one fails naming S235 |
| The answer is in the brief's language | `test_briefs_exact.py::test_s2_is_indonesian_so_the_reply_is_indonesian`, `test_design_brief.py::test_an_indonesian_message_is_answered_in_indonesian` | `test_the_answer_is_in_the_briefs_language` | `bikin braket` is answered in Indonesian, an English brief in English, in the same run |
| Rule 10's five previews, each built and previewed | `test_concept_count.py::test_a_concept_job_runs_rule_a_and_returns_every_concept` (five concepts, none measured), `test_chat_starts_rule_a.py::test_the_engineers_count_picks_the_variants_not_the_door` | `test_rule_10_five_previews_are_five_built_designs_on_the_new_path`, `test_a_five_preview_run_never_calls_a_rejected_design_done` | five designs are asked for and built, each with its own preview; only a design whose own measurement passed is `done` |
| The stage feed says what ran, and why a stage did not | stage cases in `test_design_flow.py`, `test_assembly_stage_pause.py::test_the_rule_follows_the_plan_and_brings_its_stage_plan` | `test_the_stage_feed_says_what_ran_and_why_a_stage_did_not` | read/concept/variants/show_and_choose are `done`; research and calculate are `not_run` **with a reason**; events carry their stage |
| `ai_unavailable` — no Claude, no design | `test_design_brief.py` (no-provider cases) | `test_ai_unavailable_is_not_a_design` | state `ai_unavailable`, no contract, no variants |
| `ai_budget_reached` — the daily budget is spent | `test_ai_budget.py::test_a_design_job_stops_with_the_budget_message` | `test_a_spent_budget_says_so_and_is_not_ai_unavailable` | its own state, the budget's message in the answer (Indonesian brief → Indonesian), still no contract and no variants |
| `needs_feature` — the kernel has no such operation | `test_design_flow.py` / `test_cad_codegen.py` fallback cases | `test_a_feature_the_kernel_has_not_got_is_named_and_not_built_another_way` | a `sweep` step with no code writer gives `needs_feature: sweep`, and no variant is invented |
| `not_finished` — red items, named | `test_contract_in_loop.py`, `test_design_loop.py` (not-finished cases) | `test_not_finished_says_which_items_are_red` | state `not_finished`, the red items are listed and the answer names them |
| An assembly is two judged parts plus the interference check | `test_assembly_contract.py::test_an_assembly_that_stays_broken_is_not_finished_with_a_real_reason` | `test_pipeline_assembly.py::test_s1_is_two_parts_and_the_housing_is_measured_at_120x80x60`, `test_a_clashing_assembly_is_reported_and_never_done` | two parts, the housing's 120 × 80 × 60 measured, intersection 0, a clash reported and never `done` |

## What the new path adds, and what it still cannot say

- Five previews are now **five built designs**, not five paragraphs: each variant carries its own measurement, its
  own judgement and its own preview (`design_pipeline.run_variants`, `design_gate.run_job(..., previews=5)`).
- `ai_budget_reached` and `needs_feature` are states of the new path now, not wording borrowed from the old one.
- Still unchecked: `contract_check` has no measured check for a `box` or `gear` **outline**, so those contract items
  are `not_checked` and S1's state is `not_finished`. The sizes and the interference are measured; the outline is the
  gap, and it is reported as a gap rather than papered over.

## Not caused by this change, and still red

`tests/test_design_flow.py::test_a_variant_that_could_not_be_built_stays_in_the_list_with_its_reason` fails in this
environment on a clean `origin/main` worktree as well (checked with `git worktree add --detach … origin/main`), so it
is a pre-existing local failure of the old flow, not something this PR broke. It is listed here so that 2d's deletion
list can decide its fate on evidence rather than on a guess.
