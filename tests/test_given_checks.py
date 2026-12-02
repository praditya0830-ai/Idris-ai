"""Given checks: the numbers the engineer stated, checked against what the kernel measured (rule 11).

The fixtures are what the CAD worker answers with (`cad_worker_client.build`), shaped like a nozzle: an outer wall
that tapers, a bore, and a length. No worker and no network here.
"""
import given_checks as g

BRIEF = ("De Laval nozzle, stainless 316L. inlet diameter 70 mm, chamber diameter 60 mm at 50 mm from the inlet, "
         "throat diameter 22 mm at 96 mm from the inlet, exit diameter 50 mm at 180 mm from the inlet, "
         "wall thickness 3 mm, overall length 180 mm.")

MEASURED = {
    "state": "ok",
    "volume": 43120.0,
    "bounds": [[0, 0, 0], [35, 35, 180]],
    "sections": {
        "z=50": {"at": 50, "state": "measured", "loops": 2,
                 "outer_diameter": {"value": 60.0, "method": "mean radius of the outermost loop"},
                 "inner_diameter": {"value": 54.0, "method": "mean radius of the inner loop"},
                 "wall": {"value": 3.0, "method": "outer mean radius minus the nearest inner loop's"}},
        "z=0": {"at": 0, "state": "measured", "loops": 1,
                "outer_diameter": {"value": 70.1, "method": "mean radius of the outermost loop"},
                "inner_diameter": None, "wall": None},
        "z=96": {"at": 96, "state": "measured", "loops": 2,
                 "outer_diameter": {"value": 28.0, "method": "mean radius of the outermost loop"},
                 "inner_diameter": {"value": 22.0, "method": "mean radius of the inner loop"},
                 "wall": {"value": 3.0, "method": "outer mean radius minus the nearest inner loop's"}},
        "z=180": {"at": 180, "state": "measured", "loops": 2,
                  "outer_diameter": {"value": 50.2, "method": "mean radius of the outermost loop"},
                  "inner_diameter": {"value": 44.2, "method": "mean radius of the inner loop"},
                  "wall": {"value": 3.0, "method": "outer mean radius minus the nearest inner loop's"}},
    },
    "source": "kernel mesh (replicad/OpenCascade) in IDRIS's CAD worker",
}


def test_the_brief_is_read_by_names_not_by_order():
    nums = g.numbers(BRIEF)
    by = {(n["kind"], n["name"]): n["value"] for n in nums}
    assert by[("diameter", "inlet")] == 70
    assert by[("diameter", "chamber")] == 60
    assert by[("diameter", "throat")] == 22
    assert by[("diameter", "exit")] == 50
    assert by[("wall", "wall")] == 3
    assert by[("length", "overall length")] == 180
    assert all(n["label"] == "given" for n in nums)


def test_each_diameter_is_checked_at_the_height_the_brief_gives_it():
    checks = g.checks_from_brief(BRIEF)
    at = {c["name"]: c["at"] for c in checks if c["kind"] == "diameter"}
    assert at["throat"] == 96 and at["exit"] == 180 and at["inlet"] == 0
    sections = g.sections_for(checks)
    assert set(sections) >= {"z=0", "z=96", "z=180"}
    assert sections["z=96"]["z"] == 96


def test_a_build_that_matches_every_given_number_is_all_green():
    checks = g.checks_from_brief(BRIEF)
    got = g.run(checks, MEASURED)
    assert got["all_green"] is True and got["state"] == "checked"
    assert got["failed"] == 0 and got["unmeasured"] == 0
    throat = next(c for c in got["checks"] if c["name"] == "throat")
    assert throat["state"] == "pass" and throat["observed"] == 22.0      # the bore at the throat, matched by number
    wall = next(c for c in got["checks"] if c["kind"] == "wall")
    assert wall["state"] == "pass" and wall["observed"] == 3.0


