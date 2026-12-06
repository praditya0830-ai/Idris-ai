"""A closed internal cavity is red for the processes that cannot make one (Part 3a, 5 Dec 2026).

The review of #95-#98 found the exact enclosure brief run to `done` with its "internal pocket" built as a void shut
inside the body: every number right, and a part no cutter can reach. This module is the rule's own tests, on both
sides of the wire:

  * the kernel reads the built solid (`cad_worker/tests/worker.test.mjs` covers the geometry; here the rule's numbers
    are checked against the Python side, so the two cannot drift apart);
  * the work loop counts the verdict as a red check, cannot call the variant done, and asks for a different approach;
  * a cavity the worker refused to judge is a note, never a green row.
"""
import pathlib
import re

import cad_steps
import design_loop
import given_checks
import work_loop
from physics import dfm_rules

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _cavity(status="fail", message="closed internal cavity cannot be machined: no tool access", **extra):
    return {"id": "cavity", "check": "closed internal cavity", "status": status, "message": message,
            "source": dfm_rules.CAVITY_RULE["no_tool_access"]["source"],
            "source_status": "guideline, source not verified", **extra}


def test_worker_and_solver_judge_with_the_same_escape_limit():
    text = (ROOT / "cad_worker" / "dfm.mjs").read_text(encoding="utf-8")
    m = re.search(r"export const POWDER_ESCAPE_MIN_MM = ([0-9.]+);", text)
    assert m, "the worker no longer exports POWDER_ESCAPE_MIN_MM"
    assert float(m.group(1)) == dfm_rules.CAVITY_RULE["powder_bed"]["powder_escape_min_mm"] == 0.5


def test_the_request_carries_the_rule_s_numbers_and_whether_the_process_was_assumed():
    asked = dfm_rules.cavity_request("lpbf", assumed=False)
    assert asked == {"process": "lpbf", "assumed": False, "powder_escape_min_mm": 0.5}
    assert dfm_rules.cavity_request(None, assumed=True)["process"] == "cnc"
    assert dfm_rules.cavity_request(None, assumed=True)["assumed"] is True


def test_a_cavity_verdict_is_a_red_check_of_the_round():
    verdict = given_checks.run([], {"state": "ok", "sections": {}, "dfm": {"process": "cnc", "checks": [_cavity()]}})
    assert verdict["failed"] == 1 and verdict["all_green"] is False
    row = verdict["checks"][0]
    assert row["kind"] == "dfm" and row["state"] == "fail"
    assert "cannot be machined" in row["observed"]
    assert "cannot be machined" in row["reason"]


def test_a_rule_that_did_not_run_is_a_note_never_a_pass():
    verdict = given_checks.run([], {"state": "ok", "sections": {},
                                    "dfm": {"checks": [_cavity(status="not_checked", message="no rule")]}})
    assert verdict["dfm_not_checked"] and verdict["failed"] == 0
    assert all(c.get("kind") != "dfm" for c in verdict["checks"])


def test_a_passing_cavity_check_is_green_and_does_not_block_done():
    verdict = given_checks.run([], {"state": "ok", "sections": {},
                                    "dfm": {"checks": [_cavity(status="pass", message="every void is open to the outside")]}})
    assert verdict["failed"] == 0 and verdict["passed"] == 1
    assert verdict["checks"][0]["state"] == "pass"


def test_a_dfm_failure_asks_for_a_new_approach_not_a_new_number():
    checks = {"checks": [{"id": "dfm:cavity", "kind": "dfm", "name": "closed internal cavity", "state": "fail",
                          "given": "a part the process can make", "observed": "closed internal cavity cannot be "
                          "machined: no tool access", "reason": "no tool access",
                          "fit": "open the cavity from one face: a shell, or a pocket cut in from the top"}]}
    remedy = work_loop.choose_remedy(2, checks)
    assert remedy["kind"] == work_loop.OPEN_UP
    assert "open the cavity from one face" in remedy["what"]
    assert work_loop._needs_new_approach(remedy, None, None, False) is True


def test_the_process_comes_from_the_brief_and_is_labelled_when_assumed():
    assert design_loop._process_of("laser powder bed fusion in Inconel 718") == ("lpbf", "given")
    assert design_loop._process_of("3-axis CNC aluminium") == ("cnc", "given")
    assert design_loop._process_of("an 80 x 50 x 30 mm enclosure") == ("cnc", "assumed")


class _Worker:
    """The worker, without a kernel: round 1 reports the cavity, round 2 reports none."""

    def __init__(self):
        self.calls = []

    def configured(self):
        return True

    def build(self, steps, sections=None, density=None, dfm=None):
        self.calls.append({"dfm": dict(dfm or {})})
        closed = not any((s.get("p") or {}).get("z") == "top" for s in steps if isinstance(s, dict))
        dfm_out = {"process": "cnc", "checks": [_cavity() if closed else _cavity(status="pass",
                                                                                 message="no closed cavity")]}
        return {"state": "ok", "volume": 1000.0, "bounds": [[0, 0, 0], [80, 50, 30]],
                "sections": {"z=0": {"at": 0, "state": "measured", "loops": 2,
                                     "outer_diameter": {"value": 80.0},
                                     "holes": [{"d": 15.0, "at": [20, 25]}]}},
                "dfm": dfm_out}


def test_the_loop_opens_the_cavity_and_finishes_in_two_rounds():
    worker = _Worker()
    opened = [{"type": "push", "p": {"dist": 20, "op": "cut", "z": "top"}}]

    def ai(ctx):
        assert any(c.get("kind") == "dfm" for c in ctx.get("checks") or []), "the loop did not pass the DFM check on"
        return {"state": "ok", "steps": opened, "hash": "open-1", "approach": "cut the pocket in from the top face"}

    out = design_loop.run_variant(brief="a Ø15 mm through hole", steps=[{"type": "push", "p": {"dist": 20, "op": "cut",
                                                                                               "z": 6}}],
                                  worker=worker, ai=ai, max_rounds=4, process="cnc",
                                  contract={"stated": False})
    assert out["status"] == "done", out.get("message")
    assert out["rounds"] == 2
    first = out["history"][0]["checks"]["checks"]
    assert any(c.get("kind") == "dfm" and c.get("state") == "fail" for c in first)
    assert out["history"][1]["remedy"]["kind"] in (work_loop.RE_RECIPE, work_loop.OPEN_UP)
    # every round asked the worker for the same DFM judgement, with the rule's own numbers
    assert all(c["dfm"].get("powder_escape_min_mm") == 0.5 for c in worker.calls)


def test_a_cut_that_states_where_it_starts_keeps_that_height():
    """A pocket cut from z = 6 leaves a lid; forcing `top` made every pocket open and hid the closed case."""
    shut = cad_steps.to_worker([{"type": "push", "p": {"dist": 20, "op": "cut", "z": 6}}])["steps"][0]
    assert shut["p"]["z"] == 6.0
    opened = cad_steps.to_worker([{"type": "push", "p": {"dist": 20, "op": "cut"}}])["steps"][0]
    assert opened["p"]["z"] == "top"
