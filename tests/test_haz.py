"""P1h (13 Dec 2026): the HAZ strength of a welded aluminium alloy, and why this code holds none.

EN 1999-1-1 6.3.3 / Table 6.2 sets a softening factor rho_haz that turns the base alloy's proof strength into the
proof strength of its heat-affected zone. The tests below pin three things:

* with the table empty (the state of this repository), every lookup returns no factor and no strength, and says
  which table to read: the row stays `not_checked` instead of carrying a number nobody checked;
* the arithmetic is right when a verified row IS present: 0.5 x 276 MPa = 138 MPa, and the row names its page;
* a row without a page is not a verified row, so it is ignored exactly like a missing one.

The fill-in test uses a made-up page on purpose: it tests the plumbing, never the factor.
"""
from __future__ import annotations

import pytest

from physics import haz, weld_check


def test_the_table_is_empty_on_purpose_and_every_lookup_says_which_table_to_read():
    assert haz.HAZ_SOFTENING == {}
    for alloy in ("6061-T6", "6082-T6", "AlMgSi1 F31", "EN AW-6082 T6", None, "unobtainium"):
        got = haz.softening(alloy)
        assert got["rho_haz"] is None and got["status"] == "not_checked"
        assert "EN 1999-1-1" in got["message"] and "6.3.3" in got["message"]


def test_the_alloy_names_resolve_to_the_two_keys_the_table_could_hold():
    assert haz.alloy_key("AlMgSi1 F31") == "6082-t6"
    assert haz.alloy_key("EN AW-6082 T6") == "6082-t6"
    assert haz.alloy_key("Aluminium 6061-T6") == "6061-t6"
    assert haz.alloy_key("") is None


def test_no_strength_without_a_factor_even_when_the_proof_strength_is_known():
    got = haz.strength_mpa("6061-T6", 276.0)
    assert got["value"] is None and got["unit"] == "MPa" and got["status"] == "not_checked"


def test_a_verified_row_is_applied_as_rho_times_the_proof_strength(monkeypatch):
    monkeypatch.setitem(haz.HAZ_SOFTENING, "6082-t6",
                        {"rho_haz": 0.5, "page": "a page of EN 1999-1-1 Table 6.2 (test only)"})
    got = haz.strength_mpa("EN AW-6082 T6", 276.0)
    assert got["value"] == 138.0 and got["status"] == "checked"
    assert "Table 6.2" in got["source"]


def test_a_row_without_a_page_is_treated_as_missing(monkeypatch):
    monkeypatch.setitem(haz.HAZ_SOFTENING, "6061-t6", {"rho_haz": 0.5})
    got = haz.softening("6061-T6")
    assert got["rho_haz"] is None and "names no page" in got["message"]


def test_the_haz_row_of_a_checked_weld_carries_the_alloy_and_the_empty_column():
    row = weld_check.haz_check(material="6061-T6", process="arc welding", proof_mpa=276.0)
    assert row["status"] == "not_checked"
    assert row["haz_softening_factor"] is None and row["haz_strength_mpa"] is None
    assert "6061-T6" in row["haz_note"] and "EN 1999-1-1" in row["haz_note"]


def test_the_softened_strength_is_used_once_a_row_is_verified(monkeypatch):
    monkeypatch.setitem(haz.HAZ_SOFTENING, "6061-t6",
                        {"rho_haz": 0.5, "page": "a page of EN 1999-1-1 Table 6.2 (test only)"})
    row = weld_check.haz_check(material="6061-T6", process="arc welding", proof_mpa=276.0)
    assert row["haz_softening_factor"] == 0.5 and row["haz_strength_mpa"] == 138.0
    # but the row itself is still not a verdict: there is no WPS limit here
    assert row["status"] == "not_checked"


def test_the_design_loop_names_the_alloy_it_could_not_judge(monkeypatch):
    monkeypatch.setitem(haz.HAZ_SOFTENING, "6082-t6",
                        {"rho_haz": 0.5, "page": "a page of EN 1999-1-1 Table 6.2 (test only)"})
    got = haz.softening("6082-T6")
    assert got["status"] == "checked" and "rho_haz" in got["message"]
