"""Bagian 4: an edit in the feature tree is built, measured and judged again against the locked contract.

The Studio sends the edited tree to `POST /design/job/<id>/recheck`; the worker builds and measures it; the same
`contract_check` marks the items the edit broke. These tests drive the route with a stub worker, so the judge and
the honesty of the answer are what is tested, not the network.
"""
from __future__ import annotations

import json
import pathlib

import design_job
import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
ANSWER = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text(encoding="utf-8"))["answer"]

STEPS = [{"id": 1, "type": "sketch", "p": {"shape": "rect", "w": 40, "h": 60}},
         {"id": 2, "type": "push", "p": {"dist": 3}},
         {"id": 3, "type": "hole", "p": {"d": 9, "at": [20, 40], "thru": True}}]


def plane(n, area, c=(0, 0, 0)):
    return {"normal": list(n), "area": area, "center": list(c)}


def cyl(d, center=(20, 40, 1.5)):
    return {"diameter": d, "kind": "hole", "center": list(center), "axis": "z", "length": 3}


def is_l(with_holes=True):
    """The worker's `/build` answer for a 40 x 60 x 3 L bracket; `with_holes` drops the two M8 clearance holes."""
    return {
        "state": "ok", "bounds": [[0, 0, 0], [40, 60, 3]], "volume": 7200.0,
        "faces": {
            "planes": [plane((0, 0, -1), 2400, (20, 30, 0)), plane((0, 1, 0), 2400, (20, 60, 1.5)),
                       plane((0, 0, 1), 2400, (20, 30, 3))],
            "angles": [{"a": 0, "b": 1, "angle_deg": 90, "area_a": 2400, "area_b": 2400}],
            "cylinders": [cyl(9), cyl(9, (20, 50, 1.5))] if with_holes else [],
            "removed": [], "bolt_circles": [],
        },
        "png": {},
    }


def make_job(with_holes=True):
    contract = read_contract.build(BRIEF, ANSWER["items"], ANSWER["ignored"])
    assert contract["state"] == "locked", contract.get("errors")
    job_id = "job-recheck-test"
    with design_job._LOCK:
        design_job._STORE[job_id] = {
            "events": [], "created": 0.0,
            "result": {"contract": contract, "concepts": [{"name": "L bracket", "built": True}]},
        }
    return job_id, contract


def test_an_edited_tree_that_still_matches_is_done_and_the_contract_is_untouched():
    job_id, contract = make_job()
    before = contract["hash"]
    calls = []

    def build(steps, sections=None, render=None):
        calls.append(steps)
        return is_l()

    status, body = design_job.recheck(job_id, {"steps": STEPS, "material": "steel", "process": "cnc"},
                                      build_fn=build)
    assert status == 200, body
    assert body["success"] is True and body["check"]["done"] is True
    assert calls and calls[0] == STEPS
    assert body["contract"]["hash"] == before
    assert read_contract.verify_locked(body["contract"])


def test_the_item_the_edit_broke_is_named_and_never_called_a_pass():
    job_id, _ = make_job()

    def build(steps, sections=None, render=None):
        return is_l(with_holes=False)

    status, body = design_job.recheck(job_id, {"steps": STEPS, "material": "steel"}, build_fn=build)
    assert status == 200
    assert body["success"] is False and body["check"]["done"] is False
    broken = {r["id"]: r["state"] for r in body["check"]["items"] if r["state"] != "pass"}
    # The recorded k1 read writes the M8 as a dimension (d2), so that is the item the missing holes break; the
    # count (c1) breaks with them.
    assert "d2" in broken and broken["d2"] == "fail"      # the M8 clearance hole
    assert "c1" in broken                                 # the count of them
    assert body["check"]["broken"]
    # the job panel reads this, so it is stored on the job too
    assert design_job._STORE[job_id]["result"]["contract"]["check"]["done"] is False


def test_a_route_without_steps_is_refused_and_says_what_to_send():
    job_id, _ = make_job()
    status, body = design_job.handle_recheck(f"/design/job/{job_id}/recheck", {})
    assert status == 400
    assert "steps" in body["error"]


def test_an_unknown_job_is_404_and_a_job_without_a_locked_contract_is_409():
    assert design_job.recheck("no-such-job", {"steps": STEPS})[0] == 404
    with design_job._LOCK:
        design_job._STORE["job-no-contract"] = {"events": [], "created": 0.0, "result": {}}
    status, body = design_job.recheck("job-no-contract", {"steps": STEPS})
    assert status == 409 and "locked contract" in body["error"]


def test_a_contract_edited_after_the_lock_is_not_used_to_judge():
    job_id, contract = make_job()
    contract["items"][0]["value_mm"] = 999.0            # pretend someone changed a number after the lock
    status, body = design_job.recheck(job_id, {"steps": STEPS})
    assert status == 409
    assert "lock" in body["error"]


def test_a_worker_that_cannot_build_is_not_a_failed_contract():
    job_id, _ = make_job()

    def build(steps, sections=None, render=None):
        return {"state": "failed", "error": "the kernel refused the recipe"}

    status, body = design_job.recheck(job_id, {"steps": STEPS}, build_fn=build)
    assert status == 502
    assert body["state"] == "build_failed"
    assert "not measured" in body["error"]
    assert "check" not in design_job._STORE[job_id]["result"]["contract"]
