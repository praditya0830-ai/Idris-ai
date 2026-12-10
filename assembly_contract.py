"""Assembly: the parts the brief names, the sizes they share, and a check that they go together (Part 4).

An assembly's Read gives a list of parts, a contract per part, and the interfaces: the sizes that must be equal
across parts (a shaft's diameter and its bore, a bolt pattern on a lid and its housing). This module keeps those
apart from the sizes that belong to one part, and runs the assembly check the worker measures:

    volume of the intersection of two parts = 0
    the minimum clearance, IDRIS's own assumption with its source (parts may touch, never overlap)
    interface holes on one axis

When the check fails, only the part that is wrong is designed again; the reason names that part and its measured
number, never "none of this part's variants could be built".
"""
from __future__ import annotations

import re

PART_WORDS = ("gear", "housing", "shaft", "bracket", "braket", "plate", "cover", "base", "flange", "nozzle",
              "enclosure", "pulley", "bearing", "hub", "boss", "frame", "body", "lid", "cap", "mount", "arm")

_SHARED = re.compile(r"\b(?:and|dan|/|\+|serta)\b", re.I)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _words(item: dict) -> str:
    return " ".join(str(item.get(k) or "") for k in ("target", "note", "quote")).lower()


def _part_of(item: dict) -> str | None:
    words = _words(item)
    for w in PART_WORDS:
        if re.search(r"\b" + re.escape(w) + r"\b", words):
            return w
    return None


def parts_of(contract: dict) -> tuple[list[dict], list[dict]]:
    """-> (parts, loose). A part is a name with at least two geometric items; a one-item group is an interface.

    The housing of S1 keeps its three given sizes (120 x 80 x 60) because they are two or more items under one
    name; the "shaft and bore" item is one size that two parts share, so it is loose and becomes an interface.
    """
    geometric = [i for i in (contract or {}).get("items") or []
                 if str(i.get("kind")) in ("dimension", "count", "feature", "shape", "position")]
    # Bagian 2 of 9 Dec 2026: one brief about one part is one part. An assembly is a brief that names two parts and
    # joins them with a conjunction ("a gear and a housing", "a shaft in two housings"); a gusset plate written as
    # "plate, right triangle" names one part and must not be cut into three (inti30-04).
    brief = str((contract or {}).get("brief_text") or "").lower()
    if brief:
        named = {w for w in PART_WORDS if re.search(r"\b" + re.escape(w) + r"\b", brief)}
        joined = bool(re.search(r"\b(?:and|dan|serta)\b|/|\+", brief))
        if len(named) < 2 or not joined:
            name = sorted(named)[0] if named else "part"
            return [{"name": name, "items": [str(i.get("id")) for i in geometric],
                     "sizes": [i.get("value_mm") for i in geometric if i.get("value_mm") is not None],
                     "quotes": [i.get("quote") for i in geometric][:6]}], []
    # One named shape is one part, whatever word each size of it uses: an L bracket is written "braket L" and its
    # sizes are "plate length/width/thickness", and that is still one bracket, not a bracket plus a plate. An
    # assembly names its parts, so it always has two shapes (or none, and then the names below decide).
    shapes = [i for i in geometric if str(i.get("kind")) == "shape" and _part_of(i)]
    if len(shapes) == 1:
        name = _part_of(shapes[0]) or "part"
        return [{"name": name, "items": [str(i.get("id")) for i in geometric],
                 "sizes": [i.get("value_mm") for i in geometric if i.get("value_mm") is not None],
                 "quotes": [i.get("quote") for i in geometric][:6]}], []
    groups, order = {}, []
    for item in geometric:
        name = _part_of(item)
        key = name or "part"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(item)
    parts, loose = [], []
    for key in order:
        items = groups[key]
        named_shape = any(str(i.get("kind")) == "shape" for i in items) and key != "part"
        if key == "part" or (len(items) < 2 and not named_shape):
            loose.extend(items)
        else:
            parts.append({"name": key, "items": [str(i.get("id")) for i in items],
                          "sizes": [i.get("value_mm") for i in items if i.get("value_mm") is not None],
                          "quotes": [i.get("quote") for i in items][:6]})
    return parts, loose


def interfaces_of(contract: dict, parts: list[dict], loose: list[dict] | None = None) -> list[dict]:
    """The sizes two parts must share: a stated \"shaft and bore\", and any size both parts state."""
    loose = loose if loose is not None else parts_of(contract)[1]
    rows = []
    for item in loose:
        target = " ".join(str(item.get(k) or "") for k in ("target", "note"))
        if _SHARED.search(target) or "/" in target:
            d = _num(item.get("value_mm"))
            if d is not None:
                rows.append({"name": target.strip()[:80], "value_mm": d, "item": item.get("id"),
                             "label": item.get("label") or "given", "source": "stated in the brief",
                             "parts": [p["name"] for p in parts]})
    # A size both parts state is an interface even when the brief does not use the word: the lid's bolt circle and
    # the housing's, the gear's bore and the shaft's journal.
    for i in range(len(parts)):
        for j in range(i + 1, len(parts)):
            a, b = parts[i], parts[j]
            for v in set(a.get("sizes") or []) & set(b.get("sizes") or []):
                d = _num(v)
                if d is None:
                    continue
                if any(abs(d - r["value_mm"]) <= 0.05 for r in rows):
                    continue
                rows.append({"name": f"shared size {d:g} mm", "value_mm": d, "item": None, "label": "given",
                             "source": "both parts state this size", "parts": [a["name"], b["name"]]})
    return rows


