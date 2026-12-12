"""P1-P7 of 12 Dec 2026: the three briefs the 11 Dec live run left red, fixed and proved.

Every fix is checked on the rule it changed (a small input, a stated output). The recorded live briefs are replayed
by `tests/test_e2e_real_kernel_7.py`, whose fixtures now expect what this code really produces. Nothing in this file
calls a model or a worker, so it runs in the plain suite.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import ai_budget
import contract_assumed
import contract_check
import design_pipeline
import keyways
import llm
import read_contract
import recipe_from_claude as rfc

ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _clean_budget():
    ai_budget.reset()
    yield
    ai_budget.reset()


# ------------------------------------------------------------------ P1: the process word lived in `quote`
def test_the_contract_s_word_is_copied_from_quote_when_value_is_empty():
    """k6's process row is {quote: "CNC", value: null}: reading only `value` copied nothing at all."""
    contract = {"items": [{"id": "pr1", "kind": "process", "quote": "CNC", "value": None, "unit": None}]}
    kept = rfc.with_contract_words({"steps": [], "process": "machining"}, contract)
    assert kept["process"] == "machining", "a word the writer chose is not overwritten"
    filled = rfc.with_contract_words({"steps": []}, contract)
    assert filled["process"] == "CNC", "an absent process takes the contract's own word, quote included"


def test_a_process_row_with_no_value_passes_on_the_recipe_s_own_word():
    row = contract_check._row({"id": "pr1", "kind": "process", "quote": "CNC", "value": None})
    item = {"id": "pr1", "kind": "process", "quote": "CNC", "value": None}
    got = contract_check._process(row, item, {"process": "CNC machining"})
    assert got["state"] == "pass" and "sesuai resep" in got["how"], got


# ------------------------------------------------------------------ P2: a keyway written on two rows
def _shaft_contract():
    return {"items": [{"id": "d1", "kind": "dimension", "quote": "2 inch diameter", "target": "shaft",
                       "value": 2, "unit": "in", "value_mm": 50.8}]}


def _keyway(value, name="keyway width"):
    return {"id": f"a{value}", "kind": "dimension", "quote_or_name": name, "value": value, "unit": "mm",
            "why": "the brief states no keyway size", "source": "ANSI B17.1"}


def test_two_assumed_rows_of_one_keyway_are_one_keyway():
    """k2 wrote 12.7 and 6.35 on two rows; each row alone was rejected, though both are the table's own numbers."""
    merged, rejected = contract_assumed.merge(_shaft_contract(),
                                              {"assumed": [_keyway(12.7), _keyway(6.35, "keyway depth")]})
    assert rejected == [], rejected
    rows = merged["assumed_rows"]
    assert len(rows) == 2 and all(r["kind"] == "feature" and r["value"] == "keyway" for r in rows)
    assert all("ANSI B17.1" in str(r["assumed_source"]) for r in rows), rows


def test_the_keyseat_depth_of_the_key_the_standard_gives_is_accepted():
    """K1 of 12 Dec 2026: a 2 in shaft takes a 1/2 x 1/2 in key, keyseat 1/4 in = 6.35 mm, not 3.175 mm."""
    got = keyways.match([12.7, 6.35], 50.8, 2.0)
    assert got["ok"], got
    assert keyways.match([12.7, 3.175], 50.8, 2.0)["ok"] is False


def test_a_keyway_off_the_table_is_still_refused_with_the_row_it_should_have_used():
    merged, rejected = contract_assumed.merge(_shaft_contract(),
                                              {"assumed": [_keyway(10.0), _keyway(6.35, "keyway depth")]})
    assert merged.get("assumed_rows") == [] and len(rejected) == 2, rejected
    assert "ANSI B17.1" in rejected[0]["why"] and "12.7" in rejected[0]["why"], rejected[0]


# ------------------------------------------------------------------ P3: a report sentence and "editable"
ENCLOSURE = ("Create an editable 3-axis CNC mechanical enclosure, 80 x 50 x 30 mm. "
             "Report which dimensions were modeled and whether DFM or FEA ran.")


