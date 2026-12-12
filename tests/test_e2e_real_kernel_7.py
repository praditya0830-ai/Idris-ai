"""PR C (7 Dec 2026): the seven exact briefs from `main.py` through `design_gate` on a real kernel.

What runs for real here:

  * the request enters at the real `/chat` handler in `main.py`, `design_route` reads it, `design_job.submit`
    starts the job and `design_job.run` runs it;
  * `design_gate.run_job` is the door: its own contract, its own rounds, `contract_check`'s judge;
  * the build is the real CAD worker (`IDRIS_CAD_WORKER_URL`), with `measure.mjs` measuring the solid.

What is replayed, because a test may not spend money or depend on the provider's mood:

  * the read: PR A's Sonnet recording for that brief (`tests/fixtures/claude_read/…`), byte for byte;
  * the recipe: the JSON Sonnet wrote on 7 Dec 2026 while this same worker built and judged it.

So a green run says the route, the contract, the recipe replay, the kernel and the judge still agree. It does not
say a new brief would be designed: that is `tools/run_live.py`'s job.

The expectations are the run's own results, not a wish list. Where a brief is not `done`, this file prints the item
that failed, the size that was measured for it and the item that was never checked — that is the result, and the
expectation is not bent to make it green.

    IDRIS_CAD_WORKER_URL=http://127.0.0.1:8099 IDRIS_CAD_WORKER_TOKEN=dev \
        pytest -q tests/test_e2e_real_kernel_7.py -s

Without `IDRIS_CAD_WORKER_URL` every test here is skipped with the reason: a stub that returns a canned measurement
would make this file lie.
"""
from __future__ import annotations

import io
import json
import os
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent
FIX = ROOT / "fixtures" / "gate_recipes"
SEVEN = ("k1", "k2", "k4", "k6", "s1", "s2", "enclosure")

WORKER = os.environ.get("IDRIS_CAD_WORKER_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not WORKER,
    reason="no real kernel: set IDRIS_CAD_WORKER_URL (and IDRIS_CAD_WORKER_TOKEN) to a running cad_worker, "
           "see .github/workflows/e2e-real-kernel.yml")


def fixture(name: str) -> dict:
    path = FIX / f"{name}.json"
    assert path.is_file(), f"{path} is missing: the recording this test replays was never made"
    return json.loads(path.read_text(encoding="utf-8"))


def _read_ask(doc: dict):
    """`read_contract.read` asks Claude for the contract; the recording is the answer it gave on 7 Dec 2026."""
    def ask(system, user):
        return doc["read_answer"]
    return ask


def _recipe_ask(doc: dict):
    """One recipe per call, in the order the gate asked for them; the last one is repeated."""
    box = {"i": 0}

    def ask(payload):
        saved = doc["recipes"]
        assert saved, "this brief's recording has no recipe: the run that made it never asked for one"
        i = min(box["i"], len(saved) - 1)
        box["i"] += 1
        return saved[i]
    return ask


def _post_chat(message: str) -> tuple[int, dict]:
    """The real `/chat` handler in this process: no socket, exactly what the browser would get."""
    import main
    h = object.__new__(main.Handler)
    raw = json.dumps({"message": message, "context": {}}).encode()
    h.path = "/chat"
    h.headers = {"Content-Length": str(len(raw))}
    h.rfile = io.BytesIO(raw)
    h.client_address = ("127.0.0.1", 1)
    got: dict = {}
    h._send_json = lambda code, payload: got.update(code=code, d=payload)
    h.do_POST()
    assert "d" in got, "the chat handler sent no answer"
    return got["code"], got["d"]


