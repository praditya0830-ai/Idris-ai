"""IDRIS Buildease (#10, 22 Dec 2026): design for assembly - how many parts the product really needs.

Method: Boothroyd-Dewhurst DFA (Boothroyd, Dewhurst & Knight, Product Design for Manufacture and Assembly, 3rd ed.,
2011, ch. 3). For every part, after the first (base) part, three questions decide whether it must be a separate
part:
    1. Does it move relative to the parts already assembled?
    2. Must it be of a different material (or isolated) from them?
    3. Must it be separate so the product can be assembled or serviced?
A part with three "no" answers is a candidate to combine with another part or to remove. The theoretical minimum
N_min counts the parts with at least one "yes" (and the base part).

    DFA index  E = N_min * t_a / t_ma,  t_a = 3 s (the book's ideal time per part), t_ma = total assembly time
    t_ma comes from the engineer's handling + insertion time per part (the book's tables); IDRIS holds no time
    table, so without a time for every part the index is not computed.

A design aid, not a pass/fail: the answer is a part count, candidates and the index, never a verdict.
"""
from ace_core import SolverSpec, Benchmark, register

IDEAL_TIME_S = 3.0
DIRS = ("+x", "-x", "+y", "-y", "+z", "-z", "other")
_OBJ = {"type": "object"}


def _bool(v, name, i):
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    raise ValueError(f"part {i + 1}: '{name}' must be true or false")


def _parts(p):
    raw = p.get("parts") or []
    if not raw:
        raise ValueError("give the parts of the assembly")
    out = []
    for i, r in enumerate(raw):
        if not isinstance(r, dict) or not str(r.get("name") or "").strip():
            raise ValueError(f"part {i + 1}: every part needs a name")
        qty = r.get("qty", 1)
        if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
            raise ValueError(f"part {i + 1}: qty must be a whole number of at least 1")
        d = str(r.get("insertion_direction") or "").lower() or None
        if d is not None and d not in DIRS:
            raise ValueError(f"part {i + 1}: insertion_direction must be one of {', '.join(DIRS)}")
        times = []
        for k in ("handling_s", "insertion_s"):
            v = r.get(k)
            if v is not None:
                v = float(v)
                if not 0 <= v <= 3600:
                    raise ValueError(f"part {i + 1}: {k} must be between 0 and 3600 s")
            times.append(v)
        out.append({"name": str(r["name"]).strip(), "qty": qty,
                    "moves": _bool(r.get("moves_relative"), "moves_relative", i),
                    "material": _bool(r.get("different_material"), "different_material", i),
                    "service": _bool(r.get("separate_for_service"), "separate_for_service", i),
                    "fastener": bool(r.get("is_fastener", False)), "spec": r.get("fastener_spec"),
                    "dir": d, "handling_s": times[0], "insertion_s": times[1]})
    return out


