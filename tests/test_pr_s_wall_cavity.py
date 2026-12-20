"""PR S (brief 34) wall/cavity rule, shared sanity module (Tim solver review, 20 Dec 2026).

The Studio kernel's wall always removes one Z face (top if open = "top", else bottom), so the cavity is
dim - 2t on X and Y and dim - t on Z, also when the recipe does not name the open face."""
import sanity_bridge


def _rows(t, open_face=None):
    p = {"t": t}
    if open_face:
        p["open"] = open_face
    r = {"steps": [
        {"id": 1, "type": "sketch", "p": {"shape": "rect", "w": 100, "h": 60}},
        {"id": 2, "type": "push", "p": {"depth": 10}},
        {"id": 3, "type": "wall", "p": p},
    ]}
    return {x["id"]: x for x in sanity_bridge.rows("pre", recipe=r)}


def test_unstated_open_face_is_a_z_opening_with_one_wall():
    # 100 x 60 x 10 body, wall 6: inner z = 10 - 6 = 4 (one wall), not 10 - 12 = -2
    row = _rows(6)["sanity:wall_positive"]
    assert row["state"] == "pass", row
    assert row["measured"] == 4


def test_wall_that_closes_the_cavity_is_a_named_conflict():
    # wall 30 on the 60 side: inner y = 60 - 2x30 = 0
    row = _rows(30, "top")["sanity:wall_positive"]
    assert row["state"] == "conflict"
    assert "inner_y" in row["reason"] and "<= 0" in row["reason"]
