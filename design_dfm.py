"""DFM inside the design loop: the brief's process, the worker's rule, a contract row (Phase 2, 12 Dec 2026).

Before this, `design_pipeline` never sent `dfm=` to the CAD worker, so every card of the one door said "DFM: not
checked" even on a brief that named a process. The worker has had the rules since Part 3a of 5 Dec 2026
(`cad_worker/dfm.mjs`, `physics/dfm_rules.cavity_request`); nothing asked it.

This module is the join, and it does four things:

    process_of(contract)   the brief's own process word, from the contract's `process` item
    request(contract)      what the worker is sent (`{"process": ..., "powder_escape_min_mm": ...}`), or None
    rows(measured, ...)    every rule the worker judged -> a contract row (`kind: "dfm"`, label `derived`)
    attach(result, ...)    the rows go into the round's judgement: a failed rule means the variant is not done

A rule the worker could not judge (no rule for that process) is `not_checked` with the worker's reason, and it does
not decide `done`, the same way a `cited` standard does not. A rule it judged and failed **does** decide it: a part
the named process cannot make is not a designed part.

No process in the brief: no row at all, and the variant says "DFM: not checked (the brief names no process)". The
number of the rule and its limit are both kept on the row, so the panel shows "0 closed cavities (limit 0)" and the
worker's own sentence, never a bare "pass".
"""
from __future__ import annotations

import design_aesthetic
import provenance
import design_calc
import design_refs
import design_weld
from physics import dfm_rules

# The words `cad_worker/dfm.mjs` accepts, and the words a brief writes for them. A word that is not here is kept
# as written and sent: the worker answers `not_checked` with "no closed-cavity rule for process '...'", which is the
# truth, instead of this module guessing a family.
WORKER_WORDS = {
    "cnc": "cnc",
    "cnc 3 axis": "cnc-3-axis",
    "cnc 3-axis": "cnc-3-axis",
    "cnc 5 axis": "cnc-5-axis",
    "3 axis": "cnc-3-axis",
    "3-axis": "cnc-3-axis",
    "5 axis": "cnc-5-axis",
    "milling": "milling",
    "machining": "milling",
    "machined": "milling",
    "turning": "turning",
    "lathe": "turning",
    "drilling": "drilling",
    "sheet metal": "sheet-metal",
    "sheet-metal": "sheet-metal",
    "sheet": "sheet",
    "laser cutting": "laser-cut",
    "laser cut": "laser-cut",
    "waterjet": "waterjet",
    "printing": "3d-printing",
    "3d printing": "3d-printing",
    "fdm": "fdm",
    "sls": "sls",
    "lpbf": "lpbf",
    "slm": "slm",
    "dmls": "dmls",
    "pbf-lb": "pbf-lb",
    "metal am": "metal-am",
    "cast": "cast",
    "casting": "cast",
    "injection molding": "mold",
    "injection moulding": "mold",
    "injection molded": "mold",
}
# A word inside a longer phrase ("3-axis CNC milling", "CNC milled 6061"), longest first so "sheet metal" wins over
# "metal". These are the same families `physics/dfm_rules.CAVITY_RULE` names, not a new taxonomy.
_CONTAINS = ("injection molding", "injection moulding", "injection molded", "sheet metal", "3d printing", "3-axis", "5-axis", "cnc", "mill", "turn", "drill", "lpbf", "slm",
             "dmls", "pbf-lb", "cast", "sheet", "laser", "waterjet", "print", "sls", "fdm")


def process_word(text) -> str | None:
    """One process word from the brief, in the worker's own spelling, or None when it names none."""
    raw = " ".join(str(text or "").strip().lower().split())
    if not raw:
        return None
    if raw in WORKER_WORDS:
        return WORKER_WORDS[raw]
    for word in _CONTAINS:
        if word in raw:
            return WORKER_WORDS.get(word, word)
    return raw                      # sent as written: the worker answers `not_checked` and says so


def process_of(contract: dict) -> tuple:
    """-> (process word or None, the contract's process item or None). The brief's word wins, not the recipe's."""
    known = set(WORKER_WORDS.values())
    for item in (contract or {}).get("items") or []:
        if not isinstance(item, dict) or str(item.get("kind")) != "process":
            continue
        # S3 of 12 Dec 2026: the reader may put the word in `quote` with an empty `value`; both are the brief's. A
        # `value` that is only a number (the enclosure recording writes "3" for "3-axis CNC") names no process, so
        # the quote is asked next instead of sending "3" to the worker.
        for candidate in (item.get("value"), item.get("quote")):
            word = process_word(candidate)
            if word in known:
                return word, item
    return None, None


