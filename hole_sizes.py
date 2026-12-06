"""A hole the brief sizes by its bolt is a clearance hole, not a hole of the bolt's own diameter (Part 3c, 5 Dec 2026).

Review of #95-#98: the kernel tests built "M6" as Ø6. That is only right if the hole itself is threaded - and even
then Ø6 is the thread's nominal size, not the tap drill (Ø5.0 for M6). A through hole a bolt passes through is an
ISO 273 clearance hole: Ø6.6 at the medium series for M6. The difference is 0.6 mm of material, and on a bolt circle
it decides whether the bolt fits.

The numbers are not typed here: they come from `physics/catalog.py`, the table IDRIS already carries with its
sources (ISO 273:1979 clearance, cross-checked against IS 1821:1987; ISO 261 coarse pitch and the ISO 2306-based
tap-drill table). What this module adds is the reading of the brief's words - which hole is a bolt hole, and which
one is tapped - and the label that says the diameter was assumed from the bolt size, with the reason.

    "8 x M6 bolt holes on a Ø95 mm circle"   -> Ø6.6, ISO 273 medium, label assumed
    "4 x M6 tapped holes"                    -> Ø5.0, tap drill, label assumed, thread noted
    "4 x M6 mounting holes at the corners"   -> Ø6.6 (a mounting hole is a clearance hole)
    "a Ø6.6 mm hole"                         -> Ø6.6, given: nothing is re-read

When the function is not clear, the clearance series is used and the row says so (`assumed_why`); it never silently
picks the bolt's nominal diameter.
"""
from __future__ import annotations

import re

from physics import catalog

CLEARANCE_SERIES = "medium"

_DESIGNATION = re.compile(r"\s*M\s*(\d+(?:[.,]\d+)?)\s*", re.I)
_THREAD_WORDS = re.compile(r"\b(?:tapped|threaded|thread|ulir|berulir)\b", re.I)


def is_designation(value) -> bool:
    """Is this hole size written as a bolt/thread size ("M6", "m 8") rather than a diameter?"""
    return isinstance(value, str) and bool(_DESIGNATION.fullmatch(value))


def kind_for(text: str | None, default: str = "clearance") -> str:
    """What the hole is for: a tapped hole when the words say so, otherwise the caller's default.

    A bolt hole ("bolt hole", "fastener hole", "mounting hole", "clearance hole") and a hole with no word at all are
    both clearance holes - the hole a bolt passes through is the common case, and the row is labelled `assumed`.
    """
    if text and _THREAD_WORDS.search(str(text)):
        return "tapped"
    return default if default in ("clearance", "tapped") else "clearance"


def resolve(size, text: str | None = None, kind: str | None = None) -> dict | None:
    """One bolt/thread size -> its hole diameter and where the number comes from. None when the size is unknown.

    -> {d_mm, kind, size, series, thread, label, assumed_why, source}. The label is `assumed` because the brief
    names the bolt, not the hole: the diameter is IDRIS's reading of what that bolt needs, and it says why.
    """
    got = catalog.fastener(size)
    if not got:
        return None
    how = kind if kind in ("clearance", "tapped") else kind_for(text)
    if how == "tapped":
        d = float(got["tap_drill"])
        return {"d_mm": d, "kind": "tapped", "size": got["size"], "series": None, "thread": True,
                "label": "assumed",
                "assumed_why": (f"the brief names a tapped {got['size']} hole, not a diameter; an {got['size']} thread "
                                f"is tapped with a Ø{d:g} mm drill (the nominal Ø{got['d']:g} mm is the thread, not "
                                "the hole)"),
                "source": f"ISO 261 coarse pitch and the ISO 2306-based tap drill in physics/catalog.py METRIC[{got['size']}]"}
    d = float(got["clearance"][CLEARANCE_SERIES])
    return {"d_mm": d, "kind": "clearance", "size": got["size"], "series": CLEARANCE_SERIES, "thread": False,
            "label": "assumed",
            "assumed_why": (f"the brief names a bolt ({got['size']}), not a hole diameter; a bolt passes through an "
                            f"ISO 273 {CLEARANCE_SERIES} clearance hole, Ø{d:g} mm - not the bolt's own Ø{got['d']:g} "
                            "and not a tap drill"),
            "source": f"ISO 273:1979 {CLEARANCE_SERIES} clearance hole (physics/catalog.py METRIC[{got['size']}])"}


def d_mm(size, text: str | None = None, kind: str | None = None) -> float | None:
    """Just the diameter, for a caller that only needs the number."""
    got = resolve(size, text, kind)
    return got["d_mm"] if got else None
