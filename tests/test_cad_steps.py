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
    assert got["steps"][3] == {"type": "fillet", "p": {"r": 2.0, "which": "vertical"}}


def test_a_wall_is_sent_as_the_workers_shell_with_the_face_the_recipe_opens():
    got = cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 40, "Hh": 40}},
                              {"id": "body", "type": "push", "p": {"dist": 20}},
                              {"id": "shell", "type": "wall", "p": {"t": 3, "open": "top"}}])
    assert got["steps"][-1] == {"type": "wall", "p": {"t": 3.0, "open": "top"}}


def test_a_feature_the_worker_cannot_build_is_refused_by_name_never_skipped():
    with pytest.raises(cad_steps.Unbuildable) as e:
        cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 40, "Hh": 40}},
                             {"id": "bend", "type": "smbase", "p": {}}])
    assert "smbase" in str(e.value) and "server kernel" in str(e.value)
    ok, why = cad_steps.rebuildable([{"id": "x", "type": "smbase", "p": {}}])
    assert ok is False and "smbase" in why


def test_the_analysis_steps_change_no_geometry_so_they_are_dropped_not_built():
    got = cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "circle", "D": 20}},
                               {"id": "b", "type": "push", "p": {"dist": 5}},
                               {"id": "m", "type": "motion"}, {"id": "s", "type": "sizes"}])
    assert [s["type"] for s in got["steps"]] == ["sketch", "extrude"]
    assert [d["type"] for d in got["dropped"]] == ["motion", "sizes"]


def test_a_pocket_is_sent_as_a_cut_from_the_top_face_not_an_additive_push():
    """A Studio pocket is its sketch on the top plane pushed in by -depth; the worker cuts from the top face."""
    got = cad_steps.to_worker([{"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 80, "Hh": 50}},
                              {"id": "body", "type": "push", "p": {"dist": 30}},
                              {"id": "pocket", "type": "sketch", "p": {"prof": "rect", "W": 74, "Hh": 44}},
                              {"id": "cut", "type": "push", "p": {"dist": -24, "op": "cut"}}])
    assert got["steps"][-1] == {"type": "push", "p": {"depth": 24.0, "op": "cut", "z": "top"}}


def test_a_bolt_circle_is_sent_as_the_workers_own_pattern_with_its_pcd():
    got = cad_steps.to_worker([{"id": "p", "type": "pattern",
                               "p": {"kind": "circle", "count": 8, "D": 6, "pcd": 95, "x": 0, "y": 0}}])
    assert got["steps"] == [{"type": "pattern", "p": {"kind": "circle", "d": 6.0, "count": 8, "pcd": 95.0,
                                                      "at": [0.0, 0.0], "thru": True}}]


def test_a_corner_group_of_four_holes_is_a_corner_pattern():
    got = cad_steps.to_worker([{"id": "p", "type": "pattern",
                               "p": {"kind": "corner", "D": 6, "inset": 4}}])
    assert got["steps"][0]["p"]["kind"] == "corner"
    assert got["steps"][0]["p"]["count"] == 4 and got["steps"][0]["p"]["inset"] == 4.0


def test_a_circular_pattern_without_a_pcd_is_refused_rather_than_placed_at_the_origin():
    with pytest.raises(cad_steps.Unbuildable) as e:
        cad_steps.to_worker([{"id": "p", "type": "pattern", "p": {"kind": "circle", "D": 6, "count": 8}}])
    assert "PCD" in str(e.value)


def test_an_operation_outside_the_workers_list_is_named_the_way_the_worker_names_it():
    with pytest.raises(cad_steps.Unbuildable) as e:
        cad_steps.to_worker([{"id": "s", "type": "sweep", "p": {}}])
    assert "operation 'sweep' not supported by the server kernel" in str(e.value)
