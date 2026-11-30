"""Item H (the regression test): a keyword veto must not come back.

Arya's review of 29 Nov 2026: "tambahkan tes regresi: veto kata kunci tidak boleh kembali (prompt dengan kata FEA,
torque, stress tetap masuk desain)". The veto was real and it was in the keyword layer: `GEAR_WORDS` held "torque",
"torsi", "rpm", "ratio" and "variant", so any brief that mentioned a torque was read as a gearbox question, and the
edit detection treated the article "the" as an edit, so "design an enclosure with the removable lid" was refused too.
Both are fixed at the source; these tests hold them fixed.
"""
import cad_codegen
import design_acceptance as acc
import design_flow as flow
import design_rules as R


def _obj(sentence: str) -> bool:
    return cad_codegen.looks_like_object_request(sentence, has_gearbox=False)


# ------------------------------------------------------------------ the words that used to veto a design
def test_a_brief_with_fea_stress_or_torque_is_still_a_design():
    for word, sentence in (("FEA", "Design a bracket 120 x 80 mm; run the FEA on it."),
                           ("stress", "Design a cover plate 200 x 150 mm and keep the stress under 80 MPa."),
                           ("torque", "Design a flange 140 mm; check the torque on the 4 bolts."),
                           ("torsi", "desain bracket 120 x 80 mm, cek torsi bautnya"),
                           ("rpm", "Design a pulley guard 220 mm; the shaft turns at 1450 rpm."),
                           ("ratio", "Design a lever 300 mm with a 3:1 ratio."),
                           ("variant", "Design a bracket and show me each variant at 120 mm.")):
        assert _obj(sentence), f"{word} must not veto a design: {sentence}"


def test_the_article_the_is_not_read_as_an_edit():
    assert _obj("Design an electronics enclosure 200 x 150 x 80 mm with the removable lid.")
    assert _obj("Design the bracket 120 x 80 x 6 mm.")


def test_a_gearbox_still_keeps_its_own_flow():
    assert not _obj("gearbox 15 kW ratio 8")
    assert not _obj("design a gearbox 15 kW ratio 8")
    assert not _obj("reducer 1:20, 3000 rpm input")


def test_a_question_with_no_object_and_no_design_verb_stays_with_the_bench():
    assert not _obj("berapa torsi baut M10 kelas 8.8?")
    assert not _obj("what is the torque on an M10 8.8 bolt?")


def test_the_gearbox_context_still_treats_only_a_new_design_as_new():
    assert cad_codegen.looks_like_object_request("design a new bracket 120 mm", has_gearbox=True) is True
    assert cad_codegen.looks_like_object_request("make the cover thicker", has_gearbox=True) is False


def test_every_acceptance_brief_passes_the_keyword_layer():
    for name, prompt in acc.PROMPTS:
        assert _obj(prompt), name


# ------------------------------------------------------------------ the door itself
def test_the_chat_design_door_opens_for_a_read_object_request():
    import main
    assert main._design_door_wins(None, None, False, True) is True, "an object request opens the design door"
    assert main._design_door_wins({"part": {}}, None, True, False) is True, "a CAD context keeps the door open"
    assert main._design_door_wins(None, None, False, False) is False, "nothing to build stays with the bench"
    assert main._design_door_wins(None, {"power_kw": 15}, False, True) is False, "a gearbox context wins"


# ------------------------------------------------------------------ and the flow behind the door
def test_a_brief_with_fea_words_runs_the_whole_pipeline(monkeypatch):
    import cad_router

    def concepts_for(msg, count, provider=None):
        return [{"name": f"Shape {i}", "idea": "a distinct construction"} for i in range(count)]

    def generate_concepts(message, concepts, provider=None, reply_language=None, deadline=None):
        return {"ok": True, "read_by": "fake", "answer": "", "requested": len(concepts),
                "written": len(concepts),
                "concepts": [{"name": c["name"], "idea": c["idea"], "ok": True,
                              "cad": {"title": c["name"], "code": "return { body };", "process": "cnc",
                                      "material": "aluminium", "params": []},
                              "answer": "", "error": None} for c in concepts]}

    monkeypatch.setattr(cad_router, "concepts_for", concepts_for)
    monkeypatch.setattr(cad_codegen, "generate_concepts", generate_concepts)
    res = flow.run("Design a bracket 120 x 80 x 6 mm; run the FEA and check the torque on the bolts.",
                   searcher=lambda q, n: ([], "no search in this test"))
    assert res["read"]["intent"] == "design"
    assert [e["stage"] for e in res["events"] if e.get("stage")][:1] == ["read"]
    assert acc.stage_order(res) == list(R.PART_STAGES)
    assert acc.refusals(res) == []
