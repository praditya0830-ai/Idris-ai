"""L2 of 15 Dec 2026: an assumed row may carry a written source, and provenance never becomes given.

The source is `{kind: "standard"|"catalog", name, table|url, quote}`. Only a named source with a quote is
accountable; an empty quote or a URL without a name leaves the row assumed. A row labelled given whose number
came from such a source is downgraded, with label_was.
"""
from __future__ import annotations

import contract_assumed
import contract_check
import provenance


def _src(kind="standard", name="ISO 6336-5:2016", quote="Table 1, MQ through-hardened alloy steel"):
    return {"kind": kind, "name": name, "table": "Table 1", "url": "https://www.iso.org/standard/55353.html",
            "quote": quote}


def test_a_standard_quote_is_recorded_as_standard_with_the_source_name():
    row = {"id": "a1", "kind": "dimension", "quote": "pelat 5 mm", "value": 5, "unit": "mm",
           "value_mm": 5, "label": "assumed", "assumed_why": "chosen", "source": _src()}
    assert provenance.of(row, "pelat 5 mm") == "standard:ISO 6336-5:2016"


def test_a_catalogue_source_is_recorded_as_catalog():
    row = {"id": "a1", "kind": "dimension", "value": 20, "label": "assumed",
           "source": _src(kind="catalog", name="SKF bearing catalogue", quote="d = 20 mm, page 42")}
    assert provenance.of(row) == "catalog:SKF bearing catalogue"


def test_an_empty_quote_or_unnamed_url_keeps_the_row_assumed():
    empty = {"id": "a1", "kind": "dimension", "value": 5, "label": "assumed",
             "source": _src(quote="")}
    no_name = {"id": "a2", "kind": "dimension", "value": 5, "label": "assumed",
               "source": {"kind": "catalog", "name": "", "url": "https://example.org/catalog", "quote": "5 mm"}}
    assert provenance.of(empty) == "assumed"
    assert provenance.of(no_name) == "assumed"


def test_a_given_number_in_the_brief_keeps_given_even_with_a_table_source():
    row = {"id": "a1", "kind": "dimension", "quote": "pelat 5 mm", "value": 5, "unit": "mm",
           "value_mm": 5, "label": "given", "source": _src()}
    provenance.stamp([row], "pelat 5 mm")
    assert row["provenance"] == "given" and row["label"] == "given" and "label_was" not in row


def test_a_given_label_whose_number_is_not_in_the_brief_is_downgraded_with_label_was():
    row = {"id": "a1", "kind": "dimension", "quote": "pelat 5 mm", "value": 8, "unit": "mm",
           "value_mm": 8, "label": "given", "source": _src()}
    provenance.stamp([row], "pelat 5 mm")
    assert row["provenance"] == "standard:ISO 6336-5:2016"
    assert row["label"] == "assumed" and row["label_was"] == "given"


def test_the_recipe_merge_keeps_the_source_and_the_judge_stamps_it():
    contract = {"brief_text": "pelat 100 x 60 x 5", "items": [
        {"id": "d1", "kind": "dimension", "quote": "100 x 60 x 5", "value": 100, "unit": "mm",
         "value_mm": 100, "label": "given"}]}
    recipe = {"steps": [], "assumed": [
        {"id": "a1", "kind": "dimension", "quote_or_name": "hole spacing", "value": 20, "unit": "mm",
         "why": "standard spacing", "source": _src()},
        {"id": "a2", "kind": "dimension", "quote_or_name": "edge distance", "value": 10, "unit": "mm",
         "why": "chosen", "source": _src(quote="")}]}
    merged, rejected = contract_assumed.merge(contract, recipe)
    assert not rejected, rejected
    rows = {r["id"]: r for r in contract_check.check(merged, {}, recipe)["items"]}
    assert rows["a1"]["provenance"] == "standard:ISO 6336-5:2016"
    assert rows["a1"]["label"] == "assumed"
    assert rows["a2"]["provenance"] == "assumed"