def _run_brief(monkeypatch, name: str) -> tuple[dict, dict]:
    """One brief: `/chat` -> `design_job` -> `design_gate` -> the real worker. -> (the /chat answer, the job)."""
    import design_gate
    import design_job

    doc = fixture(name)
    real_run_job = design_gate.run_job

    def replay(brief, **kw):
        kw.pop("ask_read", None)
        kw.pop("ask_recipe", None)
        # the same budget and the same number of designs the recording was made with, so the two can be compared:
        # the Studio's default is five designs, and this recording is one design through four rounds.
        kw["previews"] = int(doc.get("previews") or 1)
        kw.setdefault("rounds", int(doc.get("rounds_budget") or 4))
        return real_run_job(brief, ask_read=_read_ask(doc), ask_recipe=_recipe_ask(doc), **kw)

    monkeypatch.setattr(design_gate, "run_job", replay)

    def submit(request, **kw):
        job_id = kw.pop("job_id", None) or f"e2e-{name}"
        keep = {k: v for k, v in kw.items() if k in ("context", "provider", "measurements", "concept_count")}
        design_job.run(request, job_id=job_id, **keep)
        return job_id

    monkeypatch.setattr(design_job, "submit", submit)
    code, answer = _post_chat(doc["brief"])
    # 200 when the chat door starts the job itself, 202 when it queues it for the Studio to poll; both are a job.
    assert code in (200, 202), (code, answer)
    assert answer.get("route") == "design_job", answer
    job_id = answer.get("job_id")
    assert job_id, answer
    return answer, design_job.status(job_id)


def _line(item: dict) -> str:
    """One check item, with the size that decided it: the number a person can go and look up."""
    got = item.get("observed")
    unit = item.get("unit") or ""
    if isinstance(got, dict):
        got = ", ".join(f"{k}={v}" for k, v in list(got.items())[:4])
    measured = f"{got}{unit}" if got not in (None, "", {}) else "nothing measured"
    return (f"{item.get('id')} ({item.get('kind')}): {item.get('state')} — {item.get('reason') or item.get('how') or ''}"
            f" [quote \"{str(item.get('quote') or '')[:60]}\" · value {item.get('value') or '-'} · observed "
            f"{measured}]")


@pytest.mark.parametrize("name", SEVEN)
def test_a_brief_from_main_reaches_the_real_kernel(monkeypatch, name, capsys):
    doc = fixture(name)
    expect = doc["expect"]
    answer, job = _run_brief(monkeypatch, name)
    res = job.get("result") or {}

    # 1. it went through the door, not around it
    assert res.get("path") == "design_gate", res.get("path")
    assert str(res.get("rule") or "").startswith("one door"), res.get("rule")
    assert not answer.get("ai_code_step") and "ai_code_step" not in json.dumps(answer), \
        "the server sent a browser code step on the new path"

    # 2. the contract was the recording's, and the kernel really ran
    assert (res.get("contract") or {}).get("state") == "locked", res.get("contract")
    assert res.get("rounds") == expect["rounds"], f"{name}: {res.get('rounds')} rounds, recorded {expect['rounds']}"
    assert res.get("built") == expect["built"], f"{name}: {res.get('built')} built, recorded {expect['built']}"

    # 3. the verdict is the recorded one: no item goes green because the test wanted it to
    assert res.get("state") == expect["state"], f"{name}: {res.get('state')}, recorded {expect['state']}"
    assert res.get("label") == expect["label"]

    if [i for i in expect["items"] if i.get("state") == "reported"]:
        # A.7 of 11 Dec 2026, and P3 of 12 Dec 2026: a brief that asks for a report is answered with the three lists,
        # so a `report` row that does not decide `done` is still not left unanswered.
        text = str(res.get("answer") or "")
        assert "Dimensions measured on the part:" in text, text
        assert "Dimensions assumed, with their source:" in text, text
        assert "DFM:" in text and "FEA:" in text, text

    items = res.get("checks") or []
    failed = [i for i in items if i.get("state") == "fail"]
    unchecked = [i for i in items if i.get("state") == "not_checked"]
    recorded_failed = [i for i in expect["items"] if i.get("state") == "fail"]
    assert [i.get("id") for i in failed] == [i.get("id") for i in recorded_failed], \
        f"{name}: failed items changed\n" + "\n".join(_line(i) for i in items)

    if expect["state"] == "done":
        assert not failed and not unchecked, "\n".join(_line(i) for i in items)
        return

    # 4. not done, and the result says why, with the size that decided it
    assert res.get("label") == "Not validated"
    if res.get("built"):
        measured = res.get("measured") or {}
        assert measured.get("state") != "failed", \
            f"{name}: it says it built, but the worker failed: {str(measured)[:300]}"
        assert measured.get("bounds") or measured.get("volume") or measured.get("area"), \
            f"{name}: it says it built, but nothing was measured: {str(measured)[:300]}"

    if res.get("state") == "conflict":
        # Rule 11: a brief whose two numbers cannot both hold is reported, and is never made `done`.
        assert "cannot both hold" in str(res.get("answer") or ""), res.get("answer")
        print(f"\n{name}: conflict kept — {res.get('answer')}")
        return

    print(f"\n{name}: {res.get('state')} after {res.get('rounds')} round(s), built {res.get('built')}")
    for item in failed:
        assert item.get("reason") or item.get("observed") is not None, _line(item)
        print("  failed:      " + _line(item))
    for item in unchecked:
        print("  not checked: " + _line(item))
    if built_parts := [v for v in (res.get("variants") or []) if v.get("built")]:
        for v in built_parts:
            print(f"  part built: {v.get('name')}")
    measured = res.get("measured") or {}
    if measured.get("error"):
        print(f"  worker said: {measured.get('error')}")
    if not failed and not unchecked:
        # An assembly like S1 reports its parts' own results; when no contract item reaches this level the answer
        # has to say that nothing was measured, and it may never claim a pass.
        assert "0 of 0" in str(res.get("answer") or "") or res.get("job_reason"), res.get("answer")
        for e in res.get("events") or []:
            if e.get("status") in ("fail", "not_checked"):
                print(f"  step: {e.get('stage')} {e.get('status')} — {e.get('message')}")
        print(f"  no contract item reached the judge: {res.get('answer')}")


