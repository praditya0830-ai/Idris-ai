"""Uji-100 brief 51 (22 Dec 2026, Tim solver): a pressure load on a part.

Before: `fea_calculix.payload` read every load as force_N and defaulted a missing one to [0, 0, 0], so a pressure load
was solved as no load at all (and could pass). Now:
- a load with pressure_MPa goes to the CalculiX worker as {"face", "pressure_mpa"} (*DLOAD, positive into the surface);
  the worker's own pressure benchmark is in tests/test_fea_benchmarks.py;
- a load with neither force_N nor pressure_MPa, or with both, is refused by name;
- the voxel screening engine refuses a pressure load by name (its faces are stair-stepped) and never turns it into 0 N;
- the answer echoes the pressure it was given.
No worker runs here: the worker's answer is the recorded shape used in test_part_check_calculix.py.
"""
import pytest

import fea3d
import fea_calculix
import solvers  # noqa: F401
from ace_core import registry
from physics import part_fea as pf
from solvers.part_fea import BOX_EX
from tests.test_part_check_calculix import ANSWER

TOP = {"plane": "y", "side": "max"}


def _with_load(load):
    return dict(BOX_EX, material="steel", loads=[dict(load, where=TOP)])


def test_a_pressure_load_reaches_the_worker_as_a_pressure_on_its_face():
    body = fea_calculix.payload(_with_load({"pressure_MPa": 0.5}))
    ld = body["loads"][0]
    assert ld == {"face": ld["face"], "pressure_mpa": 0.5}
    assert "force_n" not in ld
    assert ld["face"]["normal"] == [0.0, 1.0, 0.0]          # the top face, outward


def test_the_lowercase_key_is_the_same_load():
    assert fea_calculix.payload(_with_load({"pressure_mpa": 0.5}))["loads"][0]["pressure_mpa"] == 0.5


@pytest.mark.parametrize("load, words", [
    ({}, "needs force_N"),
    ({"force_N": [0, -10, 0], "pressure_MPa": 0.5}, "not both"),
    ({"pressure_MPa": 0}, "non-zero"),
    ({"pressure_MPa": float("nan")}, "non-zero"),
])
def test_a_load_that_is_not_one_force_or_one_pressure_is_refused(load, words):
    with pytest.raises(ValueError) as err:
        fea_calculix.payload(_with_load(load))
    assert words in str(err.value)


def test_the_voxel_engine_refuses_a_pressure_by_name_and_never_solves_it_as_zero():
    with pytest.raises(ValueError) as err:
        pf.run(_with_load({"pressure_MPa": 0.5}), lambda *a: None)
    assert "pressure load is not supported by the voxel screening engine" in str(err.value)


def test_a_worker_that_does_not_answer_gives_the_named_refusal_not_a_zero_load_result(monkeypatch):
    monkeypatch.setattr(fea3d, "static_analysis", lambda body: (503, {"ok": False, "deployed": False, "reason": "FEA_WORKER_URL is not set"}))
    out = registry.run("fea_part_3d", _with_load({"pressure_MPa": 0.5}))
    text = " ".join(out.get("errors") or []) + " " + str(out.get("error") or "")
    assert out.get("ok") is False, out
    assert "pressure load is not supported by the voxel screening engine" in text
    assert "FEA_WORKER_URL is not set" in text


def test_the_answer_echoes_the_pressure_it_was_solved_with(monkeypatch):
    sent = {}
    def fake(body):
        sent["body"] = body
        return 200, dict(ANSWER)
    monkeypatch.setattr(fea3d, "static_analysis", fake)
    out = registry.run("fea_part_3d", _with_load({"pressure_MPa": 0.5}))
    assert sent["body"]["loads"][0]["pressure_mpa"] == 0.5
    applied = (out.get("outputs") or {}).get("applied_loads")
    assert applied and applied[0]["pressure_MPa"] == 0.5 and "force_N" not in applied[0], out


def test_a_force_load_is_unchanged():
    body = fea_calculix.payload(dict(BOX_EX, material="steel"))
    assert body["loads"][0]["force_n"] == [0.0, -1000.0, 0.0]
