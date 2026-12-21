"""P12 of 14 Dec 2026: a DFM verdict may not print a plain OK over a guideline that did not pass.

Muse's Sesi 1 run showed `OK` with a `tool reach 4,67x diameter (limit 4.0)` row and an inside corner R0 that no
cutter can make. The rule now:

  * a guideline row that warns gives verdict `OK_WITH_WARNINGS`, and the one-line summary names every warned row
    with its value and its limit;
  * a failed row that has no numeric value/limit (the drill series) gives `FAIL` — it used to give `PASS`, because
    the envelope could only see the checks with two numbers;
  * a clean DFM has no warning and stays a plain verdict (PASS or OK).
"""
import numpy as np

from ace_core.http_routes import handle_post
from assembly3d import build_box


def _mesh(L, W, H):
    v, f = build_box(0, L, 0, W, 0, H)
    T = np.asarray(v, float)[np.asarray(f)]
    return {"positions": T.reshape(-1).tolist(), "indices": list(range(len(T) * 3))}


BOX = _mesh(40, 30, 10)


def _tee():
    """a 40 x 30 x 3 plate on a 10 x 30 x 10 stem: the plate's underside overhangs. (21 Dec 2026: a box lying on the
    build plate used to count its own foot as overhang; it no longer does, so the overhang cases use this.)"""
    parts = []
    for b in ((15, 25, 0, 30, 0, 10), (0, 40, 0, 30, 10, 13)):
        v, f = build_box(*b)
        parts.append(np.asarray(v, float)[np.asarray(f)])
    T = np.concatenate(parts)
    return {"positions": T.reshape(-1).tolist(), "indices": list(range(len(T) * 3))}


TEE = _tee()


def _dfm(**kw):
    code, body = handle_post("/dfm/part", {**BOX, **kw})
    assert code == 200 and body["ok"] is True, body.get("errors")
    return body


def test_a_clean_dfm_has_no_warning_and_a_plain_verdict():
    body = _dfm(process="cnc", material="aluminium")
    out = body["outputs"]
    assert body["verdict"] in ("PASS", "OK")
    assert out["verdict_warnings"] == [] and out["verdict_failed"] == []
    assert "WARNINGS" not in out["summary"]


def test_a_guideline_that_fails_gives_ok_with_warnings_and_names_the_row():
    body = _dfm(process="fdm", material="pla", **TEE)
    out = body["outputs"]
    assert body["verdict"] == "OK_WITH_WARNINGS"
    assert out["verdict_warnings"], "the warned row is not listed"
    assert any("overhang" in w for w in out["verdict_warnings"])
    summary = out["summary"]
    assert "OK WITH WARNINGS" in summary
    assert "supported overhang" in summary and "%" in summary and "45 deg" in summary


def test_a_second_guideline_is_named_too_not_only_counted():
    body = _dfm(process="fdm", material="pla", holes=[{"d": 6.0}], **TEE)
    out = body["outputs"]
    rows = out["verdict_warnings"]
    for w in rows:
        assert w.split(":")[0] in out["summary"], f"warned row not in the summary: {w}"
    assert body["verdict"] == "OK_WITH_WARNINGS"


def test_a_failed_drill_row_is_a_fail_not_a_pass():
    body = _dfm(process="cnc", material="aluminium", holes=[{"d": 6.23}])
    out = body["outputs"]
    drill = [c for c in out["findings"] if c["id"] == "drill_size"][0]
    assert drill["status"] == "fail"
    assert body["verdict"] == "FAIL"
    assert out["verdict_failed"] and "6.23" in out["summary"]


def test_a_clean_cnc_with_a_drill_in_the_series_has_no_warning():
    body = _dfm(process="cnc", material="aluminium", holes=[{"d": 6.0}])
    assert body["verdict"] in ("PASS", "OK")
    assert body["outputs"]["verdict_warnings"] == [] and body["outputs"]["verdict_failed"] == []
