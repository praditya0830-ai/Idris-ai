"""IDRIS Impact (#15): a simple drop test, implicit dynamics in CalculiX.

A part moving at the impact speed v0 = sqrt(2 g h) meets a rigid floor. CalculiX
integrates the motion with `*DYNAMIC` (implicit, alpha = 0, so no numerical
damping eats energy), and the answer carries the energy balance: kinetic plus
strain energy against the kinetic energy at impact, from CalculiX's own element
totals (`*EL PRINT ... ELSE, ELKE`).

Range this analysis claims (anything outside it is `not_checked`):

* impact speed up to 10 m/s (a drop of about 5 m);
* elastic material (fracture, cracking, plasticity and strain rate are not modelled);
* one hit: the first contact, not the bounces after it.

Nothing is published before the gate (mass on a spring against
delta = v0 * sqrt(m / k), energy error below 5 %) has passed, and a run whose own
energy balance misses 5 % is `not_checked`.

Units: mm, N, MPa, tonne, s.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

import numpy as np

from .. import capabilities, frd
from .. import mesh as meshing
from ..limits import check_elements
from . import static_linear as sl

ANALYSIS = "drop_test"
G = 9810.0                  # mm/s^2
MAX_SPEED = 10000.0         # mm/s
ENERGY_LIMIT = 5.0          # percent

_gate_cache = None
_gate_lock = threading.Lock()


class SolverStopped(ValueError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def impact_speed(height_mm):
    if not (height_mm > 0):
        raise ValueError("drop height must be positive")
    return math.sqrt(2.0 * G * height_mm)


def spring_peak(m, k, v0):
    """Peak compression of a mass m meeting a spring k at v0, gravity left out after contact."""
    return v0 * math.sqrt(m / k)


def _fmt(x):
    return "%.9g" % float(x)


def write_deck(path, m, sets, materials, boundary, velocity, dt, duration, contact=None):
    """sets: element index arrays per material; velocity: {node: [vx, vy, vz]}."""
    element_type = "C3D10" if m.order == 2 else "C3D4"
    lines = ["*HEADING", "IDRIS drop test", "*NODE, NSET=NALL"]
    for i, (x, y, z) in enumerate(m.nodes, start=1):
        lines.append("%d, %s, %s, %s" % (i, _fmt(x), _fmt(y), _fmt(z)))
    for k, elements in enumerate(sets, start=1):
        lines.append("*ELEMENT, TYPE=%s, ELSET=E%d" % (element_type, k))
        for e in elements:
            lines.append("%d, %s" % (int(e) + 1, ", ".join(str(int(n) + 1) for n in m.tets[e])))
    lines.append("*ELSET, ELSET=EALL")
    for k in range(len(sets)):
        lines.append("E%d" % (k + 1))
    for b, item in enumerate(boundary, start=1):
        lines.append("*NSET, NSET=B%d" % b)
        nodes = [int(n) + 1 for n in item["nodes"]]
        for i in range(0, len(nodes), 8):
            lines.append(", ".join(str(n) for n in nodes[i:i + 8]))
    if contact:
        for name, tris in (("CS", contact["slave"]), ("CM", contact["master"])):
            lines.append("*SURFACE, NAME=%s, TYPE=ELEMENT" % name)
            for element, face in m.element_faces(tris):
                lines.append("%d, S%d" % (element + 1, face))
    for k, mat in enumerate(materials, start=1):
        lines += ["*MATERIAL, NAME=M%d" % k, "*ELASTIC", "%s, %s" % (_fmt(mat["E_mpa"]), _fmt(mat["nu"])),
                  "*DENSITY", _fmt(mat["density_t_mm3"]),
                  "*SOLID SECTION, ELSET=E%d, MATERIAL=M%d" % (k, k)]
    if contact:
        lines += ["*SURFACE INTERACTION, NAME=SI1", "*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR",
                  _fmt(contact["slope"]), "*CONTACT PAIR, INTERACTION=SI1, TYPE=SURFACE TO SURFACE",
                  "CS, CM"]
    lines.append("*INITIAL CONDITIONS, TYPE=VELOCITY")
    for node, v in sorted(velocity.items()):
        for dof, value in enumerate(v, start=1):
            if abs(value) > 0:
                lines.append("%d, %d, %s" % (int(node) + 1, dof, _fmt(value)))
    lines += ["*STEP, INC=%d" % int(math.ceil(duration / dt) + 10), "*DYNAMIC, ALPHA=0.0, DIRECT",
              "%s, %s" % (_fmt(dt), _fmt(duration)), "*BOUNDARY"]
    for b, item in enumerate(boundary, start=1):
        for dof in item["dofs"]:
            lines.append("B%d, %d, %d, 0.0" % (b, dof, dof))
    lines += ["*NODE FILE", "U", "*EL FILE", "S",
              "*EL PRINT, ELSET=EALL, TOTALS=ONLY", "ELSE, ELKE", "*END STEP"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")


_NUM = re.compile(r"[-+]?\d*\.\d+(?:[eEdD][-+]?\d+)?")


def energies(dat_text):
    """{time: {"internal": J, "kinetic": J}} from the .dat totals CalculiX prints.

    The headers read like 'internal energy (element, int.pt.) for set EALL and time
    0.1E-03' followed by a totals line; both energies are in N mm.
    """
    out = {}
    lines = dat_text.splitlines()
    for i, line in enumerate(lines):
        low = line.lower()
        if "energy" not in low or "time" not in low:
            continue
        kind = "internal" if "internal" in low else ("kinetic" if "kinetic" in low else None)
        if kind is None:
            continue
        nums = _NUM.findall(line)
        if not nums:
            continue
        t = float(nums[-1].replace("D", "E").replace("d", "e"))
        for nxt in lines[i + 1:i + 4]:
            vals = _NUM.findall(nxt)
            if vals:
                out.setdefault(t, {})[kind] = float(vals[-1].replace("D", "E").replace("d", "e"))
                break
    return out


def disp_history(frd_text, nodes, dof):
    """[(time, mean displacement of `nodes` in `dof`)] for every increment."""
    wanted = {int(n) + 1 for n in nodes}
    out, t, reading, acc = [], None, False, []
    for line in frd_text.splitlines():
        if line.startswith("  100C"):
            try:
                t = float(line.split()[2])
            except (IndexError, ValueError):
                t = None
            continue
        if line.startswith(" -4"):
            reading = line[4:].split()[0] == "DISP"
            acc = []
            continue
        if line.startswith(" -3"):
            if reading and acc:
                out.append((t, float(np.mean(acc))))
            reading = False
            continue
        if reading and line.startswith(" -1"):
            try:
                n = int(line[3:13])
            except ValueError:
                continue
            if n in wanted:
                acc.append(float(line[13 + 12 * (dof - 1): 25 + 12 * (dof - 1)].replace("D", "E")))
    return out


def solve(m, sets, materials, boundary, velocity, dt, duration, cfg, contact=None):
    ok, reason = sl._binaries()
    if not ok:
        raise ValueError(reason)
    check_elements(len(m.tets), cfg)
    workdir = tempfile.mkdtemp(prefix="idris-drop-")
    try:
        inp = os.path.join(workdir, "job.inp")
        write_deck(inp, m, sets, materials, boundary, velocity, dt, duration, contact)
        proc = subprocess.run([shutil.which("ccx"), "-i", "job"], cwd=workdir, capture_output=True,
                              text=True, timeout=cfg.timeout_s)
        out = proc.stdout + proc.stderr
        if proc.returncode != 0 or "*error" in out.lower() or not os.path.exists(os.path.join(workdir, "job.frd")):
            lines = [l.strip() for l in out.splitlines() if l.strip() and set(l.strip()) != {"_"}]
            errs = [l for l in lines if "error" in l.lower()] or lines[-5:]
            raise SolverStopped("failed", "CalculiX stopped: " + " | ".join(errs[-5:]))
        with open(os.path.join(workdir, "job.frd"), errors="replace") as fh:
            frd_text = fh.read()
        dat_path = os.path.join(workdir, "job.dat")
        dat_text = open(dat_path, errors="replace").read() if os.path.exists(dat_path) else ""
        return frd_text, dat_text
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def energy_check(dat_text, ke0):
    series = energies(dat_text)
    if not series:
        return {"pass": False, "reason": "CalculiX printed no energy totals", "error_pct": None}
    worst = 0.0
    rows = []
    for t in sorted(series):
        e = series[t]
        total = e.get("internal", 0.0) + e.get("kinetic", 0.0)
        err = abs(total - ke0) / max(ke0, 1e-12) * 100.0
        worst = max(worst, err)
        rows.append((t, e.get("kinetic"), e.get("internal")))
    return {"pass": worst <= ENERGY_LIMIT, "error_pct": round(worst, 3), "limit_pct": ENERGY_LIMIT,
            "kinetic_at_impact_nmm": round(ke0, 6), "samples": len(rows)}


# -- benchmark --------------------------------------------------------------
SPRING = {"A": 10.0, "L": 100.0, "block": 10.0, "E": 210000.0, "rho_bar": 7.85e-11,
          "E_block": 210000.0 * 1000.0, "rho_block": 7.85e-6, "v0": 1000.0}


def _spring_model():
    A, L, blk = SPRING["A"], SPRING["L"], SPRING["block"]

    def build(gmsh):
        occ = gmsh.model.occ
        bar = occ.addBox(0, 0, 0, A, A, L)
        top = occ.addBox(0, 0, L, A, A, blk)
        occ.fragment([(3, bar)], [(3, top)])
        occ.synchronize()
    m = meshing.geometry_mesh(build, 5.0, 2)
    cz = m.nodes[m.tets[:, :4]].mean(axis=1)[:, 2]
    return m, [np.flatnonzero(cz < L), np.flatnonzero(cz > L)]


def _mass_spring(cfg):
    """Mass on a spring: a stiff, heavy 10 mm block on a light 100 mm steel bar.

    At t = 0 the block (with the nodes it shares with the bar top) moves down at
    v0 = 1 m/s and the rest of the bar is at rest. Rollers keep
    the bar uniaxial, so k = E A / L = 210 000 N/mm; m = 7.85e-3 t. Gravity is left
    out after contact, so delta_max = v0 sqrt(m / k) = 0.19334 mm (the bar's own mass
    is 1e-4 of the block's).
    """
    A, L, blk = SPRING["A"], SPRING["L"], SPRING["block"]
    m, sets = _spring_model()
    x = m.nodes
    mass = SPRING["rho_block"] * A * A * blk
    k = SPRING["E"] * A * A / L
    period = 2.0 * math.pi * math.sqrt(mass / k)
    boundary = [{"nodes": np.flatnonzero(x[:, 2] < 1e-6), "dofs": [3]},
                {"nodes": np.flatnonzero(x[:, 0] < 1e-6), "dofs": [1]},
                {"nodes": np.flatnonzero(x[:, 1] < 1e-6), "dofs": [2]}]
    block_nodes = np.unique(m.tets[sets[1]])
    # every node of the block moves, the ones it shares with the bar top included: leaving
    # them at rest put part of the block's mass at rest and lost a third of the energy
    velocity = {int(n): [0.0, 0.0, -SPRING["v0"]] for n in block_nodes}
    mats = [{"E_mpa": SPRING["E"], "nu": 0.3, "density_t_mm3": SPRING["rho_bar"]},
            {"E_mpa": SPRING["E_block"], "nu": 0.3, "density_t_mm3": SPRING["rho_block"]}]
    frd_text, dat_text = solve(m, sets, mats, boundary, velocity, period / 400.0, 0.4 * period, cfg)
    top = np.flatnonzero(x[:, 2] > L + blk - 1e-6)
    hist = disp_history(frd_text, top, 3)
    peak = -min(u for _, u in hist) if hist else 0.0
    reference = spring_peak(mass, k, SPRING["v0"])
    ke0 = 0.5 * mass * SPRING["v0"] ** 2
    energy = energy_check(dat_text, ke0)
    return {"measured": peak, "reference": reference, "unit": "mm", "elements": int(len(m.tets)),
            "also": energy["pass"],
            "extra": {"energy": energy, "period_s": period, "increments": len(hist),
                      "formula": "delta = v0 sqrt(m/k), gravity left out after contact"}}


BENCHMARKS = (
    ("mass_spring_drop", _mass_spring, 3.0,
     "heavy block meeting a light bar at 1 m/s: delta = v0 sqrt(m/k) = 0.1933 mm, energy error < 5 %"),
)


def _gate(cfg, force=False):
    global _gate_cache
    if not cfg.run_benchmarks:
        return {"validated": False, "benchmarks": [],
                "reason": "the benchmark gate is off (FEA_RUN_BENCHMARKS=0)"}
    if not force and not getattr(cfg, "gate_on_start", True) and _gate_cache is None:
        return {"validated": False, "benchmarks": [], "reason": "gate not run yet: call GET /verify"}
    with _gate_lock:
        if _gate_cache is None or force:
            cases = []
            for name, fn, tolerance, description in BENCHMARKS:
                started = time.time()
                try:
                    r = fn(cfg)
                    error = abs(r["measured"] - r["reference"]) / max(abs(r["reference"]), 1e-9) * 100.0
                    cases.append({"name": name, "description": description,
                                  "reference": round(r["reference"], 6), "measured": round(r["measured"], 6),
                                  "unit": r["unit"], "error_pct": round(error, 3), "tolerance_pct": tolerance,
                                  "passed": bool(error <= tolerance and r.get("also", True) is not False),
                                  "elements": r.get("elements"), "extra": r.get("extra"),
                                  "seconds": round(time.time() - started, 2)})
                except Exception as ex:
                    cases.append({"name": name, "description": description, "passed": False,
                                  "tolerance_pct": tolerance, "error": "%s: %s" % (type(ex).__name__, ex),
                                  "seconds": round(time.time() - started, 2)})
            _gate_cache = {"validated": all(c["passed"] for c in cases), "benchmarks": cases}
            _gate_cache["reason"] = "" if _gate_cache["validated"] else \
                "benchmark gate failed: " + ", ".join(c["name"] for c in cases if not c["passed"])
        return _gate_cache


# -- requests ---------------------------------------------------------------
def _material(value):
    base = sl._material(value)
    raw = value if isinstance(value, dict) else {}
    density = raw.get("density_t_mm3")
    if density in (None, "") and raw.get("density_kg_m3") not in (None, ""):
        density = float(raw["density_kg_m3"]) * 1e-12
    if density in (None, ""):
        raise ValueError("material.density_kg_m3 is required for a drop test; IDRIS does not assume one")
    base["density_t_mm3"] = float(density)
    base["density_source"] = str(raw.get("density_source") or "given by the caller, source not stated")
    return base


def run(payload, cfg):
    """{"box_mm": [l, w, h], "material": {E_mpa, nu, yield_mpa, density_kg_m3}, "mesh": {size_mm},
        "drop": {"height_mm": 1000}, "options": {"duration_s": ...}} -> one hit on a rigid floor."""
    gate = _gate(cfg)
    drop = payload.get("drop") if isinstance(payload.get("drop"), dict) else {}
    if drop.get("height_mm") in (None, ""):
        raise ValueError("drop.height_mm is required")
    v0 = impact_speed(float(drop["height_mm"]))
    if not isinstance(payload.get("material"), dict):
        raise ValueError("material must be an object with E_mpa, nu, yield_mpa and density_kg_m3")
    material = _material(payload["material"])
    box = payload.get("box_mm")
    if not box:
        raise ValueError("box_mm is required (the drop test takes a box part in this version)")
    size = float((payload.get("mesh") or {}).get("size_mm") or 0)
    if size <= 0:
        raise ValueError("mesh.size_mm is required")
    if v0 > MAX_SPEED:
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                "reason": "impact speed %.2f m/s is above the 10 m/s this analysis is checked for"
                          % (v0 / 1000.0)}
    if not gate.get("validated"):
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                "reason": "the drop-test benchmark gate has not passed on this worker: "
                          + (gate.get("reason") or "not run"), "benchmarks": gate.get("benchmarks", [])}
    l, w, h = [float(v) for v in box]
    floor_t = max(size, 2.0)

    def build(gmsh):
        occ = gmsh.model.occ
        occ.addBox(0, 0, 0, l, w, h)
        occ.addBox(-size, -size, -floor_t, l + 2 * size, w + 2 * size, floor_t)
        occ.synchronize()
    m = meshing.geometry_mesh(build, size, 2)
    cz = m.nodes[m.tets[:, :4]].mean(axis=1)[:, 2]
    sets = [np.flatnonzero(cz > 0), np.flatnonzero(cz < 0)]
    part_nodes = np.unique(m.tets[sets[0]])
    floor_nodes = np.unique(m.tets[sets[1]])
    cent = m.nodes[m.surface3].mean(axis=1)
    owner_part = np.isin(m.surface3[:, 0], part_nodes)
    slave = np.flatnonzero(owner_part & (np.abs(cent[:, 2]) < 1e-6))
    master = np.flatnonzero(~owner_part & (np.abs(cent[:, 2]) < 1e-6))
    mass = material["density_t_mm3"] * l * w * h
    k_est = material["E_mpa"] * l * w / h
    duration = float((payload.get("options") or {}).get("duration_s")
                     or 0.6 * math.pi * math.sqrt(mass / k_est))
    dt = duration / 200.0
    velocity = {int(n): [0.0, 0.0, -v0] for n in part_nodes}
    mats = [material, {"E_mpa": material["E_mpa"] * 1000.0, "nu": 0.3, "density_t_mm3": material["density_t_mm3"]}]
    contact = {"slave": slave, "master": master, "slope": 10.0 * material["E_mpa"] / size}
    try:
        frd_text, dat_text = solve(m, sets, mats, [{"nodes": floor_nodes, "dofs": [1, 2, 3]}],
                                   velocity, dt, duration, cfg, contact)
    except SolverStopped as ex:
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked", "reason": str(ex)}
    energy = energy_check(dat_text, 0.5 * mass * v0 ** 2)
    stress_peak = 0.0
    block = None
    for line in frd_text.splitlines():
        if line.startswith(" -4"):
            block = line[4:].split()[0]
            continue
        if block == "STRESS" and line.startswith(" -1"):
            try:
                vals = [float(line[13 + 12 * i: 25 + 12 * i].replace("D", "E")) for i in range(6)]
            except ValueError:
                continue
            stress_peak = max(stress_peak, frd.von_mises(vals))
    out = {"ok": True, "analysis": ANALYSIS, "impact_speed_m_s": round(v0 / 1000.0, 4),
           "duration_s": duration, "max_von_mises_mpa": round(stress_peak, 3), "energy": energy,
           "range": "elastic, one hit, up to 10 m/s; no fracture, cracking or plasticity",
           "not_checked": ["fracture and cracking", "plasticity and strain rate", "bounces after the first hit",
                           "mesh and time-step convergence (one of each)"],
           "solver": {"ccx": capabilities.tool_version("ccx", "-v")}, "mesh": {"elements": int(len(m.tets))}}
    if not energy["pass"]:
        out["ok"] = False
        out["verdict"] = "not_checked"
        out["reason"] = "the energy balance of this run missed %s %%" % ENERGY_LIMIT
    elif material.get("yield_mpa"):
        out["peak_over_yield"] = round(stress_peak / material["yield_mpa"], 4)
    return out


def probe(cfg):
    ok, reason = sl._binaries()
    if not ok:
        return {"available": False, "validated": False, "benchmarks": [], "reason": reason}
    gate = _gate(cfg)
    return {"available": True, "validated": gate["validated"],
            "benchmarks": gate["benchmarks"], "reason": gate.get("reason", "")}


def verify(cfg):
    ok, reason = sl._binaries()
    if not ok:
        return {"available": False, "validated": False, "benchmarks": [], "reason": reason}
    started = time.time()
    gate = _gate(cfg, force=True)
    return {"available": True, "validated": gate["validated"],
            "benchmarks": gate["benchmarks"], "reason": gate.get("reason", ""),
            "seconds": round(time.time() - started, 2)}
