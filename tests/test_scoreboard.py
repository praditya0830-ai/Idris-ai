"""The nightly scoreboard: gates are data, a gate that did not run is a skip (never a pass), and a failure fails."""
import importlib
import json

sb = importlib.import_module("qa.scoreboard")

GATES = (
    {"id": "a", "kind": "x", "label": "the fast suite"},
    {"id": "b", "kind": "x", "label": "Uji A"},
)


def test_every_gate_is_run_and_reported_in_order():
    seen = []

    def runner(gate):
        seen.append(gate["id"])
        return {"status": "pass", "detail": "fine", "seconds": 1.5}

    got = sb.run(GATES, runner)
    assert seen == ["a", "b"]
    assert [r["id"] for r in got["rows"]] == ["a", "b"]
    assert got["ok"] is True and got["passed"] == 2 and got["failed"] == 0


def test_a_failure_makes_the_scoreboard_not_ok():
    def runner(gate):
        return {"status": "pass"} if gate["id"] == "a" else {"status": "fail", "detail": "no feature tree"}

    got = sb.run(GATES, runner)
    assert got["ok"] is False and got["failed"] == 1
    assert "no feature tree" in sb.markdown(got)


def test_a_skipped_gate_is_not_counted_as_a_pass():
    def runner(gate):
        return {"status": "skip", "detail": "IDRIS_SOLVER_URL is not set"}

    got = sb.run(GATES, runner)
    assert got["ok"] is True and got["skipped"] == 2 and got["passed"] == 0
    assert "not measured" in sb.markdown(got)


def test_a_gate_that_raises_is_a_failure_not_a_crash():
    def runner(gate):
        if gate["id"] == "b":
            raise RuntimeError("boom")
        return {"status": "pass"}

    got = sb.run(GATES, runner)
    assert got["failed"] == 1 and got["ok"] is False
    assert "raised RuntimeError" in got["rows"][1]["detail"]


def test_an_unknown_status_is_treated_as_a_failure():
    got = sb.run(GATES[:1], lambda g: {"status": "maybe"})
    assert got["rows"][0]["status"] == "fail" and got["ok"] is False


def test_only_runs_the_gate_named():
    got = sb.run(GATES, lambda g: {"status": "pass"}, only="b")
    assert [r["id"] for r in got["rows"]] == ["b"]


def test_a_scenario_without_a_solver_is_skipped_with_the_reason(monkeypatch):
    monkeypatch.delenv("IDRIS_SOLVER_URL", raising=False)
    got = sb.run_scenario({"kind": "scenario", "brief": "anything"})
    assert got["status"] == "skip" and "IDRIS_SOLVER_URL" in got["detail"]


def test_a_scenario_fails_when_the_answer_has_no_feature_tree(monkeypatch):
    monkeypatch.setenv("IDRIS_SOLVER_URL", "https://solver.test")
    monkeypatch.setattr(sb, "_post", lambda url, body, timeout=300.0: {"answer": "Here is a nozzle.", "cad": {}})
    got = sb.run_scenario({"kind": "scenario", "brief": "a nozzle"})
    assert got["status"] == "fail" and "feature tree" in got["detail"]


def test_a_scenario_passes_with_a_tree_and_labelled_numbers(monkeypatch):
    monkeypatch.setenv("IDRIS_SOLVER_URL", "https://solver.test")
    monkeypatch.setattr(sb, "_post", lambda url, body, timeout=300.0: {
        "answer": "Built it.",
        "cad": {"feature_tree": [{"id": i, "type": "push"} for i in range(10)],
                "numbers": [{"k": "inlet_d_mm", "label": "given"}, {"k": "bell_len", "label": "computed"}]}})
    got = sb.run_scenario({"kind": "scenario", "brief": "a nozzle"})
    assert got["status"] == "pass" and "10 feature steps" in got["detail"]


def test_a_scenario_fails_on_a_number_without_a_label(monkeypatch):
    monkeypatch.setenv("IDRIS_SOLVER_URL", "https://solver.test")
    monkeypatch.setattr(sb, "_post", lambda url, body, timeout=300.0: {
        "cad": {"feature_tree": [{"id": i, "type": "push"} for i in range(10)],
                "numbers": [{"k": "wall", "value": 3}]}})
    got = sb.run_scenario({"kind": "scenario", "brief": "a nozzle"})
    assert got["status"] == "fail" and "label" in got["detail"]


def test_the_report_is_written_as_json_and_markdown(tmp_path):
    out, md = tmp_path / "s.json", tmp_path / "s.md"
    code = sb.main(["--only", "health", "--out", str(out), "--markdown", str(md)])
    assert code == 0                                   # /health without a URL is a skip, not a failure
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["rows"][0]["id"] == "health" and saved["ok"] is True
    assert "nightly scoreboard" in md.read_text(encoding="utf-8")
