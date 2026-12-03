"""Rule 11's second half: when the rule remedy cannot make the part pass, Claude rewrites the recipe.

The three cases the review of 3 Dec 2026 asks for, with Claude as a fixture (no provider, no network):

  1. the visual check finds a channel cutting the outer wall -> Claude proposes a different recipe (the channel in
     the middle of the wall) -> green;
  2. Claude proposes the same recipe twice -> the repeat is rejected, and the loop asks again;
  3. a throat that misses its given size -> the cheap rule remedy fixes it -> green without calling a model.
"""
import json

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
# what Claude comes back with: the same part, the cooling channel moved into the middle of the wall
CHANNEL_MID_WALL = [*BASE, {"id": "channel", "type": "sketch",
                            "p": {"prof": "circle", "D": 8, "plane": "XZ", "u": 32.5, "v": 90,
                                  "note": "channel in the middle of the wall"}}]


def measured(throat=22.0, exit_d=50.0, wall=3.0, length=180.0):
    return {"state": "ok", "bounds": [[0, 0, 0], [35, 35, length]], "source": "test kernel",
            "sections": {
                "z=96": {"at": 96, "state": "measured", "loops": 2,
                         "outer_diameter": {"value": throat + 2 * wall},
                         "inner_diameter": {"value": throat}, "wall": {"value": wall}},
                "z=180": {"at": 180, "state": "measured", "loops": 2, "outer_diameter": {"value": exit_d},
                          "inner_diameter": {"value": exit_d - 2 * wall}, "wall": {"value": wall}}}}


def test_a_visual_defect_makes_the_loop_ask_claude_for_a_different_recipe():
    asked, built = [], []

    def build(n, remedy):
        this = w.next_steps(BASE, remedy)
        built.append(this)
        return {"state": "ok", "measured": measured(), "steps": this}

    def vision(got, look):
        # the defect is about the shape, and only the rewritten recipe moves the channel
        if "channel" in json.dumps(look.get("steps") or []):
            return {"ok": True, "state": "running", "defects": []}
        return {"ok": False, "state": "running", "defects": ["the cooling channel cuts the outer wall (iso view)"]}

    def re_recipe(ctx):
        asked.append(ctx)
        return {"state": "ok", "steps": CHANNEL_MID_WALL, "hash": "channel-mid-wall",
                "approach": "move the cooling channel into the middle of the wall"}

    got = w.run(BRIEF, build, vision=vision, re_recipe=re_recipe)
    assert got["status"] == "done" and got["rounds"] == 2
    assert len(asked) == 1
    assert "outer wall" in json.dumps(asked[0]["visual"])
    assert got["history"][1]["remedy"]["kind"] == w.RE_RECIPE
    assert got["history"][1]["remedy"]["what"].startswith("a different approach: move the cooling channel")
    assert built[1] == CHANNEL_MID_WALL              # the round really built Claude's recipe, not the old one
    assert got["steps"] == CHANNEL_MID_WALL


def test_a_recipe_claude_already_proposed_is_rejected_and_asked_again():
    calls = []

    def build(n, remedy):
        return {"state": "ok", "measured": measured(exit_d=60.0), "steps": w.next_steps(BASE, remedy)}

    def re_recipe(ctx):
        calls.append(ctx.get("note"))
        return {"state": "ok", "steps": CHANNEL_MID_WALL, "hash": "the-same-recipe",
                "approach": "the same channel, proposed again"}

    got = w.run(BRIEF, build, re_recipe=re_recipe, max_rounds=4)
    assert got["status"] == "not_finished"
    repeats = [r for r in got["rejected"] if "repeats one" in str(r.get("why"))]
    assert repeats, got["rejected"]
    used = [h for h in got["history"] if (h.get("remedy") or {}).get("recipe_hash") == "the-same-recipe"]
    assert len(used) == 1                            # the same recipe is never built twice
    assert any(note and "rejected" in note for note in calls)   # it was asked again, and told why
    assert any("no new recipe came back" in str((h.get("remedy") or {}).get("what"))
               for h in got["history"])             # the round says so instead of pretending


