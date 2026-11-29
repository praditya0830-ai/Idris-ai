"""The three design rules of 29 Nov 2026, as code: stages, variants, number labels, analysis states."""
import pytest

import design_rules as R


def test_the_rule_follows_the_number_of_parts():
    assert R.rule_for(1) == R.RULE_PART
    assert R.rule_for(2) == R.RULE_MINI
    assert R.rule_for(5) == R.RULE_MINI
    assert R.rule_for(6) == R.RULE_BIG
    with pytest.raises(ValueError):
        R.rule_for(0)
    with pytest.raises(TypeError):
        R.rule_for(True)


def test_each_rule_runs_its_own_stages_in_order():
    assert R.stages(R.RULE_PART) == ("read", "research", "calculate", "concept", "variants", "show_and_choose")
    assert R.stage_count(R.RULE_MINI) == 9
    assert R.stage_count(R.RULE_BIG) == 9
    # rule C adds the assembly plan before any part and substitutes the sub-assembly review
    big = R.stages(R.RULE_BIG)
    assert big[2] == "assembly_plan" and big.index("assembly_plan") < big.index("part_design")
    assert "subassembly_review" in big and "assembly_review" not in big
    with pytest.raises(ValueError):
        R.stages("gearbox")


def test_a_big_assembly_stops_once_before_designing():
    assert R.needs_approval(R.RULE_BIG, "assembly_plan") is True
    assert R.needs_approval(R.RULE_BIG, "part_design") is False
    assert R.needs_approval(R.RULE_PART, "assembly_plan") is False


def test_results_follow_the_rule_and_the_engineer_choice():
    assert R.variants_for(R.RULE_PART) == 5
    for n in (3, 5, 7, 10):
        assert R.variants_for(R.RULE_PART, n) == n
    with pytest.raises(ValueError):
        R.variants_for(R.RULE_PART, 4)          # only 3/5/7/10
    assert R.variants_for(R.RULE_MINI) == 3
    assert R.variants_for(R.RULE_BIG) == 3
    assert R.variant_roles(R.RULE_BIG) == ("recommended", "alternative", "alternative")
    assert R.variant_roles(R.RULE_PART) == ("candidate",) * 5


def test_every_number_carries_a_label_it_can_prove():
    given = R.label_number(20.0, R.GIVEN, source="the brief: shaft 20 mm", unit="mm")
    assert given == {"value": 20.0, "label": "given", "source": "the brief: shaft 20 mm", "unit": "mm"}
    computed = R.label_number(3.14, R.COMPUTED, standard="Shigley 10-1", unit="mm")
    assert computed["standard"] == "Shigley 10-1"
    assumed = R.label_number(2.0, R.ASSUMED, source="ISO 4762 bolt clearance (medium fit)")
    assert assumed["source"].startswith("ISO 4762")


def test_a_label_without_its_source_is_refused():
    with pytest.raises(R.UnlabelledNumber):
        R.label_number(2.0, R.ASSUMED)                     # no reference for an assumption
    with pytest.raises(R.UnlabelledNumber):
        R.label_number(2.0, R.COMPUTED)                    # no formula or standard
    with pytest.raises(R.UnlabelledNumber):
        R.label_number(2.0, R.GIVEN)                       # no request it came from
    with pytest.raises(R.UnlabelledNumber):
        R.label_number(2.0, "guess")                       # not one of the three labels
    bad = R.unlabelled([{"value": 1.0}, {"value": 2.0, "label": "given", "source": "brief"}])
    assert [b["index"] for b in bad] == [0] and bad[0]["reason"]


def test_an_analysis_is_running_needs_input_or_unavailable_only():
    num = R.label_number(99.99, R.COMPUTED, standard="bar_tension_stress gate")
    running = R.analysis_state(R.RUNNING, numbers=[num], endpoint="POST /part-check")
    assert running["state"] == "running" and running["numbers"][0]["standard"]
    assert R.analysis_state(R.NEEDS_INPUT, missing=["the load case"])["missing"] == ["the load case"]
    assert R.analysis_state(R.UNAVAILABLE, reason="the solver is not deployed")["reason"]
    with pytest.raises(R.UnlabelledNumber):
        R.analysis_state(R.RUNNING, numbers=[{"value": 99.99}])      # a number without its label
    with pytest.raises(R.UnlabelledNumber):
        R.analysis_state(R.RUNNING)                                  # nothing to show is not running
    with pytest.raises(ValueError):
        R.analysis_state(R.NEEDS_INPUT)
    with pytest.raises(ValueError):
        R.analysis_state(R.UNAVAILABLE)
    with pytest.raises(ValueError):
        R.analysis_state("passed")


def test_the_summary_is_what_the_ui_needs_before_starting():
    s = R.summary(R.RULE_BIG, 11)
    assert s["rule"] == "big_assembly" and s["parts"] == 11 and s["stage_count"] == 9
    # rule C stops twice: Start before any part is designed, and the review before the final assembly
    assert s["variants_per_part"] == 3
    assert s["needs_approval"] == ["assembly_plan", "subassembly_review"]
