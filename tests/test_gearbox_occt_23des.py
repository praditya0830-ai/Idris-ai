"""G1-G4 (23 Dec 2026): gearbox parts as OCCT feature solids, interference, DFM on the solid, exact STEP.

Needs cadquery-ocp: the CI job 'OCCT' runs this with IDRIS_REQUIRE_OCP=1 (a missing kernel fails)."""
import math
import os
import tempfile

import pytest

from geometry import kernel

NEED = os.environ.get("IDRIS_REQUIRE_OCP") == "1"
pytestmark = pytest.mark.skipif(not kernel.available() and not NEED, reason="cadquery-ocp is not installed here")


def G():
    from geometry import gearbox_occt
    return gearbox_occt


def _radii(shape):
    from OCP.BRep import BRep_Tool
    rs = []
    for v in kernel.shapes_of(shape, "vertex"):
        p = BRep_Tool.Pnt_s(kernel._typed("Vertex", v))
        rs.append(math.hypot(p.X(), p.Y()))
    return min(rs), max(rs)


def test_g1_stepped_shaft_volume_is_the_cylinder_formula():
    g = G()
    shape, expect = g.stepped_shaft([(0, 20, 25), (20, 80, 30), (80, 100, 25)])
    assert g.volume(shape) == pytest.approx(expect, rel=1e-3) and g.valid(shape)


@pytest.mark.parametrize("z", [19, 54])
def test_g1_gear_tip_and_root_diameters(z):
    g = G()
    shape, info = g.involute_gear(2.5, z, 20)
    rmin, rmax = _radii(shape)
    assert 2 * rmax == pytest.approx(2.5 * (z + 2), abs=1e-6)          # d_a = m (z + 2)
    assert 2 * rmin == pytest.approx(2.5 * (z - 2.5), abs=1e-6)        # d_f = m (z - 2.5)
    v = g.volume(shape)
    assert math.pi * rmin ** 2 * 20 < v < math.pi * rmax ** 2 * 20 and g.valid(shape)


def test_g1_pair_19_54_at_91_25_does_not_collide_over_a_tooth_pitch():
    g = G()
    r = g.gear_pair_sweep(2.5, 19, 54, 20, steps=6, backlash_mm=0.1)
    assert r["center_distance_mm"] == pytest.approx(91.25) and r["worst_common_mm3"] < 1e-3


def test_g1_tapped_hole_follows_the_flange_face():
    g = G()
    for t in (16.0, 20.0):
        shape, feats = g.housing_block(60, 40, 4, t, holes=[{"size": "M6", "depth": 13, "at_xy": [10, 10]}])
        f = feats[0]
        assert f["face_z"] == t and f["bottom_z"] == pytest.approx(t - 13) and f["drill_mm"] == 5.0
        assert g.volume(shape) == pytest.approx(60 * 40 * t - math.pi * 2.5 ** 2 * 13, rel=1e-9)


def test_g1_wrong_case_hole_too_close_to_the_edge_is_refused():
    g = G()
    with pytest.raises(g.Refused, match="breaks out"):
        g.hole_in_wall(4.0, 60.0, 10.0, at=5.5)
    ok = g.hole_in_wall(4.0, 60.0, 10.0, at=20.0)
    assert g.valid(ok)


def test_g2_spacer_too_long_is_reported_by_name_and_a_thread_is_a_fit():
    g = G()
    ring = lambda z0, z1, ri, ro: kernel.boolean("cut", g._cylinder(0, 0, z0, ro, z1 - z0), g._cylinder(0, 0, z0 - 1, ri, z1 - z0 + 2))
    parts = {"bearing": ring(0, 10, 15, 31), "spacer": ring(10, 22, 15, 20), "gear hub": ring(20, 30, 15, 25)}
    found, fits = g.interferences(parts)
    assert [(x["a"], x["b"]) for x in found] == [("spacer", "gear hub")] and found[0]["volume_mm3"] > 1
    parts["spacer"] = ring(10, 20, 15, 20)
    assert g.interferences(parts)[0] == []
    screw = g._cylinder(0, 0, 0, 3, 12)
    block = g._box(-10, -10, 0, 20, 20, 15)
    found, fits = g.interferences({"screw": screw, "block": block}, fits=[("screw", "block")])
    assert found == [] and fits and fits[0]["a"] == "screw"


