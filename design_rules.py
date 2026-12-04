"""The design rules Arya set on 29 Nov 2026, in the form the engine reads.

`specs/aturan-desain-idris.md` carries the prose (updated 1 and 2 Dec 2026; it supersedes `docs/DESIGN-RULES.md`).
This module is the part the code needs: which rule applies to a brief,
the stage plan each rule runs, how many variants a part gets, the label every number must carry, and the three
states an analysis may report.

Nothing here computes an engineering value. It only says how many stages there are and what a number must be able
to answer for: where it came from.
"""
from __future__ import annotations

import re

# ------------------------------------------------------------------ the three rules
RULE_PART = "part"
RULE_MINI = "mini_assembly"
RULE_BIG = "big_assembly"

# Rule A (one part), rule B (2-5 parts) and rule C (more than 5 parts). The stage names are the ones the job log
# and the report use, so a design can be read back stage by stage.
PART_STAGES = ("read", "research", "calculate", "concept", "variants", "show_and_choose")
MINI_STAGES = ("brief", "references", "concept_layout", "part_design", "joining_manufacturing",
               "assembly_review", "simulation", "dfm", "outputs")
# Rule C is rule B with a plan before any part is designed, and parts designed one at a time in the background.
BIG_STAGES = ("brief", "references", "assembly_plan", "part_design", "joining_manufacturing",
              "subassembly_review", "simulation", "dfm", "outputs")

# Rule B/C: the one point where a big assembly waits for the engineer before designing.
APPROVAL_STAGES = ("assembly_plan", "assembly_review", "subassembly_review")

PART_VARIANTS_DEFAULT = 5
PART_VARIANTS_ALLOWED = (3, 5, 7, 10)
MINI_VARIANTS_PER_PART = 3
BIG_VARIANTS_PER_PART = 3          # one recommendation plus two alternatives


def rule_for(parts: int) -> str:
    """Which rule a brief follows, from the number of parts it needs.

    1 part -> rule A, 2-5 -> rule B, more than 5 -> rule C. A brief with no parts is not a design.
    """
    if isinstance(parts, bool) or not isinstance(parts, int):
        raise TypeError("parts must be an int")
    if parts < 1:
        raise ValueError("a design needs at least one part")
    if parts == 1:
        return RULE_PART
    return RULE_MINI if parts <= 5 else RULE_BIG


def stages(rule: str) -> tuple:
    """The stages of one rule, in order."""
    try:
        return {RULE_PART: PART_STAGES, RULE_MINI: MINI_STAGES, RULE_BIG: BIG_STAGES}[rule]
    except KeyError:
        raise ValueError(f"unknown design rule: {rule!r}") from None


def stage_count(rule: str) -> int:
    return len(stages(rule))


def needs_approval(rule: str, stage: str) -> bool:
    """Does the design stop here for the engineer? Rule C stops once, before any part is designed (Start)."""
    return stage in APPROVAL_STAGES and stage in stages(rule)


def variants_for(rule: str, concept_count: int | None = None) -> int:
    """How many variants a part gets under this rule.

    Rule A: 5 by default, 3/5/7/10 when the engineer says so. Rules B and C: 3 per part, one of them the
    recommendation (rule C) and the other two alternatives.
    """
    if rule == RULE_PART:
        if concept_count is None:
            return PART_VARIANTS_DEFAULT
        if concept_count not in PART_VARIANTS_ALLOWED:
            raise ValueError(f"a part design can show {PART_VARIANTS_ALLOWED} variants, not {concept_count}")
        return concept_count
    if rule == RULE_MINI:
        return MINI_VARIANTS_PER_PART
    if rule == RULE_BIG:
        return BIG_VARIANTS_PER_PART
    raise ValueError(f"unknown design rule: {rule!r}")


def variant_roles(rule: str) -> tuple:
    """What each variant is for. Rule C names one recommendation and two alternatives; A and B compare equals."""
    return ("recommended", "alternative", "alternative") if rule == RULE_BIG else ("candidate",) * variants_for(rule)


# ------------------------------------------------------------------ numbers
GIVEN = "given"
COMPUTED = "computed"
ASSUMED = "assumed"
NUMBER_LABELS = (GIVEN, COMPUTED, ASSUMED)


class UnlabelledNumber(ValueError):
    """A number without a label, or a label without what it promises. Raised, never shown to the engineer."""


def label_number(value, label: str, source: str | None = None, unit: str | None = None,
                 standard: str | None = None) -> dict:
    """One number with the label the rules require.

    given: came from the engineer, so `source` names where (the brief, a message).
    computed: came from a solver or a formula, so `standard` names the formula or the reference it rests on.
    assumed: nothing was given and nothing could be computed, so `source` is the reference the realistic value
    came from, and the engineer may change it.
    """
    if label not in NUMBER_LABELS:
        raise UnlabelledNumber(f"{label!r} is not one of {NUMBER_LABELS}")
    if label == ASSUMED and not (source or "").strip():
        raise UnlabelledNumber("an assumed number needs the reference it came from")
    if label == COMPUTED and not (standard or "").strip():
        raise UnlabelledNumber("a computed number needs the formula or standard it was computed with")
    if label == GIVEN and not (source or "").strip():
        raise UnlabelledNumber("a given number needs the request it came from")
    out = {"value": value, "label": label}
    if source:
        out["source"] = source
    if standard:
        out["standard"] = standard
    if unit:
        out["unit"] = unit
    return out


