"""One variant, six honest statuses instead of one word that says everything and nothing.

Evidence (uji 5 Dec 2026, commit `2e7aa0a`): the payload carried `built: true, ok: true` next to
`status: "not_checked"` and `exportable: false`. The Studio showed "failed" for a variant nobody had measured,
then "not checked" for the same card. A reader could take either reading, and neither was the truth.

The six fields this module answers, each from evidence and never from a recipe alone:

    preview_ready       a preview exists and is not a broken one (`preview.state == "ok"`)
    recipe_validated    the brief's feature contract matched the recipe (`brief_contract.compare`)
    geometry_built      the KERNEL produced a solid; `built: true` from the recipe is not enough (rule 5)
    geometry_measured   the kernel measured numbers that the given sizes were compared with (rule 11)
    dfm_status          pass | fail | not_checked | unavailable | running, from the DFM table's own checks
    fea_status          pass | fail | needs_input | not_checked | unavailable, from the strength analysis

`why` keeps the reason for every `False` / non-pass, so the Studio can write "belum dicek" with its reason
instead of "failed". Nothing here measures anything: it only reads what the build and its checks produced.
"""
from __future__ import annotations

_DFM_PASS = ("pass", "done", "ok")


def _preview(row: dict) -> dict:
    return row.get("preview") if isinstance(row.get("preview"), dict) else {}


def preview_ready(row: dict) -> bool:
    """A normal preview (template outline or sketch), never a broken one labelled `preview rusak`."""
    p = _preview(row)
    return bool(p.get("state") == "ok" and not p.get("broken") and not p.get("sketch_error"))


def _kernel(row: dict) -> dict:
    k = row.get("kernel") if isinstance(row.get("kernel"), dict) else {}
    if not k:
        m = row.get("measure") if isinstance(row.get("measure"), dict) else {}
        k = m.get("kernel") if isinstance(m.get("kernel"), dict) else {}
    return k


def geometry_built(row: dict) -> bool:
    """True only when the kernel returned a solid. The recipe saying `built` is not evidence (rule 5)."""
    if not row.get("built"):
        return False
    k = _kernel(row)
    if k.get("state") in ("ok", "built") or k.get("solid") is True:
        return True
    vol = k.get("volume_mm3") or k.get("volume")
    if isinstance(vol, (int, float)) and vol > 0:
        return True
    wl = row.get("work_loop") if isinstance(row.get("work_loop"), dict) else {}
    checks = wl.get("checks") if isinstance(wl.get("checks"), dict) else {}
    # The work loop only has checks after the server kernel built and measured the part; `not_checked` means the
    # kernel never ran (or the brief had no given number), and that is not a built geometry.
    if str(wl.get("status") or "") in ("done", "not_finished") and (
            checks.get("passed") or checks.get("failed") or checks.get("unmeasured")):
        return True
    m = row.get("measure") if isinstance(row.get("measure"), dict) else {}
    if str(m.get("state") or "") == "running" and (m.get("numbers") or m.get("measured")):
        return True
    return False


def geometry_measured(row: dict) -> bool:
    """True when the kernel measured numbers, whatever their verdict: measured is not passed."""
    wl = row.get("work_loop") if isinstance(row.get("work_loop"), dict) else {}
    checks = wl.get("checks") if isinstance(wl.get("checks"), dict) else {}
    for c in (checks.get("checks") or []) if isinstance(checks.get("checks"), list) else []:
        if isinstance(c, dict) and str(c.get("state") or c.get("status") or "") in ("pass", "fail", "measured"):
            return True
    # `passed` / `failed` are counters the work loop only keeps for a number it really measured; `unmeasured`
    # alone is not a measurement.
    if checks.get("passed") or checks.get("failed"):
        return True
    m = row.get("measure") if isinstance(row.get("measure"), dict) else {}
    return bool(m.get("measured") or (m.get("state") == "running" and m.get("numbers")))


