"""S3-2 of 15 Dec 2026: one decision row format shared by every judge door.

Every contract/sanity row carries, beside the fields it already had:
  measured       the measured number (or the row's own numeric value when no measurement exists)
  limit          the numeric limit that decides the row
  origin         provenance enum (#159), same as `provenance`
  comparison     what is compared with what, as a word row (never a new number)
  repairable_by  derived from origin by code, never written by a model:
                   given -> engineer
                   assumed/computed -> brain
                   standard:/catalog: -> brain, unless the standard/catalog name is stated in the brief
  reason         why the row is in its state (None for a pass)
  suggestion_hint  direction only, no new numbers
`status` stays in `state`. This module only decorates existing rows; it never changes a number.
"""
from __future__ import annotations

HINT_CONFLICT = "ask the engineer which given value is right; do not edit a given number"
HINT_BRAIN = "adjust the feature that sets this measured size; keep the brief numbers unchanged"
HINT_NOT_CHECKED = "add a check that can measure this item on the built shape"
HINT_RECIPE = "write a different recipe for the same contract"


def repairable_by(origin, brief: str = "") -> str:
    p = str(origin or "assumed").strip()
    if p == "given":
        return "engineer"
    if p.startswith("standard:") or p.startswith("catalog:"):
        name = p.split(":", 1)[1].strip().lower()
        b = str(brief or "").lower()
        if name and name in b:
            return "engineer"
        return "brain"
    return "brain"


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _measured(row: dict):
    obs = row.get("observed")
    if isinstance(obs, dict):
        for k in ("value", "measured", "gap", "count", "size", "edge"):
            v = _num(obs.get(k))
            if v is not None:
                return v
    if isinstance(obs, (int, float)) and not isinstance(obs, bool):
        return obs
    return _num(row.get("value"))


def _limit(row: dict):
    for k in ("limit", "value_mm", "value"):
        v = _num(row.get(k))
        if v is not None:
            return v
    return None


def _comparison(row: dict):
    state = str(row.get("state") or "")
    kind = str(row.get("kind") or "")
    if kind == "sanity" and row.get("comparison"):
        return row["comparison"]
    if kind == "conflict" or state == "conflict":
        return "two given values cannot both hold"
    if kind == "count":
        return "measured count >= asked count"
    if kind == "dimension":
        return "measured size within tolerance of asked size"
    if kind == "position":
        return "measured position within tolerance of asked position"
    if kind in ("wall", "cavity"):
        return "measured >= minimum"
    if state == "pass":
        return "measured meets the contract"
    return "measured vs limit"


def _hint(row: dict):
    state = str(row.get("state") or "")
    if state in ("pass", "cited", "named", "reported"):
        return None
    if state == "conflict":
        return HINT_CONFLICT
    if row.get("kind") == "recipe":
        return HINT_RECIPE
    if state == "not_checked":
        return HINT_NOT_CHECKED
    return HINT_BRAIN


def decorate(rows: list, brief: str = "") -> list:
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        origin = str(row.get("origin") or row.get("provenance") or "assumed")
        row["provenance"] = origin
        row["origin"] = origin
        # C1: repairable_by is always derived by code from provenance, never trusted from the row.
        # The one exception is a sanity row, whose repairable_by is computed by the sanity module (C2).
        if row.get("kind") == "sanity" and row.get("repairable_by"):
            row["repairable_by"] = row["repairable_by"]
        else:
            row["repairable_by"] = repairable_by(origin, brief)
        if "measured" not in row or row.get("measured") is None:
            row["measured"] = _measured(row)
        if "limit" not in row or row.get("limit") is None:
            row["limit"] = _limit(row)
        if not row.get("comparison"):
            row["comparison"] = _comparison(row)
        row["reason"] = row.get("reason")
        row["suggestion_hint"] = row.get("suggestion_hint") or _hint(row)
    return rows
