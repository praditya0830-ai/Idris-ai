"""IDRIS Reform, remove fillet (23 Dec 2026): geometry/defeature.py and POST /exchange/defeature.

The OCCT tests need cadquery-ocp. CI runs them in their own job with IDRIS_REQUIRE_OCP=1, where a
missing kernel is a failure, not a skip.
"""
import base64
import math
import os
import tempfile

import pytest

import engine_routes
from geometry import kernel

NEED = os.environ.get("IDRIS_REQUIRE_OCP") == "1"
ocp = pytest.mark.skipif(not kernel.available() and not NEED, reason="cadquery-ocp is not installed here")


def test_route_needs_points_and_step():
    code, body = engine_routes.handle_post("/exchange/defeature", {"step_base64": "eA=="})
    assert code == 400 and "points" in body["error"]
    code, body = engine_routes.handle_post("/exchange/defeature", {"step_base64": "eA==", "points": [[1, 2]]})
    assert code == 400


def test_route_without_kernel_says_so(monkeypatch):
    monkeypatch.setattr(kernel, "available", lambda: False)
    code, body = engine_routes.handle_post("/exchange/defeature", {"step_base64": "eA==", "points": [[0, 0, 0]]})
    assert code == 503 and body["error"] == "kernel_unavailable" and "nothing was changed" in body["detail"]


def _filleted_box(R=5.0):
    """100 x 50 x 20 box with edge 0 filleted R; -> (shape, point on the fillet, fillet length)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepTools import BRepTools
    from geometry import defeature as D
    shape = kernel.fillet(kernel.box(100, 50, 20), R, edges=[0])
    for f in kernel.shapes_of(shape, "face"):
        if D._surface_kind(f) == "Cylinder":
            face = kernel.as_face(f)
            umin, umax, vmin, vmax = BRepTools.UVBounds_s(face)
            p = BRepAdaptor_Surface(face).Value((umin + umax) / 2, (vmin + vmax) / 2)
            return shape, [p.X(), p.Y(), p.Z()], abs(vmax - vmin)
    raise AssertionError("no cylindrical fillet face")


def _b64(shape):
    path = os.path.join(tempfile.mkdtemp(), "p.step")
    kernel.write_step(shape, path)
    return base64.b64encode(open(path, "rb").read()).decode()


@ocp
def test_fillet_r5_removed_gives_the_sharp_box_back():
    from geometry import defeature as D
    shape, point, length = _filleted_box(5.0)
    corner = (25.0 - math.pi * 25.0 / 4.0) * length
    assert D.volume(shape) == pytest.approx(100 * 50 * 20 - corner, rel=1e-6)
    out, report = D.remove(shape, [point], expect_delta_mm3=corner)
    assert D.volume(out) == pytest.approx(100 * 50 * 20, rel=1e-6)
    assert report["faces_removed"] == 1 and report["kinds"] == ["Cylinder"] and report["valid"]


@ocp
def test_route_round_trip_through_step():
    shape, point, length = _filleted_box(5.0)
    code, body = engine_routes.handle_post("/exchange/defeature", {"step_base64": _b64(shape), "points": [point]})
    assert code == 200 and body["success"], body
    assert body["report"]["volume_after_mm3"] == pytest.approx(100000.0, rel=1e-6)


@ocp
def test_wrong_case_a_planar_face_is_not_a_fillet():
    from geometry import defeature as D
    shape, _, _ = _filleted_box(5.0)
    with pytest.raises(D.Refused, match="plane"):
        D.remove(shape, [[50.0, 25.0, 20.0]])


@ocp
def test_wrong_case_a_point_on_no_face():
    from geometry import defeature as D
    shape, _, _ = _filleted_box(5.0)
    with pytest.raises(D.Refused, match="no face"):
        D.remove(shape, [[50.0, 25.0, 10.0]])


@ocp
def test_wrong_case_expected_change_that_does_not_happen():
    from geometry import defeature as D
    shape, point, length = _filleted_box(5.0)
    with pytest.raises(D.Refused, match="expected"):
        D.remove(shape, [point], expect_delta_mm3=-1000.0)


def test_gearbox_route_without_kernel_says_mesh_path(monkeypatch):
    monkeypatch.setattr(kernel, "available", lambda: False)
    code, body = engine_routes.handle_post("/exchange/gearbox-occt", {"variant": {"design": {}}})
    assert code == 503 and "mesh path" in body["detail"]
    code, body = engine_routes.handle_post("/exchange/gearbox-occt", {})
    assert code == 400
