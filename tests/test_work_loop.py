"""The work loop: repeat with a different approach until every given number holds, never show a red one as done.

The build is a fake that returns the CAD worker's answer shape, so the loop's decisions are tested without a kernel,
a provider or a network.
"""
import given_checks
import work_loop as w

BRIEF = ("nozzle, inlet diameter 70 mm, throat diameter 22 mm at 96 mm from the inlet, "
         "exit diameter 50 mm at 180 mm from the inlet, wall thickness 3 mm, overall length 180 mm")


def measured(throat=22.0, exit_d=50.0, wall=3.0, length=180.0, state="ok", with_throat=True):
    sections = {"z=0": {"at": 0, "state": "measured", "loops": 1,
                        "outer_diameter": {"value": 70.0}, "inner_diameter": None, "wall": None},
                "z=180": {"at": 180, "state": "measured", "loops": 2,
                          "outer_diameter": {"value": exit_d}, "inner_diameter": {"value": exit_d - 2 * wall},
                          "wall": {"value": wall}}}
    if with_throat:
        sections["z=96"] = {"at": 96, "state": "measured", "loops": 2,
                            "outer_diameter": {"value": throat + 2 * wall},
                            "inner_diameter": {"value": throat},
                            "wall": {"value": wall}}
    return {"state": state, "bounds": [[0, 0, 0], [35, 35, length]], "sections": sections,
            "source": "test kernel"}


def test_a_build_that_holds_every_number_is_done_in_one_round():
    calls = []

    def build(n, remedy):
        calls.append((n, remedy))
        return {"state": "ok", "measured": measured()}

    got = w.run(BRIEF, build)
    assert got["status"] == "done" and got["rounds"] == 1
    assert got["red"] == [] and got["changed_from_given"] == []
    assert calls == [(1, None)]
    assert "held on round 1" in got["message"]


def test_a_red_check_is_not_done_and_the_next_round_tries_something_else():
    remedies = []

    def build(n, remedy):
        remedies.append(remedy)
        return {"state": "ok", "measured": measured(exit_d=60.0 if n < 3 else 50.0)}

    got = w.run(BRIEF, build)
    assert got["status"] == "done" and got["rounds"] == 3
    kinds = [r["kind"] for r in remedies if r]
    assert kinds[0] == w.SHRINK and len(set(kinds)) == len(kinds)      # never the same remedy twice
    assert "bring exit down to the given size" in remedies[1]["what"]
    first_round = got["history"][0]
    assert first_round["checks"]["all_green"] is False
    bad = next(c for c in first_round["checks"]["checks"] if c["state"] == "fail")
    assert bad["name"] == "exit" and bad["observed"] in (54.0, 60.0)


def test_a_build_that_fails_is_a_round_not_a_stopped_loop():
    def build(n, remedy):
        if n == 1:
            raise RuntimeError("the kernel refused the revolve")
        return {"state": "ok", "measured": measured()}

    got = w.run(BRIEF, build)
    assert got["status"] == "done" and got["rounds"] == 2
    first = got["history"][0]["remedy"]
    assert first is None
    second = got["history"][1]["remedy"]
    assert second["kind"] == w.BUILD_FAILED and "kernel refused" in second["what"]


def test_the_same_remedy_is_never_tried_twice_even_when_the_check_stays_red():
    def build(n, remedy):
        return {"state": "ok", "measured": measured(exit_d=60.0)}          # never improves

    got = w.run(BRIEF, build, max_rounds=4)
    assert got["status"] == "not_finished" and got["rounds"] == 4
    remedies = [h["remedy"] for h in got["history"]][1:]
    kinds = [r["kind"] for r in remedies]
    assert len(kinds) == len(set(kinds))
    assert any(k.startswith(w.SHRINK + "#") for k in kinds)               # second try says it is a repeat
    assert "not matched: exit" in got["message"]