def test_g3_hole_breaking_out_and_cutter_that_does_not_reach():
    g = G()
    wall = g._box(0, 0, 0, 60, 4, 40)
    tool_in = g._cylinder(30, 2, 0, 1.5, 40)          # Ø3 drilled along z inside the 4 mm wall
    tool_out = g._cylinder(30, 2, 0, 3.0, 40)         # Ø6 in a 4 mm wall: breaks out
    assert g.hole_breaks_out(wall, tool_in)[0] is False and g.hole_breaks_out(wall, tool_out)[0] is True
    a, b = g._box(0, 0, 0, 10, 10, 20), g._box(13, 0, 0, 10, 10, 20)
    ok, gap, at = g.cutter_reach(a, b, 6.0)
    assert ok is False and gap == pytest.approx(3.0) and at[0] == pytest.approx(11.5)


def test_g4_exact_step_round_trip_and_refusal(monkeypatch):
    g = G()
    shape, _ = g.involute_gear(2.5, 19, 20, bore_mm=20)
    path = os.path.join(tempfile.mkdtemp(), "g.step")
    r = g.export_step_checked(shape, path)
    assert r["exact"] and r["cylindrical_faces"] >= 1 and os.path.exists(path)
    other, _ = g.stepped_shaft([(0, 10, 10)])
    monkeypatch.setattr(kernel, "read_step", lambda p: other)
    with pytest.raises(g.Refused, match="export refused"):
        g.export_step_checked(shape, os.path.join(tempfile.mkdtemp(), "h.step"))


def _variant(ratio):
    from physics import variants as V
    req = V.Requirements(power_kw=5, input_rpm=3000, gear_ratio=ratio, env_w=400, env_h=300, env_d=300)
    return V.generate_variants(req, n=1, compare_basis=False)["variants"][0]


@pytest.mark.parametrize("ratio", [4, 12])
def test_g1_g5_variant_gearbox_built_from_features_and_checked(ratio):
    g = G()
    v = _variant(ratio)
    gb = g.build_gearbox(v)
    assert all(g.valid(s) for s in gb["parts"].values())
    assert gb["features"] and all(f["feature"] == "tapped_hole" for f in gb["features"])
    r = g.check_gearbox(gb, sweep_steps=3)
    print("interferences", r["interferences"])
    assert r["interferences"] == [], r["interferences"]
    assert r["gear_sweep"][0]["worst_common_mm3"] < 1e-3
    assert r["ratio"]["from_teeth"] == pytest.approx((v["design"]["gear_teeth"] / v["design"]["pinion_teeth"]) ** v["design"]["stages"])
    assert all(h["ok"] for h in r["holes"]), [h for h in r["holes"] if not h["ok"]]
    assert r["sections"] and all(s["match"] for s in r["sections"]), r["sections"]
    path = os.path.join(tempfile.mkdtemp(), "gb.step")
    st = g.gearbox_step(gb, path)
    assert st["exact"] and st["cylindrical_faces"] > 10


