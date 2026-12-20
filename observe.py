"""Error reporting to Sentry (20 Dec 2026, Arya: "Pasang Sentry di IDRIS").

Sentry is an observer only. With no SENTRY_DSN, or without the sentry_sdk package, nothing happens and the server runs
exactly as before. A failure inside Sentry never reaches a request or a job.

What is sent: the error type and message (scrubbed), the stack trace without local variables, the route (method and
path, never the query), the HTTP status, the environment and the release (the commit Render is running).
What is never sent: the brief, design numbers, solver parameters, file contents, request bodies, headers, cookies,
API keys, e-mail addresses, local variables, log breadcrumbs. `send_default_pii` is off; `before_send` removes the
request, user, extra and breadcrumbs blocks and scrubs every message; performance tracing is off (traces 0).

The server is Python's http.server, so no framework integration exists: every handled error already goes through
`traceback.print_exc()`, and `install()` makes that call also report the exception. A 5xx answer is reported once
with its route by `report_status()`.
"""
from __future__ import annotations

import os
import re
import sys
import threading
import traceback

_ON = False
_SDK = None
_ORIG_PRINT_EXC = traceback.print_exc
_local = threading.local()
_SEEN: set = set()

_QUOTED = re.compile(r"(['\"])(.{24,}?)\1", re.S)            # a long quoted string may be a brief or a file line
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_SECRET = re.compile(r"(?i)\b(sk-[\w-]{8,}|key[-_]?\w{12,}|bearer\s+[\w.-]{12,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{5,})")
_NUMBERS = re.compile(r"(?:\d+(?:[.,]\d+)?\s*(?:mm|kw|kn|n|rpm|nm|mpa|kg|g|°)?[\s,x×/]*){6,}", re.I)


def scrub_text(text, limit: int = 300) -> str:
    """Remove what may be user content from one error message, and cap its length."""
    s = str(text or "")
    s = _SECRET.sub("[secret]", s)
    s = _EMAIL.sub("[email]", s)
    s = _QUOTED.sub(lambda m: f"{m.group(1)}[text]{m.group(1)}", s)
    s = _NUMBERS.sub("[numbers] ", s)
    return s[:limit] + ("…" if len(s) > limit else "")


def before_send(event, hint=None):
    """Keep only the error, its stack, route, status, environment and release."""
    try:
        for k in ("request", "user", "extra", "breadcrumbs", "server_name"):
            event.pop(k, None)
        if isinstance(event.get("logentry"), dict):
            event["logentry"] = {"message": scrub_text(event["logentry"].get("message"))}
        if "message" in event:
            event["message"] = scrub_text(event["message"])
        for exc in ((event.get("exception") or {}).get("values") or []):
            exc["value"] = scrub_text(exc.get("value"))
            for fr in ((exc.get("stacktrace") or {}).get("frames") or []):
                for k in ("vars", "context_line", "pre_context", "post_context"):
                    fr.pop(k, None)
        tags = event.get("tags") or {}
        event["tags"] = {k: v for k, v in (tags.items() if isinstance(tags, dict) else tags)
                         if k in ("route", "status", "kind", "job")}
        return event
    except Exception:
        return None                   # an event that cannot be scrubbed is not sent


def init() -> bool:
    """Start Sentry when SENTRY_DSN is set and sentry_sdk is installed; otherwise do nothing."""
    global _ON, _SDK
    dsn = (os.environ.get("SENTRY_DSN") or "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
        sentry_sdk.init(
            dsn=dsn,
            environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
            release=(os.environ.get("RENDER_GIT_COMMIT") or "")[:12] or None,
            send_default_pii=False,
            include_local_variables=False,
            max_request_body_size="never",
            max_breadcrumbs=0,
            traces_sample_rate=0.0,
            sample_rate=1.0,
            default_integrations=False,
            before_send=before_send,
        )
        _SDK, _ON = sentry_sdk, True
        install()
        if os.environ.get("SENTRY_STARTUP_EVENT", "1") != "0":
            # one info event per start: proves the DSN, the network and the project without a fake error
            message("IDRIS solver started", level="info", kind="startup")
        return True
    except Exception as e:  # pragma: no cover - a broken SDK never stops the server
        print(f"[observe] Sentry not started: {type(e).__name__}", file=sys.stderr)
        _SDK, _ON = None, False
        return False


def _scope():
    """sentry_sdk 2.x: new_scope(); 1.x: push_scope()."""
    fn = getattr(_SDK, "new_scope", None) or getattr(_SDK, "push_scope")
    return fn()


def set_route(method: str, path: str) -> None:
    """The route of the request this thread is serving (path only, never the query string)."""
    _local.route = f"{method} {str(path or '').split('?', 1)[0][:120]}"


def capture(exc=None, *, status=None, kind="exception", job=None) -> None:
    """Report one exception (default: the one being handled). Never raises."""
    if not _ON or _SDK is None:
        return
    try:
        if exc is None:
            exc = sys.exc_info()[1]
        if exc is None:
            return
        key = (id(exc), type(exc).__name__)
        if key in _SEEN:                 # the same exception printed twice is one event
            return
        _SEEN.add(key)
        if len(_SEEN) > 2000:
            _SEEN.clear()
        with _scope() as scope:
            scope.set_tag("route", getattr(_local, "route", "-"))
            scope.set_tag("kind", kind)
            if status is not None:
                scope.set_tag("status", str(status))
            if job:
                scope.set_tag("job", str(job)[:40])
            _SDK.capture_exception(exc)
    except Exception:
        pass


def message(text: str, *, level="warning", kind="outcome") -> None:
    """Report a failed outcome that is not an exception (e.g. a design job that ended with no design)."""
    if not _ON or _SDK is None:
        return
    try:
        with _scope() as scope:
            scope.set_tag("route", getattr(_local, "route", "-"))
            scope.set_tag("kind", kind)
            scope.fingerprint = ["idris-outcome", scrub_text(text, 120)]
            _SDK.capture_message(scrub_text(text), level=level)
    except Exception:
        pass


def report_status(status: int) -> None:
    """A 5xx answer: report the exception being handled, if any, with its status."""
    if status >= 500:
        capture(status=status)


def _print_exc(*args, **kwargs):
    try:
        capture()
    finally:
        return _ORIG_PRINT_EXC(*args, **kwargs)


def install() -> None:
    """Every handled error in this server calls traceback.print_exc(); make that call report it too."""
    traceback.print_exc = _print_exc
