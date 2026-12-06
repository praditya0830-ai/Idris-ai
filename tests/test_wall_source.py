"""Part 3 of 5 Dec 2026: an assumed wall must name a source a reader can look up.

The first version cited `Machinery's Handbook, 31st ed.` for the enclosure wall without a table or a page, so the
number behind it could not be checked - and IDRIS cannot show a page it never opened. Every assumed wall now carries
an IDRIS table id (`idris_table`), the same id appears in `source`, and the tables themselves live in
`physics/dfm_rules.py`: the per-process rows, plus the enclosure default with an id of its own.
"""
from __future__ import annotations

import inspect

import pytest

import design_flow as flow
from physics import dfm_rules

CASES = [
    ({"process": "sheet", "material": "aluminium", "request": "sheet metal enclosure"},
     "idris.dfm.wall_min[sheet][aluminium]"),
    ({"process": None, "material": None, "request": "aluminium enclosure 80 x 50 x 30 mm"},
     "idris.enclosure.wall_default"),
    ({"process": None, "material": "aluminium", "request": "bracket 120 x 80 x 6 mm"},
     "idris.dfm.wall_min[cnc][aluminium]"),
    ({"process": "fdm", "material": None, "request": "bracket 120 x 80 x 20 mm"},
     "idris.dfm.wall_min[fdm][*]"),
]


@pytest.mark.parametrize("read_out,table", CASES, ids=["sheet+material", "enclosure", "material only",
                                                      "process only"])
def test_every_assumed_wall_names_its_table(read_out, table):
    got = flow._wall_assumption(read_out)
    assert got is not None, read_out
    assert got["idris_table"] == table, got
    assert got["idris_table"] in got["source"], got["source"]
    # A source that cannot be looked up is not a source: no handbook page IDRIS never verified.
    assert "Machinery" not in got["source"], got["source"]
    assert " p. " not in got["source"] and "Table " not in got["source"], got["source"]


def test_the_tables_behind_those_ids_exist_and_say_what_they_are():
    for process, row in dfm_rules.WALL_MIN_MM.items():
        assert isinstance(row, dict) and row, process
    default = dfm_rules.ENCLOSURE_DEFAULT_WALL
    assert default["id"] == "idris.enclosure.wall_default"
    assert default["mm"] == 3.0
    assert "design default" in default["basis"]
    assert default["status"].startswith("guideline"), default["status"]
    assert dfm_rules.WALL_TABLE_ID == "idris.dfm.wall_min"


def test_the_calculated_wall_carries_the_id_next_to_the_number():
    read_out = flow.read("aluminium enclosure 80 x 50 x 30 mm in AlMgSi 1 F31, wall not stated", None)
    calc = flow.calculate(read_out, {})
    wall = next(n for n in calc["numbers"] if n.get("k") == "wall_t")
    assert wall["value"] == 3.0 and wall["label"] == "assumed"
    assert wall["idris_table"] == "idris.enclosure.wall_default"
    assert wall["idris_table"] in wall["source"]
    question = next(q for q in calc["questions"] if q.get("k") == "wall_t")
    assert wall["idris_table"] in question["question"], question


def test_no_handbook_page_is_cited_anywhere_in_the_wall_path():
    source = inspect.getsource(flow)
    assert "Machinery's Handbook" not in source, "the wall path must not cite a page nobody verified"
