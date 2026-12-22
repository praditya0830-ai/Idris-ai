"""IDRIS Joint (#1): parts joined by a tie, by contact, or by a preloaded bolt.

Every body is meshed on its own, so the meshes do not share nodes at an interface.
The interface is then written as CalculiX sees it:

* `*TIE` (bonded): the slave surface is held to the master surface by MPCs;
* `*CONTACT PAIR, TYPE=SURFACE TO SURFACE` with a linear penalty, frictionless or
  with Coulomb friction (`*FRICTION`);
* a bolt preload as an equivalent thermal shrink of the bolt shank in a first step,
  followed by the working load in a second step. The shrink that gives a wanted
  preload is the VDI 2230 / Shigley spring picture: F_i = alpha*dT*L * kb*km/(kb+km).

What this module refuses to do:

* publish a number when CalculiX stops on a singular system (a body held only by
  frictionless contact) or does not converge: the answer is `not_checked` with the
  reason taken from CalculiX's own message;
* publish anything before the gate (tie against one block, Hertz line contact,
  bolted joint against the joint constant C, the unsupported case) has passed.

Units: mm, N, MPa, tonne, s.
"""
from __future__ import annotations

import math
import os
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

ANALYSIS = "joint"
PENALTY_FACTOR = 10.0      # contact slope K = PENALTY_FACTOR * E / h (CalculiX manual: 5-50 E/h)

_gate_cache = None
_gate_lock = threading.Lock()


