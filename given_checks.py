"""Checks that come from the numbers the engineer gave (rules 3, 5 and 11 of `specs/aturan-desain-idris.md`).

Rule 11: "Angka adalah hakimnya." A built variant is checked against every given number, and a variant with a red
check is never shown as done. This module turns a brief into those checks, asks the CAD worker for the sections they
need, and compares what the kernel measured with what the engineer said.

Three states, and only one of them is green:

    pass        the kernel measured the given number within its tolerance;
    fail        it measured something else (with both numbers and how they differ);
    unmeasured  no measurement exists (no worker, no section at that height). NOT a pass: rule 11 says a number
                that was not checked is not a number that held.

Expected values are always `given` or `computed` (rule 3): a check never invents a size to compare against.
"""
from __future__ import annotations

import re

DEFAULT_TOL_MM = 0.5
DEFAULT_TOL_REL = 0.01
AXES = {"z": "z", "height": "z", "length": "z", "x": "x", "y": "y"}

# "outlet diameter 24 mm at 180 mm from the inlet" / "throat ⌀14" / "chamber Ø 60 mm"
# the name is one or two words right before the mark ("inlet diameter", "chamber ⌀", "exit dia"), never the
# sentence: 'stainless 316L. inlet diameter 70' must read inlet, not 'stainless l inlet'
_NAME = r"(?P<name>[A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*)?)"
_NAMED_D = re.compile(_NAME + r"\s*,?\s*(?:diameter|dia\.?|⌀|ø|phi)\s*(?P<v>\d+(?:[.,]\d+)?)\s*(?:mm)?", re.I)
_BARE_D = re.compile(r"(?:⌀|ø|\bdiameter\b|\bdia\.?\b)\s*(?:of\s*)?(?P<v>\d+(?:[.,]\d+)?)\s*(?:mm)?", re.I)
_WALL = re.compile(r"(?P<name>wall|dinding|thickness|tebal)\s*(?:thickness|tebal)?\s*(?:of|:|=)?\s*"
                   r"(?P<v>\d+(?:[.,]\d+)?)\s*(?:mm)", re.I)
_LEN = re.compile(r"(?P<name>overall length|total length|length|panjang|height|tinggi)\s*(?:of|:|=)?\s*"
                  r"(?P<v>\d+(?:[.,]\d+)?)\s*(?:mm)", re.I)
_AT = re.compile(r"^\s*(?:mm)?\s*,?\s*(?:at|from|pada|dari)\s*(?P<z>\d+(?:[.,]\d+)?)\s*(?:mm)?", re.I)
_AT_ANY = re.compile(r"(?:at|from|pada|dari)\s*(?P<z>\d+(?:[.,]\d+)?)\s*(?:mm)?", re.I)
_HOLES = re.compile(r"(?P<n>\d+)\s*[x×]\s*(?:⌀|ø|dia\.?|diameter)\s*(?P<v>\d+(?:[.,]\d+)?)\s*(?:mm)?", re.I)
_PCD = re.compile(r"(?:pcd|bolt circle|lingkaran baut)\s*(?:⌀|ø|dia\.?|diameter)?\s*(?P<v>\d+(?:[.,]\d+)?)", re.I)


def _f(v) -> float | None:
    try:
        v = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def _clean(name: str) -> str:
    return re.sub(r"\s+", " ", str(name or "").strip().lower())


def numbers(text: str) -> list[dict]:
    """Every number the brief gives a name, with its label (rule 3). Pure reading, nothing is filled in."""
    out = []
    named = set()
    for m in _NAMED_D.finditer(str(text or "")):
        v = _f(m.group("v"))
        if v:
            named.add(v)
            out.append({"name": _clean(m.group("name")) or "diameter", "value": v, "kind": "diameter", "label": "given"})
    for m in _BARE_D.finditer(str(text or "")):
        v = _f(m.group("v"))          # a mark with no name in front, e.g. '⌀40'; skip values already read by name
        if v and v not in named:
            out.append({"name": "diameter", "value": v, "kind": "diameter", "label": "given"})
    for m in _WALL.finditer(str(text or "")):
        v = _f(m.group("v"))
        if v:
            out.append({"name": "wall", "value": v, "kind": "wall", "label": "given"})
    for m in _LEN.finditer(str(text or "")):
        v = _f(m.group("v"))
        if v:
            out.append({"name": _clean(m.group("name")), "value": v, "kind": "length", "label": "given"})
    for m in _HOLES.finditer(str(text or "")):
        d, n = _f(m.group("v")), int(m.group("n"))
        if d and n:
            out.append({"name": f"{n} x hole", "value": d, "count": n, "kind": "holes", "label": "given"})
    for m in _PCD.finditer(str(text or "")):
        v = _f(m.group("v"))
        if v:
            out.append({"name": "pcd", "value": v, "kind": "pcd", "label": "given"})
    return out


