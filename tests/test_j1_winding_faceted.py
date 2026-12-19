"""J1 (perintah Tim solver 20 Dec 2026): brief 99 pocket R1/R3/R5, tool Ø6 — winding.

The 19 Dec 100-brief replay left brief 99 an honest FAIL: all three variants came back
ERROR (inconsistent winding), the correct ones included. Investigation found two mesh
producers at fault and the dfm_part winding checker right both times:

  * the replay runner's tray generator wound its pocket walls inside out (56 of 330
    edges same-direction, signed volume 146-149k mm3 for a ~32k tray) — runner scope,
    not this repo;
  * geometry/kernel.tessellate ignored face orientation, so a kernel solid with a cut
    pocket (13 of 23 faces REVERSED) exported a mesh with 354 of 3474 shared edges
    traversed the same way and signed volume 14.3k against the solid's 32.2k. A plain
    box has no reversed face, so the selftest never saw it. mesh_checks also never
    checked orientation, despite its docstring.
  * with a consistent faceted mesh the inside-corner radius estimate then read
    R~0.08/0.23/0.38 for true R1/R3/R5 corners: the smaller facet width and the minimum
    over all edges let skinny diagonal/spherical-patch triangles dominate. The larger
    width plus an edge-length-weighted 1st percentile reads back the true radius.

Targets: R1 warns (radius 1 < tool 3), R3/R5 carry no inside_corner warning, no ERROR
on a consistent mesh, and a deliberately wrong winding (brief 46 style) still ERRORs.
"""
import collections

import pytest

from ace_core.http_routes import handle_post
from geometry import invariants as INV
from geometry import kernel as K

needs_kernel = pytest.mark.skipif(not K.available(),
                                  reason="OCP not installed: kernel tray cannot be built here")


def _tray(radius):
    """Enclosure 80x50x30, wall/floor 3, pocket 74x44 deep 27, every pocket inside
    corner (plan + floor-to-wall) radius `radius`, built by the CAD kernel."""
    outer = K.translate(K.box(80, 50, 30), (-40, -25, 0))
    hx, hy, z0, h = 37.0, 22.0, 3.0, 32.0
    parts = [K.translate(K.box(2 * (hx - radius), 2 * hy, h), (-(hx - radius), -hy, z0)),
             K.translate(K.box(2 * hx, 2 * (hy - radius), h), (-hx, -(hy - radius), z0))]
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(K.cylinder_along(radius, h,
                                          (sx * (hx - radius), sy * (hy - radius), z0), (0, 0, 1)))
    tool = parts[0]
    for q in parts[1:]:
        tool = K.boolean("fuse", tool, q)
    # unify the fuse seams, else the bottom perimeter carries interior edges and the
    # floor fillet refuses
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    unify = ShapeUpgrade_UnifySameDomain(tool, True, True, False)
    unify.Build()
    tool = K.fillet(unify.Shape(), radius, K.edge_filter(unify.Shape(), "bottom"))
    return K.boolean("cut", outer, tool)


def _dfm(positions, indices):
    return handle_post("/dfm/part", {
        "positions": [c for p in positions for c in p], "indices": indices,
        "process": "cnc", "material": "aluminium", "tool_radius_mm": 3.0})


def _row(body, cid):
    return [f for f in body["outputs"]["findings"] if f["id"] == cid][0]


@needs_kernel
@pytest.mark.parametrize("radius", [1, 3, 5])
def test_kernel_tessellate_pocket_is_wound_consistently(radius):
    shape = _tray(radius)
    positions, indices = K.tessellate(shape)          # kernel defaults: 0.1 / 0.5
    # independent audit: every edge used exactly twice, in opposite directions
    directed = collections.Counter()
    for i in range(0, len(indices), 3):
        a, b, c = indices[i:i + 3]
        for edge in ((a, b), (b, c), (c, a)):
            directed[edge] += 1
    assert all(n == 1 for n in directed.values()), \
        f"{sum(1 for n in directed.values() if n >= 2)} same-direction edges"
    assert all(directed[(v, u)] == 1 for (u, v) in directed)
    checks = INV.mesh_checks(positions, indices)
    assert INV.all_ok(checks), INV.failures(checks)
    # mesh volume agrees with the solid the kernel measured
    code, body = _dfm(positions, indices)
    assert code == 200 and body["verdict"] != "ERROR", body.get("errors")
    assert body["outputs"]["winding"] == {"shared_edges": len(directed) // 2,
                                          "same_direction": 0}
    assert abs(body["outputs"]["volume_mm3"] - K.measure(shape)["volume_mm3"]) < 100.0


@needs_kernel
def test_brief99_r1_warns_r3_r5_pass_the_inside_corner_row():
    rows = {}
    for radius in (1, 3, 5):
        positions, indices = K.tessellate(_tray(radius))
        code, body = _dfm(positions, indices)
        assert code == 200, body.get("errors")
        rows[radius] = _row(body, "inside_corner_radius")
    assert rows[1]["status"] == "warn" and rows[1]["value"] == pytest.approx(1.0, abs=0.05)
    assert rows[1]["limit"] == 3.0 and "below the tool radius" in rows[1]["message"]
    for radius in (3, 5):
        assert rows[radius]["status"] == "pass", rows[radius]
        assert rows[radius]["value"] == pytest.approx(float(radius), abs=0.05)


@needs_kernel
def test_deliberately_wrong_winding_still_errors():
    # brief 46 style: turn the pocket floor inside out on an otherwise consistent mesh
    positions, indices = K.tessellate(_tray(3))
    bad = list(indices)
    flipped = 0
    for i in range(0, len(bad), 3):
        if all(positions[bad[i + k]][2] <= 3.01 for k in range(3)):
            bad[i + 1], bad[i + 2] = bad[i + 2], bad[i + 1]
            flipped += 1
    assert flipped > 0
    code, body = _dfm(positions, bad)
    assert body["verdict"] == "ERROR" and body["ok"] is False
    assert any("orientasi muka tidak konsisten" in e for e in body["errors"]), body["errors"]


def test_mesh_checks_reject_inconsistent_winding_without_a_kernel():
    # closed cube, one face turned inside out: closed + manifold, but not oriented
    from tests.test_geometry_invariants import cube_mesh
    positions, indices = cube_mesh()
    assert INV.all_ok(INV.mesh_checks(positions, indices))
    bad = list(indices)
    bad[1], bad[2] = bad[2], bad[1]
    failed = {c["id"] for c in INV.failures(INV.mesh_checks(positions, bad))}
    assert failed == {"mesh.oriented"}, failed