class SolverStopped(ValueError):
    """CalculiX stopped; `kind` is singular | not_converged | failed."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def classify(output, returncode):
    """None when CalculiX finished; otherwise why it stopped, in CalculiX's own words.

    A converged run also prints 'no convergence' for the iterations it cut back, so the
    words alone mean nothing: only a run that did not finish is classified.
    """
    text = output or ""
    low = text.lower()
    if returncode == 0 and "job finished" in low and "*error" not in low:
        return None
    if "singular" in low or "zero pivot" in low or "rigid body" in low:
        return "singular"
    if ("increment size smaller" in low or "too many cutbacks" in low
            or "did not converge" in low or "no convergence" in low or "divergence" in low):
        return "not_converged"
    return "failed"


# -- meshing ----------------------------------------------------------------
def mesh_bodies(bodies, order=2):
    """Mesh each body alone and stack the meshes; returns (mesh, body index per element)."""
    nodes, tets, s3, s6, owner = [], [], [], [], []
    offset = 0
    for k, body in enumerate(bodies):
        m = meshing.geometry_mesh(body["builder"], body["size_mm"], order, body.get("refine"),
                                  size_min_mm=body.get("size_min_mm"))
        nodes.append(m.nodes)
        tets.append(m.tets + offset)
        s3.append(m.surface3 + offset)
        if m.surface6 is not None:
            s6.append(m.surface6 + offset)
        owner.append(np.full(len(m.tets), k, dtype=np.int32))
        offset += len(m.nodes)
    merged = meshing.Mesh(np.vstack(nodes), np.vstack(tets), np.vstack(s3),
                          np.vstack(s6) if len(s6) == len(bodies) else None, order)
    merged.body_of_element = np.concatenate(owner)
    merged.node_ranges = []
    start = 0
    for part in nodes:
        merged.node_ranges.append((start, start + len(part)))
        start += len(part)
    merged.surface_body = merged.body_of_element[_surface_owner(merged)]
    return merged


def _surface_owner(m):
    """Element index that owns each boundary triangle (by its sorted corners)."""
    base = np.int64(len(m.nodes) + 1)
    marked = np.sort(m.surface3.astype(np.int64), axis=1)
    wanted = (marked[:, 0] * base + marked[:, 1]) * base + marked[:, 2]
    owner = np.full(len(wanted), -1, dtype=np.int64)
    lookup = {int(k): i for i, k in enumerate(wanted)}
    corners = m.tets[:, :4].astype(np.int64)
    for i, j, k in meshing._TET_FACES:
        tri = np.sort(corners[:, [i, j, k]], axis=1)
        keys = (tri[:, 0] * base + tri[:, 1]) * base + tri[:, 2]
        for element in np.flatnonzero(np.isin(keys, wanted)):
            owner[lookup[int(keys[element])]] = element
    if (owner < 0).any():
        raise meshing.MeshError("a boundary triangle has no solid element")
    return owner


def body_nodes(m, k):
    a, b = m.node_ranges[k]
    return np.arange(a, b)


def surface_of(m, body, predicate):
    """Boundary triangles of `body` whose centroids satisfy `predicate(xyz)`."""
    centroids = m.nodes[m.surface3].mean(axis=1)
    pick = (m.surface_body == body) & predicate(centroids)
    tris = np.flatnonzero(pick)
    if len(tris) == 0:
        raise meshing.MeshError("no surface of body %d matched the interface" % body)
    return tris


def interface(m, a, b, tol):
    """Triangles of body a lying within tol of body b's boundary, and the reverse."""
    def near(src, dst):
        cent = m.nodes[m.surface3].mean(axis=1)
        mine = np.flatnonzero(m.surface_body == src)
        other = np.unique(m.surface3[m.surface_body == dst])
        pts = m.nodes[other]
        hit = []
        for chunk in np.array_split(mine, max(1, len(mine) // 2000 + 1)):
            if len(chunk) == 0:
                continue
            d = np.min(np.linalg.norm(cent[chunk][:, None, :] - pts[None, :, :], axis=2), axis=1)
            hit.extend(chunk[d <= tol].tolist())
        return np.array(hit, dtype=int)
    return near(a, b), near(b, a)


# -- deck -------------------------------------------------------------------
def _fmt(x):
    return "%.9g" % float(x)


def _chunks(values, n=8):
    values = list(values)
    return [values[i:i + n] for i in range(0, len(values), n)]


def write_deck(path, m, materials, steps, ties=(), contacts=(), title="IDRIS joint"):
    """One CalculiX deck for several bodies.

    materials: one {"E_mpa", "nu", "alpha_per_k"?} per body.
    ties: [{"slave": tris, "master": tris, "tol": mm}].
    contacts: [{"slave": tris, "master": tris, "friction": mu or 0, "slope": K}].
    steps: [{"boundary": [{"nodes", "dofs", "value"}], "cloads": {node: [fx,fy,fz]},
             "temperatures": {node: T} or None}]; temperatures need `reference_c`
             on the first step that has them.
    """
    element_type = "C3D10" if m.order == 2 else "C3D4"
    lines = ["*HEADING", title, "** written by the IDRIS FEA worker", "*NODE, NSET=NALL"]
    for i, (x, y, z) in enumerate(m.nodes, start=1):
        lines.append("%d, %s, %s, %s" % (i, _fmt(x), _fmt(y), _fmt(z)))
    for k in range(len(materials)):
        elements = np.flatnonzero(m.body_of_element == k)
        lines.append("*ELEMENT, TYPE=%s, ELSET=EB%d" % (element_type, k + 1))
        for e in elements:
            lines.append("%d, %s" % (e + 1, ", ".join(str(int(n) + 1) for n in m.tets[e])))

    def surface(name, tris):
        lines.append("*SURFACE, NAME=%s, TYPE=ELEMENT" % name)
        for element, face in m.element_faces(tris):
            lines.append("%d, S%d" % (element + 1, face))

    for i, tie in enumerate(ties, start=1):
        surface("TS%d" % i, tie["slave"])
        surface("TM%d" % i, tie["master"])
    for i, c in enumerate(contacts, start=1):
        surface("CS%d" % i, c["slave"])
        surface("CM%d" % i, c["master"])

    sets = []
    for s, step in enumerate(steps):
        for b, item in enumerate(step.get("boundary", [])):
            name = "N%d_%d" % (s + 1, b + 1)
            lines.append("*NSET, NSET=%s" % name)
            for chunk in _chunks(int(n) + 1 for n in item["nodes"]):
                lines.append(", ".join(str(n) for n in chunk))
            sets.append((s, name, item))

    for k, mat in enumerate(materials):
        lines += ["*MATERIAL, NAME=M%d" % (k + 1), "*ELASTIC",
                  "%s, %s" % (_fmt(mat["E_mpa"]), _fmt(mat["nu"]))]
        if mat.get("alpha_per_k"):
            lines += ["*EXPANSION", _fmt(mat["alpha_per_k"])]
        lines.append("*SOLID SECTION, ELSET=EB%d, MATERIAL=M%d" % (k + 1, k + 1))

    for i, tie in enumerate(ties, start=1):
        lines += ["*TIE, NAME=T%d, POSITION TOLERANCE=%s" % (i, _fmt(tie["tol"])),
                  "TS%d, TM%d" % (i, i)]
    for i, c in enumerate(contacts, start=1):
        lines += ["*SURFACE INTERACTION, NAME=SI%d" % i,
                  "*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR", _fmt(c["slope"])]
        if c.get("friction"):
            lines += ["*FRICTION", "%s, %s" % (_fmt(c["friction"]), _fmt(c["slope"] / 10.0))]
        lines += ["*CONTACT PAIR, INTERACTION=SI%d, TYPE=SURFACE TO SURFACE" % i,
                  "CS%d, CM%d" % (i, i)]

    reference = next((st["reference_c"] for st in steps if st.get("temperatures")), None)
    if reference is not None:
        lines += ["*INITIAL CONDITIONS, TYPE=TEMPERATURE", "NALL, %s" % _fmt(reference)]

    for s, step in enumerate(steps):
        lines += ["*STEP, INC=%d" % int(step.get("increments", 200)), "*STATIC",
                  "%s, 1.0, 1e-6, %s" % (_fmt(step.get("first", 0.1)), _fmt(step.get("max", 0.25))),
                  "*BOUNDARY, OP=NEW"]
        for ss, name, item in sets:
            if ss == s:
                for dof in item["dofs"]:
                    lines.append("%s, %d, %d, %s" % (name, dof, dof, _fmt(item.get("value", 0.0))))
        lines.append("*CLOAD, OP=NEW")
        for node, force in sorted((step.get("cloads") or {}).items()):
            for dof, value in enumerate(force, start=1):
                if abs(value) > 0:
                    lines.append("%d, %d, %s" % (int(node) + 1, dof, _fmt(value)))
        if step.get("temperatures"):
            lines.append("*TEMPERATURE")
            for node, value in sorted(step["temperatures"].items()):
                lines.append("%d, %s" % (int(node) + 1, _fmt(value)))
        lines += ["*NODE FILE", "U, RF", "*EL FILE", "S"]
        if contacts:
            lines += ["*CONTACT FILE", "CSTR"]
        lines.append("*END STEP")
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def solve_deck(path, cfg):
    ok, reason = sl._binaries()
    if not ok:
        raise ValueError(reason)
    workdir = os.path.dirname(path)
    job = os.path.splitext(os.path.basename(path))[0]
    proc = subprocess.run([shutil.which("ccx"), "-i", job], cwd=workdir, capture_output=True,
                          text=True, timeout=cfg.timeout_s)
    out = proc.stdout + proc.stderr
    kind = classify(out, proc.returncode)
    frd_path = os.path.join(workdir, job + ".frd")
    if kind is not None or not os.path.exists(frd_path):
        raise SolverStopped(kind or "failed", "CalculiX stopped: " + _tail(out))
    return frd_steps(frd_path), out


def _tail(text, n=6):
    """CalculiX's ERROR lines, or its last lines; '____' rulers carry no information."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip() and set(l.strip()) != {"_"}]
    errors = [l for l in lines if "error" in l.lower()]
    return " | ".join((errors or lines)[-n:]) or "no output"


def frd_steps(path):
    """The results of the LAST step (CalculiX appends one block per step)."""
    datasets = frd.parse(path)
    return datasets


def contact_pressure(datasets):
    """slave node (1-based) -> CPRESS, from the CONTACT dataset (CSTR)."""
    block = datasets.get("CONTACT")
    if not block:
        return {}
    comps = [c.upper() for c in block.get("components", [])]
    idx = comps.index("CPRESS") if "CPRESS" in comps else 3
    return {n: v[idx] for n, v in block["values"].items() if len(v) > idx}


# -- benchmarks -------------------------------------------------------------
STEEL = {"E_mpa": 210000.0, "nu": 0.3}


def _run(m, materials, steps, cfg, ties=(), contacts=()):
    check_elements(len(m.tets), cfg)
    workdir = tempfile.mkdtemp(prefix="idris-joint-")
    try:
        inp = os.path.join(workdir, "job.inp")
        write_deck(inp, m, materials, steps, ties, contacts)
        datasets, _ = solve_deck(inp, cfg)
        return datasets
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _tie_blocks(cfg):
    """Two 50 mm blocks tied at x = 50 bend like the single 100 mm cantilever (within 1 %)."""
    bodies = [{"builder": meshing.box_builder(50, 10, 10), "size_mm": 5.0},
              {"builder": meshing.box_builder(50, 10, 10, origin=(50.0, 0.0, 0.0)), "size_mm": 5.0}]
    m = mesh_bodies(bodies)
    x = m.nodes[:, 0]
    fixed = np.flatnonzero(x < 1e-6)
    tip = np.flatnonzero(x > 100 - 1e-6)
    loads = {int(n): [0.0, -1000.0 / len(tip), 0.0] for n in tip}
    ties = [{"slave": surface_of(m, 1, lambda c: np.abs(c[:, 0] - 50) < 1e-6),
             "master": surface_of(m, 0, lambda c: np.abs(c[:, 0] - 50) < 1e-6), "tol": 0.1}]
    data = _run(m, [STEEL, STEEL], [{"boundary": [{"nodes": fixed, "dofs": [1, 2, 3]}],
                                      "cloads": loads, "first": 1.0, "max": 1.0}], cfg, ties=ties)
    disp = frd.displacement(data)
    measured = -float(np.mean([disp[int(n) + 1][1] for n in tip]))
    single = sl._cantilever(cfg)["measured"]
    return {"measured": measured, "reference": single, "unit": "mm",
            "elements": int(len(m.tets)),
            "extra": {"single_block_mm": round(single, 6),
                      "reference_note": "the same cantilever as one block, same 5 mm mesh"}}


HERTZ = {"R": 10.0, "W": 20.0, "H": 10.0, "t": 0.12, "delta": 0.03, "h": 0.06}


def _hertz_bodies():
    R, W, H, t, h = (HERTZ[k] for k in ("R", "W", "H", "t", "h"))

    def cylinder(gmsh):
        occ = gmsh.model.occ
        cyl = occ.addCylinder(0.0, R, 0.0, 0.0, 0.0, t, R)
        box = occ.addBox(0.0, 0.0, 0.0, R, R, t)
        occ.intersect([(3, cyl)], [(3, box)])
        occ.synchronize()

    refine = [{"point": np.array([0.0, 0.0, t / 2.0]), "size_mm": h, "radius_mm": 1.2}]
    return [{"builder": cylinder, "size_mm": 0.5, "refine": refine, "size_min_mm": h * 0.8},
            {"builder": meshing.box_builder(W, H, t, origin=(0.0, -H, 0.0)), "size_mm": 0.5,
             "refine": refine, "size_min_mm": h * 0.8}]


def _hertz(cfg):
    """Line contact of a cylinder on a flat, plane strain (Johnson, Contact Mechanics, 1985, 4.3).

    A quarter disc R 10 on a 20 x 10 block, 0.12 mm slab with uz = 0 everywhere (plane
    strain), symmetry x = 0. The top of the disc is pushed down by 0.03 mm; the force
    it took is read from the reactions and Hertz is evaluated at that force:
    b = sqrt(4 F' R / (pi E*)), p0 = 2 F' / (pi b), 1/E* = 2 (1 - nu^2) / E.
    """
    R, t, delta, h = HERTZ["R"], HERTZ["t"], HERTZ["delta"], HERTZ["h"]
    m = mesh_bodies(_hertz_bodies())
    xyz = m.nodes
    allnodes = np.arange(len(xyz))
    sym = np.flatnonzero(np.abs(xyz[:, 0]) < 1e-6)
    bottom = np.flatnonzero(np.abs(xyz[:, 1] + HERTZ["H"]) < 1e-6)
    top = np.flatnonzero(np.abs(xyz[:, 1] - R) < 1e-6)
    slave = surface_of(m, 0, lambda c: (np.linalg.norm(c[:, :2] - [0.0, R], axis=1) > R - 0.01)
                       & (np.abs(c[:, 0]) < 3.0) & (c[:, 1] < 0.6))
    master = surface_of(m, 1, lambda c: (np.abs(c[:, 1]) < 1e-6) & (c[:, 0] < 4.0))
    slope = PENALTY_FACTOR * STEEL["E_mpa"] / h
    steps = [{"boundary": [{"nodes": allnodes, "dofs": [3]}, {"nodes": sym, "dofs": [1]},
                           {"nodes": bottom, "dofs": [2]},
                           {"nodes": top, "dofs": [2], "value": -delta}],
              "first": 0.25, "max": 0.5, "increments": 40}]
    data = _run(m, [STEEL, STEEL], steps, cfg,
                contacts=[{"slave": slave, "master": master, "friction": 0.0, "slope": slope}])
    rf = frd.reactions(data)
    force_half = -sum(rf.get(int(n) + 1, (0, 0, 0))[1] for n in top)
    f_line = 2.0 * force_half / t
    estar = STEEL["E_mpa"] / (2.0 * (1.0 - STEEL["nu"] ** 2))
    b = math.sqrt(4.0 * f_line * R / (math.pi * estar))
    p0 = 2.0 * f_line / (math.pi * b)
    cp = contact_pressure(data)
    if not cp:
        raise ValueError("CalculiX wrote no contact pressure (CSTR)")
    p_max = max(cp.values())
    inside = [abs(xyz[n - 1][0]) for n, p in cp.items() if p > 0.01 * p_max]
    b_meas = max(inside) if inside else 0.0
    return {"measured": p_max, "reference": p0, "unit": "MPa", "elements": int(len(m.tets)),
            "also": abs(b_meas - b) <= 1.5 * h,
            "extra": {"line_load_n_mm": round(f_line, 3), "b_hertz_mm": round(b, 4),
                      "b_measured_mm": round(b_meas, 4),
                      "b_rule": "|b_measured - b| <= 1.5 element sizes (%.3f mm)" % (1.5 * h),
                      "contact_element_mm": h}}


BOLT = {"L": 40.0, "rb": 1.0, "hole": 2.0, "outer": 4.0, "cap": 3.0, "alpha": 12e-6, "dT": -200.0,
        "P_share": 0.5, "E_cap": 210000.0 * 100}


def _bolt_bodies():
    L, rb, hole, outer, cap = (BOLT[k] for k in ("L", "rb", "hole", "outer", "cap"))

    def tube(gmsh):
        occ = gmsh.model.occ
        o = occ.addBox(0.0, 0.0, 0.0, outer, outer, L)
        i = occ.addBox(0.0, 0.0, 0.0, hole, hole, L)
        occ.cut([(3, o)], [(3, i)])
        occ.synchronize()

    return [{"builder": meshing.box_builder(rb, rb, L), "size_mm": 0.5},
            {"builder": tube, "size_mm": 1.0},
            {"builder": meshing.box_builder(outer + 1, outer + 1, cap, origin=(0, 0, -cap)), "size_mm": 1.0},
            {"builder": meshing.box_builder(outer + 1, outer + 1, cap, origin=(0, 0, L)), "size_mm": 1.0}]


def _bolt(cfg):
    """Bolted joint (Shigley, Mechanical Engineering Design, 10th ed., 8-7): F_b = F_i + C P.

    Quarter model with symmetry x = 0 and y = 0: a 2 x 2 mm bolt shank (quarter 1 x 1)
    inside an 8 x 8 / 4 x 4 sleeve (the members), both 40 mm long, between two caps 100
    times stiffer than steel (Shigley's rigid heads). The bolt is tied to both caps; the
    sleeve only touches them (frictionless contact), so it can separate.
    The shank is slender (L/d = 20) because the tie holds its ends against the lateral
    thermal shrink: with L/d = 5 (first runs) that end restraint stiffened the bolt and
    the preload came out 4.8 % high while C P matched within 2 %.
    Step 1: the bolt is cooled by 200 C, the equivalent preload.
    Step 2: P = half the separation load F_i / (1 - C) pulls the top cap, so the members
    stay in contact (Shigley's relation holds only there).
    kb = E Ab / L, km = E Am / L, C = kb / (kb + km),
    F_i = alpha |dT| L kb km / (kb + km), F_b = F_i + C P.
    The preload alone is checked too, from a run with step 1 only (also within 3 %).
    """
    L, rb, hole, outer, cap = (BOLT[k] for k in ("L", "rb", "hole", "outer", "cap"))
    m = mesh_bodies(_bolt_bodies())
    xyz = m.nodes
    E = STEEL["E_mpa"]
    Ab, Am = rb * rb, outer * outer - hole * hole
    kb, km = E * Ab / L, E * Am / L
    C = kb / (kb + km)
    Fi = BOLT["alpha"] * abs(BOLT["dT"]) * L * kb * km / (kb + km)
    P = BOLT["P_share"] * Fi / (1.0 - C)
    reference = Fi + C * P

    on = lambda body, f: surface_of(m, body, f)
    ties = [{"slave": on(0, lambda c: np.abs(c[:, 2]) < 1e-6), "master": on(2, lambda c: (np.abs(c[:, 2]) < 1e-6) & (c[:, 0] < rb + 1.0) & (c[:, 1] < rb + 1.0)), "tol": 0.05},
            {"slave": on(0, lambda c: np.abs(c[:, 2] - L) < 1e-6), "master": on(3, lambda c: (np.abs(c[:, 2] - L) < 1e-6) & (c[:, 0] < rb + 1.0) & (c[:, 1] < rb + 1.0)), "tol": 0.05}]
    slope = PENALTY_FACTOR * E / 1.0
    ring = lambda c: (c[:, 0] > hole - 0.5) | (c[:, 1] > hole - 0.5)
    contacts = [{"slave": on(1, lambda c: np.abs(c[:, 2]) < 1e-6), "master": on(2, lambda c: (np.abs(c[:, 2]) < 1e-6) & ring(c)), "friction": 0.0, "slope": slope},
                {"slave": on(1, lambda c: np.abs(c[:, 2] - L) < 1e-6), "master": on(3, lambda c: (np.abs(c[:, 2] - L) < 1e-6) & ring(c)), "friction": 0.0, "slope": slope}]
    sym_x = np.flatnonzero(np.abs(xyz[:, 0]) < 1e-6)
    sym_y = np.flatnonzero(np.abs(xyz[:, 1]) < 1e-6)
    base = np.flatnonzero(np.abs(xyz[:, 2] + cap) < 1e-6)
    top = np.flatnonzero(np.abs(xyz[:, 2] - (L + cap)) < 1e-6)
    bolt_nodes = body_nodes(m, 0)
    temps = {int(n): 0.0 for n in range(len(xyz))}
    for n in bolt_nodes:
        temps[int(n)] = BOLT["dT"]
    bc = [{"nodes": sym_x, "dofs": [1]}, {"nodes": sym_y, "dofs": [2]}, {"nodes": base, "dofs": [3]}]
    pull = {int(n): [0.0, 0.0, P / len(top)] for n in top}
    mats = [dict(STEEL, alpha_per_k=BOLT["alpha"]), STEEL,
            {"E_mpa": BOLT["E_cap"], "nu": 0.3}, {"E_mpa": BOLT["E_cap"], "nu": 0.3}]
    steps = [{"boundary": bc, "temperatures": temps, "reference_c": 0.0, "first": 0.2, "max": 0.5},
             {"boundary": bc, "cloads": pull, "temperatures": temps, "first": 0.2, "max": 0.5}]
    mid = [int(n) + 1 for n in bolt_nodes if abs(xyz[n][2] - L / 2) < 4.0]

    def bolt_force(data):
        stress = frd.stress(data)
        return float(np.mean([stress[n][2] for n in mid if n in stress])) * Ab

    preload = bolt_force(_run(m, mats, steps[:1], cfg, ties=ties, contacts=contacts))
    data = _run(m, mats, steps, cfg, ties=ties, contacts=contacts)
    measured = bolt_force(data)
    szz = measured / Ab
    return {"measured": measured, "reference": reference, "unit": "N", "elements": int(len(m.tets)),
            "also": abs(preload - Fi) / Fi <= 0.03,
            "extra": {"C": round(C, 5), "F_i_n": round(Fi, 3), "F_i_measured_n": round(preload, 3),
                      "P_quarter_n": round(P, 3),
                      "bolt_mean_szz_mpa": round(szz, 4),
                      "separation_load_n": round(Fi / (1.0 - C), 3)}}


def _unsupported(cfg):
    """Wrong case on purpose: a block resting on a block, frictionless, pushed sideways.

    Nothing holds the upper block in x, so the system is singular. The gate passes
    only if CalculiX stops and the stop is classified, never if a number comes out.
    """
    bodies = [{"builder": meshing.box_builder(10, 10, 10), "size_mm": 5.0},
              {"builder": meshing.box_builder(10, 10, 10, origin=(0, 0, 10)), "size_mm": 5.0}]
    m = mesh_bodies(bodies)
    xyz = m.nodes
    base = np.flatnonzero(xyz[:, 2] < 1e-6)
    top = np.flatnonzero(xyz[:, 2] > 20 - 1e-6)
    contacts = [{"slave": surface_of(m, 1, lambda c: np.abs(c[:, 2] - 10) < 1e-6),
                 "master": surface_of(m, 0, lambda c: np.abs(c[:, 2] - 10) < 1e-6),
                 "friction": 0.0, "slope": PENALTY_FACTOR * STEEL["E_mpa"] / 5.0}]
    steps = [{"boundary": [{"nodes": base, "dofs": [1, 2, 3]}],
              "cloads": {int(n): [100.0 / len(top), 0.0, -100.0 / len(top)] for n in top},
              "increments": 15}]
    try:
        _run(m, [STEEL, STEEL], steps, cfg, contacts=contacts)
    except SolverStopped as ex:
        return {"measured": 1.0, "reference": 1.0, "unit": "stopped",
                "extra": {"kind": ex.kind, "message": str(ex)[:300]}}
    return {"measured": 0.0, "reference": 1.0, "unit": "stopped",
            "extra": {"kind": None, "message": "CalculiX returned numbers for an unsupported body"}}


BENCHMARKS = (
    ("tie_two_blocks", _tie_blocks, 1.0,
     "two 50 mm blocks tied at x = 50, 1000 N tip load: same deflection as one block"),
    ("hertz_line_contact", _hertz, 10.0,
     "cylinder R 50 on a flat, plane strain: peak contact pressure p0 and half-width b (Johnson 4.3)"),
    ("bolted_joint", _bolt, 3.0,
     "slender bolt in a sleeve between rigid caps, preload then P: F_b = F_i + C P (Shigley 8-7)"),
    ("wrong_case_unsupported", _unsupported, 0.0,
     "frictionless block pushed sideways with nothing holding it: CalculiX must stop"),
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
                    passed = error <= tolerance and r.get("also", True) is not False
                    case = {"name": name, "description": description,
                            "reference": round(r["reference"], 6), "measured": round(r["measured"], 6),
                            "unit": r["unit"], "error_pct": round(error, 3), "tolerance_pct": tolerance,
                            "passed": bool(passed), "elements": r.get("elements"),
                            "seconds": round(time.time() - started, 2)}
                    if "extra" in r:
                        case["extra"] = r["extra"]
                    cases.append(case)
                except Exception as ex:
                    cases.append({"name": name, "description": description, "passed": False,
                                  "tolerance_pct": tolerance,
                                  "error": "%s: %s" % (type(ex).__name__, ex),
                                  "seconds": round(time.time() - started, 2)})
            _gate_cache = {"validated": all(c["passed"] for c in cases), "benchmarks": cases}
            _gate_cache["reason"] = "" if _gate_cache["validated"] else \
                "benchmark gate failed: " + ", ".join(c["name"] for c in cases if not c["passed"])
        return _gate_cache


# -- requests ---------------------------------------------------------------
def _body(item, k):
    if not isinstance(item, dict):
        raise ValueError("each body must be an object")
    material = sl._material(item.get("material"))
    if item.get("box_mm"):
        dims = [float(v) for v in item["box_mm"]]
        origin = [float(v) for v in (item.get("origin_mm") or [0, 0, 0])]
        if len(dims) != 3 or min(dims) <= 0 or len(origin) != 3:
            raise ValueError("body %d: box_mm [l, w, h] and origin_mm [x, y, z]" % k)
        builder = meshing.box_builder(*dims, origin=tuple(origin))
    elif item.get("step_b64"):
        builder = ("step_b64", item["step_b64"])
    else:
        raise ValueError("body %d needs box_mm (with origin_mm) or step_b64" % k)
    size = float(item.get("size_mm") or 0)
    if size <= 0:
        raise ValueError("body %d needs size_mm" % k)
    return {"builder": builder, "size_mm": size, "material": material}


def run(payload, cfg):
    """Bodies joined by ties and contacts; constraints and loads picked by face.

    {"bodies": [{box_mm, origin_mm, material, size_mm}, ...],
     "joins": [{"bodies": [0, 1], "type": "tie" | "contact", "friction": 0.2}],
     "constraints": [{"body": 0, "face": {point, normal}, "dofs": [1, 2, 3]}],
     "loads": [{"body": 1, "face": {point, normal}, "force_n": [fx, fy, fz]}]}
    """
    gate = _gate(cfg)
    bodies_raw = payload.get("bodies")
    if not isinstance(bodies_raw, list) or len(bodies_raw) < 2:
        raise ValueError("bodies must list at least two parts")
    bodies = [_body(item, k) for k, item in enumerate(bodies_raw)]
    joins = payload.get("joins")
    if not isinstance(joins, list) or not joins:
        raise ValueError("joins must say how the bodies meet: tie or contact")
    if not gate.get("validated"):
        return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                "reason": "the joint benchmark gate has not passed on this worker: "
                          + (gate.get("reason") or "not run"),
                "benchmarks": gate.get("benchmarks", [])}
    workdir = tempfile.mkdtemp(prefix="idris-joint-")
    try:
        for k, b in enumerate(bodies):
            if isinstance(b["builder"], tuple):
                b["builder"] = meshing.write_geometry_file({"step_b64": b["builder"][1]},
                                                           tempfile.mkdtemp(dir=workdir))
        m = mesh_bodies(bodies)
        ties, contacts = [], []
        for j in joins:
            a, c = [int(v) for v in j.get("bodies", [])]
            tol = float(j.get("tol_mm") or 0.05)
            sa, sc = interface(m, a, c, tol)
            if len(sa) == 0 or len(sc) == 0:
                raise ValueError("bodies %d and %d do not touch within %.3g mm" % (a, c, tol))
            if j.get("type") == "tie":
                ties.append({"slave": sc, "master": sa, "tol": max(tol * 2, 0.05)})
            elif j.get("type") == "contact":
                h = min(bodies[a]["size_mm"], bodies[c]["size_mm"])
                E = min(bodies[a]["material"]["E_mpa"], bodies[c]["material"]["E_mpa"])
                contacts.append({"slave": sc, "master": sa, "friction": float(j.get("friction") or 0.0),
                                 "slope": PENALTY_FACTOR * E / h})
            else:
                raise ValueError("join type must be tie or contact")
        boundary, cloads = [], {}
        for item in payload.get("constraints") or []:
            sel = m.select_face(item["face"])
            nodes = [n for n in sel.nodes if n in set(body_nodes(m, int(item.get("body", 0))))]
            boundary.append({"nodes": np.array(nodes), "dofs": sorted({int(d) for d in item.get("dofs", [1, 2, 3])})})
        if not boundary:
            raise ValueError("constraints are required")
        for item in payload.get("loads") or []:
            sel = m.select_face(item["face"])
            force = [float(v) for v in item["force_n"]]
            for n in sel.nodes:
                cloads[int(n)] = [cloads.get(int(n), [0, 0, 0])[i] + force[i] / len(sel.nodes) for i in range(3)]
        try:
            data = _run(m, [b["material"] for b in bodies], [{"boundary": boundary, "cloads": cloads}],
                        cfg, ties=ties, contacts=contacts)
        except SolverStopped as ex:
            reason = {"singular": "a body is not held: CalculiX found the system singular "
                                  "(add a support or friction)",
                      "not_converged": "the contact did not converge",
                      }.get(ex.kind, "CalculiX stopped")
            return {"ok": False, "analysis": ANALYSIS, "verdict": "not_checked",
                    "reason": "%s: %s" % (reason, ex), "stop": ex.kind}
        stress = frd.stress(data)
        disp = frd.displacement(data)
        vm = {n: frd.von_mises(v) for n, v in stress.items()}
        per_body = []
        for k, b in enumerate(bodies):
            ids = [int(n) + 1 for n in body_nodes(m, k)]
            peak = max((vm.get(n, 0.0) for n in ids), default=0.0)
            y = b["material"].get("yield_mpa")
            per_body.append({"body": k, "max_von_mises_mpa": round(peak, 4),
                             "max_disp_mm": round(max((float(np.linalg.norm(disp.get(n, (0, 0, 0)))) for n in ids), default=0.0), 6),
                             "safety_factor": round(y / peak, 3) if y and peak > 0 else None})
        cp = contact_pressure(data)
        return {"ok": True, "analysis": ANALYSIS, "bodies": per_body,
                "max_contact_pressure_mpa": round(max(cp.values()), 4) if cp else None,
                "mesh": {"elements": int(len(m.tets)), "nodes": int(len(m.nodes))},
                "not_checked": ["mesh convergence of the contact pressure (one mesh)",
                                "bolt thread and head stress (use the VDI 2230 check)",
                                "fatigue of the joint", "plasticity at the contact"],
                "solver": {"ccx": capabilities.tool_version("ccx", "-v")}}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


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
