"""S2-3 stage 2: gear solver accepts module + teeth and cross-checks pitch/tip diameters as numeric rows.

Rules:
  * m2 z20 -> pitch Ø 40, tip Ø 44, both checks value/limit/pass true;
  * YF/YS stay in outputs, verdict follows S2-2 (no module -> RAN_NOT_JUDGED, with matching module -> PASS);
  * a module that does not match the requested tip diameter -> decided fail (FAIL), not silently OK.
"""
import solvers  # noqa: F401
from ace_core.http_routes import handle_post


def _solve(payload):
    code, body = handle_post("/solve/gear_tooth_form_iso", payload)
    assert code == 200 and body["ok"], body.get("errors")
    return body


def test_m2_z20_has_pitch_40_tip_44_and_pass_rows():
    body = _solve({"teeth": 20, "module_mm": 2})
    assert body["outputs"]["pitch_diameter_mm"] == 40.0
    assert body["outputs"]["tip_diameter_mm"] == 44.0
    assert body["outputs"]["YF"] and body["outputs"]["YS"]
    rows = {c["name"]: c for c in body["checks"]}
    assert any("pitch diameter" in k for k in rows) and any("tip diameter" in k for k in rows)
    for c in body["checks"]:
        assert c["status"] == "pass" and c["pass"] is True
        assert isinstance(c["value"], (int, float)) and isinstance(c["limit"], (int, float))
    assert rows["pitch diameter Ø = m·z"]["value"] == 40.0
    assert rows["tip diameter Ø = m·(z+2)"]["value"] == 44.0
    assert body["verdict"] == "PASS"


def test_without_module_the_factors_stay_ran_not_judged():
    body = _solve({"teeth": 20})
    assert body["outputs"]["YF"] and body["outputs"]["YS"]
    assert body["checks"] == []
    assert body["verdict"] == "RAN_NOT_JUDGED" and body["reason"]


def test_module_not_matching_requested_tip_diameter_fails():
    body = _solve({"teeth": 20, "module_mm": 2, "tip_diameter_mm": 45})
    row = [c for c in body["checks"] if c["name"].startswith("tip diameter")][0]
    assert row["value"] == 44.0 and row["limit"] == 45.0
    assert row["pass"] is False and row["status"] in ("fail", "conflict")
    assert body["verdict"] == "FAIL"


def test_schema_exposes_gear_action_fields():
    import agent_ext
    from ace_core import registry
    spec = registry.get("gear_tooth_form_iso")
    for k in ("module_mm", "face_width_mm", "bore_mm", "pitch_diameter_mm", "tip_diameter_mm"):
        assert k in spec.schema
    code, body = agent_ext.handle_get("/v1/capabilities")
    assert code == 200
    decl = [d for d in body["data"]["function_declarations"] if d["name"] == "ace_gear_tooth_form_iso"][0]
    props = decl.get("parameters", {}).get("properties") or {}
    assert "module_mm" in props and "tip_diameter_mm" in props
