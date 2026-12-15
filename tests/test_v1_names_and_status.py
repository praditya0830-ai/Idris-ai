"""P11 of 14 Dec 2026: every capability name is callable at /v1/solve/<name>, and the verdict is lifted into `status`.

Muse's Sesi 1 run found two holes in the v1 alias layer:

  * `/v1/capabilities` lists the catalog's names, which carry an `ace_` prefix (`ace_dfm_part`), while `/v1/solve/`
    only knew the bare solver name (`dfm_part`): the name the catalog gives answered 404;
  * the wrapper copied the old reply's `status` or `success`, so a solver verdict (`PASS`, `OK_WITH_WARNINGS`,
    `FAIL`) never reached the agent as a status, and a missing verdict was reported as a plain `unknown`.
"""
import pytest


def test_every_capability_name_is_callable_without_a_404():
    import agent_ext
    code, body = agent_ext.handle_get("/v1/capabilities")
    assert code == 200
    names = [d.get("name") for d in body["data"].get("function_declarations") or [] if d.get("name")]
    assert names, "the capabilities list is empty"
    not_found = []
    for name in names:
        res = agent_ext.handle_post("/v1/solve/" + name, {})
        if res is None or res[0] == 404:
            not_found.append(name)
    assert not not_found, f"names from /v1/capabilities that answer 404: {not_found}"


def test_the_prefixed_and_the_bare_name_run_the_same_solver():
    import agent_ext
    for name in ("ace_dfm_part", "dfm_part"):
        res = agent_ext.handle_post("/v1/solve/" + name, {"positions": [], "indices": []})
        assert res is not None and res[0] != 404, name
        assert res[1]["api"] == "v1" and res[1]["data"].get("solver") == "dfm_part", name


@pytest.mark.parametrize("word,status", [
    ("PASS", "pass"), ("OK", "pass"), ("pass", "pass"),
    ("OK_WITH_WARNINGS", "warning"), ("WARNING", "warning"),
    ("RAN_NOT_JUDGED", "not_judged"),
    ("FAIL", "fail"), ("FAILED", "fail"), ("ERROR", "fail"),
])
def test_the_solver_verdict_becomes_the_v1_status(word, status):
    import agent_ext
    code, body = agent_ext._wrapped(200, {"ok": True, "verdict": word})
    assert body["status"] == status, (word, body)
    if status == "pass":
        assert "reason" not in body


def test_a_verdict_the_mapping_does_not_hold_is_unknown_with_a_reason():
    import agent_ext
    code, body = agent_ext._wrapped(200, {"ok": True, "verdict": "MAYBE_FINE"})
    assert body["status"] == "unknown"
    assert "MAYBE_FINE" in body["reason"]


def test_no_verdict_at_all_is_unknown_with_a_reason():
    import agent_ext
    code, body = agent_ext._wrapped(200, {"solver": "x"})
    assert body["status"] == "unknown" and body["reason"]


def test_a_job_state_is_kept_and_a_call_that_ran_is_not_a_pass():
    import agent_ext
    assert agent_ext._wrapped(202, {"success": True, "status": "queued"})[1]["status"] == "queued"
    assert agent_ext._wrapped(200, {"ok": False})[1]["status"] == "fail"
    # review 15 Dec: success/ok only say the solver ran; without a verdict the agent must read the checks itself
    ran = agent_ext._wrapped(200, {"success": True})[1]
    assert ran["status"] == "unknown" and "no verdict" in ran["reason"]
    assert agent_ext._wrapped(200, {"success": False})[1]["status"] == "fail"


def test_a_real_solver_call_carries_its_own_verdict():
    import agent_ext
    res = agent_ext.handle_post("/v1/solve/ace_shaft_section", {"d_mm": 20, "material": "steel"})
    assert res is not None and res[0] != 404
    body = res[1]
    assert body["status"] in ("pass", "warning", "fail")
    assert body["status"] == {"PASS": "pass", "OK": "pass", "OK_WITH_WARNINGS": "warning",
                              "FAIL": "fail", "ERROR": "fail"}.get(str(body["data"].get("verdict")).upper(),
                                                                   body["status"])
