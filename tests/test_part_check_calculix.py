"""P0-B of 12 Dec 2026: `/part-check` solves on the CalculiX worker, with the faces and the exact material.

No worker runs in this test. The worker's answer is a recording of its shape (`fea_worker/solvers/static_linear.py`,
`_answer`), and the test checks the join: the request's selectors become outward planar faces, the material travels as
E, nu and yield (never as a worker material name), and a worker answer that did not converge is screening, not a pass.

The end-to-end gate on a real cantilever plate (P0-C) needs CalculiX and gmsh installed; it lives in
`tests/test_part_check_calculix_plate.py` and skips with that reason when they are not.
"""
import pytest

import fea3d
import solvers  # noqa: F401
from ace_core import registry
from solvers.part_fea import BOX_EX
from physics import part_fea as pf

import fea_calculix

ANSWER = {
    "deployed": True, "ok": True, "analysis": "static_linear",
    "solver": {"ccx": "2.20", "gmsh": "4.13.1"},
    "material": {"name": "Aluminium 6061-T6", "E_mpa": 68900.0, "nu": 0.33, "yield_mpa": 276.0},
    "mesh": {"elements": 1200, "nodes": 2400, "order": 2, "size_mm": 2.5, "element_type": "C3D10"},
    "max_von_mises_mpa": 30.0, "max_von_mises_at_mm": [0.0, 5.0, 5.0],
    "max_disp_mm": 0.2, "max_disp_at_mm": [100.0, 5.0, 5.0],
    "equilibrium": {"applied_n": [0, -1000, 0], "reactions_n": [0, 1000, 0], "error_pct": 0.01, "pass": True},
    "convergence": {"levels": [{"size_mm": 4.0, "elements": 400, "max_von_mises_mpa": 29.4, "max_disp_mm": 0.202},
                               {"size_mm": 3.0, "elements": 1200, "max_von_mises_mpa": 30.0, "max_disp_mm": 0.200}],
                    "delta_stress_pct": 2.0, "delta_disp_pct": 1.0, "converged": True, "limit_pct": 5.0},
    "safety_factor": {"value": 9.2, "required": 2.0, "pass": True},
    "surface": {"positions": [0, 0, 0, 100, 0, 0, 100, 10, 0], "indices": [0, 1, 2],
                "von_mises": [30.0, 20.0, 10.0], "displacement": [0.2] * 9},
    "seconds": 3.1, "not_checked": ["fatigue life and crack growth"],
}


def test_the_request_becomes_outward_planar_faces_and_the_exact_material():
    plain = {k: v for k, v in BOX_EX.items() if k not in ("E_MPa", "nu", "yield_MPa")}
    body = fea_calculix.payload(dict(plain, material="steel"))
    assert body["mesh"]["order"] == 2 and body["mesh"]["size_mm"] > 0
    mat = body["material"]
    assert (mat["E_mpa"], mat["nu"], mat["yield_mpa"]) == (210000.0, 0.3, 235.0)     # S235, not the worker's 355
    assert body["options"]["yield_mpa"] == 235.0
    assert body["constraints"][0]["face"]["normal"] == [-1.0, 0.0, 0.0]             # support at x = min
    assert body["loads"][0]["face"]["normal"] == [1.0, 0.0, 0.0]                    # load at x = max, outward
    assert body["loads"][0]["force_n"] == [0.0, -1000.0, 0.0]
    assert body["stl_b64"] and body["note"]["triangles"] == 12


def test_a_selector_that_covers_more_than_one_face_is_refused_with_its_name():
    broad = dict(BOX_EX, supports=[{"where": {"box": [[-1, -1, -1], [101, 11, 11]]}}])
    with pytest.raises(ValueError) as err:
        fea_calculix.payload(broad)
    assert "more than one face" in str(err.value)
    with pytest.raises(ValueError) as err:
        fea_calculix.payload(dict(BOX_EX, supports=[{"where": {"plane": "x", "side": "min"}},
                                                    {"where": {"plane": "x", "side": "min"}}],
                                  loads=[{"force_N": [0, 0, -1], "where": {"plane": "x", "side": "max"}}],
                                  material="cast_iron"))
    assert "brittle" in str(err.value)