def _enclosure_contract():
    items = [
        {"id": "d1", "kind": "dimension", "quote": "80 x 50 x 30 mm", "value": 80, "unit": "mm"},
        {"id": "f1", "kind": "feature", "quote": "editable 3-axis CNC mechanical enclosure", "value": None},
        {"id": "r1", "kind": "feature",
         "quote": "Report which dimensions were modeled and whether DFM or FEA ran", "value": None},
    ]
    return read_contract.build(ENCLOSURE, items)


def test_a_report_sentence_is_a_report_and_editable_is_a_property_of_the_output():
    contract = _enclosure_contract()
    kinds = {i["id"]: i["kind"] for i in contract["items"]}
    assert kinds["r1"] == "report", kinds
    assert kinds["f1"] == "output", kinds
    report = next(i for i in contract["items"] if i["id"] == "r1")
    assert report["state"] == "reported"


def test_a_report_row_is_shown_and_never_decides_done():
    measured = {"bounds": [[0, 0, 0], [80, 50, 30]]}
    result = contract_check.check(_enclosure_contract(), measured, {"steps": [{"type": "extrude"}]})
    row = next(r for r in result["items"] if r["id"] == "r1")
    assert row["state"] == "reported" and row["counted"] is False, row
    assert result["done"] is True, result["items"]


def test_editable_passes_when_the_variant_carries_a_feature_tree():
    measured = {"bounds": [[0, 0, 0], [80, 50, 30]]}
    with_tree = contract_check.check(_enclosure_contract(), measured, {"steps": [{"type": "extrude"}]})
    assert next(r for r in with_tree["items"] if r["id"] == "f1")["state"] == "pass"
    without = contract_check.check(_enclosure_contract(), measured, {"steps": []})
    assert next(r for r in without["items"] if r["id"] == "f1")["state"] == "fail"
    assert without["done"] is False


# ------------------------------------------------------------------ P4: `satisfies: [a1]`
def test_a_step_may_name_the_recipe_s_own_assumed_row():
    """s2 round 2 named `a1` in `satisfies` and was refused: the rows are merged before the recipe is judged."""
    contract = {"items": [{"id": "d1", "kind": "dimension", "quote": "80 mm", "value": 80, "unit": "mm",
                           "value_mm": 80.0}]}
    recipe = {"steps": [{"id": "s1", "type": "extrude", "satisfies": ["d1", "a1"], "p": {"depth": 80}}],
              "assumed": [{"id": "a1", "kind": "dimension", "quote_or_name": "pelat tebal", "value": 5,
                           "unit": "mm", "why": "not stated", "source": "designer choice"}]}
    merged, rejected = contract_assumed.merge(contract, recipe)
    assert rejected == []
    verdict = rfc.validate(recipe, merged, ["extrude"], assumed=recipe["assumed"])
    assert verdict["state"] == "ok", verdict.get("why")
    assert verdict["unsatisfied"] == [], verdict


# ------------------------------------------------------------------ P5: stop instead of twelve rounds
def _box_build(_steps, _params=None, _views=None):
    return {"state": "ok", "bounds": [[0, 0, 0], [80, 50, 30]], "volume": 120000.0, "planes": [], "holes": []}


def test_the_same_refusal_twice_stops_the_brief_before_the_escalated_model():
    asked = []

    def writer(payload):
        asked.append(payload.get("round"))
        return {"steps": []}

    out = design_pipeline._run_part({"items": []}, ask_recipe=writer, build=_box_build,
                                    capabilities=["extrude"], rounds=12)
    assert out["rounds"] == 2, out
    assert out.get("not_fixable") is True
    assert out["error"].startswith("the recipe cannot fix this:"), out["error"]
    assert "the recipe has no steps" in out["error"]
    assert not [e for e in out.get("feed") or [] if e.get("state") == "escalated"], \
        "the escalated model is not asked for something a recipe cannot fix"
    assert asked == [1, 2], asked