def test_g2_wrong_case_spacer_into_a_bearing_names_both_parts():
    g = G()
    v = _variant(4)
    gb = g.build_gearbox(v)
    brg = next(k for k in gb["parts"] if k.startswith("Bearing"))
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    bb = Bnd_Box(); BRepBndLib.Add_s(gb["parts"][brg], bb)
    lo, hi = bb.CornerMin(), bb.CornerMax()
    x, y = (lo.X() + hi.X()) / 2, (lo.Y() + hi.Y()) / 2
    d_out = hi.X() - lo.X()
    gb["parts"]["Spacer"] = kernel.boolean("cut", g._cylinder(x, y, hi.Z() - 2.0, d_out / 2 - 1, 6.0),
                                           g._cylinder(x, y, hi.Z() - 3.0, d_out / 4, 8.0))
    found, _ = g.interferences(gb["parts"], fits=gb["fits"])
    assert any({f["a"], f["b"]} == {"Spacer", brg} for f in found), found


def test_route_gearbox_occt_returns_exact_step_and_checks():
    import engine_routes
    v = _variant(4)
    code, body = engine_routes.handle_post("/exchange/gearbox-occt", {"variant": v, "sweep_steps": 2})
    assert code == 200 and body["success"] and body["ok"], {k: body.get(k) for k in ("error", "checks")}
    assert body["step"]["exact"] and body["step_base64"] and "Housing" in body["parts"]


def test_g3_dfm_rules_run_on_the_solid_housing():
    g = G()
    gb = g.build_gearbox(_variant(4))
    d = g.dfm_on_solids(gb)
    assert "Housing" in d and d["Housing"]["findings"], d.get("Housing")
    ids = {f["id"] for f in d["Housing"]["findings"]}
    assert "min_wall" in ids and "inside_corner_radius" in ids, ids
    wall = next(f for f in d["Housing"]["findings"] if f["id"] == "min_wall")
    assert wall["value"] is None or wall["value"] > 0
    assert "hobbed" in d["_note"]


@pytest.mark.parametrize("ratio", [4, 12])
def test_g5_housing_drawing_from_the_solid(ratio):
    g = G()
    v = _variant(ratio)
    gb = g.build_gearbox(v)
    dw = g.housing_drawing(gb, "Al7075-T6")
    assert dw["views"]["front_polylines"] > 10 and dw["views"]["section_polylines"] > 4
    assert dw["seats"] and all(s["match"] for s in dw["seats"]), dw["seats"]
    for s in dw["seats"]:
        assert s["callout"] in dw["svg"] and s["callout"].endswith("N7")
    assert dw["svg"].startswith("<svg") and "not from a mesh slice" in dw["svg"]


def test_g4_ap242_with_semantic_gdt_on_the_housing():
    g = G()
    from physics import gdt
    v = _variant(12)
    gb = g.build_gearbox(v)
    tol = gdt.gearbox_tolerances({"shafts": []}, None)
    path = os.path.join(tempfile.mkdtemp(), "housing_ap242.step")
    r = g.housing_ap242(gb, path, tol)
    assert r["read_back"]["datum"] and r["read_back"]["flatness"], r
    assert r["gdt"][0]["datum"] == "A" and r["gdt"][0]["flatness_mm"] == 0.05


@pytest.mark.parametrize("ratio", [4, 12])
def test_g5_cover_and_shaft_drawings_from_the_solid(ratio):
    g = G()
    gb = g.build_gearbox(_variant(ratio))
    sheets = g.drawings(gb, "Al7075-T6")
    names = [s["sheet"] for s in sheets]
    assert names[0] == "housing" and any(n.startswith("cover_") for n in names)
    shafts = [s for s in sheets if s["sheet"].startswith("shaft_")]
    assert len(shafts) == len(gb["plan"]["shafts"])
    for s in shafts:
        assert s["ok"], [x for x in s["steps"] if not x["match"]]          # every step diameter read back from the solid
        assert len(s["seats"]) >= 2 and all(x["fit"] in ("k5", "m5") and x["total_runout_mm"] for x in s["seats"])
        assert "<svg" in s["svg"] and "not from a mesh" in s["svg"]
    covers = [s for s in sheets if s["sheet"].startswith("cover_")]
    assert all(c["bores"] and all(b["fit"] == "N7" for b in c["bores"]) for c in covers if "(back)" in c["title"])


