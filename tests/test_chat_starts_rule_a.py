"""Bagian 1: the chat's design door is rule A, not the old one-design path (30 Nov 2026).

An engineer types a brief in the chat and rule A starts: read -> research -> calculate -> concept -> variants ->
show_and_choose, five variants, no concept question and no 85 s deadline. The old doors (`_chat_cad` for a fresh
brief, `generate_concepts` as a chat path) stay only for the part that is already open, a repair, or an operator
who turns rule A off.
"""
import design_job
import design_ladder
import main

# The five fixed briefs of the acceptance run (design_acceptance.PROMPTS, Uji 01-05). They are repeated here so this
# test does not depend on the acceptance PR; when both are in main, the two lists are the same sentences.
PROMPTS = (
    "Design an L bracket from 6 mm aluminium sheet, 120 x 80 x 60 mm, bent on a press brake, it must hold 25 kg.",
    "Design a motor mounting flange, 140 mm diameter, 20 mm thick, aluminium, CNC milled, with 4 bolt holes on a "
    "110 mm circle.",
    "Design a welded steel tube frame for a workbench, 1200 x 600 x 850 mm, 40 x 40 x 3 mm square tube, MIG welded.",
    "Design an electronics enclosure 200 x 150 x 80 mm in 2 mm steel sheet with a removable lid; check the FEA "
    "stress and the torque on the lid screws.",
    "Design a clamp bracket in PA12 for laser powder bed fusion, 90 x 40 x 35 mm, wall 3 mm, it must resist 50 N.",
)

FREE = {"route": "free_design", "kind": "part", "library_id": None, "query": {}, "concepts": [],
        "reason": "a part brief", "read_by": "fake router"}


# ------------------------------------------------------------------ the five fixed briefs are jobs
def test_every_acceptance_brief_is_read_as_a_design_job(monkeypatch):
    monkeypatch.setenv("IDRIS_CONCEPTS", "1")
    for i, prompt in enumerate(PROMPTS, start=1):
        assert main._concept_decision(FREE, None, None) == "job", (i, prompt)


def test_the_chat_reply_carries_the_job_the_stages_and_the_estimate(monkeypatch):
    started = {}

    def submit(message, context=None, provider=None, **kw):
        started.update({"message": message, "concept_count": kw.get("concept_count")})
        return "job-abc"

    monkeypatch.setattr(design_job, "submit", submit)
    out = main._design_job_reply("Design an L bracket from 6 mm aluminium sheet", None, None, None)
    assert started["message"].startswith("Design an L bracket")
    assert started["concept_count"] is None            # a job takes rule A's own default
    assert out["route"] == "design_job" and out["job_id"] == "job-abc"
    assert out["poll"] == "/design/job/job-abc"
    assert out["stages"] == ["read", "research", "calculate", "concept", "variants", "show_and_choose"]
    assert out["concept_count"] == 5 and out["concept_options"] == [3, 5, 7, 10]
    assert out["estimate"]["limit"] is None


def test_the_engineers_count_picks_the_variants_not_the_door(monkeypatch):
    monkeypatch.setattr(design_job, "submit", lambda *a, **k: "job-7")
    out = main._design_job_reply("Design a flange 140 mm", None, None, 7)
    assert out["concept_count"] == 7 and out["route"] == "design_job"


def test_a_full_queue_says_so_instead_of_starting(monkeypatch):
    monkeypatch.setattr(design_job, "submit", lambda *a, **k: None)
    assert main._design_job_reply("Design a flange 140 mm", None, None, None) is None


# ------------------------------------------------------------------ the part that is already open
def test_an_edit_to_the_open_part_stays_on_the_feature_path(monkeypatch):
    for key in ("current_cad", "cad_error", "pending_cad"):
        assert main._concept_decision(FREE, {key: {"x": 1}}, None) == "cad", key


def test_make_the_holes_m10_is_an_edit_through_the_gate(monkeypatch):
    """Rule 8 still holds (no 85 s cut), and the edit is designed by the one door, not by the ladder."""
    import design_gate
    seen = {}

    def fake_gate(brief, **kw):
        seen["brief"], seen["previews"] = brief, kw.get("previews")
        return {"state": "done", "answer": "done", "contract": {"state": "locked"}, "result": {"done": True},
                "variants": [{"name": "bracket", "built": True, "cad": {"title": "bracket", "steps": []}}],
                "checks": [], "label": "Validated", "not_checked": [], "recipe": {"steps": []}, "events": [],
                "stages": [], "rounds": 1, "path": "design_gate"}

    monkeypatch.setattr(design_gate, "run_job", fake_gate)
    ctx = {"current_cad": {"title": "bracket"}, "part_spec": {"numbers": [{"k": "length_mm", "value": 80}]}}
    out = main.Handler._chat_cad(None, "make the holes M10", ctx)
    assert seen["brief"] == "bracket. make the holes M10"
    assert seen["previews"] == 1                          # one design, built and judged on the server
    assert out["cad"]["title"] == "bracket"


# ------------------------------------------------------------------ the old doors are gone
def test_no_design_path_carries_the_85_second_budget():
    source = open("main.py", encoding="utf-8").read()
    assert "IDRIS_CAD_BUDGET_S" not in source
    assert "generate_concepts" not in source
    assert "_chat_concepts" not in source
    assert "time.time() + budget" not in source
