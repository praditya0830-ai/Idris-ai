"""HTTP routes for IDRIS Trace + IDRIS Witness (#20). Inert without the account environment, like account_ext.

Owner routes (Clerk bearer token):
  GET  /v1/account/designs/<id>/versions          history of a design (and the branch it came from)
  GET  /v1/account/designs/<id>/diff?a=1&b=2      what changed between two versions (b omitted: latest)
  POST /v1/account/designs/branch                 {design_id, version?, name?} -> a new design that remembers its parent
  POST /v1/account/designs/merge                  {target_id, source_id, apply?} -> merged preview + conflicts
  POST /v1/account/reviews                        {design_id, version?, permission: view|comment, expires_days?}
  POST /v1/account/reviews/revoke                 {token}
Public (the link token is the only key):
  GET  /v1/review/<token>                         one version, read-only, with comments
  POST /v1/review/comment                         {token, author, text} (links made with permission "comment")
"""
from __future__ import annotations

from urllib.parse import parse_qs

import account_ext

POST_ROUTES = ("/v1/account/designs/branch", "/v1/account/designs/merge", "/v1/account/reviews",
               "/v1/account/reviews/revoke", "/v1/review/comment")
_NOT_FOUND = (404, {"success": False, "error": "not found"})


def _storage_error(ex):
    return 500, {"success": False, "error": f"storage failed: {type(ex).__name__}"}


def handle_get(path: str, headers: dict | None = None):
    import accounts
    import trace_store as T
    raw = str(path or "")
    p, _, q = raw.partition("?")
    p = p.rstrip("/")
    if p.startswith("/v1/review/"):
        if not accounts.is_enabled():
            return 503, {"success": False, "enabled": False, "error": "accounts are not configured"}
        try:
            got = T.open_link(p[len("/v1/review/"):])
        except Exception as ex:              # noqa: BLE001
            return _storage_error(ex)
        return (200, {"success": True, "review": got}) if got else _NOT_FOUND
    if p.startswith("/v1/account/designs/") and (p.endswith("/versions") or p.endswith("/diff")):
        user, err = account_ext._auth(headers)
        if err:
            return err
        did = p[len("/v1/account/designs/"):].rsplit("/", 1)[0]
        try:
            if p.endswith("/versions"):
                got = T.list_versions(user["id"], did)
                return (200, {"success": True, **got}) if got else _NOT_FOUND
            args = parse_qs(q)
            a = int(args.get("a", ["1"])[0])
            b = int(args["b"][0]) if "b" in args else None
            va, vb = T.get_version(user["id"], did, a), T.get_version(user["id"], did, b)
            if not (va and vb):
                return _NOT_FOUND
            return 200, {"success": True, "a": va["version"], "b": vb["version"],
                         "verdict": {"a": va["verdict"], "b": vb["verdict"]}, "diff": T.diff(va["payload"], vb["payload"])}
        except ValueError:
            return 400, {"success": False, "error": "a and b must be version numbers"}
        except Exception as ex:              # noqa: BLE001
            return _storage_error(ex)
    return None


def handle_post(base: str, params: dict, headers: dict | None = None):
    import accounts
    import trace_store as T
    p = str(base or "").split("?")[0].rstrip("/")
    if p not in POST_ROUTES:
        return None
    body = params if isinstance(params, dict) else {}
    if p == "/v1/review/comment":
        if not accounts.is_enabled():
            return 503, {"success": False, "enabled": False, "error": "accounts are not configured"}
        try:
            c = T.add_comment(str(body.get("token") or ""), body.get("author"), body.get("text"))
        except LookupError:
            return _NOT_FOUND
        except PermissionError as ex:
            return 403, {"success": False, "error": str(ex)}
        except ValueError as ex:
            return 400, {"success": False, "error": str(ex)}
        except Exception as ex:              # noqa: BLE001
            return _storage_error(ex)
        return 200, {"success": True, "comment": c}
    user, err = account_ext._auth(headers)
    if err:
        return err
    try:
        if p == "/v1/account/designs/branch":
            v = body.get("version")
            return 200, {"success": True, **T.branch(user["id"], str(body.get("design_id") or ""),
                                                     None if v is None else int(v), body.get("name"))}
        if p == "/v1/account/designs/merge":
            r = T.merge(user["id"], str(body.get("target_id") or ""), str(body.get("source_id") or ""),
                        bool(body.get("apply")))
            return (409 if r["conflicts"] and body.get("apply") else 200), {"success": not r["conflicts"], **r}
        if p == "/v1/account/reviews":
            v = body.get("version")
            link = T.make_link(user["id"], str(body.get("design_id") or ""), None if v is None else int(v),
                               str(body.get("permission") or "view"), body.get("expires_days"))
            return 200, {"success": True, "link": link, "path": f"/v1/review/{link['token']}"}
        if p == "/v1/account/reviews/revoke":
            ok = T.revoke_link(user["id"], str(body.get("token") or ""))
            return (200, {"success": True}) if ok else _NOT_FOUND
    except LookupError:
        return _NOT_FOUND
    except (ValueError, TypeError) as ex:
        return 400, {"success": False, "error": str(ex)}
    except Exception as ex:                  # noqa: BLE001
        return _storage_error(ex)
    return None
