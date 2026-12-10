"""Part 4 of 10 Dec 2026: a recording with fewer recipes than the job asks for repeats its last recipe.

A job asks for 3 variants and rule 11 refuses an identical recipe twice, so a one-recipe recording (k1) could never
reach `done`: the Studio test would read `not_finished` for a reason that has nothing to do with the Studio. The
repeat keeps every step's own `p` and only adds a marker on the first step, so the worker builds and measures the same
solid again.

  1. three calls give three recipes with three different step hashes;
  2. their geometry (`p` of every step) is unchanged.
"""
from __future__ import annotations

import pathlib

import design_pipeline
import replay_briefs

ROOT = pathlib.Path(__file__).resolve().parent
FIX = ROOT / "fixtures" / "gate_recipes"
BRIEF = (ROOT / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")


def _params(recipe):
    return [{k: v for k, v in (s.get("p") or {}).items()} for s in recipe["steps"]]


def test_the_repeat_is_a_new_recipe_with_the_same_geometry(monkeypatch):
    monkeypatch.setenv("IDRIS_REPLAY_BRIEFS", str(FIX))
    got = replay_briefs.asks(BRIEF)
    assert got, "the k1 recording is not in the fixture folder"
    _read, ask_recipe = got
    recipes = [ask_recipe({}) for _ in range(3)]
    hashes = {design_pipeline._hash(r["steps"]) for r in recipes}
    assert len(hashes) == 3, "the repeat was refused as the same recipe: " + str(len(hashes))
    first = _params(recipes[0])
    for r in recipes[1:]:
        assert _params(r) == first, "the repeat changed the geometry"
