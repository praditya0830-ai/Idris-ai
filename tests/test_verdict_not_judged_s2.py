"""S2-2 of 15 Dec 2026: a solver verdict may not say OK without a criterion.

Rules held here (one place, ace_core.contract):
  * plain OK needs at least one `checks` row with a numeric value, a numeric limit and a pass;
  * no checks, or only rows without a limit / not_checked screening rows -> RAN_NOT_JUDGED with a reason;
  * `fea_solid_block` is voxel screening always (`method: "voxel screening"`, `screening: true`, a warning),
    and a yield/required_sf check row stays `not_checked`, never a pass;
  * gear_tooth_form_iso and every factor-only solver keep their numbers under RAN_NOT_JUDGED;
  * the v1 mapping lifts RAN_NOT_JUDGED to `not_judged`;
  * every solver in the capabilities list is called with its example: none is OK with `checks: []`.
"""
import solvers  # noqa: F401
from ace_core import registry
from ace_core.contract import Check, envelope
from ace_core.http_routes import handle_post

BLOCK23 = {"length_mm": 100, "width_mm": 10, "height_mm": 10, "element_size_mm": 2.5,
           "tip_load_N": 1000, "yield_MPa": 235}
GEAR25 = {"teeth": 20}


def _block(**kw):
    code, body = handle_post("/solve/fea_solid_block", {**BLOCK23, **kw})
    assert code == 200 and body["ok"] is True, body.get("errors")
    return body


def test_envelope_no_checks_is_ran_not_judged_with_a_reason():
    spec = registry.get("gear_tooth_form_iso")
    env = envelope(spec, ok=True, outputs={"YF": 2.8}, checks=[])
    assert env["verdict"] == "RAN_NOT_JUDGED"
    assert env["reason"] and "not judged" in env["reason"]


def test_envelope_rows_without_a_limit_do_not_earn_ok():
    spec = registry.get("gear_tooth_form_iso")
    rows = [{"name": "factor", "value": 2.8, "limit": None, "unit": "-", "pass": True, "status": "pass"}]
    env = envelope(spec, ok=True, outputs={}, checks=rows)
    assert env["verdict"] == "RAN_NOT_JUDGED" and env["reason"]


def test_envelope_one_value_limit_pass_row_allows_ok():
    spec = registry.get("gear_tooth_form_iso")
    env = envelope(spec, ok=True, outputs={}, checks=[Check("a", 1.0, 2.0, "mm", "max")])
    assert env["verdict"] == "PASS"


def test_envelope_not_checked_only_is_not_ok():
    spec = registry.get("gear_tooth_form_iso")
    env = envelope(spec, ok=True, outputs={},
                   checks=[Check("screening stress", 120.0, 235.0, "MPa", "max", status="not_checked")])
    assert env["verdict"] == "RAN_NOT_JUDGED" and env["reason"]


def test_fea_solid_block_without_yield_is_not_ok_and_is_named_screening():
    body = _block()
    assert body["verdict"] != "OK"
    assert body["method"] == "voxel screening"
    assert body["outputs"]["screening"] is True
    assert any("voxel screening" in w.lower() or "screening only" in w.lower() for w in body["warnings"])
    assert any("-37" in w for w in body["warnings"]), body["warnings"]


def test_fea_solid_block_with_yield_has_a_not_checked_stress_row_and_no_strength_claim():
    body = _block()
    assert body["checks"], "a yield_MPa request must carry a stress row"
    row = body["checks"][0]
    assert row["name"].startswith("peak von Mises vs yield")
    assert row["status"] == "not_checked" and row["pass"] is False
    assert row["value"] == body["outputs"]["max_von_mises_MPa"]
    assert row["limit"] == 235
    assert body["verdict"] == "RAN_NOT_JUDGED"
    assert body["method"] == "voxel screening" and body["outputs"]["screening"] is True
    # the voxel number is not asserted against beam theory: it is screening, and the warning says so
    assert any("not a decision" in c.get("note", "") or "not a verdict" in c.get("note", "") for c in body["checks"])


