"""The solver's client for the CAD worker: no worker is a normal answer, never a guess."""
import io
import json
import urllib.error

import cad_worker_client as c


class _Resp:
    def __init__(self, payload, ctype="application/json", status=200):
        self._b = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.headers = {"content-type": ctype}
        self.status = status

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_no_url_is_unavailable_and_says_so(monkeypatch):
    monkeypatch.delenv(c.URL_ENV, raising=False)
    assert c.configured() is False
    got = c.build([{"id": 1, "type": "sketch", "p": {"points": [[0, 0], [1, 0], [1, 1]]}}])
    assert got["state"] == "unavailable"
    assert "not set" in got["reason"]
    assert "volume" not in got


def test_build_posts_the_recipe_and_measures(monkeypatch):
    monkeypatch.setenv(c.URL_ENV, "https://cad.example/")
    monkeypatch.setenv(c.TOKEN_ENV, "tok")
    seen = {}

    def fake(req, timeout=None):
        seen["url"] = req.full_url
        seen["token"] = req.get_header("X-idris-token")
        seen["body"] = json.loads(req.data.decode())
        return _Resp({"ok": True, "volume": 125000.0, "sections": {"mid": {"state": "measured"}}})

    monkeypatch.setattr("urllib.request.urlopen", fake)
    got = c.build([{"id": 1, "type": "push", "p": {"depth": 50}}], sections={"mid": {"z": 25}}, render=["iso"])
    assert got["state"] == "ok" and got["volume"] == 125000.0
    assert seen["url"] == "https://cad.example/build"          # the trailing slash is dropped
    assert seen["token"] == "tok"
    assert seen["body"]["measure"]["sections"] == {"mid": {"z": 25}}
    assert seen["body"]["render"] == ["iso"]


def test_a_refusal_carries_the_workers_own_words(monkeypatch):
    monkeypatch.setenv(c.URL_ENV, "https://cad.example")
    monkeypatch.delenv(c.TOKEN_ENV, raising=False)

    def fake(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {},
                                      io.BytesIO(json.dumps({"error": "step 3 (wall): shelling is not in this build"}).encode()))

    monkeypatch.setattr("urllib.request.urlopen", fake)
    got = c.build([{"id": 1, "type": "push"}])
    assert got["state"] == "failed" and got["http"] == 400
    assert "step 3 (wall)" in got["error"]


def test_an_unreachable_worker_is_a_failed_call_with_a_reason(monkeypatch):
    monkeypatch.setenv(c.URL_ENV, "https://cad.example")

    def fake(req, timeout=None):
        raise urllib.error.URLError("Name or service not known")

    monkeypatch.setattr("urllib.request.urlopen", fake)
    got = c.health()
    assert got["state"] == "failed"
    assert "could not be reached" in got["error"]


def test_a_png_comes_back_as_bytes(monkeypatch):
    monkeypatch.setenv(c.URL_ENV, "https://cad.example")
    monkeypatch.setattr("urllib.request.urlopen",
                        lambda req, timeout=None: _Resp(b"\x89PNG\r\n\x1a\nrest", "image/png"))
    got = c.render([{"id": 1, "type": "push"}], "iso")
    assert got["state"] == "ok" and got["bytes"].startswith(b"\x89PNG")
    assert got["content_type"] == "image/png"


def test_status_never_hangs_health(monkeypatch):
    monkeypatch.setenv(c.URL_ENV, "https://cad.example")
    seen = {}

    def fake(req, timeout=None):
        seen["timeout"] = timeout
        return _Resp({"ok": True, "kernel": "ready"})

    monkeypatch.setattr("urllib.request.urlopen", fake)
    c.status()
    assert seen["timeout"] == 2.0            # /health asks for an answer, not for a design round


def test_status_is_one_short_answer(monkeypatch):
    monkeypatch.setenv(c.URL_ENV, "https://cad.example")
    monkeypatch.setattr("urllib.request.urlopen",
                        lambda req, timeout=None: _Resp({"ok": True, "kernel": "ready", "commit": "abc1234", "uptime_s": 12}))
    got = c.status()
    assert got == {"state": "ok", "kernel": "ready", "commit": "abc1234", "url": "https://cad.example", "uptime_s": 12}


def test_the_judges_faces_are_lifted_out_of_the_workers_faces_block(monkeypatch):
    """`/build` answers `faces: {cylinders, ...}`; the judge reads `measured["cylinders"]`.

    Nothing joined the two, so every shape and count check read an empty part: the live k6 run reported "the kernel
    found 0" holes on a part whose `holes` list held all eight. The adapter is the one place to fix it.
    """
    import contract_check

    monkeypatch.setenv(c.URL_ENV, "https://cad.example")
    monkeypatch.setenv(c.TOKEN_ENV, "tok")
    cylinders = [{"diameter": 6.6, "kind": "hole", "center": [47.5, 0, 4], "axis": "z", "length": 8}]
    payload = {"ok": True, "volume": 73836.98, "bounds": [[-55, -55, 0], [55, 55, 8]],
               "holes": [{"d": 6.6, "at": [47.5, 0], "axis": "z", "thru": True, "depth": 10}],
               "faces": {"cylinders": cylinders, "planes": [{"normal": [0, 0, 1], "area": 9500}],
                         "angles": [], "hole_counts": [{"diameter": 6.6, "count": 8}],
                         "bolt_circles": [{"count": 8, "diameter": 6.6, "pcd": 95}], "removed": []}}
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=None: _Resp(payload))
    got = c.build([{"id": 1, "type": "push", "p": {"depth": 8}}])
    assert got["cylinders"] == cylinders
    assert got["bolt_circles"][0]["pcd"] == 95
    assert contract_check.holes(got) and contract_check.holes(got)[0]["diameter"] == 6.6
    # the nested block is kept: the Studio's own panel reads it
    assert got["faces"]["cylinders"] == cylinders
