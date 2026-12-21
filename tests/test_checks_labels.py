"""Review item C: every check in the design job's table says which of rule 3's labels its number carries.

The map is per check, because the source text alone cannot decide it: the CAD kernel's measurement is computed,
the engineer's size is given, and a visual verdict is not a number at all. A check that has a number and cannot
be labelled is listed as unlabelled, never printed as proven.
"""
import design_job as dj
import design_rules as R


def _cad():
    return {"title": "L bracket", "kind": "functional", "process": "cnc", "material": "aluminium", "note": "",
            "code": "let body = base();\n// step: plate\nreturn { body };",
            "params": [{"k": "L", "label": "Length", "unit": "mm", "value": 40.0, "min": 10, "max": 200,
                        "source": "user"}],
            "expect": [{"label": "Length", "axis": "x", "value": 40.0, "tol": 0.5}],
            "holes": [], "variants": [], "missing": [], "requirements": None, "read_by": "fake (model)"}


# ------------------------------------------------------------------ the map itself
def test_the_kernel_measurement_is_computed():
    checks, bad = dj.label_checks([{"id": "kernel_size", "check": "measured size", "status": "pass",
                                    "value": 40.0, "source": "the CAD kernel in the browser"}])
    assert checks[0]["label"] == R.COMPUTED and bad == []
    assert "kernel" in checks[0]["label_why"]


def test_the_engineer_s_size_is_given():
    checks, _ = dj.label_checks([{"id": "engineer_sizes", "check": "engineer sizes", "status": "pass",
                                  "value": 1, "source": "the request"}])
    assert checks[0]["label"] == R.GIVEN


def test_a_dfm_check_is_computed_from_its_table():
    checks, _ = dj.label_checks([{"id": "min_wall", "check": "minimum wall", "status": "pass",
                                  "value": 3.0, "source": "Machining guideline for thin walls"}])
    assert checks[0]["label"] == R.COMPUTED


def test_a_visual_verdict_carries_no_number_label_and_is_not_an_error():
    checks, bad = dj.label_checks([{"id": "review", "check": "visual review", "status": "pass",
                                    "source": "/cad/review"}])
    assert "label" not in checks[0] and bad == []


def test_a_number_nobody_can_label_is_listed_not_guessed():
    checks, bad = dj.label_checks([{"id": "mystery", "check": "mystery", "status": "pass", "value": 7.0,
                                    "source": "somewhere"}])
    assert "label" not in checks[0]
    assert bad and bad[0]["id"] == "mystery" and "does not say where the number came from" in bad[0]["reason"]


def test_a_check_without_a_number_needs_no_label():
    checks, bad = dj.label_checks([{"id": "inside_corner_radius", "check": "corner", "status": "not_checked",
                                    "message": "needs geometry"}])
    assert "label" not in checks[0] and bad == []


# ------------------------------------------------------------------ the job's own table
def test_the_job_labels_its_checks_and_reports_the_unlabelled_ones(monkeypatch):
    res = dj.run("bracket L 40", cad_fn=lambda m, c, p: {"ok": True, "cad": _cad()})
    by_id = {c["id"]: c for c in res["checks"]}
    assert by_id["engineer_sizes"]["label"] == R.GIVEN
    assert by_id["kernel_size"].get("label") in (None, R.COMPUTED)
    assert res["unlabelled_checks"] == [], res["unlabelled_checks"]
    assert "[given]" in res["answer"], "the answer shows the label next to the number"


def test_the_rounds_data_carries_the_labels_too():
    res = dj.run("bracket L 40", cad_fn=lambda m, c, p: {"ok": True, "cad": _cad()})
    rows = res["rounds_data"][0]["checks"]
    assert any(c.get("label") == R.GIVEN for c in rows)


def test_a_failed_check_still_gets_its_label():
    cad = _cad()
    cad["holes"] = [{"x": 20, "y": 10, "z_top": 3, "axis": "z", "d": 3.73}]    # not in the DIN 338 series (3.7 is, 0.1 mm steps)
    res = dj.run("bracket L 40", cad_fn=lambda m, c, p: {"ok": True, "cad": cad})
    failed = [c for c in res["checks"] if c["status"] == "fail"]
    assert failed and all(c.get("label") == R.COMPUTED for c in failed), failed
