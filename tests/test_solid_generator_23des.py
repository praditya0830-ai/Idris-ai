"""/generate-assembly gives the OCCT solids next to the mesh parts (23 Dec 2026), and /design-shaft is routed."""
import os

import pytest

from geometry import kernel


def _variant(ratio):
    from physics import variants as V
    req = V.Requirements(power_kw=5, input_rpm=3000, gear_ratio=ratio, env_w=400, env_h=300, env_d=300)
    return V.generate_variants(req, n=1, compare_basis=False)["variants"][0]


def test_design_shaft_is_routed_and_answers():
    import http_ext
    assert http_ext.known_post("/design-shaft")
    code, body = http_ext.handle_post("/design-shaft", {"gear_stage": {
        "input_torque_Nm": 20, "input_rpm": 6000, "pitch_dia_pinion_mm": 28, "pitch_dia_gear_mm": 112,
        "face_width_mm": 24.5, "module_mm": 1.75}, "options": {"material": "4140_QT650", "life_hours": 5000}})
    assert code == 200 and body["ok"] and body["input_shaft"]["bearings"]["A"]["designation"]


def test_design_shaft_wrong_input_is_400_with_a_reason():
    import http_ext
    code, body = http_ext.handle_post("/design-shaft", {"options": {"material": "unobtainium"}})
    assert code == 400 and body["ok"] is False and body["errors"]


def test_solid_block_without_kernel_says_so(monkeypatch):
    import main
    monkeypatch.setattr(kernel, "available", lambda: False)
    out = main.Handler._solid_gearbox(None, _variant(4), "t0")
    assert out == {"available": False, "reason": "this server has no cadquery-ocp: only the mesh parts are given"}


@pytest.mark.skipif(not kernel.available() and os.environ.get("IDRIS_REQUIRE_OCP") != "1", reason="no cadquery-ocp")
def test_solid_block_with_kernel_writes_stl_drawings_step_ap242():
    import main
    v = _variant(12)
    out = main.Handler._solid_gearbox(None, v, "t1")
    assert out["available"] and out["ok"], out.get("error") or out.get("checks")
    assert out["parts"] and all(os.path.exists(os.path.join(main.OUTPUT_DIR, p["download_url"].split("/")[-1])) for p in out["parts"])
    assert out["step"]["exact"] and {d["sheet"] for d in out["drawings"]} >= {"housing", "shaft_1"}
    assert any(a["part"] == "housing" and a["ok"] for a in out["ap242"])
