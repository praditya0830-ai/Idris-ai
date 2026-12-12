"""K6 (7 Dec 2026): the hard design model, and only after the judge has rejected the same part twice.

The instruction: "Semua panggilan Claude memakai `IDRIS_DESIGN_MODEL` (default `claude-sonnet-5-5`), termasuk
ringkasan dan label. Naik ke `IDRIS_DESIGN_MODEL_HARD` (default `claude-opus-5-5`) setelah hakim menolak 2 kali pada
part yang sama, dan dicatat di feed." Haiku is not used at all.
"""
from __future__ import annotations

import json

import design_pipeline
import llm

BRIEF = "plate 120 x 80 x 6 mm aluminium"
CONTRACT = {"state": "locked", "conflicts": [], "items": [
    {"id": "d1", "kind": "dimension", "quote": "120 mm", "value": 120.0, "value_mm": 120.0, "label": "given"}]}


def test_the_design_model_is_the_sonnet_default_and_the_hard_model_is_the_escalation(monkeypatch):
    monkeypatch.delenv("IDRIS_DESIGN_MODEL", raising=False)
    monkeypatch.delenv("IDRIS_DESIGN_MODEL_HARD", raising=False)
    assert llm.design_model("claude") == "claude-sonnet-5-5"
    assert llm.design_model("claude", hard=True) == "claude-opus-5-5"


def test_the_hard_model_can_be_chosen_by_its_own_setting(monkeypatch):
    monkeypatch.setenv("IDRIS_DESIGN_MODEL_HARD", "claude-opus-9-9")
    assert llm.design_model("claude", hard=True) == "claude-opus-9-9"
    monkeypatch.setenv("IDRIS_DESIGN_MODEL", "claude-sonnet-9-9")
    assert llm.design_model("claude") == "claude-sonnet-9-9"


def test_haiku_is_never_a_design_model(monkeypatch):
    monkeypatch.delenv("IDRIS_DESIGN_MODEL", raising=False)
    monkeypatch.delenv("IDRIS_DESIGN_MODEL_HARD", raising=False)
    assert "haiku" not in llm.design_model("claude")
    assert "haiku" not in llm.design_model("claude", hard=True)


def _refused_differently_then_ok(tdp, payload: dict) -> dict:
    """Two refusals with two different reasons, then a recipe.

    P5 of 12 Dec 2026 stops a job at the second *identical* refusal (that is not fixable by asking again), so the
    escalation this file is about needs two refusals the writer can tell apart: round 1 has no steps at all, round 2
    names an id that is not in the contract.
    """
    rnd = payload.get("round") or 0
    if rnd == 1:
        return {"steps": []}
    if rnd == 2:
        recipe = tdp.a_recipe(["d1"], rnd)
        recipe["steps"][0]["satisfies"] = ["d99"]
        return recipe
    return tdp.a_recipe(["d1"], rnd)


def test_the_writer_is_swapped_to_the_hard_model_on_the_third_round(monkeypatch):
    """Two rejected rounds on the same part -> round 3 is written by the hard model, and the feed says so."""
    import tests.test_design_pipeline as tdp

    seen = []

    def factory(provider=None, hard=False):
        def ask(payload):
            seen.append(("hard" if hard else "normal", payload.get("round")))
            return _refused_differently_then_ok(tdp, payload)
        ask.default = True
        ask.hard = bool(hard)
        return ask

    monkeypatch.setattr(design_pipeline, "default_ask_recipe", factory)
    monkeypatch.setattr(design_pipeline.read_contract, "read",
                        lambda *a, **k: {"state": "locked", "contract": json.loads(json.dumps(CONTRACT)), "calls": 1})
    out = design_pipeline.run(BRIEF, build=tdp.FakeBuild([tdp.K1_L]), rounds=4)

    assert [w for w, _ in seen[:3]] == ["normal", "normal", "hard"], seen
    escalated = [e for e in out["feed"] if str(e.get("state")) == "escalated"]
    assert escalated and int(escalated[0].get("round") or 0) == 3, out["feed"]
    assert "opus" in str(escalated[0].get("model")) or "hard" in str(escalated[0].get("model")).lower()


def test_a_writer_a_test_injected_is_never_swapped(monkeypatch):
    """The escalation is the pipeline's own writer's business; a test double keeps answering."""
    import tests.test_design_pipeline as tdp

    seen = []

    def ask(payload):
        seen.append(payload.get("round"))
        return _refused_differently_then_ok(tdp, payload)

    monkeypatch.setattr(design_pipeline.read_contract, "read",
                        lambda *a, **k: {"state": "locked", "contract": json.loads(json.dumps(CONTRACT)), "calls": 1})
    design_pipeline.run(BRIEF, ask_recipe=ask, build=tdp.FakeBuild([tdp.K1_L]), rounds=4)
    assert seen[:3] == [1, 2, 3]
