"""Muse queue item 5 (2 Jan 2027): /v1/cad and the MCP server, with real calls on the real kernel.

The solver (`main.py`) runs as its own process on a local port, the CAD worker is the real one
(`IDRIS_CAD_WORKER_URL`, started by .github/workflows/e2e-real-kernel.yml), and the MCP server is started as a
subprocess and spoken to over stdio, exactly as an MCP client does. Nothing is mocked. The expected numbers are the
ones the Studio page measured for the same recipes (Idris-studio tests/muse-2jan-item4b.spec.mjs, item4.spec.mjs).

    IDRIS_CAD_WORKER_URL=http://127.0.0.1:8099 IDRIS_CAD_WORKER_TOKEN=dev pytest -q tests/test_v1_cad_mcp_live.py -s
"""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKER = os.environ.get("IDRIS_CAD_WORKER_URL", "").strip()
pytestmark = pytest.mark.skipif(not WORKER or not shutil.which("node"),
                                reason="needs the real CAD worker (IDRIS_CAD_WORKER_URL) and node for the MCP server")
KEY = "idris_test_" + hashlib.sha256(b"muse-2jan").hexdigest()[:24]
FIVE = json.loads((ROOT / "tests/fixtures/five_part_assembly.json").read_text())["assembly"]
FRAME = {"name": "Table frame", "material": "aluminium", "features": [
    {"id": "s", "type": "sketch", "p": {"prof": "ents", "plane": "XY", "at": "value", "off": 750, "u": 0, "v": 0, "rels": [], "dims": [],
     "ents": [{"id": f"e{i}", "t": "line", "a": a, "b": b, "c": 0} for i, (a, b) in enumerate(zip(
         [[-580, -280], [580, -280], [580, 280], [-580, 280]], [[580, -280], [580, 280], [-580, 280], [-580, -280]]))]}},
    {"id": "m", "type": "member", "p": {"profile": "SHS 40x40x3", "trim": "mitre", "op": "add"}}]}


def _free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


@pytest.fixture(scope="module")
def api():
    port = _free_port()
    env = dict(os.environ, PORT=str(port), IDRIS_API_KEYS="muse:" + hashlib.sha256(KEY.encode()).hexdigest(), IDRIS_API_RATE_PER_MIN="500")
    proc = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(base + "/health", timeout=2); break
        except Exception:
            time.sleep(0.5)
    else:
        proc.kill(); pytest.fail("the solver did not start: " + proc.stderr.read().decode()[-500:])
    yield base
    proc.kill()


def post(base, path, body, key=KEY):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"content-type": "application/json", **({"authorization": "Bearer " + key} if key else {})}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def comp(reply, name):
    return next(c for c in reply["data"]["components"] if c["name"] == name)


def test_keys_are_required_and_checked(api):
    code, body = post(api, "/v1/cad/part", {"part": FRAME}, key=None)
    assert code == 401 and "Bearer" in body["reason"]
    code, body = post(api, "/v1/cad/part", {"part": FRAME}, key="idris_wrong")
    assert code == 401 and body["reason"] == "this API key is not known"


def test_part_build_and_parameter_change_through_v1(api):
    code, body = post(api, "/v1/cad/part", {"part": FRAME})
    assert code == 200 and body["status"] == "built", body
    assert abs(body["data"]["volume_mm3"] - 1527360) < 1e-3 and body["data"]["material"] == "Structural steel S235"
    shaft = {"name": "Shaft", "material": "steel", "params": [{"name": "L", "value": 220}],
             "features": [{"id": "c", "type": "shape", "p": {"kind": "cyl", "D": 25, "H": "L", "x": 0, "y": 0, "z": 0, "op": "add"}}]}
    _, a = post(api, "/v1/cad/part", {"part": shaft})
    shaft["params"][0]["value"] = 240
    _, b = post(api, "/v1/cad/part", {"part": shaft})
    import math
    assert abs(a["data"]["volume_mm3"] - math.pi * 12.5 ** 2 * 220) < 1e-6
    assert abs(b["data"]["volume_mm3"] - a["data"]["volume_mm3"] - math.pi * 12.5 ** 2 * 20) < 1e-6
    bad = {"name": "bad", "features": [{"id": "r", "type": "revolve", "p": {"axis": "Z", "angle": 360, "op": "add"}}]}
    _, c = post(api, "/v1/cad/part", {"part": bad})
    assert c["status"] == "fail" and "needs a Sketch before it" in c["reason"]