def _positions(text: str, fallback: dict | None) -> dict[str, float]:
    """Where along the part each named diameter sits. Only what the brief says; a name with no height stays 0."""
    got = dict(fallback or {})
    s = str(text or "")
    for m in _NAMED_D.finditer(s):
        # only a height that belongs to THIS number: "throat 22 at 96" yes, "inlet 70, chamber 60, throat 22 at 96" no
        tail = s[m.end():m.end() + 40]
        at = _AT.search(tail)
        z = _f(at.group("z")) if at else None
        if z:
            got[_clean(m.group("name"))] = z
    return got


_HOLE_WORDS = re.compile(r"\b(?:holes?|lubang|through|thru)\b", re.I)
_DIA_MARK = re.compile(r"[Ø⌀ø]|\bphi\b|\bdia(?:meter)?\b|\bD\s*=", re.I)


def _diameter_is_a_hole(brief: str, value: float) -> bool:
    """Is this Ø the brief's own hole - "a Ø15 mm through hole" - rather than the part's outside?

    The check for a hole is the inner diameter of the section; measuring the outside of the part against a hole's
    size would fail a part that is right. The hole word has to follow the Ø closely ("Ø10 hole", "Ø15 mm through
    hole"), so a shaft's own Ø30 is not turned into a hole by a hole mentioned later in the sentence.
    """
    text = str(brief or "")
    for m in _DIA_MARK.finditer(text):
        got = re.search(r"(\d+(?:[.,]\d+)?)", text[m.start():m.start() + 40])
        if not got:
            continue
        try:
            if abs(float(got.group(1).replace(",", ".")) - float(value)) > 0.01:
                continue
        except (TypeError, ValueError):
            continue
        # The hole word has to belong to this Ø: another marker in between means the hole word is about that one
        # ("a stepped shaft Ø30 with a Ø10 hole" - the Ø10 is the hole, not the Ø30).
        window = text[m.start():m.start() + 25]
        nxt = _DIA_MARK.search(window[1:])
        head = window[:nxt.start() + 1] if nxt else window
        if _HOLE_WORDS.search(head):
            return True
    return False


def checks_from_brief(brief: str, positions: dict | None = None, wall_at: float | None = None) -> list[dict]:
    """The checks a brief implies. Diameters and holes are checked at their height, the wall at `wall_at` (or the
    highest measured diameter), the length across the whole part."""
    nums = numbers(brief)
    where = _positions(brief, positions)
    checks = []
    seen = set()
    for n in nums:
        if n["kind"] == "diameter":
            z = where.get(n["name"]) or where.get("diameter") or 0.0
            key = (n["name"], z)
            if key in seen:
                continue
            seen.add(key)
            checks.append({
                "id": f"diameter:{n['name']}@{z:g}", "kind": "diameter", "name": n["name"], "given": n["value"],
                "axis": "z", "at": z, "tol": max(DEFAULT_TOL_MM, DEFAULT_TOL_REL * n["value"]),
                "label": "given",
                "measure": ("inner_diameter" if _diameter_is_a_hole(brief, n["value"]) else "outer_diameter"),
            })
        elif n["kind"] == "holes":
            z = where.get(n["name"]) or where.get("holes") or where.get("diameter") or 0.0
            checks.append({
                "id": f"holes:{n['count']}x{n['value']:g}@{z:g}", "kind": "holes", "name": n["name"],
                "given": n["value"], "count": n["count"], "axis": "z", "at": z,
                "tol": max(DEFAULT_TOL_MM, DEFAULT_TOL_REL * n["value"]), "label": "given",
            })
        elif n["kind"] == "wall":
            checks.append({
                "id": "wall", "kind": "wall", "name": "wall", "given": n["value"], "axis": "z",
                "at": wall_at if wall_at is not None else None, "tol": max(0.25, DEFAULT_TOL_REL * n["value"]),
                "label": "given", "measure": "wall",
            })
        elif n["kind"] == "length":
            checks.append({
                "id": "length", "kind": "length", "name": n["name"], "given": n["value"], "axis": "z",
                "tol": max(DEFAULT_TOL_MM, DEFAULT_TOL_REL * n["value"]), "label": "given",
            })
    return checks