def test_a_worker_answer_becomes_a_checked_result(monkeypatch):
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (200, dict(ANSWER)))
    env = registry.run("fea_part_3d", dict(BOX_EX, engine="calculix"))
    assert env["ok"] is True and env["verdict"] == "PASS", env["checks"]
    o = env["outputs"]
    assert o["engine"] == "calculix" and o["screening"] is False
    assert o["element_type"] == "C3D10" and o["elements"] == 1200
    assert abs(o["min_safety_factor"] - 9.2) < 1e-9
    sf = [c for c in env["checks"] if c["name"].startswith("part safety factor")][0]
    assert sf["status"] == "pass" and sf["pass"] is True
    assert any("CalculiX 2.20" in w for w in env["warnings"])


def test_a_brittle_material_is_judged_by_rankine_on_the_screening_engine(monkeypatch):
    # Cast iron has no yield point, so the CalculiX path cannot judge it; the request is not refused, it is solved
    # on the voxel engine and marked screening, with the reason named.
    monkeypatch.delenv("FEA_WORKER_URL", raising=False)
    env = registry.run("fea_part_3d", dict(BOX_EX, material="cast_iron", element_size_mm=2.5))
    o = env["outputs"]
    assert o["engine"] == "voxel" and o["criterion"]["id"] == "rankine"
    assert o["screening"] is True and "brittle" in o["screening_reason"]


def test_a_worker_answer_that_did_not_converge_is_screening(monkeypatch):
    ans = dict(ANSWER, convergence=dict(ANSWER["convergence"], converged=False, delta_disp_pct=9.4))
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (200, ans))
    env = registry.run("fea_part_3d", dict(BOX_EX, engine="calculix"))
    o = env["outputs"]
    assert o["screening"] is True and "mesh sizes" in o["screening_reason"]
    sf = [c for c in env["checks"] if c["name"].startswith("part safety factor")][0]
    assert sf["status"] == "not_checked" and sf["pass"] is False
    assert env["verdict"] == "OK_WITH_WARNINGS"  # F1 of 16 Dec 2026: a not_checked SF row beside judged passes warns, not a plain OK


def test_the_stl_header_carries_text_so_gmsh_reads_a_binary_file():
    # 13 Dec 2026: the first real run of the plate gate failed with "gmsh could not read the STL file: Error loading".
    # The header was 80 NUL bytes, gmsh stopped its header line there and read the file as ASCII. It now carries text.
    import base64
    tri = pf.triangles_from_input({k: BOX_EX[k] for k in ("positions", "indices")})
    raw = base64.b64decode(fea_calculix.stl_b64(tri))
    assert len(raw) == 84 + 50 * len(tri)
    assert b"\0" not in raw[:80] and raw[:80].strip()
    assert not raw[:80].startswith(b"solid")          # "solid" would make it an ASCII STL again


def _surface(n=201):
    """A surface stress field with a peak and a body: (n-1) low nodes and one sharp peak."""
    von = [10.0 + i / n for i in range(n - 1)] + [300.0]
    return {"positions": [float(i) for i in range(3 * n)], "indices": [0, 1, 2], "von_mises": von,
            "displacement": [0.0] * (3 * n)}


def test_the_volume_error_is_none_when_the_worker_sends_no_mesh_volume(monkeypatch):
    # 12 Dec 2026, review of #138: 0.0 was written for a check that did not run. The worker does not send its mesh
    # volume, so the field is None and the reason is next to it.
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (200, dict(ANSWER)))
    o = registry.run("fea_part_3d", dict(BOX_EX, engine="calculix"))["outputs"]
    assert o["volume"]["error_pct"] is None
    assert o["volume"]["mesh_mm3"] is None
    assert "not measured" in o["volume"]["note"]
    assert o["volume"]["mm3"] > 0                       # the geometry volume is still the mesh's own