# The source strings the engine already writes, turned into the three labels. Order matters: a value that came
# from a default stays `assumed` even when its reference is a standard table, because nobody gave it for this part.
_GIVEN_WORDS = ("user", "you", "the request", "the brief", "the engineer", "engineer")
_COMPUTED_WORDS = ("standard", "table", "iso ", "solver", "formula", "kernel", "fea", "benchmark", "physics/")
_ASSUMED_WORDS = ("default", "assum")


def label_for(source: str | None, value=None, unit: str | None = None) -> dict:
    """Rule 3 applied to a number that already names its source: `given`, `computed` or `assumed`.

    The engine's own source strings decide it: `user` / `the request` are given, `standard: ...` / the solver /
    the kernel are computed, `default: ...` is assumed. A source that is none of these is unlabelled, and this
    raises instead of guessing - the caller must show that row as unlabelled or fix the source.
    """
    text = str(source or "").strip()
    if not text:
        raise UnlabelledNumber("a number without a source is not allowed")
    low = text.lower()
    if any(w in low for w in _ASSUMED_WORDS):
        return label_number(value, ASSUMED, source=text, unit=unit)
    if any(w in low for w in _COMPUTED_WORDS):
        return label_number(value, COMPUTED, standard=text, unit=unit)
    if any(w in low for w in _GIVEN_WORDS):
        return label_number(value, GIVEN, source=text, unit=unit)
    raise UnlabelledNumber(f"{text!r} does not say where the number came from")


# A reader may hold a number under a name it could not fill in (`size_3`, `brief_number_2`). Such a name says
# nothing about which side of the part the number is, so a formula may not rest on it: rule 3's promise is that a
# computed number can be checked, and "V = size_1 * size_2 * size_3" cannot. The 4 Dec 2026 nozzle showed exactly
# that - three unnamed numbers (throat, exit, inlet) became an "envelope" volume.
UNNAMED_INPUT = re.compile(r"^(?:size|brief_number)_\d+$")


def check_number(item: dict) -> dict:
    """The same promise, checked on a number that was built somewhere else.

    A computed number also has to name the inputs it used, and every input has to be a named parameter: a computed
    number whose inputs are `size_n` is refused, because nobody can say what it computed.
    """
    if not isinstance(item, dict):
        raise UnlabelledNumber("a number is a dict with value, label and its source")
    if item.get("label") == COMPUTED:
        inputs = item.get("from") or item.get("inputs") or item.get("from_") or []
        unnamed = [str(x) for x in inputs if UNNAMED_INPUT.match(str(x))]
        if unnamed:
            raise UnlabelledNumber("a computed number must rest on named parameters, and "
                                   + ", ".join(unnamed[:3]) + " name no side of the part")
    return label_number(item.get("value"), item.get("label"), item.get("source"),
                        item.get("unit"), item.get("standard"))


def unlabelled(items) -> list:
    """The numbers that would have to be labelled before a report may show them."""
    bad = []
    for i, item in enumerate(items or []):
        try:
            check_number(item)
        except UnlabelledNumber as e:
            bad.append({"index": i, "reason": str(e)})
    return bad


# ------------------------------------------------------------------ analyses
RUNNING = "running"
NEEDS_INPUT = "needs_input"
UNAVAILABLE = "unavailable"
ANALYSIS_STATES = (RUNNING, NEEDS_INPUT, UNAVAILABLE)


def analysis_state(state: str, numbers=None, missing=None, reason: str | None = None,
                   endpoint: str | None = None) -> dict:
    """One analysis, reported honestly as running, needing input, or not available.

    running: carries the numbers and where they came from; nothing else counts as running.
    needs_input: names what is missing, so the engineer can supply it.
    unavailable: carries the solver's own reason.
    There is no fourth state: a run that did not happen is never reported as a pass.
    """
    if state not in ANALYSIS_STATES:
        raise ValueError(f"{state!r} is not one of {ANALYSIS_STATES}")
    out = {"state": state}
    if endpoint:
        out["endpoint"] = endpoint
    if state == RUNNING:
        nums = list(numbers or [])
        bad = unlabelled(nums)
        if not nums or bad:
            raise UnlabelledNumber("a running analysis reports its numbers with their labels"
                                   + (f" ({bad[0]['reason']})" if bad else ""))
        out["numbers"] = nums
    elif state == NEEDS_INPUT:
        miss = [str(m).strip() for m in (missing or []) if str(m).strip()]
        if not miss:
            raise ValueError("an analysis that needs input has to name what is missing")
        out["missing"] = miss
    else:
        if not (reason or "").strip():
            raise ValueError("an analysis that is not available has to carry the solver's reason")
        out["reason"] = reason.strip()
    return out


def summary(rule: str, parts: int, concept_count: int | None = None) -> dict:
    """What the engine tells the UI before it starts: the rule, its stages and the variants per part."""
    return {"rule": rule, "parts": parts, "stages": list(stages(rule)), "stage_count": stage_count(rule),
            "variants_per_part": variants_for(rule, concept_count),
            "variant_roles": list(variant_roles(rule)),
            "needs_approval": [s for s in stages(rule) if needs_approval(rule, s)]}