def sections_for(checks) -> dict:
    """The heights the worker must measure, one entry per height, named so the answer can be matched back."""
    out = {}
    wall_heights = set()
    for c in checks or []:
        if c.get("kind") in ("diameter", "holes") and c.get("at") is not None:
            out.setdefault(_section_name(c["axis"], c["at"]), {"z": float(c["at"]), "axis": c.get("axis") or "z"})
            if c.get("kind") == "diameter":
                wall_heights.add(float(c["at"]))
    wall = next((c for c in checks or [] if c.get("kind") == "wall"), None)
    if wall is not None and wall.get("at") is None and wall_heights:
        wall["at"] = max(wall_heights)
    if wall is not None and wall.get("at") is not None:
        out.setdefault(_section_name(wall.get("axis") or "z", wall["at"]), {"z": float(wall["at"]), "axis": wall.get("axis") or "z"})
    return out


def _section_name(axis: str, at: float) -> str:
    return f"{axis or 'z'}={round(float(at), 3):g}"


def _section(measured: dict, axis: str, at) -> dict | None:
    sections = (measured or {}).get("sections") or {}
    if at is None:
        return None
    key = _section_name(axis, at)
    if key in sections:
        return sections[key]
    for name, s in sections.items():
        try:
            if abs(float(s.get("at")) - float(at)) < 1e-6:
                return s
        except (TypeError, ValueError):
            continue
    return None


def _verdict(ok: bool | None, reason: str | None = None) -> dict:
    if ok is None:
        return {"state": "unmeasured", "ok": None, "reason": reason or "no measurement"}
    return {"state": "pass" if ok else "fail", "ok": bool(ok), "reason": reason}


