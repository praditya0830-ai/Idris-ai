"""Part 3 and 4 of the 5 Dec 2026 enclosure test: one honest word per step, and a broken preview is not a result.

Evidence (commit `2e7aa0a`): the payload carried `built: true, ok: true` next to `status: "not_checked"` and
`exportable: false`, and the Studio showed "failed" for a variant nobody had measured. Four previews carried
`sketch_error` with numbers that were not in the design basis and looked exactly like normal previews.

Held here: `geometry_built` needs the kernel, not the recipe; `recipe_validated` needs the brief's contract;
`dfm_status` and `fea_status` are their own words; a `not_checked` stage is never `failed`; and a preview with
`sketch_error` is `state: broken`, label `preview rusak`, with its reason, and never counts as `preview_ready`.
Rules 5, 6, 10 and 11 of `specs/aturan-desain-idris.md`.
"""
import design_flow as flow
import design_job as dj
import variant_status as vs

BRIEF = "bracket 120 x 80 x 6 mm aluminium, CNC, wall 3 mm"


def _basis():
    read_out = flow.read(BRIEF, None)
    calc = flow.calculate(read_out, None)
    return read_out, flow.design_basis(read_out, {}, calc, flow.concept(read_out))


# ------------------------------------------------------------------ geometry is the kernel's word
def test_the_recipe_saying_built_is_not_a_kernel_built_geometry():
    row = {"built": True, "ok": True, "preview": {"state": "ok"}, "recipe_validated": True,
           "measure": {"state": "unavailable", "reason": "the kernel runs in the browser"},
           "work_loop": {"status": "not_checked"}}
    got = vs.statuses(row)
    assert got["geometry_built"] is False
    assert got["geometry_measured"] is False
    assert any("kernel" in w for w in got["why"].values())


def test_the_work_loop_after_a_kernel_build_counts_as_built_and_measured():
    row = {"built": True, "ok": True, "preview": {"state": "ok"}, "recipe_validated": True,
           "work_loop": {"status": "done", "checks": {"passed": 2, "failed": 0, "unmeasured": 0,
                                                      "checks": [{"state": "pass"}, {"state": "pass"}]}},
           "dfm": {"state": "running", "failed": 0}, "strength": {"state": "unavailable"}}
    got = vs.statuses(row)
    assert got["geometry_built"] is True and got["geometry_measured"] is True
    assert got["dfm_status"] == "pass" and got["fea_status"] == "unavailable"


def test_a_red_check_is_a_fail_not_a_pass():
    row = {"built": True, "preview": {"state": "ok"}, "recipe_validated": True,
           "work_loop": {"status": "not_finished", "checks": {"passed": 1, "failed": 1, "unmeasured": 0,
                                                             "checks": [{"state": "pass"}, {"state": "fail"}]}},
           "dfm": {"state": "running", "failed": 1}, "strength": {"state": "needs_input"}}
    got = vs.statuses(row)
    assert got["geometry_measured"] is True
    assert got["dfm_status"] == "fail" and got["fea_status"] == "needs_input"


def test_the_six_fields_are_on_every_variant_and_on_the_job():
    read_out, basis = _basis()
    out = flow.previews(BRIEF, read_out, 2, lister=lambda m, c, p=None, **k: [],
                        basis=basis, workers=1,
                        preview_fn=lambda c, b, i: {"variant": i + 1, "name": c["name"], "concept": c,
                                                    "spec": {"name": c["name"]},
                                                    "preview": {"state": "unavailable", "reason": "none"},
                                                    "built": False, "ok": False})
    for v in out["variants"]:
        got = vs.statuses(v)
        for k in ("preview_ready", "recipe_validated", "geometry_built", "geometry_measured",
                  "dfm_status", "fea_status"):
            assert k in got, k
    # the job-level fields come from run(); here the aggregate is exercised directly
    job = vs.job_statuses(out["variants"])
    assert job["preview_ready"] is False and job["geometry_built"] is False
    assert job["recipe_validated"] is None, "nothing was built, so nothing was validated"


def test_design_job_marks_a_variant_with_the_six_statuses():
    row = dj._with_statuses({"built": True, "preview": {"state": "ok"}, "recipe_validated": False,
                             "cad": {"recipe_status": "mismatch"}, "error": "mismatch"})
    assert row["geometry_built"] is False and row["recipe_validated"] is False
    assert row["preview_ready"] is True
    assert row["status_why"]["recipe_validated"]


# ------------------------------------------------------------------ Part 4: a broken preview is not a preview
def test_a_preview_with_a_sketch_error_is_labelled_broken_and_keeps_its_reason():
    # A freeform shape has no feature template on purpose, so the only picture is the outline drawn because the
    # sketch failed: exactly the branch that used to look like a normal preview.
    sizes = [{"k": "length_mm", "value": 120.0, "unit": "mm", "text": "120 mm", "label": "given"},
             {"k": "width_mm", "value": 80.0, "unit": "mm", "text": "80 mm", "label": "given"}]
    read_out = {"request": "a freeform shell 120 x 80 mm", "sizes": sizes, "parameters": sizes}
    basis = flow.design_basis(read_out, {}, flow.calculate(read_out), {"shape_class": "freeform"})
    concept = {"name": "Sculpted shell", "idea": "a curved skin"}
    row = flow.preview_for(basis, read_out, concept, 0,
                           svg_fn=lambda c, b: {"error": "the sketch used a number that is not in the design basis (9.5)"})
    preview = row["preview"]
    assert preview["state"] == "broken" and preview["broken"] is True
    assert preview["label"] == flow.PREVIEW_BROKEN == "Preview rusak — bukan hasil"
    assert "9.5" in preview["sketch_error"] and preview["reason"].startswith("preview rusak:")
    assert preview["svg"], "the engineer still sees the outline"
    assert vs.preview_ready(row) is False


def test_a_job_whose_only_pictures_are_broken_is_not_done():
    row = {"variant": 1, "name": "Bell", "preview": {"state": "broken", "sketch_error": "no sketch",
                                                     "reason": "preview rusak: no sketch"}}
    status, reason = flow.job_state({"variants": [row]})
    assert status == "failed" and "preview rusak" in reason
    assert "no sketch" in reason


def test_the_preview_summary_counts_broken_apart_from_real_previews():
    read_out, basis = _basis()

    def fn(c, b, i):
        return {"variant": i + 1, "name": c["name"], "concept": c, "spec": {"name": c["name"]},
                "preview": {"state": "broken", "label": flow.PREVIEW_BROKEN, "sketch_error": "no sketch",
                            "reason": "preview rusak: no sketch"},
                "built": False, "ok": False}

    out = flow.previews(BRIEF, read_out, 3, lister=lambda m, c, p=None, **k: [], basis=basis,
                        preview_fn=fn, workers=2)
    assert out["previews"] == 0 and out["broken"] == 3 and out["no_preview"] == 0
    assert "rusak" in out["answer"]
