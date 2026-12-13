"""P1 (13 Dec 2026): the fillet weld leg is checked against AWS D1.1 Table 7.7, and the HAZ says what it cannot judge.

Run: python -m pytest -q tests/test_weld_check.py
"""
import joining
from physics import dfm_rules, weld_check


BLADE = {"name": "blade", "material": "S355", "process": "laser_cut",
         "shape": {"type": "box", "size": [2400, 100, 6], "at": [0, 0, 0]}}
PLATE = {"name": "mount plate", "material": "S355", "process": "laser_cut",
         "shape": {"type": "box", "size": [120, 100, 6], "at": [-600, 0, 6]}}


def test_the_table_step_for_a_6_mm_base_metal_is_3_mm():
    lim = weld_check.leg_limit_mm(6.0, 6.0)
    assert lim["limit_mm"] == 3.0
    assert lim["table_mm"] == 3.0 and lim["status"] == "checked"
    assert "Table 7.7" in lim["message"] and lim["source_status"] == dfm_rules.VERIFIED


def test_a_10_mm_base_metal_needs_a_5_mm_leg():
    assert weld_check.leg_limit_mm(10.0, 10.0)["limit_mm"] == 5.0
    assert weld_check.leg_limit_mm(8.0, 8.0)["limit_mm"] == 5.0


def test_the_leg_need_not_exceed_the_thinner_part():
    """Table 7.7 gives 5 mm for 12 mm plate, but a 2 mm plate cannot take a 5 mm leg."""
    lim = weld_check.leg_limit_mm(12.0, 2.0)
    assert lim["table_mm"] == 5.0 and lim["limit_mm"] == 2.0
    assert "need not exceed the thinner part" in lim["message"]
    assert "12" in lim["message"] and "2" in lim["message"]


def test_an_unknown_thickness_is_not_checked_not_a_pass():
    lim = weld_check.leg_limit_mm(None, 6.0)
    assert lim["limit_mm"] is None and lim["status"] == "not_checked"
    row = weld_check.leg_check(None, 6.0, 3.0, ["a", "b"])
    assert row["status"] == "not_checked" and "limit" not in row


def test_a_2_mm_leg_on_6_mm_plate_fails_and_a_3_mm_leg_passes():
    low = weld_check.leg_check(6.0, 6.0, 2.0, ["blade", "mount plate"])
    assert low["status"] == "fail" and low["value"] == 2.0 and low["limit"] == 3.0
    assert "below" in low["message"]
    ok = weld_check.leg_check(6.0, 6.0, 3.0, ["blade", "mount plate"])
    assert ok["status"] == "pass" and ok["between"] == ["blade", "mount plate"]


def test_a_joint_with_no_declared_leg_is_not_checked():
    row = weld_check.leg_check(6.0, 6.0, None, ["a", "b"])
    assert row["status"] == "not_checked" and "no leg" in row["message"]


def test_arc_energy_is_the_definition_with_no_invented_efficiency():
    q = weld_check.arc_energy_kj_mm(24.0, 200.0, 300.0)
    assert q["value"] == 0.96                       # 60 * 24 * 200 / (1000 * 300)
    assert "No arc-efficiency factor" in q["source"]
    assert weld_check.arc_energy_kj_mm(24.0, 200.0, None)["value"] is None


def test_the_haz_without_a_wps_is_not_checked_and_names_what_is_missing():
    hz = weld_check.haz_check(material="S355", process="gmaw", between=["a", "b"])
    assert hz["status"] == "not_checked"
    assert "filler metal" in hz["message"] and "heat input" in hz["message"]
    assert "haz_width_mm" not in hz        # no width is claimed without a macro section


def test_the_haz_is_judged_against_a_wps_heat_input_limit():
    arc = {"volts": 24.0, "amps": 200.0, "travel_mm_min": 300.0}
    ok = weld_check.haz_check(material="S355", process="gmaw", filler="ER70S-6", arc=arc,
                              wps_max_kj_mm=1.0, between=["a", "b"])
    assert ok["status"] == "pass" and ok["value"] == 0.96 and ok["limit"] == 1.0
    assert ok["source"] == "the engineer's WPS heat-input limit"
    assert ok["haz_width_mm"] is None and "macro section" in ok["note"]
    high = weld_check.haz_check(material="S355", process="gmaw", filler="ER70S-6", arc=arc,
                                wps_max_kj_mm=0.5, between=["a", "b"])
    assert high["status"] == "fail" and "above the WPS limit" in high["message"]


