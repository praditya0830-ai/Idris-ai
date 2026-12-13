"""P4 (13 Dec 2026): a standard IDRIS does not hold becomes a **candidate reference**, never a result.

A brief can name a standard this repository has no verified table for (ASME B31.3, EN 1090-2, DIN 332, ...). The
pipeline already has a reference lookup (`research.reference_flow`, `research.reference_db`); this module points it
at the standards the brief names and turns what comes back into contract items.

Two rules, both from the same fear: a plausible number from a web page that then decides pass/fail.

* the item is `kind: standard`, so `contract_check` records it as **cited**: shown, labelled, and it never decides
  `done`;
* the note lists the candidates as "kandidat referensi: <title> (<url>)" and says the standard is not in IDRIS's
  verified tables. No formula, value or limit from a candidate is copied into a check.
"""
from __future__ import annotations

import re

# The standard families this repository already holds a verified table for. A brief that names one of these is
# answered by the table (P2, P1, #140) and needs no candidate.
_HELD = (
    "ISO 261", "ISO 2306", "ISO 4762", "ISO 4032", "ISO 7089", "ISO 286", "ISO 2768", "ISO 15",
    "ISO 3601", "ISO 2553", "ISO 281", "ISO 6336", "ISO 4210", "ISO 898",
    "DIN 6885", "ANSI B17.1", "AWS D1.1", "EN 1999-1-1", "EN 1999-1-3", "EN 1993-1-9", "EN 573-3", "EN 515",
    "EN 10025", "EN 10027", "EN 10083", "EN 10088", "EN 1090-2", "VDI 2230",
)

_CODE = re.compile(
    r"\b(ISO|EN|DIN|ASME|ASTM|API|BS|JIS|AWS|ANSI|VDI|IEC|NF|UNI|GB|SNI)\s*(?:/\s*[A-Z]+)?\s*"
    r"([A-Z]{0,2}\s?\d{1,5}(?:[.-]\d{1,4}){0,3})\b", re.I)

_SEARCH_WORDS = ("standar", "standard", "rumus", "formula", "referensi", "reference", "acuan")


def standards_in(brief) -> list[str]:
    """The standard codes a brief names, normalised (`ISO 2768-1`, `ASME B31.3`), in the order written."""
    out, seen = [], set()
    for m in _CODE.finditer(str(brief or "")):
        code = f"{m.group(1).upper()} {m.group(2).upper().replace(' ', '')}"
        if code not in seen:
            seen.add(code)
            out.append(code)
    return out


def is_held(code: str) -> bool:
    """Is this standard one IDRIS holds a verified table for? A prefix match, so `ISO 2768-1` is held."""
    c = " ".join(str(code or "").upper().split())
    return any(c == h or c.startswith(h + "-") or c.startswith(h + " ") for h in _HELD)


def _candidates(code: str, provider: str | None = None) -> tuple:
    """-> (candidates, why): the stored references for this standard, or the reason there are none."""
    try:
        from research import reference_db
        got = reference_db.find(code) or []
    except Exception as e:                       # the database is unreachable, not empty
        return [], f"the reference database could not be reached ({type(e).__name__})"
    items = [{"title": str(r.get("title") or r.get("slug") or code), "url": str(r.get("url") or ""),
              "kind": str(r.get("kind") or "candidate")} for r in got if isinstance(r, dict)]
    items = [c for c in items if c["url"]]
    if items:
        return items[:3], ""
    return [], ("no reference was stored for this standard yet; it is not in IDRIS's verified tables, so no value "
                "from it is used")


def items(contract: dict, provider: str | None = None) -> list[dict]:
    """-> one `standard` item per standard the brief names that IDRIS does not hold (empty when it holds them all)."""
    brief = str((contract or {}).get("brief_text") or "")
    out = []
    for code in standards_in(brief):
        if is_held(code):
            continue
        found, why = _candidates(code, provider)
        listed = "; ".join(f"kandidat referensi: {c['title']} ({c['url']})" for c in found)
        note = (f"{code} is not in IDRIS's verified tables, so no value from it is used. "
                + (listed if listed else why))
        out.append({
            "id": "ref:" + re.sub(r"[^a-z0-9]+", "_", code.lower()).strip("_"),
            "kind": "standard", "quote": code, "name": f"{code} (candidate reference)", "value": None,
            "value_mm": None, "unit": None, "limit": None, "target": f"standard: {code}",
            "note": note, "source": "reference lookup", "label": "assumed", "assumed_why": note,
            "assumed_source": ("stored reference candidates (research/reference_db)" if found else None),
            "unlabelled": False, "candidates": found, "standard": code,
        })
    return out


def wants_reference(brief) -> bool:
    """Does the brief ask about a standard or a formula at all? (The words the existing flow already uses.)"""
    t = " " + " ".join(str(brief or "").lower().split()) + " "
    return any(re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", t) for w in _SEARCH_WORDS)
