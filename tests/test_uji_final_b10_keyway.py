"""Uji final 20 Dec 2026, brief 10: the keyway width is read only where the brief writes it (shared sanity module)."""
import sanity_bridge

SHAFT = {"steps": [{"id": 1, "type": "cyl", "p": {"D": 20, "H": 200}}]}


def _kw(brief):
    return {r["id"]: r for r in sanity_bridge.rows("pre", recipe=SHAFT, brief=brief)}.get("sanity:keyway_width")


def test_length_after_keyway_is_not_its_width():
    r = _kw("A shaft Ø20 x 200 mm with a 6 x 6 mm keyway 40 mm long, 45 steel.")
    assert r["state"] == "pass" and r["measured"] == 6 and r["limit"] == 20


def test_keyway_without_a_written_width_is_not_checked():
    assert _kw("A shaft Ø20 with a keyway 40 mm long.")["state"] == "not_checked"


def test_a_written_width_wider_than_the_shaft_is_still_a_conflict():
    r = _kw("shaft Ø20, keyway width 25")
    assert r["state"] == "conflict" and r["measured"] == 25
