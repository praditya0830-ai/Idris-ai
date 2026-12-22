"""IDRIS Buildease (#10): Boothroyd-Dewhurst minimum part count and DFA index, honest about missing answers/times."""
import copy

import pytest

import solvers  # noqa: F401
from ace_core import registry as R
from solvers import dfa_assembly as D


def test_benchmark_hand_example():
    r = R.verify("dfa_assembly")
    assert r["all_pass"], r["report"]


def test_candidates_are_the_parts_with_three_no_answers():
    o = R.run("dfa_assembly", D.EX)["outputs"]
    cand = {c["part"]: c["count"] for c in o["candidates"]}
    assert cand == {"Screw M5x12": 4, "Label": 1}
    assert o["parts_total"] == 8 and o["theoretical_minimum"] == 3
    assert o["fasteners_total"] == 4 and o["fastener_variety"] == 1


def test_never_a_verdict():
    res = R.run("dfa_assembly", D.EX)
    assert res["verdict"] == "RAN_NOT_JUDGED" and res["checks"] == []


def test_unanswered_part_blocks_the_minimum_and_the_index():
    p = copy.deepcopy(D.EX)
    for k in ("moves_relative", "different_material", "separate_for_service"):
        p["parts"][4].pop(k)
    o = R.run("dfa_assembly", p)["outputs"]
    assert o["theoretical_minimum"] is None and o["dfa_index"] is None


def test_missing_times_block_only_the_index():
    p = copy.deepcopy(D.EX)
    p["parts"][2].pop("insertion_s")
    res = R.run("dfa_assembly", p)
    assert res["outputs"]["theoretical_minimum"] == 3 and res["outputs"]["dfa_index"] is None
    assert any("no time table" in w for w in res["warnings"])


def test_several_directions_and_fastener_specs_are_flagged():
    p = copy.deepcopy(D.EX)
    p["parts"][1]["insertion_direction"] = "+x"
    p["parts"].append({"name": "Screw M6", "qty": 2, "moves_relative": False, "different_material": False,
                       "separate_for_service": False, "is_fastener": True, "fastener_spec": "ISO 4762 M6x16"})
    res = R.run("dfa_assembly", p)
    assert res["outputs"]["insertion_directions"] == ["+x", "-z"]
    assert any("2 directions" in w for w in res["warnings"])
    assert any("2 different fastener specs" in w for w in res["warnings"])


def test_removing_the_screws_raises_the_index():
    base = R.run("dfa_assembly", D.EX)["outputs"]["dfa_index"]
    p = copy.deepcopy(D.EX)
    p["parts"] = [x for x in p["parts"] if not x.get("is_fastener")]
    assert R.run("dfa_assembly", p)["outputs"]["dfa_index"] > base


def test_bad_inputs_refused():
    assert R.run("dfa_assembly", {"parts": []})["ok"] is False
    assert R.run("dfa_assembly", {"parts": [{"name": "A", "qty": 0}]})["ok"] is False
    assert R.run("dfa_assembly", {"parts": [{"name": "A"}, {"name": "B", "moves_relative": "yes"}]})["ok"] is False
