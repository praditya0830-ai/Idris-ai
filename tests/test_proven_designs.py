"""The proven-design library: only green designs are kept, and they are offered as an example, never as the answer."""
import json

import proven_designs as p

BRIEF = "rocket nozzle, inlet diameter 70 mm, throat diameter 22 mm at 96 mm, wall thickness 3 mm"
STEPS = [{"id": 1, "type": "sketch", "p": {"plane": "XZ", "points": [[3, 0], [12, 0], [12, 40]]}},
         {"id": 2, "type": "revolve", "p": {}}]
DONE = {"status": "done", "rounds": 3,
        "checks": {"checks": [{"name": "throat", "given": 22, "observed": 22.0, "state": "pass"},
                              {"name": "wall", "given": 3, "observed": 3.0, "state": "pass"}]}}


def test_the_same_family_matches_whatever_its_numbers_are(tmp_path, monkeypatch):
    monkeypatch.setenv(p.DIR_ENV, str(tmp_path))
    a = p.fingerprint("nozzle inlet diameter 70 mm")
    b = p.fingerprint("a nozzle with inlet 90 mm and exit 120 mm")
    assert a == b
    assert p.fingerprint("a bracket 100 x 40") != a


def test_a_green_design_is_stored_with_its_steps_and_checks(tmp_path, monkeypatch):
    monkeypatch.setenv(p.DIR_ENV, str(tmp_path))
    got = p.store(BRIEF, DONE, STEPS, shape_class="revolve", commit="abc1234")
    assert got["stored"] is True
    entry = p.lookup("another nozzle, throat 30 mm", "revolve")
    assert entry["steps"] == STEPS and entry["commit"] == "abc1234"
    assert [c["name"] for c in entry["checks"]] == ["throat", "wall"]


def test_a_design_that_did_not_pass_is_never_kept(tmp_path, monkeypatch):
    monkeypatch.setenv(p.DIR_ENV, str(tmp_path))
    for status in ("not_finished", "not_checked", "stopped"):
        got = p.store(BRIEF, {"status": status, "checks": {"checks": []}}, STEPS)
        assert got["stored"] is False and status in got["reason"]
    assert p.lookup(BRIEF) is None                      # nothing was written, so there is no example to offer


def test_a_design_with_no_steps_is_not_kept(tmp_path, monkeypatch):
    monkeypatch.setenv(p.DIR_ENV, str(tmp_path))
    got = p.store(BRIEF, DONE, [])
    assert got["stored"] is False and "no feature steps" in got["reason"]


def test_the_prompt_block_is_an_example_and_says_the_sizes_must_not_be_copied(tmp_path, monkeypatch):
    monkeypatch.setenv(p.DIR_ENV, str(tmp_path))
    p.store(BRIEF, DONE, STEPS, commit="abc1234")
    block = p.prompt_block(p.lookup(BRIEF))
    assert "PROVEN EXAMPLE" in block
    assert "NOT the answer" in block and "Do not copy the example's sizes" in block
    assert "revolve" in block and "ABC1234" not in block
    assert p.prompt_block({}) == ""
    assert p.prompt_block(None) == ""


def test_the_library_lists_designs_newest_first_without_step_bodies(tmp_path, monkeypatch):
    monkeypatch.setenv(p.DIR_ENV, str(tmp_path))
    p.store(BRIEF, DONE, STEPS, commit="aaa1111")
    p.store("bracket 100 x 40 mm, 4 x ⌀6 holes", DONE, STEPS, commit="bbb2222")
    got = p.list_proven()
    assert len(got) == 2
    assert all("steps" in g and isinstance(g["steps"], int) for g in got)          # a count, not the bodies
    assert {g["shape"] for g in got} == {"nozzle", "bracket"}


def test_using_an_example_is_counted_and_a_broken_file_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv(p.DIR_ENV, str(tmp_path))
    key = p.store(BRIEF, DONE, STEPS)["key"]
    p.note_used(key)
    assert p.lookup(BRIEF)["uses"] == 1
    broken = tmp_path / f"{p.fingerprint('bracket 100 x 40 mm')}.json"
    broken.write_text("{not json", encoding="utf-8")
    assert p.lookup("bracket 100 x 40 mm") is None
    assert len(p.list_proven()) == 1                     # the broken file is skipped, not fatal


def test_the_entry_is_json_a_person_can_read(tmp_path, monkeypatch):
    monkeypatch.setenv(p.DIR_ENV, str(tmp_path))
    key = p.store(BRIEF, DONE, STEPS)["key"]
    raw = json.loads((tmp_path / f"{key}.json").read_text(encoding="utf-8"))
    assert raw["shape"] == "nozzle" and raw["rounds"] == 3
