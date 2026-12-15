"""L4 of 15 Dec 2026: the 42CrMo4 contact limit in physics/gears.py matches its written source.

ISO 6336-5 (MQ) puts through-hardened alloy steel at ~300 HV around 750-800 MPa. 1050 MPa belongs to a nitrided
or induction-hardened variant. The table now carries 750 MPa (the conservative end, ISO 6336-5:2016 MQ, ~300 HV)
and cites the source; design_calc's 42CrMo4 value (750 MPa, #149) agrees with it.
"""
from __future__ import annotations

import design_calc
from physics.gears import GEAR_MATERIALS


def test_42crmo4_contact_limit_matches_the_cited_iso_source():
    row = GEAR_MATERIALS["42CrMo4"]
    assert row["sigma_H_lim"] == 750.0
    assert row.get("sigma_H_lim_not_checked") is False
    src = row["sigma_H_lim_source"]
    assert "ISO 6336-5" in src and "MQ" in src and "750 MPa" in src
    assert "through-hardened" in src.lower()
    assert row["sigma_H_lim_source_url"] == "https://www.iso.org/standard/55353.html"


def test_design_calc_42crmo4_does_not_contradict_gears_table():
    lim, kind, why, nitrided = design_calc._gear_material("roda gigi 42CrMo4 quenched and tempered")
    assert lim == GEAR_MATERIALS["42CrMo4"]["sigma_H_lim"] == 750.0
    assert kind == "through_hardened" and nitrided is False
    assert "750 MPa" in why and "ISO 6336-5" in why
