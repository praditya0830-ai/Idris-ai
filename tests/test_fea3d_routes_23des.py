"""API -> worker forwarding for the S1-S7 CalculiX analyses (POST /fea3d/<route>)."""
import fea3d
import fea3d_ext


def test_every_route_is_registered_and_forwarded(monkeypatch):
    seen = []
    monkeypatch.setattr(fea3d, "_call", lambda path, payload=None, timeout=None: (seen.append(path) or (200, {"ok": True, "x": 1})))
    for r in fea3d.WORKER_ROUTES:
        assert "/fea3d/" + r in fea3d_ext.POST_ROUTES
        code, body = fea3d.handle_post("/fea3d/" + r, {})
        assert code == 200 and body["ok"] and body["deployed"]
    assert seen == ["/fea/" + r for r in fea3d.WORKER_ROUTES]


def test_not_checked_comes_back_as_written(monkeypatch):
    monkeypatch.setattr(fea3d, "_call", lambda *a, **k: (200, {"ok": False, "verdict": "not_checked", "reason": "gate"}))
    code, body = fea3d.handle_post("/fea3d/yield", {})
    assert code == 400 and body["verdict"] == "not_checked" and body["reason"] == "gate"


def test_worker_not_configured_is_a_grey_button(monkeypatch):
    monkeypatch.setattr(fea3d, "_call", lambda *a, **k: (200, {"deployed": False, "reason": "no worker"}))
    code, body = fea3d.handle_post("/fea3d/modal", {})
    assert code == 200 and body["deployed"] is False and body["reason"] == "no worker"


def test_unknown_route_is_not_ours():
    assert fea3d.handle_post("/fea3d/nope", {}) is None