def test_a_throat_that_misses_its_given_size_is_fixed_by_the_rule_remedy_without_calling_a_model():
    asked = []

    def build(n, remedy):
        this = w.next_steps(BASE, remedy)
        return {"state": "ok", "measured": measured(throat=24.0 if n == 1 else 22.0), "steps": this}

    def re_recipe(ctx):
        asked.append(ctx)
        return {"state": "ok", "steps": CHANNEL_MID_WALL, "hash": "never-used", "approach": "not needed"}

    got = w.run(BRIEF, build, re_recipe=re_recipe)
    assert got["status"] == "done" and got["rounds"] == 2
    assert asked == []                               # the cheap rule remedy was enough
    assert got["history"][1]["remedy"]["kind"] == w.SHRINK
    assert got["history"][1]["remedy"]["apply"] == {"throat": 22.0}


def test_a_build_that_fails_makes_the_next_round_ask_for_another_recipe():
    asked = []

    def build(n, remedy):
        if n == 1:
            return {"state": "failed", "error": "step base (sketch): the profile is not closed",
                    "steps": BASE}
        return {"state": "ok", "measured": measured(), "steps": w.next_steps(BASE, remedy)}

    def re_recipe(ctx):
        asked.append(ctx)
        return {"state": "ok", "steps": CHANNEL_MID_WALL, "hash": "rebuilt", "approach": "close the profile"}

    got = w.run(BRIEF, build, re_recipe=re_recipe)
    assert got["status"] == "done"
    assert len(asked) == 1 and "not closed" in str(asked[0]["build_error"])
    assert got["history"][1]["remedy"]["kind"] == w.RE_RECIPE


def test_a_recipe_that_cannot_be_read_is_rejected_not_built():
    got = w.run(BRIEF, lambda n, r: {"state": "ok", "measured": measured(exit_d=60.0), "steps": BASE},
                re_recipe=lambda ctx: {"state": "failed", "error": "the answer could not be read as JSON"},
                max_rounds=3)
    assert got["status"] == "not_finished"
    assert got["rejected"] and "could not be read" in got["rejected"][0]["why"]


def test_the_work_loop_ai_answer_is_read_into_a_recipe_with_a_hash():
    import work_loop_ai
    answer = json.dumps({"approach": "channel in the middle of the wall", "steps": CHANNEL_MID_WALL})
    got = work_loop_ai.read_answer(answer)
    assert got["state"] == "ok" and len(got["steps"]) == len(CHANNEL_MID_WALL)
    assert got["hash"] == work_loop_ai.hash_steps(got["steps"])
    assert work_loop_ai.read_answer("no json here")["state"] == "failed"
    assert work_loop_ai.read_answer('{"approach": "x"}')["state"] == "failed"


def test_the_prompt_carries_the_red_numbers_the_failure_the_findings_and_the_tries():
    import work_loop_ai
    text = work_loop_ai.prompt(
        BRIEF, [{"name": "exit", "given": 50.0, "observed": 54.0, "delta": 4.0, "state": "fail"}],
        history=[{"n": 1, "remedy": {"what": "bring exit down to the given size"}}],
        measured=measured(), build_error="step base: the profile is not closed",
        visual={"defects": ["the cooling channel cuts the outer wall"]},
        tried=[{"approach": "shrink the exit", "hash": "abc"}])
    for needle in ("exit: given 50.0, measured 54.0", "the profile is not closed", "cuts the outer wall",
                   "shrink the exit", "abc", "different approach", "Tried"):
        assert needle in text, needle


def test_a_rule_remedy_after_claudes_recipe_changes_claudes_recipe(monkeypatch):
    """The round after Claude's must build Claude's recipe, not the one the engineer started from.

    Found on a real worker run: the loop measured Claude's recipe, the visual check could not run, and the next
    round took a rule remedy that rebuilt the first recipe — the loop went backwards to a shape it had already
    rejected. The recipe in play is the last one the kernel built.
    """
    import cad_steps
    import work_loop_ext

    built = []

    class Worker:
        @staticmethod
        def build(steps, sections=None, density=None):
            built.append(steps)
            return {"state": "ok", "measured": measured(throat=24.0)}

    monkeypatch.setattr(work_loop_ext, "_worker", lambda: Worker)
    build = work_loop_ext._build_with_worker(BASE, [], None)
    build(1, None)
    build(2, {"kind": w.RE_RECIPE, "steps": CHANNEL_MID_WALL})
    build(3, {"kind": w.SHRINK, "apply": {"throat": 22.0}})

    first = cad_steps.to_worker(BASE)["steps"]
    rewritten = cad_steps.to_worker(CHANNEL_MID_WALL)["steps"]
    assert built[0] == first
    assert built[1] == rewritten
    assert built[2] == rewritten, "the round after Claude's recipe fell back to the first recipe"
