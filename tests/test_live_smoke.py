"""Part 7: the live scoreboard never counts a false pass as a pass."""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import tools.live_smoke as live  # noqa: E402


def test_a_pass_claim_with_an_unchecked_item_is_a_false_pass():
    job = {"status": "done", "built": 2, "all_checks_pass": True,
           "variants": [{"contract": {"check": {"items": [{"id": "f1", "state": "not_checked"}]}}}]}
    verdict, why = live.classify(job)
    assert verdict == "false_pass", why


def test_a_pass_claim_with_nothing_built_is_a_false_pass():
    assert live.classify({"status": "done", "all_checks_pass": True, "built": 0})[0] == "false_pass"


def test_a_finished_job_with_every_item_measured_is_correct():
    job = {"status": "done", "built": 2, "all_checks_pass": True, "one_status": {"state": "done", "not_checked": []},
           "variants": [{"contract": {"check": {"items": [{"id": "f1", "state": "pass"}]}}}]}
    assert live.classify(job)[0] == "correct"


def test_an_honest_not_finished_is_not_an_error():
    for state in ("not_finished", "conflict", "ai_unavailable", "ai_budget_reached"):
        verdict, why = live.classify({"status": state, "built": 0, "one_status": {"state": state, "reason": "r"}})
        assert verdict == "honest", (state, why)


def test_the_scoreboard_names_the_false_passes_and_fails_on_them(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("IDRIS_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(live, "run", lambda url, token, files: [
        {"brief": "k1", "verdict": "correct", "why": ""},
        {"brief": "k4", "verdict": "false_pass", "why": "claims all checks pass with Ø200 unmeasured"}])
    out = tmp_path / "board.md"
    assert live.main(["--out", str(out)]) == 1
    text = out.read_text(encoding="utf-8")
    assert "false pass 1" in text and "k4" in text


def test_without_the_url_it_says_it_skipped(monkeypatch, capsys):
    monkeypatch.delenv("IDRIS_URL", raising=False)
    assert live.main([]) == 0
    assert "skipped: IDRIS_URL is not set" in capsys.readouterr().out
