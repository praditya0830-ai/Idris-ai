"""Uji-100 briefs 23 and 92 (22 Dec 2026, Tim solver): a part named with ONE size or a designation is a brief.

Before: classify() wanted a verb or two numbers, so "bearing 6310" and "cable clip for 6 mm cable, screw mount" went to
the chat as questions and no design job started (state not_a_design). The other doors are unchanged: a question form
or a "?" is a question, words without any size still go to the chat.
"""
import pytest

import design_gate


@pytest.mark.parametrize("text", [
    "bearing 6310",                                   # uji-100 no. 23
    "cable clip for 6 mm cable, screw mount",         # no. 92
    "snap-fit lid for a Ø80 jar",                     # no. 91
    "laptop stand adjustable 3 angles",               # no. 89
    "servo bracket for MG996R",                       # no. 95 (a designation)
    "hex nut M8",
])
def test_a_part_with_one_size_or_a_designation_is_a_brief(text):
    assert design_gate.classify(text)["kind"] == "brief", text


@pytest.mark.parametrize("text", [
    "What is the ISO 273 clearance for M8?",
    "Kenapa ukuran lubang M8 jadi 9 mm?",
    "Berapa tebal pelat yang aman?",
    "is 6 mm enough",                                 # a question form, even without "?"
    "M8 or M10?",                                     # ends with "?"
    "hello",
    "toggle clamp base plate",                        # no size: the chat asks for them
    "   ",
])
def test_questions_and_words_without_a_size_stay_in_the_chat(text):
    assert design_gate.classify(text)["kind"] == "question", text
