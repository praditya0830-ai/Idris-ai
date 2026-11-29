"""The chat has to hand a computable question to the bench, not to the CAD/library reader.

Found in a live end-to-end test: "berapa torsi baut M10 kelas 8.8?" was answered by the standard-parts
library (a screw with a length question) and the bench never ran, and a part question whose evidence block
was attached came back as HTTP 502 "the AI returned malformed data", because the structured requirements
reader was asked for JSON while the right answer was prose.
"""
import pathlib

import pytest

import llm


def test_engineering_evidence_goes_to_the_discussion_path(monkeypatch):
    seen = {}

    def fake_call(provider, system, user, max_tokens=500, timeout=None):
        seen["system"] = system
        seen["user"] = user
        return '{"intent": "discuss", "answer": "SF 1,49 pada pitting.", "actions": []}', "stub-model"

    monkeypatch.setattr(llm, "call_provider", fake_call)
    res = llm.interpret("claude", "kenapa pelat ini diperingatkan?",
                        context={"engineering": "ENGINEERING EVIDENCE ...\nREVIEW WALL_THIN ..."})
    assert seen["system"] == llm.DISCUSS_SYSTEM, "evidence must be discussed, not parsed as requirements"
    assert "ENGINEERING EVIDENCE" in seen["user"]
    assert res["answer"].startswith("SF 1,49")


def test_a_message_without_evidence_still_uses_the_requirements_reader(monkeypatch):
    """The first message of a gearbox design has no requirements yet, and it must still be read as one.

    Found live: "15 kW gearbox ratio 8" (the message that starts the gearbox flow) was answered by the
    general reader, so no power or ratio was ever read and the MVP gearbox flow broke.
    """
    seen = {}

    def fake_call(provider, system, user, max_tokens=500, timeout=None):
        seen["system"] = system
        return '{"intent": "other", "answer": "ok", "actions": []}', "stub-model"

    monkeypatch.setattr(llm, "call_provider", fake_call)
    llm.interpret("claude", "15 kW gearbox ratio 8")
    assert seen["system"] == llm.SYSTEM


@pytest.mark.parametrize("sentence", [
    "15 kW gearbox ratio 8",
    "gearbox 5 kW 1500 rpm",
    "design a speed reducer, 4 kW at 1450 rpm",
    "desain roda gigi reduksi 2 tingkat",
])
def test_a_sentence_that_names_a_gearbox_gets_the_gearbox_reader(monkeypatch, sentence):
    seen = {}

    def fake_call(provider, system, user, max_tokens=500, timeout=None):
        seen["system"] = system
        return '{"intent": "set_params", "params": {}, "answer": "ok"}', "stub-model"

    monkeypatch.setattr(llm, "call_provider", fake_call)
    llm.interpret("claude", sentence)
    assert seen["system"] == llm.SYSTEM, sentence


@pytest.mark.parametrize("sentence", [
    "design snow plow for pickup",
    "buatkan kursi lipat dari kayu",
    "add: replaceable cutting edge",
])
def test_a_message_about_another_object_keeps_the_general_reader(monkeypatch, sentence):
    """No gearbox is named, so power / RPM / ratio is never asked of a snow plow, a chair or a cutting edge."""
    seen = {}

    def fake_call(provider, system, user, max_tokens=500, timeout=None):
        seen["system"] = system
        return '{"intent": "other", "answer": "ok", "actions": []}', "stub-model"

    monkeypatch.setattr(llm, "call_provider", fake_call)
    llm.interpret("claude", sentence, context={"brief": {"object": "snow plow", "kind": "assembly"}})
    assert seen["system"] == llm.GENERAL_SYSTEM, sentence
    assert seen["system"] != llm.SYSTEM, sentence


def test_an_open_gearbox_still_uses_the_requirements_reader(monkeypatch):
    seen = {}

    def fake_call(provider, system, user, max_tokens=500, timeout=None):
        seen["system"] = system
        return '{"intent": "set_params", "params": {"gear_ratio": 8}, "answer": "ok"}', "stub-model"

    monkeypatch.setattr(llm, "call_provider", fake_call)
    res = llm.interpret("claude", "ratio 8", current={"power_kw": 15.0})
    assert seen["system"] == llm.SYSTEM
    assert res["params"]["gear_ratio"] == 8


def test_the_design_door_has_no_keyword_veto():
    """Arya's rules of 29 Nov 2026: no keyword rule may shut the design door.

    The old `_cad_door_wins` let the bench veto a design whenever the same sentence carried a load or a stress word,
    and needed a sheet-metal exception so a bracket could get through. Both are gone: the router reads the sentence.
    """
    src = pathlib.Path("main.py").read_text()
    assert "if _design_door_wins(cad_ctx, gear_ctx, is_prim, is_obj):" in src
    assert "_cad_door_wins" not in src
    assert "_sheet_request_wants_a_part" not in src
    assert "if not gear_ctx and not eng_ctx and is_prim:" in src


def test_a_design_is_built_even_when_the_sentence_carries_engineering_words():
    import main
    # the router read a part in the sentence; an engineering reading no longer deflects it
    assert main._design_door_wins(False, False, False, True) is True
    # nothing to build: the bench answers, and no part is made around the number
    assert main._design_door_wins(False, False, False, False) is False
    # a gearbox and a primitive have their own paths, not this door
    assert main._design_door_wins(False, True, False, True) is False
    assert main._design_door_wins(False, False, True, True) is False
    # an open CAD context (a follow-up on the part being built) always goes to CAD
    assert main._design_door_wins(True, True, True, False) is True


def test_the_chat_response_carries_the_review_the_model_saw():
    src = pathlib.Path("main.py").read_text()
    for key in ('"advice": eng.get("advice")', '"review": eng.get("review")',
                '"review_summary": eng.get("review_summary")'):
        assert key in src


def test_a_bolt_answer_quoting_the_preload_fraction_is_not_flagged():
    """Found live: a correct answer saying "75 % of proof load" was listed as unverified.

    75 % is an input of the bench (Shigley 8-11), so the gate has to know it.
    """
    from ai import engineer as ENG
    out = ENG.solve("berapa torsi baut M10 kelas 8.8")
    answer = ("Preload 26095.3 N at 75 % of proof load (600 MPa), torque 52.1905 N·m, "
              "stress area 57.9895 mm², d 10 mm, K 0.2")
    v = ENG.verify(answer, out)
    assert v["ok"] is True, v