def test_g4_shaft_ap242_carries_datums_and_total_runout():
    g = G()
    gb = g.build_gearbox(_variant(4))
    path = os.path.join(tempfile.mkdtemp(), "shaft_ap242.step")
    r = g.shaft_ap242(gb, 0, path)
    assert r["read_back"] == {"datum": True, "total_runout": True}
    assert [x["datum"] for x in r["gdt"]] == ["A-B", "A-B"] and all(x["total_runout_mm"] > 0 for x in r["gdt"])
    assert r["datums_linked_to_runout"]


def test_route_gearbox_occt_gives_every_sheet_and_the_ap242_files():
    import engine_routes
    code, body = engine_routes.handle_post("/exchange/gearbox-occt", {"variant": _variant(12), "sweep_steps": 2})
    assert code == 200 and body["success"]
    assert len(body["drawings"]) >= 3
    ap = {a["part"]: a for a in body["ap242"]}
    assert ap["housing"]["ok"] and ap["shaft_1"]["ok"], body["ap242"]


def test_solid_meshes_are_closed_enough_for_stl():
    g = G()
    gb = g.build_gearbox(_variant(4))
    ms = g.solid_meshes(gb)
    assert {m["name"] for m in ms} == set(gb["parts"])
    assert all(len(m["indices"]) % 3 == 0 and len(m["indices"]) > 0 for m in ms)
    assert {"housing", "gear", "bearing"} <= {m["kind"] for m in ms}


@pytest.mark.parametrize("ratio", [4, 12])
def test_solid_has_seals_orings_plugs_and_they_collide_with_nothing(ratio):
    g = G()
    v = _variant(ratio)
    gb = g.build_gearbox(v)
    names = set(gb["parts"])
    assert any(n.startswith("Seal ") for n in names) and any(n.startswith("O-ring") for n in names)
    assert "Plug M16x1.5 (breather)" in names
    found, _ = g.interferences(gb["parts"], fits=gb["fits"])
    assert not found, found
    # the plugs sit where the mesh assembly puts them (one shared placement)
    import assembly3d
    mesh = assembly3d.build_assembly(v["design"], v["kinematics"], v["shaft"], v["housing_params"])
    mesh_ports = mesh["assembly_checks"]["ports_mm"]
    assert gb["ports"]
    for p in gb["ports"]:
        assert [round(c, 6) for c in mesh_ports[p["port"]]] == [round(c, 6) for c in p["at"]]


def test_two_stage_web_has_its_hub():
    g = G()
    gb = g.build_gearbox(_variant(12))
    web = gb["plan"]["web"]
    hub_d = web.get("hub_d")
    assert any("bearing hub" in n for n in gb["notes"])
    zp0, zp1 = web.get("plate", (web["z0"], web["z1"]))
    if hub_d and zp0 > web["z0"] + 1e-6:
        z = (web["z0"] + zp0) / 2                       # below the plate only the hub is there
        x = gb["plan"]["shafts"][0]["x"]
        ds = g.section_diameters(gb["parts"]["Housing"], z, x, gb["plan"]["yc"])
        assert any(abs(d - hub_d) < 1e-3 for d in ds), ds


def test_thrust_variants_build_without_collisions():
    # live test 23 Dec: a thrust-upsized bearing hit the input bearing, then the breather hit a back screw
    from physics import variants as V
    g = G()
    req = V.Requirements(power_kw=5, input_rpm=3000, gear_ratio=4, env_w=400, env_h=300, env_d=300)
    for v in V.generate_variants(req, n=5, compare_basis=False, goals={"output_thrust_n": 5000})["variants"][:3]:
        gb = g.build_gearbox(v)
        ck = g.check_gearbox(gb, sweep_steps=2)
        assert not ck["interferences"], (v["name"], ck["interferences"])
        assert all(h["ok"] for h in ck["holes"]), (v["name"], [h for h in ck["holes"] if not h["ok"]])
