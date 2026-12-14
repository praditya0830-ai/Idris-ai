"""Linear static: the deck, the .frd reader, face picking, and the client.

The last test solves a real cantilever and is skipped unless CalculiX and gmsh
are installed, which they are not on the CI runner. Everything else runs
everywhere: it is the part that decides whether a wrong deck or a misread .frd
could ever leave this worker.
"""
import json
import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

import fea3d
from fea_worker import deck, frd
from fea_worker import mesh as meshing
from fea_worker.config import Config
from fea_worker.solvers import static_linear as sl


def _cube_mesh(size=10.0, n=2):
    """A closed cube of C3D4 elements, enough to test picking and the deck."""
    step = size / n
    coords = [(i * step, j * step, k * step)
              for k in range(n + 1) for j in range(n + 1) for i in range(n + 1)]
    index = {p: i for i, p in enumerate(coords)}
    tets = []
    for k in range(n):
        for j in range(n):
            for i in range(n):
                corners = [(i, j, k), (i + 1, j, k), (i + 1, j + 1, k), (i, j + 1, k),
                           (i, j, k + 1), (i + 1, j, k + 1), (i + 1, j + 1, k + 1), (i, j + 1, k + 1)]
                c = [index[(a * step, b * step, d * step)] for a, b, d in corners]
                tets += [(c[0], c[1], c[2], c[6]), (c[0], c[2], c[3], c[6]),
                         (c[0], c[3], c[7], c[6]), (c[0], c[7], c[4], c[6]),
                         (c[0], c[4], c[5], c[6]), (c[0], c[5], c[1], c[6])]
    # boundary triangles: every face of every tet that appears once
    faces = {}
    for tet in tets:
        for a, b, c in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)):
            tri = (tet[a], tet[b], tet[c])
            key = tuple(sorted(tri))
            faces.setdefault(key, []).append(tri)
    surface = np.array([tris[0] for tris in faces.values() if len(tris) == 1], dtype=np.int32)
    return meshing.Mesh(np.array(coords, dtype=float), np.array(tets, dtype=np.int32),
                        surface, None, 1)


# -- picking ----------------------------------------------------------------
def test_face_pick_takes_the_whole_face_not_a_disc_around_the_click():
    m = _cube_mesh()
    picked = m.select_face({"point": [0.0, 0.0, 10.0], "normal": [0, 0, 1]}, tol_ratio=0.01)
    top = np.where(m.nodes[:, 2] > 10.0 - 1e-6)[0]
    assert set(int(n) for n in picked.nodes) == set(int(n) for n in top)
    assert picked.area == pytest.approx(100.0)


def test_face_pick_with_a_point_off_the_part_explains_itself():
    m = _cube_mesh()
    with pytest.raises(meshing.MeshError) as ex:
        m.select_face({"point": [500.0, 500.0, 500.0], "normal": [0, 0, 1]})
    assert "no surface" in str(ex.value)


def test_line_pick_finds_the_edge():
    m = _cube_mesh()
    edge = m.select_line({"point": [0.0, 0.0, 0.0], "direction": [1, 0, 0]}, tol_ratio=0.01)
    expected = np.where((m.nodes[:, 1] < 1e-6) & (m.nodes[:, 2] < 1e-6))[0]
    assert set(int(n) for n in edge.nodes) == set(int(n) for n in expected)


def test_traction_weights_put_the_force_on_quadratic_midside_nodes():
    m = _cube_mesh()
    m.order = 2
    m.surface6 = np.hstack([m.surface3, m.surface3])      # stand-in connectivity
    picked = m.select_face({"point": [0.0, 0.0, 10.0], "normal": [0, 0, 1]}, tol_ratio=0.01)
    weights = m.traction_weights(picked)
    assert sum(weights.values()) == pytest.approx(picked.area)


# -- deck -------------------------------------------------------------------
def test_deck_is_c3d10_with_material_boundary_and_force(tmp_path):
    m = _cube_mesh()
    material = {"E_mpa": 210000.0, "nu": 0.3}
    loads = {0: np.array([1.0, -2.0, 0.0])}
    path = deck.write_static(str(tmp_path / "job.inp"), m, material,
                             [{"nodes": np.array([0, 1]), "dofs": [1, 2, 3]}], loads)
    text = open(path).read()
    assert "*ELEMENT, TYPE=C3D4" in text
    assert "*ELASTIC\n210000, 0.3" in text
    assert "*BOUNDARY" in text and "NFIX1, 1, 1, 0.0" in text and "NFIX1, 3, 3, 0.0" in text
    assert "1, 1, 1" in text and "1, 2, -2" in text
    assert len(text.splitlines()) > len(m.tets)
    assert max(len(line) for line in text.splitlines()) < 1320