def test_a_worker_that_sends_its_mesh_volume_gets_a_measured_error(monkeypatch):
    ans = dict(ANSWER, mesh=dict(ANSWER["mesh"], volume_mm3=10125.0))    # 100 x 10 x 10 box is 10000 mm3
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (200, ans))
    o = registry.run("fea_part_3d", dict(BOX_EX, engine="calculix"))["outputs"]
    assert abs(o["volume"]["error_pct"] - 1.25) < 1e-6, o["volume"]
    assert o["volume"]["mesh_mm3"] == 10125.0


def test_the_995_percentile_is_computed_from_the_surface_field_not_copied_from_the_max(monkeypatch):
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (200, dict(ANSWER)))
    plain = registry.run("fea_part_3d", dict(BOX_EX, engine="calculix"))["outputs"]
    assert plain["von_mises_p995_MPa"] is None          # three nodes is not a field to take a percentile from
    assert "not computed" in plain["von_mises_p995_note"]
    ans = dict(ANSWER, surface=_surface(), max_von_mises_mpa=300.0)
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (200, ans))
    o = registry.run("fea_part_3d", dict(BOX_EX, engine="calculix"))["outputs"]
    assert o["max_von_mises_MPa"] == 300.0
    assert o["von_mises_p995_MPa"] is not None and o["von_mises_p995_MPa"] < 300.0
    assert abs(o["von_mises_p995_MPa"] - 10.0) < 1.0     # one peak node out of 201 does not move the percentile
    assert "201" in o["von_mises_p995_note"]


def test_the_default_element_size_keeps_two_elements_through_the_smallest_dimension():
    plain = {k: v for k, v in BOX_EX.items() if k not in ("element_size_mm", "E_MPa", "nu", "yield_MPa")}
    assert fea_calculix.payload(dict(plain))["mesh"]["size_mm"] == 2.5            # min(100/40, 10/2)
    from assembly3d import build_box
    v, f = build_box(0.0, 100.0, 0.0, 40.0, 0.0, 3.0)
    plate = {"positions": [float(x) for x in v.reshape(-1)], "indices": [int(i) for i in f.reshape(-1)],
             "material": "steel", "supports": BOX_EX["supports"], "loads": BOX_EX["loads"]}
    assert fea_calculix.payload(plate)["mesh"]["size_mm"] == 1.5                   # min(100/40, 3/2)


def test_a_waking_worker_is_not_answered_with_the_voxel_engine(monkeypatch):
    monkeypatch.setattr(fea3d, "static_analysis",
                        lambda body: (200, {"deployed": True, "state": "waking", "ok": False,
                                            "reason": "the FEA worker is starting (cold start); retry in a few seconds"}))
    env = registry.run("fea_part_3d", dict(BOX_EX, element_size_mm=2.5, engine="calculix"))
    assert env["ok"] is False
    assert env["outputs"]["state"] == "waking" and env["outputs"]["deployed"] is True
    assert "voxel" not in str(env["outputs"])
    assert "starting" in env["errors"][0]


def test_the_http_answer_of_a_waking_worker_asks_for_a_retry(monkeypatch):
    from ace_core import analysis
    monkeypatch.setattr(fea3d, "static_analysis",
                        lambda body: (200, {"deployed": True, "state": "waking", "ok": False,
                                            "reason": "the FEA worker is starting (cold start); retry in a few seconds"}))
    code, body = analysis.handle_post("/part-check?sync=1", dict(BOX_EX, element_size_mm=2.5, engine="calculix"))
    assert code == 400 and body["state"] == "waking"
    assert body["retry_after_s"] == 30
    assert "starting" in body["error"]


def test_without_a_worker_the_answer_falls_back_to_voxel_screening(monkeypatch):
    monkeypatch.delenv("FEA_WORKER_URL", raising=False)
    monkeypatch.delenv("FEA_WORKER_TOKEN", raising=False)
    env = registry.run("fea_part_3d", dict(BOX_EX, element_size_mm=2.5, engine="calculix"))
    o = env["outputs"]
    assert o["engine"] == "voxel" and o["screening"] is True
    assert "CalculiX worker did not answer" in o["screening_reason"]
    assert env["verdict"] == "OK_WITH_WARNINGS"  # F1 of 16 Dec 2026: a not_checked SF row beside judged passes warns, not a plain OK
