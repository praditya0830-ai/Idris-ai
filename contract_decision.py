"""A conflict the engineer answers, and the Revert that puts the brief back (D.2-D.4 of 11 Dec 2026).

A conflict stops the design. The engineer picks one side, and that choice is written into the contract as a labelled
change: `changed_from_given: {from, to, by}`. The number the brief stated is never erased - the row says what it was
and what the engineer made it. `revert()` removes every change, so the job goes back to `conflict` with the brief's
own numbers: the same brief, no decision.

A decision names the item and the number:

    {"item": "d1", "value": 120, "unit": "mm", "by": "pilihan engineer"}

or the side of the conflict it keeps (`{"side": "plate"}`); the number the other side needs is then written in
`value`, because choosing one side always fixes the other one's size.
"""
from __future__ import annotations

import copy
from decimal import Decimal, InvalidOperation

import read_contract


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _to_mm(value, unit) -> float | None:
    v = _num(value)
    if v is None:
        return None
    u = read_contract._unit_key(unit)
    if u in read_contract.TO_MM:
        return round(v * read_contract.TO_MM[u], 6)
    return v


def apply(contract: dict, decision: dict | None) -> dict:
    """-> the contract with the engineer's choice written in, or the contract unchanged."""
    if not isinstance(decision, dict):
        return contract
    out = copy.deepcopy(contract)
    items = [i for i in out.get("items") or [] if isinstance(i, dict)]
    by_id = {str(i.get("id")): i for i in items}
    changes = []
    # The side that is kept: `{"side": "plate"}` names the item that stays as the brief wrote it.
    target = None
    if decision.get("item") and str(decision["item"]) in by_id:
        target = by_id[str(decision["item"])]
    elif decision.get("side"):
        for item in items:
            words = f"{item.get('quote') or ''} {item.get('value') or ''}".lower()
            if str(decision["side"]) == "hole" and any(w in words for w in ("hole", "lubang", "ø", "⌀")):
                target = item
                break
            if str(decision["side"]) == "plate" and not any(w in words for w in ("hole", "lubang", "ø", "⌀")):
                if _num(item.get("value_mm")) is not None:
                    target = item
                    break
    if target is None:
        return out
    old_value, old_mm = target.get("value"), target.get("value_mm")
    new_value = decision.get("value")
    if new_value is None:
        # A side was chosen but no number written: the row keeps its number and records the choice.
        target["changed_from_given"] = {"from": old_value if old_value is not None else old_mm,
                                        "to": old_value if old_value is not None else old_mm,
                                        "by": str(decision.get("by") or "pilihan engineer")}
        out["decisions"] = (out.get("decisions") or []) + [{"item": target.get("id"), "side": decision.get("side")}]
        return _reconflict(out)
    unit = decision.get("unit") or target.get("unit") or "mm"
    target["value"] = new_value
    target["value_mm"] = _to_mm(new_value, unit)
    target["unit"] = unit
    target["label"] = "assumed" if str(decision.get("label") or "") != "given" else "given"
    target["assumed_why"] = (f"diubah dari angka brief oleh {decision.get('by') or 'pilihan engineer'}; "
                             "angka brief tetap dicatat")
    target["changed_from_given"] = {"from": old_value if old_value is not None else old_mm,
                                    "to": new_value, "by": str(decision.get("by") or "pilihan engineer")}
    changes.append(target.get("id"))
    out["decisions"] = (out.get("decisions") or []) + [{"item": target.get("id"), "from": old_value,
                                                        "to": new_value, "by": decision.get("by")}]
    return _reconflict(out)


def _reconflict(contract: dict) -> dict:
    """Recompute the conflicts: a choice that makes both numbers hold removes the conflict."""
    declared = [c for c in contract.get("conflicts") or [] if str(c.get("id") or "").startswith("declared:")]
    found = read_contract.conflicts_of([i for i in contract.get("items") or [] if isinstance(i, dict)],
                                       str(contract.get("brief_text") or ""))
    contract["conflicts"] = declared + found
    return contract


def revert(contract: dict) -> dict:
    """-> the contract as the brief wrote it: every `changed_from_given` is undone, and the conflict comes back."""
    out = copy.deepcopy(contract)
    for item in out.get("items") or []:
        if not isinstance(item, dict):
            continue
        change = item.pop("changed_from_given", None)
        if not isinstance(change, dict):
            continue
        item["value"] = change.get("from")
        item["value_mm"] = _to_mm(change.get("from"), item.get("unit") or "mm")
        item["label"] = "given"
        item.pop("assumed_why", None)
    out.pop("decisions", None)
    return _reconflict(out)