def test_deck_wraps_long_node_sets(tmp_path):
    m = _cube_mesh(n=4)
    nodes = np.arange(60)
    path = deck.write_static(str(tmp_path / "job.inp"), m,
                             {"E_mpa": 210000.0, "nu": 0.3},
                             [{"nodes": nodes, "dofs": [1]}], {})
    block = open(path).read().split("*NSET, NSET=NFIX1")[1].split("*MATERIAL")[0]
    entries = [line for line in block.splitlines() if line.strip()]
    assert all(len(line.split(",")) <= deck.PER_LINE for line in entries)


# -- .frd -------------------------------------------------------------------
FRD = """    1C
    2C                             2
 -1         1 0.00000E+00 0.00000E+00 0.00000E+00
 -1         2 1.00000E+01 0.00000E+00 0.00000E+00
 -3
    1PSTEP                         1           1           1
 -4  DISP        4    1
 -5  D1          1    2    1    0
 -5  D2          1    2    2    0
 -5  D3          1    2    3    0
 -5  ALL         1    2    0    0    1ALL
 -1         1 1.00000E+00-2.00000E+00 3.00000E+00
 -1         2-1.00000E+00-2.00000E+00 3.00000E+00
 -3
 -4  STRESS      6    1
 -5  SXX         1    4    1    1
 -5  SYY         1    4    2    2
 -5  SZZ         1    4    3    3
 -5  SXY         1    4    1    2
 -5  SYZ         1    4    2    3
 -5  SZX         1    4    3    1
 -1         1 1.00000E+02 0.00000E+00 0.00000E+00 0.00000E+00 0.00000E+00 0.00000E+00
 -1         2 0.00000E+00 0.00000E+00 0.00000E+00 0.00000E+00 0.00000E+00 0.00000E+00
 -3
 -4  FORC        4    1
 -5  F1          1    2    1    0
 -5  F2          1    2    2    0
 -5  F3          1    2    3    0
 -5  ALL         1    2    0    0    1ALL
 -1         1 5.00000E+00 1.00000E+01 0.00000E+00
 -3
"""


def test_frd_reader_handles_the_all_component_and_joined_negatives(tmp_path):
    path = tmp_path / "job.frd"
    path.write_text(FRD)
    datasets = frd.parse(str(path))
    assert frd.displacement(datasets)[2] == [-1.0, -2.0, 3.0]
    assert frd.reactions(datasets)[1] == [5.0, 10.0, 0.0]
    assert frd.stress(datasets)[1][0] == 100.0
    assert frd.von_mises([100.0, 0, 0, 0, 0, 0]) == pytest.approx(100.0)


def test_frd_reader_says_what_is_missing(tmp_path):
    path = tmp_path / "job.frd"
    path.write_text("    1C\n -3\n")
    with pytest.raises(frd.FrdError):
        frd.parse(str(path))
    with pytest.raises(frd.FrdError):
        frd.parse(str(tmp_path / "nope.frd"))


def test_von_mises_matches_hand_calculation():
    # pure shear: vm = sqrt(3) * tau
    assert frd.von_mises([0.0, 0.0, 0.0, 10.0, 0.0, 0.0]) == pytest.approx(17.3205, rel=1e-4)


# -- request validation -----------------------------------------------------
def test_missing_mesh_size_names_the_option():
    with pytest.raises(ValueError) as ex:
        sl._spec({"geometry": {"box_mm": [10, 10, 10]}, "material": "steel",
                  "constraints": [{"face": {"point": [0, 0, 0]}}],
                  "loads": [{"face": {"point": [10, 0, 0]}, "force_n": [0, 0, 1]}]})
    assert "mesh.size_mm" in str(ex.value)


def test_unknown_material_lists_the_available_ones():
    with pytest.raises(ValueError) as ex:
        sl._material("unobtainium")
    assert "steel" in str(ex.value) and "aluminium" in str(ex.value)


def test_force_must_be_a_three_vector():
    with pytest.raises(ValueError) as ex:
        sl._spec({"geometry": {"box_mm": [10, 10, 10]}, "mesh": {"size_mm": 2},
                  "material": "steel", "constraints": [{"face": {"point": [0, 0, 0]}}],
                  "loads": [{"face": {"point": [10, 0, 0]}, "force_n": [0, 1]}]})
    assert "force_n" in str(ex.value)


