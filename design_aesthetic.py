"""P6 (13 Dec 2026): the designer's eye is a row that never passes.

A brief sometimes asks for something nobody can measure on a solid: "looks good", "clean lines", "proporsional",
"rapi". Before this, such a brief either got no row at all (and the answer implied it was met) or a row that could
turn green. Neither is honest.

So an aesthetic row is a **report**: it is shown with what a designer look would judge, it is `reported` in the
contract, and it never decides `done`. A vision check exists (`look()`), but it is optional, it is mocked in tests,
and a reading it returns is written as text in the note -- never as a pass, a fail or a number the judge compares.

The words here are the brief's own; the row says which words it came from.
"""
from __future__ import annotations

import re

# The words a brief uses when it asks for a look, not a size. Matched whole, so "rapi" is not inside another word.
AESTHETIC_WORDS = (
    "aesthetic", "estetika", "esthetic", "looks good", "good looking", "clean lines", "rapi", "indah",
    "proporsional", "proportional", "desain yang bagus", "designer", "mata desainer", "visual", "appealing",
    "finish", "surface finish", "warna", "color", "colour", "stylish", "modern look", "minimalis",
)

# What a designer look judges, so the row says what it is not measuring instead of just refusing.
WHAT_A_LOOK_JUDGES = (
    "proportion: do the parts look like they belong together",
    "alignment: are features on shared centrelines and grids",
    "continuity: do radii and chamfers meet without a step",
    "surface: does the finish match the material and the use",
    "edges: are the visible edges treated consistently",
)

VISION_SOURCE = ("A designer look is a judgement about the rendering, not a property of the solid. IDRIS writes it "
                 "as a report: no pass, no fail, and no number.")


def _has(text: str, words) -> bool:
    t = " " + " ".join(str(text or "").lower().split()) + " "
    return any(re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", t) for w in words)


def asked_words(brief) -> list[str]:
    """The aesthetic words the brief actually uses, in the order they appear."""
    t = " " + " ".join(str(brief or "").lower().split()) + " "
    return [w for w in AESTHETIC_WORDS if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", t)]


def look(image=None, provider: str | None = None) -> dict:
    """An optional vision reading of a rendering -> {status, text, source}. Never a verdict on the part.

    No image or no provider means no reading, and the row says that. A reading that comes back is kept as text.
    """
    if image is None:
        return {"status": "not_checked", "text": None, "source": VISION_SOURCE,
                "message": "no rendering was sent for a look, so the aesthetic row carries no reading"}
    if not provider:
        return {"status": "not_checked", "text": None, "source": VISION_SOURCE,
                "message": ("a rendering was available but no vision provider is configured, so the aesthetic row "
                            "carries no reading")}
    return {"status": "reported", "text": None, "source": VISION_SOURCE,
            "message": ("a vision provider is configured; its reading belongs in the report as text, and this row "
                        "still never passes or fails")}


def items(contract: dict) -> list[dict]:
    """-> one `aesthetic` item when the brief asks for a look (empty when it does not)."""
    if not isinstance(contract, dict):
        return []
    brief = str(contract.get("brief_text") or "")
    words = asked_words(brief)
    if not words:
        return []
    note = ("this brief asks for a look (" + ", ".join(words) + "). A designer look judges: "
            + "; ".join(WHAT_A_LOOK_JUDGES) + ". None of that is measured on the solid, so this row is a report and "
              "never decides whether the job is done.")
    return [{
        "id": "aesthetic:look", "kind": "aesthetic", "quote": words[0], "name": "designer's look (reported, not judged)",
        "value": None, "value_mm": None, "unit": None, "limit": None, "target": "report: aesthetic",
        "note": note, "source": "report", "label": "reported", "assumed_why": note, "assumed_source": None,
        "unlabelled": False, "words": words, "what_a_look_judges": list(WHAT_A_LOOK_JUDGES),
    }]
