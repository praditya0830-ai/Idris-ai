"""Bagian 2 of 8 Dec 2026: the thirty core briefs are in the repo, and the runner reads them as one set.

The brief is the fixture: `tests/fixtures/briefs/inti30-NN.txt` holds the exact line a person wrote, and
`qa/30-brief-inti-target-23des.md` holds that same line beside the result it must reach. A run that reads a
different text from the one a reviewer reads is not a result, so the three are checked against each other here.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOC = ROOT / "qa" / "30-brief-inti-target-23des.md"
FIX = ROOT / "tests" / "fixtures" / "briefs"

ROW = re.compile(r"^\|\s*(\d\d)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$")


def rows() -> list[tuple[str, str, str]]:
    out = []
    for line in DOC.read_text(encoding="utf-8").splitlines():
        m = ROW.match(line.strip())
        if m:
            out.append((m.group(1), m.group(2), m.group(3)))
    return out


def test_the_target_file_has_thirty_briefs_and_an_expected_result_each():
    got = rows()
    assert [n for n, _, _ in got] == [f"{i:02d}" for i in range(1, 31)], [n for n, _, _ in got]
    for no, brief, expected in got:
        assert brief.strip(), f"{no}: the brief is empty"
        assert expected.strip(), f"{no}: no expected result"


def test_each_brief_is_one_file_with_exactly_that_line():
    for no, brief, _ in rows():
        path = FIX / f"inti30-{no}.txt"
        assert path.is_file(), f"{path.name} is missing"
        text = path.read_text(encoding="utf-8")
        assert text.count("\n") == 1 and text.endswith("\n"), f"{path.name}: not one line"
        # the file is the brief, character for character: a runner that trims or joins would pass on another text
        assert text[:-1] == brief, f"{path.name}: {text.strip()!r} is not {brief!r}"


def test_no_thirty_first_file_and_no_extra_number():
    files = sorted(p.name for p in FIX.glob("inti30-*.txt"))
    assert files == [f"inti30-{i:02d}.txt" for i in range(1, 31)], files


def test_the_runner_reads_inti30_and_keeps_the_expected_column(monkeypatch, tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_gate_live", ROOT / "tools" / "run_gate_live.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    got = mod._inti30()
    assert len(got) == 30, len(got)
    assert got[0][0] == "inti30-01" and got[-1][0] == "inti30-30"
    for brief_id, brief, expected in got:
        assert expected.strip(), f"{brief_id}: no expected result"
    assert "spur gear" in dict((i, b) for i, b, _ in got)["inti30-24"]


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
