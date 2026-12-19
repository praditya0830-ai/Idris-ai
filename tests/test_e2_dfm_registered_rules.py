"""E2 (perintah Tim solver 18 Dec 2026): registered DFM rules must run in dfm_part, never pass by absence.

capabilities registered sheet_bend, sheet_hole_bend, cavity and inside_corner, but solvers/dfm_part did not
run or declare the first three, so the 100-brief replay (18 Dec) left four false passes waiting on E2:
  * 40 sheet t2, bend R1        -> PASS on min_wall alone, no bend row (bend fields were even rejected)
  * 41 sheet t3, Ø6 hole 4 mm from the bend -> PASS, hole-to-bend never checked
  * 43 LPBF closed cavity       -> PASS, no powder-escape finding
  * 99 pocket R1, tool Ø6       -> PASS, inside_corner not_checked (winding) beside a passing min_wall
Fix: every registered rule for the requested process emits a numeric pass/warn/fail row or not_checked with
its reason; an applicable not_checked blocks a plain PASS; inconsistent winding is an ERROR; the summary
counts "N cek lulus, M belum dicek: ..." and never claims every check passed over an unchecked rule.
Briefs 37/42/44 keep their pre-E2 verdicts and 46 with correct winding still FAILs its undercut.
"""
import numpy as np

from ace_core.http_routes import handle_post
from solvers.dfm_part import _box_mesh
from tests.test_dfm_part import _c_bracket, _closed_cavity, _l_bracket, _outline


def _dfm(payload):
    return handle_post("/dfm/part", payload)


def _row(body, cid):
    return [f for f in body["outputs"]["findings"] if f["id"] == cid][0]


def _pocket(radius):
    """L-profile whose inside corner is a faceted arc of the given radius (brief 99: R1/R3/R5, tool Ø6)."""
    c = 5.0 + radius
    arc = [(c - radius * np.sin(t), c - radius * np.cos(t))
           for t in np.linspace(0, np.pi / 2, 9)[1:]]
    return _outline([(0, 0), (80, 0), (80, 5), (c, 5), *arc, (5, 60), (0, 60)], 0.0, 60.0)


# ------------------------------------------------------------------ brief 40: sheet bend R1 < t2
def test_brief40_bend_radius_below_thickness_warns_and_never_passes():
    code, body = _dfm({**_box_mesh(60, 40, 2), "process": "sheet", "material": "steel",
                       "sheet_thickness_mm": 2, "bend_radius_mm": 1, "flange_mm": 20})
    assert code == 200, body.get("errors")          # bend fields are accepted, not "unknown field"
    row = _row(body, "sheet_bend")
    assert row["status"] == "warn" and row["value"] == 1.0 and row["limit"] == 2.0
    assert "R1 < t2" in row["message"] and row["source_status"]
    assert body["verdict"] != "PASS" and body["verdict"] == "OK_WITH_WARNINGS"


def test_brief40_without_a_declared_bend_radius_is_not_checked_and_blocks_pass():
    code, body = _dfm({**_box_mesh(60, 40, 2), "process": "sheet", "material": "steel"})
    assert code == 200
    row = _row(body, "sheet_bend")
    assert row["status"] == "not_checked" and row["applicable"] is True and row["limit"] == 2.0
    assert "assumed" in row["message"]              # thickness fell back to the measured wall, labelled
    assert body["verdict"] != "PASS"
    assert "belum dicek" in body["outputs"]["summary"]
    assert "every check that could be made passed" not in body["outputs"]["summary"]


def test_a_clean_sheet_part_can_still_pass():
    code, body = _dfm({**_box_mesh(60, 40, 2), "process": "sheet", "material": "steel",
                       "sheet_thickness_mm": 2, "bend_radius_mm": 3, "holes": []})
    assert code == 200 and body["verdict"] == "PASS", body["outputs"]["summary"]
    assert _row(body, "sheet_bend")["status"] == "pass"
    assert "0 belum dicek" in body["outputs"]["summary"]


