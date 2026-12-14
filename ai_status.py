"""What the AI did last, for `/health` (Bagian 4, 4 Dec 2026): provider, whether a key is present, the last error.

Why this module exists: on 4 Dec a job finished in 10 seconds with 0 previews, and the only way to find out why was
to read Render's logs. Arya asked to be able to check from the browser. `/health` now carries

    "ai": {"provider": "claude", "key_present": true, "last_error": {"status": 400, "at": 1764...}}

It never carries a key, a key's length, a prompt or a user: `key_present` is a boolean and `last_error` is the
provider's status code plus when it happened. `note()` is called by the code that saw the failure, so the row is
what really happened, not a guess from a later stage.
"""
from __future__ import annotations

import threading
import time

_LOCK = threading.RLock()          # health() reads last_error() while holding it: the lock is re-entered
_LAST = {"provider": None, "status": None, "error": None, "at": None}


def note(provider: str | None = None, status=None, error: str = "") -> dict:
    """Remember one AI failure. `error` is a short message: never a key, a prompt or a user's words."""
    with _LOCK:
        _LAST.update(provider=(str(provider)[:40] if provider else None), status=status,
                     error=str(error or "")[:300], at=time.time())
    return last_error()


def last_error() -> dict | None:
    """{provider, status, error, at} of the last AI failure, or None when there was none this process."""
    with _LOCK:
        if not _LAST["at"]:
            return None
        return {"provider": _LAST["provider"], "status": _LAST["status"], "error": _LAST["error"],
                "at": round(float(_LAST["at"]), 3)}


def clear() -> None:
    """Forget the last failure (a test, or an operator after fixing the key)."""
    with _LOCK:
        _LAST.update(provider=None, status=None, error=None, at=None)


def health() -> dict:
    """The `/health` block: ONE active provider, its status, whether a key is present, and the last error.

    P5 (14 Dec 2026, Tim solver): an engineer or an operator must be able to read the brain's state without a log, so
    the block carries `provider` (one name) and `status`:

        ok            the provider answered, or has not been asked since this process started
        auth_failed   it refused the key (HTTP 401/403): nothing else is called until that is fixed
        unreachable   no answer at all (DNS, refused, reset)
        no_key        no provider has a key on this server

    `provider` is one name, never a model's key; `key_present` says only true/false; `last_error` is the provider's
    status with the time it happened. A key, a prompt and a user are never part of this answer.
    """
    import llm

    state = llm.ai_state()          # the latch of the last refused key or unreachable provider, plus the order
    err = last_error()
    status = state.get("status") or "ok"
    if status == "ok" and err:
        # a failure the latch never saw (a 400, an empty answer) is still not "ok" for auth and reach
        if isinstance(err.get("status"), int) and err["status"] in (401, 403):
            status = "auth_failed"
        elif "could not reach" in str(err.get("error") or "").lower():
            status = "unreachable"
    return {"provider": state.get("provider"), "status": status, "providers": state.get("providers") or [],
            "key_present": bool(state.get("key_present")), "last_error": err,
            "note": ("one active provider; status is ok | auth_failed | unreachable | no_key. No key, prompt or "
                     "user is ever shown here: `key_present` is a boolean and `last_error` is the provider's "
                     "status with the time it happened")}