def run(checks, measured: dict | None, unavailable: str | None = None) -> dict:
    """Compare the checks with what the kernel measured. -> {checks:[...], passed, failed, unmeasured, all_green}."""
    measured = measured if isinstance(measured, dict) else {}
    worker_state = measured.get("state") or ("ok" if measured.get("sections") else "unavailable")
    reason = unavailable or measured.get("reason") or measured.get("error")
    results = []
    # Part 3a (5 Dec 2026): the rules that judged the built solid (a closed internal cavity) are checks of this
    # round, beside the given numbers, so a part nobody can make is never `done` just because its sizes held.
    dfm_rows, dfm_notes = _dfm_rows(measured)
    for c in checks or []:
        got = dict(c)
        if c.get("at") is None and c.get("kind") in ("diameter", "holes", "wall"):
            got.update(_without_height(c, measured, worker_state, reason))
            results.append(got)
            continue
        if worker_state != "ok" and c.get("kind") != "length":
            got.update(_verdict(None, reason or "the CAD worker is not reachable, so nothing was measured on the server"))
            results.append(got)
            continue
        if c.get("kind") == "length":
            got.update(_length_verdict(c, measured))
            results.append(got)
            continue
        sec = _section(measured, c.get("axis") or "z", c.get("at"))
        if not sec or sec.get("state") != "measured":
            if c.get("at") is None:
                got.update(_verdict(None, "the brief gives no height for this number, so no section was measured"))
                results.append(got)
                continue
            got.update(_verdict(None, f"no measured section at {c.get('axis') or 'z'}="
                                      f"{c.get('at')} ({'the worker did not measure it' if worker_state == 'ok' else reason})"))
            results.append(got)
            continue
        try:
            if c["kind"] == "diameter":
                # a named diameter can be the outside or the bore (a nozzle's throat is the gas path, a flange's is
                # the outside). Compare both and report which one matched, rather than deciding from the name.
                cands = []
                for field in ("outer_diameter", "inner_diameter", "diameter"):
                    obs = sec.get(field)
                    if isinstance(obs, dict) and obs.get("value") is not None:
                        cands.append((abs(float(obs["value"]) - float(c["given"])), field, float(obs["value"]), obs))
                if c.get("measure") == "inner_diameter":
                    # A hole's size is any of the section's inner loops, not only the first: a plate with a Ø15 hole
                    # and four M6 holes has five, and reading only the first compared 15 against 6.
                    for h in sec.get("holes") or []:
                        if isinstance(h, dict) and h.get("d") is not None:
                            cands.append((abs(float(h["d"]) - float(c["given"])), "hole", float(h["d"]),
                                          {"method": f"inner loop of the kernel section at {h.get('at')}"}))
                if not cands:
                    got.update(_verdict(None, f"the section at {c['at']} has no diameter"))
                else:
                    d, field, v, obs = min(cands)
                    ok = d <= float(c["tol"])
                    got.update(_verdict(ok, None))
                    got.update({"observed": round(v, 3), "delta": round(v - float(c["given"]), 3),
                                "measure": field,
                                "method": (obs.get("method") or "kernel section") + f" ({field})"})
            elif c["kind"] == "wall":
                w = sec.get("wall")
                if not isinstance(w, dict) or w.get("value") is None:
                    got.update(_verdict(None, f"the section at {c['at']} has no inner loop, so the wall is not read"))
                else:
                    v = float(w["value"])
                    ok = abs(v - float(c["given"])) <= float(c["tol"])
                    got.update(_verdict(ok, None))
                    got.update({"observed": round(v, 3), "delta": round(v - float(c["given"]), 3),
                                "method": w.get("method") or "outer minus inner loop"})
            elif c["kind"] == "holes":
                inner = int(sec.get("loops") or 0) - 1
                d = (sec.get("inner_diameter") or {}).get("value")
                if inner < 1 or d is None:
                    got.update(_verdict(None, f"no hole in the section at {c['at']}"))
                else:
                    ok = abs(float(d) - float(c["given"])) <= float(c["tol"]) and inner == int(c["count"])
                    got.update(_verdict(ok, None))
                    got.update({"observed": round(float(d), 3), "found": inner,
                                "delta": round(float(d) - float(c["given"]), 3),
                                "method": "inner loops of the kernel section"})
            else:
                got.update(_verdict(None, f"'{c.get('kind')}' is not a check this module runs"))
        except (TypeError, ValueError) as e:
            got.update(_verdict(None, f"the measurement could not be compared ({type(e).__name__}: {e})"))
        results.append(got)
    results.extend(dfm_rows)
    passed = sum(1 for r in results if r["state"] == "pass")
    failed = sum(1 for r in results if r["state"] == "fail")
    unmeasured = sum(1 for r in results if r["state"] == "unmeasured")
    return {
        "checks": results, "passed": passed, "failed": failed, "unmeasured": unmeasured,
        "all_green": bool(results) and failed == 0 and unmeasured == 0,
        "state": "checked" if results and unmeasured == 0 else ("unmeasured" if results else "no checks"),
        "source": measured.get("source") or ("the CAD worker's kernel" if measured.get("sections") else None),
        "dfm_not_checked": dfm_notes,
    }


def _dfm_rows(measured: dict) -> tuple:
    """The worker's DFM verdicts -> (rows for this round, notes for the ones it did not judge).

    A check the worker refused to judge (no rule for that process) is a note, never a green row: it is not counted
    as a pass, and it is not turned into a red check either, because no rule said the part is wrong.
    """
    dfm = measured.get("dfm") if isinstance(measured, dict) else None
    if not isinstance(dfm, dict):
        return [], []
    rows, notes = [], []
    for c in dfm.get("checks") or []:
        if not isinstance(c, dict):
            continue
        status = str(c.get("status") or "")
        if status not in ("pass", "fail"):
            notes.append({"id": c.get("id"), "check": c.get("check"), "status": status or "unknown",
                          "reason": c.get("message")})
            continue
        rows.append({
            "id": f"dfm:{c.get('id') or 'rule'}", "kind": "dfm", "name": c.get("check") or "manufacturability",
            "state": status, "ok": status == "pass", "label": "rule",
            "given": "a part the process can make", "observed": c.get("message"),
            "reason": c.get("message") if status == "fail" else None,
            "rule": c.get("source"), "source_status": c.get("source_status"), "fit": c.get("fit"),
            "resolution_mm": c.get("resolution_mm"), "cavities": c.get("cavities"),
        })
    return rows, notes


