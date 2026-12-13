"""Welding inside the design loop (P1w, 13 Dec 2026).

The joining stage of the solver has checked a fillet weld's leg against AWS D1.1 Table 7.7 since #140, and the HAZ
since the same PR. None of it reached the AI design path: a brief that asks for a welded bracket came back with no
weld row at all. This module is that join, and it follows the same rule `design_dfm` follows:

    needs_weld(text)        does the brief ask for welding? (weld, welded, dilas, TIG, MIG, rangka, frame tube)
    rows(contract)          every weld question -> a contract row (`kind: "dfm"`, label `derived`)

What is judged, and with what

  * **filllet leg** against AWS D1.1/D1.1M:2025 Table 7.7, via `physics.dfm_rules.weld_fillet_min_mm`. The base
    thickness is the brief's own declared sheet/tube thickness; a leg below the table is a `fail`, because the
    table is a clause, not a guideline. No leg on the drawing is `not_checked` with the minimum it would be
    compared with, so a drawing can be written from the same row.
  * **weld access**: the angle between the two faces must be wide enough for the torch. The 45 deg figure is a
    workshop rule (`dfm_rules.WELD_ACCESS_RULE`, source not verified), so a narrow angle is reported and never
    failed.
  * **HAZ**: never guessed. EN 1999-1-1 gives the HAZ strength of a welded 6061-T6 / 6082-T6, but this code holds
    no verified value from it, so the row is `not_checked` and names what is missing (`physics.weld_check`).
  * **post-weld heat treatment**: a contract item, `given` when the brief names it and `assumed` when it does not,
    with the source line that says what "assumed" means here.
  * **ISO 2553**: the weld symbol a drawing needs (type, z for a fillet, all-round), carried on the weld row.

No number here is invented. A question the brief does not answer becomes `not_checked` with the input it needs.
"""
from __future__ import annotations

import re

from physics import dfm_rules, weld_check

# The words a brief uses, matched as whole words: "las" (Indonesian for weld) sits inside "alas" and "kelas", and
# "frame tube" alone is not proof of a weld, so it is only read together with the word tube.
WELD_WORDS = ("weld", "welded", "welding", "weldment", "dilas", "dilaskan", "tig", "mig", "mag", "rangka",
              "frame tube", "tube frame")
PWHT_WORDS = ("heat treatment", "heat-treated", "pwht", "post-weld", "post weld", "anneal", "anil",
              "solution treatment", "artificial ageing", "ageing", "aging")
PWHT_SOURCE = ("A welded 6061-T6 / 6082-T6 loses strength in its heat-affected zone, and a post-weld heat treatment "
               "is what the drawing or the WPS has to call for. The brief names none, so none is applied here: the "
               "strength used for the welded part is the as-welded one. Not a clause in a standard -- it says what "
               "this design assumes, and the engineer can change it.")


