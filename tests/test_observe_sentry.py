"""Sentry observer (observe.py, 20 Dec 2026): no-op without DSN, scrubbed events, never breaks a request.

No network and no real sentry_sdk: a fake module records what would be sent."""
import contextlib
import importlib
import sys
import traceback
import types

import pytest


class _Scope:
    def __init__(self, rec):
        self.rec, self.tags, self.fingerprint = rec, {}, None

    def set_tag(self, k, v):
        self.tags[k] = v


@pytest.fixture
def fake_sdk(monkeypatch):
    rec = {"init": None, "exc": [], "msg": [], "scopes": []}
    sdk = types.ModuleType("sentry_sdk")

    def init(**kw):
        rec["init"] = kw

    @contextlib.contextmanager
    def new_scope():
        sc = _Scope(rec); rec["scopes"].append(sc); yield sc

    sdk.init, sdk.new_scope = init, new_scope
    sdk.capture_exception = lambda e: rec["exc"].append(e)
    sdk.capture_message = lambda m, level=None: rec["msg"].append((m, level))
    monkeypatch.setitem(sys.modules, "sentry_sdk", sdk)
    import observe
    importlib.reload(observe)
    yield observe, rec
    traceback.print_exc = observe._ORIG_PRINT_EXC
    importlib.reload(observe)


def test_no_dsn_is_a_no_op(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    import observe
    importlib.reload(observe)
    assert observe.init() is False
    observe.capture(ValueError("x"))            # nothing to send, nothing raised
    observe.message("y")
    assert traceback.print_exc is observe._ORIG_PRINT_EXC


def test_dsn_without_sdk_does_not_break(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://k@o1.ingest.sentry.io/1")
    monkeypatch.setitem(sys.modules, "sentry_sdk", None)       # import fails
    import observe
    importlib.reload(observe)
    assert observe.init() is False


def test_init_options_keep_data_out(monkeypatch, fake_sdk):
    observe, rec = fake_sdk
    monkeypatch.setenv("SENTRY_DSN", "https://k@o1.ingest.sentry.io/1")
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abcdef0123456789")
    assert observe.init() is True
    kw = rec["init"]
    assert kw["send_default_pii"] is False and kw["include_local_variables"] is False
    assert kw["traces_sample_rate"] == 0.0 and kw["max_request_body_size"] == "never" and kw["max_breadcrumbs"] == 0
    assert kw["default_integrations"] is False and kw["environment"] == "production" and kw["release"] == "abcdef012345"
    assert kw["before_send"] is observe.before_send
    assert rec["msg"] == [("IDRIS solver started", "info")]        # one controlled event proves the pipeline


def test_print_exc_reports_once_with_route(monkeypatch, fake_sdk, capsys):
    observe, rec = fake_sdk
    monkeypatch.setenv("SENTRY_DSN", "https://k@o1.ingest.sentry.io/1")
    observe.init()
    observe.set_route("POST", "/chat?token=secret")
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        traceback.print_exc()                      # what every handler already calls
        observe.report_status(500)                 # the same exception answered as 500 is not sent twice
    assert len(rec["exc"]) == 1 and str(rec["exc"][0]) == "boom"
    assert rec["scopes"][-1].tags["route"] == "POST /chat"          # never the query
    assert "Traceback" in capsys.readouterr().err                 # the log still shows it


def test_sentry_failure_never_reaches_the_caller(monkeypatch, fake_sdk):
    observe, rec = fake_sdk
    monkeypatch.setenv("SENTRY_DSN", "https://k@o1.ingest.sentry.io/1")
    observe.init()
    sys.modules["sentry_sdk"].capture_exception = lambda e: (_ for _ in ()).throw(OSError("network down"))
    try:
        raise KeyError("k")
    except KeyError:
        traceback.print_exc()                      # no exception escapes


def test_before_send_scrubs_brief_numbers_secrets_and_drops_request():
    import observe
    importlib.reload(observe)
    ev = {"request": {"data": "gearbox 15 kW"}, "user": {"email": "a@b.co"}, "extra": {"brief": "x"}, "breadcrumbs": {"values": [1]},
          "tags": {"route": "POST /chat", "brief": "secret"},
          "exception": {"values": [{"type": "ValueError",
                                    "value": "bad brief 'make a bracket 120 x 80 x 20 mm with 4 M6 holes please' key sk-abcdef123456 by arya@example.com 15 kW 6000 rpm 8 200 200 150",
                                    "stacktrace": {"frames": [{"function": "f", "vars": {"brief": "x"}, "context_line": "brief = '...'"}]}}]}}
    out = observe.before_send(ev)
    assert not any(k in out for k in ("request", "user", "extra", "breadcrumbs"))
    v = out["exception"]["values"][0]["value"]
    assert "bracket" not in v and "sk-abcdef" not in v and "arya@" not in v and "6000" not in v
    assert "vars" not in out["exception"]["values"][0]["stacktrace"]["frames"][0]
    assert out["tags"] == {"route": "POST /chat"}


def test_handler_wires_route_and_status():
    src = open("main.py", encoding="utf-8").read()
    assert "observe.set_route(self.command, self.path)" in src and "observe.report_status(status)" in src and "observe.init()" in src
