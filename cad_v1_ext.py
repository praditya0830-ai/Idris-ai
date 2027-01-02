"""/v1/cad: part and assembly operations for agents (Muse queue item 5, 2 Jan 2027).

An agent sends the Studio's own recipe (a part's feature tree, or an assembly of parts with parameters, positions and
turns) and gets back what the Studio shows for the same recipe: the volume from the OpenCascade kernel, the mass from
the Studio's material table, every step's result, the assembly's interference pairs (OpenCascade common volume) and
its bill of materials, and on request the STEP file. The build runs in the CAD worker (`cad_worker/studio_api.mjs`),
which holds a pinned copy of the Studio's build code; this module only checks the caller and forwards.

Routes (POST, JSON):
  /v1/cad/part      {"part": {...}, "export": "step"?}
  /v1/cad/assembly  {"assembly": {"params": [...], "comps": [...]}, "export": "step"?}

Every call needs `Authorization: Bearer <key>`. Keys are per user: `IDRIS_API_KEYS` holds `label:sha256(key)` pairs
(comma separated), so the server never stores a key itself. Without `IDRIS_API_KEYS` the routes answer 503 (closed),
never open. Each key is limited to `IDRIS_API_RATE_PER_MIN` calls a minute (default 60).

Status: `built` when every step of every part built, `fail` when a step or a component did not (with the steps), and
`unavailable` when no CAD worker is configured. A built model is not a pass: nothing here judges strength; use
/v1/solve or /v1/judge for that.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time

import cad_worker_client
import http_ext

POST_ROUTES = ("/v1/cad/part", "/v1/cad/assembly")
KEYS_ENV = "IDRIS_API_KEYS"
RATE_ENV = "IDRIS_API_RATE_PER_MIN"
_calls: dict[str, list[float]] = {}
_lock = threading.Lock()


def _keys() -> list[tuple[str, str]]:
    out = []
    for item in (os.environ.get(KEYS_ENV) or "").split(","):
        item = item.strip()
        if not item or ":" not in item:
            continue
        label, digest = item.split(":", 1)
        digest = digest.strip().lower()
        if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
            out.append((label.strip(), digest))
    return out


def _who(headers: dict) -> tuple[str | None, tuple[int, dict] | None]:
    keys = _keys()
    if not keys:
        return None, (503, {"api": "v1", "status": "unavailable",
                            "reason": f"API keys are not configured on this server ({KEYS_ENV} is empty), so /v1/cad is closed",
                            "data": None})
    auth = str(headers.get("authorization") or "")
    if not auth.lower().startswith("bearer "):
        return None, (401, {"api": "v1", "status": "fail", "reason": "send Authorization: Bearer <your IDRIS API key>", "data": None})
    got = hashlib.sha256(auth[7:].strip().encode()).hexdigest()
    for label, digest in keys:
        if hmac.compare_digest(got, digest):
            return label, None
    return None, (401, {"api": "v1", "status": "fail", "reason": "this API key is not known", "data": None})


def _rate(label: str) -> tuple[int, dict] | None:
    try:
        per_min = max(1, int(os.environ.get(RATE_ENV) or 60))
    except ValueError:
        per_min = 60
    now = time.time()
    with _lock:
        seen = [t for t in _calls.get(label, []) if now - t < 60]
        if len(seen) >= per_min:
            _calls[label] = seen
            return 429, {"api": "v1", "status": "fail", "reason": f"{per_min} calls a minute for this key; try again shortly", "data": None}
        seen.append(now)
        _calls[label] = seen
    return None


def _status(path: str, reply: dict) -> tuple[str, str | None]:
    if reply.get("state") == "unavailable":
        return "unavailable", reply.get("reason")
    if reply.get("state") == "failed" or reply.get("ok") is False and not reply.get("steps") and not reply.get("components"):
        return "fail", reply.get("error") or "the CAD worker refused the recipe"
    if path.endswith("/part"):
        bad = [s for s in reply.get("steps") or [] if not s.get("ok")]
        if bad or reply.get("volume_mm3") in (None, 0):
            return "fail", "; ".join(f"step {s['step']} ({s['type']}): {s.get('error', 'not built')}" for s in bad) or "no solid"
        return "built", None
    bad = [c for c in reply.get("components") or [] if not c.get("ok") or c.get("failed_steps")]
    if bad or reply.get("param_errors"):
        return "fail", "; ".join([f"{c['name']}: {c.get('error') or str(c.get('failed_steps')) + ' step(s) did not build'}" for c in bad] + list(reply.get("param_errors") or []))
    return "built", None


def handle_post(base, params):
    path = str(base or "").split("?")[0].rstrip("/")
    if path not in POST_ROUTES:
        return None
    label, refusal = _who(http_ext.request_headers())
    if refusal:
        return refusal
    limited = _rate(label)
    if limited:
        return limited
    body = params if isinstance(params, dict) else {}
    worker_path = "/studio/part" if path.endswith("/part") else "/studio/assembly"
    if worker_path == "/studio/part" and not isinstance(body.get("part"), dict):
        return 400, {"api": "v1", "status": "fail", "reason": "send `part`: the Studio feature tree {name, material, params, features}", "data": None}
    if worker_path == "/studio/assembly" and not isinstance(body.get("assembly"), dict):
        return 400, {"api": "v1", "status": "fail", "reason": "send `assembly`: {params, comps: [{name, part, t, rx, ry, rz}]}", "data": None}
    fwd = {k: body[k] for k in ("part", "assembly", "export") if k in body}
    reply = cad_worker_client._call(worker_path, fwd)
    status, reason = _status(path, reply)
    code = 503 if status == "unavailable" else 200
    out = {"api": "v1", "status": status, "data": reply, "caller": label}
    if reason:
        out["reason"] = reason
    return code, out