def check_interfaces(interfaces: list[dict], measured: dict) -> list[dict]:
    """Does every part that shares an interface really have that size in its measured geometry?"""
    out = []
    for row in interfaces:
        d = row.get("value_mm")
        missing = []
        for name in row.get("parts") or []:
            m = measured.get(name) or {}
            cyls = [c for c in m.get("cylinders") or [] if isinstance(c, dict)]
            if not any(abs((_num(c.get("diameter")) or -1) - d) <= 0.2 for c in cyls):
                missing.append({"part": name, "why": f"no measured Ø{d:g} feature in {name}"})
        out.append({**row, "state": "pass" if not missing else "fail", "missing": missing,
                    "reason": None if not missing else "; ".join(m["why"] for m in missing)})
    return out


def run(contract: dict, *, run_part, assembly_check=None, feed: list | None = None,
        rounds: int = 2) -> dict:
    """Design each part, check the interfaces, then the assembly; repeat only the part that is wrong."""
    feed = feed if isinstance(feed, list) else []
    parts, loose = parts_of(contract)
    interfaces = interfaces_of(contract, parts, loose)
    if len(parts) < 2:
        return {"state": "not_an_assembly", "parts": [], "interfaces": interfaces, "assembly": None,
                "reason": "the contract names fewer than two parts", "feed": feed}
    results, measured, repeated, attempts = {}, {}, [], {}
    for p in parts:
        results[p["name"]] = run_part(p)
        measured[p["name"]] = (results[p["name"]] or {}).get("measured") or {}
        attempts[p["name"]] = 1
        feed.append({"stage": "part", "part": p["name"], "state": (results[p["name"]] or {}).get("state")})

    def redo(names, why):
        for name in names:
            if attempts.get(name, 0) >= rounds:
                continue
            p = next((x for x in parts if x["name"] == name), None)
            if not p:
                continue
            results[name] = run_part(p, feedback=why, attempt=attempts[name] + 1)
            measured[name] = (results[name] or {}).get("measured") or {}
            attempts[name] += 1
            if name not in repeated:
                repeated.append(name)
            feed.append({"stage": "repeat", "part": name, "why": why,
                         "state": (results[name] or {}).get("state")})

    # A part that did not finish is designed again, once, with its own failed items.
    for p in parts:
        r = results.get(p["name"]) or {}
        if r.get("state") != "done":
            redo([p["name"]], "the part is not done: " + str(r.get("error") or r.get("remaining") or "red items"))

    # An interface size a part does not have is that part's fault, not the assembly's.
    iface = check_interfaces(interfaces, measured)
    for row in iface:
        if row["state"] == "fail":
            name = row["missing"][0]["part"]
            redo([name], f"the interface {row['name']} needs Ø{row['value_mm']:g}, and {name} has no measured "
                         f"feature of that size")
    iface = check_interfaces(interfaces, measured)

    assembly = None
    if assembly_check:
        payload = [{"name": p["name"], "steps": (results.get(p["name"]) or {}).get("steps") or []} for p in parts]
        assembly = assembly_check(payload)
        if not (assembly or {}).get("ok"):
            names = sorted({x for c in (assembly or {}).get("clashes") or [] for x in (c.get("a"), c.get("b"))
                            if x} | {x.get("a") for x in (assembly or {}).get("axes") or []
                                     if x.get("collinear") is False})
            if not names:
                names = [p["name"] for p in parts]
            redo(names, "the assembly check failed: " + str((assembly or {}).get("reason") or "interference"))
            assembly = assembly_check(payload)

    done_parts = all((results.get(p["name"]) or {}).get("state") == "done" for p in parts)
    iface_ok = all(r["state"] == "pass" for r in iface)
    asm_ok = assembly is None or bool(assembly.get("ok"))
    state = "done" if done_parts and iface_ok and asm_ok else "not_finished"
    reasons = []
    if not done_parts:
        reasons.append("these parts are not done: " + ", ".join(
            p["name"] for p in parts if (results.get(p["name"]) or {}).get("state") != "done"))
    if not iface_ok:
        reasons.append("these interfaces do not match: " + ", ".join(r["name"] for r in iface if r["state"] != "pass"))
    if not asm_ok:
        reasons.append("the assembly check says: " + str((assembly or {}).get("reason") or "not ok"))
    return {"state": state, "parts": results, "part_list": parts, "interfaces": iface,
            "assembly": assembly, "repeated": repeated, "attempts": attempts, "feed": feed,
            "reason": None if state == "done" else "; ".join(reasons)}
