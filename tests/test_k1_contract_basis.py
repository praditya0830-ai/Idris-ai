"""K1 of 19 Dec 2026 (Tim solver, N1 client-measured trust label): the /v1/judge
verdict summary carries `contract_basis`.

"client_measured" when the contract rows were judged from the client's
`measured` (J2), "server_built" when the server built the recipe and measured
it itself, "none" when no measurement judged the rows. The label is trust
provenance only: it never changes pass/fail, so a pass resting on numbers the
client supplied cannot read as server-verified.
"""
from __future__ import annotations

import copy

import agent_ext
import design_pipeline
from tests.test_j2_judge_measured import FLANGE, _flange_measured, _flange_recipe, _judge

# A brain recipe (satisfies contract ids) for the server-build path.
SERVER_RECIPE = {"material": "aluminium", "steps": [
    {"id": "s1", "type": "sketch", "satisfies": ["shape", "outer_diameter"],
     "p": {"shape": "circle", "d": 110, "at": [0, 0]}},
    {"id": "s2", "type": "push", "satisfies": ["thickness"], "p": {"depth": 8}},
    {"id": "s3", "type": "pattern", "satisfies": ["hole_count", "hole_size", "pcd"],
     "p": {"d": 6.6, "count": 8, "kind": "circle", "pcd": 95, "at": [0, 0],
           "thru": True, "depth": 8}}],
    "derived": [{"value": 6.6, "why": "ISO 273 medium clearance for M6"}]}


def _basis(resp):
    """The label at every summary level a reader already looks at."""
    data = resp["data"]
    levels = [data["contract_basis"], data["summary"]["contract_basis"],
              data["result"]["contract_basis"],
              data["result"]["summary"]["contract_basis"],
              data["contract"]["check"]["contract_basis"]]
    assert len(set(levels)) == 1, levels
    return levels[0]


def test_client_measured_basis_pass_and_fail():
    good = _judge(FLANGE, _flange_recipe(8, 6.6, 95), _flange_measured(8, 6.6, 95))
    assert good["status"] == "pass"
    assert _basis(good) == "client_measured"
    assert good["data"]["summary"]["verdict"] == "pass"
    # The label does not soften a wrong part: same basis, still fail.
    bad = _judge(FLANGE, _flange_recipe(6, 8, 95), _flange_measured(6, 8, 95))
    assert bad["status"] == "fail"
    assert _basis(bad) == "client_measured"


def test_server_built_basis(monkeypatch):
    measured = _flange_measured(8, 6.6, 95)
    measured["state"] = "ok"
    monkeypatch.setattr(design_pipeline, "default_build",
                        lambda steps, sections=None, render=None, dfm=None: copy.deepcopy(measured))
    resp = _judge(FLANGE, copy.deepcopy(SERVER_RECIPE))
    assert resp["status"] == "pass", resp["data"]["items"]
    assert _basis(resp) == "server_built"
    assert "measured_source" not in resp["data"]


def test_none_basis_when_no_measurement(monkeypatch):
    monkeypatch.setattr(design_pipeline, "default_build",
                        lambda steps, sections=None, render=None, dfm=None: {
                            "state": "failed", "error": "worker unreachable"})
    resp = _judge(FLANGE, copy.deepcopy(SERVER_RECIPE))
    assert resp["status"] != "pass"
    assert _basis(resp) == "none"


def test_none_basis_on_refused_call():
    code, resp = agent_ext.handle_post("/v1/judge", {
        "contract": copy.deepcopy(FLANGE), "recipe": _flange_recipe(8, 6.6, 95),
        "rounds": 1, "measured": {"bounds": [[0, 0], [1, 1]]}})
    assert code == 400 and resp["status"] == "fail"
    assert resp["data"]["contract_basis"] == "none"
    assert resp["data"]["summary"] == {"verdict": "fail", "contract_basis": "none"}