def _run(p):
    try:
        parts = _parts(p)
    except (ValueError, TypeError) as e:
        return {"ok": False, "errors": [str(e)]}
    n_total = sum(x["qty"] for x in parts)
    rows, candidates, unanswered = [], [], []
    n_min = 0
    for i, x in enumerate(parts):
        answers = (x["moves"], x["material"], x["service"])
        if i == 0:
            needed = 1                                # the base part: one of it is always needed
            why = "base part"
            extra = x["qty"] - 1
        elif None in answers and not any(a is True for a in answers):
            needed, why, extra = None, "not answered", None
            unanswered.append(x["name"])
        else:
            needed = x["qty"] if any(answers) else 0
            why = ", ".join(w for w, a in zip(("moves", "different material", "separate for assembly/service"),
                                              answers) if a) or "no reason to be separate"
            extra = x["qty"] - needed
        if needed is not None:
            n_min += needed
            if extra:
                candidates.append({"part": x["name"], "count": extra,
                                   "why": ("fastener: a candidate to replace by a snap, a press fit or an "
                                           "integral feature" if x["fastener"] else
                                           "no yes to the three questions: combine with a neighbour or remove")})
        rows.append({"part": x["name"], "qty": x["qty"], "theoretically_needed": needed, "reason": why,
                     "fastener": x["fastener"], "insertion_direction": x["dir"]})
    fasteners = [x for x in parts if x["fastener"]]
    specs = sorted({str(x["spec"]) for x in fasteners if x["spec"]})
    dirs = sorted({x["dir"] for x in parts[1:] if x["dir"]})
    warnings = ["A design aid (Boothroyd-Dewhurst questions), not a pass/fail: whether two parts can really be "
                "combined is the engineer's decision."]
    out = {"parts_total": n_total, "part_numbers": len(parts), "rows": rows, "candidates": candidates,
           "fasteners_total": sum(x["qty"] for x in fasteners), "fastener_variety": len(specs),
           "fastener_specs": specs, "insertion_directions": dirs, "ideal_time_s": IDEAL_TIME_S}
    if unanswered:
        out["theoretical_minimum"] = None
        warnings.append("The three questions are not answered for: " + ", ".join(unanswered)
                        + ". The theoretical minimum and the DFA index are not computed.")
    else:
        out["theoretical_minimum"] = n_min
        out["part_count_ratio"] = round(n_min / n_total, 4)
    if len(dirs) > 1:
        warnings.append(f"Parts go in from {len(dirs)} directions ({', '.join(dirs)}): every change turns the "
                        f"assembly over. One direction (usually from the top) is the easiest to assemble.")
    if len(specs) > 1:
        warnings.append(f"{len(specs)} different fastener specs: fewer sizes means fewer tools and fewer mix-ups.")
    have_times = all(x["handling_s"] is not None and x["insertion_s"] is not None for x in parts)
    if have_times:
        t_ma = sum((x["handling_s"] + x["insertion_s"]) * x["qty"] for x in parts)
        out["assembly_time_s"] = round(t_ma, 2)
        out["dfa_index"] = (round(out["theoretical_minimum"] * IDEAL_TIME_S / t_ma, 4)
                            if out["theoretical_minimum"] is not None and t_ma > 0 else None)
    else:
        out["assembly_time_s"] = None
        out["dfa_index"] = None
        warnings.append("No handling and insertion time for every part, so the DFA index is not computed (IDRIS "
                        "holds no time table; take the times from the Boothroyd-Dewhurst tables or a stopwatch).")
    return {"outputs": out, "checks": [], "warnings": warnings}


# Hand example (not from the book): base + cover + shaft that rotates + 4 identical screws + 1 label.
EX = {"parts": [
    {"name": "Base", "qty": 1, "handling_s": 2.0, "insertion_s": 1.5, "insertion_direction": "+z"},
    {"name": "Shaft", "qty": 1, "moves_relative": True, "different_material": False, "separate_for_service": False,
     "handling_s": 1.8, "insertion_s": 3.0, "insertion_direction": "-z"},
    {"name": "Cover", "qty": 1, "moves_relative": False, "different_material": False, "separate_for_service": True,
     "handling_s": 2.0, "insertion_s": 2.5, "insertion_direction": "-z"},
    {"name": "Screw M5x12", "qty": 4, "moves_relative": False, "different_material": False,
     "separate_for_service": False, "is_fastener": True, "fastener_spec": "ISO 4762 M5x12",
     "handling_s": 1.8, "insertion_s": 6.0, "insertion_direction": "-z"},
    {"name": "Label", "qty": 1, "moves_relative": False, "different_material": False, "separate_for_service": False,
     "handling_s": 1.5, "insertion_s": 4.0, "insertion_direction": "-z"},
]}
_TMA = 3.5 + 4.8 + 4.5 + 4 * 7.8 + 5.5

register(SolverSpec(
    name="dfa_assembly", version="0.1.0", domain="manufacturing", fidelity="L0",
    summary="IDRIS Buildease: design for assembly - part count against the Boothroyd-Dewhurst theoretical minimum, "
            "parts that could be combined or removed, fastener variety, insertion directions, and the DFA index "
            "when the engineer gives the assembly times. A design aid, never a pass/fail.",
    method="Boothroyd, Dewhurst & Knight (2011) ch. 3: the three minimum-part questions and E = N_min * 3 s / t_ma",
    schema={"parts": {"type": "array", "min_items": 1, "max_items": 2000, "items_rule": _OBJ, "required": True}},
    run=_run,
    benchmarks=[
        Benchmark("hand-example-dfa-index",
                  "Hand calculation of the book's formula (not a book example): base, rotating shaft, service "
                  "cover, 4 screws, label -> N_min = 3 of 8 parts, t_ma = 49.5 s, E = 3 x 3 / 49.5 = 0.1818",
                  EX, {"outputs.theoretical_minimum": 3, "outputs.assembly_time_s": _TMA,
                       "outputs.dfa_index": 3 * 3.0 / _TMA}, 1e-3),
    ],
    limitations=["the three questions are answered by the engineer; IDRIS does not read them from the CAD",
                 "no handling/insertion time table: the DFA index needs the engineer's times for every part",
                 "a design aid: no verdict"],
    example=EX,
))
