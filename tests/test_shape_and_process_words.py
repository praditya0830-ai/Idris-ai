"""Bagian 3 (4 Dec 2026): the fallback knows a nozzle's shape and a metal powder-bed process.

The 4 Dec nozzle job said "Concept: prismatic base shape - no shape was named", and its research listed the SLS
minimum wall, the weld fillet and the CNC corner radius - no LPBF at all, although the brief says "metal LPBF".
The shape class comes from the reader (Bagian 1); these are the words that answer when the reader is away, and the
process table that decides which limits a part is shown.
"""
import design_flow as flow
import design_ladder as ladder
import design_rules as R
from physics import dfm_rules

BRIEF = ("Design a rocket nozzle for a LEAP 71 style test: inlet diameter 70 mm, convergent angle 30 degrees, "
         "throat diameter 30 mm, exit diameter 90 mm, wall 1.5 mm, flange 110 mm x 8 mm with 8 x M6 clearance holes "
         "on a 95 mm PCD, an internal helical cooling channel 2 x 2 mm, laser powder bed fusion in Inconel 718.")


def test_the_nozzle_words_read_as_a_revolved_part():
    for word in ("nozzle", "nosel", "nozel", "bell nozzle", "cone", "kerucut", "venturi", "throat", "funnel",
                 "corong", "diffuser", "bell"):
        cls = ladder.shape_class_of({}, f"Design a {word} for a thruster")
        assert cls["shape_class"] == "revolve", word
        assert cls["source"] == "words"


def test_the_nozzle_brief_reads_as_revolve_without_any_reader(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY",
                 "DASHSCOPE_API_KEY", "MOONSHOT_API_KEY", "NVIDIA_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    out = flow.read(BRIEF, None)
    assert out["shape_class"]["shape_class"] == "revolve", out["shape_class"]
    assert out["process"] == "lpbf", "laser powder bed fusion is LPBF, not SLS"


def test_every_name_of_metal_powder_bed_fusion_reads_as_lpbf():
    for words in ("LPBF", "SLM", "DMLS", "metal 3D print", "metal AM", "powder bed fusion",
                  "laser powder bed fusion", "direct metal laser sintering", "metal additive"):
        out = flow.read(f"bracket 80 x 60 x 8 mm steel, {words}", None)
        assert out["process"] == "lpbf", words


def test_the_lpbf_limits_are_lpbf_and_nothing_else():
    rows = flow._limits_for("lpbf")
    assert {r["process"] for r in rows} == {"lpbf"}
    rules = {r["rule"] for r in rows}
    assert "minimum wall" in rules and any("overhang" in r for r in rules)
    assert any("evacuation" in r for r in rules), "a closed cavity needs powder removal holes"
    assert not any("fillet" in r for r in rules), "a weld limit does not apply to a printed part"
    assert not any("corner radius" in r for r in rules), "a CNC corner radius does not apply either"
    assert all(r["source"] for r in rows)


def test_research_on_the_nozzle_shows_the_lpbf_limits_and_their_source():
    read_out = flow.read(BRIEF, None)
    res = flow.research(BRIEF, read_out)
    process = [s for s in res["sources"] if s["kind"] == "process"]
    assert process and {s["process"] for s in process} == {"lpbf"}
    assert any("ISO/ASTM 52911-1" in str(s["source"]) for s in process)
    assert all(s["source_status"] for s in process)


def test_a_cnc_part_is_shown_its_own_limits_only():
    rows = flow._limits_for("cnc")
    assert {r["process"] for r in rows} == {"cnc"}
    assert [r["rule"] for r in rows] == ["minimum wall", "smallest inside corner radius"]
    assert flow._limits_for("weld")[0]["process"] == "weld"
    assert {r["process"] for r in flow._limits_for("weld")} == {"weld"}


def test_the_lpbf_wall_table_carries_its_own_source_and_status():
    assert dfm_rules.WALL_MIN_MM["lpbf"]["stainless"] == 0.3
    text = dfm_rules.WALL_SOURCE["lpbf"]["text"]
    assert "ISO/ASTM 52911-1" in text and "guideline" in text
    assert dfm_rules.WALL_SOURCE["lpbf"]["status"] == dfm_rules.UNVERIFIED


def test_the_basis_hands_the_lpbf_limits_to_every_variant_writer():
    read_out = flow.read(BRIEF, None)
    calc = flow.calculate(read_out, None)
    basis = flow.design_basis(read_out, flow.research(BRIEF, read_out), calc, flow.concept(read_out))
    assert basis["shape_class"] == "revolve"
    assert [l["process"] for l in basis["limits"]] and set(l["process"] for l in basis["limits"]) == {"lpbf"}
    assert "Process limits" in basis["prompt"] and "lpbf" in basis["prompt"]
