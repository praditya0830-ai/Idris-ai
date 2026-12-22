"""Natural frequencies on CalculiX (C3D10, *FREQUENCY), with effective modal mass.

The answer has the same mode shape the voxel `modal_part_3d` gives, so IDRIS
Resonance (`vibration_response`) takes it unchanged: per mode `frequency_hz` and
`effective_mass_fraction_xyz`. The fractions are CalculiX's own: with `*FREQUENCY`
it prints the participation factors and the effective modal mass per mode and
direction in the .dat file; each is divided by the mass of the meshed model
(element volumes x density).

Refused or flagged:

* density is required (a frequency without a mass is not a number);
* rigid-body modes (an unsupported or under-supported part) are listed as such and
  never reported as the lowest natural frequency;
* nothing is published before the gate (cantilever f1 against Euler-Bernoulli, its
  effective mass fraction 0.613, and the free-free case) has passed.

Units: mm, N, tonne, s, so frequencies come out in Hz.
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

from .. import capabilities
from .. import mesh as meshing
from ..limits import check_elements
from . import static_linear as sl

ANALYSIS = "modal"
RIGID_RATIO = 0.01          # a mode below 1 % of the first elastic one (or below 1 Hz) is rigid-body

_gate_cache = None
_gate_lock = threading.Lock()


def _fmt(x):
    return "%.9g" % float(x)


def write_deck(path, m, material, fixed_nodes, n_modes):
    element_type = "C3D10" if m.order == 2 else "C3D4"
    lines = ["*HEADING", "IDRIS modal", "*NODE, NSET=NALL"]
    for i, (x, y, z) in enumerate(m.nodes, start=1):
        lines.append("%d, %s, %s, %s" % (i, _fmt(x), _fmt(y), _fmt(z)))
    lines.append("*ELEMENT, TYPE=%s, ELSET=EALL" % element_type)
    for i, e in enumerate(m.tets, start=1):
        lines.append("%d, %s" % (i, ", ".join(str(int(n) + 1) for n in e)))
    if len(fixed_nodes):
        lines.append("*NSET, NSET=NFIX")
        nodes = [int(n) + 1 for n in fixed_nodes]
        for i in range(0, len(nodes), 8):
            lines.append(", ".join(str(n) for n in nodes[i:i + 8]))
    lines += ["*MATERIAL, NAME=MAT", "*ELASTIC", "%s, %s" % (_fmt(material["E_mpa"]), _fmt(material["nu"])),
              "*DENSITY", _fmt(material["density_t_mm3"]),
              "*SOLID SECTION, ELSET=EALL, MATERIAL=MAT", "*STEP", "*FREQUENCY", str(int(n_modes))]
    if len(fixed_nodes):
        lines += ["*BOUNDARY", "NFIX, 1, 3"]
    lines += ["*NODE FILE", "U", "*END STEP"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")


_NUM = r"[-+]?\d*\.?\d+(?:[eEdD][-+]?\d+)?"


def parse_dat(text):
    """(frequencies Hz, effective modal mass rows [x, y, z] per mode, total mass [x, y, z])."""
    freqs, eff, total = [], [], None
    lines = text.splitlines()
    mode = None
    for line in lines:
        up = line.upper().replace(" ", "")
        if "EIGENVALUEOUTPUT" in up:
            mode = "eig"
            continue
        if "PARTICIPATIONFACTORS" in up:
            mode = "part"
            continue
        if "EFFECTIVEMODALMASS" in up:
            mode = "eff"
            continue
        if "TOTALEFFECTIVEMASS" in up or "TOTALMASS" in up:
            mode = "total"
            continue
        nums = re.findall(_NUM, line)
        if mode == "eig" and len(nums) >= 5 and re.match(r"^\s*\d+\s", line):
            # MODE NO, EIGENVALUE, OMEGA real (rad/time), FREQUENCY real (cycles/time), imaginary part
            freqs.append(float(nums[3].replace("D", "E")))
        elif mode == "eff" and len(nums) >= 4 and re.match(r"^\s*\d+\s", line):
            eff.append([float(v.replace("D", "E")) for v in nums[1:4]])
        elif mode == "total" and len(nums) >= 3 and total is None:
            total = [float(v.replace("D", "E")) for v in nums[:3]]
    return freqs, eff, total


def model_mass(m, density):
    """Mass of the meshed model: corner-tet volumes (straight-edged C3D10) x density."""
    c = m.nodes[m.tets[:, :4]]
    vol = np.abs(np.einsum("ij,ij->i", np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), c[:, 3] - c[:, 0])) / 6.0
    return float(vol.sum()) * density


def solve(m, material, fixed_nodes, n_modes, cfg):
    ok, reason = sl._binaries()
    if not ok:
        raise ValueError(reason)
    check_elements(len(m.tets), cfg)
    workdir = tempfile.mkdtemp(prefix="idris-modal-")
    try:
        inp = os.path.join(workdir, "job.inp")
        write_deck(inp, m, material, fixed_nodes, n_modes)
        proc = subprocess.run([shutil.which("ccx"), "-i", "job"], cwd=workdir, capture_output=True, text=True,
                              timeout=cfg.timeout_s)
        out = proc.stdout + proc.stderr
        if proc.returncode != 0 or "*error" in out.lower():
            errs = [l.strip() for l in out.splitlines() if "error" in l.lower()] or out.splitlines()[-4:]
            raise ValueError("CalculiX stopped: " + " | ".join(errs[-4:]))
        text = open(os.path.join(workdir, "job.dat"), errors="replace").read()
        freqs, eff, _printed = parse_dat(text)
        if not freqs:
            raise ValueError("CalculiX printed no eigenvalues")
        mass = model_mass(m, material["density_t_mm3"])
        return freqs, eff, [mass, mass, mass], text
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def modes_from(freqs, eff, total):
    """Split rigid-body modes off; mass fractions per elastic mode."""
    elastic = [f for f in freqs if f > 1.0]
    first = elastic[0] if elastic else None
    rows = []
    for k, f in enumerate(freqs):
        rigid = f <= 1.0 or (first is not None and f < RIGID_RATIO * first)
        frac = None
        if total and k < len(eff):
            frac = [round(eff[k][i] / total[i], 5) if total[i] > 0 else None for i in range(3)]
        rows.append({"mode": k + 1, "frequency_hz": round(f, 4), "rigid_body": bool(rigid),
                     "effective_mass_fraction_xyz": frac})
    return rows


# -- benchmarks -------------------------------------------------------------
BEAM = {"L": 200.0, "b": 10.0, "h": 10.0, "E": 210000.0, "nu": 0.3, "rho": 7.85e-9}


def _beam(cfg, fixed=True):
    L, b, h = BEAM["L"], BEAM["b"], BEAM["h"]
    m = meshing.geometry_mesh(meshing.box_builder(L, b, h), 4.0, 2)
    root = np.flatnonzero(m.nodes[:, 0] < 1e-6) if fixed else np.zeros(0, dtype=int)
    mat = {"E_mpa": BEAM["E"], "nu": BEAM["nu"], "density_t_mm3": BEAM["rho"]}
    return m, solve(m, mat, root, 8 if not fixed else 4, cfg)


def euler_cantilever_f1():
    L, b, h = BEAM["L"], BEAM["b"], BEAM["h"]
    I, A = b * h ** 3 / 12.0, b * h
    return 1.875104 ** 2 / (2 * math.pi) * math.sqrt(BEAM["E"] * I / (BEAM["rho"] * A * L ** 4))


def _cantilever_f1(cfg):
    """Steel cantilever 200 x 10 x 10 mm: f1 = (1.8751^2 / 2 pi) sqrt(EI / (rho A L^4)) = 208.88 Hz.

    Square section, so the first two modes are the two bending directions at the same
    frequency. Timoshenko shear lowers f1 by about 0.3 % at L/h = 20, inside the 2 %."""
    _, (freqs, eff, total, _) = _beam(cfg)
    rows = modes_from(freqs, eff, total)
    f1 = next(r["frequency_hz"] for r in rows if not r["rigid_body"])
    return {"measured": f1, "reference": euler_cantilever_f1(), "unit": "Hz",
            "extra": {"first_four_hz": [r["frequency_hz"] for r in rows[:4]]}}


def _cantilever_mass(cfg):
    """Effective mass of the first bending mode of a cantilever: 0.6131 of the total (Euler-Bernoulli).

    The square section makes modes 1 and 2 a degenerate pair (y and z bending at one
    frequency), and CalculiX may return the pair rotated, splitting the y mass between
    them (first CI run: 0.458 in one of them). The y mass of the pair together does not
    depend on that rotation, so that is what is compared."""
    _, (freqs, eff, total, _) = _beam(cfg)
    rows = modes_from(freqs, eff, total)
    if not rows or rows[0]["effective_mass_fraction_xyz"] is None:
        raise ValueError("CalculiX printed no effective modal mass")
    first_two = [r["effective_mass_fraction_xyz"] for r in rows[:2]]
    best = sum((v[1] or 0.0) for v in first_two)
    return {"measured": best, "reference": 0.6131, "unit": "mass fraction",
            "extra": {"first_two_xyz": first_two, "total_mass_t": total}}


def _free_free(cfg):
    """Wrong case on purpose: the same beam with no support has six rigid-body modes.

    The gate passes only if all six come back flagged rigid_body and none of them is
    reported as the lowest natural frequency."""
    _, (freqs, eff, total, _) = _beam(cfg, fixed=False)
    rows = modes_from(freqs, eff, total)
    rigid = sum(1 for r in rows if r["rigid_body"])
    return {"measured": float(rigid), "reference": 6.0, "unit": "rigid modes",
            "extra": {"frequencies_hz": [r["frequency_hz"] for r in rows]}}


BENCHMARKS = (
    ("cantilever_first_frequency", _cantilever_f1, 2.0,
     "steel cantilever 200 x 10 x 10 mm: f1 against Euler-Bernoulli (208.88 Hz)"),
    ("cantilever_effective_mass", _cantilever_mass, 3.0,
     "first bending mode effective mass fraction 0.6131 (Euler-Bernoulli cantilever)"),
    ("wrong_case_free_free", _free_free, 0.0,
     "no support: six rigid-body modes flagged, none reported as a natural frequency"),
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
                                  "passed": error <= tolerance, "extra": r.get("extra"),
                                  "seconds": round(time.time() - started, 2)})
                except Exception as ex:
                    cases.append({"name": name, "description": description, "passed": False,
                                  "tolerance_pct": tolerance, "error": "%s: %s" % (type(ex).__name__, ex),
                                  "seconds": round(time.time() - started, 2)})
            _gate_cache = {"validated": all(c["passed"] for c in cases), "benchmarks": cases}
            _gate_cache["reason"] = "" if _gate_cache["validated"] else \
                "benchmark gate failed: " + ", ".join(c["name"] for c in cases if not c["passed"])
        return _gate_cache


def _material(value):
    base = sl._material(value)
    raw = value if isinstance(value, dict) else {}
    density = raw.get("density_t_mm3")
    if density in (None, "") and raw.get("density_kg_m3") not in (None, ""):
        density = float(raw["density_kg_m3"]) * 1e-12
    if density in (None, ""):
        raise ValueError("material.density_kg_m3 is required for natural frequencies")
    base["density_t_mm3"] = float(density)
    return base


def run(payload, cfg):
    gate = _gate(cfg)
    if not isinstance(payload.get("material"), dict):
        raise ValueError("material must be an object with E_mpa, nu and density_kg_m3")
    material = _material(payload["material"])
    probe = dict(payload)
    probe["loads"] = [{"face": {}, "force_n": [0, 0, 0]}]
    spec = sl._spec(probe)
    n_modes = int(payload.get("n_modes") or 6)
    if not (1 <= n_modes <= 30):
        raise ValueError("n_modes must be 1-30")
    if not gate.get("validated"):
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                "reason": "the modal benchmark gate has not passed on this worker: "
                          + (gate.get("reason") or "not run"), "benchmarks": gate.get("benchmarks", [])}
    workdir = tempfile.mkdtemp(prefix="idris-modal-")
    try:
        builder = spec["builder"] or meshing.write_geometry_file(payload, workdir)
        m = meshing.geometry_mesh(builder, spec["size_mm"], spec["order"])
        fixed = np.unique(np.concatenate([c["selector"](m).nodes for c in spec["constraints"]]))
        freqs, eff, total, _ = solve(m, material, fixed, n_modes, cfg)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    rows = modes_from(freqs, eff, total)
    elastic = [r for r in rows if not r["rigid_body"]]
    out = {"ok": True, "analysis": ANALYSIS, "modes": rows,
           "frequencies_hz": [r["frequency_hz"] for r in elastic],
           "lowest_hz": elastic[0]["frequency_hz"] if elastic else None,
           "rigid_body_modes": sum(1 for r in rows if r["rigid_body"]),
           "total_mass_t": total, "material": material,
           "mesh": {"elements": int(len(m.tets)), "element_type": "C3D10" if m.order == 2 else "C3D4"},
           "solver": {"ccx": capabilities.tool_version("ccx", "-v")},
           "not_checked": ["damping", "forced response", "prestress (stress stiffening)", "mesh convergence (one mesh)"]}
    if out["rigid_body_modes"]:
        out["warnings"] = ["%d rigid-body mode(s): the part is not fully held; they are not natural frequencies"
                           % out["rigid_body_modes"]]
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
