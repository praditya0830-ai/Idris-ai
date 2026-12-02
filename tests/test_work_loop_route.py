"""POST /design/work-loop: the route in front of the loop, with a fake CAD worker (no kernel, no network)."""
import sys
import types

import work_loop_ext

BRIEF = ("nozzle, throat diameter 22 mm at 96 mm from the inlet, exit diameter 50 mm at 180 mm from the inlet, "
         "wall thickness 3 mm, overall length 180 mm")
STEPS = [{"id": 1, "type": "sketch", "p": {"points": [[10, 0], [20, 0]]}},
         {"id": 2, "type": "revolve", "p": {}}]


def answer(throat=22.0, exit_d=50.0, wall=3.0, length=180.0):
    return {"state": "ok", "bounds": [[0, 0, 0], [35, 35, length]], "source": "fake kernel",
            "sections": {
                "z=96": {"at": 96, "state": "measured", "loops": 2, "outer_diameter": {"value": throat + 2 * wall},
                         "inner_diameter": {"value": throat}, "wall": {"value": wall}},
                "z=180": {"at": 180, "state": "measured", "loops": 2, "outer_diameter": {"value": exit_d},
                          "inner_diameter": {"value": exit_d - 2 * wall}, "wall": {"value": wall}}}}


def fake_worker(monkeypatch, build_answer, configured=True):
    mod = types.SimpleNamespace()
    mod.configured = lambda: configured
    mod.status = lambda timeout=2.0: {"state": "ok" if configured else "unavailable", "url": "https://cad.test"}
    mod.build = lambda steps, sections=None, probes=None, density=None, render=None: build_answer
    monkeypatch.setitem(sys.modules, "cad_worker_client", mod)
    return mod


def test_the_route_needs_steps():
    code, body = work_loop_ext.handle_post("/design/work-loop", {"brief": BRIEF})
    assert code == 400 and "steps" in body["error"]


def test_a_brief_with_no_numbers_claims_nothing():
    code, body = work_loop_ext.handle_post("/design/work-loop", {"brief": "a nice bracket", "steps": STEPS})
    assert code == 200 and body["status"] == "not_checked" and body["rounds"] == 0


def test_no_client_in_this_build_is_not_checked(monkeypatch):
    monkeypatch.setitem(sys.modules, "cad_worker_client", None)
    code, body = work_loop_ext.handle_post("/design/work-loop", {"brief": BRIEF, "steps": STEPS})
    assert code == 200 and body["status"] == "not_checked"
    assert "not in this build" in body["message"]


def test_a_green_build_is_done_and_says_the_worker_it_used(monkeypatch):
    fake_worker(monkeypatch, answer())
    code, body = work_loop_ext.handle_post("/design/work-loop", {"brief": BRIEF, "steps": STEPS})
    assert code == 200 and body["status"] == "done" and body["rounds"] == 1
    assert body["worker"]["url"] == "https://cad.test"
    assert body["checks"]["all_green"] is True


def test_a_wrong_build_is_not_finished_after_the_rounds_asked_for(monkeypatch):
    fake_worker(monkeypatch, answer(exit_d=60.0))
    code, body = work_loop_ext.handle_post("/design/work-loop", {"brief": BRIEF, "steps": STEPS, "max_rounds": 2})
    assert code == 200 and body["status"] == "not_finished" and body["rounds"] == 2
    assert body["red"] and "not matched: exit" in body["message"]


def test_an_unconfigured_worker_never_passes_a_check(monkeypatch):
    fake_worker(monkeypatch, answer(), configured=False)
    code, body = work_loop_ext.handle_post("/design/work-loop", {"brief": BRIEF, "steps": STEPS})
    assert code == 200 and body["status"] == "not_checked"
    assert body["red"] and all(c["state"] == "unmeasured" for c in body["red"])
