"""Bagian 1 of 9 Dec 2026: the thirty core briefs are the agreed list, and the runner reads them as one set.

The brief is the fixture: `tests/fixtures/briefs/inti30-NN.txt` holds the exact line Arya's list gives, and
`qa/30-brief-inti-target-23des.md` holds that same line beside the result it must reach. A run that reads a
different text from the one a reviewer reads is not a result, so the three are checked against each other here.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOC = ROOT / "qa" / "30-brief-inti-target-23des.md"
FIX = ROOT / "tests" / "fixtures" / "briefs"

ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$")

# The three briefs whose own numbers cannot be built as written. They are reported, never made `done`.
CONFLICTS = {"3", "17", "24", "29"}


def rows() -> list[tuple[str, str, str, str]]:
    out = []
    for line in DOC.read_text(encoding="utf-8").splitlines():
        m = ROW.match(line.strip())
        if m:
            out.append((m.group(1), m.group(2), m.group(3), m.group(4)))
    return out


def plain(text: str) -> str:
    """A table cell's brief, without the backticks that mark it as the exact text."""
    text = text.strip()
    if len(text) >= 2 and text.startswith("`") and text.endswith("`"):
        text = text[1:-1]
    return text


def test_the_target_file_has_thirty_briefs_and_an_expected_result_each():
    got = rows()
    assert [n for n, _, _, _ in got] == [str(i) for i in range(1, 31)], [n for n, _, _, _ in got]
    for no, origin, brief, expected in got:
        assert origin.strip(), f"{no}: no origin"
        assert plain(brief).strip(), f"{no}: the brief is empty"
        assert expected.strip(), f"{no}: no expected result"


def test_each_brief_is_one_file_with_exactly_that_line():
    for no, _, brief, _ in rows():
        path = FIX / f"inti30-{int(no):02d}.txt"
        assert path.is_file(), f"{path.name} is missing"
        text = path.read_text(encoding="utf-8")
        assert text.count("\n") == 1 and text.endswith("\n"), f"{path.name}: not one line"
        # the file is the brief, character for character: a runner that trims or joins would pass on another text
        assert text[:-1] == plain(brief), f"{path.name}: {text.strip()!r} is not {plain(brief)!r}"
        assert "`" not in text, f"{path.name}: a backtick is not part of the brief"


def test_no_thirty_first_file_and_no_extra_number():
    files = sorted(p.name for p in FIX.glob("inti30-*.txt"))
    assert files == [f"inti30-{i:02d}.txt" for i in range(1, 31)], files


def test_the_four_conflicts_are_reported_and_never_done():
    want = {no: expected for no, _, _, expected in rows() if no in CONFLICTS}
    assert set(want) == CONFLICTS, sorted(want)
    for no, expected in want.items():
        low = expected.lower()
        assert "conflict" in low, f"{no}: a conflict is expected, got {expected!r}"
        assert not re.match(r"^[\s*_`]*done\b", low), \
            f"{no}: a conflict may never be expected to be done, got {expected!r}"
    # every other brief is a build that must reach done
    for no, _, _, expected in rows():
        if no in CONFLICTS:
            continue
        assert expected.lower().startswith("done"), f"{no}: expected done, got {expected!r}"


def test_the_conflict_briefs_are_the_ones_the_order_names():
    by_no = {no: (brief, expected) for no, _, brief, expected in rows()}
    assert "Ø200" in plain(by_no["3"][0]) and "bearing 6209" in by_no["24"][1]
    assert "pocket" in plain(by_no["17"][0]) and "bore Ø47" in by_no["29"][1]
    # the gear brief keeps its numbers, so the kernel has a tooth count and a tip diameter to read
    assert "module 2, 30 teeth" in plain(by_no["21"][0])
    assert "Ø kepala 64" in by_no["21"][1]


def test_the_runner_reads_inti30_with_the_brief_and_its_expected_result(monkeypatch, tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_gate_live", ROOT / "tools" / "run_gate_live.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    got = mod._inti30()
    assert len(got) == 30, len(got)
    assert got[0][0] == "inti30-01" and got[-1][0] == "inti30-30"
    for brief_id, brief, expected in got:
        assert expected.strip(), f"{brief_id}: no expected result"
        assert "`" not in brief, f"{brief_id}: the brief carries a markup mark"
    by_id = {i: (b, w) for i, b, w in got}
    assert "spur gear" in by_id["inti30-21"][0]
    assert "conflict" in by_id["inti30-03"][1].lower()


def test_a_brief_that_does_not_match_the_target_file_is_refused(monkeypatch, tmp_path):
    """The runner may not run a brief the reviewer cannot read in the target file."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_gate_live2", ROOT / "tools" / "run_gate_live.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    fixture = tmp_path / "briefs"
    fixture.mkdir()
    for i in range(1, 31):
        (fixture / f"inti30-{i:02d}.txt").write_text(
            (FIX / f"inti30-{i:02d}.txt").read_text(encoding="utf-8"), encoding="utf-8")
    (fixture / "inti30-07.txt").write_text("something else\n", encoding="utf-8")
    monkeypatch.setattr(mod, "INTI30_FIXTURES", fixture)
    try:
        mod._inti30()
    except SystemExit as e:
        assert "inti30-07" in str(e), str(e)
    else:
        raise AssertionError("the runner accepted a brief that is not in the target file")
