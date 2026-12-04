"""Bagian 1 (4 Dec 2026): Claude reads the brief, and every number it names is checked against the brief.

Stage 1 used to be local regexes only: numbers were taken without a name, capped at 12, and dropped when a value
repeated. The 4 Dec nozzle test came back as `size_1 .. size_6` with no `wall_t`, so the job asked "What wall
thickness should the part have?" although the brief says "wall 1.5 mm". Rule 2: Claude reads the brief; the keyword
rules are the fallback, and they say so.
"""
import json

import design_flow as flow
import llm

BRIEF = ("Design a rocket nozzle for a LEAP 71 style test: inlet diameter 70 mm, convergent angle 30 degrees, "
         "throat diameter 30 mm, exit diameter 90 mm, wall 1.5 mm, flange 110 mm x 8 mm with 8 x M6 clearance holes "
         "on a 95 mm PCD, an internal helical cooling channel 2 x 2 mm, laser powder bed fusion in Inconel 718.")

PARAMS = [
    {"k": "inlet_d", "value": 70, "unit": "mm", "quote": "inlet diameter 70 mm"},
    {"k": "convergent_half_angle", "value": 30, "unit": "deg", "quote": "convergent angle 30 degrees"},
    {"k": "throat_d", "value": 30, "unit": "mm", "quote": "throat diameter 30 mm"},
    {"k": "exit_d", "value": 90, "unit": "mm", "quote": "exit diameter 90 mm"},
    {"k": "wall_t", "value": 1.5, "unit": "mm", "quote": "wall 1.5 mm"},
    {"k": "flange_d", "value": 110, "unit": "mm", "quote": "flange 110 mm"},
    {"k": "flange_t", "value": 8, "unit": "mm", "quote": "flange 110 mm x 8 mm"},
    {"k": "bolt_count", "value": 8, "unit": "count", "quote": "8 x M6 clearance holes"},
    {"k": "bolt_size", "value": "M6", "quote": "8 x M6 clearance holes"},
    {"k": "bolt_pcd", "value": 95, "unit": "mm", "quote": "95 mm PCD"},
    {"k": "channel_w", "value": 2, "unit": "mm", "quote": "cooling channel 2 x 2 mm"},
    {"k": "channel_h", "value": 2, "unit": "mm", "quote": "cooling channel 2 x 2 mm"},
]


def _reader(params=None, **extra):
    answer = {"object": "rocket nozzle", "process": "laser powder bed fusion", "material": "Inconel 718",
              "shape_class": "revolve", "shape_reason": "a bell around a throat",
              "parameters": PARAMS if params is None else params, "requested_analyses": ["dfm"]}
    answer.update(extra)
    return answer


def test_the_nozzle_brief_gives_named_parameters_and_never_asks_for_the_wall():
    """The brief says "wall 1.5 mm", so `wall_t` is read and no wall question is asked (the 4 Dec finding)."""
    out = flow.read(BRIEF, None, reader=lambda text: _reader())
    names = {p["k"]: p for p in out["parameters"]}
    assert names["wall_t"]["value"] == 1.5 and names["throat_d"]["value"] == 30
    assert names["convergent_half_angle"]["unit"] == "deg"
    assert names["bolt_size"]["value"] == "M6", "a thread size is a parameter too"
    assert out["read_by"] == "claude (fixture)"
    assert out["dropped"] == [] and out["uncovered"] == [], out["dropped"] + out["uncovered"]
    calc = flow.calculate(out, None)
    assert [q["k"] for q in calc["questions"]] == [], "the wall was given; nothing about it is asked"


def test_a_number_the_brief_does_not_have_is_dropped_and_recorded():
    invented = PARAMS + [{"k": "flange_bolt_d", "value": 200, "unit": "mm", "quote": "flange bolts 200 mm"},
                         {"k": "thickness_mm", "value": 3, "unit": "mm", "quote": "wall 1.5 mm"}]
    out = flow.read(BRIEF, None, reader=lambda text: _reader(invented))
    keys = [p["k"] for p in out["parameters"]]
    assert "flange_bolt_d" not in keys, "a quote that is not in the brief is refused"
    assert "thickness_mm" not in keys, "a quote that does not hold its number is refused"
    assert len(out["dropped"]) == 2 and all(d["why"] for d in out["dropped"])
    assert "200" not in json.dumps(out["parameters"])


def test_two_numbers_of_the_same_value_stay_two_parameters():
    out = flow.read(BRIEF, None, reader=lambda text: _reader())
    eights = [p for p in out["parameters"] if p["value"] == 8]
    assert sorted(p["k"] for p in eights) == ["bolt_count", "flange_t"], "flange 8 mm and 8 holes are two facts"
    thirtys = [p for p in out["parameters"] if p["value"] == 30]
    assert sorted(p["k"] for p in thirtys) == ["convergent_half_angle", "throat_d"]


def test_a_number_the_reader_missed_is_kept_and_says_it_has_no_role():
    partial = [p for p in PARAMS if p["k"] not in ("bolt_pcd",)]
    out = flow.read(BRIEF, None, reader=lambda text: _reader(partial))
    assert any(p["k"].startswith("brief_number_") and p["value"] == 95 for p in out["parameters"])
    assert out["uncovered"] and "no role" in out["uncovered"][0]["source"]


def test_claude_reads_with_room_effort_medium_and_no_total_time_limit(monkeypatch):
    seen = {}

    def call(prov, system, user, max_tokens=500, timeout=None, thinking=None):
        seen.update(max_tokens=max_tokens, timeout=timeout, thinking=thinking, user=user, system=system)
        return json.dumps(_reader()), "claude-sonnet-5-5"

    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("IDRIS_LLM_ORDER", "claude")
    monkeypatch.setattr(llm, "call_provider", call)
    out = flow.read(BRIEF, None)
    assert out["read_by"] == "claude (claude-sonnet-5-5)"
    assert seen["max_tokens"] >= 16000 and seen["thinking"] == "medium" and seen["timeout"] == 0
    assert "every number" in seen["system"]


def test_claude_away_means_the_rules_read_and_the_label_says_so():
    def dead(text):
        raise llm.LLMError("read: provider returned HTTP 400: bad request", 400)

    out = flow.read(BRIEF, None, reader=dead)
    assert out["read_by"].startswith("read by fallback rules (AI unavailable: ")
    assert "HTTP 400" in out["read_by"]
    assert [s["k"] for s in out["sizes"]][:3] == ["size_1", "size_2", "size_3"]
    assert all(s["k"].startswith("size_") for s in out["sizes"]), "the fallback names no role"
    assert out["read_error"] and out["parameters"]


def test_no_provider_at_all_reads_by_rules_and_says_why(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY",
                 "DASHSCOPE_API_KEY", "MOONSHOT_API_KEY", "NVIDIA_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    out = flow.read("bracket 120 x 80 x 6 mm aluminium, CNC", None)
    assert "fallback rules" in out["read_by"] and "no AI provider" in out["read_by"]
    assert out["sizes"] and out["material"] == "aluminium" and out["process"] == "cnc"
