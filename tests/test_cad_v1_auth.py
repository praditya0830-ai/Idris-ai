"""/v1/cad is closed without keys, refuses an unknown key, and forwards a known one (Muse queue item 5)."""
import hashlib

import cad_v1_ext
import http_ext

PART = {"part": {"features": [{"id": "b", "type": "shape", "p": {"kind": "box", "L": 10, "W": 10, "H": 10}}]}}


def _call(monkeypatch, headers, keys=None, worker=""):
    monkeypatch.setenv("IDRIS_API_KEYS", keys or "") if keys is not None else monkeypatch.delenv("IDRIS_API_KEYS", raising=False)
    monkeypatch.setenv("IDRIS_CAD_WORKER_URL", worker) if worker else monkeypatch.delenv("IDRIS_CAD_WORKER_URL", raising=False)
    http_ext.set_request_headers(headers)
    return cad_v1_ext.handle_post("/v1/cad/part", PART)


def test_closed_without_keys(monkeypatch):
    code, body = _call(monkeypatch, {"Authorization": "Bearer x"})
    assert code == 503 and "closed" in body["reason"]


def test_unknown_and_missing_key(monkeypatch):
    keys = "muse:" + hashlib.sha256(b"right").hexdigest()
    assert _call(monkeypatch, {}, keys)[0] == 401
    code, body = _call(monkeypatch, {"Authorization": "Bearer wrong"}, keys)
    assert code == 401 and body["reason"] == "this API key is not known"


def test_known_key_without_worker_is_unavailable_not_invented(monkeypatch):
    keys = "muse:" + hashlib.sha256(b"right").hexdigest()
    code, body = _call(monkeypatch, {"Authorization": "Bearer right"}, keys)
    assert code == 503 and body["status"] == "unavailable" and body["caller"] == "muse"


def test_routes_are_known_to_main():
    assert http_ext.known_post("/v1/cad/part") and http_ext.known_post("/v1/cad/assembly")
