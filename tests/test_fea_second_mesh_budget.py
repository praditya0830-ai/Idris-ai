"""Muse's retest of Studio 700e68c (31 Dec 2026): CalculiX live answered with voxel at 133.7 s. The worker ran its
second (convergence) mesh whenever the first solve took under a third of its own 240 s limit, while the solver waits
120 s for the whole answer. With the caller's budget in the payload the second mesh runs only when it fits."""
import types

import pytest

from fea_worker.config import Config
from fea_worker.solvers import static_linear as sl


def fake(monkeypatch, first_s, second_s=None):
    calls = []

    def solve(spec, size, cfg, workdir):
        calls.append(size)
        return types.SimpleNamespace(seconds=first_s if len(calls) == 1 else (second_s or first_s * 3),
                                     mesh=types.SimpleNamespace(tets=[0] * 100), order=2)

    monkeypatch.setattr(sl, "_spec", lambda payload: {"size_mm": 2.0, "convergence": True,
                                                      "budget_s": (payload.get("options") or {}).get("budget_s")})
    monkeypatch.setattr(sl, "_solve", solve)
    monkeypatch.setattr(sl, "_answer", lambda spec, first, second: {"convergence": {"converged": bool(second)},
                                                                    "second": second is not None})
    return calls


def test_a_second_mesh_that_does_not_fit_the_callers_budget_is_not_run(monkeypatch):
    calls = fake(monkeypatch, first_s=30.0)            # 30 s x 3.6 = 108 s more: over a 105 s budget
    out = sl.run({"options": {"budget_s": 105}}, Config({}))
    assert calls == [2.0], "only the first mesh"
    assert out["second"] is False and out["convergence"]["converged"] is None
    assert "second mesh was not run" in out["convergence"]["reason"] and out["convergence"]["budget_s"] == 105


def test_a_second_mesh_that_fits_still_runs(monkeypatch):
    calls = fake(monkeypatch, first_s=5.0)             # 18 s more: fits
    out = sl.run({"options": {"budget_s": 105}}, Config({}))
    assert calls == [2.0, pytest.approx(1.4)] and out["second"] is True


def test_without_a_budget_the_old_rule_holds(monkeypatch):
    calls = fake(monkeypatch, first_s=30.0)
    sl.run({}, Config({}))
    assert len(calls) == 2


def test_part_fea_sends_its_budget(monkeypatch):
    import copy
    import fea3d
    from ace_core import registry
    from solvers.part_fea import BOX_EX
    from tests.test_e1_fail_verdict import ANSWER
    seen = {}
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (seen.update(body=body) or (200, copy.deepcopy(ANSWER))))
    registry.run("fea_part_3d", {**BOX_EX, "engine": "calculix", "design_factor": 2.0})
    assert seen["body"]["options"]["budget_s"] == fea3d.RUN_TIMEOUT_S - 15