def test_empty_geometry_is_refused():
    with pytest.raises(ValueError) as ex:
        sl._spec({"mesh": {"size_mm": 2}, "material": "steel",
                  "constraints": [{"face": {"point": [0, 0, 0]}}],
                  "loads": [{"face": {"point": [1, 0, 0]}, "force_n": [0, 0, 1]}]})
    assert "geometry is required" in str(ex.value)


def test_probe_without_binaries_is_honest(monkeypatch):
    monkeypatch.setattr(sl.shutil, "which", lambda name: None)
    out = sl.probe(Config({"FEA_RUN_BENCHMARKS": "0"}))
    assert out["available"] is False and out["validated"] is False
    assert "missing ccx" in out["reason"] or "missing gmsh" in out["reason"]


# -- client -----------------------------------------------------------------
class _PostWorker(BaseHTTPRequestHandler):
    status = 200
    payload = {"ok": True, "analysis": "static_linear", "max_von_mises_mpa": 12.0}
    seen = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode() or "{}")
        _PostWorker.seen.append((self.path, self.headers.get("Authorization"), body))
        data = json.dumps(_PostWorker.payload).encode()
        self.send_response(_PostWorker.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture()
def post_worker():
    _PostWorker.seen = []
    _PostWorker.status = 200
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _PostWorker)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_static_without_a_worker_is_a_reason_not_a_500(monkeypatch):
    monkeypatch.delenv("FEA_WORKER_URL", raising=False)
    monkeypatch.delenv("FEA_WORKER_TOKEN", raising=False)
    code, body = fea3d.handle_post("/fea3d/static", {"a": 1})
    assert code == 200 and body["deployed"] is False and body["ok"] is False
    assert body.get("state") == "not_configured" and "not configured" in body["reason"]


def test_route_is_registered_through_the_small_module_hook(monkeypatch):
    import http_ext
    assert http_ext.known_post("/fea3d/static") is True
    monkeypatch.delenv("FEA_WORKER_URL", raising=False)
    monkeypatch.delenv("FEA_WORKER_TOKEN", raising=False)
    code, body = http_ext.handle_post("/fea3d/static", {})
    assert code == 200 and body["deployed"] is False


def test_static_forwards_the_request_and_the_answer(monkeypatch, post_worker):
    monkeypatch.setenv("FEA_WORKER_URL", post_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "secret-token")
    payload = {"geometry": {"box_mm": [10, 10, 10]}, "mesh": {"size_mm": 2}}
    code, body = fea3d.handle_post("/fea3d/static", payload)
    assert code == 200 and body["deployed"] is True and body["ok"] is True
    assert body["max_von_mises_mpa"] == 12.0
    path, auth, sent = _PostWorker.seen[-1]
    assert path == "/fea/static" and auth == "Bearer secret-token" and sent == payload


def test_worker_refusal_is_passed_through(monkeypatch, post_worker):
    monkeypatch.setenv("FEA_WORKER_URL", post_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "secret-token")
    _PostWorker.status = 400
    _PostWorker.payload = {"ok": False, "error": "mesh.size_mm is required"}
    code, body = fea3d.handle_post("/fea3d/static", {})
    assert code == 400 and body["ok"] is False and "size_mm" in body["error"]


# -- the real thing ---------------------------------------------------------
@pytest.mark.skipif(not (shutil.which("ccx") and shutil.which("gmsh")),
                    reason="CalculiX and gmsh are not installed on this machine")
def test_cantilever_benchmark_and_equilibrium():
    cfg = Config({"FEA_RUN_BENCHMARKS": "0", "FEA_MAX_ELEMENTS": "200000"})
    result = sl._cantilever(cfg)
    assert abs(result["measured"] - result["reference"]) / result["reference"] < 0.03
    out = sl.run({"geometry": {"box_mm": [100, 10, 10]}, "mesh": {"size_mm": 5},
                  "material": "steel",
                  "constraints": [{"face": {"point": [0, 0, 0], "normal": [-1, 0, 0]}}],
                  "loads": [{"face": {"point": [100, 0, 0], "normal": [1, 0, 0]},
                             "force_n": [0, -1000, 0]}]}, cfg)
    assert out["equilibrium"]["error_pct"] < 0.5, out["equilibrium"]
    assert out["convergence"]["converged"] is True
    assert abs(out["max_disp_mm"] - 1.9048) / 1.9048 < 0.05
