"""Analysis endpoints in the UI team's format (spec "Spesifikasi API /fea", 2026-10-13).

    POST /fea            body = variant + user choices  -> {"success", "status", "job_id"} or result
    GET  /fea/{job_id}   -> {"success", "status": queued|running|done|failed, "stage", "progress",
                             "result" | "error"}

/modal, /cfd (thermal) and /review follow the same pattern (entries in ANALYSES).
Internally every analysis is an ordinary ACE solver; this module only adapts the shape.
"""
from . import registry, jobs, SOLVER_VERSION

SYNC_ELEMENT_HINT = {"coarse"}      # small meshes may be answered directly with ?sync=1


def _evidence(env):
    try:
        from physics.evidence import EVIDENCE
        return EVIDENCE.get(env.get("solver"))
    except Exception:
        return None


def _fea_result(env):
    o = env["outputs"]
    return {"surface": o["surface"], "yield_mpa": o["yield_mpa"], "mesh": o["mesh"],
            "solve_time_s": o["solve_time_s"], "applied_loads": o["applied_loads"],
            "warnings": env["warnings"],
            # extra (UI may ignore): verdict and engineering summary from the ACE envelope
            "verdict": env["verdict"], "checks": env["checks"], "material": o["material"],
            "summary": {"max_von_mises_mpa": o["max_von_mises_MPa"],
                        "max_displacement_mm": o["max_displacement_mm"],
                        "min_safety_factor": o["min_safety_factor"],
                        "margin_of_safety": o.get("margin_of_safety"), "factor_of_safety": o.get("factor_of_safety")},
            "model": o["model"], "solver": f"{env['solver']} {env['version']}",
            "options": o.get("options", []), "outer_size_mm": o.get("outer_size_mm"),
            "fits_envelope": o.get("fits_envelope"), "mesh_convergence": o.get("mesh_convergence"),
            "method": env["method"], "limitations": env["limitations"], "evidence": _evidence(env)}


def _common(env, o):
    return {"evidence": _evidence(env), "warnings": env["warnings"], "verdict": env["verdict"], "checks": env["checks"],
            "solver": f"{env['solver']} {env['version']}", "method": env["method"],
            "limitations": env["limitations"]}


def _modal_result(env):
    o = env["outputs"]
    return {"surface": o["surface"], "mesh": o["mesh"], "solve_time_s": o["solve_time_s"],
            "frequencies_hz": o["frequencies_hz"], "excitations_hz": o["excitations_hz"],
            "eigen_method": o["eigen_method"], "housing_mass_kg": o["housing_mass_kg"],
            "speed_map": o.get("speed_map", []), "options": o.get("options", []),
            "material": o["material"], **_common(env, o)}


def _thermal_result(env):
    o = env["outputs"]
    keep = ("oil_temp_c", "heat_dissipated_w", "heat_generated_w", "max_surface_temp_c",
            "mean_outer_surface_temp_c", "h_oil_w_m2k", "h_outer_convection_w_m2k",
            "h_outer_radiation_w_m2k", "area_outer_m2", "area_wetted_m2", "material", "conductivity_w_mk",
            "target_oil_temp_c", "fixes", "options", "surface_area_m2", "heat_to_housing_w",
            "oil_cooler_w", "housing_box_mm", "housing_scale", "fins", "efficiency_total", "oil_limit_c",
            "goal_report", "best_without_assumption", "closest_without_assumption", "validation",
            "outer_size_mm", "fits_envelope", "loss_model", "power_loss")
    return {"surface": o["surface"], "mesh": o["mesh"], "solve_time_s": o["solve_time_s"],
            **{k: o[k] for k in keep}, **_common(env, o)}


def _review_result(env):
    o = env["outputs"]
    return {"findings": o["findings"], "counts": o["counts"], "checked_parts": o["checked_parts"],
            "solve_time_s": o["solve_time_s"], **_common(env, o)}


