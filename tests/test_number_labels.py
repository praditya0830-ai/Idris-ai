"""Rule 3 (every number carries a label) and rule 6 (an analysis is running, needs input or unavailable).

The label is not invented: the source string the engine already writes decides it (`user`, `standard: ...`,
`default: ...`), and a source that names none of them is reported as unlabelled instead of being guessed. The
analysis block carries the numbers with the solver they came from, or the solver's own reason.
"""
import pytest

import design_rules as R
from ace_core import analysis, jobs


# ------------------------------------------------------------------ rule 3: the label of a number the engine wrote
def test_a_source_the_engine_writes_decides_the_label():
    assert R.label_for("user")["label"] == "given"
    assert R.label_for("the request")["label"] == "given"
    assert R.label_for("standard: ISO 4762")["label"] == "computed"
    assert R.label_for("the CAD kernel in the browser")["label"] == "computed"
    with pytest.raises(R.UnlabelledNumber):
        R.label_for("Machining guideline: wall 0.4 mm")      # a guideline is not one of the three labels
    assert R.label_for("default: wall from DFM minimum")["label"] == "assumed"
    # a default that rests on a standard is still assumed: nobody gave it for this part
    assert R.label_for("default: standard table ISO 4762")["label"] == "assumed"


def test_a_number_without_a_source_is_never_labelled():
    with pytest.raises(R.UnlabelledNumber):
        R.label_for(None)
    with pytest.raises(R.UnlabelledNumber):
        R.label_for("   ")


def test_the_label_keeps_the_source_it_rests_on():
    got = R.label_for("user", 40.0, "mm")
    assert got == {"value": 40.0, "label": "given", "source": "user", "unit": "mm"}
    assert R.label_for("standard: ISO 4762", 6.6, "mm").get("standard") == "standard: ISO 4762"


# ------------------------------------------------------------------ the part report shows it
def test_the_part_report_shows_a_label_for_every_input(tmp_path, monkeypatch):
    import part_report
    monkeypatch.setattr(part_report, "OUTPUT_DIR", str(tmp_path))
    out = part_report.build({"request": "bracket 40 mm", "cad": {
        "title": "L bracket",
        "params": [{"k": "L", "label": "Length", "unit": "mm", "value": 40.0, "source": "user"},
                   {"k": "d", "label": "Hole", "unit": "mm", "value": 6.6,
                    "source": "standard: ISO 4762"},
                   {"k": "t", "label": "Wall", "unit": "mm", "value": 3.0,
                    "source": "default: 3 mm until the engineer says otherwise"}],
        "material": {"name": "S355", "density_kg_m3": 7850, "yield_mpa": 355}}})
    html = out["html"]
    assert "<th>label</th>" in html
    for want in ("given", "computed", "assumed"):
        assert f"<td>{want}</td>" in html, want
    assert "<td>unlabelled</td>" not in html
    assert "computed" in html and "ISO 4762" in html


def test_an_unlabelled_source_is_shown_as_unlabelled(tmp_path, monkeypatch):
    import part_report
    monkeypatch.setattr(part_report, "OUTPUT_DIR", str(tmp_path))
    html = part_report.build({"request": "bracket", "cad": {
        "params": [{"k": "x", "label": "Mystery", "unit": "mm", "value": 5.0, "source": "somewhere in the code"}]}})["html"]
    assert "<td>unlabelled</td>" in html


# ------------------------------------------------------------------ rule 6: the three states
def test_a_finished_analysis_carries_its_numbers_and_their_source():
    block = analysis.analysis_block("/part-check", {
        "solver": "fea_part_3d 1.2", "summary": {"max_von_mises_mpa": 120.0, "min_safety_factor": 2.5}})
    assert block["state"] == R.RUNNING and block["endpoint"] == "POST /part-check"
    assert [n["label"] for n in block["numbers"]] == ["computed", "computed"]
    assert block["numbers"][0]["standard"].startswith("fea_part_3d 1.2")


def test_an_analysis_with_nothing_to_show_has_no_state():
    assert analysis.analysis_block("/part-check", {"summary": {}}) is None


def test_an_analysis_that_did_not_run_carries_the_solver_reason():
    block = analysis.unavailable_state("/part-check", "the mesh has open edges (3)")
    assert block == {"state": "unavailable", "endpoint": "POST /part-check",
                     "reason": "the mesh has open edges (3)"}
    assert analysis.unavailable_state("/part-check", "")["reason"]


def test_a_failed_job_is_reported_as_unavailable_not_as_a_pass(monkeypatch):
    monkeypatch.setattr(jobs, "status", lambda job_id: {"status": "failed", "error": "the solver ran out of memory"})
    code, body = analysis.handle_get("/part-check/abc")
    assert code == 200 and body["status"] == "failed"
    assert body["analysis"]["state"] == "unavailable"
    assert "out of memory" in body["analysis"]["reason"]


def test_a_finished_job_keeps_the_block_the_solver_built(monkeypatch):
    monkeypatch.setattr(jobs, "status", lambda job_id: {
        "status": "done", "result": {"summary": {"max_von_mises_mpa": 90.0},
                                     "analysis": {"state": "running", "numbers": [
                                         {"value": 90.0, "label": "computed", "standard": "fea_part_3d: x",
                                          "unit": "MPa"}]}}})
    code, body = analysis.handle_get("/part-check/abc")
    assert code == 200 and body["analysis"]["state"] == "running"