def test_assembly_params_interference_step_through_v1(api):
    code, a140 = post(api, "/v1/cad/assembly", {"assembly": FIVE, "export": "step"})
    assert code == 200 and a140["status"] == "built", a140.get("reason")
    assert abs(comp(a140, "Shaft")["volume_mm3"] - 107992.24746714915) < 1e-6
    assert a140["data"]["interference"] == []
    step = a140["data"]["step"]
    assert step["bytes"] > 100000 and b"ISO-10303-21" in __import__("base64").b64decode(step["base64"])[:200]
    five = json.loads(json.dumps(FIVE)); five["params"][0]["value"] = 160
    _, a160 = post(api, "/v1/cad/assembly", {"assembly": five})
    assert [comp(a160, "Pedestal 1")["t"][0], comp(a160, "Pedestal 2")["t"][0]] == [-80, 80]
    assert abs(comp(a160, "Shaft")["volume_mm3"] - 117809.72450961726) < 1e-6
    assert a160["data"]["total_mass_g"] > a140["data"]["total_mass_g"]
    clash = json.loads(json.dumps(FIVE)); clash["comps"][5]["t"] = [0, 0, 100]   # the cover pushed 10 mm into the pedestals
    _, c = post(api, "/v1/cad/assembly", {"assembly": clash})
    pairs = {(x["a"], x["b"]) for x in c["data"]["interference"]}
    assert ("Pedestal 1", "Cover") in pairs and ("Pedestal 2", "Cover") in pairs


def _mcp(api_base):
    env = dict(os.environ, IDRIS_API_URL=api_base, IDRIS_API_KEY=KEY)
    p = subprocess.Popen(["node", str(ROOT / "mcp/idris_mcp.mjs")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
    n = {"i": 0}

    def call(method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
        if not notify:
            n["i"] += 1; msg["id"] = n["i"]
        p.stdin.write(json.dumps(msg) + "\n"); p.stdin.flush()
        if notify:
            return None
        return json.loads(p.stdout.readline())
    return p, call


def test_mcp_server_same_numbers_as_v1_and_the_studio(api):
    p, call = _mcp(api)
    try:
        init = call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}})
        assert init["result"]["serverInfo"]["name"] == "idris" and "tools" in init["result"]["capabilities"]
        call("notifications/initialized", notify=True)
        names = [t["name"] for t in call("tools/list")["result"]["tools"]]
        assert {"idris_build_part", "idris_build_assembly", "idris_solve", "idris_capabilities"} <= set(names)
        part = call("tools/call", {"name": "idris_build_part", "arguments": {"part": FRAME}})["result"]
        assert not part["isError"] and abs(part["structuredContent"]["data"]["volume_mm3"] - 1527360) < 1e-3
        with tempfile.TemporaryDirectory() as d:
            sp = str(Path(d) / "five.step")
            five = json.loads(json.dumps(FIVE)); five["params"][0]["value"] = 160
            asm = call("tools/call", {"name": "idris_build_assembly", "arguments": {"assembly": five, "step_path": sp}})["result"]
            sc = asm["structuredContent"]
            assert not asm["isError"] and sc["data"]["interference"] == []
            assert abs(next(c for c in sc["data"]["components"] if c["name"] == "Shaft")["volume_mm3"] - 117809.72450961726) < 1e-6
            assert Path(sp).stat().st_size == sc["step_file"]["bytes"] > 100000
        bad = call("tools/call", {"name": "idris_build_part", "arguments": {"part": {"features": [{"id": "r", "type": "revolve", "p": {"axis": "Z", "angle": 360}}]}}})["result"]
        assert bad["isError"] and "needs a Sketch" in bad["structuredContent"]["reason"]
    finally:
        p.kill()
    env = dict(os.environ, IDRIS_API_URL=api, IDRIS_API_KEY="idris_wrong")
    q = subprocess.run(["node", str(ROOT / "mcp/idris_mcp.mjs")], input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "idris_build_part", "arguments": {"part": FRAME}}}) + "\n",
                       capture_output=True, text=True, env=env, timeout=60)
    r = json.loads(q.stdout.splitlines()[0])["result"]
    assert r["isError"] and r["structuredContent"]["http"] == 401