def _part_result(env):
    o = env["outputs"]
    # the same findings the chat shows, so a number reviewed in the studio and a number quoted in the
    # chat come from one rule set (ai/review.py)
    from ai import review as REVIEW
    findings = REVIEW.review_part(o)
    # the criterion travels with the numbers: which stress was compared with which strength, and what it is called
    return {"surface": o["surface"], "yield_mpa": o["yield_mpa"], "mesh": o["mesh"], "material": o["material"],
            "criterion": o.get("criterion"), "strength_mpa": o.get("strength_MPa"),
            "critical_stress_mpa": o.get("critical_stress_MPa"), "safety_note": o.get("safety_note"),
            "max_principal_mpa": o.get("max_principal_MPa"), "min_principal_mpa": o.get("min_principal_MPa"),
            "review": findings, "review_summary": REVIEW.summary(findings),
            "solve_time_s": o["solve_time_s"], "applied_loads": o["applied_loads"], "reaction_n": o["reaction_N"],
            "summary": {"max_von_mises_mpa": o["max_von_mises_MPa"], "von_mises_p995_mpa": o["von_mises_p995_MPa"],
                        "max_principal_mpa": o.get("max_principal_MPa"),
                        "critical_stress_mpa": o.get("critical_stress_MPa"),
                        "strength_mpa": o.get("strength_MPa"),
                        "criterion": (o.get("criterion") or {}).get("id"),
                        "criterion_label": (o.get("criterion") or {}).get("label"),
                        "safety_note": o.get("safety_note"),
                        "max_displacement_mm": o["max_displacement_mm"], "min_safety_factor": o["min_safety_factor"],
                        "margin_of_safety": o["margin_of_safety"], "factor_of_safety": o["design_factor"],
                        "mass_kg": o["mass_kg"],
                        # P0-A: a screening result is named in the summary, where the Studio reads it, so the SF can
                        # never be shown green on a number that was not checked against a second mesh.
                        "screening": bool(o.get("screening")), "screening_reason": o.get("screening_reason")},
            "volume": o["volume"], "equilibrium_error": o["equilibrium_error"],
            "mesh_convergence": o.get("mesh_convergence"),
            "screening": bool(o.get("screening")), "screening_reason": o.get("screening_reason"),
            **_common(env, o)}


def _weldment_result(env):
    o = env["outputs"]
    return {"surface": o["surface"], "yield_mpa": o["yield_mpa"], "mesh": o["mesh"], "material": o["steel"],
            "solve_time_s": o["solve_time_s"], "applied_loads": o["applied_loads"], "reaction_n": o["reaction_N"],
            "supports": o["supports"], "dimensions_mm": o["dimensions_mm"],
            "summary": {"max_von_mises_mpa": o["max_von_mises_MPa"], "von_mises_p99_mpa": o["von_mises_p99_MPa"],
                        "max_von_mises_sheet_mpa": o["max_von_mises_sheet_MPa"],
                        "max_von_mises_ribs_mpa": o["max_von_mises_ribs_MPa"],
                        "max_displacement_mm": o["max_displacement_mm"], "min_safety_factor": o["min_safety_factor"],
                        "safety_factor_p99": o["safety_factor_p99"], "margin_of_safety": o["margin_of_safety"],
                        "factor_of_safety": o["design_factor"], "mass_kg": o["mass_kg"]},
            "equilibrium_error": o["equilibrium_error"], "mesh_convergence": o.get("mesh_convergence"),
            **_common(env, o)}


ANALYSES = {
    "/weldment-check": {"solver": "fea_plow_blade", "adapt": _weldment_result},
    "/part-check": {"solver": "fea_part_3d", "adapt": _part_result},
    "/fea": {"solver": "fea_housing_3d", "adapt": _fea_result},
    "/modal": {"solver": "modal_housing_3d", "adapt": _modal_result},
    "/cfd": {"solver": "thermal_housing_3d", "adapt": _thermal_result},
    "/review": {"solver": "review_gearbox", "adapt": _review_result},
}


def _error_text(env):
    errs = env.get("errors") or ["Unknown solver error"]
    return " ".join(str(e) for e in errs)


def _err_text(err):
    return str(err.get("error") or "") if isinstance(err, dict) else str(err)


def _err_state(err):
    """The state a failed run carries, when it has one (`waking`), so the Studio asks for a retry."""
    if not isinstance(err, dict) or not err.get("state"):
        return {}
    return {"state": err["state"], "retry_after_s": int(err.get("retry_after_s") or 30)}


# ------------------------------------------------------------------ rule 6 (29 Nov 2026): analysis states
# Every endpoint answers with exactly one of running / needs_input / unavailable. `running` is the vocabulary for a
# run that produced numbers: the numbers travel with the source they were computed with. A run that did not happen
# is `unavailable`, with the solver's own reason - it never appears as a pass.
def analysis_block(base: str, res) -> dict | None:
    """The rule-6 block for a finished result, or None when it produced no number to label."""
    try:
        import design_rules as R
    except ImportError:
        return None
    res = res if isinstance(res, dict) else {}
    summary = res.get("summary") if isinstance(res.get("summary"), dict) else {}
    solver = str(res.get("solver_version") or res.get("solver") or "the solver")
    nums = []
    for key, unit in (("max_von_mises_mpa", "MPa"), ("critical_stress_mpa", "MPa"),
                      ("min_safety_factor", "safety factor"), ("max_displacement_mm", "mm")):
        if summary.get(key) is not None:
            nums.append(R.label_number(summary[key], R.COMPUTED, standard=f"{solver}: {key}", unit=unit))
    if not nums:
        return None
    try:
        return R.analysis_state(R.RUNNING, numbers=nums, endpoint=f"POST {base}")
    except (R.UnlabelledNumber, ValueError):
        return None


