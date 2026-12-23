"""A failure that is only a wrong catalogue part is replaced by a sourced part that passes (Arya, 23 Dec 2026)."""
from physics import assembly_checks as AC
from physics import variants as V


def _v(d=25.0, rpm=12000.0):
    return {"shafts": [{"name": "Input shaft", "journal_diameter_mm": d, "rpm": rpm},
                       {"name": "Output shaft", "journal_diameter_mm": 30.0, "rpm": rpm / 4}], "housing_params": {}}


def test_nbr_seal_past_its_speed_is_replaced_by_ptfe_and_passes():
    fx = AC.auto_fix(_v())
    assert fx["fixes"] == [{**fx["fixes"][0], "shaft": "Input shaft", "from": "HMS5 RG (NBR)", "to": "TR/5/ML/PTV (PTFE)"}]
    assert fx["seals"] == {"Input shaft": "TR/5/ML/PTV (PTFE)"}
    seal_rows = [r for r in fx["checks"]["checks"] if r["name"].startswith("lip seal")]
    assert all(r["status"] == "pass" for r in seal_rows)
    assert "SKF" in fx["fixes"][0]["source"] and "0.5 bar" in fx["fixes"][0]["note"]


def test_no_seal_on_file_reaches_the_speed_stays_a_failure():
    fx = AC.auto_fix(_v(d=40.0, rpm=12000.0))           # 25.1 m/s: above 18 m/s
    assert fx["fixes"] == [] and fx["checks"]["verdict"] == "fail"


def test_a_seal_that_passes_is_not_touched():
    fx = AC.auto_fix(_v(d=15.0))
    assert fx["fixes"] == [] and fx["seals"] == {}


def test_ptfe_seal_temperature_is_not_checked_not_passed():
    rows = AC.heat_balance({"oil_temp_natural_c": 80.0, "limit_c": 90.0}, "TR/5/ML/PTV (PTFE)")
    assert rows[-1]["status"] == "not_checked" and "not on file" in rows[-1]["message"]


def test_thrust_is_designed_in_so_the_bearing_check_passes():
    req = V.Requirements(power_kw=5, input_rpm=3000, gear_ratio=4, env_w=400, env_h=300, env_d=300)
    out = V.generate_variants(req, n=1, compare_basis=False, goals={"output_thrust_n": 5000})
    v = out["variants"][0]
    assert v["housing_params"]["output_thrust_n"] == 5000.0
    r6 = [c for c in v["assembly_checks"]["checks"] if c["name"].startswith("bearing")]
    assert len(r6) == 1 and r6[0]["status"] == "pass" and r6[0]["value"] >= 5000
    loc = [b for b in v["shafts"][-1]["bearings"] if b["position"] == "A"][0]
    assert loc["designation"].startswith("63")              # a heavier series than without thrust


def test_bom_names_the_seal_the_checks_used():
    import assembly3d
    req = V.Requirements(power_kw=5, input_rpm=3000, gear_ratio=4, env_w=400, env_h=300, env_d=300)
    v = V.generate_variants(req, n=1, compare_basis=False)["variants"][0]
    hp = dict(v["housing_params"], seals={v["shafts"][0]["name"]: "TR/5/ML/PTV (PTFE)"})
    res = assembly3d.build_assembly(v["design"], v["kinematics"], v["shaft"], hp)
    seal = next(p for p in res["parts"] if p["name"] == "Shaft seals")
    assert "TR/5/ML/PTV (PTFE)" in seal["spec"] and "HMS5 RG (NBR)" in seal["spec"] and "FKM)," not in seal["spec"]


def test_a_bearing_upsized_for_thrust_still_fits_beside_the_other_shaft():
    # live test 23 Dec: 6309 (OD 100) on a 63.75 mm centre distance collided with the input bearing
    req = V.Requirements(power_kw=5, input_rpm=3000, gear_ratio=4, env_w=400, env_h=300, env_d=300)
    out = V.generate_variants(req, n=5, compare_basis=False, goals={"output_thrust_n": 5000})
    assert out["variants"]
    for v in out["variants"]:
        d = v["design"]
        a = d["module_mm"] * (d["pinion_teeth"] + d["gear_teeth"]) / 2
        d_in = max(b["outer_mm"] for b in v["shafts"][0]["bearings"])
        d_out = max(b["outer_mm"] for b in v["shafts"][-1]["bearings"])
        assert a - d_in / 2 - d_out / 2 - max(4.0, 0.12 * d_out) >= 0, (v["name"], a, d_in, d_out)


def test_select_bearing_respects_the_outer_diameter_limit():
    from physics.bearings import select_bearing
    free = select_bearing(25, 500, 0, 3000, 5000)
    assert free is not None
    lim = select_bearing(25, 500, 0, 3000, 5000, max_D=free["D_mm"] - 1)
    assert lim is None or lim["D_mm"] <= free["D_mm"] - 1
    assert select_bearing(25, 500, 0, 3000, 5000, max_D=10) is None


def test_breather_is_clear_of_every_top_screw():
    import assembly3d
    from physics.bolted_joint import METRIC
    req = V.Requirements(power_kw=5, input_rpm=3000, gear_ratio=4, env_w=400, env_h=300, env_d=300)
    for v in V.generate_variants(req, n=5, compare_basis=False, goals={"output_thrust_n": 5000})["variants"]:
        res = assembly3d.build_assembly(v["design"], v["kinematics"], v["shaft"], v["housing_params"])
        x_b = res["assembly_checks"]["ports_mm"]["breather"][0]
        H = res["layout"]["H_mm"] if "H_mm" in res["layout"] else None
        from physics.variant_shafts import shaft_plan
        plan = shaft_plan(v)
        for j in (plan.get("joints") or {}).values():
            if not j or not j.get("size"):
                continue
            rs = METRIC[j["size"]][2] / 2
            for px, py in j["positions"]:
                if py > plan["L"]["H"] / 2:
                    assert abs(px - x_b) >= 8.0 + rs + 2.0 - 1e-9, (v["name"], px, x_b)