def test_the_plan_checks_the_leg_and_carries_the_haz_row():
    r = joining.plan([BLADE, PLATE])
    w = [x for x in r["welds"] if x["kind"] == "fillet_weld"][0]
    assert w["size_status"] == "pass" and w["size_limit_mm"] == 3.0
    assert w["haz_status"] == "not_checked" and "filler metal" in w["haz"]["message"]
    rows = [c for c in r["checks"] if c.get("id") == "weld_leg"]
    assert rows and all(c["status"] == "pass" for c in rows)
    assert r["ok"] is True, r["failed"]


def test_a_declared_leg_below_the_table_stops_the_stage():
    plate8 = {**PLATE, "name": "mount plate 8", "shape": {**PLATE["shape"], "size": [120, 100, 8], "at": [-600, 0, 8]}}
    thick = {**BLADE, "shape": {**BLADE["shape"], "size": [2400, 100, 8]}}
    r = joining.plan([thick, plate8], interfaces=[{"between": ["blade", "mount plate 8"], "kind": "weld",
                                                   "params": {"leg_mm": 2.0}}])
    assert r["ok"] is False
    bad = [c for c in r["failed"] if c.get("id") == "weld_leg"]
    assert bad and bad[0]["value"] == 2.0 and bad[0]["limit"] == 5.0
    w = [x for x in r["welds"] if "mount plate 8" in x["between"]][0]
    assert w["leg_mm"] == 2.0 and w["size_limit_mm"] == 5.0 and w["size_status"] == "fail"


def test_a_leg_the_plan_declares_within_the_table_passes():
    eight = {**BLADE, "name": "blade 8", "shape": {**BLADE["shape"], "size": [2400, 100, 8]}}
    plate8 = {**PLATE, "name": "plate 8", "shape": {**PLATE["shape"], "size": [120, 100, 8], "at": [-600, 0, 8]}}
    r = joining.plan([eight, plate8], interfaces=[{"between": ["blade 8", "plate 8"], "kind": "weld",
                                                   "params": {"leg_mm": 5.0}}])
    assert r["ok"] is True, r["failed"]
    assert [c for c in r["checks"] if c.get("id") == "weld_leg"][0]["limit"] == 5.0


def test_a_butt_weld_is_not_sized_by_the_fillet_table():
    """Table 7.7 is titled Minimum Fillet Weld Sizes: applying it to a butt weld would judge a different joint."""
    row = weld_check.weld_size_check("butt_weld", 6.0, 6.0, 2.0, ["blade", "mount plate"])
    assert row["status"] == "not_checked" and row["id"] == "weld_size"
    assert "limit" not in row and "CJP" in row["message"] and "PJP" in row["message"]
    assert "fillet" in row["source"].lower() and row["source_status"] == dfm_rules.VERIFIED
    # the fillet path still goes to the table
    fillet = weld_check.weld_size_check("fillet_weld", 6.0, 6.0, 2.0, ["a", "b"])
    assert fillet["id"] == "weld_leg" and fillet["status"] == "fail" and fillet["limit"] == 3.0


def test_a_butt_weld_row_keeps_its_not_checked_status_in_the_outputs():
    joints = [{"between": ["blade", "mount plate"], "kind": "butt_weld", "length_mm": 400.0,
               "size": {"value": 2.0, "unit": "mm", "what": "declared butt joint", "source": "declared"}}]
    w = joining.outputs([BLADE, PLATE], joints)["welds"][0]
    assert w["kind"] == "butt_weld" and w["size_status"] == "not_checked"
    assert w["size_limit_mm"] is None and w["leg_mm"] is None
    assert w["size_check"]["id"] == "weld_size"
