"""User accounts, stage 1 (L5 of 15 Dec 2026): Neon Postgres for storage and Clerk for sign-in.

The module is dead without environment variables: with no `DATABASE_URL` (or `IDRIS_DATABASE_URL` /
`NEON_DATABASE_URL`) and no Clerk setting, `is_enabled()` is False, no database driver is imported and no
network call is made. CI uses SQLite (`sqlite:///...`) and a test-made JWT signed with a test key; production
sets `DATABASE_URL` to Neon and `CLERK_ISSUER` / `CLERK_JWKS_URL` / `CLERK_PUBLISHABLE_KEY` on Render.

Clerk session tokens are verified locally (RS256/ES256) with the JWKS or the PEM in `CLERK_JWT_KEY`; the
`sub` claim is the user id. No secret key is ever returned by `config()`.
"""
from __future__ import annotations

import base64
import json
import os
import sqlite3
import time
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

DB_ENV_VARS = ("IDRIS_DATABASE_URL", "DATABASE_URL", "NEON_DATABASE_URL", "POSTGRES_URL")
PUBLISHABLE_VARS = ("CLERK_PUBLISHABLE_KEY", "NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY")
MAX_DESIGN_BYTES = 2 * 1024 * 1024

_MEMORY_CONN = None
_MEMORY_URL = None
_READY_URLS = set()
_JWKS_CACHE = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def database_url() -> str:
    for name in DB_ENV_VARS:
        val = str(os.environ.get(name) or "").strip()
        if val:
            return val
    return ""


def publishable_key() -> str:
    for name in PUBLISHABLE_VARS:
        val = str(os.environ.get(name) or "").strip()
        if val:
            return val
    return ""


def _is_sqlite(url: str) -> bool:
    return str(url or "").lower().startswith("sqlite:")


def _sqlite_path(url: str) -> str:
    rest = url.split(":", 1)[1]
    if rest.startswith("///"):
        rest = rest[3:]
    elif rest.startswith("//"):
        rest = rest[2:]
    if rest in ("", "/"):
        return ":memory:"
    return rest


def _frontend_api_from_publishable(pk: str | None = None) -> str | None:
    pk = pk if pk is not None else publishable_key()
    if not pk or not (pk.startswith("pk_test_") or pk.startswith("pk_live_")):
        return None
    body = pk[8:].strip()
    if body.endswith("$"):
        body = body[:-1]
    pad = "=" * (-len(body) % 4)
    try:
        raw = base64.b64decode(body + pad).decode("utf-8")
    except Exception:
        return None
    host = raw.split("$", 1)[0].strip().strip("/")
    if not host:
        return None
    return host if host.startswith("http") else f"https://{host}"


def _issuer() -> str:
    raw = str(os.environ.get("CLERK_ISSUER") or os.environ.get("CLERK_FRONTEND_API") or "").strip()
    if raw:
        if not raw.startswith("http"):
            raw = "https://" + raw
        return raw.rstrip("/")
    return (_frontend_api_from_publishable() or "").rstrip("/") or ""


def _jwks_url() -> str:
    raw = str(os.environ.get("CLERK_JWKS_URL") or "").strip()
    if raw:
        return raw
    issuer = _issuer()
    return f"{issuer}/.well-known/jwks.json" if issuer else ""


def _jwt_key() -> str:
    raw = str(os.environ.get("CLERK_JWT_KEY") or os.environ.get("CLERK_PUBLIC_KEY") or "").strip()
    return raw.replace("\\n", "\n") if raw else ""


def auth_configured() -> bool:
    return bool(_jwt_key() or _jwks_url() or _issuer())


def is_enabled() -> bool:
    return bool(database_url() and auth_configured())


def config() -> dict:
    """Public account configuration. Never carries a secret key."""
    url = database_url()
    return {
        "success": True,
        "enabled": is_enabled(),
        "auth": "clerk",
        "database": ("sqlite" if _is_sqlite(url) else "postgres") if url else None,
        "publishable_key": publishable_key() or None,
        "clerk_configured": auth_configured(),
        "database_configured": bool(url),
    }