def test_fea_solid_block_required_sf_sets_the_limit_of_the_screening_row():
    body = _block(required_sf=2.0)
    row = body["checks"][0]
    assert row["limit"] == 235 / 2.0
    assert row["status"] == "not_checked"


def test_fea_solid_block_schema_and_capabilities_state_the_axis_convention():
    import agent_ext
    spec = registry.get("fea_solid_block")
    assert "yield_MPa" in spec.schema and "required_sf" in spec.schema
    assert "depth" in spec.schema["width_mm"]["desc"].lower()
    code, body = agent_ext.handle_get("/v1/capabilities")
    assert code == 200
    decl = [d for d in body["data"]["function_declarations"] if d["name"] == "ace_fea_solid_block"][0]
    text = decl["description"] + " " + " ".join(str(v.get("description", "")) for v in
                                               (decl.get("parameters", {}).get("properties") or {}).values())
    assert "width_mm" in text and "depth" in text.lower()
    assert "yield_MPa" in (decl.get("parameters", {}).get("properties") or {})


def test_factor_only_solver_keeps_its_numbers_under_ran_not_judged():
    code, body = handle_post("/solve/gear_tooth_form_iso", GEAR25)
    assert code == 200 and body["ok"]
    assert body["outputs"]["YF"] and body["outputs"]["YS"]
    assert body["checks"] == []
    assert body["verdict"] == "RAN_NOT_JUDGED" and body["reason"]


def test_replay_brief_23_and_25_from_sesi_2_are_not_ok_any_more():
    import agent_ext
    for tool, payload in (("ace_fea_solid_block", BLOCK23), ("ace_gear_tooth_form_iso", GEAR25)):
        code, body = agent_ext.handle_post("/v1/solve/" + tool, payload)
        assert code != 404
        assert body["data"]["verdict"] == "RAN_NOT_JUDGED", (tool, body["data"].get("verdict"))
        assert body["status"] == "not_judged", (tool, body["status"])
        assert body.get("reason") or body["data"].get("reason")


def test_sweep_every_solver_in_capabilities_has_no_ok_with_empty_checks():
    import agent_ext
    code, body = agent_ext.handle_get("/v1/capabilities")
    assert code == 200
    names = [d["name"] for d in body["data"]["function_declarations"] if d.get("name")]
    assert names
    bad = []
    for decl in body["data"]["function_declarations"]:
        name = decl["name"]
        bare = name[4:] if name.startswith("ace_") else name
        spec = registry.get(bare)
        res = agent_ext.handle_post("/v1/solve/" + name, spec.example)
        if res is None or res[0] == 404:
            bad.append((name, "404"))
            continue
        data = res[1]["data"]
        verdict = data.get("verdict")
        checks = data.get("checks") or []
        if verdict == "OK" and not checks:
            bad.append((name, "OK with checks: []"))
        if verdict in ("OK", "PASS"):
            decided = [c for c in checks if c.get("status") == "pass" and c.get("pass") is True
                       and isinstance(c.get("value"), (int, float)) and isinstance(c.get("limit"), (int, float))]
            if not decided:
                bad.append((name, f"{verdict} without a decided value/limit/pass row"))
        if verdict == "RAN_NOT_JUDGED" and not data.get("reason"):
            bad.append((name, "RAN_NOT_JUDGED without reason"))
    assert not bad, bad


def test_a_fail_row_without_a_numeric_limit_stays_fail():
    spec = registry.get("gear_tooth_form_iso")
    rows = [{"name": "bad", "value": 2.0, "limit": None, "unit": "-", "pass": False, "status": "fail"}]
    env = envelope(spec, ok=True, outputs={}, checks=rows)
    assert env["verdict"] == "FAIL", env
