"""Uji ulang 100 design (29 Dec 2026): Static Stress gave no answer for 300 s.

A CalculiX run that does not finish within FEA_RUN_TIMEOUT_S is reported by the client as "timeout" (not "waking"),
and the part check then answers with the voxel screening engine, saying why — a screening number, never a pass.
"""
import fea3d
import solvers  # noqa: F401
from solvers import part_fea
from solvers.part_fea import BOX_EX


def test_the_default_run_limit_is_under_the_studios_own():
    # 2 Jan 2027: raised 120 -> 180 s so the convergence mesh fits (Muse's box); intentional change. The Studio waits
    # 240 s for the whole run including a wake retry, so the limit stays at least 60 s under it.
    assert fea3d.RUN_TIMEOUT_S <= 180


def test_a_worker_that_runs_past_its_limit_gives_a_labelled_screening_answer(monkeypatch):
    monkeypatch.setattr(fea3d, "static_analysis",
                        lambda body: (200, {"ok": False, "deployed": False, "state": "timeout",
                                            "reason": fea3d.TIMEOUT.format(120)}))
    out = part_fea._run(dict(BOX_EX, element_size_mm=2.5, engine="calculix"), lambda *a, **k: None)
    o = out["outputs"]
    assert o["engine"] == "voxel" and o["screening"] is True
    assert "did not finish within 120 s" in o["screening_reason"]
    sf = [c for c in out["checks"] if c.name.startswith("part safety factor")][0]
    assert sf.status == "not_checked" and sf.passed is False


def test_a_waking_worker_still_asks_to_run_again(monkeypatch):
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (200, {"ok": False, "deployed": True, "state": "waking", "reason": fea3d.WAKING}))
    out = part_fea._run(dict(BOX_EX, element_size_mm=2.5, engine="calculix"), lambda *a, **k: None)
    assert out["ok"] is False and out["outputs"]["state"] == "waking"