@contextmanager
def _connection():
    url = database_url()
    if not url:
        raise RuntimeError("database is not configured")
    if _is_sqlite(url):
        global _MEMORY_CONN, _MEMORY_URL
        path = _sqlite_path(url)
        owned = True
        if path == ":memory:":
            if _MEMORY_CONN is None or _MEMORY_URL != url:
                _MEMORY_CONN = sqlite3.connect(":memory:", check_same_thread=False)
                _MEMORY_CONN.row_factory = sqlite3.Row
                _MEMORY_CONN.execute("PRAGMA foreign_keys=ON")
                _MEMORY_URL = url
                _READY_URLS.discard(url)
            conn, owned = _MEMORY_CONN, False
        else:
            conn = sqlite3.connect(path, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            if owned:
                conn.rollback()
            raise
        finally:
            if owned:
                conn.close()
        return
    try:
        import psycopg                      # only imported when a Postgres URL is actually configured
    except ImportError as ex:
        raise RuntimeError("psycopg is needed for the Postgres database (pip install 'psycopg[binary]')") from ex
    conn = psycopg.connect(url, connect_timeout=10)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _sql(sql: str) -> str:
    return sql if _is_sqlite(database_url()) else sql.replace("?", "%s")


def _fetchall(conn, sql: str, params=()) -> list[dict]:
    cur = conn.cursor()
    cur.execute(_sql(sql), params)
    names = [d[0] for d in (cur.description or [])]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _fetchone(conn, sql: str, params=()) -> dict | None:
    rows = _fetchall(conn, sql, params)
    return rows[0] if rows else None


def _run(conn, sql: str, params=()):
    cur = conn.cursor()
    cur.execute(_sql(sql), params)
    return cur


def init_db() -> None:
    url = database_url()
    if not url or url in _READY_URLS:
        return
    with _connection() as conn:
        _run(conn, "CREATE TABLE IF NOT EXISTS users ("
                   "id TEXT PRIMARY KEY, email TEXT, name TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        _run(conn, "CREATE TABLE IF NOT EXISTS designs ("
                   "id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, payload TEXT NOT NULL, "
                   "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
                   "FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE)")
        _run(conn, "CREATE INDEX IF NOT EXISTS idx_designs_user ON designs(user_id)")
    _READY_URLS.add(url)


def _jwks(url: str) -> list[dict]:
    cached = _JWKS_CACHE.get(url)
    if cached and time.time() - cached[0] < 300:
        return cached[1]
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "idris-ai"})
    with urllib.request.urlopen(req, timeout=8) as fh:
        body = json.loads(fh.read().decode("utf-8"))
    keys = body.get("keys") if isinstance(body, dict) else body
    keys = [k for k in (keys or []) if isinstance(k, dict)]
    _JWKS_CACHE[url] = (time.time(), keys)
    return keys


def verify_token(token: str) -> tuple[dict | None, str | None]:
    """Verify a Clerk session JWT locally. -> (claims, None) or (None, reason)."""
    token = str(token or "").strip()
    if not token:
        return None, "missing bearer token"
    if not auth_configured():
        return None, "Clerk is not configured on this server"
    try:
        import jwt
    except ImportError:
        return None, "JWT verification needs PyJWT[crypto]"
    try:
        header = jwt.get_unverified_header(token)
    except Exception as ex:                 # noqa: BLE001
        return None, f"invalid token header: {ex}"
    alg = str(header.get("alg") or "").upper()
    if alg not in ("RS256", "ES256"):
        return None, f"token algorithm '{alg or '?'}' is not accepted"
    key = _jwt_key()
    if not key:
        url = _jwks_url()
        if not url:
            return None, "Clerk JWKS URL is not configured"
        try:
            keys = _jwks(url)
        except Exception as ex:             # noqa: BLE001
            return None, f"Clerk JWKS could not be read: {type(ex).__name__}: {ex}"
        kid = header.get("kid")
        match = next((k for k in keys if kid and k.get("kid") == kid),
                     keys[0] if len(keys) == 1 else next((k for k in keys if not kid), None))
        if not match:
            return None, "no Clerk signing key matches this token"
        try:
            key = jwt.PyJWK(match).key
        except Exception as ex:             # noqa: BLE001
            return None, f"Clerk signing key is unusable: {ex}"
    issuer = _issuer()
    kwargs = {"algorithms": [alg], "options": {"verify_aud": False, "require": ["sub", "exp"]}}
    if issuer:
        kwargs["issuer"] = issuer
    try:
        claims = jwt.decode(token, key, **kwargs)
    except Exception as ex:                 # noqa: BLE001
        return None, f"invalid token: {ex}"
    parties = (os.environ.get("CLERK_AUTHORIZED_PARTIES") or os.environ.get("CLERK_AUTHORIZED_PARTY") or "")
    allowed = {p.strip() for p in parties.split(",") if p.strip()}
    if allowed and str(claims.get("azp") or "") not in allowed:
        return None, "token party is not allowed"
    return claims, None


