"""A hole is measured where the hole is: the brief's Ø is the bore, the section lists every loop, and a section
asked for at a height the part does not have is asked for again at the middle of the part.

Part 2a of 5 Dec 2026 (kernel cut and hole). Before this, the exact enclosure brief could not be run to `done`:
"Ø15 mm through hole" was read as the part's outside diameter, the kernel section reported only its first inner
loop (the M6, not the Ø15), and the default height for a hole was z = 0, which is the bottom face.
"""
import given_checks


def test_a_diameter_followed_by_hole_is_the_bore_not_the_outside():
    assert given_checks._diameter_is_a_hole("a Ø15 mm through hole centered 20 mm from the short edge", 15) is True
    assert given_checks._diameter_is_a_hole("enclosure with a Ø10 hole in the lid", 10) is True
    # a shaft's own outside Ø is not turned into a hole by a hole mentioned later in the sentence
    assert given_checks._diameter_is_a_hole("a stepped shaft Ø30 with a Ø10 hole through it", 30) is False
    assert given_checks._diameter_is_a_hole("a stepped shaft Ø30 with a Ø10 hole through it", 10) is True


def test_the_enclosure_brief_checks_the_bore_as_an_inner_diameter():
    checks = given_checks.checks_from_brief(
        "Design a 80 x 50 x 30 mm aluminium enclosure with R5 outer corners, a Ø15 mm through hole centered 20 mm "
        "from the short edge and 25 mm from the other datum, an internal pocket, and four corner fastener holes.")
    got = [c for c in checks if c["kind"] == "diameter"]
    assert len(got) == 1 and got[0]["measure"] == "inner_diameter", got


def test_the_bore_is_matched_to_the_loop_of_its_own_size_not_the_first_one():
    """The section carries five inner loops (Ø15 and four M6); the Ø15 check has to find its own."""
    measured = {"state": "ok", "sections": {"z=0": {
        "at": 15.0, "state": "measured", "loops": 6,
        "outer_diameter": {"value": 80.0}, "diameter": {"value": 71.3},
        "inner_diameter": {"value": 5.994, "method": "mean radius of the inner loop"},
        "holes": [{"d": 5.994, "at": [-36.0, -21.0]}, {"d": 14.986, "at": [20.007, 25.0]}],
        "wall": {"value": 8.0}}}}
    checks = [{"id": "diameter:a@0", "kind": "diameter", "name": "a", "given": 15.0, "axis": "z", "at": 0.0,
               "tol": 0.5, "label": "given", "measure": "inner_diameter"}]
    got = given_checks.run(checks, measured)
    assert got["passed"] == 1 and got["failed"] == 0, got["checks"]
    assert abs(got["checks"][0]["observed"] - 14.986) < 0.01


def test_a_section_asked_for_a_height_the_part_does_not_have_is_asked_again_at_the_middle():
    """z = 0 is the bottom face, so the kernel answers "empty"; the loop measures again where the part is."""
    import design_loop

    calls = []

    class Worker:
        def build(self, steps, sections=None, density=None, dfm=None):
            calls.append(dict(sections or {}))
            asked = (sections or {}).get("z=0") or {}
            return {"state": "ok", "bounds": [[0, 0, 0], [80, 50, 30]],
                    "sections": {"z=0": {"at": asked.get("z"), "state": "measured", "loops": 2,
                                         "holes": [{"d": 15.0, "at": [20.0, 25.0]}]}}}

    got = design_loop._section_at_mid_height(Worker(), [], {"state": "ok", "bounds": [[0, 0, 0], [80, 50, 30]],
                                                           "sections": {"z=0": {"at": 0, "state": "empty"}}}, [])
    assert calls[0]["z=0"]["z"] == 15.0
    assert got["sections"]["z=0"]["state"] == "measured"
    assert got["sections"]["z=0"]["measured_at_mid_height"] is True
    assert got["sections"]["z=0"]["asked_at"] == 0


def test_a_corner_hole_is_a_corner_hole_whether_the_plate_starts_at_the_origin_or_is_centred():
    """`feature_recipe` draws the plate from (0, 0); older recipes were written about the middle of the part."""
    import brief_contract
    contract = {"stated": True, "material": None, "holes": [], "pockets": 0, "fillets": [],
                "patterns": [{"kind": "corner", "count": 4, "d_mm": 6, "quote": "four corner fastener holes"}]}
    sketch = {"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 80, "Hh": 50, "u": 0, "v": 0}}
    from_origin = [sketch] + [{"id": f"h{i}", "type": "hole", "p": {"D": 6, "x": x, "y": y}}
                              for i, (x, y) in enumerate([(6, 6), (74, 6), (6, 44), (74, 44)], 1)]
    centred = [sketch] + [{"id": f"h{i}", "type": "hole", "p": {"D": 6, "x": x, "y": y}}
                          for i, (x, y) in enumerate([(-34, -19), (34, -19), (-34, 19), (34, 19)], 1)]
    assert brief_contract.compare(contract, from_origin)["status"] == "ok"
    assert brief_contract.compare(contract, centred)["status"] == "ok"
