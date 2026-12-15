"""S3-1 of 15 Dec 2026: Python door to the one shared sanity module (cad_worker/sanity.mjs).

The sanity checks live in one JS module (copied with its hash into Studio kernel/). This bridge just
runs that module with Node and reads its JSON rows, so the judge is the same code on every door.
No LLM, no network. If Node is not available or the module fails, the door gets a not_checked row
with the reason, never a made-up pass.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent
MODULE = ROOT / "cad_worker" / "sanity.mjs"


def _fallback(reason: str) -> list:
    return [{
        "id": "sanity:unavailable", "kind": "sanity", "check": "deterministic sanity", "state": "not_checked",
        "measured": None, "limit": None, "unit": "", "comparison": "sanity module ran",
        "origin": "computed", "provenance": "computed", "repairable_by": "brain",
        "reason": reason, "suggestion_hint": "add a check that can measure this item on the built shape",
        "source": "cad_worker/sanity.mjs",
    }]



def _catalog() -> dict:
    """C7: physics/catalog.py is the single bearing catalogue; the sanity module receives it as input."""
    try:
        from physics import catalog
        return {"bearings": {name: {"d": d, "D": D, "B": B, "C": C, "C0": C0, "source": src, "verified": ok}
                             for name, (d, D, B, C, C0, src, ok) in catalog.BEARINGS.items()}}
    except Exception:
        return {"bearings": {}}


def rows(phase: str, recipe=None, measured=None, brief: str = "", contract=None) -> list:
    node = shutil.which("node")
    if not node:
        return _fallback("node is not available to run cad_worker/sanity.mjs")
    if not MODULE.exists():
        return _fallback("cad_worker/sanity.mjs is missing")
    payload = {"phase": "post" if phase == "post" else "pre", "recipe": recipe or {},
               "measured": measured or {}, "brief": brief or "", "contract": contract or {},
               "catalog": _catalog()}
    try:
        proc = subprocess.run([node, str(MODULE)], input=json.dumps(payload, ensure_ascii=False, default=str),
                              capture_output=True, text=True, timeout=30, cwd=str(ROOT))
    except Exception as e:  # noqa: BLE001 - an unavailable judge is not a pass
        return _fallback(f"cad_worker/sanity.mjs could not run: {str(e)[:160]}")
    if proc.returncode != 0:
        return _fallback(f"cad_worker/sanity.mjs exited {proc.returncode}: {(proc.stderr or '')[:160]}")
    try:
        got = json.loads(proc.stdout or "[]")
    except ValueError:
        return _fallback("cad_worker/sanity.mjs returned no JSON rows")
    return got if isinstance(got, list) else []
