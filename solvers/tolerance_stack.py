"""1D tolerance stack-up: worst case and RSS (21 Dec 2026, Arya: the CAD features that were missing).

A loop of dimensions adds up to a gap: each dimension has a nominal, an upper and a lower deviation (signed, as on a
drawing: 20 +0.1/-0.05), and a direction (+1 when it opens the gap, -1 when it closes it).

    nominal gap      G0  = sum(s_i * n_i)
    worst case       Gmax = G0 + sum(s_i > 0 ? u_i : -l_i),   Gmin = G0 + sum(s_i > 0 ? l_i : -u_i)
    RSS (statistical) mean = sum(s_i * (n_i + (u_i + l_i) / 2)),  half-range = sqrt(sum(((u_i - l_i) / 2)^2))

Worst case is arithmetic and always holds. RSS assumes every dimension is independent, centred in its band and
normally distributed with the band = +/-3 sigma; it is named as that assumption, never as a guarantee.
"""
import math

from ace_core import SolverSpec, Benchmark, Check, register

DIM_RULE = {"type": "object"}


def _num(d, k, default=None):
    v = d.get(k, default)
    if v is None:
        raise ValueError(f"'{k}' is required")
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"'{k}' must be a number")
    if not math.isfinite(v):
        raise ValueError(f"'{k}' must be finite")
    return v


def stack(dims):
    rows, g0, wmax, wmin, mean, var = [], 0.0, 0.0, 0.0, 0.0, 0.0
    for i, d in enumerate(dims):
        if not isinstance(d, dict):
            raise ValueError(f"dimension {i + 1}: must be an object")
        n, u, lo = _num(d, "nominal"), _num(d, "upper", 0.0), _num(d, "lower", 0.0)
        s = _num(d, "direction", 1.0)
        if s not in (1.0, -1.0):
            raise ValueError(f"dimension {i + 1}: direction must be +1 (opens the gap) or -1 (closes it)")
        if u < lo:
            raise ValueError(f"dimension {i + 1}: the upper deviation {u:g} is below the lower {lo:g}")
        g0 += s * n
        wmax += u if s > 0 else -lo
        wmin += lo if s > 0 else -u
        mean += s * (n + (u + lo) / 2.0)
        var += ((u - lo) / 2.0) ** 2
        rows.append({"name": str(d.get("name") or f"dim {i + 1}")[:60], "nominal": n, "upper": u, "lower": lo,
                     "direction": int(s), "band": round(u - lo, 6)})
    half = math.sqrt(var)
    return {"dimensions": rows,
            "nominal_gap": round(g0, 6),
            "worst_case": {"max": round(g0 + wmax, 6), "min": round(g0 + wmin, 6),
                           "tolerance": round((wmax - wmin) / 2.0, 6)},
            "rss": {"mean": round(mean, 6), "max": round(mean + half, 6), "min": round(mean - half, 6),
                    "tolerance": round(half, 6),
                    "assumption": "independent dimensions, centred in their band, normal with band = +/-3 sigma"}}


def _run(p):
    dims = p.get("dimensions") or []
    if len(dims) < 2:
        return {"ok": False, "errors": ["a stack needs at least two dimensions"]}
    try:
        out = stack(dims)
    except ValueError as e:
        return {"ok": False, "errors": [str(e)]}
    checks, warnings = [], []
    gmin, gmax = p.get("required_min_gap"), p.get("required_max_gap")
    if gmin is not None:
        checks.append(Check("worst-case minimum gap", out["worst_case"]["min"], float(gmin), "mm", "min"))
        checks.append(Check("RSS minimum gap (statistical, not a guarantee)", out["rss"]["min"], float(gmin), "mm",
                            "min", status="not_checked"))
    if gmax is not None:
        checks.append(Check("worst-case maximum gap", out["worst_case"]["max"], float(gmax), "mm", "max"))
    if gmin is None and gmax is None:
        warnings.append("no required gap was given, so the stack is computed and not judged")
    return {"outputs": out, "checks": checks, "warnings": warnings}


SHAFT = {"dimensions": [
    {"name": "housing bore length", "nominal": 50.0, "upper": 0.1, "lower": 0.0, "direction": 1},
    {"name": "bearing width", "nominal": 15.0, "upper": 0.0, "lower": -0.12, "direction": -1},
    {"name": "spacer", "nominal": 20.0, "upper": 0.05, "lower": -0.05, "direction": -1},
    {"name": "bearing width", "nominal": 15.0, "upper": 0.0, "lower": -0.12, "direction": -1}],
    "required_min_gap": 0.0}

register(SolverSpec(
    name="tolerance_stack", version="1.0.0", domain="machine_elements", fidelity="L0",
    summary="1D tolerance stack-up of a dimension loop: nominal gap, worst-case limits and RSS (statistical) limits, "
            "each dimension with its signed deviations and direction.",
    method="Arithmetic worst case (sum of the extreme deviations, always holds) and root-sum-square of the half "
           "bands about the shifted mean (assumes independent, centred, normal dimensions with band = +/-3 sigma)",
    schema={
        "dimensions": {"type": "array", "min_items": 2, "max_items": 60, "items_rule": DIM_RULE, "required": True},
        "required_min_gap": {"type": "number", "unit": "mm"},
        "required_max_gap": {"type": "number", "unit": "mm"},
    },
    run=_run,
    benchmarks=[
        Benchmark("hand-shaft-stack",
                  "Hand calculation, not a published benchmark: 50 +0.1/0 - 15 0/-0.12 - 20 +/-0.05 - 15 0/-0.12 gives "
                  "a 0 mm nominal gap, worst case 0.39 / -0.05 mm",
                  SHAFT, {"outputs.worst_case.max": 0.39, "outputs.worst_case.min": -0.05}, 1e-6),
    ],
    limitations=["one direction only (a 1D loop): angles, form and position tolerances are not projected",
                 "RSS is a statistical estimate under its stated assumption, not a guarantee; worst case decides",
                 "the loop and the directions are the engineer's; IDRIS does not find the loop in the model"],
    example=SHAFT,
))
