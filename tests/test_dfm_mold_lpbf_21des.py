"""Injection molding and LPBF overhang in the mesh DFM (21 Dec 2026, Arya: add the CAD features that were missing).

Every molding rule is a molder's guideline with its page, so it warns and never fails a part; a resin with no row in
the table (PLA) is not judged, never given another resin's numbers."""
from __future__ import annotations

import numpy as np

import design_dfm
import design_flow
from assembly3d import build_box
from physics import dfm_part as dp
from physics import dfm_rules


def mesh(*boxes):
    tris = []
    for b in boxes:
        v, f = build_box(*b)
        tris.append(np.asarray(v, float)[np.asarray(f)])
    t = np.concatenate(tris)
    return {"positions": t.reshape(-1).tolist(), "indices": list(range(len(t) * 3))}


def rows(payload):
    return {c["id"]: c for c in dp.measure(payload)["checks"]}


def test_abs_plate_2_5_mm_is_within_the_wall_range_and_its_vertical_sides_need_draft():
    r = rows({**mesh((0, 60, 0, 40, 0, 2.5)), "process": "mold", "material": "abs"})
    assert r["min_wall"]["status"] == "pass" and r["min_wall"]["limit"] == 1.143
    assert r["max_wall"]["status"] == "pass" and r["max_wall"]["limit"] == 3.556
    assert r["wall_uniformity"]["status"] == "pass"
    assert r["draft"]["status"] == "warn" and r["draft"]["value"] > 0       # the four side faces have 0 deg draft
    assert r["mold_undercut"]["status"] == "pass"
    for k in ("min_wall", "max_wall", "draft", "wall_uniformity", "mold_undercut"):
        assert r[k]["status"] != "fail"                                     # guidelines never fail a part


def test_an_8_mm_abs_wall_is_above_the_molding_guideline():
    r = rows({**mesh((0, 60, 0, 40, 0, 8)), "process": "mold", "material": "abs"})
    assert r["max_wall"]["status"] == "warn" and r["max_wall"]["value"] == 8.0
    assert "Protolabs" in r["max_wall"]["source"]


def test_a_bridge_is_a_straight_pull_undercut():
    r = rows({**mesh((0, 60, 0, 40, 0, 3), (0, 60, 0, 40, 10, 13), (0, 5, 0, 40, 3, 10), (55, 60, 0, 40, 3, 10)),
              "process": "mold", "material": "abs"})
    assert r["mold_undercut"]["status"] == "warn" and r["mold_undercut"]["value"] > 0.001


def test_pla_has_no_molding_row_and_is_not_borrowed():
    r = rows({**mesh((0, 60, 0, 40, 0, 2.5)), "process": "mold", "material": "pla"})
    assert r["min_wall"]["status"] == "not_checked" and r["max_wall"]["status"] == "not_checked"


def test_lpbf_overhang_is_measured_not_only_fdm():
    # a plate held 10 mm above the build plate by a stem: its underside overhangs (the stem's foot sits on the plate)
    r = rows({**mesh((0, 10, 0, 40, 0, 10), (-25, 35, 0, 40, 10, 12.5)), "process": "lpbf", "material": "steel"})
    assert r["overhang"]["status"] == "warn" and "PBF-LB/M" in r["overhang"]["message"]


def test_the_face_on_the_build_plate_is_not_an_overhang():
    """Manual test 21 Dec 2026: a part's foot on the build plate was counted as overhang."""
    r = rows({**mesh((0, 60, 0, 40, 0, 2.5)), "process": "lpbf", "material": "steel"})
    assert r["overhang"]["status"] == "pass" and r["overhang"]["value"] == 0


def test_the_sources_are_named_and_marked_as_guidelines():
    assert dfm_rules.WALL_SOURCE["mold"]["status"] == dfm_rules.UNVERIFIED
    for rule in ("draft", "uniform_wall", "inside_corner", "undercut"):
        assert dfm_rules.MOLD_RULES[rule]["source"]
    assert dfm_rules.MOLD_RULES["draft"]["min_deg"] == 0.5


def test_the_brief_words_reach_the_mold_process():
    assert design_dfm.process_word("injection molding") == "mold"
    assert design_dfm.process_word("ABS, injection moulding") == "mold"
    assert any(w == "injection mold" and c == "mold" for w, c in design_flow._PROCESSES)
