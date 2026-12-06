"""The brief's flange is part of the contract, and the recipe has to make it (Part 3b, 5 Dec 2026).

Review of #95-#98: `brief_contract.from_brief` on the exact Uji-tangga-2 nozzle brief returned `flanges: []`, although
the brief writes "inlet flange Ø110 mm, 8 mm thick" - the 8 x M6 on the PCD 95 was read, the flange itself was not.
Every test here starts from the briefs in `tests/fixtures/briefs/`, which are the briefs the solver tests with.
"""
import pathlib

import brief_contract

BRIEFS = pathlib.Path(__file__).resolve().parent / "fixtures" / "briefs"
NOZZLE_PLAIN = (BRIEFS / "nozzle-plain.txt").read_text(encoding="utf-8")
NOZZLE_FULL = (BRIEFS / "nozzle-full.txt").read_text(encoding="utf-8")
ENCLOSURE = (BRIEFS / "enclosure-manus.txt").read_text(encoding="utf-8")
INDONESIAN = (BRIEFS / "indonesian.txt").read_text(encoding="utf-8")

FLANGE_STEPS = [
    {"id": "base", "type": "sketch", "p": {"prof": "circle", "D": 110, "plane": "XY"}},
    {"id": "body", "type": "push", "p": {"dist": 8, "op": "add"}},
]


def test_the_nozzle_briefs_give_the_flange_they_write():
    for text in (NOZZLE_PLAIN, NOZZLE_FULL):
        contract = brief_contract.from_brief(text, {})
        assert len(contract["flanges"]) == 1, contract["flanges"]
        fl = contract["flanges"][0]
        assert (fl["d_mm"], fl["t_mm"]) == (110.0, 8.0)
        assert fl["quote"] in text and "flange" in fl["quote"].lower()


def test_the_flange_is_read_in_the_words_engineers_write():
    cases = {
        "an inlet flange Ø110 mm, 8 mm thick at the throat": (110.0, 8.0),
        "inlet flange Ø110 × 8 mm": (110.0, 8.0),
        "flens Ø110 tebal 8 mm di saluran masuk": (110.0, 8.0),
        "flange 110 mm x 8 mm with 8 x M6 holes on a 95 mm PCD": (110.0, 8.0),
    }
    for text, want in cases.items():
        got = brief_contract.from_brief(text, {})["flanges"]
        assert got, text
        assert (got[0]["d_mm"], got[0]["t_mm"]) == want, (text, got)
        assert got[0]["quote"] in text, (text, got[0]["quote"])


def test_a_flange_with_only_one_number_states_no_flange():
    """A size nobody stated is never invented: \"a flange at the inlet\" is not a Ø110 x 8."""
    assert brief_contract.from_brief("a flange at the inlet, 8 x M6 on a 95 mm PCD", {})["flanges"] == []
    assert brief_contract.from_brief("a flange Ø110 mm at the inlet", {})["flanges"] == []


def test_the_enclosure_briefs_state_no_flange():
    assert brief_contract.from_brief(ENCLOSURE, {})["flanges"] == []
    assert brief_contract.from_brief(INDONESIAN, {})["flanges"] == []


def test_the_reader_s_flange_and_the_rules_flange_are_the_same_flange():
    read = {"brief": NOZZLE_PLAIN, "features": [
        {"type": "flange", "d": 110, "t": 8, "quote": "flange 110 mm x 8 mm"},
        {"type": "bolt_pattern", "count": 8, "d": "M6", "pcd": 95, "quote": "8 x M6 clearance holes on a 95 mm PCD"},
    ]}
    assert len(brief_contract.from_read(read)["flanges"]) == 1
    # a reading that forgot the flange does not shrink the part: the rules' row is kept, labelled as theirs
    read["features"] = read["features"][1:]
    contract = brief_contract.from_read(read)
    assert len(contract["flanges"]) == 1
    assert contract["flanges"][0]["source"] == "found by fallback rules"


def test_a_recipe_that_makes_the_flange_matches():
    contract = brief_contract.from_brief(NOZZLE_PLAIN, {})
    verdict = brief_contract.compare(contract, FLANGE_STEPS, material="inconel")
    assert verdict["checked"]["flange"] == "ok", verdict["mismatches"]
    assert verdict["flanges"][0]["disc_mm"] == 110 and verdict["flanges"][0]["thickness_mm"] == 8


def test_a_recipe_without_the_flange_is_a_mismatch():
    contract = brief_contract.from_brief(NOZZLE_PLAIN, {})
    steps = [{"id": "base", "type": "sketch", "p": {"prof": "circle", "D": 90, "plane": "XY"}},
             {"id": "body", "type": "push", "p": {"dist": 8, "op": "add"}}]
    verdict = brief_contract.compare(contract, steps, material="inconel")
    assert verdict["status"] == "mismatch"
    flange = [m for m in verdict["mismatches"] if m["what"] == "flange"]
    assert flange and "no Ø110 disc 8 mm thick" in flange[0]["why"]


def test_a_flange_of_the_wrong_thickness_is_a_mismatch():
    contract = brief_contract.from_brief(NOZZLE_PLAIN, {})
    steps = [{"id": "base", "type": "sketch", "p": {"prof": "circle", "D": 110, "plane": "XY"}},
             {"id": "body", "type": "push", "p": {"dist": 12, "op": "add"}}]
    assert brief_contract.compare(contract, steps, material="inconel")["checked"]["flange"] == "mismatch"


def test_the_kernel_section_at_the_flange_height_is_the_judge():
    contract = brief_contract.from_brief(NOZZLE_PLAIN, {})
    good = {"state": "ok", "sections": {"z=4": {"at": 4.0, "state": "measured",
                                                "outer_diameter": {"value": 110.2}}}}
    verdict = brief_contract.compare(contract, FLANGE_STEPS, material="inconel", measured=good)
    assert verdict["checked"]["flange"] == "ok"
    assert verdict["flanges"][0]["source"].startswith("kernel section")
    bad = {"state": "ok", "sections": {"z=4": {"at": 4.0, "state": "measured",
                                               "outer_diameter": {"value": 104.0}}}}
    verdict = brief_contract.compare(contract, FLANGE_STEPS, material="inconel", measured=bad)
    assert verdict["checked"]["flange"] == "mismatch"
    assert "Ø104" in verdict["mismatches"][-1]["recipe"]


def test_the_loop_asks_the_worker_for_the_middle_of_each_flange():
    contract = brief_contract.from_brief(NOZZLE_PLAIN, {})
    assert brief_contract.flange_sections(contract) == {"z=4": {"z": 4.0, "axis": "z"}}


def test_the_loop_measures_the_flange_at_its_own_height():
    """The section the worker is asked for sits in the middle of the flange (8 mm thick -> z = 4)."""
    import design_loop

    class Worker:
        def __init__(self):
            self.sections = None

        def configured(self):
            return True

        def build(self, steps, sections=None, density=None, dfm=None):
            self.sections = dict(sections or {})
            got = {name: {"at": spec["z"], "state": "measured", "loops": 1,
                          "outer_diameter": {"value": 110.0}} for name, spec in self.sections.items()}
            return {"state": "ok", "bounds": [[0, 0, 0], [110, 110, 8]], "sections": got, "volume": 1.0,
                    "dfm": {"checks": []}}

    worker = Worker()
    design_loop.run_variant(brief=NOZZLE_PLAIN, steps=FLANGE_STEPS, worker=worker, process="lpbf", max_rounds=1)
    assert "z=4" in (worker.sections or {}), worker.sections
    assert worker.sections["z=4"]["z"] == 4.0
