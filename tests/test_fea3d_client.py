"""The solver side of the worker: never a 500 because the worker is not there, and never "not deployed"
for a worker that is only waking up (F1 of 12 Dec 2026).

An idle Cloud Run container took 12.6 s to answer on 12 Dec 2026, benchmark gate included, while this
client waited 8 s: every page load against a sleeping worker said "not deployed" and greyed the Solve
button. The states are now `not_configured`, `waking` and `rejected`, and a waking worker is deployed.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import fea3d


class _Fake(BaseHTTPRequestHandler):
    payload = {"worker": "idris-fea", "version": "0.1.0", "analyses": {"static_linear": {"available": True}}}
    status = 200
    delay = 0.0
    slow_calls = 1
    calls = 0
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Fake.calls += 1
        _Fake.seen.append((self.path, self.headers.get("Authorization")))
        # A cold container answers its first request slowly and the next ones at once: that is the retry.
        wait = _Fake.delay if _Fake.calls <= _Fake.slow_calls else 0.0
        if wait:
            time.sleep(wait)
        try:
            data = json.dumps(_Fake.payload).encode()
            self.send_response(_Fake.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_POST = do_GET                  # a solve is a POST to the same fake


@pytest.fixture()
def fake_worker():
    _Fake.seen = []
    _Fake.status = 200
    _Fake.delay = 0.0
    _Fake.slow_calls = 1
    _Fake.calls = 0
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def _no_env(monkeypatch):
    monkeypatch.delenv("FEA_WORKER_URL", raising=False)
    monkeypatch.delenv("FEA_WORKER_TOKEN", raising=False)


def test_no_env_reports_not_configured(monkeypatch):
    _no_env(monkeypatch)
    out = fea3d.capabilities()
    assert out == {"deployed": False, "state": "not_configured", "reason": fea3d.NOT_CONFIGURED}


def test_route_answers_200_not_500_when_undeployed(monkeypatch):
    _no_env(monkeypatch)
    code, body = fea3d.handle_get("/fea3d/capabilities")
    assert code == 200
    assert body["deployed"] is False and body["state"] == "not_configured"
    assert "not configured" in body["reason"]


def test_unknown_path_is_not_claimed():
    assert fea3d.handle_get("/fea3d/something-else") is None


def test_forwards_capabilities_and_sends_the_token(monkeypatch, fake_worker):
    monkeypatch.setenv("FEA_WORKER_URL", fake_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "secret-token")
    out = fea3d.capabilities()
    assert out["deployed"] is True and out["state"] == "ok"
    assert out["worker"] == "idris-fea"
    assert out["analyses"]["static_linear"]["available"] is True
    assert _Fake.seen[-1][0] == "/capabilities"
    assert _Fake.seen[-1][1] == "Bearer secret-token"


def test_a_worker_that_takes_12_s_is_deployed_not_missing(monkeypatch, fake_worker):
    """The measured cold start of 12 Dec 2026 (12.6 s) must fit the capability timeout, with one retry."""
    monkeypatch.setenv("FEA_WORKER_URL", fake_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "secret-token")
    _Fake.delay = 0.6                       # the first call is slow, the retry is not
    monkeypatch.setattr(fea3d, "CAP_TIMEOUT_S", 0.3)
    out = fea3d.capabilities()
    assert out["deployed"] is True and out["state"] == "ok", out
    assert _Fake.calls == 2, "a first call that timed out must be asked again"


def test_the_capability_timeout_is_longer_than_the_measured_cold_start():
    assert fea3d.CAP_TIMEOUT_S >= 30.0, "the measured cold start was 12.6 s; 8 s reported a live worker as missing"
    assert fea3d.CAP_ATTEMPTS == 2


def test_a_worker_that_does_not_answer_is_waking_not_not_deployed(monkeypatch, fake_worker):
    monkeypatch.setenv("FEA_WORKER_URL", fake_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "secret-token")
    _Fake.delay = 0.5
    _Fake.slow_calls = 9                     # it never answers in time, on any attempt
    monkeypatch.setattr(fea3d, "CAP_TIMEOUT_S", 0.15)
    out = fea3d.capabilities()
    assert out["deployed"] is True, out
    assert out["state"] == "waking", out
    assert "cold start" in out["reason"] and "retry" in out["reason"], out
    assert "not deployed" not in out["reason"]


def test_rejected_token_is_a_reason_not_an_error(monkeypatch, fake_worker):
    monkeypatch.setenv("FEA_WORKER_URL", fake_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "wrong")
    _Fake.status = 401
    _Fake.payload = {"error": "unauthorized"}
    out = fea3d.capabilities()
    assert out["deployed"] is False and out["state"] == "rejected"
    assert "401" in out["reason"]


def test_a_solve_that_runs_past_its_limit_says_timeout_without_a_failure(monkeypatch, fake_worker):
    # intentional change (29 Dec 2026, Arya's retest: Static Stress gave no answer for 300 s): a run that times out
    # is a slow solve, reported as "timeout" so the part check answers with its labelled screening engine, instead of
    # "waking", which asked the engineer to resend the same slow request
    monkeypatch.setenv("FEA_WORKER_URL", fake_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "secret-token")
    _Fake.delay = 0.5
    monkeypatch.setattr(fea3d, "RUN_TIMEOUT_S", 0.15)
    code, body = fea3d.static_analysis({"geometry": {}})
    assert code == 200 and body["ok"] is False and body["state"] == "timeout", body
    assert "did not finish within 0.15 s" in body["reason"], body


def test_wake_asks_the_public_health_route_without_waiting(monkeypatch, fake_worker):
    monkeypatch.setenv("FEA_WORKER_URL", fake_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "secret-token")
    code, body = fea3d.handle_get("/fea3d/wake")
    assert code == 200 and body["deployed"] is True and body["state"] == "ok", body
    assert _Fake.seen[-1][0] == "/health"


def test_wake_on_a_waking_worker_is_waking(monkeypatch, fake_worker):
    monkeypatch.setenv("FEA_WORKER_URL", fake_worker)
    monkeypatch.setenv("FEA_WORKER_TOKEN", "secret-token")
    _Fake.delay = 0.5
    monkeypatch.setattr(fea3d, "WAKE_TIMEOUT_S", 0.1)
    out = fea3d.wake()
    assert out["deployed"] is True and out["state"] == "waking", out


def test_wake_without_env_is_not_configured(monkeypatch):
    _no_env(monkeypatch)
    out = fea3d.wake()
    assert out == {"deployed": False, "state": "not_configured", "reason": fea3d.NOT_CONFIGURED}