def _without_height(c: dict, measured: dict, worker_state: str, reason: str | None) -> dict:
    """A number with no height in the brief: look for it at every section the worker measured.

    An unpositioned diameter is matched against the sections the build asked for (the nearest match wins and is
    reported). A wall is the thinnest one measured: a wall that is too thin anywhere is not saved by a thick one
    elsewhere.
    """
    if worker_state != "ok":
        return _verdict(None, reason or "the CAD worker is not reachable, so nothing was measured on the server")
    sections = [s for s in ((measured or {}).get("sections") or {}).values()
                if isinstance(s, dict) and s.get("state") == "measured"]
    if not sections:
        return _verdict(None, "no section was measured, so this number is not known")
    if c["kind"] == "wall":
        walls = [(s.get("wall") or {}).get("value") for s in sections]
        walls = [float(w) for w in walls if w is not None]
        if not walls:
            return _verdict(None, "no measured section has an inner loop, so the wall is not read")
        v = min(walls)
        ok = abs(v - float(c["given"])) <= float(c["tol"])
        return {**_verdict(ok), "observed": round(v, 3), "delta": round(v - float(c["given"]), 3),
                "method": "thinnest wall across the measured sections"}
    if c["kind"] == "holes":
        for s in sections:
            if int(s.get("loops") or 0) - 1 >= int(c.get("count") or 1):
                d = (s.get("inner_diameter") or {}).get("value")
                if d is not None and abs(float(d) - float(c["given"])) <= float(c["tol"]):
                    return {**_verdict(True), "observed": round(float(d), 3), "found": int(s["loops"]) - 1,
                            "method": f"inner loops of the section at {s.get('at')}"}
        return _verdict(None, "no measured section shows that hole")
    best = None
    for s in sections:
        for field in ("outer_diameter", "inner_diameter", "diameter"):
            v = (s.get(field) or {}).get("value")
            if v is None:
                continue
            v = float(v)
            d = abs(v - float(c["given"]))
            if best is None or d < best[0]:
                best = (d, v, s.get("at"), field)
    if best is None:
        return _verdict(None, "no measured section has a diameter")
    ok = best[0] <= float(c["tol"])
    return {**_verdict(ok), "observed": round(best[1], 3), "delta": round(best[1] - float(c["given"]), 3),
            "measure": best[3], "method": f"nearest {best[3]} among the measured sections (at {best[2]})"}


def _length_verdict(c: dict, measured: dict) -> dict:
    bounds = measured.get("bounds")
    if not isinstance(bounds, list) or len(bounds) != 2:
        return _verdict(None, "the worker sent no bounds for this part")
    try:
        axis = {"z": 2, "x": 0, "y": 1}.get(c.get("axis") or "z", 2)
        span = float(bounds[1][axis]) - float(bounds[0][axis])
    except (TypeError, ValueError, IndexError):
        return _verdict(None, "the bounds could not be read")
    ok = abs(span - float(c["given"])) <= float(c["tol"])
    return {"state": "pass" if ok else "fail", "ok": ok,
            "observed": round(span, 3), "delta": round(span - float(c["given"]), 3),
            "method": "bounding box of the built shape", "reason": None}


def to_sections(checks) -> dict:
    """Alias used by the work loop: the sections the worker has to measure for these checks."""
    return sections_for(checks)


def _num_or_text(v) -> str:
    """A check's `given` as text: a size is printed as a number, a DFM rule's answer is its own words."""
    try:
        return f"{float(v):g}"
    except (TypeError, ValueError):
        return str(v)


def summary(result: dict) -> str:
    """One line for the engineer: how many held, and which did not."""
    r = result or {}
    if r.get("state") == "no checks":
        return "No given number to check, so nothing is claimed about the sizes."
    red = [c for c in r.get("checks") or [] if c.get("state") == "fail"]
    unknown = [c for c in r.get("checks") or [] if c.get("state") == "unmeasured"]
    head = f"{r.get('passed', 0)} of {len(r.get('checks') or [])} checks held"
    if red:
        head += "; not matched: " + ", ".join(
            f"{c['name']} (given {_num_or_text(c['given'])}, measured {c.get('observed')})"
            if c.get("observed") is not None else f"{c['name']} (given {_num_or_text(c['given'])})" for c in red)
    if unknown:
        head += "; not checked: " + ", ".join(f"{c['name']} ({c.get('reason')})" for c in unknown)
    return head + "."
