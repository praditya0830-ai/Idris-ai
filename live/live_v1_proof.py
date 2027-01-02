"""Live proof of /v1/cad and the IDRIS MCP server on the DEPLOYED solver (Muse queue item 5, retest 6o).

Run by .github/workflows/live-v1-proof.yml (Actions -> "Live /v1 + MCP proof" -> Run workflow). The API key comes
from the repository secret IDRIS_API_TEST_KEY and is never printed: nobody has to paste a key into a chat. Only its
sha256 is on Render (IDRIS_API_KEYS=muse:<hash>). Every number printed here comes from the live answer; the expected
values are the ones the Studio page and the CI kernel measured for the same recipes.

    IDRIS_API_URL=https://idris-ai-rwd6.onrender.com IDRIS_API_KEY=... python3 live/live_v1_proof.py
"""
import base64
import copy
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = (os.environ.get("IDRIS_API_URL") or "https://idris-ai-rwd6.onrender.com").rstrip("/")
KEY = (os.environ.get("IDRIS_API_KEY") or "").strip()
FIVE = json.loads((ROOT / "tests/fixtures/five_part_assembly.json").read_text())["assembly"]
SHAFT_140, SHAFT_160 = 107992.247, 117809.725          # mm3, Studio page + CI kernel
rows, fails = [], []


def check(name, cond, got):
    rows.append(("PASS" if cond else "FAIL", name, got))
    print(("  PASS  " if cond else "  FAIL  ") + name + "  ::  " + str(got)[:300], flush=True)
    if not cond:
        fails.append(name)


def post(path, body, key=KEY, timeout=240):
    headers = {"content-type": "application/json"}
    if key:
        headers["authorization"] = "Bearer " + key
    req = urllib.request.Request(BASE + path, json.dumps(body).encode(), headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as ex:
        try:
            return ex.code, json.loads(ex.read().decode() or "{}")
        except Exception:
            return ex.code, {}


def comp(data, name):
    return next((c for c in data.get("components") or [] if c.get("name") == name), {})


def main():
    if not KEY:
        print("IDRIS_API_KEY is empty: set the repository secret IDRIS_API_TEST_KEY (see docs/api-v1-cad-mcp.md)")
        return 1
    for _ in range(12):                                   # a sleeping free instance wakes in up to ~1 min
        try:
            urllib.request.urlopen(BASE + "/health", timeout=20).read(); break
        except Exception:
            time.sleep(10)
    code, _ = post("/v1/cad/assembly", {"assembly": FIVE}, key=None, timeout=60)
    check("without a key: 401 (503 means IDRIS_API_KEYS is not set on Render)", code == 401, code)
    code, _ = post("/v1/cad/assembly", {"assembly": FIVE}, key="idris_wrong_key", timeout=60)
    check("with a wrong key: 401", code == 401, code)
    t0 = time.time()
    code, a140 = post("/v1/cad/assembly", {"assembly": FIVE, "export": "step"})
    d = a140.get("data") or {}
    check("gap 140: HTTP 200 and status built", code == 200 and a140.get("status") == "built", (code, a140.get("status"), a140.get("reason")))
    sv = comp(d, "Shaft").get("volume_mm3")
    check(f"gap 140: Shaft volume {SHAFT_140} mm3 (±0.01 %)", sv is not None and abs(sv - SHAFT_140) <= SHAFT_140 * 1e-4, sv)
    p1, p2 = comp(d, "Pedestal 1").get("t"), comp(d, "Pedestal 2").get("t")
    check("gap 140: Pedestal X = -70 / +70", bool(p1 and p2) and abs(p1[0] + 70) < 1e-6 and abs(p2[0] - 70) < 1e-6, (p1, p2))
    check("gap 140: no interference", not (d.get("interference") or []), d.get("interference"))
    step = d.get("step") or {}
    raw = base64.b64decode(step.get("base64") or "") if isinstance(step, dict) else b""
    check("gap 140: STEP file returned (ISO-10303-21)", b"ISO-10303-21" in raw[:200], f"{len(raw)} bytes")
    check("gap 140: total mass and BOM present", bool(d.get("total_mass_g")) and bool(d.get("bom")), (d.get("total_mass_g"), len(d.get("bom") or [])))
    print(f"  (gap 140 answered in {time.time() - t0:.1f} s)")
    five160 = copy.deepcopy(FIVE)
    five160["params"] = [{"name": "gap", "value": 160}]
    code, a160 = post("/v1/cad/assembly", {"assembly": five160})
    d2 = a160.get("data") or {}
    sv2 = comp(d2, "Shaft").get("volume_mm3")
    check(f"gap 160 (one number changed): Shaft volume {SHAFT_160} mm3 (±0.01 %)", sv2 is not None and abs(sv2 - SHAFT_160) <= SHAFT_160 * 1e-4, sv2)
    q1, q2 = comp(d2, "Pedestal 1").get("t"), comp(d2, "Pedestal 2").get("t")
    check("gap 160: Pedestal X = -80 / +80", bool(q1 and q2) and abs(q1[0] + 80) < 1e-6 and abs(q2[0] - 80) < 1e-6, (q1, q2))
    check("gap 160: no interference", not (d2.get("interference") or []), d2.get("interference"))
    # the same through the MCP server, over stdio, as an MCP client would
    step_path = "/tmp/idris-five-160.step"
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "live-proof", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "idris_build_assembly", "arguments": {"assembly": five160, "step_path": step_path}}},
    ]
    env = dict(os.environ, IDRIS_API_URL=BASE, IDRIS_API_KEY=KEY)
    p = subprocess.run(["node", str(ROOT / "mcp/idris_mcp.mjs")], input="".join(json.dumps(m) + "\n" for m in msgs),
                       capture_output=True, text=True, env=env, timeout=300)
    answers = {}
    for line in p.stdout.splitlines():
        try:
            m = json.loads(line)
            answers[m.get("id")] = m
        except ValueError:
            continue
    tools = [t["name"] for t in ((answers.get(2) or {}).get("result") or {}).get("tools", [])]
    check("MCP: tools listed (idris_build_part, idris_build_assembly, idris_solve, idris_capabilities)", {"idris_build_part", "idris_build_assembly", "idris_solve", "idris_capabilities"} <= set(tools), tools)
    res = (answers.get(3) or {}).get("result") or {}
    sc = res.get("structuredContent") or {}
    md = sc.get("data") or {}
    check("MCP: the call is not an error", res.get("isError") is False, sc.get("reason"))
    sv3 = comp(md, "Shaft").get("volume_mm3")
    check("MCP gap 160: the same Shaft volume as /v1", sv3 is not None and sv2 is not None and abs(sv3 - sv2) < 1e-6, (sv3, sv2))
    check("MCP: STEP written to the path asked", os.path.exists(step_path) and b"ISO-10303-21" in open(step_path, "rb").read(200),
          os.path.getsize(step_path) if os.path.exists(step_path) else "missing")
    print(f"\nLIVE /v1 + MCP PROOF on {BASE}: {len(rows) - len(fails)}/{len(rows)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
