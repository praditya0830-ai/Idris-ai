"""1D tolerance stack-up (21 Dec 2026): worst case always holds and decides; RSS is shown as a statistical estimate."""
import math

import solvers  # noqa: F401  registers every solver
from ace_core import registry
from solvers import tolerance_stack as ts


def test_hand_example_worst_case_and_rss():
    r = registry.run("tolerance_stack", ts.SHAFT)
    o = r["outputs"]
    assert o["nominal_gap"] == 0.0
    assert o["worst_case"]["max"] == 0.39 and o["worst_case"]["min"] == -0.05
    assert o["rss"]["mean"] == 0.17
    assert math.isclose(o["rss"]["tolerance"], math.sqrt(2 * 0.05 ** 2 + 2 * 0.06 ** 2), abs_tol=1e-4)  # the envelope rounds to 4 figures


def test_worst_case_decides_and_rss_is_never_a_pass():
    r = registry.run("tolerance_stack", ts.SHAFT)
    wc = next(c for c in r["checks"] if c["name"] == "worst-case minimum gap")
    rss = next(c for c in r["checks"] if c["name"].startswith("RSS"))
    assert wc["pass"] is False                  # -0.05 < 0: the bearings can be clamped
    assert rss["status"] == "not_checked"


def test_no_required_gap_is_computed_not_judged():
    r = registry.run("tolerance_stack", {"dimensions": ts.SHAFT["dimensions"]})
    assert not r["checks"] and any("not judged" in w for w in r["warnings"])


def test_bad_inputs_are_refused_by_name():
    bad = registry.run("tolerance_stack", {"dimensions": [{"nominal": 10, "upper": -0.1, "lower": 0.1},
                                                          {"nominal": 5}]})
    assert bad["ok"] is False and "below the lower" in bad["errors"][0]
    bad = registry.run("tolerance_stack", {"dimensions": [{"nominal": 10, "direction": 2}, {"nominal": 5}]})
    assert bad["ok"] is False and "direction" in bad["errors"][0]


def test_the_benchmark_passes():
    assert registry.verify("tolerance_stack")["all_pass"]
