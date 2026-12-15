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


def test_m2_z20_outputs_diameters_but_no_self_comparison_rows():
    body = _solve({"teeth": 20, "module_mm": 2})
    assert body["outputs"]["pitch_diameter_mm"] == 40.0
    assert body["outputs"]["tip_diameter_mm"] == 44.0
    assert body["outputs"]["YF"] and body["outputs"]["YS"]
    assert body["checks"] == []
    assert body["verdict"] == "RAN_NOT_JUDGED" and body["reason"]


def test_m2_z20_with_requested_tip_44_passes_and_46_fails():
    body = _solve({"teeth": 20, "module_mm": 2, "tip_diameter_mm": 44})
    row = [c for c in body["checks"] if c["name"].startswith("tip diameter")][0]
    assert row["value"] == 44.0 and row["limit"] == 44.0 and row["status"] == "pass"
    assert body["verdict"] == "PASS"
    bad = _solve({"teeth": 20, "module_mm": 2, "tip_diameter_mm": 46})
    row = [c for c in bad["checks"] if c["name"].startswith("tip diameter")][0]
    assert row["value"] == 44.0 and row["limit"] == 46.0 and row["status"] == "fail"
    assert bad["verdict"] == "FAIL"


def test_bore_10_fits_inside_root_and_bore_36_fails():
    body = _solve({"teeth": 20, "module_mm": 2, "bore_mm": 10})
    row = [c for c in body["checks"] if c["name"].startswith("bore fits")][0]
    assert row["status"] == "pass" and row["limit"] == 35.0 and body["outputs"]["rim_mm"] == 12.5
    bad = _solve({"teeth": 20, "module_mm": 2, "bore_mm": 36})
    row = [c for c in bad["checks"] if c["name"].startswith("bore fits")][0]
    assert row["status"] == "fail" and row["value"] == 36.0 and row["limit"] == 35.0
    assert bad["verdict"] == "FAIL"


def test_d1_rim_thickness_pass_warning_and_fail_for_m2_z20():
    # h_t = 2.25 * m = 4.5 mm; s_R = (d_f - bore) / 2
    body = _solve({"teeth": 20, "module_mm": 2, "bore_mm": 10})
    row = [c for c in body["checks"] if c["name"].startswith("rim thickness")][0]
    assert row["status"] == "pass" and abs(row["value"] - 2.777778) < 1e-3
    assert body["outputs"]["h_t_mm"] == 4.5 and body["outputs"]["rim_mm"] == 12.5
    assert body["outputs"]["rim_check_label"].startswith("assumed")

    warn = _solve({"teeth": 20, "module_mm": 2, "bore_mm": 28})
    wrow = [c for c in warn["checks"] if c["name"].startswith("rim thickness")][0]
    assert wrow["status"] == "warning" and abs(wrow["value"] - 0.777778) < 1e-3
    assert warn["verdict"] == "OK_WITH_WARNINGS"

    bad = _solve({"teeth": 20, "module_mm": 2, "bore_mm": 34.9})
    brow = [c for c in bad["checks"] if c["name"].startswith("rim thickness")][0]
    assert brow["status"] == "fail" and brow["value"] < 0.5
    assert bad["verdict"] == "FAIL" and bad["verdict"] != "PASS"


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