def test_the_enclosure_recording_builds_the_features_the_brief_asked_for():
    """Bagian 3.1 of 8 Dec 2026: R5 on four corners, a pocket, a Ø15 hole at (20, 25), and four corner holes.

    A `done` that does not show these on the solid would be a pass the part does not deserve, so the sizes are read
    from the recording's own measurement and from the worker, not from the recipe. The 11 Dec 2026 live run built
    this solid and still ended `not_finished`; P3 of 12 Dec 2026 answered the three rows that kept it red - the
    report sentence is a `report` row, "editable" is an `output` row that passes on the feature tree, and the
    material resolves - so the same recording is now `done`, and this test keeps both facts.
    """
    import cad_worker_client

    doc = fixture("enclosure")
    assert doc["expect"]["state"] == "done", doc["expect"]["state"]
    measured = cad_worker_client.build(doc["recipes"][0]["steps"])
    assert measured.get("state") == "ok", measured.get("error")
    faces = measured.get("faces") or {}
    cylinders = faces.get("cylinders") or []
    # R5 corners: four convex cylinders of Ø10, one at each corner of the 80 x 50 box
    corners = [c for c in cylinders if c.get("kind") == "convex" and abs(float(c.get("radius") or 0) - 5) < 0.05]
    assert len(corners) == 4, cylinders
    # the Ø15 hole, at the stated place
    fifteen = [c for c in cylinders if c.get("kind") == "hole" and abs(float(c.get("diameter") or 0) - 15) < 0.05]
    assert len(fifteen) == 1, cylinders
    assert abs(fifteen[0]["center"][0] - 20) < 0.2 and abs(fifteen[0]["center"][1] - 25) < 0.2, fifteen
    # four corner holes, and a pocket that was really cut
    small = [c for c in cylinders if c.get("kind") == "hole" and abs(float(c.get("diameter") or 0) - 3.4) < 0.05]
    assert len(small) == 4, cylinders
    pocket = [r for r in faces.get("removed") or [] if min(r.get("size") or [0]) >= 10]
    assert pocket, faces.get("removed")
    # every feature the brief asked for is on the solid, and the three rows that are not sizes the worker measures
    # are answered: `f1` (editable) passes on the variant's feature tree, `r1` is a report row that is shown and not
    # counted, and `a1` (the material) resolves to the brief's own AlMgSi 1 F31
    states = {i["id"]: i["state"] for i in doc["expect"]["items"]}
    assert states["f1"] == "pass" and states["r1"] == "reported" and states["a1"] == "pass", states
    assert "fail" not in states.values() and "not_checked" not in states.values(), states


