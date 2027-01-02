"""Muse's retest of Studio 700e68c (31 Dec 2026): CalculiX live answered with voxel at 133.7 s. The worker ran its
second (convergence) mesh whenever the first solve took under a third of its own 240 s limit, while the solver waits
120 s for the whole answer. With the caller's budget in the payload the second mesh runs only when it fits."""
import types

import pytest

from fea_worker.config import Config
from fea_worker.solvers import static_linear as sl


def fake(monkeypatch, first_s, second_s=None):
    calls = []

    # 2 Jan 2027: _solve takes timeout_s (the second mesh stops at the caller's budget); intentional signature change
    def solve(spec, size, cfg, workdir, keep_surface=True, timeout_s=None):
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


def _solved(max_vm, p995, disp):
    return types.SimpleNamespace(max_vm_mpa=max_vm, p995_vm_mpa=p995, max_disp_mm=disp, size_mm=2.0,
                                 mesh=types.SimpleNamespace(tets=[0] * 10))


def test_a_singular_peak_does_not_keep_a_converged_result_screening():
    """Muse 31 Dec (147aea5): the peak moved > 5 % between meshes, so a CalculiX answer stayed screening. The decision
    is now on displacement + 99.5 % von Mises (the voxel engine's rule); the peak's change is still reported."""
    c = sl._convergence(_solved(48.7, 30.0, 0.0100), _solved(56.0, 30.6, 0.0101))   # peak +15 %, p99.5 +2 %, disp +1 %
    assert c["converged"] is True and c["peak_converged"] is False and c["delta_stress_pct"] > 5
    assert "singularity" in c["peak_note"]


def test_a_moving_99_5_percent_still_keeps_it_screening():
    c = sl._convergence(_solved(48.7, 30.0, 0.0100), _solved(50.0, 33.0, 0.0101))   # p99.5 +10 %
    assert c["converged"] is False


def test_a_moving_displacement_still_keeps_it_screening():
    c = sl._convergence(_solved(48.7, 30.0, 0.0100), _solved(49.0, 30.1, 0.0110))   # disp +10 %
    assert c["converged"] is False


def test_a_second_mesh_that_runs_past_the_budget_is_stopped_and_the_first_answer_kept(monkeypatch):
    """2 Jan 2027: the estimate fitted, the real second solve did not - the first-mesh answer comes back, labelled."""
    import subprocess
    calls = []

    def solve(spec, size, cfg, workdir, keep_surface=True, timeout_s=None):
        calls.append((size, timeout_s))
        if len(calls) == 2:
            raise subprocess.TimeoutExpired("ccx", timeout_s)
        return types.SimpleNamespace(seconds=5.0, mesh=types.SimpleNamespace(tets=[0] * 100), order=2)

    monkeypatch.setattr(sl, "_spec", lambda payload: {"size_mm": 2.0, "convergence": True, "budget_s": 105.0})
    monkeypatch.setattr(sl, "_solve", solve)
    monkeypatch.setattr(sl, "_answer", lambda spec, first, second: {"convergence": {"converged": bool(second)},
                                                                    "second": second is not None})
    out = sl.run({}, Config({}))
    assert len(calls) == 2 and calls[1][1] is not None and calls[1][1] <= 105.0
    assert out["second"] is False and out["convergence"]["converged"] is None
    assert "stopped at the caller's budget" in out["convergence"]["reason"]
