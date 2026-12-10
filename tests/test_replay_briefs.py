"""Part 4 of 10 Dec 2026: the Studio's real-stack test replays recorded Claude answers.

`IDRIS_REPLAY_BRIEFS=<dir>` makes the gate answer a brief from a recording (`read_answer` and `recipes` in the files
the seven-brief gate already keeps). No key is needed and nothing is spent. Any other brief asks Claude as before.

What this test holds:

  1. a recorded brief is found by its exact text, and its read and recipe are used;
  2. a brief with no recording is unchanged: no replay, no invented answer;
  3. an injected reader still wins over a recording (a test's own stub is never overridden).
"""
from __future__ import annotations

import json
import pathlib

import design_gate
import design_pipeline
import replay_briefs

ROOT = pathlib.Path(__file__).resolve().parent
FIX = ROOT / "fixtures" / "gate_recipes"
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")


def test_a_recorded_brief_runs_without_a_provider(monkeypatch):
    monkeypatch.setenv("IDRIS_REPLAY_BRIEFS", str(FIX))
    doc = replay_briefs.find(BRIEF)
    assert doc and doc.get("read_answer") and doc.get("recipes"), "the k1 recording is not in the fixture folder"
    calls = {"build": 0}

    def build(steps, sections=None, render=None):
        calls["build"] += 1
        return {"state": "failed", "error": "the stub worker built nothing"}

    got = design_gate.run_job(BRIEF, build=build)
    assert got["contract"] and got["contract"]["state"] == "locked", got.get("contract")
    assert calls["build"] >= 1, "the recorded recipe never reached the build"
    assert got["state"] != "done"


def test_a_brief_with_no_recording_is_not_replayed(monkeypatch):
    monkeypatch.setenv("IDRIS_REPLAY_BRIEFS", str(FIX))
    assert replay_briefs.enabled() is True
    assert replay_briefs.find("design a shelf that is not in any recording") is None


def test_an_injected_reader_wins_over_a_recording(monkeypatch):
    monkeypatch.setenv("IDRIS_REPLAY_BRIEFS", str(FIX))
    seen = {"read": 0}
    answer = json.loads((ROOT / "fixtures" / "claude_read" / "bughunt-6des-k1.json").read_text())["answer"]

    def ask_read(system, user):
        seen["read"] += 1
        return json.dumps(answer)

    got = design_gate.run_job(BRIEF, ask_read=ask_read, ask_recipe=lambda p: {},
                              build=lambda *a, **k: {"state": "failed", "error": "stub"})
    assert seen["read"] >= 1
    assert got["contract"] and got["contract"]["state"] == "locked"
