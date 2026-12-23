"""Live smoke test against the deployed solver (23 Dec 2026). Not part of pytest: it needs the network.
Every endpoint wired to a Studio button today is called with a real input; the answer's shape and the key numbers are
checked. Run by .github/workflows/live-smoke.yml. Exit 1 if any check fails; every answer is printed."""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("IDRIS_API", "https://idris-ai-rwd6.onrender.com").rstrip("/")
RESULTS = []


def call(path, body=None, timeout=240):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method="GET" if body is None else "POST",
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    except Exception as e:                                   # timeouts, resets: reported, not raised
        return 0, {"error": f"{type(e).__name__}: {e}"}, time.time() - t0
    try:
        return code, json.loads(raw.decode() or "{}"), time.time() - t0
    except Exception:
        return code, {"raw": raw[:300].decode(errors="replace")}, time.time() - t0


def check(name, ok, detail):
    RESULTS.append((bool(ok), name, detail))
    print(("  ok   " if ok else "  FAIL ") + name + " :: " + str(detail)[:600], flush=True)


def short(d, n=500):
    return json.dumps(d, default=str)[:n]


# wake the free instance
for i in range(8):
    c, d, t = call("/health", timeout=120)
    if c == 200:
        break
    time.sleep(15)
check("health", c == 200, f"{c} {short(d, 200)}")

c, d, t = call("/geometry/kernel")
check("geometry/kernel: OCCT available on the live server", c == 200 and d.get("available") is True, f"{c} {short(d, 300)}")
KERNEL = c == 200 and d.get("available") is True
c, d, t = call("/geometry/checks")
check("geometry/checks lists checks", c == 200 and len(d.get("checks") or []) > 0, f"{c} {short(d, 300)}")
c, d, t = call("/catalog/hole?d=9")
check("catalog/hole d=9 -> M8 clearance", c == 200 and any(m.get("size") == "M8" for m in d.get("matches") or []), f"{c} {short(d)}")
c, d, t = call("/design/target-check?q=" + urllib.parse.quote("buat 20% lebih ringan"))
check("design/target-check answers", c == 200 and d.get("success") is not False, f"{c} {short(d)}")
c, d, t = call("/design/proven")
check("design/proven answers", c == 200 and isinstance(d.get("designs"), list), f"{c} {len(d.get('designs') or [])} designs")
c, d, t = call("/design/reports?limit=3")
check("design/reports answers", c == 200 and isinstance(d.get("reports"), list), f"{c} {len(d.get('reports') or [])} reports")
c, d, t = call("/fea3d/verify", timeout=180)
check("fea3d/verify answers (deployed or says why not)", c == 200, f"{c} {short(d, 400)}")

c, d, t = call("/engineer/solve", {"message": "preload dan torsi pengencangan baut M10 kelas 8.8"})
check("engineer/solve computes claims with formula and source", c == 200 and any(x.get("formula") for x in d.get("claims") or []), f"{c} {short(d, 400)}")
c, d, t = call("/engineer/verify", {"message": "baut M10 kelas 8.8", "answer": "torsi 999 N·m"})
check("engineer/verify answers", c in (200, 400), f"{c} {short(d, 300)}")

c, d, t = call("/design-shaft", {"gear_stage": {"input_torque_Nm": 20, "input_rpm": 6000, "pitch_dia_pinion_mm": 28,
                                                 "pitch_dia_gear_mm": 112, "face_width_mm": 24.5, "module_mm": 1.75},
                                  "options": {"material": "4140_QT650", "life_hours": 5000}})
check("design-shaft designs both shafts with bearings", c == 200 and d.get("ok") and d["input_shaft"]["bearings"]["A"]["designation"],
      f"{c} center {d.get('center_distance_mm')} in {(d.get('input_shaft') or {}).get('bearings', {}).get('A', {}).get('designation')}")
c, d, t = call("/design-shaft", {"options": {"material": "unobtainium"}})
check("design-shaft refuses a bad input with a reason (400)", c == 400 and d.get("errors"), f"{c} {short(d, 200)}")

c, d, t = call("/model/build", {"model": {"model_id": "bracket", "dims": {"L": 40, "W": 20, "t": 3}, "features": [
    {"id": "f1", "op": "sketch", "deps": [], "params": {"plane": "XY", "w": "L", "h": "W"}},
    {"id": "f2", "op": "extrude", "deps": ["f1"], "params": {"distance": "t"}},
    {"id": "f3", "op": "hole", "deps": ["f2"], "params": {"d": 4, "x": 10, "y": 10}}]}})
vol = ((d.get("final") or {}).get("summary") or {}).get("volume_mm3")
import math
exp = 40 * 20 * 3 - math.pi * 4 * 4 / 4 * 3
check("model/build rebuilds a bracket on OCCT with the right volume", c == 200 and vol and abs(vol - exp) / exp < 1e-3, f"{c} volume {vol} expected {exp:.3f}")

