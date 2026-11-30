"""The five fixed acceptance prompts of rule A, and the questions the tests and the live run both ask of a result.

Arya's review of 29 Nov 2026 (item F) asks for a fixed set of five prompts from
`specs/perintah-freebuff-alur-desain-claude-riset-varian.md`. That appendix is not in this repository, so the
sentences below are the fixed set this repository runs today; when the appendix lands, change `PROMPTS` here and both
the CI test (`tests/test_design_flow_acceptance.py`) and the live run (`tools/run_live.py`) follow it, with no other
edit.

The checks here are the ones a design brief must pass, whatever the model writes:

  * the reader says `design` (a brief is never refused);
  * the six stages run in order, from the events the flow really logged;
  * a part gets five variants;
  * every number carries given / computed / assumed;
  * no material is silently replaced (the word S235 only appears when the engineer wrote it);
  * the answer never asks for a closed mesh or refuses the brief.
"""
from __future__ import annotations

# Uji 01-05: five briefs that differ in process, material and shape class, and one that carries the words the old
# keyword veto used to catch (FEA, stress, torque) to prove a design brief is still read as a design.
PROMPTS = (
    ("uji-01", "Design an L bracket from 6 mm aluminium sheet, 120 x 80 x 60 mm, bent on a press brake, "
               "it must hold 25 kg."),
    ("uji-02", "Design a motor mounting flange, 140 mm diameter, 20 mm thick, aluminium, CNC milled, "
               "with 4 bolt holes on a 110 mm circle."),
    ("uji-03", "Design a welded steel tube frame for a workbench, 1200 x 600 x 850 mm, 40 x 40 x 3 mm square tube, "
               "MIG welded."),
    ("uji-04", "Design an electronics enclosure 200 x 150 x 80 mm in 2 mm steel sheet with a removable lid; "
               "check the FEA stress and the torque on the lid screws."),
    ("uji-05", "Design a clamp bracket in PA12 for laser powder bed fusion, 90 x 40 x 35 mm, wall 3 mm, "
               "it must resist 50 N."),
)

# Words that must never appear in the answer to a design brief: a refusal, or a request the design flow cannot meet.
REFUSAL_WORDS = ("closed mesh", "needs closed", "cannot design", "can't design", "not a design request",
                 "please describe a part")

# The one material rule 3 forbids from appearing on its own.
FORBIDDEN_MATERIAL = "S235"


def all_numbers(result: dict) -> list:
    """Every number the flow produced, with the label it carries: calculate, then each variant's DFM numbers."""
    out = list((result or {}).get("numbers") or [])
    for v in (result or {}).get("variants") or []:
        dfm = (v or {}).get("dfm") or {}
        out.extend(dfm.get("numbers") or [])
    return [n for n in out if isinstance(n, dict)]


def unlabelled_numbers(result: dict) -> list:
    """The numbers that carry no given / computed / assumed label. Empty is the only passing answer."""
    import design_rules as rules
    return rules.unlabelled(all_numbers(result))


def refusals(result: dict) -> list:
    """Refusal phrases found in what the engineer would read. Empty is the only passing answer."""
    import json
    text = str((result or {}).get("answer") or "").lower()
    found = [w for w in REFUSAL_WORDS if w in text]
    # the idea/error text of a variant may quote a kernel error; only the answer of the flow is judged here
    return found


def silent_material(result: dict, prompt: str) -> bool:
    """True when the result turns the engineer's material into S235 without saying where the grade came from.

    Rule 3 forbids a material replaced on its own. The material designations (#54) let the engine name the grade of
    a family the sentence really names - "welded steel ..." becomes Structural steel S235 (EN 10025-2) with its
    standard - and that is a named grade, not a substitution, as long as the claim carries its source and the
    sentence names that family. What still fails: S235 in a brief that names no material, or names another family
    (aluminium, PA12), and an S235 claim with no source at all.
    """
    import json
    text = str(prompt or "").lower()
    if FORBIDDEN_MATERIAL.lower() in text:
        return False
    named_steel = any(w in text for w in ("steel", "baja"))
    claims, seen = [], False

    def walk(o):
        nonlocal seen
        if isinstance(o, dict):
            if "material" in o or "material_grade" in o:
                claim = {k: o.get(k) for k in ("material", "material_grade", "material_source",
                                               "material_standard")}
                if FORBIDDEN_MATERIAL.lower() in json.dumps(claim, default=str).lower():
                    claims.append(claim)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(result or {})
    seen = FORBIDDEN_MATERIAL.lower() in json.dumps(result or {}, default=str).lower()
    if not claims:
        return seen                      # S235 printed somewhere that is not a material claim at all
    return any(not (named_steel and (c.get("material_source") or c.get("material_standard"))) for c in claims)


def stage_order(result: dict) -> list:
    """The stages in the order their events first appear (what really ran, not the plan)."""
    order = []
    for e in (result or {}).get("events") or []:
        st = e.get("stage")
        if st and st not in order:
            order.append(st)
    return order


def summary(result: dict) -> dict:
    """The acceptance questions as plain data, so the test and the live run report the same thing."""
    import design_rules as rules
    states = {row.get("stage"): row.get("state") for row in (result or {}).get("stages") or []}
    return {"intent": ((result or {}).get("read") or {}).get("intent"),
            "stage_order": stage_order(result),
            "stages": states,
            "planned_stages": list(rules.PART_STAGES),
            "variant_count": (result or {}).get("variant_count"),
            "variants": len((result or {}).get("variants") or []),
            "unlabelled": [n.get("k") for n in unlabelled_numbers(result)],
            "refusals": refusals(result),
            "numbers": len(all_numbers(result))}
