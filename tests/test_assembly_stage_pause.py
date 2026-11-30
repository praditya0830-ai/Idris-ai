"""Rules B and C in the assembly job: the stage table, "part 3 of 11", a pause between parts, and parts kept.

The designer is injected, so no AI runs, and every plan goes through `assembly_plan.validate` exactly as the route
does. A stage the job does not reach (the assembly's simulation, its DFM) is `not_run`, the same thing the answer
says in `not_checked`.
"""
import json
import os
import threading
import time

import assembly_ext
import assembly_plan
import design_rules as R
import http_ext

FEATURES = {"feature_tree": [{"type": "sketch"}, {"type": "push"}], "code": "const body = null;"}


def _plan(custom=2, standard=0):
    parts = [{"id": f"p{i}", "name": f"Part {i}", "role": "carries the load", "qty": 1, "standard": False,
              "dims": {"length_mm": 100 + i}, "sources": {"length_mm": "you"}} for i in range(custom)]
    parts += [{"id": f"m{i}", "name": f"M6 bolt {i}", "role": "fastens", "qty": 4, "standard": True}
              for i in range(standard)]
    ids = [p["id"] for p in parts]
    interfaces = ([{"between": [ids[0], ids[1]], "kind": "bolted", "params": {"d_mm": 6},
                    "source": "table: ISO 4017 M6"}] if len(ids) > 1 else [])
    frames = [{"part_id": i, "origin_mm": [0, 0, 0], "axis": [0, 0, 1], "x_axis": [1, 0, 0]} for i in ids]
    plan, errs = assembly_plan.validate({"parts": parts, "interfaces": interfaces, "frames": frames,
                                         "sources": {}, "questions": []})
    assert not errs, errs
    return plan


def _designer(calls=None):
    def d(prompt, prov=None, ctx=None):
        if calls is not None:
            calls.append((ctx or {}).get("assembly_part"))
        return {"ok": True, "cad": dict(FEATURES), "fidelity": "features"}
    return d


def _job(plan, designer, paused=False, job_id=None):
    job_id = job_id or f"t{time.time_ns()}"
    job = {"id": job_id, "request": "a frame with a bracket", "plan": plan, "parts": [], "events": [],
           "status": "queued", "started": time.time(), "finished": None, "error": None, "assembly": None,
           "stopped": None, "provider": None, "designer": designer, "review": None, "skipped": [],
           "redesigns": [], "review_gate": False, "review_since": None, "paused": paused,
           "resume": threading.Event() if paused else None, "stored": 0}
    assembly_ext._JOBS[job_id] = job
    return job


# ------------------------------------------------------------------ the rule and its stages
def test_the_rule_follows_the_plan_and_brings_its_stage_plan():
    mini = assembly_ext.rule_block(_plan(custom=3))
    assert mini["rule"] == R.RULE_MINI and mini["stage_count"] == 9
    assert mini["variants_per_part"] == 3
    big = assembly_ext.rule_block(_plan(custom=7))
    assert big["rule"] == R.RULE_BIG
    assert big["variant_roles"] == ["recommended", "alternative", "alternative"]
    assert big["needs_approval"] == ["assembly_plan", "subassembly_review"]


def test_a_mini_assembly_ends_at_its_own_review_stage():
    job = _job(_plan(custom=3), _designer())
    assembly_ext.run_job(job, designer=job["designer"])
    st = assembly_ext.status(job["id"])
    states = {r["stage"]: r["state"] for r in st["stages"]}
    assert states["part_design"] == "done" and states["outputs"] == "done"
    assert states["assembly_review"] == "not_run", "no gate was asked for, so no review happened"
    assert states["simulation"] == "not_run" and states["references"] == "not_run"
    assert st["stage"] == "outputs" and st["rule"] == R.RULE_MINI


def test_a_big_assembly_reports_its_subassembly_review_and_progress():
    job = _job(_plan(custom=7), _designer(), job_id=f"big{time.time_ns()}")
    assembly_ext.run_job(job, designer=job["designer"])
    st = assembly_ext.status(job["id"])
    assert st["rule"] == R.RULE_BIG and st["progress"]["parts_total"] == 7
    assert st["progress"]["parts_done"] == 7
    assert st["progress"]["text"] == "part 7 of 7"
    assert st["stage"] == "outputs"


def test_progress_names_the_part_being_designed_now():
    job = _job(_plan(custom=3), _designer(), job_id=f"p{time.time_ns()}")
    job["parts"] = [{"id": "p0", "name": "Part 0", "status": "done"},
                    {"id": "p1", "name": "Part 1", "status": "designing"},
                    {"id": "p2", "name": "Part 2", "status": "queued"}]
    job["status"] = "running"
    p = assembly_ext.progress_of(job)
    assert p["text"] == "part 2 of 3" and p["current_part"]["id"] == "p1" and p["parts_done"] == 1


# ------------------------------------------------------------------ the pause
def test_a_paused_job_designs_nothing_until_it_is_resumed():
    calls = []
    job = _job(_plan(custom=2), _designer(calls), paused=True)
    t = threading.Thread(target=assembly_ext.run_job, args=(job,), kwargs={"designer": job["designer"]},
                         daemon=True)
    t.start()
    try:
        time.sleep(0.3)
        assert calls == [], "a pause stops before the first part"
        assert assembly_ext.status(job["id"])["status"] == "paused"
    finally:
        # a failed assertion must not leave the slot taken by a paused job, or the next test waits forever
        code, body = assembly_ext.pause_job(job["id"], {"paused": False})
    assert code == 200 and body["paused"] is False
    t.join(10)
    assert len(calls) == 2
    assert assembly_ext.status(job["id"])["status"] == "done"


def test_the_pause_is_refused_by_a_finished_job_and_an_unknown_one():
    job = _job(_plan(custom=2), _designer())
    assembly_ext.run_job(job, designer=job["designer"])
    assert assembly_ext.pause_job(job["id"], {"paused": True})[0] == 409
    assert assembly_ext.pause_job("nope", {"paused": True})[0] == 404


def test_the_pause_routes_are_registered():
    assert http_ext.known_post("/assembly/job/abc/pause") is True
    assert http_ext.known_post("/assembly/job/abc/resume") is True
    job = _job(_plan(custom=2), _designer(), job_id=f"route{time.time_ns()}")
    job["status"] = "running"
    code, body = http_ext.handle_post(f"/assembly/job/{job['id']}/pause", {})
    assert code == 200 and body["paused"] is True
    code, body = http_ext.handle_post(f"/assembly/job/{job['id']}/resume", {})
    assert code == 200 and body["paused"] is False


# ------------------------------------------------------------------ a part is kept when it is designed
def test_every_designed_part_is_kept_at_once(tmp_path, monkeypatch):
    monkeypatch.setenv(assembly_ext.STORE_ENV, str(tmp_path))
    job = _job(_plan(custom=2, standard=1), _designer(), job_id=f"keep{time.time_ns()}")
    assembly_ext.run_job(job, designer=job["designer"])
    st = assembly_ext.status(job["id"])
    assert st["status"] == "done" and st["stored"] == 2, "the standard part is bought, not designed"
    rows = [json.loads(line) for line in (tmp_path / f"{job['id']}.jsonl").read_text().splitlines()]
    assert [r["part_id"] for r in rows] == ["p0", "p1"]
    assert all(r["status"] == "done" and r["cad"] for r in rows)
