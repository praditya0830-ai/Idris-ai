"""Part 5: one status for the event, the root job and the UI, and `built` only for a measured solid."""
from __future__ import annotations

import variant_status


def solid(measured=True, checks=None):
    row = {"built": True, "ok": True, "preview": {"state": "ok"},
           "kernel": {"state": "ok", "volume_mm3": 1000.0},
           "cad": {"feature_tree": [{"id": 1, "type": "sketch", "p": {}}]},
           "work_loop": {"status": "done", "checks": checks if checks is not None else ({"passed": 2} if measured else {})}}
    if measured:
        row["measure"] = {"measured": {"bbox": [10, 10, 10]}}
    return row


def test_a_recipe_that_says_built_is_not_a_built_part():
    row = {"built": True, "ok": True, "cad": {"feature_tree": []}, "preview": {"state": "ok"}}
    got = variant_status.apply(row)
    assert got["kernel_built"] is False
    assert got["built"] is False


def test_a_solid_without_a_measurement_is_not_built():
    row = solid(measured=False, checks={})
    got = variant_status.apply(row)
    assert got["kernel_built"] is True
    assert got["geometry_measured"] is False
    assert got["built"] is False
    assert "no given size was measured" in got["why"]["built"]


def test_a_measured_solid_is_built():
    got = variant_status.apply(solid())
    assert got["built"] is True
    assert got["geometry_measured"] is True


def test_the_root_counts_only_the_variants_that_were_really_built():
    rows = [solid(), {"built": False, "error": "the kernel refused it"}]
    got = variant_status.root(rows)
    assert got["built"] == 1
    assert got["variants"] == 2
    assert got["state"] == "not_finished"
    assert "1 of 2" in got["reason"]


def test_every_path_keeps_the_event_and_the_root_agreeing():
    paths = {
        "built": [solid(), solid()],
        "failed": [{"built": False, "error": "TypeError: no"}],
        "mismatch": [{**solid(), "recipe_validated": False, "contract": {"mismatches": [{"why": "no L shape"}]}}],
        "not_finished": [{**solid(), "work_loop": {"status": "not_finished", "checks": {"failed": 2}}}],
        "unmeasured": [solid(measured=False, checks={})],
    }
    for name, rows in paths.items():
        root = variant_status.root(rows)
        for row in rows:
            event = variant_status.event_fields(row)
            assert event["built"] == variant_status.apply(row)["built"], name
            assert event["geometry_measured"] == variant_status.apply(row)["geometry_measured"], name
        assert root["built"] == sum(1 for r in rows if variant_status.apply(r)["built"]), name
        if name != "built":
            assert root["state"] != "done", name
            assert root["reason"], name
    assert variant_status.root(paths["built"])["state"] == "done"


def test_ai_unavailable_and_stopped_are_their_own_states():
    rows = [solid()]
    assert variant_status.root(rows, ai_unavailable=True)["state"] == "ai_unavailable"
    assert "not configured" in variant_status.root(rows, ai_unavailable=True)["reason"]
    assert variant_status.root(rows, stopped=True)["state"] == "stopped"
    assert variant_status.root([])["state"] == "not_finished"