def unavailable_state(base: str, reason) -> dict:
    """The rule-6 block for a run that did not happen: the solver's own reason, never a silent pass."""
    text = str(reason or "").strip() or "the solver gave no reason"
    try:
        import design_rules as R
        return R.analysis_state(R.UNAVAILABLE, reason=text, endpoint=f"POST {base}")
    except Exception:
        return {"state": "unavailable", "reason": text, "endpoint": f"POST {base}"}


def _runner(spec, payload, base=""):
    # The UI may send the whole variant object (name, tag, scores, mass, ...). Keep only the
    # fields this solver understands and report the rest instead of rejecting the request.
    solver = registry.get(spec["solver"])
    known = set(solver.schema)
    mats = payload.get("materials") if isinstance(payload, dict) else None
    if isinstance(mats, dict) and mats.get("housing") and "housing_material" not in payload \
            and "housing_material" in known:
        payload = {**payload, "housing_material": mats["housing"]}       # variant from /generate-variants
    payload = {k: v for k, v in payload.items() if k != "materials"}
    ignored = sorted(k for k in payload if k not in known)
    clean = {k: v for k, v in payload.items() if k in known}

    def fn(progress):
        env = registry.run(spec["solver"], clean, on_progress=progress)
        if not env.get("ok"):
            # A solver can name a state that is not a failure - a worker that is starting (cold start) is `waking`.
            # The state travels with the error so the Studio can ask the engineer to wait and run again.
            o = env.get("outputs") if isinstance(env.get("outputs"), dict) else {}
            if o.get("state"):
                return None, {"error": _error_text(env), "state": o.get("state"),
                              "retry_after_s": o.get("retry_after_s")}
            return None, _error_text(env)
        res = spec["adapt"](env)
        res["solver_version"] = SOLVER_VERSION
        block = analysis_block(base or str(spec.get("solver") or ""), res)
        if block:
            res["analysis"] = block
        if ignored:
            res["warnings"] = list(res.get("warnings", [])) + [f"Fields not used by this solver: {ignored}"]
        return res, None
    return fn


def handle_post(path, payload):
    base, _, query = path.partition("?")
    spec = ANALYSES.get(base.rstrip("/"))
    if spec is None:
        return None
    if not isinstance(payload, dict):
        return 400, {"success": False, "status": "failed", "error": "Request body must be a JSON object."}
    if "sync=1" in query:
        res, err = _runner(spec, payload, base)(lambda *a, **k: None)
        if err:
            body = {"success": False, "status": "failed", "error": _err_text(err),
                    "analysis": unavailable_state(base, _err_text(err))}
            return 400, {**body, **_err_state(err)} if _err_state(err) else body
        return 200, {"success": True, "status": "done", "result": res}
    job_id = jobs.submit(base, _runner(spec, payload, base))
    if job_id is None:
        return 503, {"success": False, "status": "failed",
                     "error": "The solver queue is full. Please retry in a minute.",
                     "analysis": unavailable_state(base, "the solver queue is full")}
    return 202, {"success": True, "status": "queued", "job_id": job_id, "stage": "Queued", "progress": 0.0}


def handle_get(path):
    base = path.split("?")[0].rstrip("/")
    for prefix in ANALYSES:
        if base.startswith(prefix + "/"):
            job_id = base[len(prefix) + 1:]
            j = jobs.status(job_id)
            if j is None:
                return 404, {"success": False, "status": "failed",
                             "error": "Job not found (it may have expired or the server restarted). Please run again."}
            body = {"success": j["status"] != "failed", "status": j["status"], "job_id": job_id,
                    "stage": j.get("stage"), "progress": j.get("progress")}
            if j["status"] == "done":
                body["result"] = j["result"]
                block = (j["result"] or {}).get("analysis") if isinstance(j["result"], dict) else None
                if block:
                    body["analysis"] = block
            if j["status"] == "failed":
                body["error"] = j.get("error")
                body["analysis"] = unavailable_state(prefix, j.get("error"))
                if j.get("error_state"):
                    body["state"] = j["error_state"]
                    body["retry_after_s"] = j.get("retry_after_s") or 30
            return 200, body
    return None
