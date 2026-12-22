"""IDRIS Trace + IDRIS Witness (#20, 22 Dec 2026): version history, branches, diff/merge, and review links.

Storage sits beside accounts.py (same database, same inert-without-env rule):
  design_versions  every save of a design is a new version (who, when, the verdict it carried, its parent)
  design_branches  a branch is a new design that remembers the design + version it came from
  review_links     a link token that opens ONE version of ONE design, read-only, optionally with comments
  review_comments  comments left through a link that allows them

Security rules (uji F3: a review link must never open another project's data):
  * a token is 32 random bytes (secrets.token_urlsafe); only its SHA-256 is stored, so a database read does not
    leak working links;
  * a token resolves to exactly the (design_id, version) it was made for; nothing else is reachable through it:
    no listing, no other version, no owner id or e-mail in the answer;
  * only the owner makes or revokes a link; a revoked or expired link answers 404, the same as a wrong token;
  * comments only on links made with permission "comment"; text is capped and stored as plain text.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import accounts

MAX_COMMENT = 2000
MAX_COMMENTS_PER_LINK = 500
PERMISSIONS = ("view", "comment")
_READY = set()


def _init():
    accounts.init_db()
    url = accounts.database_url()
    if url in _READY:
        return
    with accounts._connection() as conn:
        accounts._run(conn, "CREATE TABLE IF NOT EXISTS design_versions (id TEXT PRIMARY KEY, design_id TEXT NOT NULL, "
                            "user_id TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL, verdict TEXT, "
                            "note TEXT, created_at TEXT NOT NULL)")
        accounts._run(conn, "CREATE INDEX IF NOT EXISTS idx_versions_design ON design_versions(design_id)")
        accounts._run(conn, "CREATE TABLE IF NOT EXISTS design_branches (design_id TEXT PRIMARY KEY, "
                            "parent_design_id TEXT NOT NULL, parent_version INTEGER NOT NULL, user_id TEXT NOT NULL, "
                            "created_at TEXT NOT NULL)")
        accounts._run(conn, "CREATE TABLE IF NOT EXISTS review_links (token_hash TEXT PRIMARY KEY, design_id TEXT NOT "
                            "NULL, version INTEGER NOT NULL, user_id TEXT NOT NULL, permission TEXT NOT NULL, "
                            "created_at TEXT NOT NULL, expires_at TEXT, revoked INTEGER NOT NULL DEFAULT 0)")
        accounts._run(conn, "CREATE TABLE IF NOT EXISTS review_comments (id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, "
                            "author TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL)")
    _READY.add(url)


def _hash(token: str) -> str:
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def _verdict_of(payload):
    if isinstance(payload, dict):
        for k in ("verdict", "status"):
            if isinstance(payload.get(k), str):
                return payload[k][:40]
        j = payload.get("judge") or payload.get("hakim")
        if isinstance(j, dict) and isinstance(j.get("verdict"), str):
            return j["verdict"][:40]
    return None


def add_version(user_id: str, design_id: str, payload, note: str | None = None) -> dict:
    _init()
    with accounts._connection() as conn:
        row = accounts._fetchone(conn, "SELECT MAX(version) AS v FROM design_versions WHERE design_id = ?", (design_id,))
        v = int((row or {}).get("v") or 0) + 1
        vid = "ver_" + uuid.uuid4().hex[:16]
        accounts._run(conn, "INSERT INTO design_versions (id, design_id, user_id, version, payload, verdict, note, "
                            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                      (vid, design_id, user_id, v, json.dumps(payload, ensure_ascii=False), _verdict_of(payload),
                       (note or "")[:500] or None, accounts._now()))
    return {"design_id": design_id, "version": v, "verdict": _verdict_of(payload)}


def _owned(conn, user_id, design_id):
    return accounts._fetchone(conn, "SELECT id FROM designs WHERE id = ? AND user_id = ?", (design_id, user_id))


def list_versions(user_id: str, design_id: str):
    _init()
    with accounts._connection() as conn:
        if not _owned(conn, user_id, design_id):
            return None
        rows = accounts._fetchall(conn, "SELECT version, verdict, note, created_at, user_id FROM design_versions "
                                        "WHERE design_id = ? ORDER BY version", (design_id,))
        br = accounts._fetchone(conn, "SELECT parent_design_id, parent_version FROM design_branches WHERE design_id = ?",
                                (design_id,))
    return {"design_id": design_id, "versions": rows, "branched_from": br}


def get_version(user_id: str | None, design_id: str, version: int | None = None):
    """The payload of one version. user_id None is only for a review link that was already resolved."""
    _init()
    with accounts._connection() as conn:
        if user_id is not None and not _owned(conn, user_id, design_id):
            return None
        if version is None:
            row = accounts._fetchone(conn, "SELECT * FROM design_versions WHERE design_id = ? ORDER BY version DESC "
                                           "LIMIT 1", (design_id,))
        else:
            row = accounts._fetchone(conn, "SELECT * FROM design_versions WHERE design_id = ? AND version = ?",
                                     (design_id, int(version)))
    if not row:
        return None
    return {"version": int(row["version"]), "payload": json.loads(row["payload"]), "verdict": row.get("verdict"),
            "created_at": row.get("created_at")}


def flatten(obj, prefix="") -> dict:
    """Dict keys become dotted paths; lists and scalars are leaves (a list is compared whole)."""
    if isinstance(obj, dict) and obj:
        out = {}
        for k, v in obj.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    return {prefix or "$": obj}


def unflatten(flat: dict):
    if list(flat) == ["$"]:
        return flat["$"]
    root = {}
    for path, v in flat.items():
        cur = root
        keys = path.split(".")
        for k in keys[:-1]:
            cur = cur.setdefault(k, {})
        cur[keys[-1]] = v
    return root


def diff(a, b) -> dict:
    fa, fb = flatten(a), flatten(b)
    added = {k: fb[k] for k in fb.keys() - fa.keys()}
    removed = {k: fa[k] for k in fa.keys() - fb.keys()}
    changed = {k: {"from": fa[k], "to": fb[k]} for k in fa.keys() & fb.keys() if fa[k] != fb[k]}
    return {"added": dict(sorted(added.items())), "removed": dict(sorted(removed.items())),
            "changed": dict(sorted(changed.items())), "same": not (added or removed or changed)}


def merge3(base, ours, theirs) -> dict:
    """Three-way merge on dotted paths. A path changed only on one side takes that side; changed on both sides
    to different values is a conflict and keeps ours."""
    fb, fo, ft = flatten(base), flatten(ours), flatten(theirs)
    merged, conflicts, taken = dict(fo), [], []
    for k in sorted(fb.keys() | fo.keys() | ft.keys()):
        b, o, t = fb.get(k, KeyError), fo.get(k, KeyError), ft.get(k, KeyError)
        if t == b or t == o:
            continue
        if o == b:
            if t is KeyError:
                merged.pop(k, None)
            else:
                merged[k] = t
            taken.append(k)
        else:
            conflicts.append({"path": k, "base": None if b is KeyError else b, "ours": None if o is KeyError else o,
                              "theirs": None if t is KeyError else t})
    return {"merged": unflatten(merged) if merged else {}, "conflicts": conflicts, "taken_from_source": taken}


def branch(user_id: str, design_id: str, version: int | None, name: str | None) -> dict:
    src = get_version(user_id, design_id, version)
    if src is None:
        raise LookupError("design or version not found")
    new = accounts.save_design(user_id, {"name": (name or "branch")[:200], "payload": src["payload"]})
    with accounts._connection() as conn:
        accounts._run(conn, "INSERT INTO design_branches (design_id, parent_design_id, parent_version, user_id, "
                            "created_at) VALUES (?, ?, ?, ?, ?)",
                      (new["id"], design_id, src["version"], user_id, accounts._now()))
    return {"design": {k: new[k] for k in ("id", "name", "created_at")}, "branched_from":
            {"design_id": design_id, "version": src["version"]}}


def merge(user_id: str, target_id: str, source_id: str, apply: bool = False) -> dict:
    """Bring the changes of branch `source_id` into `target_id`. The base is the version the branch started from."""
    _init()
    with accounts._connection() as conn:
        br = accounts._fetchone(conn, "SELECT * FROM design_branches WHERE design_id = ? AND user_id = ?",
                                (source_id, user_id))
    if not br or br["parent_design_id"] != target_id:
        raise LookupError("the source is not a branch of the target")
    base = get_version(user_id, target_id, int(br["parent_version"]))
    ours, theirs = get_version(user_id, target_id), get_version(user_id, source_id)
    if not (base and ours and theirs):
        raise LookupError("design or version not found")
    m = merge3(base["payload"], ours["payload"], theirs["payload"])
    out = {"conflicts": m["conflicts"], "taken_from_source": m["taken_from_source"], "merged": m["merged"],
           "applied": False}
    if apply and not m["conflicts"]:
        with accounts._connection() as conn:
            row = accounts._fetchone(conn, "SELECT name FROM designs WHERE id = ?", (target_id,))
        accounts.save_design(user_id, {"id": target_id, "name": row["name"], "payload": m["merged"]})
        out["applied"] = True
        out["version"] = get_version(user_id, target_id)["version"]
    return out


def make_link(user_id: str, design_id: str, version: int | None, permission: str, expires_days: float | None):
    if permission not in PERMISSIONS:
        raise ValueError("permission must be 'view' or 'comment'")
    ver = get_version(user_id, design_id, version)
    if ver is None:
        raise LookupError("design or version not found")
    token = secrets.token_urlsafe(32)
    exp = None
    if expires_days is not None:
        days = float(expires_days)
        if not 0 < days <= 365:
            raise ValueError("expires_days must be between 0 and 365")
        exp = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="seconds").replace("+00:00", "Z")
    with accounts._connection() as conn:
        accounts._run(conn, "INSERT INTO review_links (token_hash, design_id, version, user_id, permission, created_at, "
                            "expires_at, revoked) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                      (_hash(token), design_id, ver["version"], user_id, permission, accounts._now(), exp))
    return {"token": token, "design_id": design_id, "version": ver["version"], "permission": permission,
            "expires_at": exp}


def revoke_link(user_id: str, token: str) -> bool:
    _init()
    with accounts._connection() as conn:
        row = accounts._fetchone(conn, "SELECT user_id FROM review_links WHERE token_hash = ?", (_hash(token),))
        if not row or row["user_id"] != user_id:
            return False
        accounts._run(conn, "UPDATE review_links SET revoked = 1 WHERE token_hash = ?", (_hash(token),))
    return True


def _link(token: str):
    _init()
    if not token or len(token) > 200:
        return None
    with accounts._connection() as conn:
        row = accounts._fetchone(conn, "SELECT * FROM review_links WHERE token_hash = ?", (_hash(token),))
    if not row or int(row.get("revoked") or 0):
        return None
    exp = row.get("expires_at")
    if exp and datetime.fromisoformat(exp.replace("Z", "+00:00")) <= datetime.now(timezone.utc):
        return None
    return row


def open_link(token: str):
    """What a reviewer sees: one version's payload, its verdict and the comments. No owner id, no other data."""
    row = _link(token)
    if row is None:
        return None
    ver = get_version(None, row["design_id"], int(row["version"]))
    if ver is None:
        return None
    with accounts._connection() as conn:
        name = (accounts._fetchone(conn, "SELECT name FROM designs WHERE id = ?", (row["design_id"],)) or {}).get("name")
        comments = accounts._fetchall(conn, "SELECT author, text, created_at FROM review_comments WHERE token_hash = ? "
                                            "ORDER BY created_at", (_hash(token),))
    return {"name": name, "version": ver["version"], "verdict": ver["verdict"], "payload": ver["payload"],
            "permission": row["permission"], "comments": comments, "read_only": True}


def add_comment(token: str, author: str, text: str) -> dict:
    row = _link(token)
    if row is None:
        raise LookupError("link not found")
    if row["permission"] != "comment":
        raise PermissionError("this link is view-only")
    text = str(text or "").strip()
    if not text:
        raise ValueError("the comment is empty")
    if len(text) > MAX_COMMENT:
        raise ValueError(f"the comment is longer than {MAX_COMMENT} characters")
    author = (str(author or "").strip() or "reviewer")[:80]
    with accounts._connection() as conn:
        n = (accounts._fetchone(conn, "SELECT COUNT(*) AS n FROM review_comments WHERE token_hash = ?",
                                (_hash(token),)) or {}).get("n") or 0
        if int(n) >= MAX_COMMENTS_PER_LINK:
            raise ValueError("this link has reached its comment limit")
        accounts._run(conn, "INSERT INTO review_comments (id, token_hash, author, text, created_at) VALUES "
                            "(?, ?, ?, ?, ?)", ("cmt_" + uuid.uuid4().hex[:16], _hash(token), author, text,
                                                accounts._now()))
    return {"author": author, "text": text}
