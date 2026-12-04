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
    """The `/health` block: which provider would answer, whether a key is present, and the last error.

    `provider` is the first provider IDRIS would try, never a model's key; `key_present` says only true/false. A
    server with no key at all still answers, with `key_present: false`, which is how Arya can tell a missing key
    from a provider that refused the call.
    """
    import llm

    order = llm.provider_order()
    err = last_error()
    return {"provider": order[0] if order else None, "providers": list(order),
            "key_present": bool(order), "last_error": err,
            "note": ("no key, prompt or user is ever shown here: `key_present` is a boolean and `last_error` is "
                     "the provider's status with the time it happened")}
