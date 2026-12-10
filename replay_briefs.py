"""Recorded Claude answers for the Studio's real-stack test (Part 4 of 10 Dec 2026).

`IDRIS_REPLAY_BRIEFS=<dir>` turns this on. A brief whose exact text is in one of the JSON files in that directory is
read and written from the recording: `read_answer` for the contract, `recipes` for the rounds. Nothing is invented,
no provider key is needed, and no money is spent.

The files are the ones the seven-brief gate already keeps (`tests/fixtures/gate_recipes/k1.json`, ...), so the Studio
test types the same brief, against the same recorded Claude answer, that the solver's own gate replays.

Without the variable, or for a brief with no recording, nothing changes: the pipeline calls Claude as it always does.
"""
from __future__ import annotations

import json
import os
import pathlib

ENV = "IDRIS_REPLAY_BRIEFS"


def directory() -> pathlib.Path | None:
    raw = (os.environ.get(ENV) or "").strip()
    if not raw:
        return None
    p = pathlib.Path(raw)
    return p if p.is_dir() else None


def enabled() -> bool:
    return directory() is not None


def _docs() -> list[dict]:
    """Every recording in the directory, in a stable order. Unreadable files are skipped, never guessed at."""
    d = directory()
    if not d:
        return []
    out = []
    for path in sorted(d.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(doc, dict) and isinstance(doc.get("brief"), str) and doc.get("read_answer"):
            out.append(doc)
    return out


def find(brief: str) -> dict | None:
    """The recording whose brief is this exact text, or None. Whitespace at the ends is ignored, nothing else."""
    want = str(brief or "").strip()
    if not want:
        return None
    for doc in _docs():
        if str(doc.get("brief") or "").strip() == want:
            return doc
    return None


def asks(brief: str):
    """-> (ask_read, ask_recipe) for that brief, or None. Same shape the gate's own replay test uses."""
    doc = find(brief)
    if not doc:
        return None

    def ask_read(system, user):
        return doc["read_answer"]

    box = {"i": 0}
    saved = [r for r in (doc.get("recipes") or []) if isinstance(r, dict)]

    def _repeat(recipe: dict, n: int) -> dict:
        """A recording with fewer recipes than the job asks for repeats its last one.

        Rule 11 refuses an identical recipe twice (`design_pipeline._hash(recipe["steps"])`), so the copy carries a
        marker on its first step: the step's own `p` is untouched, so the builder ignores it and the same solid is
        built and measured again. Without this a one-recipe recording could never fill a 3-variant job, and the
        Studio test would see `not_finished` for a reason that has nothing to do with the Studio.
        """
        import copy
        out = copy.deepcopy(recipe)
        steps = out.get("steps")
        if isinstance(steps, list) and steps and isinstance(steps[0], dict):
            steps[0]["from_replay"] = n
        return out

    def ask_recipe(payload):
        if not saved:
            raise RuntimeError("the recording has no recipe: it was made before the recipe writer ran")
        i = min(box["i"], len(saved) - 1)
        box["i"] += 1
        if box["i"] > len(saved):
            return _repeat(saved[i], box["i"])
        return saved[i]

    return ask_read, ask_recipe