def test_the_recorded_s1_parts_are_put_together_with_a_3_mm_gap():
    """Bagian 2 of 9 Dec 2026: two parts, the housing at 120 x 80 x 60, 30 gear teeth measured, gap 3 mm."""
    import cad_worker_client

    doc = fixture("s1")
    recipes = doc.get("recipes") or []
    gear = next(r for r in recipes if (r.get("steps") or [{}])[0].get("type") == "sketch"
                and "points" in ((r["steps"][0].get("p") or {})))
    housing = next(r for r in recipes if any((s.get("p") or {}).get("w") == 120 for s in r.get("steps") or []))
    # the gear is measured, not described: 30 teeth and the tip circle from the outline at mid-thickness
    built = cad_worker_client.build(gear["steps"])
    assert built.get("state") == "ok", built.get("error")
    teeth = (built.get("faces") or {}).get("gear") or {}
    assert int(teeth.get("teeth") or 0) == 30, teeth
    assert abs(float(teeth.get("tip_diameter") or 0) - 64) <= 0.64, teeth
    # the housing is the box the brief states
    box = cad_worker_client.build(housing["steps"])
    assert box.get("state") == "ok", box.get("error")
    (x0, y0, z0), (x1, y1, z1) = box["bounds"]
    assert [round(x1 - x0, 1), round(y1 - y0, 1), round(z1 - z0, 1)] == [120.0, 80.0, 60.0], box["bounds"]

    got = cad_worker_client.assembly([{"name": "gear", "steps": gear["steps"]},
                                     {"name": "housing", "steps": housing["steps"]}], gap_min=3)
    assert len(got.get("parts") or []) == 2, got
    assert got.get("clashes") == [], got.get("clashes")
    assert got.get("gaps") and all(g["gap"] >= 3 for g in got["gaps"]), got.get("gaps")
    # a gear inside the housing was moved clear, and the move says so
    assert got.get("placements"), "the gear and the housing were left at the same place"
    assert all(p.get("moved_mm", 0) > 0 and p.get("why") for p in got["placements"]), got["placements"]
    # and the run's own verdict is the done the fixture records
    assert doc["expect"]["state"] == "done" and doc["expect"]["built"] == 2, doc["expect"]["state"]


def test_the_recordings_are_complete_before_a_run_is_believed():
    """A fixture that is missing its read or its recipe would make the run above look like a design when it was not."""
    for name in SEVEN:
        doc = fixture(name)
        assert doc.get("brief") == (ROOT / "fixtures" / "briefs" / f"bughunt-6des-{name}.txt").read_text(
            encoding="utf-8").strip(), f"{name}: the fixture's brief is not the exact brief"
        assert doc.get("read_answer"), f"{name}: no recorded read"
        assert doc.get("read_calls_replayed", 0) >= 1, f"{name}: the read was never replayed"
        assert doc.get("recipes") or doc["expect"]["state"] == "conflict", \
            f"{name}: no recorded recipe and the run was not a conflict"
        assert doc.get("expect", {}).get("items") is not None, f"{name}: no recorded checks"
        assert doc.get("previews") == 1, f"{name}: the run this replays had no recorded budget"
        # the number of rounds is the recording's own; 1 is a recipe that was right first time (the enclosure
        # example of Bagian 3.1, 8 Dec 2026) and 12 is a live run that used the whole budget (11 Dec 2026); it may
        # never be a number the test picked
        assert 1 <= int(doc.get("rounds_budget") or 0) <= 12, \
            f"{name}: the run this replays had no recorded budget"
        assert doc.get("recorded_mode"), f"{name}: the fixture does not say where its recipes came from"
        assert WORKER or True      # the skip above already handled the missing kernel
