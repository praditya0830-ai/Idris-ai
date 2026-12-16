"""GET /capabilities and GET /v1/capabilities: one page that says what IDRIS can really build, measure and refuse.

P6 of 14 Dec 2026 (Tim solver): an agent that talks to IDRIS needs three things before it writes anything - the steps
the builder accepts, the tables the numbers come from, and the DFM rules with their sources - and it must be able to
read them from one address. The solver declarations of `GET /solvers/tools` come along under `solvers`, so a caller
does not have to know a second route.

Nothing here is invented or summarised: every list and number is read from the module that owns it (cad_steps,
feature_recipe, physics/catalog, physics/dfm_rules, ace_core.registry). A rule that carries no source says so.
"""

from __future__ import annotations


def _json_safe(value):
    """Tuples to lists and sets to sorted lists, so the answer is plain JSON whatever the module used."""
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_json_safe(v) for v in value)
    return value


def builder() -> dict:
    """The steps the CAD builder really builds, in the Studio's words and in the worker's."""
    import cad_steps
    import feature_recipe

    return {
        "worker_types": list(cad_steps.WORKER_TYPES),
        "studio_types": sorted(feature_recipe.ALLOWED),
        "studio_to_worker": dict(feature_recipe.STUDIO_TYPES),
        "note": ("a step the worker cannot build is refused by name and reason (cad_steps.Unbuildable); an analysis "
                 "step (motion, sizes, curv) changes no geometry and is reported as dropped, not built"),
    }


def tables() -> dict:
    """The tables the numbers come from, with their sources."""
    from physics import catalog, dfm_rules

    metric = {}
    for size, row in catalog.METRIC.items():
        # E5 of 15 Dec 2026: ISO 273 rows are (pitch, tap, fine, medium, coarse); fine/coarse were swapped.
        pitch, tap, fine, medium, coarse = row
        metric[size] = {"pitch_mm": pitch, "tap_drill_mm": tap,
                        "clearance_iso273_mm": {"coarse": coarse, "medium": medium, "fine": fine}}
    return {
        "hole_sizes": {
            "bolts": metric,
            "clearance_series_default": "medium",
            "sources": {k: catalog.SOURCES[k] for k in ("clearance", "pitch_tap") if k in catalog.SOURCES},
            "note": "a bolt named in a brief is a clearance hole (ISO 273 medium) unless the brief says tapped",
        },
        "wall_min_mm": dfm_rules.WALL_MIN_MM,
        "wall_table": {"id": dfm_rules.WALL_TABLE_ID, "basis": dfm_rules.WALL_TABLE_BASIS},
        "drill_mm": list(dfm_rules.DRILL_MM),
        "drill_source": dfm_rules.DRILL_SOURCE,
        "drill_source_status": dfm_rules.DRILL_SOURCE_STATUS,
        "weld_min_fillet_mm": [list(x) for x in dfm_rules.WELD_MIN_FILLET_MM],
        "weld_source": dfm_rules.WELD_SOURCE,
        "sheet_bend": dfm_rules.SHEET_BEND_RULE,
        "sheet_hole_bend": dfm_rules.SHEET_HOLE_BEND_RULE,
    }


def _rule(name: str, table: dict, status: str) -> dict:
    """One rule of a table module: its own rows, under a short id, with the module's own id kept as `rule_id`."""
    row = {k: v for k, v in dict(table).items() if k != "id"}
    return {"id": name, "rule_id": table.get("id"), **row, "status": status}


def dfm() -> dict:
    """The DFM rules, each with its limit, its source and whether that source is verified."""
    from physics import dfm_rules

    rules = [
        {"id": "inside_corner", "limit_mm": dfm_rules.INSIDE_CORNER_MIN_MM,
         "source": dfm_rules.INSIDE_CORNER_SOURCE, "status": dfm_rules.UNVERIFIED},
        {"id": "wall_min", "value_mm": dfm_rules.WALL_MIN_MM, "source": dfm_rules.WALL_TABLE_BASIS,
         "status": dfm_rules.VERIFIED_SERIES},
        {"id": "weld_min_fillet", "value": [list(x) for x in dfm_rules.WELD_MIN_FILLET_MM],
         "source": dfm_rules.WELD_SOURCE, "status": dfm_rules.VERIFIED_SERIES},
        {"id": "drill_series", "value_mm": list(dfm_rules.DRILL_MM), "source": dfm_rules.DRILL_SOURCE,
         "status": dfm_rules.DRILL_SOURCE_STATUS},
        _rule("sheet_bend", dfm_rules.SHEET_BEND_RULE, dfm_rules.VERIFIED_SERIES),
        _rule("sheet_hole_bend", dfm_rules.SHEET_HOLE_BEND_RULE, dfm_rules.VERIFIED_SERIES),
        _rule("cavity", dfm_rules.CAVITY_RULE, dfm_rules.UNVERIFIED),
    ]
    return {
        "rules": rules,
        "not_checked_from_parameters": list(dfm_rules.NOT_CHECKED_FROM_PARAMS),
        "note": ("POST /dfm/part measures a mesh; a rule whose source is not verified is reported as a guideline, "
                 "never as a pass"),
    }


def solvers() -> dict | None:
    """What GET /solvers/tools returns, under its own field. None (with a reason) when the registry cannot answer."""
    try:
        from ace_core import http_routes

        res = http_routes.handle_get("/solvers/tools")
        if res and isinstance(res, tuple) and len(res) == 2:
            return res[1]
    except Exception as e:              # pragma: no cover - never break the capabilities page
        return {"error": f"{type(e).__name__}: {e}", "function_declarations": []}
    return None


def get() -> dict:
    """The whole answer: version, builder, tables, DFM rules, and the solver declarations."""
    return _json_safe({"version": 1,
                       "builder": builder(),
                       "tables": tables(),
                       "dfm": dfm(),
                       "solvers": solvers(),
                       "note": ("every number comes from the module that owns it; a rule without a verified source "
                                "says so, and an unbuildable step is refused instead of approximated")})