# ------------------------------------------------------------------ brief 41: hole 4 mm from the bend
def test_brief41_hole_inside_the_bend_zone_warns_with_numbers():
    code, body = _dfm({**_box_mesh(60, 40, 3), "process": "sheet", "material": "steel",
                       "sheet_thickness_mm": 3,
                       "holes": [{"d": 6.0, "center_to_bend_mm": 4.0}]})
    assert code == 200, body.get("errors")
    row = _row(body, "sheet_hole_bend")
    # centre 4 mm, Ø6 -> edge 1 mm; zone r + t = 6 mm with r assumed = t (none declared, labelled)
    assert row["status"] == "warn" and row["value"] == 1.0 and row["limit"] == 6.0
    assert "assumed bend radius" in row["message"]
    assert body["verdict"] != "PASS"


def test_hole_edge_distance_to_the_bend_is_judged_as_declared():
    code, body = _dfm({**_box_mesh(60, 40, 3), "process": "sheet", "material": "steel",
                       "sheet": {"thickness_mm": 3, "bend_radius_mm": 3},
                       "holes": [{"d": 6.0, "to_bend_mm": 4.0}]})
    assert code == 200
    row = _row(body, "sheet_hole_bend")
    assert row["status"] == "warn" and row["value"] == 4.0 and row["limit"] == 6.0
    assert body["verdict"] != "PASS"


# ------------------------------------------------------------------ brief 43: closed cavity
def test_brief43_lpbf_closed_cavity_fails_for_powder_escape():
    code, body = _dfm({**_closed_cavity(), "process": "lpbf", "material": "aluminium"})
    assert code == 200
    row = _row(body, "cavity")
    assert row["status"] == "fail" and row["value"] == 1 and row["limit"] == 0
    assert "powder escape" in row["message"] and "0.5 mm" in row["message"]
    assert body["verdict"] == "FAIL"


def test_cast_closed_cavity_fails_and_an_open_part_passes_the_cavity_row():
    code, body = _dfm({**_closed_cavity(), "process": "cast", "material": "aluminium"})
    assert code == 200 and _row(body, "cavity")["status"] == "fail"
    assert body["verdict"] == "FAIL"
    code, body = _dfm({**_box_mesh(40, 40, 40), "process": "lpbf", "material": "aluminium"})
    assert code == 200
    row = _row(body, "cavity")
    assert row["status"] == "pass" and row["value"] == 0 and "no closed internal shell" in row["message"]


# ------------------------------------------------------------------ brief 99: pocket R1/R3/R5, tool Ø6
def test_brief99_r1_against_a_6mm_tool_warns_r3_and_r5_pass_the_corner_row():
    rows = {}
    for radius in (1, 3, 5):
        code, body = _dfm({**_pocket(radius), "process": "cnc", "material": "aluminium",
                           "tool_radius_mm": 3.0})
        assert code == 200, body.get("errors")
        rows[radius] = _row(body, "inside_corner_radius")
        assert body["verdict"] != "PASS" or radius >= 3
    assert rows[1]["status"] == "warn" and rows[1]["value"] == 1.0 and rows[1]["limit"] == 3.0
    assert "estimate" in rows[1]["message"]
    assert rows[3]["status"] == "pass" and rows[3]["value"] == 3.0
    assert rows[5]["status"] == "pass" and rows[5]["value"] == 5.0


def test_inside_corner_without_a_declared_tool_is_not_checked_never_absent():
    code, body = _dfm({**_pocket(1), "process": "cnc", "material": "aluminium"})
    assert code == 200
    row = _row(body, "inside_corner_radius")
    assert row["status"] == "not_checked" and row["applicable"] is True and row["message"]
    assert body["verdict"] != "PASS"
    assert "belum dicek" in body["outputs"]["summary"]


