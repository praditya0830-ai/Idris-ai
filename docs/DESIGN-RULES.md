# IDRIS design rules (29 Nov 2026)

> **Superseded on 2 Dec 2026.** The rules that apply now are `specs/aturan-desain-idris.md` (Arya, 29 Nov 2026,
> updated 1 Dec and 2 Dec). This page stays for its history; where the two disagree, the `specs/` document is
> right. The engine reads the machine-checkable half from `design_rules.py`.

Arya's rules, replacing every earlier design-flow rule. If code, a spec or a command disagrees with this page,
this page is right. The engine reads the machine-checkable half of it from `design_rules.py`.

Three flows, one shared base: **part design**, **mini assembly (2-5 parts)**, **big assembly (more than 5 parts)**.

## Shared base

1. **The chat is only the place to talk.** A design command is never refused and never deflected by a keyword
   rule.
2. **The router reads and decides the intent** (part, mini assembly, big assembly, question about the open part,
   an arithmetic question, or chat). Keyword rules are a fallback only when that reading is unavailable, and the
   answer says so.
3. **Every number carries one label:**
   - `given` - from the engineer, with the request it came from;
   - `computed` - from a solver or a formula, with the formula or standard it rests on. A missing number that can
     be computed is computed, not asked for;
   - `assumed` - nothing given and nothing computable, so a realistic value from a named reference, which the
     engineer may change.

   An unlabelled number is not allowed, and no number is invented without a source.
   - A material is named or it is not. `materials.py` knows the standard designations and equivalents
     (X5CrNi18-10 = 1.4301, 42CrMo4 = 1.7225, AlMgSi1 F31 = EN AW-6082 T6, S235JRG1, S355J0, Inconel 718 =
     UNS N07718) with their source. A material IDRIS cannot name is never replaced by S235 or PLA: it keeps the
     engineer's words, and its density and strength stay unknown (in the engine and in the Studio).
4. **Build first, ask alongside.** A question never replaces the result. IDRIS asks before building only when the
   product itself is unclear, or when a load with human safety behind it was not mentioned - and even then it
   offers a default assumption.
5. **A part is built with IDRIS Studio's CAD features** (sketch, extrude, revolve, hole, fillet, pocket, sheet
   metal and the rest) so every step can be seen and edited in the feature tree.
   - A shape the features cannot make (an internal teardrop channel, an organic surface) is the only part written
     as one named "AI code step" in the same tree.
   - A whole part goes to AI code only when the feature path fails completely; if that also fails, a stored
     failure report is the answer.
   - Every AI code step is recorded as a feature IDRIS does not have yet, with its shape and an example.
   - Kernel results are checked against the `given` sizes, and a mismatch is marked, never shown as success.