def _dfm(row: dict) -> dict:
    for key in ("dfm", "checks"):
        got = row.get(key)
        if isinstance(got, dict) and ("checks" in got or "state" in got or "failed" in got):
            return got
    return {}


def dfm_status(row: dict) -> str:
    d = _dfm(row)
    state = str(d.get("state") or "").lower()
    checks = d.get("checks") if isinstance(d.get("checks"), list) else []
    if any(isinstance(c, dict) and c.get("status") == "fail" for c in checks) or d.get("failed"):
        return "fail"
    if state in ("unavailable", "not_available", "not_run"):
        return "unavailable"
    if state in ("needs_input",):
        return "needs_input"
    if any(isinstance(c, dict) and c.get("status") == "pass" for c in checks):
        return "pass"
    if state == "running" and not d.get("failed"):
        # The DFM table ran and no check it could measure failed; `why` says which checks it could not measure.
        return "pass"
    if state in ("not_built", "not_checked", ""):
        return "not_checked"
    if state in _DFM_PASS:
        return "pass" if not checks else ("pass" if any(
            isinstance(c, dict) and c.get("status") == "pass" for c in checks) else "not_checked")
    return state if state in ("fail", "pass", "running") else "not_checked"


def fea_status(row: dict) -> str:
    f = row.get("fea") or row.get("strength") or {}
    if not isinstance(f, dict):
        return "not_checked"
    state = str(f.get("state") or "").lower()
    if state in ("fail", "failed"):
        return "fail"
    if state in ("needs_input", "needs input"):
        return "needs_input"
    if state in ("pass", "running", "done", "ok"):
        return "pass"
    if state in ("unavailable", "not_available"):
        return "unavailable"
    return "not_checked"


def _recipe(row: dict):
    """True / False / None: validated, a mismatch, or nothing to validate yet."""
    cad = row.get("cad") if isinstance(row.get("cad"), dict) else {}
    got = row.get("recipe_validated")
    if isinstance(got, bool):
        return got
    status = row.get("recipe_status") or cad.get("recipe_status")
    if status:
        return str(status) == "validated"
    if row.get("ok") is True and cad.get("feature_tree"):
        return None                    # built, but nobody compared it with the brief
    return None


def statuses(row: dict) -> dict:
    """The six fields plus the reasons and the not-checked list for one variant row."""
    row = row if isinstance(row, dict) else {}
    why, not_checked = {}, []
    preview = preview_ready(row)
    if not preview:
        p = _preview(row)
        why["preview_ready"] = str(p.get("reason") or p.get("sketch_error")
                                   or "no preview was drawn for this variant")[:300]
        not_checked.append("preview: " + why["preview_ready"])
    recipe = _recipe(row)
    if recipe is False:
        contract = row.get("contract") if isinstance(row.get("contract"), dict) else {}
        bits = [m.get("why") for m in (contract.get("mismatches") or []) if isinstance(m, dict)]
        why["recipe_validated"] = ("; ".join(str(b) for b in bits[:3])
                                   or "the recipe does not match the brief's own features")[:400]
        not_checked.append("recipe: " + why["recipe_validated"])
    built = geometry_built(row)
    if not built:
        wl = row.get("work_loop") if isinstance(row.get("work_loop"), dict) else {}
        why["geometry_built"] = str(row.get("error") or wl.get("message")
                                    or "the CAD kernel did not return a solid for this variant")[:300]
        not_checked.append("geometry: " + why["geometry_built"])
    measured = geometry_measured(row)
    if not measured and built:
        why["geometry_measured"] = "the kernel built the part but no given size was measured against it"
        not_checked.append("measurement: " + why["geometry_measured"])
    dstat, fstat = dfm_status(row), fea_status(row)
    if dstat != "pass":
        d = _dfm(row)
        why["dfm_status"] = str(d.get("reason") or d.get("message")
                                or ("no DFM check has run" if dstat == "not_checked" else ""))[:300] or None
        if dstat in ("not_checked", "unavailable", "needs_input"):
            not_checked.append(f"DFM: {dstat}" + (f" ({why['dfm_status']})" if why.get("dfm_status") else ""))
    if fstat != "pass":
        f = row.get("fea") or row.get("strength") or {}
        why["fea_status"] = str((f or {}).get("reason") or (f or {}).get("message")
                                or ("no strength analysis ran" if fstat == "not_checked" else ""))[:300] or None
        if fstat in ("not_checked", "unavailable", "needs_input"):
            not_checked.append(f"strength: {fstat}" + (f" ({why['fea_status']})" if why.get("fea_status") else ""))
    return {"preview_ready": preview, "recipe_validated": recipe, "geometry_built": built,
            "geometry_measured": measured, "dfm_status": dstat, "fea_status": fstat,
            "why": {k: v for k, v in why.items() if v}, "not_checked": not_checked}


