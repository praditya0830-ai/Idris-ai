"""Proven designs: the template is a tool, not the answer (Bagian 3, PR 4).

Rules 5 and 11 together produce designs that passed every given number. A design that passed is worth keeping: the
same part, asked again, should start from a recipe that already held instead of from nothing. But rule 5 also says a
part is built with the feature tree, not with a canned answer, so a proven design is used as **an example in the
prompt**, never as the reply:

    "This is an example of a design that passed every number the engineer gave; write this part's own recipe.
     Do not copy its sizes."

What is stored, and what is not:

  * stored: the feature steps, the labelled numbers, the checks that held, the brief, the shape class, the commit;
  * not stored: a design that was not green. `store()` refuses anything whose report is not `done` — a template that
    failed a check is worse than no template.

Storage is a JSON file per design under `generated/proven_designs/` (gitignored), keyed by a fingerprint of the
brief and shape class that drops the numbers: "nozzle inlet diameter 70" and "nozzle inlet diameter 90" are the same
family, so one proven nozzle can suggest to the next. The numbers themselves are never copied from the example.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

DIR_ENV = "IDRIS_PROVEN_DIR"
MAX_FILE_BYTES = 512 * 1024
MAX_LIST = 50

FINGERPRINT_WORDS = ("nozzle", "nosel", "flange", "bracket", "bracket", "plate", "tube", "shaft", "pulley", "housing",
                     "impeller", "cover", "lid", "adapter", "manifold", "spacer", "bushing", "clamp")


def _dir() -> Path:
    raw = (os.environ.get(DIR_ENV) or "").strip()
    base = Path(raw) if raw else Path(__file__).resolve().parent / "generated" / "proven_designs"
    base.mkdir(parents=True, exist_ok=True)
    return base


def shape_of(brief: str, shape_class: str | None = None) -> str:
    """The family this brief belongs to: a named body first, else the shape class, else the first noun-ish word."""
    low = " " + re.sub(r"[^a-z0-9]+", " ", str(brief or "").lower()) + " "
    for w in FINGERPRINT_WORDS:
        if f" {w} " in low:
            return w
    if shape_class:
        return str(shape_class).lower()
    words = [w for w in re.sub(r"[^a-z0-9]+", " ", str(brief or "").lower()).split()
             if len(w) > 2 and not w.isdigit() and w not in ("the", "with", "and", "for", "from", "mm", "type")]
    return words[0] if words else "part"


def fingerprint(brief: str, shape_class: str | None = None) -> str:
    """Stable across the numbers in the brief, so a proven nozzle matches the next nozzle brief."""
    key = f"{shape_of(brief, shape_class)}|{str(shape_class or '').lower()}"
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def _path(key: str) -> Path:
    return _dir() / f"{key}.json"


def store(brief: str, report: dict, steps: list, params: dict | None = None, shape_class: str | None = None,
          commit: str | None = None) -> dict:
    """Keep a design only when the work loop called it done. -> {stored, reason, key}."""
    report = report if isinstance(report, dict) else {}
    if report.get("status") != "done":
        return {"stored": False, "reason": (f"not stored: the work loop ended '{report.get('status')}', so this design "
                                            "did not pass every given number"), "key": None}
    if not isinstance(steps, list) or not steps:
        return {"stored": False, "reason": "not stored: no feature steps to keep", "key": None}
    key = fingerprint(brief, shape_class)
    entry = {
        "key": key, "shape": shape_of(brief, shape_class), "shape_class": shape_class, "brief": str(brief or "")[:2000],
        "steps": steps, "params": params or {}, "commit": commit, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "checks": [{"name": c.get("name"), "given": c.get("given"), "observed": c.get("observed")}
                   for c in (report.get("checks") or {}).get("checks") or [] if c.get("state") == "pass"],
        "rounds": report.get("rounds"), "uses": 0,
    }
    path = _path(key)
    try:
        path.write_text(json.dumps(entry, ensure_ascii=False, indent=1)[:MAX_FILE_BYTES], encoding="utf-8")
    except OSError as e:
        return {"stored": False, "reason": f"not stored: {type(e).__name__}: {e}", "key": key}
    return {"stored": True, "reason": None, "key": key}


def load(key: str) -> dict | None:
    path = _path(key)
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        return None
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and got.get("steps") else None


def lookup(brief: str, shape_class: str | None = None) -> dict | None:
    """A proven design for this family, or None. Never raises: a missing library is simply no example."""
    try:
        return load(fingerprint(brief, shape_class))
    except OSError:
        return None


def note_used(key: str) -> None:
    """Count that the example was put in a prompt, so the library shows which ones still earn their place."""
    got = load(key)
    if not got:
        return
    got["uses"] = int(got.get("uses") or 0) + 1
    got["last_used"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        _path(key).write_text(json.dumps(got, ensure_ascii=False, indent=1)[:MAX_FILE_BYTES], encoding="utf-8")
    except OSError:
        pass


def prompt_block(entry: dict) -> str:
    """What the code writer is told about a proven design: the shape of a working recipe, not its numbers."""
    if not isinstance(entry, dict) or not entry.get("steps"):
        return ""
    checks = ", ".join(f"{c.get('name')} {c.get('given')}" for c in (entry.get("checks") or [])[:8])
    return ("\n\nA PROVEN EXAMPLE OF THIS FAMILY (a design that passed every number the engineer gave, in "
            f"{entry.get('rounds') or '?'} round(s){' on commit ' + str(entry.get('commit')) if entry.get('commit') else ''}). "
            f"Its brief was: {str(entry.get('brief'))[:400]}\n"
            f"Its checks that held: {checks or 'no numbers were stated'}\n"
            f"Its feature steps: {json.dumps(entry.get('steps'), ensure_ascii=False)[:2500]}\n"
            "This is an example of a working recipe, NOT the answer: write this part's own recipe from the engineer's "
            "numbers. Do not copy the example's sizes, and do not repeat a step that this brief does not need.")


def list_proven(limit: int = MAX_LIST) -> list[dict]:
    """The library, newest first, without the step bodies."""
    out = []
    try:
        for path in sorted(_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:max(1, limit)]:
            got = load(path.stem)
            if not got:
                continue
            out.append({k: got.get(k) for k in ("key", "shape", "brief", "created", "rounds", "uses", "commit")}
                       | {"steps": len(got.get("steps") or [])
                          , "checks": len(got.get("checks") or [])})
    except OSError:
        return []
    return out
