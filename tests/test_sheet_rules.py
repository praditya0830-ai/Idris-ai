"""P1s (13 Dec 2026): the sheet-metal rules the sheet path can check, each with its source.

Two rules, both workshop practice rather than a clause in a standard, so both warn and neither stops a design:

  * inside bend radius >= sheet thickness;
  * hole edge >= r + t from the bend line.
"""
import sheet_features as sf
from physics import dfm_rules


def _row(rows, cid):
    return [c for c in rows if c["id"] == cid][0]


def test_the_bend_radius_must_be_at_least_the_thickness():
    ok = _row(dfm_rules.sheet_checks(thickness_mm=2.0, bend_radius_mm=2.0), "bend_radius")
    assert ok["status"] == "pass" and ok["value"] == 2.0 and ok["limit"] == 2.0
    thin = _row(dfm_rules.sheet_checks(thickness_mm=2.0, bend_radius_mm=0.8), "bend_radius")
    assert thin["status"] == "warn" and thin["value"] == 0.8 and thin["limit"] == 2.0
    assert thin["source_status"] == dfm_rules.UNVERIFIED and "crack" in thin["message"]


def test_a_missing_thickness_or_radius_is_not_checked():
    none = _row(dfm_rules.sheet_checks(), "bend_radius")
    assert none["status"] == "not_checked" and "thickness" in none["message"]
    no_r = _row(dfm_rules.sheet_checks(thickness_mm=3.0), "bend_radius")
    assert no_r["status"] == "not_checked" and no_r["limit"] == 3.0 and "no bend radius" in no_r["message"]


def test_the_hole_keeps_r_plus_t_from_the_bend_line():
    ok = _row(dfm_rules.sheet_checks(thickness_mm=2, bend_radius_mm=2, holes=[{"to_bend_mm": 6}]), "hole_to_bend")
    assert ok["status"] == "pass" and ok["limit"] == 4.0 and ok["value"] == 6.0
    bad = _row(dfm_rules.sheet_checks(thickness_mm=2, bend_radius_mm=2, holes=[{"to_bend_mm": 3}]), "hole_to_bend")
    assert bad["status"] == "warn" and "pulls oval" in bad["message"]
    assert dfm_rules.sheet_hole_bend_min_mm(2, 5) == 7.0
    assert dfm_rules.sheet_hole_bend_min_mm(2, None) is None


def test_a_hole_distance_that_was_not_given_is_not_checked():
    r = _row(dfm_rules.sheet_checks(thickness_mm=2, holes=[{"d": 6}]), "hole_to_bend")
    assert r["status"] == "not_checked" and "not guessed" in r["message"]
    t = _row(dfm_rules.sheet_checks(thickness_mm=2, holes=[{"to_bend_mm": 3}]), "hole_to_bend")
    assert t["status"] == "not_checked" and t["value"] == 3.0      # no radius, so no minimum


def test_a_sheet_rule_never_fails_a_part():
    out = dfm_rules.check({"process": "sheet", "material": "steel", "params": [],
                           "sheet": {"thickness_mm": 2, "bend_radius_mm": 0.5, "holes": [{"to_bend_mm": 1}]}})
    assert out["ok"] is True and out["failed"] == [] and len(out["warned"]) == 2
    ids = {c["id"] for c in out["checks"]}
    assert {"bend_radius", "hole_to_bend"} <= ids


def test_the_reader_passes_its_thickness_and_radius_to_the_rules():
    got = sf.parse("sheet metal tray 200x120x2 mm, inside radius R3",
                   {"length_mm": 200, "width_mm": 120, "thickness_mm": 2})
    row = _row(got["checks"], "bend_radius")
    assert row["status"] == "pass" and row["value"] == 3.0 and row["limit"] == 2.0
    assert "R3" in row["message"]


def test_the_1t_shop_radius_the_reader_computes_passes_the_rule_it_came_from():
    got = sf.parse("sheet metal tray 200x120x2 mm", {"length_mm": 200, "width_mm": 120, "thickness_mm": 2})
    row = _row(got["checks"], "bend_radius")
    assert row["status"] == "pass" and row["value"] == 2.0 and row["limit"] == 2.0
