"""The work loop behind `POST /design/job/<id>/build` (Bagian 3 of 3 Dec 2026).

A variant is built *and* checked: `building` -> `round n · retrying` -> `done` only when every given number and the
visual check are green. With no kernel on the server the answer is `not_checked` ("server kernel unavailable"),
never `done`. Every round goes into the job's activity feed. No kernel, provider or network here: the worker, the
model and the vision check are fixtures.
"""
import design_loop
import given_checks
import work_loop as w

BRIEF = ("nozzle, throat diameter 22 mm at 96 mm from the inlet, exit diameter 50 mm at 180 mm from the inlet, "
         "wall thickness 3 mm, overall length 180 mm")

BASE = [{"id": "base", "type": "sketch",
         "p": {"prof": "ents", "plane": "XZ",
               "ents": [{"t": "line", "a": [31, 0], "b": [31, 180]},
                        {"t": "line", "a": [31, 180], "b": [34, 180]},
                        {"t": "line", "a": [34, 180], "b": [34, 0]},
                        {"t": "line", "a": [34, 0], "b": [31, 0]}]}},
        {"id": "body", "type": "revolve", "p": {"axis": [0, 0, 1], "angle": 360}}]
CHANNEL_MID_WALL = [*BASE, {"id": "channel", "type": "sketch",
                            "p": {"prof": "circle", "D": 8, "plane": "XZ", "u": 32.5, "v": 90}}]


def measured(throat=22.0, exit_d=50.0, wall=3.0, length=180.0):
    return {"state": "ok", "bounds": [[0, 0, 0], [35, 35, length]], "source": "test kernel",
            "sections": {
                "z=96": {"at": 96, "state": "measured", "loops": 2,
                         "outer_diameter": {"value": throat + 2 * wall},
                         "inner_diameter": {"value": throat}, "wall": {"value": wall}},
                "z=180": {"at": 180, "state": "measured", "loops": 2, "outer_diameter": {"value": exit_d},
                          "inner_diameter": {"value": exit_d - 2 * wall}, "wall": {"value": wall}}}}


class FakeWorker:
    def __init__(self, answers, configured=True):
        self.answers = list(answers)
        self.calls = []
        self._configured = configured

    def configured(self):
        return self._configured

    def status(self, timeout=2.0):
        return {"state": "ok" if self._configured else "unavailable", "url": "https://cad.test"}

    def build(self, steps, sections=None, probes=None, density=None, render=None, dfm=None):
        self.calls.append(steps)
        return self.answers[min(len(self.calls) - 1, len(self.answers) - 1)]


class FakeFeed:
    def __init__(self):
        self.rows = []

    def add(self, stage, kind, title, detail="", variant=None, **extra):
        self.rows.append({"stage": stage, "kind": kind, "title": title, "detail": detail,
                          "variant": variant, **extra})


def test_a_variant_whose_numbers_hold_is_done_and_exportable():
    worker = FakeWorker([measured()])
    feed = FakeFeed()
    got = design_loop.run_variant(brief=BRIEF, steps=BASE, worker=worker, feed=feed, variant=1)
    assert got["status"] == "done" and got["rounds"] == 1
    assert got["exportable"] is True
    assert got["checks"]["all_green"] is True
    # the recipe reached the worker in the worker's own vocabulary, not the Studio's
    assert worker.calls[0][0] == {"type": "sketch", "p": {"points": [[31.0, 0.0], [31.0, 180.0], [34.0, 180.0],
                                                                   [34.0, 0.0]], "plane": "XZ"}}
    rounds = [r for r in feed.rows if r.get("kind") == "round"]
    assert rounds and rounds[0]["round"] == 1 and "Round 1" in rounds[0]["title"]


def test_a_red_number_is_never_done_and_the_rounds_are_in_the_feed():
    worker = FakeWorker([measured(exit_d=60.0)])
    feed = FakeFeed()
    got = design_loop.run_variant(brief=BRIEF, steps=BASE, worker=worker, feed=feed, variant=2, max_rounds=2)
    assert got["status"] == "not_finished" and got["exportable"] is False
    assert got["red"]
    assert len([r for r in feed.rows if r.get("kind") == "round"]) == 2
    assert design_loop.apply(got)["label"].startswith("Not finished after 2 round(s)")


