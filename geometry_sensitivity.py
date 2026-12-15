"""Sensitivity of assumed geometry (L3 of 15 Dec 2026): thickness and radius.

A recipe's assumed thickness or radius is tried at the ends of its range by rebuilding the recipe with that one
number changed and re-running the same contract check. Only assumed rows that can move a thin `pass`/`fail` row
(within 20% of its tolerance boundary) are probed, and each assumed row is tried at most twice per job (the two
ends of its range).

    thickness   nearest lower and upper standard plate size (1, 1.5, 2, 3, 4, 5, 6, 8, 10, ... mm)
    radius      half and one and a half times the assumed radius

If the verdict moves inside the range, the assumed row becomes `needs_input` with a question. If it holds, the
assumption is kept and the range is recorded on the row (`sensitivity`). The ranges and their basis are written
in docs/sensitivity-13des.md.
"""
from __future__ import annotations

import copy
import math
import re

STANDARD_PLATE_MM = (0.5, 0.8, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0,
                     25.0, 30.0, 40.0, 50.0, 60.0, 80.0, 100.0)
THICK_WORDS = ("tebal", "thick", "thickness", "wall", "dinding")
RADIUS_WORDS = ("radius", "fillet", "jari-jari", "corner r")
_RADIUS_KEY = re.compile(r"(^r\d*$|radius|fillet|^r_?[a-z]+$)", re.I)


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _words(row: dict) -> str:
    # The name of the assumed size decides whether it is a thickness or a radius. The `why` prose is not read:
    # an enclosure pocket width whose reason mentions "thick walls" is still a pocket width, not a plate thickness.
    return " ".join(str(row.get(k) or "") for k in
                    ("quote_or_name", "name", "quote", "target", "id")).lower()


def _parameter(row: dict) -> str | None:
    words = _words(row)
    if any(w in words for w in RADIUS_WORDS) or re.search(r"\br\s*\d", words):
        return "radius"
    if any(w in words for w in THICK_WORDS):
        return "thickness"
    return None


def _range(param: str, value: float) -> tuple[list[float], str]:
    if param == "thickness":
        lower = max((s for s in STANDARD_PLATE_MM if s < value - 1e-9), default=None)
        upper = min((s for s in STANDARD_PLATE_MM if s > value + 1e-9), default=None)
        if lower is None:
            lower = round(value * 0.5, 4)
        if upper is None:
            upper = round(value * 1.5, 4)
        return [round(lower, 4), round(upper, 4)], \
            "one standard plate size below and above (stock plate series)"
    return [round(value * 0.5, 4), round(value * 1.5, 4)], \
        "half and one and a half times the assumed radius"


def _observed_number(obs) -> float | None:
    n = _num(obs)
    if n is not None:
        return n
    if isinstance(obs, dict):
        for key in ("value", "measured", "diameter", "radius", "gap", "span", "thickness", "depth", "size",
                    "count"):
            v = obs.get(key)
            if isinstance(v, (list, tuple)) and v and _num(v[0]) is not None:
                return _num(v[0])
            if isinstance(v, dict):
                got = _observed_number(v)
                if got is not None:
                    return got
            if _num(v) is not None:
                return _num(v)
        near = obs.get("nearest")
        if isinstance(near, list):
            vals = [_num(x.get("value")) if isinstance(x, dict) else _num(x) for x in near]
            vals = [v for v in vals if v is not None]
            if vals:
                return vals[0]
    return None


def _thin_rows(result: dict) -> list[dict]:
    """Rows in the last 20% of their tolerance boundary (pass or fail)."""
    out = []
    for row in result.get("items") or []:
        if not isinstance(row, dict) or row.get("state") not in ("pass", "fail"):
            continue
        margin = _num(row.get("margin"))
        if margin is not None and margin < 0.2:
            out.append(row)
            continue
        want = _num(row.get("value_mm"))
        if want is None:
            want = _num(row.get("value"))
        got = _observed_number(row.get("observed"))
        if want is None or got is None:
            continue
        tol = max(0.3, 0.005 * abs(want))
        diff = abs(got - want)
        if row["state"] == "pass" and diff >= 0.8 * tol:
            out.append(row)
        elif row["state"] == "fail" and 0.8 * tol < diff <= 1.2 * tol:
            # a fail row whose observed number matches the target (diff 0) failed for another reason (e.g. it
            # found 0 holes); it is not a thin numeric tolerance row and must not trigger geometry probes.
            out.append(row)
    return out