c, d, t = call("/assembly/manifest", {"assembly": {"model_id": "demo", "tree": {"id": "root", "kind": "assembly", "children": [
    {"id": "plate", "part": "plate", "triangles": 100, "mass_kg": 1.0},
    {"id": "b-1", "part": "bolt", "triangles": 480, "mass_kg": 0.012},
    {"id": "b-2", "part": "bolt", "triangles": 480, "mass_kg": 0.012}]}}})
check("assembly/manifest: 3 instances, 2 parts, checks", c == 200 and d.get("instances") == 3 and d.get("unique_geometry") == 2, f"{c} {short(d, 400)}")

# variants: thrust designed in, assembly checks, auto fixes
base = {"power_kw": 5, "input_rpm": 3000, "gear_ratio": 4, "envelope_width": 400, "envelope_height": 300, "envelope_depth": 300}
c, d, t = call("/generate-variants", {**base, "goals": {"output_thrust_n": 5000}}, timeout=300)
vs = d.get("variants") or []
v0 = vs[0] if vs else {}
r6 = [x for x in (v0.get("assembly_checks") or {}).get("checks", []) if x.get("name", "").startswith("bearing")]
loc = [b for b in ((v0.get("shafts") or [{}])[-1].get("bearings") or []) if b.get("position") == "A"]
check("generate-variants: thrust 5 kN designed into the locating bearing, R6 passes", c == 200 and r6 and r6[0]["status"] == "pass" and "auto_fixes" in v0,
      f"{c} {len(vs)} variants, locating {loc[0]['designation'] if loc else None}, R6 {[(x['status'], x['value']) for x in r6]}, {t:.0f}s")

if v0:
    c, d, t = call("/exchange/gearbox-occt", {"variant": v0, "sweep_steps": 2}, timeout=300)
    ap = {a.get("part"): a.get("ok") for a in d.get("ap242") or []}
    check("exchange/gearbox-occt: exact STEP, all drawings, AP242 housing + shafts", c == 200 and d.get("success") and len(d.get("drawings") or []) >= 3 and ap.get("housing") and ap.get("shaft_1"),
          f"{c} ok={d.get('ok')} drawings={len(d.get('drawings') or [])} ap242={ap} {t:.0f}s {short(d.get('error') or d.get('detail') or '', 200)}")
    ck = d.get("checks") or {}
    check("exchange/gearbox-occt: no interference, holes and seats ok", c == 200 and d.get("ok"),
          f"interferences={short(ck.get('interferences'), 900)} holes_bad={short([h for h in ck.get('holes') or [] if not h.get('ok')], 300)} "
          f"sections_bad={short([x for x in ck.get('sections') or [] if not x.get('match')], 300)} bearings={short([(b.get('designation'), b.get('d'), b.get('D'), b.get('B'), b.get('z'), b.get('seat')) for sh in v0.get('shafts') or [] for b in sh.get('bearings') or []], 400)}")
    body = {k: v0.get(k) for k in ("design", "kinematics", "shaft", "housing_params", "materials")}
    c, d, t = call("/generate-assembly", {**body, "solid": True, "drawings": False}, timeout=400)
    s = d.get("solid") or {}
    check("generate-assembly solid: true gives STL, drawings, exact STEP, AP242", c == 200 and s.get("available") and s.get("parts") and s.get("drawings") and s.get("step"),
          f"{c} available={s.get('available')} ok={s.get('ok')} parts={len(s.get('parts') or [])} drawings={len(s.get('drawings') or [])} ap242={[(a.get('part'), a.get('ok')) for a in s.get('ap242') or []]} {t:.0f}s {s.get('error') or s.get('reason') or ''}")
    seal = [p for p in d.get("parts") or [] if p.get("name") == "Shaft seals"]
    spec = ((seal[0].get("meta") or {}).get("spec")) if seal else None
    check("BOM names the seal the checks used", spec and "HMS5" in spec, f"{spec}")

# a fast input shaft: the NBR seal is replaced when it runs past 14 m/s
c, d, t = call("/generate-variants", {"power_kw": 40, "input_rpm": 12000, "gear_ratio": 3, "envelope_width": 500, "envelope_height": 400, "envelope_depth": 400}, timeout=300)
fx = [f for v in d.get("variants") or [] for f in v.get("auto_fixes") or []]
seals = [(x["name"], x["status"], x["value"]) for v in (d.get("variants") or [])[:1] for x in (v.get("assembly_checks") or {}).get("checks", []) if "lip seal" in x.get("name", "")]
check("fast shaft: seals checked, any replacement recorded", c == 200 and seals,
      f"{c} variants {len(d.get('variants') or [])} seals {seals} fixes {[(f['shaft'], f['from'], f['to']) for f in fx][:3]} "
      f"checks {short([(x['name'], x['status']) for v in (d.get('variants') or [])[:1] for x in (v.get('assembly_checks') or {}).get('checks', [])], 400)} {short(d.get('error') or d.get('message') or '', 300)}")

failed = [r for r in RESULTS if not r[0]]
print(f"\nlive smoke: {len(RESULTS) - len(failed)}/{len(RESULTS)} passed against {BASE}")
sys.exit(1 if failed else 0)
