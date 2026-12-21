"""Arya, 21 Dec 2026: a typed gearbox with its power and a speed or ratio goes to the gearbox solver, not the AI
recipe gate (the one exception to the one door of 7 Dec). A gearbox housing (no power) stays a part brief."""
import main


def test_gearbox_requirements_go_to_the_gearbox_solver():
    for t in ("gearbox 15 kW, 6000 rpm input, ratio 8:1, envelope 200 x 200 x 150 mm",
              "reducer 15 hp, rasio 8, muat 20x20x15 cm",
              "Design a gearbox, 15 kW, 1500 rpm, ratio 8",
              "gearbox 7.5 kW 3000 rpm 5:1 180x160x140"):
        r = main.design_route(t)
        assert r["route"] == "gearbox" and r["gate"] is False, t


def test_a_gearbox_part_without_power_stays_at_the_gate():
    assert main.design_route("An assembly: a gearbox housing 120 x 80 x 60 mm and a cover 120 x 80 x 8 mm")["route"] == "free_design"
    assert main.design_route("make a bracket for a 15 kW motor")["route"] == "free_design"


def test_gearbox_route_never_opens_the_design_door():
    # the gearbox route is neither a primitive nor a free design, so the AI recipe door stays shut
    assert main._design_door_wins(None, None, False, False) is False