def test_the_safety_limit_ends_not_finished_with_the_red_list_and_a_way_to_continue():
    def build(n, remedy):
        return {"state": "ok", "measured": measured(exit_d=60.0)}

    got = w.run(BRIEF, build, max_rounds=12, continue_url="/design/work-loop/abc/continue")
    assert got["rounds"] == 12 and got["status"] == "not_finished"
    assert got["continue_url"].endswith("/continue")
    assert got["red"] and all(c["state"] == "fail" for c in got["red"])
    assert "safety limit" in got["message"] and "nothing is shown as done" in got["message"]
    assert got["status"] != "done"


def test_nothing_measured_is_not_checked_not_done():
    def build(n, remedy):
        return {"state": "ok", "measured": {"state": "unavailable", "reason": "IDRIS_CAD_WORKER_URL is not set"}}

    got = w.run(BRIEF, build)
    assert got["status"] == "not_checked"
    assert got["rounds"] == 1 + w.UNMEASURED_RETRIES
    assert got["red"] and all(c["state"] == "unmeasured" for c in got["red"])
    assert "not checked" in got["message"]
    assert got["status"] != "done"


def test_a_wall_that_cannot_be_built_proposes_a_given_change_that_can_be_reverted():
    seen = []

    def build(n, remedy):
        seen.append(remedy)
        # the first build has a 1.5 mm wall (thinner than the 3 mm given); once the loop moves the given, it builds
        return {"state": "ok", "measured": measured(wall=1.5 if n == 1 else 3.0)}

    brief = "nozzle, throat diameter 22 mm at 96 mm, exit diameter 50 mm at 180 mm, wall thickness 3 mm, overall length 180 mm"
    got = w.run(brief, build)
    assert got["status"] == "done"
    change = got["changed_from_given"][0]
    assert change["field"] == "wall" and change["old"] == 1.5 and change["new"] == 3.0
    assert change["label"] == "changed from given" and change["revert_to"] == 1.5
    assert change["round"] == 2 and "rule 11" in change["source"]   # the round that built with the change
    assert seen[1]["kind"] == w.CHANGE_GIVEN and seen[1]["apply"] == {"wall": 3.0}


def test_a_visual_defect_keeps_the_loop_going_and_is_never_a_done():
    def build(n, remedy):
        return {"state": "ok", "measured": measured()}

    got = w.run(BRIEF, build, vision=lambda m, b: {"ok": False, "reason": "the exit is not round"},
                max_rounds=2)
    assert got["status"] == "not_finished"
    assert got["history"][0]["visual"]["reason"] == "the exit is not round"
    remedy = got["history"][1]["remedy"]
    assert remedy["kind"] == w.FIX_VISUAL and "not round" in remedy["what"]


def test_a_brief_with_no_numbers_claims_nothing():
    got = w.run("a nice bracket, please", lambda n, r: {"state": "ok", "measured": measured()})
    assert got["status"] == "not_checked" and got["rounds"] == 0
    assert "nothing is claimed" in got["message"]


def test_the_override_reaches_the_numbers_the_steps_carry():
    steps = [{"id": 1, "type": "sketch", "p": {"points": [[0, 0], [10, 0]]}},
             {"id": 2, "type": "hole", "p": {"d": 6, "at": [5, 5]}},
             {"id": 3, "type": "wall", "p": {"t": 1.5}}]
    reminder = {"apply": {"wall": 3.0, "hole_d": 8.0}}
    out = w.apply_override(steps, reminder)
    assert out[2]["p"]["t"] == 1.5            # the wall step carries `t`, not `wall`: untouched
    got = w.apply_override(steps, {"apply": {"t": 3.0, "d": 8.0}})
    assert got[2]["p"]["t"] == 3.0 and got[1]["p"]["d"] == 8.0
    assert w.apply_override(steps, None) == steps


def test_the_report_carries_every_round_for_the_ui():
    def build(n, remedy):
        return {"state": "ok", "measured": measured(exit_d=60.0 if n == 1 else 50.0)}

    got = w.run(BRIEF, build)
    assert [h["n"] for h in got["history"]] == [1, 2]
    assert got["history"][0]["checks"]["passed"] >= 1
    assert got["history"][1]["checks"]["all_green"] is True
    assert got["checks"]["all_green"] is True
