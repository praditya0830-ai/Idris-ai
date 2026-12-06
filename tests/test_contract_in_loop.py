"""Part 1 of 5 Dec 2026: the brief's contract is a red check in the work loop, not a question for the engineer.

Evidence (commit `e7f75fc`, PR #90): the contract was built and compared, and a `mismatch` set the job to
`needs_input`, "the job waits for the engineer". Rules 4 and 11 of `specs/aturan-desain-idris.md` (Arya's decision
of 2 Dec) say the opposite: IDRIS does not ask, it fixes the part itself, with a different approach in each round,
up to 12 rounds. These tests hold that:

  * the Manus recipe (two holes at ±20, 0, no corner hole) is a mismatch on round 1, the fixture reader answers with
    the brief's own part, and the loop ends `done` - with the contract green;
  * a mismatch never produces `needs_input`, on any path;
  * 12 rounds of mismatch end `not_finished`, with the contract's list of items that were never met;
  * with no server kernel the contract is still compared (it is deterministic), the rounds still run, and the sizes
    are reported `not_checked` - never `done`;
  * a corner pattern the recipe cannot make verifiable ends `unverified`, with its reason.

The worker and the recipe writer are fakes, so nothing here needs a kernel, a provider or a network.
"""
import design_loop
import feature_recipe
from tests.test_brief_contract import BAD, BRIEF, GOOD

FLAT = {"length_mm": 120, "width_mm": 80, "thickness_mm": 60}


class FakeWorker:
    """The CAD worker's answer shape: one measured section that holds the brief's Ø15."""

    def __init__(self, configured=True):
        self._configured = configured
        self.builds = []

    def configured(self):
        return self._configured

    def build(self, steps, sections=None, density=None, dfm=None):
        self.builds.append(steps)
        return {"state": "ok", "bounds": [[0, 0, 0], [60, 40, 20]],
                "sections": {"z=0": {"at": 0, "state": "measured", "loops": 5,
                                     "outer_diameter": {"value": 15.0}, "inner_diameter": None,
                                     "wall": None}},
                "source": "fake kernel"}


def _ai(steps, approach="the holes the brief states"):
    calls = []

    def ask(ctx):
        calls.append(ctx)
        return {"state": "ok", "steps": [dict(s) for s in steps], "hash": approach,
                "approach": approach, "model": "fixture"}

    ask.calls = calls
    return ask


def test_the_manus_recipe_is_retried_until_it_is_the_brief_s_part():
    ai = _ai(GOOD)
    report = design_loop.run_variant(brief=BRIEF, steps=BAD, worker=FakeWorker(), ai=ai, max_rounds=12)
    assert report["status"] == "done", report["message"]
    assert report["rounds"] == 2, report["history"]
    first = report["history"][0]
    assert first["contract"]["status"] == "mismatch"
    assert first["remedy"] is None
    assert report["history"][1]["contract"]["status"] == "ok"
    assert report["exportable"] is True
    # what Claude was asked carries the brief's own words against what the recipe had
    red = ai.calls[0]["checks"]
    assert red and all(c["kind"] == "contract" and c["state"] == "fail" for c in red)
    assert any("corner" in str(c.get("reason")) for c in red)


def test_a_mismatch_never_becomes_needs_input():
    report = design_loop.run_variant(brief=BRIEF, steps=BAD, worker=FakeWorker(), ai=_ai(BAD), max_rounds=12)
    assert report["status"] == "not_finished"
    state = design_loop.apply(report)
    assert state["status"] != "needs_input" and "needs_input" not in state
    assert "needs_input" not in str(report.get("message") or "")


def test_twelve_rounds_of_mismatch_end_not_finished_with_the_contract_items():
    report = design_loop.run_variant(brief=BRIEF, steps=BAD, worker=FakeWorker(), ai=_ai(BAD), max_rounds=12)
    assert report["status"] == "not_finished" and report["rounds"] == 12
    assert report["exportable"] is False
    names = [c.get("name") for c in report["red"]]
    assert any(str(n).startswith("contract:") for n in names), names
    assert "brief is still not matched" in report["message"]


def test_with_no_kernel_the_contract_is_still_checked_and_the_sizes_stay_not_checked():
    worker = FakeWorker(configured=False)
    report = design_loop.run_variant(brief=BRIEF, steps=BAD, worker=worker, ai=_ai(GOOD), max_rounds=12)
    assert report["rounds"] == 2, report["history"]
    assert report["contract"]["status"] == "ok"
    assert report["status"] == "not_checked", report["status"]
    assert report["exportable"] is False
    assert report["worker"]["state"] == "unavailable"
    assert "measured its sizes" in report["message"]
    assert worker.builds == [], "a build was sent to a kernel that is not there"


def test_a_corner_pattern_the_recipe_cannot_show_is_unverified_not_done_not_needs_input():
    # A circle profile has no readable rectangle outline, so the four corner holes cannot be shown to be at the
    # corners. The recipe is not wrong, it is unverifiable - and that is its own status with its own reason.
    circle = [{"id": "base", "type": "sketch", "p": {"prof": "circle", "D": 100}},
              {"id": "body", "type": "push", "p": {"sketch": "base", "dist": 40}}]
    holes = [{"id": "h1", "type": "hole", "p": {"D": 15, "x": 20, "y": 25}},
             {"id": "h2", "type": "hole", "p": {"D": 5.5, "x": 50, "y": 20}},
             {"id": "h3", "type": "hole", "p": {"D": 5.5, "x": -50, "y": 20}},
             {"id": "h4", "type": "hole", "p": {"D": 5.5, "x": 50, "y": -20}},
             {"id": "h5", "type": "hole", "p": {"D": 5.5, "x": -50, "y": -20}}]
    steps = circle + holes
    report = design_loop.run_variant(brief=BRIEF, steps=steps, worker=FakeWorker(), ai=_ai(steps), max_rounds=12)
    assert report["contract"]["status"] == "unverified"
    assert report["status"] == "unverified", report["status"]
    assert report["exportable"] is False
    assert "Unverified after" in report["message"]
    assert design_loop.apply(report)["label"].startswith("Unverified")


def test_the_plate_template_itself_matches_the_brief():
    """The fixture recipes are the parts the contract compares, so the loop's green is the contract's green."""
    good = feature_recipe.plate_steps(FLAT, [{"d_mm": 15, "x_mm": 20, "y_mm": 25},
                                             {"d_mm": 5.5, "x_mm": -56, "y_mm": -36},
                                             {"d_mm": 5.5, "x_mm": 56, "y_mm": -36},
                                             {"d_mm": 5.5, "x_mm": -56, "y_mm": 36},
                                             {"d_mm": 5.5, "x_mm": 56, "y_mm": 36}])
    assert good == GOOD
