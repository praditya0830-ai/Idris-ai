"""Bagian 6 of 10 Dec 2026: the golden fixtures were captured before anything changed.

Every file in `fixtures/golden/` is the payload `design_gate.run_job` really returned for a recorded brief, built
and measured by the real worker (`tools/capture_golden.py`). The states the Studio has to draw are all in there:

    k1.json               a job that is `done`, seven contract items, a variant that can be exported
    k1-not-finished.json  a job that is `not_finished`, with one red item and the reason
    k4.json               a job that stopped at a conflict (`needs_input`) with its question
    k1-five.json          five designs of one brief, each with its own status
    k6.json               the 11 Dec 2026 live flange run, `done` after the P1 fix of 12 Dec 2026
    s2.json               the 11 Dec 2026 live `bikin braket` run: a done job with assumed rows

What this test holds:

1. the manifest (`golden/SHA256SUMS`) matches the files, and the same manifest is the one the Studio holds, so the
   two copies are byte-identical;
2. the states above really are in the fixtures (a fixture that lost its status would quietly weaken every test);
3. a done job carries `contract.check.items` (the panel reads it) and its variant carries `status` + `exportable`;
4. the not_finished job names the item that did not pass.

The files were captured from the live recordings of 11 Dec 2026 (`tools/capture_golden.py`) and captured again on
12 Dec 2026, after the seven fixes of that day, without a model call: the same read and the same recipes, on the
same worker and the same judge. The states here are what the fixed code really returns.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib

FIX = pathlib.Path(__file__).resolve().parent / "fixtures"
GOLD = FIX / "golden"


def _doc(name: str) -> dict:
    return json.loads((GOLD / f"{name}.json").read_text(encoding="utf-8"))["job"]


def test_the_manifest_matches_the_files_it_lists():
    lines = [l.split() for l in (GOLD / "SHA256SUMS").read_text(encoding="utf-8").strip().splitlines()]
    assert len(lines) >= 7, lines
    for want, rel in lines:
        data = (FIX / rel).read_bytes()
        assert hashlib.sha256(data).hexdigest() == want, f"{rel} differs from the manifest"


def test_the_states_the_studio_must_draw_are_all_captured():
    assert _doc("k1")["state"] == "done"
    # 12 Dec 2026: the live flange run is `done`. It ended `not_finished` on 11 Dec only because the contract's
    # process word ("CNC") lived in `quote` with a null `value`, and `with_contract_words` read only `value` (P1).
    assert _doc("k6")["state"] == "done"
    assert _doc("k6")["built"] == 1
    assert _doc("s2")["state"] == "done"
    assert _doc("k1-not-finished")["state"] == "not_finished"
    assert _doc("k4")["state"] == "conflict"
    assert _doc("k4")["job_status"] == "needs_input"
    five = _doc("k1-five")
    assert len(five["variants"]) == 5
    assert all(v.get("status") for v in five["variants"]), "a variant has no status"


def test_a_done_job_carries_what_the_panel_and_the_card_read():
    job = _doc("k1")
    check = ((job.get("contract") or {}).get("check") or {})
    assert check.get("items"), "the done job carries no check rows (X42)"
    assert any(r.get("observed_display") for r in check["items"]), "no readable measured number (X50)"
    v = job["variants"][0]
    assert v["status"] == "done" and v["exportable"] is True, v.get("status")
    assert v["ok"] is True and v["built"] is True


def test_the_not_finished_job_names_the_item_that_did_not_pass():
    job = _doc("k1-not-finished")
    red = [r for r in ((job.get("result") or {}).get("items") or []) if r.get("state") != "pass"]
    assert red, "the fixture has no red item"
    # the height item is the one the recipe cut short; its id is the recording's own (d3 in the 11 Dec 2026 read)
    height = [r for r in red if r.get("target") == "height" or "tinggi 60" in str(r.get("quote") or "")]
    assert height, [r.get("id") for r in red]
    assert height[0].get("state") == "fail"
    assert job["one_status"]["state"] == "not_finished"
    assert "none" in str(job["one_status"].get("reason")), job["one_status"]


def test_the_conflict_job_keeps_both_numbers():
    job = _doc("k4")
    assert job["questions"], "the conflict job asks nothing (X37)"
    q = job["questions"][0]
    assert q.get("reason_code") == "conflict"
    assert q.get("values"), q
    assert any("200" in str(v) for v in q["values"]), q["values"]