def request(contract: dict) -> dict | None:
    """What the worker is asked for: the process the brief names, or None so no rule runs and none is claimed."""
    word, _item = process_of(contract)
    return dfm_rules.cavity_request(word) if word else None


def _row(check: dict, quote: str | None, process: str) -> dict:
    """One worker check -> one contract row. `value` and `limit` stay apart, so the panel can write "2 mm vs 3 mm"."""
    status = str(check.get("status") or "").lower()
    state = "pass" if status in ("pass", "ok", "done") else (
        "fail" if status in ("fail", "failed") else "not_checked")
    value = check.get("value")
    limit = check.get("limit")
    unit = check.get("unit")
    if limit is None and check.get("id") == "cavity":
        limit, unit = 0, check.get("unit") or "count"
    message = str(check.get("message") or "").strip()
    if state == "not_checked":
        reason = message or f"the worker did not judge '{check.get('id')}' for process '{process}'"
    elif state == "fail":
        reason = message or f"the part fails the '{check.get('id')}' rule for {process}"
    else:
        reason = None
    return {
        "id": f"dfm:{check.get('id') or 'rule'}", "kind": "dfm", "quote": quote,
        "name": check.get("check") or "manufacturability", "value": value, "value_mm": None, "unit": unit,
        "limit": limit, "target": f"process: {process}", "label": "derived", "counted": state != "not_checked",
        # Both words: the contract's rows say `state`, `variant_status` reads the rule's own `status`. One row with
        # both, so the card and the answer cannot say "not checked" about a rule that ran and passed.
        "state": state, "status": state, "observed": value, "observed_display": message or None,
        "check": check.get("check"),
        "how": (f"the worker's '{check.get('id')}' rule, measured on the built solid"
                if state != "not_checked" else None),
        "reason": reason, "rule": check.get("source"), "source_status": check.get("source_status"),
        "fit": check.get("fit"), "resolution_mm": check.get("resolution_mm"), "cavities": check.get("cavities"),
    }


def rows(measured: dict, process: str, quote: str | None = None, request_sent: bool = True) -> tuple:
    """-> (rows the worker judged, rows it could not judge). Nothing is invented when the worker sent no block."""
    dfm = measured.get("dfm") if isinstance(measured, dict) else None
    checks = (dfm or {}).get("checks") if isinstance(dfm, dict) else None
    if not isinstance(checks, list) or not checks:
        why = (("the code path built this part through the worker's /code endpoint, which does not take dfm= yet, "
                "so no DFM rule judged it") if not request_sent else
               ("the build did not return a DFM block: the worker did not judge this part ("
                + str((measured or {}).get("state") or "no answer") + ")"))
        return [], [{
            "id": "dfm:rule", "kind": "dfm", "quote": quote, "name": "manufacturability", "value": None,
            "value_mm": None, "unit": None, "limit": None, "target": f"process: {process}", "label": "derived",
            "counted": False, "state": "not_checked", "observed": None, "observed_display": None,
            "check": "manufacturability", "how": None, "reason": why,
            "rule": None, "source_status": None, "fit": None, "resolution_mm": None, "cavities": None,
        }]
    judged, notes = [], []
    for check in checks:
        if not isinstance(check, dict):
            continue
        row = _row(check, quote, process)
        (judged if row["state"] != "not_checked" else notes).append(row)
    return judged, notes


