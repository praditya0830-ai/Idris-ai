"""The design rules of 2 Dec 2026 in the repo, and the one limit they delete that was still in the code.

`specs/aturan-desain-idris.md` is the document that applies; `docs/DESIGN-RULES.md` says so. Rule 8 deletes the
90-second limit per AI call for design work: a design call has no total limit, only the 5-minute stall watchdog.
`call_provider(timeout=0)` already worked that way; `call_vision` did not, and both design vision calls (the visual
check after a build and the CAD review) still passed 90.0.
"""
import pathlib

import ai_budget
import cad_codegen
import design_check
import design_rules
import llm

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_the_rules_document_is_in_the_repo_and_is_the_one_that_applies():
    spec = ROOT / "specs" / "aturan-desain-idris.md"
    assert spec.is_file()
    text = spec.read_text(encoding="utf-8")
    assert "Putaran kerja" in text and "changed from given" in text      # rule 11 of 2 Dec
    assert "Tidak ada batas waktu desain" in text                       # rule 8
    assert "specs/aturan-desain-idris.md" in (design_rules.__doc__ or "")
    assert "Superseded on 2 Dec 2026" in (ROOT / "docs" / "DESIGN-RULES.md").read_text(encoding="utf-8")


def _allow(monkeypatch):
    monkeypatch.delenv(ai_budget.CALL_CAP_ENV, raising=False)
    monkeypatch.delenv(ai_budget.BUDGET_ENV, raising=False)
    ai_budget.reset()


def test_a_vision_call_with_timeout_zero_has_no_total_limit(monkeypatch):
    monkeypatch.setenv(llm.KEY_ENV["claude"], "test-key")
    monkeypatch.delenv(llm.STALL_ENV, raising=False)
    _allow(monkeypatch)
    seen = {}

    def fake_post(url, headers, body, timeout=25.0):
        seen["timeout"] = timeout
        return {"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn"}

    monkeypatch.setattr(llm, "_post_t", fake_post)
    llm.call_vision("claude", "s", "u", [{"mime": "image/png", "data": "ZmFrZQ=="}], 800, 0)
    assert seen["timeout"] == llm.stall_s() == 300.0          # silence, not a 90 s design limit


def test_the_visual_check_after_a_build_asks_for_no_limit(monkeypatch):
    seen = {}

    def fake_vision(provider, system, prompt, imgs, max_tokens=4000, timeout=90.0, thinking=None):
        seen["timeout"] = timeout
        return '{"ok": true, "defects": []}', "fake-model"

    monkeypatch.setattr(llm, "call_vision", fake_vision)
    # iso/top/front: the three views the worker renders (rule 11; `side` is not one of them)
    out = design_check.review({"title": "part", "feature_tree": []}, "a bracket", {"name": "Plate"},
                              [{"view": "iso", "data": "aGk="}, {"view": "top", "data": "aGk="},
                               {"view": "front", "data": "aGk="}])
    assert seen["timeout"] == 0
    assert out["state"] == "running"


def test_the_cad_review_asks_for_no_limit_either(monkeypatch):
    seen = {}

    def fake_vision(provider, system, text, imgs, max_tokens=4000, timeout=90.0, thinking=None):
        seen["timeout"] = timeout
        return '{"verdict": "ok", "critique": "fine"}', "fake-model"

    monkeypatch.setattr(llm, "call_vision", fake_vision)
    monkeypatch.setattr(cad_codegen, "vision_order", lambda: ["claude"])
    monkeypatch.setattr(cad_codegen, "clean_images",
                        lambda images: ([{"view": "iso", "mime": "image/png", "data": "aGk="}], []))
    cad_codegen.review("a bracket", {"title": "bracket", "code": "return { body };"},
                       [{"view": "iso", "png": "aGk="}])
    assert seen["timeout"] == 0