6. **A requested analysis** (FEA, DFM, thermal, flat pattern, topology and the rest) reports exactly one of:
   **running** (numbers and their sources), **needs input** (naming what is missing), **unavailable** (the
   solver's own reason).
7. **Language:** answer in the asker's language, with English as the main one.
8. **No design time limit.**
   - A simple part may be quick; a complex part may take as long as accuracy needs.
   - The 90 s per AI call and the per-part time budget are removed for design work.
   - Claude may think for long: `thinking: {"type": "adaptive", "display": "summarized"}` plus
     `output_config: {"effort": "high"}` (never `budget_tokens`, and never `effort` inside `thinking`: the API
     answers HTTP 400 `thinking.adaptive.effort: Extra inputs are not permitted`), `max_tokens` up to 128K, and
     streaming for long requests. No `temperature`/`top_p`/`top_k` on Claude: a non-default value is a 400 on
     Claude 5 and later (source: platform.claude.com, adaptive thinking / effort).
     A 400 is reported as it is and never retried as if the connection had stalled.
   - The only remaining guard is a stalled connection: no data for five minutes, one retry, then a report.
   - Before starting, IDRIS says what it expects ("This design is complex. Estimated about 20 minutes..."), from
     real durations of earlier designs, with initial ranges of 1-3, 5-15 and 20-60 minutes when there is no data.
     The estimate is information, not a limit, and is revised if the work runs past it.
   - Long work runs as a background job with live progress and a pause; a running job, or one waiting for review,
     is never deleted because of its age.

## A. Part design - 6 stages

`read -> research -> calculate -> concept -> variants -> show_and_choose`

- Research covers comparable products, the physics and standards behind them (ISO, EN, Shigley, Roark, Incropera,
  VDI 2230 and others), and the process limits (CNC, LPBF, sheet bending, turning, welding, printing).
- Variants: 5 by default, or 3/5/7/10 as asked. They vary shape only (ribs, fillets, pockets, thickness,
  topology); the `given` sizes are identical in all of them.
- A variant is a **preview** until the engineer picks it (rule 10): the concept list is written once, each card
  gets a template outline or a 2D sketch, and the card says `Preview — not built` with a score marked
  `estimated from concept`. No mass, DFM, measured size or strength is claimed before it is built.
- Picking a variant builds that one with the full ladder (features -> one AI code step -> code -> report), then
  measures it, checks DFM, checks it visually and runs the solver when a load was given. The other variants stay
  previews, and a built variant is never rebuilt.
- Effort per AI call: concept and recipe `high`; preview sketch, formatting, summaries and labels `low`; the
  visual check `medium`. Nothing is shortened to save time (rule 8).

## B. Mini assembly (2-5 parts) - 9 stages

`brief -> references -> concept_layout -> part_design -> joining_manufacturing -> assembly_review -> simulation
-> dfm -> outputs`

- Layout names custom and standard parts, each position, and the interface sizes between parts, which are locked
  so the parts fit each other.
- Each custom part follows rule A with 3 variants; standard parts come from a sourced catalog with no variants.
- Assembly review: every bolt has a hole in both parts, interference is zero, nothing floats, and the engineer
  approves before the assembly is built.
- Outputs: assembly STEP, drawings, BOM and a report with the numbers, their labels and their sources.

## C. Big assembly (more than 5 parts) - 9 stages

`brief -> references -> assembly_plan -> part_design -> joining_manufacturing -> subassembly_review ->
simulation -> dfm -> outputs`

- The plan (sub-assembly tree, part list, locked interface sizes, per-part estimate) is the one place the design
  waits before it starts: the engineer presses **Start**.
- Parts are designed one at a time in the background, each with 1 recommendation and 2 alternatives, no time
  limit, visible progress ("part 3 of 11") and a pause. Each part is stored as it finishes.
- Sub-assemblies are assembled and checked as their parts complete; the engineer reviews before the final
  assembly. Simulation covers the critical parts plus assembly-level mass, centre of gravity and interference.

## Removed by these rules

- "The bench wins every computable question" - the keyword veto in `_cad_door_wins` that shut the CAD door when a
  message carried FEA, torque or stress words, including its sheet-metal exception.
- "When something is missing, ask first instead of guessing" (Mark 1 plan, 9 Nov) and the brief flow that asked
  before building (21 Nov).
- Every other design-flow rule that contradicts this page.

## October 2026 archive (kept, not a rule)

ACE (CAD AI designs, CAE AI checks in one closed loop), LLM interprets and solver computes, variant scores split
between physics/material and design, and the first six-step flow (input, scored options, choose, detail, 3D,
simulation panel). Historical reference only.

## What the engine implements today

| Rule | Where | State |
|---|---|---|
| 1-2 no keyword veto on design | `main.py::_design_door_wins`, `cad_codegen.GEAR_WORDS`, `physics/simple_part.GEAR_WORDS` | done: the bench veto and the sheet-metal exception are gone, and the tests say so. **1 Dec 2026:** the bench finding a number in the sentence (`3 kN`, `AGMA 2001`) no longer skips the reader - every fresh sentence is routed, and the bench's numbers travel beside the answer. `ratio`, `rpm`, `kw` and `torque` are no longer gear words in either solver list: a nozzle's area ratio, an impeller at 3000 rpm and a shaft's torque are design briefs. Only a named gearbox (gearbox, gear box, gear ratio, roda gigi, reducer, Getriebe, przekładnia) keeps the gearbox flow |
| 3 number labels | `design_rules.label_number`, `label_for`, `unlabelled` | the label contract refuses an unproven number, and the part report now shows a `label` column for every input and material property: the engine's own source string decides given / computed / assumed, and a source that names none of them is printed as `unlabelled` (never guessed). The design job's check table now labels each number per check (`design_job.CHECK_LABELS` / `label_checks`), and a number it cannot label is listed in `unlabelled_checks`. Rule A's `calculate` stage labels every number it hands to the variants (`design_flow.calculate`). The sub-assembly fit check labels its interface numbers with the same `label_for` (given from the engineer, computed from a standard) |
| 6 analysis states | `design_rules.analysis_state`, `ace_core/analysis.py` | done for the analysis endpoints: a finished run answers `running` with its numbers and the solver each came from (`/part-check`, `/fea`, `/modal`, `/cfd`, `/review`, `/weldment-check`), and a failed job answers `unavailable` with the solver's own reason. `needs_input` exists in the contract; no endpoint names a missing input yet. Rule A reports each variant's DFM and strength as one of the three states. A sub-assembly's fit answers `running` or `needs_input`, and its interference check answers `unavailable` with the kernel's reason |
| A stage plan in the job | `design_flow.py`, `design_job.stage_plan`, `choose`, `main._design_job_reply` | done for a part: read -> research -> calculate -> concept -> variants -> show_and_choose really run, in that order, and each logged step names its stage. A stage that did not run is `not_run`, never drawn as done. The design ends at `show_and_choose` (`POST /design/job/<id>/choose`). **The chat's design door is this job** (30 Nov 2026): a fresh part brief starts it and the reply carries `route: "design_job"`, the job id, the six stages and the estimate. The concept question that used to stand in front of the job is gone, `_chat_cad` answers only a change to the part that is open ("make the holes M10"), a repair or a labelled fallback, and no design path reads the old 85 s budget |
| B, C stage plans in the assembly job | `design_rules.stages`, `rule_for`, `summary`, `assembly_ext.rule_block`, `stage_table`, `progress_of`, `check_subassemblies`, `design_part_rule_a`, `choose_variants` | stage plans and variant counts are defined and tested; the assembly job names its rule from the part count, reports the rule’s stages from the evidence it has (a stage it does not run is `not_run`), gives `part n of m`, pauses between parts (`/pause`, `/resume`), keeps every part on disk as it is designed, and (rule C) checks each sub-assembly the moment its own parts are done. **Every custom part runs rule A** (30 Nov 2026): the assembly's research is run once and shared (`assembly_research`), the sizes the plan locked arrive as `given`, and the part gets `rules.variants_for(rule)` = 3 variants on the ladder (features -> one hybrid step -> code -> refused). Rule B stops at `part_design` with one choice per part (`POST /assembly/job/<id>/choose {part_id, variant}`, or `{"action": "recommended"}` for the best-scoring variant of each); rule C uses the recommendation automatically and keeps the other two as alternatives that can be swapped in at the review. `cad_fallback`/`cad_codegen` are no longer the designer of an assembly part |
| 8 no time limit | `llm.py`, `cad_codegen.py`, `design_job.py` | done in PR #48: no total limit, streaming, adaptive thinking with effort high, 5-minute stall watchdog retried once, class-based estimates (the Studio shows them in its own PR) |
| 4 build first, ask alongside | `brief.build_decision`, `assumed_size`, `brief.stated_loads`, `design_flow.calculate`, `main._chat_brief` | done: a clear product with a stated or source-backed size is built now, and the questions it still has travel beside the result as chips (`brief_questions`). IDRIS asks before building only for an unclear product, a size no source gives, and a human-safety load nobody stated. An assumed number carries its source in Arya's order (research URL, then an IDRIS table, then a named handbook). **1 Dec 2026:** a missing size no longer holds the brief back - a clear product starts rule A at once, the research and calculate stages fill the size as assumed, the engineer's own loads and named sizes ("5 kN", "throat 30 mm") go into the brief as given so an answered question is never asked twice, and calculate answers `needs_input` with one question plus a suggested default only if all three tiers are empty. The one load still asked first is a human-safety load (a ladder, a chair, a harness, a lifting hook, a guardrail), and the reader decides that - not a keyword list |
| 5 AI code step | `ai_code_steps.py`, `design_ladder`, `cad_fallback` | done, hybrid: the part is built from CAD features and only the shape no feature makes (an internal teardrop channel, an organic surface) becomes one named AI code step in the same `feature_tree`, after the features (`design_ladder._hybrid_step`, `ai_code_steps.write_step`). With no code for that shape the tree reports `needs_input` with what is missing; code the static check refuses is `unavailable` with the reason. A whole part goes to code only when the feature rung fails completely, and then it carries one record at `ai_code_step`. That record names the shape it stands for, why no feature makes it, and the first real code lines as the example the future feature must accept, at `ai_code_step` and inside `cad` - the same tree the Studio edits |
| 7 language | existing flows | unchanged by these rules and not regressed here |

## The design-flow-acceptance gate (mandatory before merge)

The workflow file `.github/workflows/design-flow-acceptance.yml` runs
the five fixed briefs of `design_acceptance.py`
(Uji 01-05) through rule A's pipeline, with the search, the concept list and the writer injected, so no key and no
spend are needed. It runs on every pull request that touches `main.py`, `cad_router.py`, `design_job.py`,
`design_rules.py`, `design_flow.py`, `design_acceptance.py`, `feature_recipe.py`, `design_ladder.py`, `llm.py`,
`colleague.py` or `tools/run_live.py`.

Its first step fails when the gate names a test file this checkout does not have. The gate used to name
`tests/test_design_keywords.py` and `tests/test_design_flow_acceptance.py` while both files lived only on another
branch, so the job could never pass; a missing file must now fail loudly instead of being skipped. The failure echo is
a block scalar (`run: |`): a one-line `echo` with a `": "` inside was not valid YAML, and GitHub refused the whole
workflow ("mapping values are not allowed here"), which is why its first run on `main` reported 0 jobs.

**A pull request that touches those files is not merged while `design-flow-acceptance` is red.** The job checks, for
every brief: the reader says `design`; read, research, calculate, concept, variants and show_and_choose appear in that
order from the events that really ran; a part gets five variants; every number carries given / computed / assumed; no
material is replaced by S235 on its own; and no brief is refused or asked for a closed mesh. It also runs
`tests/test_design_keywords.py`, the regression that keeps the keyword veto from coming back (a brief mentioning FEA,
stress, torque, rpm or ratio is still a design; a gearbox request keeps its own flow).

Branch protection has to list this job as a required check for the rule to bind: a workflow can only run, it cannot
stop a merge on its own.

## A pull request whose base is another branch (lesson of #58)

A PR based on another feature branch is merged into that branch, not into `main`, so its files are missing from
`main` even after the base PR is merged. Every PR here is based on `main`; when a stacked PR is unavoidable, it is
retargeted to `main` (or rebased onto `main`) as soon as its base PR lands, and checked with
`git diff --stat origin/main...origin/<branch>` that it still carries what it was meant to bring.

The live half is `tools/run_live.py`: the same five briefs against the real model and the real search, writing the
seconds and the provider-reported tokens of every stage to `rounds_data/acceptance-live-*.json`. It spends the
account's AI budget, so it is run by a person before a release, never in CI. A stage that did not run is written as
`not_run` with null numbers, and a token count of 0 means the provider did not report usage, not that the call was
free.

**The design basis (hole 1 of the review).** After the concept stage one `design_basis` object is made - every number
with its label and source, the references, the process limits, the shape class and the prompt text - and that same text
is sent to the concept writer (`cad_router.concepts_for(..., basis_text=...)`), the recipe writer (`ai_recipe`) and the
code writer (`cad_codegen._user_block`). It travels in the job result so the Studio shows it beside the variants.

**Every variant is built on the ladder (hole 2).** A variant is not written by a separate path: it runs
`design_ladder.design()` (features -> one hybrid code step -> code -> refused) and reports its rung and its failure
report, so a numbered recipe with no label is refused instead of invented.
