"""Holdout H8 (21 Dec 2026): "open box 100 x 40 x 50 with 20 mm wall" was built as a solid box with no wall step and
the judge said `wall_positive pass` (smallest dimension > 0). The judge reads the wall from the brief too: the cavity
inner y = 40 - 2x20 = 0 is a named conflict before the kernel, whether or not the recipe kept the wall step."""
from __future__ import annotations

import sanity_bridge


def box(L, W, H):
    return [{"id": "s", "type": "sketch", "p": {"shape": "rect", "w": L, "h": W, "at": [-L / 2, -W / 2]}},
            {"id": "p", "type": "push", "p": {"depth": H}}]


def wall_row(steps, brief):
    rows = sanity_bridge.rows("pre", recipe={"steps": steps}, brief=brief)
    return next(r for r in rows if r["id"] == "sanity:wall_positive")


H8 = "open box 100 x 40 x 50 with 20 mm wall"


def test_h8_solid_box_without_wall_step_is_a_named_conflict():
    r = wall_row(box(100, 40, 50), H8)
    assert r["state"] == "conflict" and r["measured"] == 0
    assert "inner_y = 40 - 2x20 = 0" in r["reason"]


def test_h8_with_the_wall_step_is_still_the_same_conflict():
    r = wall_row(box(100, 40, 50) + [{"id": "w", "type": "wall", "p": {"t": 20, "open": "top"}}], H8)
    assert r["state"] == "conflict" and "inner_y = 40 - 2x20 = 0" in r["reason"]


def test_indonesian_wall_is_read_the_same_way():
    r = wall_row(box(100, 40, 50), "kotak terbuka 100 x 40 x 50, tebal dinding 20 mm")
    assert r["state"] == "conflict" and r["measured"] == 0


def test_h7_open_box_that_fits_passes_when_hollowed():
    r = wall_row(box(120, 80, 30) + [{"id": "w", "type": "wall", "p": {"t": 15, "open": "top"}}],
                 "open box 120 x 80 x 30 with 15 mm wall")
    assert r["state"] == "pass"


def test_a_wall_the_brief_asks_for_but_the_recipe_dropped_is_not_a_pass():
    r = wall_row(box(120, 80, 30), "open box 120 x 80 x 30 with 15 mm wall")
    assert r["state"] == "warning" and "cavity was not built" in r["reason"]


def test_profiles_round_bodies_and_plates_are_not_read_as_box_shells():
    assert wall_row(box(150, 50, 20), "A U-channel 150 mm long, 50 mm wide, 20 mm deep, 2 mm wall")["state"] == "pass"
    assert wall_row(box(150, 90, 8), "plate 150 x 90 x 8 mm")["state"] == "pass"
    tube = [{"id": "s", "type": "sketch", "p": {"shape": "circle", "d": 40, "at": [0, 0]}},
            {"id": "p", "type": "push", "p": {"depth": 30}}]
    assert wall_row(tube, "bearing housing OD 40 with 5 mm wall")["state"] == "pass"