# ------------------------------------------------------------------ brief 46: winding and undercut
def test_brief46_inconsistent_winding_is_an_error_not_a_pass():
    mesh = dict(_c_bracket())
    idx = list(mesh["indices"])
    idx[0], idx[1] = idx[1], idx[0]                   # one face turned inside out
    code, body = _dfm({**mesh, "indices": idx, "process": "cnc", "material": "aluminium",
                       "tool_axis": [0, 0, 1]})
    assert body["verdict"] == "ERROR" and body["ok"] is False
    assert any("orientasi muka tidak konsisten" in e for e in body["errors"]), body["errors"]


def test_brief46_correct_winding_still_fails_the_undercut():
    code, body = _dfm({**_c_bracket(), "process": "cnc", "material": "aluminium",
                       "tool_axis": [0, 0, 1]})
    assert code == 200 and body["verdict"] == "FAIL"
    assert _row(body, "undercuts")["status"] == "fail"


# ------------------------------------------------------------------ briefs 37/42/44: unchanged verdicts
def test_briefs_37_42_44_keep_their_pre_e2_verdicts():
    # 37: CNC L-bracket, declared Ø9 holes — was OK_WITH_WARNINGS (sharp corner + tool reach)
    code, body = _dfm({**_l_bracket(), "process": "cnc", "material": "steel",
                       "holes": [{"d": 9.0}, {"d": 9.0}]})
    assert code == 200 and body["verdict"] == "OK_WITH_WARNINGS"
    # 42: FDM PLA wall 0.8, overhang threshold 60 deg — was OK_WITH_WARNINGS (wall + overhang)
    code, body = _dfm({**_box_mesh(40, 40, 0.8), "process": "fdm", "material": "pla",
                       "overhang_deg": 60})
    assert code == 200 and body["verdict"] == "OK_WITH_WARNINGS"
    # 44: CNC plate, pocket 4.9 deep in 5 mm plate — was OK_WITH_WARNINGS (floor wall + sharp corner)
    poly = [(0, 0), (100, 0), (100, 5), (80, 5), (80, 0.1), (20, 0.1), (20, 5), (0, 5)]
    code, body = _dfm({**_outline(poly, 0, 60), "process": "cnc", "material": "aluminium"})
    assert code == 200 and body["verdict"] == "OK_WITH_WARNINGS"
    assert _row(body, "tool_reach")["status"] == "pass"


# ------------------------------------------------------------------ the registered set is never absent
def test_every_registered_rule_emits_a_row_for_each_process():
    registered = {"sheet_bend", "sheet_hole_bend", "cavity", "inside_corner_radius",
                  "weld_min_fillet", "min_wall", "drill_size"}
    for process, material in (("cnc", "aluminium"), ("sheet", "steel"), ("lpbf", "aluminium"),
                              ("cast", "aluminium"), ("fdm", "pla"), ("weld", "steel"),
                              ("sls", "nylon")):
        code, body = _dfm({**_box_mesh(40, 30, 6), "process": process, "material": material})
        assert code == 200, (process, body.get("errors"))
        ids = {f["id"] for f in body["outputs"]["findings"]}
        assert registered <= ids, (process, registered - ids)
        for f in body["outputs"]["findings"]:
            if f["status"] == "not_checked":
                assert f["message"], (process, f["id"])     # a reason, never a bare absence
        summary = body["outputs"]["summary"]
        assert "cek lulus" in summary and "belum dicek" in summary
        assert "every check that could be made passed" not in summary


def test_weld_fillet_row_runs_against_aws_table_7_7():
    code, body = _dfm({**_box_mesh(60, 40, 6), "process": "weld", "material": "steel"})
    assert code == 200
    row = _row(body, "weld_min_fillet")
    assert row["status"] == "not_checked" and row["limit"] == 3.0 and body["verdict"] != "PASS"
    code, body = _dfm({**_box_mesh(60, 40, 6), "process": "weld", "material": "steel",
                       "fillet_leg_mm": 2})
    assert _row(body, "weld_min_fillet")["status"] == "fail" and body["verdict"] == "FAIL"
