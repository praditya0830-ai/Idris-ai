"""HAZ strength of a welded aluminium alloy (P1h, 13 Dec 2026).

EN 1999-1-1 (Eurocode 9) judges a welded aluminium part by a softening factor `rho_haz` applied to the proof
strength `fo` of the base alloy in the heat-affected zone (clause 6.3.3, the factor values in Table 6.2). The
factor is a table value of that standard, and this repository holds no verified copy of the table. `HAZ_SOFTENING`
is therefore **empty on purpose**: `softening()` returns no factor and `strength_mpa()` returns no strength, so the
design loop keeps the row `not_checked` instead of using a number nobody checked.

Filling a row is a one-line change, made only with the standard open in front of you:

    6082-T6 -> {"rho_haz": <value>, "page": "EN 1999-1-1:2007 Table 6.2", "note": "<weld type, thickness>"}

Nothing is added from memory, from a handbook summary or from a secondary web page: the entry has to name the
table and the edition it was read from. A row without a page is not a verified row and is refused.
"""
from __future__ import annotations

import re

# Where the value lives, not a value. Cited so a reader knows exactly which table to open.
SOURCES = {
    "alloy": "EN 573-3 (chemical composition of the wrought alloy), EN 515 (temper designation)",
    "haz": ("EN 1999-1-1:2007, 6.3.3 'Heat affected zone' and Table 6.2 (softening factor rho_haz for the "
            "heat-affected zone of a welded aluminium alloy)"),
}

# alloy (normalised designation) -> {"rho_haz": float, "page": str, "note": str}. Empty on purpose: see the module
# docstring. `lookup` normalises the names this repository already resolves, so an entry only needs to be added once.
HAZ_SOFTENING: dict[str, dict] = {}

# The alloys a welded brief in this repository actually reaches (materials.py resolves them), with the name to
# normalise. This is a name map, not data: no factor is written here.
_ALIASES = {
    "6061": "6061-t6", "6061-t6": "6061-t6", "6061 t6": "6061-t6", "al 6061": "6061-t6",
    "aluminium 6061-t6": "6061-t6", "al_6061_t6": "6061-t6", "almg1si": "6061-t6",
    "6082": "6082-t6", "6082-t6": "6082-t6", "6082 t6": "6082-t6", "en aw-6082": "6082-t6",
    "en aw-6082 t6": "6082-t6", "almgsi1": "6082-t6", "almgsi1 f31": "6082-t6", "almgsi 1 f31": "6082-t6",
    "3.2315": "6082-t6",
}


def _norm(alloy) -> str:
    return re.sub(r"\s+", " ", str(alloy or "").strip().lower())


def alloy_key(alloy) -> str | None:
    """The normalised key a lookup uses, or None when the alloy is not one this table could hold."""
    key = _norm(alloy)
    return _ALIASES.get(key) or (key or None)


def softening(alloy) -> dict:
    """-> {alloy, key, rho_haz, page, status, source, message}. `rho_haz` is None unless a verified row exists."""
    key = alloy_key(alloy)
    row = HAZ_SOFTENING.get(key) if key else None
    if not isinstance(row, dict):
        return {"alloy": alloy, "key": key, "rho_haz": None, "page": None, "status": "not_checked",
                "source": SOURCES["haz"], "source_status": "unverified",
                "message": (f"no verified softening factor is held for {alloy or 'this material'}: "
                            f"EN 1999-1-1 6.3.3 / Table 6.2 sets rho_haz, and this code has no value read from it, "
                            f"so the HAZ strength stays not_checked")}
    try:
        rho = float(row.get("rho_haz"))
    except (TypeError, ValueError):
        rho = None
    page = str(row.get("page") or "")
    if rho is None or not page:
        # A row without a page is not a verified row: treat it exactly like a missing one.
        return {"alloy": alloy, "key": key, "rho_haz": None, "page": page or None, "status": "not_checked",
                "source": SOURCES["haz"], "source_status": "unverified",
                "message": (f"the softening factor row for {alloy} names no page of EN 1999-1-1, so it is not "
                            f"used; the HAZ strength stays not_checked")}
    return {"alloy": alloy, "key": key, "rho_haz": rho, "page": page, "status": "checked",
            "source": page, "source_status": "verified",
            "message": f"rho_haz {rho:g} for {key} from {page}"}


def strength_mpa(alloy, proof_mpa=None) -> dict:
    """-> {value, unit, status, source, message}: `rho_haz x fo`, or None with the reason it is None."""
    got = softening(alloy)
    try:
        f0 = float(proof_mpa)
    except (TypeError, ValueError):
        f0 = None
    if got["rho_haz"] is None:
        return {"value": None, "unit": "MPa", "status": "not_checked", "source": got["source"],
                "source_status": "unverified", "message": got["message"]}
    if f0 is None or f0 <= 0:
        return {"value": None, "unit": "MPa", "status": "not_checked", "source": got["source"],
                "source_status": "unverified",
                "message": (f"rho_haz {got['rho_haz']:g} is held for {got['key']}, but the base alloy's proof "
                            f"strength fo is not given, so the HAZ strength is not computed")}
    value = round(got["rho_haz"] * f0, 2)
    return {"value": value, "unit": "MPa", "status": "checked", "source": got["source"],
            "source_status": "verified",
            "message": f"HAZ proof strength {value:g} MPa = rho_haz {got['rho_haz']:g} x fo {f0:g} MPa, "
                       f"{got['page']}"}
