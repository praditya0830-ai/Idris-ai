"""Rule 4 (29 Nov 2026): build first, ask alongside.

A question never replaces the result. IDRIS asks before building only when the product itself is unclear, when no
size is stated and no source in the design gives one, or when a human-safety load was not stated. Every other gap
is built now with a labelled assumption whose `source` names where it came from - the order Arya set: this design's
research with a URL, then a sourced table in IDRIS, then a named handbook.
"""
import brief as B
import main as M


def _brief(obj: str, text: str, purpose: str = "", sizes: str = "") -> dict:
    incoming = {"object": obj}
    if purpose:
        incoming["purpose"] = purpose
    if sizes:
        incoming["key_sizes"] = sizes
    return B.merge(B.blank("part"), incoming, text)


# ------------------------------------------------------------------ what may start now
def test_a_clear_product_with_its_sizes_is_built_now():
    b = _brief("bracket", "design a bracket 120 x 80 x 6 mm for a shelf", "for a shelf",
               "120 x 80 x 6 mm")
    dec = B.build_decision(b)
    assert dec["build"] is True and dec["blocked_by"] == [] and dec["questions"] == []


def test_a_missing_purpose_does_not_stop_the_build():
    b = B.merge(B.blank("part"), {"object": "bracket", "key_sizes": "120 x 80 x 6 mm"},
                "bracket 120 x 80 x 6 mm")
    dec = B.build_decision(b)
    assert dec["build"] is True, "rule 4: an unstated purpose is not a reason to ask first"


def test_the_product_itself_being_unclear_is_a_reason_to_ask():
    dec = B.build_decision(B.blank("part"))
    assert dec["build"] is False and dec["blocked_by"] == ["object"]
    assert dec["questions"][0]["k"] == "object"


def test_a_human_safety_load_nobody_stated_is_asked_before_building():
    """The reader (Claude) decides that people stand on it; the word list no longer does (1 Dec 2026)."""
    b = _brief("platform", "design a platform 800 x 600 x 40 mm that menahan orang", "menahan orang",
               "800 x 600 x 40 mm")
    b["human_safety"] = True
    dec = B.build_decision(b)
    assert dec["build"] is False and "loads" in dec["blocked_by"]
    q = next(q for q in dec["questions"] if q["k"] == "loads")
    assert q["why"].startswith("rule 4")
    # one question, and it carries the default it suggests instead of inventing a number
    assert q["suggested"]["assumed"] is True and q["suggested"]["source"].startswith("handbook:")


def test_a_human_safety_word_alone_does_not_block_a_nozzle():
    """A rocket nozzle, a bracket and an enclosure carry a load, but no person's safety rests on them."""
    for obj in ("rocket nozzle", "bracket", "enclosure"):
        b = B.merge(B.blank("part"), {"object": obj}, f"design a {obj} 200 mm that must carry 5 kN")
        dec = B.build_decision(b)
        assert dec["build"] is True and dec["blocked_by"] == [], obj


def test_a_size_no_source_gives_does_not_hold_the_design_back():
    """Rule 4 (1 Dec 2026): the job starts; its research and calculate stages fill the size as assumed."""
    b = B.merge(B.blank("part"), {"object": "bracket"}, "design a bracket for a shelf")
    dec = B.build_decision(b)
    assert dec["build"] is True and dec["blocked_by"] == []
    q = [q for q in dec["questions"] if q["k"] == "sizes"]
    assert q and q[0]["blocking"] is False, "the size question rides beside the result"


# ------------------------------------------------------------------ the assumption chain
def test_a_size_from_this_designs_research_is_assumed_with_its_url():
    research = {"sources": [{"kind": "product", "url": "https://example.org/shelf-bracket",
                             "numbers_found": [{"value": 150.0, "unit": "mm", "source_url":
                                                "https://example.org/shelf-bracket"}]}]}
    b = B.merge(B.blank("part"), {"object": "bracket"}, "design a bracket for a shelf")
    dec = B.build_decision(b, research)
    assert dec["build"] is True
    assumed = [a for a in dec["assumptions"] if a.get("tier") == "research"]
    assert assumed and assumed[0]["source"].startswith("assumed: https://example.org/shelf-bracket")
    assert "not verified" in assumed[0]["source"]


def test_the_three_tiers_are_the_order_arya_set():
    assert B.ASSUMED_TIERS == ("research", "idris-table", "handbook")


def test_a_number_from_research_is_never_reported_as_given():
    research = {"sources": [{"url": "https://example.org/x", "numbers_found": [{"value": 12.0, "unit": "mm"}]}]}
    b = B.merge(B.blank("part"), {"object": "pin"}, "design a pin")
    got = [a for a in B.build_decision(b, research)["assumptions"] if a.get("tier") == "research"]
    assert got and got[0].get("assumed") is True


# ------------------------------------------------------------------ the chat path builds first
def test_the_chat_path_starts_the_design_instead_of_asking():
    routed = {"route": "brief", "kind": "part",
              "brief": {"object": "bracket", "key_sizes": "120 x 80 x 6 mm"}}
    out = M.Handler._chat_brief(None, "design a bracket 120 x 80 x 6 mm for a shelf", None, routed, None, None)
    assert out["continue"] is True
    assert out["brief"]["ready"] is True
    # nothing blocking is asked: with no AI the fixed questions ride beside the design, not in front of it
    assert all(q.get("blocking") is not True for q in out.get("questions") or [])


def test_the_chat_path_still_asks_for_a_product_it_cannot_name():
    routed = {"route": "brief", "kind": "part", "brief": {}}
    out = M.Handler._chat_brief(None, "design something", None, routed, None, None)
    assert out["continue"] is False
    assert any(str(q.get("id") or "").endswith("object") for q in out["out"]["questions"])


def test_a_human_safety_load_is_the_one_question_kept_before_building():
    routed = {"route": "brief", "kind": "part",
              "brief": {"object": "platform", "key_sizes": "800 x 600 x 40 mm",
                        "purpose": "menahan orang", "human_safety": True}}
    out = M.Handler._chat_brief(None, "design a platform 800 x 600 x 40 mm that menahan orang",
                                None, routed, None, None)
    # the reader said people stand on it, so rule 4 keeps one question in front - and it names its reason
    assert out["continue"] is False
    assert any(str(q.get("id") or "").endswith("loads") for q in out["out"]["questions"])
