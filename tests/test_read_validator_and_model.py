"""K4, K6 and K7 of the order of 6 Dec 2026.

K4: the Read validator keeps `quote` an exact substring of the brief, but a `shape`/`feature` item's `value` may
be the canonical term the geometry check uses ("braket L" -> "L bracket"). For dimension/count/position the number
in `value` must still be written in the quote. A shape with `value: null` is asked again (twice at most); if it is
still empty the item stays in the contract as `not_checked`, and the Read does not fail as a whole.

K6: design work (Read, recipe, design rounds) asks `claude-sonnet-5-5` by default, through `IDRIS_DESIGN_MODEL`.

K7: the fixture recorder counts every call it makes in `ai_budget`, so the cost of re-recording is a measured
number and not a guess.
"""
from __future__ import annotations

import json
import pathlib

import ai_budget
import contract_check
import llm
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEFS = ROOT / "fixtures" / "briefs"
READS = ROOT / "fixtures" / "claude_read"


def brief(name: str) -> str:
    return (BRIEFS / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")


def answer(name: str) -> dict:
    return json.loads((READS / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))["answer"]


def _copy(ans: dict) -> dict:
    return json.loads(json.dumps(ans))


# ---------------------------------------------------------------- K4: the value may be canonical
def test_a_canonical_shape_value_locks_with_an_exact_quote():
    """The recorded k1 read, with `s1` written as "L bracket" instead of "L": the brief says "braket L"."""
    ans = _copy(answer("k1"))
    for item in ans["items"]:
        if item["id"] == "s1":
            item["value"] = "L bracket"
    contract = read_contract.build(brief("k1"), ans["items"], ans.get("ignored") or [])
    assert contract["state"] == "locked", contract.get("errors")
    s1 = next(i for i in contract["items"] if i["id"] == "s1")
    assert s1["value"] == "L bracket" and s1["quote"] == "braket L"


def test_a_false_quote_is_still_rejected():
    ans = _copy(answer("k1"))
    for item in ans["items"]:
        if item["id"] == "s1":
            item["quote"] = "braket-L"          # not a substring of the brief
    contract = read_contract.build(brief("k1"), ans["items"], ans.get("ignored") or [])
    assert contract["state"] == "rejected"
    assert any("not a substring" in r["why"] for r in contract["errors"]["rejected"])


def test_a_dimension_value_must_still_be_written_in_its_quote():
    ans = _copy(answer("k1"))
    for item in ans["items"]:
        if item["id"] == "d2":
            item["quote"] = "tinggi"            # the number 60 is not in this quote
    contract = read_contract.build(brief("k1"), ans["items"], ans.get("ignored") or [])
    assert contract["state"] == "rejected"
    assert any("does not appear in its quote" in r["why"] for r in contract["errors"]["rejected"])


def test_canonical_value_does_not_let_a_shape_the_brief_does_not_state_through():
    """A canonical shape is only accepted when the brief's own words name that shape."""
    assert read_contract.canonical_shape("L bracket") == "L bracket"
    assert not read_contract._canonical_shape_ok("U channel", "braket L dari pelat baja 3 mm")


# ---------------------------------------------------------------- K4: a shape with no value
def test_a_shape_with_no_value_is_checked_from_its_quote_not_asked_again():
    """A.1 of 11 Dec 2026: the item's quote is what the judge reads, so an empty `value` is not a reason to ask."""
    only = _copy(answer("k1"))
    for item in only["items"]:
        if item["id"] == "s1":
            item["value"] = None
    prompts = []

    def ask1(system, user):
        prompts.append(user)
        return json.dumps(only)

    got1 = read_contract.read(brief("k1"), ask=ask1, max_calls=2)
    assert got1["state"] == "locked"
    assert len(prompts) == 1, "the reader is asked again for a shape its own quote already describes"
    s1 = next(i for i in got1["contract"]["items"] if i["id"] == "s1")
    assert s1.get("checked_from_quote") is True
    assert not s1.get("needs_value") and s1.get("state") != "not_checked"


def test_a_shape_that_keeps_no_value_is_measured_from_its_words():
    """G2 of 11 Dec 2026: the result is the same whether Claude filled `value` or not."""
    for with_value in (None, "L bracket"):
        ans = _copy(answer("k1"))
        for item in ans["items"]:
            if item["id"] == "s1":
                item["value"] = with_value
        calls = []

        def ask(system, user):
            calls.append(user)
            return json.dumps(ans)

        got = read_contract.read(brief("k1"), ask=ask, max_calls=2)
        assert got["state"] == "locked", got.get("error")
        assert len(calls) == 1, "the reader must not be asked twice for this"
        contract = got["contract"]
        assert contract["unread_shapes"] == []
        s1 = next(i for i in contract["items"] if i["id"] == "s1")
        assert s1.get("state") != "not_checked"
        check = contract_check.check(contract, {"bounds": [[0, 0, 0], [60, 40, 3]]}, {"material": "steel"})
        row = next(r for r in check["items"] if r["id"] == "s1")
        # the L branch runs either way: no measured 90-degree pair on a bare box, so it is a real fail, not a skip
        assert row["state"] == "fail" and row["check"] == "shape L"
        assert check["done"] is False


# ---------------------------------------------------------------- K6: the design model
def test_the_design_model_defaults_to_sonnet_and_can_be_set(monkeypatch):
    monkeypatch.delenv(llm.DESIGN_MODEL_ENV, raising=False)
    assert llm.design_model() == "claude-sonnet-5-5"
    monkeypatch.setenv(llm.DESIGN_MODEL_ENV, "claude-opus-5-5")
    assert llm.design_model() == "claude-opus-5-5"
    assert llm.design_model("gemini") != "claude-opus-5-5"


def test_the_read_asks_the_design_model_with_adaptive_thinking(monkeypatch):
    seen = {}

    def fake(provider, system, user, **kw):
        seen.update(provider=provider, **kw)
        llm._note(provider, kw.get("model"), "end_turn")
        return json.dumps(answer("k1")), kw.get("model")

    monkeypatch.setattr(llm, "call_provider", fake)
    monkeypatch.delenv(llm.DESIGN_MODEL_ENV, raising=False)
    got = read_contract.read(brief("k1"), provider="claude")
    assert got["state"] == "locked"
    assert seen["model"] == "claude-sonnet-5-5" and seen["thinking"] == "medium"
    assert got["contract"]["model"] == "claude-sonnet-5-5"


# ---------------------------------------------------------------- K7: the recorder is counted
def test_the_recorder_counts_every_call_in_the_budget(monkeypatch, tmp_path):
    from tools import record_claude_fixtures as rec

    ai_budget.reset()
    monkeypatch.setattr(rec, "READS", tmp_path)
    before = ai_budget.usage()["calls_today"]

    def fake(provider, system, user, **kw):
        return json.dumps(answer("k1")), "claude-sonnet-5-5"

    row = rec.record_one("k1", call=fake)
    after = ai_budget.usage()
    assert row["state"] == "locked"
    assert after["calls_today"] == before + 1, "the recorder made a call the budget did not count"
    doc = json.loads((tmp_path / "bughunt-6des-k1.json").read_text(encoding="utf-8"))
    assert doc["source"] == "claude-recording" and doc["recorded_model"] == "claude-sonnet-5-5"