def test_no_kernel_on_the_server_is_not_checked_with_the_reason_and_never_done():
    got = design_loop.run_variant(brief=BRIEF, steps=BASE, worker=FakeWorker([], configured=False))
    assert got["status"] == "not_checked" and got["exportable"] is False
    assert "server kernel unavailable" in got["message"]
    assert design_loop.apply(got)["status"] == "not_checked"
    assert got["rounds"] == 0


def test_a_brief_with_no_given_number_claims_nothing():
    got = design_loop.run_variant(brief="a nice bracket", steps=BASE, worker=FakeWorker([measured()]))
    assert got["status"] == "not_checked" and "nothing is claimed" in got["message"]


def test_the_visual_check_runs_every_round_and_a_defect_has_claude_rewrite_the_recipe():
    worker = FakeWorker([measured(), measured()])
    asked = []

    def vision(got_measured, built):
        if any("channel" in str(s.get("id")) for s in built.get("steps") or []):
            return {"ok": True, "state": "running", "defects": []}
        return {"ok": False, "state": "running", "defects": ["the cooling channel cuts the outer wall"]}

    def ai(ctx):
        asked.append(ctx)
        return {"state": "ok", "steps": CHANNEL_MID_WALL, "hash": "channel-mid-wall",
                "approach": "move the cooling channel into the middle of the wall"}

    got = design_loop.run_variant(brief=BRIEF, steps=BASE, worker=worker, vision=vision, ai=ai, variant=1)
    assert got["status"] == "done" and got["rounds"] == 2
    assert len(asked) == 1
    assert got["history"][1]["remedy"]["kind"] == w.RE_RECIPE
    assert got["history"][0]["visual"]["defects"] == ["the cooling channel cuts the outer wall"]


def test_a_recipe_the_worker_cannot_build_is_a_failed_round_with_its_reason():
    worker = FakeWorker([measured()])
    # `wall` used to be the example: since Part 2b the kernel shells, so the recipe names a Studio sheet-metal
    # feature that is still outside the worker's list.
    got = design_loop.run_variant(brief=BRIEF, steps=[{"id": "s", "type": "smbase", "p": {"t": 3}}],
                                  worker=worker, max_rounds=1)
    assert got["status"] == "not_finished"
    assert "smbase" in str(got["history"][0]["built"].get("error"))
    assert worker.calls == []                       # nothing was built from a recipe the kernel cannot build


def test_the_build_says_the_kernel_is_starting_and_never_marks_a_variant_done_without_checks(monkeypatch):
    import design_job

    feed = FakeFeed()
    calls = []

    def fake_run_variant(**kw):
        calls.append(kw)
        return {"status": "not_checked", "rounds": 0, "exportable": False,
                "message": "Not checked: server kernel unavailable. Nothing measured this variant."}

    monkeypatch.setattr(design_loop, "run_variant", fake_run_variant)
    monkeypatch.setattr(design_loop, "kernel_status", lambda worker=None, timeout=2.0: {"state": "unavailable"})
    out = design_job._run_work_loop("job-1", 0, {"built": True, "ok": True, "cad": {"feature_tree": BASE}},
                                    BRIEF, feed, key=None)
    assert calls and calls[0]["steps"] == BASE
    assert out["status"] == "not_checked" and out["exportable"] is False
    assert out["work_loop"]["label"].startswith("Not checked")
    assert any("Starting the CAD kernel" in r["title"] for r in feed.rows)


def test_the_checks_are_the_given_numbers_of_the_brief():
    checks = given_checks.checks_from_brief(BRIEF)
    assert [c["name"] for c in checks][:2] == ["throat", "exit"]


def test_the_visual_check_asks_for_views_the_worker_renders():
    """`side` is not a worker view, so every check reported "2 of 3 views supplied" and nothing could be done.

    The worker lists iso, front, top and right in GET /capabilities; a view outside that list is an error, not a
    picture, so the three the visual check asks for must be inside it.
    """
    import design_check

    worker_views = {"iso", "front", "top", "right"}
    assert set(design_check.VIEWS) <= worker_views, design_check.VIEWS
    assert len(design_check.VIEWS) == 3
