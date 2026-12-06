"""A bolt hole is a clearance hole, not a hole of the bolt's own diameter (Part 3c, 5 Dec 2026).

Review of #95-#98: the kernel tests and recipes built "M6" as Ø6. A bolt does not pass through Ø6 (an ISO 273 medium
clearance for M6 is 6.6), and a tapped M6 is not Ø6 either (tap drill 5.0). The numbers come from `physics/catalog.py`,
the table IDRIS already carries with its sources; `hole_sizes` only reads which hole the brief means.
"""
import platform

import brief_contract
import cad_steps
import hole_sizes
from physics import catalog

ENCLOSURE_READ = {
    "brief": ("Design a 80 x 50 x 30 mm aluminium enclosure with R5 outer corners, a Ø15 mm through hole centered "
              "20 mm from the short edge and 25 mm from the other datum, an internal pocket, and four corner "
              "fastener holes. Use AlMgSi 1 F31."),
    "features": [{"type": "hole", "count": 4, "d": "M6", "pattern": "corner",
                  "quote": "four corner fastener holes"}],
}


def test_every_size_in_the_catalog_is_read_the_same_way():
    for size, (pitch, tap, fine, medium, coarse) in catalog.METRIC.items():
        got = hole_sizes.resolve(size)
        assert got["d_mm"] == medium, size
        assert got["kind"] == "clearance" and got["series"] == "medium"
        assert "ISO 273" in got["source"]
        tapped = hole_sizes.resolve(size, kind="tapped")
        assert tapped["d_mm"] == tap and tapped["thread"] is True, size
        assert "tap drill" in tapped["source"]


def test_a_bolt_circle_of_m6_holes_is_eight_clearance_holes():
    contract = brief_contract.from_brief(
        "Design a rocket nozzle: flange 110 mm x 8 mm with 8 x M6 clearance holes on a 95 mm PCD.", {})
    bolt = contract["bolt_patterns"][0]
    assert (bolt["count"], bolt["d_mm"], bolt["pcd_mm"]) == (8, 6.6, 95)
    assert bolt["label"] == "assumed" and bolt["bolt"] == "M6"
    assert "Ø6.6" in bolt["assumed_why"] and "ISO 273" in bolt["d_source"]


def test_a_tapped_hole_is_the_tap_drill_with_the_thread_written_down():
    contract = brief_contract.from_brief("a mounting plate with 4 x M6 tapped holes", {})
    hole = contract["holes"][0]
    assert (hole["count"], hole["d_mm"]) == (4, 5.0)
    assert hole["thread"] is True and hole["hole_kind"] == "tapped"
    assert "tap drill" in hole["d_source"]


def test_mounting_holes_at_the_corners_are_clearance_holes():
    contract = brief_contract.from_brief("a plate with 4 x M6 mounting holes at the corners", {})
    pattern = contract["patterns"][0]
    assert (pattern["kind"], pattern["count"], pattern["d_mm"]) == ("corner", 4, 6.6)


def test_the_reader_s_m6_is_resolved_too():
    contract = brief_contract.from_read(ENCLOSURE_READ)
    pattern = contract["patterns"][0]
    assert pattern["d_mm"] == 6.6 and pattern["bolt"] == "M6"


def test_a_stated_diameter_is_not_re_read():
    contract = brief_contract.from_brief("a plate with a Ø6.6 mm hole", {})
    hole = contract["holes"][0]
    assert hole["d_mm"] == 6.6
    assert "label" not in hole or hole["label"] == "given"


def test_the_recipe_translation_reads_a_bolt_size_as_the_hole_it_needs():
    bolt = cad_steps.to_worker([{"type": "hole", "p": {"d": "M6", "x": 0, "y": 0}}])["steps"][0]
    assert bolt["p"]["d"] == 6.6
    tapped = cad_steps.to_worker([{"type": "hole", "p": {"d": "M6", "x": 0, "y": 0, "kind": "tapped"}}])["steps"][0]
    assert tapped["p"]["d"] == 5.0
    pattern = cad_steps.to_worker([{"type": "pattern", "p": {"kind": "circle", "count": 8, "d": "M6", "pcd": 95}}])
    assert pattern["steps"][0]["p"]["d"] == 6.6
    stated = cad_steps.to_worker([{"type": "hole", "p": {"d": 6.6, "x": 0, "y": 0}}])["steps"][0]
    assert stated["p"]["d"] == 6.6


def test_a_size_the_catalog_does_not_know_is_refused_not_guessed():
    assert hole_sizes.resolve("M99") is None
    assert hole_sizes.resolve("M6")["d_mm"] == 6.6
    assert hole_sizes.kind_for("4 x M6 tapped holes") == "tapped"
    assert hole_sizes.kind_for("4 x M6 bolt holes") == "clearance"
    assert hole_sizes.kind_for("four corner fastener holes") == "clearance"
