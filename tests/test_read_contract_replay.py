"""The seven-brief table, run only on a real Claude recording.

The order of 6 Dec 2026: "Fixture Claude harus rekaman jawaban Claude sungguhan, bukan JSON tulisan tangan.
Pelajaran kemarin: tes hijau pakai fixture karangan, tapi live salah semua."

This file is the gate that cannot be fooled by a hand-written fixture. A fixture that is not a
`claude-recording` is skipped here with the reason and the command that makes one, so a green run of
`test_read_contract.py` never stands in for a live read. Where a recording exists, the table below must hold.
"""
from __future__ import annotations

import json
import pathlib
from datetime import datetime

import pytest

import read_contract

ROOT = pathlib.Path(__file__).resolve().parent
BRIEFS = ROOT / "fixtures" / "briefs"
READS = ROOT / "fixtures" / "claude_read"
SEVEN = ("k1", "k2", "k4", "k6", "s1", "s2", "enclosure")

REQUIRED = {
    "k1": {"numbers": {3.0, 60.0, 40.0}, "shape": "L", "holes": {9.0}, "material": "steel"},
    "k2": {"numbers": {50.8, 254.0}, "shape": "keyway", "holes": set(), "material": None},
    "k4": {"numbers": {100.0, 60.0, 5.0, 200.0}, "shape": None, "holes": {200.0}, "material": None},
    "k6": {"numbers": {110.0, 8.0, 95.0}, "shape": "flange", "holes": {6.6}, "material": "stainless"},
    # The exact S1 brief states only 120 x 80 x 60 (the housing); it names a gear wheel with no size and no material,
    # so a recording that invented a module-2 gear or an aluminium grade would fail this table.
    "s1": {"numbers": {120.0, 80.0, 60.0}, "shape": None, "holes": set(), "material": None},
    "s2": {"numbers": set(), "shape": None, "holes": set(), "material": None},
    "enclosure": {"numbers": {80.0, 50.0, 30.0, 5.0, 15.0, 20.0, 25.0}, "shape": "R5",
                  "holes": set(), "material": "aluminium"},
}


def recorded(name: str) -> dict | None:
    doc = json.loads((READS / f"bughunt-6des-{name}.json").read_text(encoding="utf-8"))
    return doc if doc.get("source") == "claude-recording" else None


@pytest.mark.parametrize("name", SEVEN)
def test_the_seven_briefs_from_a_real_recording(name):
    doc = recorded(name)
    if not doc:
        pytest.skip(f"{name}: no Claude recording yet; run ANTHROPIC_API_KEY=... "
                    f"python3 tools/record_claude_fixtures.py {name}")
    when = doc.get("recorded_at") or ""
    datetime.fromisoformat(when.replace("Z", "+00:00"))        # a recording says when it was made
    assert doc.get("recorded_model")
    brief = (BRIEFS / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")
    ans = doc["answer"]
    c = read_contract.build(brief, ans.get("items") or [], ans.get("ignored") or [],
                            source="claude-recording", model=doc.get("recorded_model"))
    assert c["state"] == "locked", c.get("errors")
    want = REQUIRED[name]
    got = {round(float(i["value_mm"]), 3) for i in c["items"] if i.get("value_mm") is not None}
    assert want["numbers"] <= got
    if want["shape"]:
        assert any(want["shape"].lower() in str(i.get("quote") or "").lower()
                   for i in c["items"] if i.get("kind") in ("shape", "feature"))
    if want["holes"]:
        # A hole's size is written with the brief's own mark (Ø9, Ø6.6, Ø200) or as the bolt it clears (M8, M6);
        # the recording for k4 keeps the Ø200 as a dimension, which is the same number in a different row.
        assert want["holes"] <= {round(float(i["value_mm"]), 3) for i in c["items"]
                                 if i.get("value_mm") is not None
                                 and (i.get("bolt") or "Ø" in str(i.get("quote") or ""))}
    if want["material"]:
        mat = next(i for i in c["items"] if i["kind"] == "material")
        assert (mat.get("resolved") or {}).get("family") == want["material"]
    if name == "k4":
        assert c["conflicts"], "the Ø200 hole in a 100 x 60 plate is a conflict the recording must keep"
    if name == "s2":
        assert c["language"] == "id"