def test_a_diameter_that_came_out_wrong_fails_with_both_numbers():
    measured = {**MEASURED, "sections": {**MEASURED["sections"],
                "z=180": {**MEASURED["sections"]["z=180"], "outer_diameter": {"value": 54.0}}}}
    got = g.run(g.checks_from_brief(BRIEF), measured)
    assert got["all_green"] is False and got["failed"] == 1
    bad = next(c for c in got["checks"] if c["state"] == "fail")
    assert bad["name"] == "exit" and bad["given"] == 50 and bad["observed"] == 54.0
    assert bad["delta"] == 4.0
    assert "not matched: exit" in g.summary(got)


def test_a_section_that_was_not_measured_is_not_a_pass():
    measured = {**MEASURED, "sections": {k: v for k, v in MEASURED["sections"].items() if k != "z=96"}}
    got = g.run(g.checks_from_brief(BRIEF), measured)
    assert got["unmeasured"] >= 1 and got["all_green"] is False
    assert got["state"] == "unmeasured"
    missing = next(c for c in got["checks"] if c["state"] == "unmeasured")
    assert "no measured section" in missing["reason"]


def test_no_worker_means_every_check_is_unmeasured_with_the_reason():
    checks = g.checks_from_brief(BRIEF)
    got = g.run(checks, {"state": "unavailable", "reason": "IDRIS_CAD_WORKER_URL is not set"})
    assert got["passed"] == 0 and got["failed"] == 0 and got["unmeasured"] == len(checks)
    assert "IDRIS_CAD_WORKER_URL" in got["checks"][0]["reason"]
    assert got["all_green"] is False


def test_the_length_is_checked_on_the_bounding_box():
    checks = [c for c in g.checks_from_brief(BRIEF) if c["kind"] == "length"]
    assert len(checks) == 1
    got = g.run(checks, MEASURED)
    assert got["checks"][0]["state"] == "pass" and got["checks"][0]["observed"] == 180.0
    short = {**MEASURED, "bounds": [[0, 0, 0], [35, 35, 170]]}
    got = g.run(checks, short)
    assert got["checks"][0]["state"] == "fail" and got["checks"][0]["observed"] == 170.0


def test_holes_are_checked_by_count_and_diameter_on_the_section():
    brief = "flange 12 x ⌀6 mm holes on a 100 mm bolt circle, wall thickness 4 mm, overall length 20 mm"
    checks = g.checks_from_brief(brief)
    hole = next(c for c in checks if c["kind"] == "holes")
    assert hole["count"] == 12 and hole["given"] == 6
    measured = {"state": "ok", "bounds": [[0, 0, 0], [120, 120, 20]],
                "sections": {"z=0": {"at": 0, "state": "measured", "loops": 13,
                                     "inner_diameter": {"value": 6.1},
                                     "outer_diameter": {"value": 120}}}}
    got = g.run(checks, measured)
    assert next(c for c in got["checks"] if c["kind"] == "holes")["state"] == "pass"
    one_less = {**measured, "sections": {"z=0": {**measured["sections"]["z=0"], "loops": 12}}}
    got = g.run(checks, one_less)
    assert next(c for c in got["checks"] if c["kind"] == "holes")["state"] == "fail"


def test_a_number_with_no_height_is_still_a_check_and_is_not_passed_by_default():
    checks = g.checks_from_brief("a bracket, diameter 40 mm, wall thickness 3 mm")
    assert [c["kind"] for c in checks].count("diameter") == 1
    got = g.run(checks, {"state": "ok", "sections": {"z=0": {"at": 0, "state": "measured", "loops": 1,
                                                           "outer_diameter": {"value": 40.0}}},
                          "bounds": [[0, 0, 0], [40, 40, 10]]})
    wall = next(c for c in got["checks"] if c["kind"] == "wall")
    assert wall["state"] == "unmeasured" and "no measured section has an inner loop" in wall["reason"]
    assert got["all_green"] is False


def test_summary_says_nothing_when_there_is_nothing_to_check():
    got = g.run([], MEASURED)
    assert got["state"] == "no checks" and got["all_green"] is False
    assert "nothing is claimed" in g.summary(got)
