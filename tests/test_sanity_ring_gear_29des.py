"""29 Dec 2026 (retest finding: Ring Gear "gear_tip conflict 116/124"): an internal gear's tips point inward,
so its tip diameter is m*(z-2); the judge used the external rule m*(z+2) for every gear."""
from __future__ import annotations

import sanity_bridge


def tip_row(steps, measured):
    rows = sanity_bridge.rows("post", recipe={"steps": steps}, measured=measured)
    return [r for r in rows if r["id"] == "sanity:gear_tip"]


def test_internal_gear_tip_is_judged_with_m_times_z_minus_2():
    rows = tip_row([{"id": 1, "type": "gear", "p": {"kind": "internal", "m": 2, "z": 60}}], {"gear": {"tip_diameter": 116}})
    assert rows and rows[0]["state"] == "pass" and rows[0]["limit"] == 116
    assert "m*(z-2)" in rows[0]["comparison"]


def test_internal_gear_with_the_external_tip_is_still_a_conflict():
    rows = tip_row([{"id": 1, "type": "gear", "p": {"kind": "internal", "m": 2, "z": 60}}], {"gear": {"tip_diameter": 124}})
    assert rows and rows[0]["state"] == "conflict"


def test_external_gear_rule_is_unchanged():
    rows = tip_row([{"id": 1, "type": "gear", "p": {"m": 2, "z": 20}}], {"gear": {"tip_diameter": 44}})
    assert rows and rows[0]["state"] == "pass" and rows[0]["limit"] == 44