def test_a_brief_whose_only_open_items_have_no_checker_stops_at_the_first_round():
    contract = {"items": [{"id": "d1", "kind": "dimension", "quote": "80 mm", "value": 80, "unit": "mm",
                           "value_mm": 80.0},
                          {"id": "f1", "kind": "feature", "quote": "an editable output", "value": None,
                           "state": "not_checked", "reason": "no checker matches this item"}]}
    recipe = {"steps": [{"id": "s1", "type": "extrude", "satisfies": ["d1", "f1"], "p": {"depth": 80}}]}
    out = design_pipeline._run_part(contract, ask_recipe=lambda payload: recipe, build=_box_build,
                                    capabilities=["extrude"], rounds=12)
    assert out["rounds"] == 1, out
    assert out.get("not_fixable") is True and "cannot fix this" in out["error"], out["error"]


# ------------------------------------------------------------------ P6: the money is counted right
def test_a_model_is_priced_at_its_own_rate_not_its_provider_s_tier():
    assert ai_budget.price_for("claude", "claude-sonnet-5-5") == (2.00, 10.00)
    assert ai_budget.price_for("claude", "claude-opus-5-5") == (4.00, 20.00)
    assert ai_budget.price_for("claude", "claude-haiku-5-5") == (0.10, 0.50)
    assert ai_budget.price_for("claude", "claude-sonnet-5-5-20260101") == (2.00, 10.00)
    assert "anthropic" in ai_budget.MODEL_PRICE_NOTE.lower() and "2026-12-12" in ai_budget.MODEL_PRICE_NOTE


def test_a_streamed_reply_s_prices_are_recorded_from_its_own_usage(monkeypatch):
    """P6: the streaming path sent `usage` nowhere, so a whole brief was counted as $0.00."""
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 1000, "output_tokens": 1}}},
        {"type": "content_block_start", "content_block": {"type": "text"}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "{\"a\": 1}"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 500}},
    ]
    body = b"".join(f"data: {json.dumps(e)}\n".encode() for e in events) + b"data: [DONE]\n"

    class Fake:
        def __enter__(self):
            return iter(body.splitlines(keepends=True))

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda req, timeout: Fake())
    text = llm._claude_stream("https://api.anthropic.com/v1/messages", {}, {"model": "claude-sonnet-5-5"},
                              5.0, "claude", "claude-sonnet-5-5")
    assert text == "{\"a\": 1}"
    usage = ai_budget.usage()
    assert usage["tokens_today"] == {"input": 1000, "output": 500}, usage["tokens_today"]
    assert usage["estimated_cost_usd_today"] == pytest.approx(1000 * 2 / 1e6 + 500 * 10 / 1e6, abs=1e-9)


def test_the_per_brief_budget_stops_the_brief(monkeypatch):
    monkeypatch.setenv("IDRIS_DESIGN_BRIEF_BUDGET_USD", "0.001")
    asked = []

    def writer(payload):
        asked.append(payload.get("round"))
        return {"steps": []}

    ai_budget.begin_brief()
    ai_budget.record("https://api.anthropic.com/v1/messages", {"model": "claude-opus-5-5"},
                     {"usage": {"input_tokens": 1000, "output_tokens": 0}})
    out = design_pipeline._run_part({"items": []}, ask_recipe=writer, build=_box_build,
                                    capabilities=["extrude"], rounds=12)
    assert out["state"] == "ai_budget_reached", out
    assert asked == [], "no model is asked once the brief's own budget is spent"
    assert "0.00" in out["error"] or "$" in out["error"], out["error"]


# ------------------------------------------------------------------ P7: no part store in the repo
def test_the_part_store_is_gitignored_and_not_in_the_checkout():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "rounds_data/assembly_parts/" in ignored, "the part store must be gitignored"
    assert not list((ROOT / "rounds_data").glob("assembly_parts/*.jsonl")), \
        "a test run left its parts in the checkout"
