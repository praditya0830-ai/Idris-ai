"""Part 1 of 10 Dec 2026: the worker's own mesh travels with the variant, so the Studio draws what was measured.

The Studio used to rebuild a server recipe with its own old executor: the viewport stayed empty ("Empty design") and
the numbers on screen were not the ones the judge used. The worker now answers `mesh` (binary STL) when the build asks
for it, and the variant row keeps it with the bounds the worker measured.

What this test holds:

  1. the solver asks the worker for the mesh by default (IDRIS_BUILD_MESH, off with 0);
  2. the client sends `mesh: true`, and the worker's answer is not dropped on the way;
  3. the variant row and the job result carry `mesh` and `bbox` next to the measurements.
"""
from __future__ import annotations

import json
import pathlib

import cad_worker_client
import design_gate
import design_pipeline

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]

MESH = {"format": "stl", "b64": "AAAA", "triangles": 12, "bytes": 84 + 12 * 50}
RECIPE = {"approach": "bracket", "steps": [{"id": "s1", "type": "sketch", "p": {"shape": "rect", "w": 40, "h": 3}},
                                           {"id": "s2", "type": "push", "p": {"depth": 60}}],
          "material": "steel", "assumed": []}


def test_the_solver_asks_for_the_mesh_by_default(monkeypatch):
    seen = {}

    def fake_build(steps, **kw):
        seen.update(kw)
        return {"state": "ok"}

    monkeypatch.delenv("IDRIS_BUILD_MESH", raising=False)
    monkeypatch.setattr(cad_worker_client, "build", fake_build)
    design_pipeline.default_build([{"id": "s1", "type": "sketch", "p": {}}], None, ["iso"])
    assert seen.get("mesh") is True

    seen.clear()
    monkeypatch.setenv("IDRIS_BUILD_MESH", "0")
    design_pipeline.default_build([{"id": "s1", "type": "sketch", "p": {}}], None, ["iso"])
    assert seen.get("mesh") is False


def test_the_client_sends_mesh_true_and_keeps_the_workers_answer(monkeypatch):
    seen = {}

    def fake_call(path, body=None, **kw):
        seen["path"], seen["body"] = path, body
        return {"state": "ok", "volume": 10, "mesh": MESH, "bounds": [[0, 0, 0], [1, 1, 1]]}

    monkeypatch.setattr(cad_worker_client, "_call", fake_call)
    got = cad_worker_client.build([{"id": "s1", "type": "sketch", "p": {}}], mesh=True)
    assert seen["path"] == "/build" and seen["body"]["mesh"] is True
    assert got["mesh"]["format"] == "stl"


def test_the_variant_row_and_the_job_carry_that_mesh(monkeypatch):
    measured = {"state": "ok", "volume": 1234.5, "bounds": [[0, 0, 0], [40, 3, 60]],
                "mesh": MESH, "png": {"iso": "x"}}

    def run(brief, **kw):
        return {"state": "done", "contract": {"state": "locked", "items": []}, "rounds": 1, "feed": [],
                "recipe": dict(RECIPE), "measured": measured,
                "result": {"done": True, "items": [], "failed": [], "unchecked": []},
                "views": None, "code_path": False}

    monkeypatch.setattr(design_pipeline, "run", run)
    got = design_gate.run_job(BRIEF, ask_read=lambda s, u: json.dumps(ANSWER), ask_recipe=lambda p: dict(RECIPE))
    row = got["variants"][0]
    assert row["mesh"] == MESH, row.get("mesh")
    assert row["bbox"] == measured["bounds"]
    assert row["cad"]["mesh"] == MESH
    assert got["state"] == "done" and got["one_status"]["built"] == 1