def ensure_user(claims: dict) -> dict:
    uid = str((claims or {}).get("sub") or "").strip()
    if not uid:
        raise ValueError("the token has no subject")
    email = (claims.get("email") or claims.get("email_address") or claims.get("primary_email") or None)
    name = claims.get("name") or claims.get("full_name") or None
    email = str(email).strip() if email else None
    name = str(name).strip() if name else None
    init_db()
    now = _now()
    with _connection() as conn:
        existing = _fetchone(conn, "SELECT * FROM users WHERE id = ?", (uid,))
        if existing:
            _run(conn, "UPDATE users SET email = ?, name = ?, updated_at = ? WHERE id = ?",
                 (email or existing.get("email"), name or existing.get("name"), now, uid))
            created = existing.get("created_at") or now
        else:
            _run(conn, "INSERT INTO users (id, email, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                 (uid, email, name, now, now))
            created = now
    return {"id": uid, "email": email, "name": name, "created_at": created, "updated_at": now}


def _design_row(row: dict, with_payload: bool = True) -> dict:
    out = {"id": row.get("id"), "name": row.get("name"), "created_at": row.get("created_at"),
           "updated_at": row.get("updated_at"), "user_id": row.get("user_id")}
    if with_payload:
        try:
            out["payload"] = json.loads(row.get("payload") or "null")
        except Exception:
            out["payload"] = row.get("payload")
    return out


def list_designs(user_id: str, limit: int = 50) -> list[dict]:
    init_db()
    limit = max(1, min(int(limit or 50), 200))
    with _connection() as conn:
        rows = _fetchall(conn, "SELECT * FROM designs WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?",
                         (user_id, limit))
    return [_design_row(r) for r in rows]


def get_design(user_id: str, design_id: str) -> dict | None:
    init_db()
    with _connection() as conn:
        row = _fetchone(conn, "SELECT * FROM designs WHERE id = ? AND user_id = ?", (design_id, user_id))
    return _design_row(row) if row else None


def _drop_trace(conn, where: str, params: tuple) -> None:
    """Remove the IDRIS Trace rows of the designs picked by `where` (the tables exist only once Trace was used)."""
    for sql in ("DELETE FROM review_comments WHERE token_hash IN (SELECT token_hash FROM review_links WHERE " + where + ")",
                "DELETE FROM review_links WHERE " + where,
                "DELETE FROM design_branches WHERE " + where,
                "DELETE FROM design_versions WHERE " + where):
        try:
            _run(conn, sql, params)
        except Exception:                    # noqa: BLE001 - a table Trace never created has nothing to delete
            pass


def delete_design(user_id: str, design_id: str) -> bool:
    """29 Dec 2026: delete one saved design of this user, with its history and review links. False when it is not
    theirs or not there (nothing is deleted then)."""
    init_db()
    with _connection() as conn:
        row = _fetchone(conn, "SELECT id FROM designs WHERE id = ? AND user_id = ?", (design_id, user_id))
        if not row:
            return False
        _drop_trace(conn, "design_id = ? AND user_id = ?", (design_id, user_id))
        _run(conn, "DELETE FROM designs WHERE id = ? AND user_id = ?", (design_id, user_id))
    return True


def delete_user(user_id: str) -> dict:
    """29 Dec 2026: delete the account row and everything stored for it here (designs, history, review links).
    The sign-in identity itself lives at Clerk; it is removed there by the user (Clerk's own account page)."""
    init_db()
    with _connection() as conn:
        n = _fetchone(conn, "SELECT COUNT(*) AS n FROM designs WHERE user_id = ?", (user_id,)) or {}
        _drop_trace(conn, "user_id = ?", (user_id,))
        _run(conn, "DELETE FROM designs WHERE user_id = ?", (user_id,))
        _run(conn, "DELETE FROM users WHERE id = ?", (user_id,))
    return {"deleted_designs": int(n.get("n") or 0)}


def save_design(user_id: str, params: dict) -> dict:
    params = params if isinstance(params, dict) else {}
    payload = params.get("payload")
    if payload is None:
        payload = params.get("design")
    if payload is None:
        payload = params.get("data")
    if payload is None:
        payload = params.get("document")
    if payload is None:
        raise ValueError("send `payload` (the design document to save)")
    text = json.dumps(payload, ensure_ascii=False)
    if len(text.encode("utf-8")) > MAX_DESIGN_BYTES:
        raise ValueError(f"design payload is larger than {MAX_DESIGN_BYTES} bytes (2 MB)")
    name = str(params.get("name") or params.get("title") or "").strip()[:200] or "Untitled design"
    did = str(params.get("id") or "").strip() or ("dsg_" + uuid.uuid4().hex[:16])
    init_db()
    now = _now()
    with _connection() as conn:
        existing = _fetchone(conn, "SELECT * FROM designs WHERE id = ?", (did,))
        if existing and str(existing.get("user_id")) != str(user_id):
            raise PermissionError("this design belongs to another user")
        if existing:
            _run(conn, "UPDATE designs SET name = ?, payload = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                 (name, text, now, did, user_id))
            created = existing.get("created_at") or now
        else:
            _run(conn, "INSERT INTO designs (id, user_id, name, payload, created_at, updated_at) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (did, user_id, name, text, now, now))
            created = now
    out = {"id": did, "user_id": user_id, "name": name, "payload": payload,
           "created_at": created, "updated_at": now}
    # IDRIS Trace (#20): every save is a version in the history (who, when, the verdict it carried)
    import trace_store
    out["version"] = trace_store.add_version(user_id, did, payload, params.get("note"))["version"]
    return out
