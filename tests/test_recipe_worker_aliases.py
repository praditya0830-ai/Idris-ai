"""The recipe's step parameters in the spelling the worker's builder reads (7 Dec 2026).

The recipe writer is Claude, and it is told every size is a millimetre; the contract's own field is `value_mm`; so it
writes `distance_mm`, `diameter_mm`, `points_mm`. `cad_worker/builder.mjs` reads `depth`, `d`, `points`. The
seven-brief run of 7 Dec 2026 refused **every** recipe on that difference alone ("an extrude needs a depth", "sketch
s1 has no points", "no sketch to extrude"), so no brief could be designed while both halves were right on their own.

These tests hold the translation: it adds the worker's name, it never changes a number, and it never overwrites a key
the recipe already wrote.
"""
from __future__ import annotations

import recipe_from_claude as rfc


def test_an_extrude_written_in_millimetres_is_a_depth_for_the_worker():
    steps = [{"id": "s1", "type": "sketch", "p": {"points": [[0, 0], [10, 0], [10, 5], [0, 5]]}},
             {"id": "s2", "type": "extrude", "p": {"sketch": "s1", "distance_mm": 40, "direction": "+Z"}}]
    got = rfc.worker_steps(steps)
    assert got[1]["p"]["depth"] == 40 and got[1]["p"]["distance_mm"] == 40
    assert got[0]["p"]["points"] == [[0, 0], [10, 0], [10, 5], [0, 5]]


def test_points_written_with_the_mm_suffix_reach_the_sketch():
    got = rfc.worker_steps([{"id": "s1", "type": "sketch", "p": {"points_mm": [[0, 0], [3, 0], [3, 60]]}}])
    assert got[0]["p"]["points"] == [[0, 0], [3, 0], [3, 60]]


def test_a_diameter_and_a_radius_get_the_workers_short_name():
    steps = [{"id": "s1", "type": "hole", "p": {"diameter_mm": 6.6, "through": True}},
             {"id": "s2", "type": "fillet", "p": {"radius_mm": 4}}]
    got = rfc.worker_steps(steps)
    assert got[0]["p"]["d"] == 6.6 and got[0]["p"]["diameter_mm"] == 6.6
    assert got[1]["p"]["r"] == 4


def test_a_rectangle_given_as_a_size_and_a_centre_is_readable():
    got = rfc.worker_steps([{"id": "s1", "type": "sketch",
                             "p": {"shape": "rectangle", "size_mm": [8.0, 12.7], "center": [23.05, 0]}}])
    p = got[0]["p"]
    assert (p["w"], p["h"]) == (8.0, 12.7) and p["at"] == [23.05, 0]


def test_a_key_the_recipe_already_wrote_is_never_overwritten():
    """The translation may add the worker's name; it may not change what the model decided."""
    got = rfc.worker_steps([{"id": "s1", "type": "extrude", "p": {"depth": 12, "distance_mm": 40}}])
    assert got[0]["p"]["depth"] == 12


def test_a_number_is_never_changed_by_the_translation():
    steps = [{"id": "s1", "type": "extrude", "p": {"distance_mm": 254.0, "diameter_mm": 50.8}}]
    p = rfc.worker_steps(steps)[0]["p"]
    assert p["depth"] == 254.0 and p["d"] == 50.8
    assert set(p.values()) >= {254.0, 50.8}
