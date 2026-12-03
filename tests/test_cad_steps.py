"""One recipe, two kernels: the Studio's feature steps translated into the CAD worker's steps (and refused when the
worker cannot build them, instead of skipping a feature and measuring a part that was only partly built)."""
import pytest

import cad_steps


def test_a_rectangle_sketch_and_its_push_become_the_worker_steps():
    got = cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 80, "Hh": 60}},
                               {"id": "body", "type": "push", "p": {"dist": 8, "op": "add"}}])
    assert got["steps"][0] == {"type": "sketch", "p": {"shape": "rect", "w": 80.0, "h": 60.0, "plane": "XY",
                                                       "at": [0.0, 0.0]}}
    assert got["steps"][1] == {"type": "extrude", "p": {"depth": 8.0}}
    assert got["dropped"] == []


def test_a_corner_point_profile_and_its_revolve_become_the_worker_steps():
    ents = [{"t": "line", "a": [31, 0], "b": [31, 180]}, {"t": "line", "a": [31, 180], "b": [34, 180]},
            {"t": "line", "a": [34, 180], "b": [34, 0]}]
    got = cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "ents", "ents": ents, "plane": "XZ"}},
                               {"id": "body", "type": "revolve", "p": {"axis": [0, 0, 1], "angle": 360}}])
    assert got["steps"][0]["p"]["points"] == [[31.0, 0.0], [31.0, 180.0], [34.0, 180.0]]
    assert got["steps"][0]["p"]["plane"] == "XZ"
    assert got["steps"][1] == {"type": "revolve", "p": {"axis": [0.0, 0.0, 1.0]}}


def test_a_through_hole_and_a_fillet_carry_their_numbers():
    got = cad_steps.to_worker([{"id": 1, "type": "sketch", "p": {"prof": "circle", "D": 70}},
                               {"id": 2, "type": "push", "p": {"dist": 6}},
                               {"id": 3, "type": "hole", "p": {"D": 6, "x": 20, "y": 0, "depthMode": "thru"}},
                               {"id": 4, "type": "edge", "p": {"mode": "fillet", "r": 2}}])
    assert got["steps"][2] == {"type": "hole", "p": {"d": 6.0, "at": [20.0, 0.0], "thru": True}}
    assert got["steps"][3] == {"type": "fillet", "p": {"r": 2.0}}


def test_a_feature_the_worker_cannot_build_is_refused_by_name_never_skipped():
    with pytest.raises(cad_steps.Unbuildable) as e:
        cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 40, "Hh": 40}},
                             {"id": "shell", "type": "wall", "p": {"t": 3}}])
    assert "shell" in str(e.value) and "wall" in str(e.value)
    ok, why = cad_steps.rebuildable([{"id": "x", "type": "wall", "p": {"t": 3}}])
    assert ok is False and "wall" in why


def test_the_analysis_steps_change_no_geometry_so_they_are_dropped_not_built():
    got = cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "circle", "D": 20}},
                               {"id": "b", "type": "push", "p": {"dist": 5}},
                               {"id": "m", "type": "motion"}, {"id": "s", "type": "sizes"}])
    assert [s["type"] for s in got["steps"]] == ["sketch", "extrude"]
    assert [d["type"] for d in got["dropped"]] == ["motion", "sizes"]


def test_a_cut_extrude_says_so_instead_of_building_an_additive_one():
    with pytest.raises(cad_steps.Unbuildable) as e:
        cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 10, "Hh": 10}},
                             {"id": "cut", "type": "push", "p": {"dist": 3, "op": "cut"}}])
    assert "cut" in str(e.value)