def apply(row: dict) -> dict:
    """Merge the six fields into a variant row, without erasing the status words the row already carries."""
    out = dict(row or {})
    out.update(statuses(out))
    return out


def job_statuses(rows: list, questions=None, stopped: bool = False) -> dict:
    """The same six fields for the whole job, from its variants.

    `recipe_validated` is False as soon as one built variant's recipe does not match the brief; None when nothing
    has been built yet (nothing to validate). `geometry_built` / `geometry_measured` are True only when a kernel
    really did the work. No branch turns `not_checked` into a pass.
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    each = [statuses(r) for r in rows]
    recipes = [s["recipe_validated"] for s in each if s["recipe_validated"] is not None]
    recipe = (all(recipes) if recipes else None)
    out = {"preview_ready": any(s["preview_ready"] for s in each),
           "recipe_validated": recipe,
           "geometry_built": any(s["geometry_built"] for s in each),
           "geometry_measured": any(s["geometry_measured"] for s in each),
           "dfm_status": ("pass" if any(s["dfm_status"] == "pass" for s in each)
                          else "fail" if any(s["dfm_status"] == "fail" for s in each)
                          else "not_checked"),
           "fea_status": ("pass" if any(s["fea_status"] == "pass" for s in each)
                          else "fail" if any(s["fea_status"] == "fail" for s in each)
                          else "needs_input" if any(s["fea_status"] == "needs_input" for s in each)
                          else "not_checked")}
    why, not_checked = {}, []
    if not out["preview_ready"]:
        why["preview_ready"] = str((rows[0].get("preview") or {}).get("reason") if rows else
                                  "the job produced no preview")[:300]
    if recipe is False:
        bad = [m for s in each if s["recipe_validated"] is False for m in [s["why"].get("recipe_validated")] if m]
        why["recipe_validated"] = "; ".join(bad[:3])[:400] or "a recipe does not match the brief"
    if not out["geometry_built"]:
        why["geometry_built"] = "no variant was built by the CAD kernel"
    if stopped:
        why["stopped"] = "stopped by the engineer"
    # Rule 4: an assumed value (an advisory question with `blocking: False`) is not a reason the job stopped.
    questions = [q for q in (questions or []) if isinstance(q, dict) and q.get("blocking") is not False]
    if questions:
        why["needs_input"] = "; ".join(str(q.get("question") or q.get("k")) for q in questions[:3])[:400]
    for s, r in zip(each, rows):
        not_checked.extend(s["not_checked"][:2])
    out["why"] = {k: v for k, v in why.items() if v}
    out["not_checked"] = not_checked[:12]
    return out


# ------------------------------------------------------------------ Part 5 (6 Dec 2026): one status for events, root and UI
def built(row: dict) -> bool:
    """`built` is true only when the kernel returned a solid **and** measured something on it (rule 5).

    "built (code), 0 feature steps" is not a build: a variant whose geometry exists but whose given sizes were never
    measured has nothing anyone can judge, so it stays unbuilt while `geometry_built` still says the solid exists.
    """
    return bool(geometry_built(row) and geometry_measured(row))


def apply(row: dict) -> dict:                        # noqa: F811 - replaces the 5 Dec version below
    """Merge the six fields, the reasons and the one `built` into a row; every reader uses this."""
    out = dict(row or {})
    out.update(statuses(out))
    out["kernel_built"] = geometry_built(out)
    out["built"] = built(out)
    if out["kernel_built"] and not out["built"]:
        out.setdefault("why", {})
        out["why"]["built"] = "the kernel built a solid, but no given size was measured on it"
    return out


def event_fields(row: dict) -> dict:
    """The status fields an event carries, taken from the same row: an event can never disagree with the root."""
    st = apply(row)
    return {"built": st["built"], "geometry_built": st["geometry_built"],
            "geometry_measured": st["geometry_measured"], "preview_ready": st["preview_ready"],
            "recipe_validated": st["recipe_validated"], "dfm_status": st["dfm_status"],
            "fea_status": st["fea_status"], "status_why": st.get("why") or {}}


def variant_done(row: dict) -> bool:
    """One variant is done when the kernel built it, measured it, and every contract item passed on it.

    A variant is not a pass because its recipe says `built`: `built()` already needs the kernel's solid and a
    measurement, and this adds the judge's own verdict for that variant (`check.done` / `result.done`).
    """
    if not built(row):
        return False
    contract = row.get("contract") if isinstance(row.get("contract"), dict) else {}
    if row.get("recipe_validated") is False or contract.get("mismatches"):
        return False
    for key in ("check", "result"):
        got = row.get(key)
        if isinstance(got, dict) and "done" in got:
            return bool(got.get("done"))
    # A row from the work loop (no contract result of its own) was judged by the loop itself: its own `done` is
    # then the verdict, and `not_finished` / `not_checked` are not.
    wl = row.get("work_loop") if isinstance(row.get("work_loop"), dict) else {}
    return str(wl.get("status") or row.get("status") or "") == "done"


def root(rows: list, questions=None, stopped: bool = False, ai_unavailable: bool = False) -> dict:
    """The root job's status, from its variants and nothing else.

    `built` is the number of variants whose kernel solid was measured. `state` is `done` when **at least one**
    variant is built, measured and passes every item of its contract; a variant that failed does not sink the job,
    it keeps its own status and its own reason. Before this (PR #124) every variant had to be done, which called a
    job unfinished while one good design sat in it. `ai_unavailable`, `stopped` and `not_finished` stay their own
    honest states, and no branch turns an unmeasured variant into a pass.
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    each = [apply(r) for r in rows]
    js = job_statuses(rows, questions=questions, stopped=stopped)
    n_built = sum(1 for r in each if r["built"])
    done_rows = [r for r in rows if variant_done(r)]
    open_items = [x for r in each for x in (r.get("status_not_checked") or [])]
    state = "done"
    if ai_unavailable:
        state, reason = "ai_unavailable", "the AI provider is not configured on this server"
    elif stopped:
        state, reason = "stopped", "stopped by the engineer"
    elif not rows:
        state, reason = "not_finished", "the job has no variants"
    elif done_rows:
        reason = None                     # one design passed every item: the job is done, the others keep their word
    elif n_built < len(each):
        state, reason = "not_finished", f"{n_built} of {len(each)} variants were built and measured"
    elif open_items:
        state, reason = "not_checked", open_items[0]
    else:
        state, reason = "not_finished", (f"{len(each)} of {len(each)} variants were built and measured, and none "
                                         f"passed every contract item")
    return {"state": state, "reason": reason, "built": n_built, "variants": len(each),
            "done_variants": len(done_rows),
            **{k: js[k] for k in ("preview_ready", "recipe_validated", "geometry_built", "geometry_measured",
                                  "dfm_status", "fea_status")},
            "why": js["why"], "not_checked": js["not_checked"]}
