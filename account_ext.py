"""HTTP routes for stage-1 accounts (L5 of 15 Dec 2026): Clerk sign-in + saved designs.

GET  /v1/account/config          public: enabled flag and Clerk publishable key (never a secret)
GET  /v1/account                 the signed-in user (from the Clerk bearer token)
GET  /v1/account/designs         the user's saved designs
POST /v1/account/designs         save a design {id?, name, payload}
GET  /v1/account/designs/<id>    one saved design owned by the user

Without the environment variables every account route is inert: config says enabled=false and the other
routes answer 503 before touching a database or Clerk.
"""
from __future__ import annotations

import json


def _headers() -> dict:
    try:
        import http_ext
        return http_ext.request_headers() or {}
    except Exception:
        return {}


def _bearer(headers: dict | None = None) -> str:
    headers = headers if isinstance(headers, dict) else _headers()
    for key, val in headers.items():
        if str(key).lower() == "authorization":
            raw = str(val or "").strip()
            if raw.lower().startswith("bearer "):
                return raw[7:].strip()
            return raw
    return ""


def _auth(headers: dict | None = None):
    import accounts
    if not accounts.is_enabled():
        return None, (503, {"success": False, "enabled": False,
                            "error": "accounts are not configured: set DATABASE_URL and the Clerk variables"})
    token = _bearer(headers)
    if not token:
        return None, (401, {"success": False, "error": "sign in is required (send a Clerk bearer token)"})
    claims, err = accounts.verify_token(token)
    if err or not claims:
        return None, (401, {"success": False, "error": err or "invalid token"})
    try:
        user = accounts.ensure_user(claims)
    except Exception as ex:                  # noqa: BLE001
        return None, (500, {"success": False, "error": f"account storage failed: {type(ex).__name__}: {ex}"})
    return user, None


def handle_get(path: str, headers: dict | None = None):
    import accounts
    p = str(path or "").split("?")[0].rstrip("/") or "/"
    if p == "/v1/account/config":
        return 200, accounts.config()
    if p == "/v1/account":
        user, err = _auth(headers)
        if err:
            return err
        return 200, {"success": True, "user": user}
    if p == "/v1/account/designs":
        user, err = _auth(headers)
        if err:
            return err
        try:
            designs = accounts.list_designs(user["id"])
        except Exception as ex:              # noqa: BLE001
            return 500, {"success": False, "error": f"account storage failed: {type(ex).__name__}: {ex}"}
        return 200, {"success": True, "designs": designs, "user_id": user["id"]}
    if p.startswith("/v1/account/designs/"):
        user, err = _auth(headers)
        if err:
            return err
        did = p[len("/v1/account/designs/"):]
        try:
            design = accounts.get_design(user["id"], did)
        except Exception as ex:              # noqa: BLE001
            return 500, {"success": False, "error": f"account storage failed: {type(ex).__name__}: {ex}"}
        if design is None:
            return 404, {"success": False, "error": "design not found"}
        return 200, {"success": True, "design": design}
    return None


# 29 Dec 2026: delete a saved design and delete the account. POST with the id / an explicit confirmation, because
# main.py serves GET and POST only; a stray click or a replayed request without the confirmation deletes nothing.
POST_ROUTES = ("/v1/account/designs", "/v1/account/designs/delete", "/v1/account/delete")


def handle_post(base: str, params: dict, headers: dict | None = None):
    import accounts
    p = str(base or "").split("?")[0].rstrip("/")
    if p not in POST_ROUTES:
        return None
    user, err = _auth(headers)
    if err:
        return err
    body = params if isinstance(params, dict) else {}
    if p == "/v1/account/designs/delete":
        did = str(body.get("id") or "").strip()
        if not did:
            return 400, {"success": False, "error": "send `id` (the saved design to delete)"}
        try:
            gone = accounts.delete_design(user["id"], did)
        except Exception as ex:              # noqa: BLE001
            return 500, {"success": False, "error": f"account storage failed: {type(ex).__name__}: {ex}"}
        if not gone:
            return 404, {"success": False, "error": "no saved design with that id in this account"}
        return 200, {"success": True, "deleted": did}
    if p == "/v1/account/delete":
        if str(body.get("confirm") or "") != "DELETE":
            return 400, {"success": False, "error": "send confirm: \"DELETE\" to delete this account and its saved designs"}
        try:
            out = accounts.delete_user(user["id"])
        except Exception as ex:              # noqa: BLE001
            return 500, {"success": False, "error": f"account storage failed: {type(ex).__name__}: {ex}"}
        return 200, {"success": True, "deleted_account": user["id"], **out,
                     "note": "the IDRIS data is deleted; the sign-in identity is managed at Clerk (delete it from your Clerk account page)"}
    try:
        # keep only the fields save_design reads; the whole request body is not stored by accident
        design = accounts.save_design(user["id"], body)
    except PermissionError as ex:
        return 403, {"success": False, "error": str(ex)}
    except (ValueError, TypeError) as ex:
        return 400, {"success": False, "error": str(ex)}
    except Exception as ex:                  # noqa: BLE001
        return 500, {"success": False, "error": f"account storage failed: {type(ex).__name__}: {ex}"}
    return 200, {"success": True, "design": design}
