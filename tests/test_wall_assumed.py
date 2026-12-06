"""Part 4 of 5 Dec 2026: a wall nobody stated is assumed from a named source, and the question sits beside the result.

Rule 4 of `specs/aturan-desain-idris.md`: "Bangun dulu, tanya menyusul." An enclosure, housing or box whose brief
states no wall thickness used to stop at `needs_input` when the IDRIS table had no row for its process and material,
so the design waited for a number the engineer had not been asked about. Now `wall_t` is assumed from a named source
- the IDRIS table for the process and material, IDRIS's enclosure default for an enclosure, the machining table when only
the material is known - labelled `assumed`, with the question still shown beside the result.

What these tests hold:

  * the enclosure brief gives `wall_t` assumed, with its source, and no `needs_input`;
  * a named process and material still use their own row of the IDRIS table;
  * a part with a material but no process uses the machining row, and says why;
  * a part with nothing named keeps its question, because there is no source to assume from (rule 3);
  * Calculate always returns an object with numbers, never null.
"""
import design_flow as flow

ENCLOSURE = ("Design an enclosure 120 x 80 x 60 mm in AlMgSi 1 F31, one Ø15 hole at (20, 25) and four mounting "
             "holes at the corners.")


def _wall(calc):
    return next((n for n in calc.get("numbers") or [] if n.get("k") == "wall_t"), None)


def _preview_row():
    return {"variant": 1, "name": "Enclosure", "preview": {"state": "ok", "svg": "<svg/>"},
            "built": False, "ok": False}


def test_the_enclosure_brief_gets_an_assumed_wall_from_a_named_source():
    read_out = flow.read(ENCLOSURE, None)
    calc = flow.calculate(read_out, {})
    wall = _wall(calc)
    assert wall is not None, calc
    assert wall["label"] == "assumed", wall
    assert wall["value"] == 3.0 and wall["unit"] == "mm"
    # Part 3 (5 Dec 2026): no handbook page nobody verified. The default is IDRIS's own table, with an id.
    assert wall["idris_table"] == "idris.enclosure.wall_default", wall
    assert wall["idris_table"] in wall["source"], wall["source"]
    assert "Machinery" not in wall["source"], wall["source"]
    assert calc["state"] != "needs_input", calc["state"]
    advisory = [q for q in calc["questions"] if q.get("k") == "wall_t"]
    assert advisory and advisory[0]["blocking"] is False, calc["questions"]
    assert "change it" in advisory[0]["question"]
    assert flow.job_state({"variants": [_preview_row()], "questions": calc["questions"]})[0] == "done"


def test_a_named_process_and_material_use_their_own_table_row():
    read_out = flow.read("sheet metal enclosure 120 x 80 x 60 mm in AlMgSi 1 F31", None)
    calc = flow.calculate(read_out, {})
    wall = _wall(calc)
    assert wall is not None and wall["value"] == 1.0, wall
    assert wall["idris_table"] == "idris.dfm.wall_min[sheet][aluminium]", wall
    assert wall["idris_table"] in wall["source"], wall["source"]


def test_a_material_with_no_process_uses_the_machining_row_and_says_so():
    read_out = flow.read("bracket 120 x 80 x 6 mm in AlMgSi 1 F31, one Ø15 hole at (20, 25)", None)
    calc = flow.calculate(read_out, {})
    wall = _wall(calc)
    assert wall is not None and wall["label"] == "assumed", wall
    assert wall["idris_table"] == "idris.dfm.wall_min[cnc][aluminium]", wall
    assert wall["idris_table"] in wall["source"], wall["source"]
    assert "no process" in wall["source"]


def test_a_brief_with_nothing_to_assume_from_keeps_its_question():
    # No material, no process and not an enclosure: there is no named source, so rule 3 keeps the question.
    read_out = flow.read("a bracket 120 x 80 x 6 mm", None)
    calc = flow.calculate(read_out, {})
    assert _wall(calc) is None, calc.get("numbers")
    blocking = [q for q in calc["questions"] if q.get("k") == "wall_t" and q.get("blocking") is not False]
    assert blocking, calc["questions"]


def test_calculate_always_returns_numbers_after_the_stage_finished():
    read_out = flow.read(ENCLOSURE, None)
    calc = flow.calculate(read_out, {})
    assert isinstance(calc, dict) and calc.get("numbers"), calc
    assert calc.get("flat", {}).get("wall_t") == 3.0, calc.get("flat")