def _has(text: str, words) -> bool:
    t = " " + " ".join(str(text or "").lower().split()) + " "
    return any(re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", t) for w in words)


def needs_weld(text) -> bool:
    """Does the brief ask for welding? A word is matched whole, so 'kelas' and 'alas' are not 'las'."""
    return _has(text, WELD_WORDS)


def _row(cid: str, name: str, state: str, *, value=None, limit=None, unit=None, message="", source=None,
         source_status=None, how=None, extra=None) -> dict:
    """One weld finding -> one contract row, in the shape `design_dfm._row` writes."""
    out = {"id": f"dfm:{cid}", "kind": "dfm", "quote": None, "name": name, "value": value, "value_mm": None,
           "unit": unit, "limit": limit, "target": "process: weld", "label": "derived",
           "counted": state != "not_checked", "state": state, "status": state, "observed": value,
           "observed_display": message or None, "check": name, "how": how,
           "reason": message if state != "pass" else None, "rule": source, "source_status": source_status,
           "fit": None, "resolution_mm": None, "cavities": None}
    if extra:
        out.update(extra)
    return out


def _item_value(contract: dict, kinds, targets) -> float | None:
    """A number the brief gives: an item whose kind or target names it, read as a length in mm."""
    for item in (contract or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").lower()
        target = str(item.get("target") or "").lower()
        if kind not in kinds and not any(w in target for w in targets):
            continue
        for key in ("value_mm", "value"):
            try:
                v = float(item.get(key))
            except (TypeError, ValueError):
                continue
            if v > 0:
                return v
    return None


def sheet_thickness(contract: dict) -> float | None:
    """The plate or tube thickness the brief declares. A length is not a thickness: the target has to say so."""
    return _item_value(contract, ("thickness",), ("thickness", "wall", "tebal"))


def declared_leg(contract: dict) -> float | None:
    """A fillet leg the drawing states, in mm (`target: weld leg` or `kind: weld_leg`)."""
    return _item_value(contract, ("weld_leg", "leg"), ("leg", "kaki las"))


def declared_angle(contract: dict) -> float | None:
    """The angle between the two joined faces, in degrees, when the brief or the engineer gives one."""
    for item in (contract or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").lower()
        target = str(item.get("target") or "").lower()
        if kind not in ("weld_angle", "angle") and not any(w in target for w in ("weld angle", "sudut las")):
            continue
        for key in ("value", "value_mm"):
            try:
                v = float(item.get(key))
            except (TypeError, ValueError):
                continue
            if 0 < v <= 180:
                return v
    return None


def iso2553(leg_mm: float | None, kind: str = "fillet") -> dict:
    """The weld symbol a drawing needs (ISO 2553: type, size, all-round). A fillet's size is `z`, the leg."""
    return {"standard": "ISO 2553", "symbol": kind, "z_mm": leg_mm, "a_mm": None, "all_round": False,
            "note": ("ISO 2553: the symbol sits on the weld line, `z` is the leg of a fillet, and the arrow side "
                     "is the side the arrow touches. No all-round symbol unless the weld runs all the way round."),
            "source": ("ISO 2553:2013, welding and allied processes -- symbolic representation on drawings "
                       "(the standard for the symbol, never for the size)")}


def pwht_item(contract: dict) -> dict:
    """The post-weld heat treatment as a contract item: `given` when the brief names it, else `assumed`+source."""
    text = (contract or {}).get("brief_text") or ""
    named = _has(text, PWHT_WORDS)
    return {"id": "pwht", "kind": "process", "name": "post-weld heat treatment (after welding)",
            "quote": None, "value": "named by the brief" if named else "none applied",
            "value_mm": None, "unit": None, "limit": None, "target": "process: weld", "label": "given" if named else "assumed",
            "state": "pass", "status": "pass", "counted": False, "observed": None, "observed_display": None,
            "check": "post-weld heat treatment", "how": None,
            "reason": None if named else PWHT_SOURCE, "rule": PWHT_SOURCE if not named else "named by the brief",
            "source_status": dfm_rules.UNVERIFIED if not named else dfm_rules.VERIFIED,
            "fit": None, "resolution_mm": None, "cavities": None}


def rows(contract: dict) -> tuple:
    """-> (rows judged, rows not judged) for a brief that names welding; ([], []) for one that does not."""
    contract = contract or {}
    if not needs_weld(contract.get("brief_text") or ""):
        return [], []
    judged, notes = [], []
    t = sheet_thickness(contract)
    leg = declared_leg(contract)
    if t is None:
        notes.append(_row("weld_size", "fillet weld leg (AWS D1.1 Table 7.7)", "not_checked", unit="mm",
                          message=("the brief gives no sheet or tube thickness, so the Table 7.7 minimum leg "
                                   "cannot be looked up"),
                          source=dfm_rules.WELD_SOURCE, source_status=dfm_rules.VERIFIED))
        min_leg = None
    else:
        min_leg = dfm_rules.weld_fillet_min_mm(t)
        if leg is None:
            notes.append(_row("weld_size", "fillet weld leg (AWS D1.1 Table 7.7)", "not_checked", value=t, limit=min_leg,
                              unit="mm",
                              message=(f"no fillet leg is on the drawing; for {t:g} mm base metal AWS D1.1 Table 7.7 "
                                       f"gives at least {min_leg:g} mm"),
                              source=dfm_rules.WELD_SOURCE, source_status=dfm_rules.VERIFIED,
                              how=f"the brief's declared thickness {t:g} mm, read against Table 7.7",
                              extra={"iso2553": iso2553(min_leg)}))
        else:
            ok = leg + 1e-9 >= min_leg
            (judged if ok else judged).append(_row(
                "weld_size", "fillet weld leg (AWS D1.1 Table 7.7)", "pass" if ok else "fail", value=leg,
                limit=min_leg, unit="mm",
                message=(f"{leg:g} mm leg >= the {min_leg:g} mm AWS D1.1 Table 7.7 minimum for {t:g} mm base metal"
                         if ok else
                         f"{leg:g} mm leg is below the {min_leg:g} mm AWS D1.1 Table 7.7 minimum for {t:g} mm base "
                         f"metal"),
                source=dfm_rules.WELD_SOURCE, source_status=dfm_rules.VERIFIED,
                how=f"the leg on the drawing against Table 7.7 for {t:g} mm base metal",
                extra={"iso2553": iso2553(leg)}))
    angle = declared_angle(contract)
    lim = dfm_rules.WELD_ACCESS_RULE["min_angle_deg"]
    if angle is None:
        notes.append(_row("weld_access", "weld access (angle between the joined faces)", "not_checked", limit=lim,
                          unit="deg", message=("the angle between the two faces is not given, so torch access is "
                                               "not judged"),
                          source=dfm_rules.WELD_ACCESS_RULE["source"],
                          source_status=dfm_rules.WELD_ACCESS_RULE["status"]))
    elif angle + 1e-9 >= lim:
        judged.append(_row("weld_access", "weld access (angle between the joined faces)", "pass", value=angle,
                           limit=lim, unit="deg",
                           message=f"a {angle:g} deg opening leaves the torch room for the root ({lim:g} deg rule)",
                           source=dfm_rules.WELD_ACCESS_RULE["source"],
                           source_status=dfm_rules.WELD_ACCESS_RULE["status"]))
    else:
        notes.append(_row("weld_access", "weld access (angle between the joined faces)", "not_checked", value=angle,
                          limit=lim, unit="deg",
                          message=(f"a {angle:g} deg opening is narrower than the {lim:g} deg the torch needs; a "
                                   f"workshop rule with an unverified source is reported, never failed"),
                          source=dfm_rules.WELD_ACCESS_RULE["source"],
                          source_status=dfm_rules.WELD_ACCESS_RULE["status"]))
    haz = weld_check.haz_check(material=None, process="arc welding", between=None)
    notes.append(_row("haz", "heat-affected zone strength", "not_checked", unit="kJ/mm",
                      message=(str(haz.get("message") or "HAZ not judged")
                               + ". EN 1999-1-1 gives the HAZ strength of a welded 6061-T6 / 6082-T6, but this code "
                                 "holds no value verified from it, so none is used"),
                      source=str(haz.get("arc_energy_source") or ""), source_status=dfm_rules.UNVERIFIED))
    return judged, notes


def item(contract: dict) -> dict:
    """The contract item for the post-weld heat treatment (kept out of `rows`: it is a process item, not a rule)."""
    return pwht_item(contract)