def _replace(obj, old: float, new: float, param: str, key: str = ""):
    if isinstance(obj, dict):
        return {k: _replace(v, old, new, param, str(k)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_replace(v, old, new, param, key) for v in obj]
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        if math.isclose(float(obj), old, rel_tol=1e-6, abs_tol=1e-9):
            if param == "thickness" or _RADIUS_KEY.search(key or ""):
                return new
    return obj


def _probe_recipe(recipe: dict, cand_id: str, old: float, new: float, param: str) -> dict:
    probe = copy.deepcopy(recipe or {})
    probe["steps"] = _replace(probe.get("steps") or [], old, new, param)
    for row in probe.get("assumed") or []:
        if isinstance(row, dict) and str(row.get("id") or "") == cand_id:
            row["value"] = new
    return probe


def _probe_contract(merged: dict, cand_id: str, old: float, new: float) -> dict:
    probe = copy.deepcopy(merged or {})
    for item in probe.get("items") or []:
        if isinstance(item, dict) and str(item.get("id")) == cand_id:
            item["value"] = new
            item["value_mm"] = new
    return probe


def _candidates(merged: dict) -> list[dict]:
    out = []
    for item in (merged or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        if item.get("source") != "recipe" or str(item.get("label") or "").lower() != "assumed":
            continue
        value = _num(item.get("value_mm"))
        if value is None or value <= 0:
            continue
        param = _parameter(item)
        if not param:
            continue
        out.append({"id": str(item.get("id")), "item": item, "param": param, "value": value})
    return out


def _annotate(items: list, annotations: dict, *, append_from: list | None = None) -> list:
    out = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            out.append(item)
            continue
        row = copy.deepcopy(item)
        iid = str(row.get("id"))
        if iid in annotations:
            row["sensitivity"] = copy.deepcopy(annotations[iid])
            seen.add(iid)
        out.append(row)
    for item in append_from or []:
        if isinstance(item, dict) and str(item.get("id")) in annotations and str(item.get("id")) not in seen:
            row = copy.deepcopy(item)
            row["sensitivity"] = copy.deepcopy(annotations[str(item.get("id"))])
            out.append(row)
            seen.add(str(item.get("id")))
    return out


def _sensitivity_entry(cand: dict, ann: dict) -> dict:
    return {"parameter": cand["param"], "input": cand["id"], "row": cand["id"],
            "name": str(cand["item"].get("quote") or cand["id"]),
            "base": cand["value"], "value": cand["value"], "unit": "mm",
            "range": ann["range"], "tried": ann["tried"], "results": ann["results"],
            "basis": ann["basis"], "why": ann["basis"], "probed": ann["probed"], "flips": ann["flips"]}


def analyse(*, contract: dict, merged: dict, recipe: dict, result: dict, measured: dict, build, views,
            tries: dict | None = None) -> dict:
    """Try assumed thickness/radius at the ends of its range; -> state ok or needs_input.

    The same build function and the same `contract_check.check` are used; nothing new judges the part.
    """
    tries = tries if isinstance(tries, dict) else {}
    candidates = _candidates(merged)
    if not candidates:
        return {"state": "ok", "contract": contract, "recipe": recipe, "result": result, "annotations": {}}
    thin = _thin_rows(result)
    annotations = {}
    base_pass = str(result.get("verdict") or "") == "pass"
    for cand in candidates:
        iid, param, value = cand["id"], cand["param"], cand["value"]
        rng, basis = _range(param, value)
        ann = {"parameter": param, "row": iid, "name": str(cand["item"].get("quote") or iid),
               "value": value, "unit": "mm", "range": rng, "basis": basis,
               "probed": False, "tried": [], "results": [], "flips": False}
        if thin and str(result.get("verdict") or "") in ("pass", "fail"):
            for end in rng:
                if tries.get(iid, 0) >= 2:
                    break
                if end == value:
                    continue
                tries[iid] = tries.get(iid, 0) + 1
                recipe_probe = _probe_recipe(recipe, iid, value, end, param)
                merged_probe = _probe_contract(merged, iid, value, end)
                try:
                    probe_measured = build(recipe_probe.get("steps") or [], {}, list(views))
                except Exception as ex:                 # noqa: BLE001 - a build that cannot run is not a pass
                    probe_measured = {"state": "failed", "error": f"{type(ex).__name__}: {ex}"}
                import contract_check
                probe_result = contract_check.check(merged_probe, probe_measured or {}, recipe_probe)
                probe_pass = str(probe_result.get("verdict") or "") == "pass"
                ann["probed"] = True
                ann["tried"].append(end)
                ann["results"].append({"value": end, "pass": probe_pass,
                                       "verdict": str(probe_result.get("verdict") or ""),
                                       "done": bool(probe_result.get("done"))})
                if probe_pass != base_pass:
                    ann["flips"] = True
                    question = (
                        f"Asumsi {param} ({'tebal' if param == 'thickness' else 'radius'}) "
                        f"'{ann['name']}' (id {iid}) = {value:g} mm menentukan hasil: nilai dasar "
                        f"{'lolos' if base_pass else 'gagal'}, pada {end:g} mm "
                        f"{'lolos' if probe_pass else 'gagal'}. Isi nilai yang benar "
                        f"(rentang dicoba {rng[0]:g}-{rng[1]:g} mm).")
                    annotations[iid] = ann
                    updated = copy.deepcopy(result)
                    rows = []
                    for row in updated.get("items") or []:
                        if isinstance(row, dict) and str(row.get("id")) == iid:
                            row = copy.deepcopy(row)
                            row["state"] = "needs_input"
                            row["question"] = question
                            row["reason"] = question
                            row["sensitivity"] = _sensitivity_entry(cand, ann)
                        rows.append(row)
                    updated["items"] = rows
                    updated["verdict"] = "needs_input"
                    updated["done"] = False
                    updated["failed"] = [r for r in updated.get("failed") or []
                                         if not (isinstance(r, dict) and str(r.get("id")) == iid)]
                    updated["needs_input"] = [{"id": iid, "question": question,
                                               "sensitivity": _sensitivity_entry(cand, ann)}]
                    counts = updated.get("counts")
                    if isinstance(counts, dict):
                        counts = dict(counts)
                        if "pass" in counts:
                            counts["pass"] = sum(1 for r in rows if isinstance(r, dict) and r.get("state") == "pass")
                        updated["counts"] = counts
                    new_contract = copy.deepcopy(contract or {})
                    new_contract["items"] = _annotate(new_contract.get("items") or [], annotations,
                                                      append_from=merged.get("items") or [])
                    new_contract["needs_input"] = updated["needs_input"]
                    new_recipe = copy.deepcopy(recipe or {})
                    for row in new_recipe.get("assumed") or []:
                        if isinstance(row, dict) and str(row.get("id")) == iid:
                            row["sensitivity"] = _sensitivity_entry(cand, ann)
                            row["state"] = "needs_input"
                    new_recipe["sensitivity"] = [_sensitivity_entry(cand, ann)]
                    return {"state": "needs_input", "contract": new_contract, "recipe": new_recipe,
                            "result": updated, "question": question, "annotations": annotations,
                            "sensitivity": _sensitivity_entry(cand, ann)}
                # this end held; try the other end (at most one more attempt)
        annotations[iid] = ann
    new_result = copy.deepcopy(result)
    new_result["items"] = _annotate(new_result.get("items") or [], annotations)
    new_contract = copy.deepcopy(contract or {})
    new_contract["items"] = _annotate(new_contract.get("items") or [], annotations)
    new_recipe = copy.deepcopy(recipe or {})
    entries = []
    for cand in candidates:
        ann = annotations.get(cand["id"])
        if not ann:
            continue
        entry = _sensitivity_entry(cand, ann)
        entries.append(entry)
        for row in new_recipe.get("assumed") or []:
            if isinstance(row, dict) and str(row.get("id")) == cand["id"]:
                row["sensitivity"] = copy.deepcopy(entry)
    if entries:
        new_recipe["sensitivity"] = entries
    return {"state": "ok", "contract": new_contract, "recipe": new_recipe, "result": new_result,
            "annotations": annotations}