def _attach(result: dict, measured: dict, contract: dict, request_sent: bool = True) -> dict:
    """Put this round's DFM into its judgement. A failed rule makes the round red; an unjudged rule never passes."""
    if not isinstance(result, dict):
        return result
    process, item = process_of(contract)
    items = result.setdefault("items", [])
    # P3 (13 Dec 2026): a physics quantity the contract states (a bearing life, a heat path, a pipe flow, a gear
    # pair) is answered by its solver in this round, as a `calc` row. A missing load, speed or size is a
    # `needs_input` row; a missing life, K_Hbeta, gear material or fluid is assumed on the safe side and listed.
    have = {str(r.get("id")) for r in items if isinstance(r, dict)}
    calc = [i for i in design_calc.items(contract if isinstance(contract, dict) else {})
            if str(i.get("id")) not in have]
    if calc:
        items.extend(calc)
    # P6 (13 Dec 2026): a brief that asks for a look gets one report row. It never passes and never decides `done`.
    have_aes = {str(r.get("id")) for r in items if isinstance(r, dict)}
    aes = [i for i in design_aesthetic.items(contract if isinstance(contract, dict) else {})
           if str(i.get("id")) not in have_aes]
    if aes:
        items.extend(aes)
    # P4 (13 Dec 2026): a standard IDRIS does not hold becomes a candidate reference row -- its title and URL,
    # labelled, cited, and never a pass or a fail. No number from a candidate reaches a check.
    have_ref = {str(r.get("id")) for r in items if isinstance(r, dict)}
    refs = [i for i in design_refs.items(contract if isinstance(contract, dict) else {})
            if str(i.get("id")) not in have_ref]
    if refs:
        items.extend(refs)
    # P1w (13 Dec 2026): a brief that names welding gets its weld rows even when it names no machining process,
    # because the part is made by welding. The post-weld heat treatment is a contract item (`given`/`assumed`).
    welding = design_weld.needs_weld((contract or {}).get("brief_text") or "")
    weld_judged, weld_notes = design_weld.rows(contract) if welding else ([], [])
    weld_rows = weld_judged + weld_notes
    if welding:
        items.append(design_weld.item(contract))
    if not process:
        if weld_rows:
            items.extend(weld_rows)
            failed = [r for r in weld_rows if r["state"] == "fail"]
            passed = [r for r in weld_rows if r["state"] == "pass"]
            result["dfm"] = {
                "state": "fail" if failed else ("pass" if passed else "not_checked"),
                "process": "weld", "quote": None, "checks": weld_rows, "failed": failed, "passed": passed,
                "reason": ("; ".join(str(r.get("reason") or "") for r in (failed or weld_notes))[:400] or None),
                "not_checked": [str(r.get("id")) for r in weld_notes]}
            result["dfm_unchecked"] = [r for r in weld_rows if r["state"] == "not_checked"]
            return recount(result)
        result["dfm"] = {"state": "not_checked", "process": None, "checks": [], "rows": [],
                         "reason": "the brief names no process, so no DFM rule ran and none is claimed"}
        return result
    quote = str((item or {}).get("quote") or (item or {}).get("value") or "") or None
    judged, notes = rows(measured if isinstance(measured, dict) else {}, process, quote, request_sent)
    new = judged + notes + weld_rows
    items.extend(new)
    failed = [r for r in new if r["state"] == "fail"]
    passed = [r for r in new if r["state"] == "pass"]
    state = "fail" if failed else ("pass" if passed else "not_checked")
    reason = ("; ".join(str(r.get("reason") or "") for r in (failed or notes))[:400] or None
              if state != "pass" else None)
    result["dfm"] = {"state": state, "process": process, "quote": quote, "checks": new, "failed": failed,
                     "welds": [r["id"] for r in weld_rows],
                     "passed": passed, "reason": reason,
                     "not_checked": [str(r.get("id")) for r in notes]}
    result["dfm_unchecked"] = [r for r in new if r["state"] == "not_checked"]
    return recount(result)


# The rows a rule adds (DFM, strength) do not block `done` when nobody could judge them: they are evidence that was
# not available, like a cited standard. A rule that judged the part and failed does block it.
_DERIVED = ("dfm", "fea")


def recount(result: dict) -> dict:
    """The round's counts, verdict and `done`, from every row it holds: contract items and the rules beside them."""
    items = [r for r in result.get("items") or [] if isinstance(r, dict)]
    states = [str(r.get("state")) for r in items]
    blocking = [r for r in items
                if r.get("state") not in ("pass", "cited", "named", "reported")
                and not (r.get("kind") in _DERIVED and r.get("state") == "not_checked")]
    result["done"] = (bool(states) and not blocking
                      and bool([s for s in states if s not in ("cited", "named", "reported")]))
    result["verdict"] = ("pass" if result["done"] else
                         "conflict" if "conflict" in states else
                         "fail" if any(s in ("fail", "missing") for s in states) else "not_checked")
    result["failed"] = [r for r in items if r.get("state") in ("fail", "conflict")]
    result["unchecked"] = [r for r in items if r.get("state") in ("not_checked", "missing")
                           and r.get("kind") not in _DERIVED]
    result["counts"] = {
        "items": len(items),
        "pass": states.count("pass"), "fail": states.count("fail"), "not_checked": states.count("not_checked"),
        "conflict": states.count("conflict"), "missing": states.count("missing"),
        "cited": states.count("cited"), "named": states.count("named"), "reported": states.count("reported"),
    }
    return result


def attach(result: dict, measured: dict, contract: dict, request_sent: bool = True) -> dict:
    """`_attach`, then rule 1 of 13 Dec 2026: the rows added after the judge (calc, DFM, weld, references, look) carry
    their provenance enum too, decided by `provenance.of` from their own fields."""
    out = _attach(result, measured, contract, request_sent)
    if isinstance(out, dict):
        brief = str((contract or {}).get("brief_text") or "") if isinstance(contract, dict) else ""
        provenance.stamp([r for r in out.get("items") or [] if isinstance(r, dict) and "provenance" not in r], brief)
    return out
