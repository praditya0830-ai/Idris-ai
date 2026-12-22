"""Manufacturability of a free-form part, measured from its mesh (v0.39, DFM for any part).

The rules live in `physics/dfm_rules.py` and carry a source per number. What that module cannot do is see the
geometry: it reads a parameter list. Here the geometry is read instead, so the same rules can be applied to a
part nobody parametrised:

    wall thickness   ray cast from the surface along its inward normal to the first OTHER triangle it meets
                     (Moller-Trumbore, accelerated by a uniform triangle grid)
    overhang         FDM faces whose normal is more than `overhang_deg` off the build direction
    draft            cast faces whose normal is almost perpendicular to the pull direction
    holes            diameters declared by the caller, checked against the DIN 338 / ISO 235 drill series
    undercuts        P1a: faces that look away from the tool axis, and faces with material directly above them
                     (a ray along the axis hits the part again); the face on the table is the setup face
    inside corner    P1a: concave folds (two triangles folding toward each other). A fold of 45 deg or more in a
                     single crease is a sharp corner, measured as R0; a smaller fold is a rounded or faceted
                     corner whose radius cannot be separated from the facet size, so no radius is claimed

Every number below is measured, and every limit comes from `dfm_rules` with its source and source status. A
measurement has a resolution: it is reported next to the number, never hidden. The exact cast is read to the
mesh's own accuracy; when a mesh is too large for it, the voxel fallback reports the cell it used, and a check
whose limit is finer than a quarter of that cell is `not_checked`, not a pass. A check that needs more than the
mesh (the depth-to-radius ratio of a pocket, which needs the pocket recognised) stays `not_checked` with the
reason -- never a pass.

v0.39.1: the grid edge used to come from the SHORTEST SIDE OF THE BOUNDING BOX (`size.min()/8`), which is not a
wall; an 80 x 60 x 60 bracket was measured with a 7.5 mm cell, coarser than the 5 mm wall it was asked about.
The measurement no longer goes through a grid at all.
"""
from __future__ import annotations

import numpy as np

from . import dfm_rules
from . import shop_profile
from .part_fea import mesh_volume, triangles_from_input, voxelize

MAX_SAMPLES = 4000
MAX_STEPS = 260                  # voxel fallback only
VOXEL_TARGET = 2_000_000         # voxels in the fallback grid
VOXEL_AXIS_CELLS = 400           # fallback cell = diagonal / 400, coarsened to stay inside the voxel budget
EXACT_MAX_TRIANGLES = 150_000    # above this the exact cast is slower than the request budget allows
GRID_ENTRY_BUDGET = 2_000_000    # triangle -> cell entries in the acceleration grid
MIN_RESOLUTION_MM = 1e-4         # smallest resolution reported; below this the mesh itself is the limit
BUILD_DIR = (0.0, 0.0, 1.0)


def _unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def _normals_areas(tri):
    """Valid triangles, their outward normals and areas (degenerate triangles dropped)."""
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1)
    keep = ln > 1e-12
    tri, n, ln = tri[keep], n[keep], ln[keep]
    return tri, n / ln[:, None], 0.5 * ln


class _TriGrid:
    """Uniform grid of triangle bounding boxes, for exact ray casting in numpy.

    Built once per mesh. Every triangle is registered in each cell its bounding box touches; asking a cell for
    its triangles is one binary search, so a ray can be marched cell by cell without a Python object per triangle.
    """

    def __init__(self, tri):
        self.tri = tri
        pts = tri.reshape(-1, 3)
        self.lo, self.hi = pts.min(0), pts.max(0)
        ext = np.maximum(self.hi - self.lo, 1e-9)
        n = max(1, int(round((len(tri) / 6.0) ** (1.0 / 3.0))))
        h = float(ext.max()) / n
        for _ in range(24):
            self.shape = np.maximum(1, np.ceil(ext / h).astype(int))
            i0 = np.clip(np.floor((tri.min(1) - self.lo) / h).astype(int), 0, self.shape - 1)
            i1 = np.clip(np.floor((tri.max(1) - self.lo) / h).astype(int), 0, self.shape - 1)
            span = i1 - i0 + 1
            total = int(np.prod(span, axis=1).sum())
            if total <= GRID_ENTRY_BUDGET:
                break
            h *= 1.5
        self.h = h
        per = np.prod(span, axis=1)
        start = np.cumsum(per) - per
        tid = np.repeat(np.arange(len(tri)), per)
        off = np.arange(total) - np.repeat(start, per)
        sy = span[tid, 1].astype(np.int64)
        sz = span[tid, 2].astype(np.int64)
        di = off // (sy * sz)
        rem = off - di * sy * sz
        dj = rem // sz
        dk = rem - dj * sz
        ii = i0[tid, 0] + di
        jj = i0[tid, 1] + dj
        kk = i0[tid, 2] + dk
        key = (ii * self.shape[1] + jj) * self.shape[2] + kk
        order = np.argsort(key, kind="stable")
        self.keys = key[order]
        self.tids = tid[order]

    def cell(self, i, j, k):
        key = (i * self.shape[1] + j) * self.shape[2] + k
        a = int(np.searchsorted(self.keys, key, "left"))
        b = int(np.searchsorted(self.keys, key, "right"))
        return self.tids[a:b] if b > a else None

    def first_hit(self, o, d, t_max, t_min):
        """Distance from `o` along `d` to the nearest triangle, or None if the ray leaves the grid first."""
        d_safe = np.where(np.abs(d) < 1e-12, 1e-12, d)      # keeps the slab test finite for an axis-parallel ray
        ta, tb = (self.lo - o) / d_safe, (self.hi - o) / d_safe
        t_enter = max(float(np.max(np.minimum(ta, tb))), 0.0)
        t_exit = min(float(np.min(np.maximum(ta, tb))), float(t_max))
        if t_enter > t_exit:
            return None
        cell = np.clip(np.floor((o + d * t_enter - self.lo) / self.h).astype(int), 0, self.shape - 1)
        step = np.where(np.abs(d) < 1e-12, 0, np.where(d > 0, 1, -1)).astype(int)
        edge = self.lo + (cell + (step > 0)) * self.h
        with np.errstate(divide="ignore", invalid="ignore"):
            t_next = np.where(step != 0, (edge - o) / d_safe, np.inf)
            t_delta = np.where(step != 0, self.h / np.abs(d_safe), np.inf)
        t_cell = t_enter
        while True:
            cand = self.cell(int(cell[0]), int(cell[1]), int(cell[2]))
            t_stop = min(float(np.min(t_next)), t_exit)
            if cand is not None:
                a, b, c = self.tri[cand, 0], self.tri[cand, 1], self.tri[cand, 2]
                t, hit = _ray_tri(o, d, a, b, c, max(t_cell, t_min))
                # a triangle registered in this cell may reach into a later one: only a hit inside this cell counts
                hit &= t <= t_stop + 1e-12 * max(1.0, abs(t_stop))
                if hit.any():
                    return float(t[hit].min())
            k = int(np.argmin(t_next))
            if t_next[k] > t_exit:
                return None
            cell[k] += step[k]
            if cell[k] < 0 or cell[k] >= self.shape[k]:
                return None
            t_cell = float(t_next[k])
            t_next[k] += t_delta[k]


def _ray_tri(o, d, a, b, c, t_min):
    """Moller-Trumbore, vectorised over triangles. -> (t, hit)."""
    e1 = b - a
    e2 = c - a
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = o - a
    u = np.einsum("ij,ij->i", tv, p) * inv
    q = np.cross(tv, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0) & (t > t_min)
    return t, hit


def _exact_wall(tri, cen, d):
    """Exact ray cast from each sample into the material. -> (t, measured, resolution_mm)."""
    diag = float(np.linalg.norm(tri.reshape(-1, 3).max(0) - tri.reshape(-1, 3).min(0)))
    eps = max(diag * 1e-9, 1e-9)                       # step off the triangle we start on
    o = cen + d * eps
    grid = _TriGrid(tri)
    t = np.full(len(o), np.inf)
    for i in range(len(o)):
        hit = grid.first_hit(o[i], d[i], diag, eps)
        if hit is not None:
            t[i] = hit
    return t, np.isfinite(t), max(eps, MIN_RESOLUTION_MM)


def _voxel_wall(tri, cen, d):
    """Fallback for a mesh too large for the exact cast: march the ray through a voxel grid.

    -> (t, measured, resolution_mm). The cell is diagonal / 400 (coarsened to fit the voxel budget), never a
    fraction of the bounding box's shortest side.
    """
    lo, hi = tri.reshape(-1, 3).min(0), tri.reshape(-1, 3).max(0)
    size = np.maximum(hi - lo, 1e-6)
    diag = float(np.linalg.norm(size))
    h = max(diag / VOXEL_AXIS_CELLS, 0.02)
    for _ in range(40):
        n = np.ceil(size / h).astype(int)
        if float(np.prod(n)) <= VOXEL_TARGET:
            break
        h *= 1.3
    filled, origin = voxelize(tri, h)
    shape = np.array(filled.shape)

    def occ(p):
        ij = np.floor((p - origin) / h).astype(int)
        ok = np.all((ij >= 0) & (ij < shape), axis=1)
        out = np.zeros(len(p), bool)
        out[ok] = filled[ij[ok, 0], ij[ok, 1], ij[ok, 2]]
        return out, ok

    d = d.copy()
    p = cen + d * (0.5 * h)
    inside, okg = occ(p)
    wrong = okg & ~inside                            # triangles wound the other way: flip, do not drop
    d[wrong] *= -1
    p[wrong] = cen[wrong] + d[wrong] * (0.5 * h)
    inside, okg = occ(p)
    alive = inside & okg
    t = np.full(len(p), 0.5 * h)
    for _ in range(MAX_STEPS):
        if not alive.any():
            break
        p[alive] += d[alive] * h
        inp, ok = occ(p)
        t[alive] += h
        alive &= inp & ok
    measured = np.isfinite(t) & (t < 0.5 * h + MAX_STEPS * h)
    return t, measured, float(h)


def wall_thickness(tri, max_samples: int = MAX_SAMPLES, method: str | None = None) -> tuple:
    """Local wall thickness: from the surface inward to the first other surface of the part.

    `method` is "exact" (ray-triangle, the default) or "voxel" (the fallback, automatically used above
    EXACT_MAX_TRIANGLES). The exact value is as accurate as the mesh; the voxel value is quantised by the cell
    it reports as `resolution_mm`.
    """
    tri, nrm, area = _normals_areas(tri)
    if not len(tri):
        raise ValueError("the mesh has no usable triangle")
    # a consistently wound mesh has outward normals; a mesh wound the other way would send every ray outward
    signed = float(np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6.0)
    if signed < 0:
        nrm = -nrm
    s = len(tri)
    # sample by AREA, with replacement: a big flat face must weigh more than a small triangle on a chamfer.
    # Uniform-per-triangle sampling would report the thin direction of a plate as its long one.
    rng = np.random.default_rng(0)
    pick = rng.choice(s, size=max_samples, replace=True, p=area / area.sum())
    cen = tri[pick].mean(1)
    d = -nrm[pick]
    use = method or ("voxel" if s > EXACT_MAX_TRIANGLES else "exact")
    if use == "voxel":
        t, measured, h = _voxel_wall(tri, cen, d)
        how = (f"voxel fallback: ray cast through a voxel grid of {h:g} mm cells; each value is quantised by "
               f"resolution_mm (+/- one cell)")
    else:
        t, measured, h = _exact_wall(tri, cen, d)
        how = ("exact ray-triangle intersection (Moller-Trumbore) from the surface along its inward normal, "
               "accelerated by a uniform triangle grid; the value is as accurate as the mesh")
    vals = t[measured]
    cap = float(np.linalg.norm(tri.reshape(-1, 3).max(0) - tri.reshape(-1, 3).min(0)))
    out = {
        "method": how,
        "method_id": "exact-ray-triangle" if use == "exact" else "voxel-fallback",
        "resolution_mm": round(float(h), 6),
        "samples": int(len(vals)),
        "samples_total": int(len(pick)),
        "unresolved": int((~measured).sum()),
        "min_mm": round(float(vals.min()), 3) if len(vals) else None,
        "p5_mm": round(float(np.percentile(vals, 5)), 3) if len(vals) else None,
        "median_mm": round(float(np.median(vals)), 3) if len(vals) else None,
        "p25_mm": round(float(np.percentile(vals, 25)), 3) if len(vals) else None,
        "p75_mm": round(float(np.percentile(vals, 75)), 3) if len(vals) else None,
        "max_mm": round(float(vals.max()), 3) if len(vals) else None,
        "at_least_mm": round(float(0.5 * h + MAX_STEPS * h), 3) if use == "voxel" else None,
    }
    return out, tri[pick], t, measured, h


def overhang(tri, build=(0, 0, 1), overhang_deg: float = 45.0) -> dict:
    """FDM overhang: faces that lean under the build direction by more than `overhang_deg`."""
    tri, nrm, area = _normals_areas(tri)
    b = _unit(build)
    with np.errstate(invalid="ignore"):
        ang = np.degrees(np.arccos(np.clip(-nrm @ b, -1.0, 1.0)))   # 0 deg = facing straight down
    bad = ang < float(overhang_deg)
    # Manual test 21 Dec 2026: a T bracket printed upright counted the face resting on the build plate (400 mm2 of
    # 2400) as overhang. A down-facing triangle that lies on the lowest level along the build direction sits on the
    # plate and needs no support.
    h = tri @ b                                      # height of each vertex along the build direction
    lo = float(h.min()) if h.size else 0.0
    on_plate = np.all(np.abs(h - lo) <= 1e-6 * max(1.0, float(np.ptp(h)) if h.size else 1.0), axis=1)
    bad = bad & ~on_plate
    tot = float(area.sum()) or 1.0
    return {"build_direction": [round(float(x), 3) for x in b],
            "threshold_deg": float(overhang_deg),
            "area_mm2": round(float(area[bad].sum()), 2),
            "area_fraction": round(float(area[bad].sum()) / tot, 4),
            "faces": int(bad.sum()),
            "worst_deg": round(float(ang.min()), 2) if len(ang) else None}


def draft(tri, pull=(0, 0, 1), draft_deg: float = 1.0) -> dict:
    """Cast: faces whose normal is within `draft_deg` of perpendicular to the pull direction will rub."""
    tri, nrm, area = _normals_areas(tri)
    p = _unit(pull)
    with np.errstate(invalid="ignore"):
        tilt = np.degrees(np.arcsin(np.clip(np.abs(nrm @ p), -1.0, 1.0)))   # 0 deg = a wall parallel to the pull
    bad = tilt < float(draft_deg)
    tot = float(area.sum()) or 1.0
    return {"pull_direction": [round(float(x), 3) for x in p],
            "draft_deg": float(draft_deg),
            "area_mm2": round(float(area[bad].sum()), 2),
            "area_fraction": round(float(area[bad].sum()) / tot, 4),
            "faces": int(bad.sum())}


# ---------------------------------------------------------------- P1a (13 Dec 2026): the CNC checks the mesh can answer
# Two of the four CNC questions `dfm_rules` lists as "needs the solid" are measurable from the triangle mesh and
# are measured here, not guessed:
#
#   undercuts / 3-axis tool access
#       In a 3-axis setup the tool axis is fixed, so a surface can be cut only when the tool reaches it along that
#       axis. Two things block it: the surface faces AWAY from the axis (a downward face has to be cut from below),
#       or material stands directly above the surface (a ray along the axis hits the part again). Both are
#       measured; the face that rests on the table is the setup face and is exempt.
#   inside corner radius
#       A concave fold is a real measurement: two triangles that share an edge and fold toward each other. A fold
#       of 60 deg or more in a single crease means a sharp corner with no radius, which no round cutter can leave
#       (it always leaves at least its own radius). A smaller fold means the corner is already rounded or faceted,
#       and then the radius CANNOT be separated from the facet size at the mesh's own tolerance -- so it is
#       `not_checked`, not invented.
#
# Not measured, and said so: the depth-to-radius ratio of a pocket. It needs the pocket recognised (a floor and the
# opening above it), which a triangle soup does not identify reliably; a depth guessed from a bounding box would be
# a number nobody can check.
UNDERCUT_EPS = 0.02               # ~1.1 deg off the axis: a face this close to perpendicular still cuts
# The six directions a 3-axis mill can approach a part from (three flips of the part, each way). A surface is a TRUE
# undercut only when none of them reaches it; a surface one of them reaches needs another setup, not a redesign.
TOOL_AXES = ((0.0, 0.0, 1.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0))
AXIS_NAMES = {(0.0, 0.0, 1.0): "+Z", (0.0, 0.0, -1.0): "-Z", (0.0, 1.0, 0.0): "+Y", (0.0, -1.0, 0.0): "-Y",
              (1.0, 0.0, 0.0): "+X", (-1.0, 0.0, 0.0): "-X"}
REACH_RATIO_MAX = 4.0             # depth / cutter diameter: a standard end mill cuts cleanly to about 4xD
REACH_SOURCE = ("Shop practice for a standard (square) end mill: a pocket or step up to about 4 x the cutter "
                "diameter is cut at normal feeds; past 4-5 x the tool deflects and needs a long-reach or necked "
                "cutter. Published machining design guides state the same 4x limit (SSG Manufacturing CNC design "
                "guide: depth-to-diameter 'usual <= 4'; NexGen Tooling end-mill selection guideline: beyond 4 x "
                "diameter a necked tool is used). A workshop guideline, not a clause in a standard, so it warns "
                "and does not fail a part.")
UNDERCUT_FRACTION_FAIL = 0.001    # 0.1 % of the surface: one stray facet is not a red part
SHARP_FOLD_DEG = 60.0             # a single crease this deep is a sharp corner; a 45 deg chamfer is not
WINDING_TOL = 0.01                # more than 1 % of the edges traversed the same way by both faces = not wound
TOOL_ACCESS_SOURCE = ("Geometric definition of a 3-axis setup, read from the mesh: the tool axis is fixed, so a "
                      "surface can be cut only if the tool reaches it along that axis. A face that looks away from "
                      "the axis (a downward face) has to be cut from the other side, and a face with material "
                      "directly above it is blocked by that material. Both are undercuts for this setup; the face "
                      "that rests on the table is the setup face and is not counted.")


def winding(tri) -> dict:
    """Is the mesh wound consistently? Two faces that share an edge must traverse it in opposite directions.

    Without that, a normal does not say which side the material is on, and neither an undercut nor a concave fold
    can be decided; the caller then says `not_checked` instead of judging.
    """
    tri, _nrm, _area = _normals_areas(tri)
    F, _P = _welded(tri)
    a = F[:, [0, 1, 2]].ravel()
    b = F[:, [1, 2, 0]].ravel()
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    order = np.lexsort((hi, lo))
    lo, hi, a, b = lo[order], hi[order], a[order], b[order]
    same = (lo[1:] == lo[:-1]) & (hi[1:] == hi[:-1])
    forward = a < b
    return {"shared_edges": int(same.sum()),
            "same_direction": int((same & (forward[1:] == forward[:-1])).sum())}


def _outward(tri, nrm):
    """Flip the normals when the mesh is wound the other way (the same test `wall_thickness` uses)."""
    signed = float(np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6.0)
    return -nrm if signed < 0 else nrm


def tool_access(tri, axis=(0, 0, 1), max_rays: int = 8000) -> dict:
    """Undercuts for a fixed tool axis: faces that look away from it, and faces it cannot see.

    -> area, fraction of the surface, face count, and the worst blocked distance. Every triangle is tested when the
    mesh is small enough; above `max_rays` an area-weighted sample is tested and its size is reported.
    """
    tri, nrm, area = _normals_areas(tri)
    if not len(tri):
        raise ValueError("the mesh has no usable triangle")
    nrm = _outward(tri, nrm)
    b = _unit(axis)
    pts = tri.reshape(-1, 3)
    lo, hi = pts.min(0), pts.max(0)
    diag = float(np.linalg.norm(hi - lo))
    eps = max(diag * 1e-6, 1e-6)
    cen = tri.mean(1)
    along = pts @ b
    t_min = float(along.min())
    base = (cen @ b) <= t_min + max(diag * 1e-6, 1e-6)          # the setup face: it rests on the table
    down = (nrm @ b) < -UNDERCUT_EPS
    if len(tri) > max_rays:
        rng = np.random.default_rng(0)
        pick = rng.choice(len(tri), size=max_rays, replace=False, p=area / area.sum())
    else:
        pick = np.arange(len(tri))
    grid = _TriGrid(tri)
    blocked = np.zeros(len(pick), bool)
    depth = np.zeros(len(pick))
    for k, i in enumerate(pick):
        if base[i]:
            continue
        o = cen[i] + nrm[i] * eps
        hit = grid.first_hit(o, b, diag, eps)
        if hit is not None:
            blocked[k] = True
            depth[k] = float(hit)
    away = down[pick] & ~base[pick]
    bad = away | blocked
    w = area[pick]
    tot = float(w.sum()) or 1.0
    worst = pick[int(np.argmax(depth))] if blocked.any() else (pick[int(np.argmax(away))] if away.any() else None)
    return {"axis": [round(float(x), 3) for x in b],
            "setup_face_excluded": bool(base.any()),
            "area_mm2": round(float(w[bad].sum()), 2),
            "fraction": round(float(w[bad].sum()) / tot, 5),
            "faces": int(bad.sum()),
            "faces_facing_away": int(away.sum()),
            "faces_blocked": int(blocked.sum()),
            "samples": int(len(pick)),
            "worst_blocked_mm": round(float(depth.max()), 3) if blocked.any() else None,
            "at": [round(float(x), 2) for x in cen[worst]] if worst is not None else None,
            "method": ("every triangle tested" if len(pick) == len(tri) else
                       f"area-weighted sample of {len(pick)} of {len(tri)} triangles")}


def pocket_reach(tri, axis=(0, 0, 1), max_rays: int = 8000) -> dict:
    """How deep the tool must reach: the deepest surface a cutter can see from above, measured down from the
    highest point of the part.

    An up-facing triangle is a surface a tool reaches from above; a ray cast down onto it gives the distance from
    the top of the part to that surface. A plate has nothing below its top face and reports no depth. This is a
    reach measurement, not feature recognition: it does not name the pocket, it measures how far the cutter goes.
    """
    tri, nrm, area = _normals_areas(tri)
    if not len(tri):
        raise ValueError("the mesh has no usable triangle")
    nrm = _outward(tri, nrm)
    b = _unit(axis)
    pts = tri.reshape(-1, 3)
    lo, hi = pts.min(0), pts.max(0)
    diag = float(np.linalg.norm(hi - lo))
    eps = max(diag * 1e-6, 1e-6)
    along = pts @ b
    top = float(along.max())
    cen = tri.mean(1)
    gap = max(diag * 1e-3, 0.01)
    # a surface ON the top plane is the top face itself: it is where the tool starts, not how far it must reach
    up = ((nrm @ b) > 0.9) & ((cen @ b) < top - max(2 * gap, 1e-3))
    idx = np.flatnonzero(up)
    if not len(idx):
        return {"depth_mm": 0.0, "faces": 0, "samples": 0, "at": None,
                "method": "the only surfaces that face the tool axis are on the top plane, so there is no "
                          "reach to measure"}
    if len(idx) > max_rays:
        rng = np.random.default_rng(0)
        pick = rng.choice(idx, size=max_rays, replace=False, p=area[idx] / area[idx].sum())
    else:
        pick = idx
    grid = _TriGrid(tri)
    # start the ray clear above the highest point, so the first triangle it meets is the surface a tool would
    # touch first on its way down at that (x, y)
    depths = np.zeros(len(pick))
    for k, i in enumerate(pick):
        o = cen[i] + b * (top - float(cen[i] @ b) + gap)
        hit = grid.first_hit(o, -b, (top - float(along.min())) + 2 * gap, 0.5 * gap)
        depths[k] = float(hit) - gap if hit is not None else 0.0
    deep = depths > max(2 * gap, 1e-3)
    if not deep.any():
        return {"depth_mm": 0.0, "faces": int(up.sum()), "samples": int(len(pick)), "at": None,
                "method": "every surface a tool can see from above is the top face itself"}
    worst = int(np.argmax(depths))
    return {"depth_mm": round(float(depths.max()), 3), "faces": int(up.sum()), "samples": int(len(pick)),
            "at": [round(float(x), 2) for x in cen[pick[worst]]],
            "method": ("every up-facing triangle ray-cast down from the top of the part" if len(pick) == len(idx)
                       else f"area-weighted sample of {len(pick)} of {len(idx)} up-facing triangles")}


def tool_access6(tri, axes=TOOL_AXES, max_rays: int = 1500) -> dict:
    """Tool access from all six directions: the true undercuts, and how many setups the part needs.

    A face is reachable from an axis when it does not look away from that axis and a ray from it along the axis
    leaves the part. A face no axis reaches is an undercut a mill cannot make from any side. The setups are the
    fewest of the six axes that reach every face (greedy: the axis that reaches the most first).
    """
    tri, nrm, area = _normals_areas(tri)
    if not len(tri):
        raise ValueError("the mesh has no usable triangle")
    nrm = _outward(tri, nrm)
    pts = tri.reshape(-1, 3)
    lo, hi = pts.min(0), pts.max(0)
    diag = float(np.linalg.norm(hi - lo))
    eps = max(diag * 1e-6, 1e-6)
    cen = tri.mean(1)
    if len(tri) > max_rays:
        rng = np.random.default_rng(0)
        pick = rng.choice(len(tri), size=max_rays, replace=False, p=area / area.sum())
    else:
        pick = np.arange(len(tri))
    grid = _TriGrid(tri)
    reach = np.zeros((len(pick), len(axes)), bool)
    for k, ax in enumerate(axes):
        b = _unit(ax)
        t = pts @ b
        t_lo = float(t.min())
        base = (cen @ b) <= t_lo + max(diag * 1e-6, 1e-6)         # the face that rests on the table for this setup
        away = ((nrm @ b) < -UNDERCUT_EPS) & ~base
        for i_pos, i in enumerate(pick):
            if base[i]:
                reach[i_pos, k] = True            # the face on the table: it is the setup, not a cut surface
                continue
            if away[i_pos]:
                continue
            o = cen[i] + nrm[i] * eps
            reach[i_pos, k] = grid.first_hit(o, b, diag, eps) is None
    covered = reach.any(axis=1)
    w = area[pick]
    tot = float(w.sum()) or 1.0
    left = np.ones(len(pick), bool)
    chosen = []
    while left.any() and len(chosen) < len(axes):
        best, best_w = None, -1.0
        for k in range(len(axes)):
            got = float(w[left & reach[:, k]].sum())
            if got > best_w:
                best, best_w = k, got
        if best is None or best_w <= 0:
            break
        chosen.append(best)
        left &= ~reach[:, best]
    return {"axes": [[round(float(x), 3) for x in _unit(a)] for a in axes],
            "setup_axes": [AXIS_NAMES.get(tuple(round(float(x), 3) for x in _unit(axes[k])), str(k)) for k in chosen],
            "setups": len(chosen),
            "undercut_area_mm2": round(float(w[~covered].sum()), 2),
            "undercut_fraction": round(float(w[~covered].sum()) / tot, 5),
            "faces": int((~covered).sum()),
            "reachable_fraction": round(float(w[covered].sum()) / tot, 5),
            "samples": int(len(pick)),
            "method": ("every triangle tested from 6 axes" if len(pick) == len(tri) else
                       f"area-weighted sample of {len(pick)} of {len(tri)} triangles, 6 axes")}


def _welded(tri):
    """-> (faces as welded vertex ids, welded positions), so an edge can be shared by two triangles."""
    pos = np.ascontiguousarray(tri.reshape(-1, 3))
    key = np.round(pos / 1e-6).astype(np.int64)
    _u, inv = np.unique(key, axis=0, return_inverse=True)
    inv = np.asarray(inv).reshape(-1)
    P = np.empty((int(inv.max()) + 1, 3))
    P[inv] = pos
    return inv.reshape(-1, 3), P


def concave_folds(tri, min_fold_deg: float = 10.0) -> dict:
    """Inside corners of the mesh: the edges whose two triangles fold toward each other.

    An edge is concave when the neighbour's far vertex lies on the outward side of the first triangle's plane; the
    fold angle is the angle between the two face normals. -> the sharpest fold and the concave area it covers.
    """
    tri, nrm, area = _normals_areas(tri)
    if not len(tri):
        raise ValueError("the mesh has no usable triangle")
    nrm = _outward(tri, nrm)
    F, P = _welded(tri)
    n = len(F)
    # face-major order (face 0's three edges, then face 1's, ...) so `fid` stays aligned with the edges
    a = F[:, [0, 1, 2]].ravel()
    b = F[:, [1, 2, 0]].ravel()
    opp = F[:, [2, 0, 1]].ravel()
    fid = np.repeat(np.arange(n), 3)
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    order = np.lexsort((hi, lo))
    lo, hi, fid, opp = lo[order], hi[order], fid[order], opp[order]
    same = (lo[1:] == lo[:-1]) & (hi[1:] == hi[:-1])
    size = float(np.linalg.norm(P.max(0) - P.min(0)))
    tol = 1e-6 * max(size, 1.0)
    folds = []
    for i in np.flatnonzero(same):
        f0, f1 = int(fid[i]), int(fid[i + 1])
        if f0 == f1:
            continue
        # a third face on the same edge is a non-manifold edge: its fold is not one corner, so it is skipped
        if (i > 0 and same[i - 1]) or (i + 1 < len(same) and same[i + 1]):
            continue
        if float(nrm[f0] @ (P[opp[i + 1]] - P[lo[i]])) <= tol:
            continue                                    # the neighbour folds away from the normal: convex
        fold = float(np.degrees(np.arccos(np.clip(float(nrm[f0] @ nrm[f1]), -1.0, 1.0))))
        at = (P[lo[i]] + P[hi[i]]) / 2.0
        # E2: a faceted arc's radius can be estimated from the facet chord and the fold angle between the two
        # facet normals (the central angle of one facet): R = (chord/2) / sin(fold/2). It is an estimate from
        # the tessellation, labelled as such wherever it is used, never a measured radius.
        # J1 (brief 99, kernel tray R1/R3/R5): the chord is the LARGER facet width beside the shared edge
        # (distance from the opposite vertex to the edge line). The smaller width is the altitude of whichever
        # skinny triangle a diagonal split or a spherical corner patch left behind, and taking the minimum
        # estimate over all edges let those artifacts report R~0.08-0.38 for true R1/R3/R5 corners. The
        # aggregate below is the edge-length-weighted 1st percentile of the per-edge estimates, which reads
        # back the true radius at every tessellation density tried (deflection 0.02-0.1, angle 0.15-0.5)
        # while a genuine tight corner, which runs along real edge length, still dominates it.
        edge = P[hi[i]] - P[lo[i]]
        edge_len = float(np.linalg.norm(edge))
        widths = []
        for q in (P[opp[i]], P[opp[i + 1]]):
            rel = q - P[lo[i]]
            proj = rel - edge * (float(rel @ edge) / (edge_len * edge_len)) if edge_len > 0 else rel
            widths.append(float(np.linalg.norm(proj)))
        chord = max(widths) if widths else 0.0
        est = (chord / 2.0) / float(np.sin(np.radians(fold) / 2.0)) if fold >= 2.0 and chord > 0 else None
        folds.append({"fold_deg": round(fold, 3), "at": [round(float(x), 2) for x in at],
                      "length_mm": round(edge_len, 3),
                      "facet_width_mm": round(chord, 3),
                      "radius_estimate_mm": round(float(est), 3) if est is not None else None,
                      "area_mm2": round(float(area[f0] + area[f1]), 3)})
    folds.sort(key=lambda r: -r["fold_deg"])
    big = [r for r in folds if r["fold_deg"] >= float(min_fold_deg)]
    ests = sorted((r for r in folds
                   if r["radius_estimate_mm"] is not None and r["fold_deg"] < SHARP_FOLD_DEG),
                  key=lambda r: r["radius_estimate_mm"])
    tightest = None
    if ests:
        # length-weighted 1st percentile (see J1 note above): skinny-triangle artifacts carry almost
        # no edge length, a real corner does
        total_len = sum(r["length_mm"] for r in ests) or 1.0
        acc = 0.0
        for r in ests:
            acc += r["length_mm"]
            if acc >= 0.01 * total_len:
                tightest = r
                break
        tightest = tightest or ests[-1]
    return {"edges": int(len(lo)), "concave_edges": len(folds), "at_least_min_deg": len(big),
            "min_fold_deg": float(min_fold_deg),
            "max_fold_deg": folds[0]["fold_deg"] if folds else None,
            "sharpest_at": folds[0]["at"] if folds else None,
            "min_radius_estimate_mm": tightest["radius_estimate_mm"] if tightest else None,
            "min_radius_estimate_at": tightest["at"] if tightest else None,
            "area_mm2": round(sum(r["area_mm2"] for r in big), 3),
            "folds": folds[:6]}


def inside_corner_radius(tri, tool_radius_mm=None) -> tuple:
    """-> (row, measurement). A sharp inside corner is measured as R0; a rounded one is not claimed."""
    f = concave_folds(tri)
    tool = float(tool_radius_mm) if isinstance(tool_radius_mm, (int, float)) and tool_radius_mm > 0 else None
    limit = tool if tool is not None else dfm_rules.INSIDE_CORNER_MIN_MM
    base = {"id": "inside_corner_radius", "check": "inside corner radius", "unit": "mm",
            "source": dfm_rules.INSIDE_CORNER_SOURCE, "source_status": dfm_rules.UNVERIFIED,
            "folds": f["folds"], "concave_edges": f["concave_edges"]}
    if not f["concave_edges"]:
        return {**base, "status": "not_checked", "applicable": False,
                "message": "no concave fold in this mesh: the part has no inside corner, so no corner radius "
                           "applies"}, f
    top = float(f["max_fold_deg"])
    if top < SHARP_FOLD_DEG:
        # E2 (brief 99): a faceted corner is never absent and never silently passed. With a declared tool the
        # facet-chord estimate is judged against that tool radius (R1 against a Ø6 cutter warns); without one
        # the row stays not_checked with the reason, and an applicable not_checked blocks a plain PASS.
        est = f.get("min_radius_estimate_mm")
        if tool is not None and est is not None:
            ok = float(est) + 1e-9 >= tool
            return {**base, "status": "pass" if ok else "warn", "value": float(est), "limit": tool,
                    "applicable": True, "max_fold_deg": top, "tool_radius_mm": tool,
                    "radius_estimate_mm": float(est), "at": f.get("min_radius_estimate_at"),
                    "message": (f"faceted inside corner: estimated radius R~{float(est):g} mm from the facet "
                                f"chord and fold angle (an estimate from the tessellation, not a measured "
                                f"radius) against the declared tool radius R{tool:g} mm"
                                + ("; the cutter fits the corner" if ok else
                                   f"; R~{float(est):g} is below the tool radius R{tool:g} mm, so this cutter "
                                   f"cannot leave that corner (a guideline, so this warns)"))}, f
        return {**base, "status": "not_checked", "applicable": True, "max_fold_deg": top,
                "radius_estimate_mm": est,
                "message": (f"the sharpest inside corner folds {top:g} deg, so the corner is already rounded or "
                            f"faceted; the radius cannot be separated from the facet size at this mesh "
                            f"tolerance, so no radius is claimed"
                            + (f" (facet-chord estimate R~{float(est):g} mm; declare tool_radius_mm to judge "
                               f"it against a cutter)" if est is not None else ""))}, f
    return {**base, "status": "warn", "value": 0.0, "limit": limit, "applicable": True,
            "max_fold_deg": top, "tool_radius_mm": limit,
            "at": f["sharpest_at"],
            "message": (f"sharp inside corner: two faces meet at {top:g} deg with no radius between them (at "
                        f"{f['sharpest_at']}). A round cutter leaves at least its own radius (R{limit:g} mm), so "
                        f"the drawing must state R >= {limit:g} mm; a sharp corner cannot be cut as drawn")}, f


def cast_rows(tri, payload: dict, wall: dict) -> list:
    """IDRIS Castcheck (#9): wall spread, cores along the pull, inside-corner radius against CAST_RULES. All are
    foundry guidelines, so they warn, never fail; the wall spread has no sourced number and is only reported."""
    R, st = dfm_rules.CAST_RULES, dfm_rules.UNVERIFIED
    rows = []
    q1, q3 = wall.get("p25_mm"), wall.get("p75_mm")
    if q3 is None or not q1:
        rows.append(_check("cast_wall_spread", "wall spread (casting)", "not_checked", unit="ratio",
                           message="no wall could be measured from this mesh"))
    else:
        ratio = round(float(q3) / float(q1), 2)
        rows.append(_check("cast_wall_spread", "wall spread (casting)", "not_checked", applicable=False,
                           value=ratio, unit="ratio", source=R["uniform_wall"]["source"], source_status=st,
                           message=(f"walls from {q1:g} to {q3:g} mm (25th to 75th percentile of the surface), ratio "
                                    f"{ratio:g}; casting guides ask for uniform walls but give no number, so this is "
                                    f"reported, not judged")))
    p = _unit(payload.get("pull_direction") or BUILD_DIR)
    ta = tool_access6(tri, axes=(tuple(p), tuple(-p)))
    frac = ta["undercut_fraction"]
    rows.append(_check("cast_core", "cores needed along the pull", "warn" if frac > UNDERCUT_FRACTION_FAIL else "pass",
                       value=frac, limit=UNDERCUT_FRACTION_FAIL, unit="fraction", source=R["core"]["source"],
                       source_status=st,
                       message=(f"{100 * frac:.2f} % of the surface ({ta['undercut_area_mm2']:g} mm2) is reached by "
                                f"neither mold half along {[round(float(x), 3) for x in p]}: it needs a core or a "
                                f"loose piece (extra cost), or a redesign" if frac > UNDERCUT_FRACTION_FAIL else
                                "every face releases along the pull or against it: no core needed"),
                       extra={"tool_access": ta}))
    f = concave_folds(tri)
    lim_r = round(R["inside_corner"]["ratio_of_thicker"] * float(q3), 3) if q3 else None
    if not f["concave_edges"]:
        rows.append(_check("cast_inside_corner", "inside corner radius (casting)", "not_checked", applicable=False,
                           message="no concave fold in this mesh: no inside corner"))
    elif float(f["max_fold_deg"]) >= SHARP_FOLD_DEG:
        rows.append(_check("cast_inside_corner", "inside corner radius (casting)", "warn", value=0.0, limit=lim_r,
                           unit="mm", source=R["inside_corner"]["source"], source_status=st,
                           message=(f"sharp inside corner at {f['sharpest_at']} (two faces at "
                                    f"{float(f['max_fold_deg']):g} deg, no radius): a sharp re-entrant corner is a hot "
                                    f"spot that tears; give it R >= {lim_r:g} mm (1/3 of the {q3:g} mm thicker wall)"
                                    if lim_r else "sharp inside corner with no radius")))
    else:
        rows.append(_check("cast_inside_corner", "inside corner radius (casting)", "not_checked", limit=lim_r,
                           unit="mm", source=R["inside_corner"]["source"], source_status=st,
                           message=("the inside corners are rounded or faceted; the radius cannot be separated from "
                                    "the facet size at this mesh tolerance, so it is not claimed")))
    return rows


def mold_rows(tri, payload: dict, wall: dict, res, material: str) -> list:
    """Plastic injection molding (21 Dec 2026): draft, wall range, wall uniformity, straight-pull undercut and
    inside corners, each against MOLD_RULES with its source. All are molder guidelines, so they warn, never fail."""
    R, st = dfm_rules.MOLD_RULES, dfm_rules.UNVERIFIED
    rows = []
    pull = payload.get("pull_direction") or BUILD_DIR
    lim_d = float(payload.get("draft_deg") or R["draft"]["min_deg"])
    dr = draft(tri, pull, lim_d)
    rows.append(_check("draft", "draft on walls parallel to the pull", "warn" if dr["area_fraction"] else "pass",
                       value=dr["area_fraction"], unit="fraction", source=R["draft"]["source"], source_status=st,
                       message=(f"{100 * dr['area_fraction']:.1f} % of the surface ({dr['area_mm2']:g} mm2) is within "
                                f"{lim_d:g} deg of parallel to the pull {dr['pull_direction']}, so it rubs on "
                                f"ejection: add at least {lim_d:g} deg of draft" if dr["area_fraction"] else
                                f"every face leans at least {lim_d:g} deg from the pull {dr['pull_direction']}"),
                       extra={"draft": dr}))
    # The upper wall and the uniformity are judged on robust statistics of the sampled walls: a ray from the side
    # face of a plate crosses the whole plate, so a high percentile measures the part's length, not a wall. The
    # median is the nominal wall; the interquartile ratio is the spread of the walls most of the surface has.
    hi = (dfm_rules.WALL_MAX_MM.get("mold") or {}).get(material)
    med, q1, q3 = wall.get("median_mm"), wall.get("p25_mm"), wall.get("p75_mm")
    if hi is None or med is None:
        rows.append(_check("max_wall", "nominal wall against the molding maximum", "not_checked", value=med, unit="mm",
                           message=(f"no injection-molding wall range for '{material}'; not guessed" if hi is None
                                    else "no wall could be measured from this mesh")))
    else:
        ok = med - float(res) <= hi + 1e-9
        rows.append(_check("max_wall", "nominal wall against the molding maximum", "pass" if ok else "warn",
                           value=med, limit=hi, unit="mm", source=dfm_rules.WALL_SOURCE["mold"]["text"],
                           source_status=st,
                           message=(f"nominal (median) wall {med:g} mm is within the {hi:g} mm upper guideline for "
                                    f"{material}" if ok else
                                    f"nominal (median) wall {med:g} mm is above the {hi:g} mm guideline for "
                                    f"{material}: a thick wall sinks and voids; core it out")))
    ratio_max = R["uniform_wall"]["max_ratio"]
    if q3 is None or not q1:
        rows.append(_check("wall_uniformity", "wall uniformity", "not_checked", unit="ratio",
                           message="no wall could be measured from this mesh"))
    else:
        ratio = round(float(q3) / float(q1), 2)
        ok = ratio <= ratio_max + 1e-9
        rows.append(_check("wall_uniformity", "wall uniformity", "pass" if ok else "warn", value=ratio,
                           limit=ratio_max, unit="ratio", source=R["uniform_wall"]["source"], source_status=st,
                           message=(f"walls from {q1:g} to {q3:g} mm (25th to 75th percentile of the surface), "
                                    f"ratio {ratio:g}" + ("" if ok else
                                    f", above {ratio_max:g}:1: uneven walls cool unevenly and warp"))))
    p = _unit(pull)
    ta = tool_access6(tri, axes=(tuple(p), tuple(-p)))
    frac = ta["undercut_fraction"]
    rows.append(_check("mold_undercut", "straight-pull undercut", "warn" if frac > UNDERCUT_FRACTION_FAIL else "pass",
                       value=frac, limit=UNDERCUT_FRACTION_FAIL, unit="fraction", source=R["undercut"]["source"],
                       source_status=st,
                       message=(f"{100 * frac:.2f} % of the surface ({ta['undercut_area_mm2']:g} mm2) is reached by "
                                f"neither mold half along {[round(float(x), 3) for x in p]}: it needs a side action "
                                f"or a redesign" if frac > UNDERCUT_FRACTION_FAIL else
                                "every face releases along the pull or against it: a straight-pull mold"),
                       extra={"tool_access": ta}))
    f = concave_folds(tri)
    lim_r = round(R["inside_corner"]["ratio_of_wall"] * float(wall["median_mm"]), 3) if wall.get("median_mm") else None
    if not f["concave_edges"]:
        rows.append(_check("mold_inside_corner", "inside corner radius (molding)", "not_checked", applicable=False,
                           message="no concave fold in this mesh: no inside corner"))
    elif float(f["max_fold_deg"]) >= SHARP_FOLD_DEG:
        rows.append(_check("mold_inside_corner", "inside corner radius (molding)", "warn", value=0.0, limit=lim_r,
                           unit="mm", source=R["inside_corner"]["source"], source_status=st,
                           message=(f"sharp inside corner at {f['sharpest_at']} (two faces at {float(f['max_fold_deg']):g} "
                                    f"deg, no radius): give it R >= {lim_r:g} mm (0.5 x the {wall['median_mm']:g} mm "
                                    f"median wall)" if lim_r else "sharp inside corner with no radius")))
    else:
        rows.append(_check("mold_inside_corner", "inside corner radius (molding)", "not_checked", limit=lim_r,
                           unit="mm", source=R["inside_corner"]["source"], source_status=st,
                           message=("the inside corners are rounded or faceted; the radius cannot be separated from "
                                    "the facet size at this mesh tolerance, so it is not claimed")))
    return rows


def _check(cid, name, status, *, value=None, limit=None, unit=None, source=None, source_status=None, message="",
           extra=None, applicable=True):
    # E2: `applicable` separates a rule that applies to the requested process/feature and could not be judged
    # (not_checked, blocks a plain PASS) from a rule of another process that is listed only so it is never
    # absent. Both carry their reason; only the first counts as "belum dicek".
    out = {"id": cid, "check": name, "status": status, "unit": unit, "message": message,
           "applicable": bool(applicable)}
    if value is not None:
        out["value"] = value
    if limit is not None:
        out["limit"] = limit
    if source:
        out["source"] = source
    if source_status:
        out["source_status"] = source_status
    if extra:
        out.update(extra)
    return out


# ---------------------------------------------------------------- E2 (18 Dec 2026): registered rules run here
# capabilities registers sheet_bend, sheet_hole_bend, cavity and inside_corner, but dfm_part never ran the
# first three, so briefs 40/41/43/99 passed on min_wall alone. Every registered rule for the requested
# process now emits a numeric pass/warn/fail row or a not_checked row with its reason.
def _shells(tri) -> list:
    """Connected shells of the mesh (faces joined by a shared welded edge), each with bbox/volume/closed."""
    tri, _nrm, area = _normals_areas(tri)
    F, P = _welded(tri)
    parent = list(range(len(F)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    a = F[:, [0, 1, 2]].ravel()
    b = F[:, [1, 2, 0]].ravel()
    fid = np.repeat(np.arange(len(F)), 3)
    lo_e, hi_e = np.minimum(a, b), np.maximum(a, b)
    order = np.lexsort((hi_e, lo_e))
    lo_e, hi_e, fid = lo_e[order], hi_e[order], fid[order]
    same = (lo_e[1:] == lo_e[:-1]) & (hi_e[1:] == hi_e[:-1])
    for i in np.flatnonzero(same):
        r0, r1 = find(int(fid[i])), find(int(fid[i + 1]))
        if r0 != r1:
            parent[r1] = r0
    # edge multiplicity per component decides whether that shell is closed
    edge_count: dict = {}
    for i in range(len(lo_e)):
        key = (find(int(fid[i])), int(lo_e[i]), int(hi_e[i]))
        edge_count[key] = edge_count.get(key, 0) + 1
    comps: dict = {}
    for i in range(len(F)):
        comps.setdefault(find(i), []).append(i)
    out = []
    for root, faces in comps.items():
        faces = np.asarray(faces)
        pts = tri[faces].reshape(-1, 3)
        vol = float(np.einsum("ij,ij->i", tri[faces, 0],
                              np.cross(tri[faces, 1], tri[faces, 2])).sum() / 6.0)
        closed = all(v == 2 for (r, _l, _h), v in edge_count.items() if r == root)
        out.append({"faces": int(len(faces)), "closed": bool(closed),
                    "signed_volume_mm3": round(vol, 3),
                    "bbox_lo": [round(float(x), 3) for x in pts.min(0)],
                    "bbox_hi": [round(float(x), 3) for x in pts.max(0)],
                    "area_mm2": round(float(area[faces].sum()), 3)})
    out.sort(key=lambda s: -abs(s["signed_volume_mm3"]))
    return out


def cavity_check(tri, process: str) -> tuple:
    """Closed internal shell -> cavity row. -> (row, measurement)."""
    shells = _shells(tri)
    internal, open_internal = [], []
    for s in shells:
        for o in shells:
            if o is s:
                continue
            if all(s["bbox_lo"][k] > o["bbox_lo"][k] + 1e-6 and s["bbox_hi"][k] < o["bbox_hi"][k] - 1e-6
                   for k in range(3)):
                (internal if s["closed"] else open_internal).append(s)
                break
    meas = {"shells": len(shells), "closed_internal_shells": len(internal),
            "open_internal_shells": len(open_internal), "shell_detail": shells}
    powder = dfm_rules.CAVITY_RULE["powder_bed"]
    no_tool = dfm_rules.CAVITY_RULE["no_tool_access"]
    if internal:
        if process in powder["processes"]:
            row = _check("cavity", "closed internal cavity", "fail", value=len(internal), limit=0,
                         unit="count", source=powder["source"], source_status=dfm_rules.CAVITY_RULE["status"],
                         message=(f"{powder['message']}: {len(internal)} closed internal shell(s) inside the part "
                                  f"trap powder with no escape; {powder['fit']}"),
                         extra={"powder_escape_min_mm": powder["powder_escape_min_mm"]})
        elif process in no_tool["processes"]:
            row = _check("cavity", "closed internal cavity", "fail", value=len(internal), limit=0,
                         unit="count", source=no_tool["source"],
                         source_status=dfm_rules.CAVITY_RULE["status"],
                         message=(f"{no_tool['message']}: {len(internal)} closed internal shell(s) inside the "
                                  f"part; {no_tool['fit']}"))
        else:
            row = _check("cavity", "closed internal cavity", "not_checked", value=len(internal), unit="count",
                         source=dfm_rules.CAVITY_RULE["powder_bed"]["source"],
                         source_status=dfm_rules.CAVITY_RULE["status"],
                         message=(f"{len(internal)} closed internal shell(s) inside the part, but no "
                                  f"closed-cavity rule is registered for process '{process}', so the cavity "
                                  f"is not judged"))
        return row, meas
    if open_internal:
        return _check("cavity", "closed internal cavity", "not_checked", value=len(open_internal),
                      unit="count", source=no_tool["source"],
                      source_status=dfm_rules.CAVITY_RULE["status"],
                      message=(f"{len(open_internal)} internal shell(s) inside the part are not closed, so a "
                               f"closed cavity can neither be confirmed nor ruled out from this mesh")), meas
    return _check("cavity", "closed internal cavity", "pass", value=0, limit=0, unit="count",
                  source=(powder["source"] if process in powder["processes"] else no_tool["source"]),
                  source_status=dfm_rules.CAVITY_RULE["status"],
                  message=(f"no closed internal shell in this mesh ({len(shells)} shell(s) measured); every "
                           f"void the mesh shows is open to the outside")), meas


def _num(*vals):
    for v in vals:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def sheet_rows(payload: dict, process: str, wall_ref) -> list:
    """sheet_bend + sheet_hole_bend rows (briefs 40/41), judged when sheet or when a bend is declared."""
    sh = payload.get("sheet") if isinstance(payload.get("sheet"), dict) else {}
    bends = payload.get("bends") if isinstance(payload.get("bends"), list) else sh.get("bends")
    bend_r = _num(payload.get("bend_radius_mm"), sh.get("bend_radius_mm"))
    if bend_r is None and isinstance(bends, list) and bends:
        radii = [_num(b.get("radius_mm"), b.get("bend_radius_mm")) if isinstance(b, dict) else _num(b)
                 for b in bends]
        radii = [r for r in radii if r is not None]
        bend_r = min(radii) if radii else None
    holes = [h for h in (payload.get("holes") or []) if isinstance(h, dict)]
    hole_bend_declared = any(_num(h.get("to_bend_mm"), h.get("center_to_bend_mm"),
                                  h.get("distance_to_bend_mm")) is not None for h in holes)
    declared = bend_r is not None or isinstance(bends, list) or hole_bend_declared or bool(sh)
    if process not in ("sheet", "sheet-metal", "sheet_metal", "laser-cut", "waterjet") and not declared:
        return [_check("sheet_bend", "inside bend radius against the sheet thickness", "not_checked",
                       applicable=False,
                       message="sheet bend radius is a sheet-metal rule; this part is not sheet"),
                _check("sheet_hole_bend", "hole edge to the bend line", "not_checked", applicable=False,
                       message="hole-to-bend distance is a sheet-metal rule; this part is not sheet")]
    t_decl = _num(payload.get("sheet_thickness_mm"), sh.get("thickness_mm"), payload.get("thickness_mm"))
    t = t_decl if t_decl is not None else _num(wall_ref)
    t_label = ("declared sheet thickness" if t_decl is not None else
               "assumed: sheet thickness taken as the measured wall (no thickness was declared)")
    rows = []
    if isinstance(bends, list) and not bends and bend_r is None:
        rows.append(_check("sheet_bend", "inside bend radius against the sheet thickness", "pass",
                           unit="mm", source=dfm_rules.SHEET_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_BEND_RULE["status"],
                           message="no bend declared (bends: []), so no bend radius applies"))
    elif t is None or t <= 0:
        rows.append(_check("sheet_bend", "inside bend radius against the sheet thickness", "not_checked",
                           unit="mm", source=dfm_rules.SHEET_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_BEND_RULE["status"],
                           message="no sheet thickness was declared and none could be measured, so the bend "
                                   "radius cannot be judged"))
    elif bend_r is None:
        rows.append(_check("sheet_bend", "inside bend radius against the sheet thickness", "not_checked",
                           limit=dfm_rules.sheet_bend_min_mm(t), unit="mm",
                           source=dfm_rules.SHEET_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_BEND_RULE["status"],
                           message=(f"the sheet is {t:g} mm ({t_label}) and no bend radius was given, so the "
                                    f"{t:g} mm minimum (R >= t) cannot be compared; declare bend_radius_mm "
                                    f"or bends: [] for a flat sheet")))
    else:
        limit = dfm_rules.sheet_bend_min_mm(t)
        ok = bend_r + 1e-9 >= limit
        rows.append(_check("sheet_bend", "inside bend radius against the sheet thickness",
                           "pass" if ok else "warn", value=bend_r, limit=limit, unit="mm",
                           source=dfm_rules.SHEET_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_BEND_RULE["status"],
                           message=(f"inside bend radius R{bend_r:g} mm against sheet thickness {t:g} mm "
                                    f"({t_label}): " + (f"R >= t holds" if ok else
                                                        f"R{bend_r:g} < t{t:g} mm, below the R >= t shop rule; "
                                                        f"the bend would crack the outer fibre (a workshop "
                                                        f"rule, source not verified, so this warns)"))))
    # hole-to-bend: to_bend_mm is edge-to-bend-line; center_to_bend_mm / distance_to_bend_mm are centre
    # distances, converted with the declared hole diameter. No declared radius -> assumed R = t, labelled.
    edges = []
    for h in holes:
        edge = _num(h.get("to_bend_mm"))
        if edge is None:
            centre = _num(h.get("center_to_bend_mm"), h.get("distance_to_bend_mm"))
            d = _num(h.get("d"), h.get("diameter_mm"))
            if centre is not None:
                edge = centre - (d / 2.0 if d is not None else 0.0)
        if edge is not None:
            edges.append(edge)
    if payload.get("holes") is not None and not holes:
        rows.append(_check("sheet_hole_bend", "hole edge to the bend line", "pass", unit="mm",
                           source=dfm_rules.SHEET_HOLE_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_HOLE_BEND_RULE["status"],
                           message="no holes declared (holes: []), so no hole-to-bend distance applies"))
    elif not holes:
        rows.append(_check("sheet_hole_bend", "hole edge to the bend line", "not_checked", applicable=False,
                           unit="mm", source=dfm_rules.SHEET_HOLE_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_HOLE_BEND_RULE["status"],
                           message="no holes were declared, so no hole-to-bend distance can be checked"))
    elif not edges:
        rows.append(_check("sheet_hole_bend", "hole edge to the bend line", "not_checked", unit="mm",
                           source=dfm_rules.SHEET_HOLE_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_HOLE_BEND_RULE["status"],
                           message=("holes were declared without a distance to the bend line (to_bend_mm edge "
                                    "distance, or center_to_bend_mm), so the hole-to-bend rule is not guessed")))
    elif t is None or t <= 0:
        rows.append(_check("sheet_hole_bend", "hole edge to the bend line", "not_checked",
                           value=min(edges), unit="mm", source=dfm_rules.SHEET_HOLE_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_HOLE_BEND_RULE["status"],
                           message="no sheet thickness, so no hole-to-bend minimum can be applied"))
    else:
        r_used = bend_r if bend_r is not None else t
        r_label = "declared bend radius" if bend_r is not None else "assumed bend radius R = t (none declared)"
        limit = dfm_rules.sheet_hole_bend_min_mm(t, r_used)
        worst = min(edges)
        ok = worst + 1e-9 >= limit
        rows.append(_check("sheet_hole_bend", "hole edge to the bend line", "pass" if ok else "warn",
                           value=round(worst, 3), limit=limit, unit="mm",
                           source=dfm_rules.SHEET_HOLE_BEND_RULE["source"],
                           source_status=dfm_rules.SHEET_HOLE_BEND_RULE["status"],
                           message=(f"closest hole edge {worst:g} mm from the bend line against the "
                                    f"{limit:g} mm (r + t) zone, r = {r_used:g} mm ({r_label}), "
                                    f"t = {t:g} mm ({t_label})"
                                    + ("; every hole stays outside the bend zone" if ok else
                                       "; the hole sits inside the zone the bend stretches and pulls oval or "
                                       "tears (a workshop rule, source not verified, so this warns)"))))
    return rows


def weld_row(payload: dict, process: str, wall_ref) -> dict:
    """weld_min_fillet row: registered in capabilities, previously never run by dfm_part."""
    w = payload.get("weld") if isinstance(payload.get("weld"), dict) else {}
    leg = _num(payload.get("fillet_leg_mm"), payload.get("weld_fillet_leg_mm"), w.get("fillet_leg_mm"))
    if process != "weld" and leg is None and not w:
        return _check("weld_min_fillet", "minimum fillet weld leg", "not_checked", applicable=False,
                      message="minimum fillet leg is a weld rule; this part is not welded")
    t_decl = _num(payload.get("weld_thickness_mm"), w.get("thickness_mm"),
                  payload.get("sheet_thickness_mm"), payload.get("thickness_mm"))
    t = t_decl if t_decl is not None else _num(wall_ref)
    t_label = "declared base-metal thickness" if t_decl is not None else \
        "assumed: base-metal thickness taken as the measured wall"
    if t is None or t <= 0:
        return _check("weld_min_fillet", "minimum fillet weld leg", "not_checked", unit="mm",
                      source=dfm_rules.WELD_SOURCE, source_status=dfm_rules.VERIFIED,
                      message="no base-metal thickness, so the AWS D1.1 Table 7.7 minimum cannot be applied")
    limit = dfm_rules.weld_fillet_min_mm(t)
    if leg is None:
        return _check("weld_min_fillet", "minimum fillet weld leg", "not_checked", limit=limit, unit="mm",
                      source=dfm_rules.WELD_SOURCE, source_status=dfm_rules.VERIFIED,
                      message=(f"base metal {t:g} mm ({t_label}) takes at least a {limit:g} mm fillet leg "
                               f"(AWS D1.1 Table 7.7), but no fillet leg was declared; declare fillet_leg_mm"))
    ok = leg + 1e-9 >= limit
    return _check("weld_min_fillet", "minimum fillet weld leg", "pass" if ok else "fail",
                  value=leg, limit=limit, unit="mm", source=dfm_rules.WELD_SOURCE,
                  source_status=dfm_rules.VERIFIED,
                  message=(f"fillet leg {leg:g} mm against the {limit:g} mm AWS D1.1 Table 7.7 minimum for "
                           f"{t:g} mm base metal ({t_label})" + ("" if ok else "; the leg is below the minimum")))


def measure(payload: dict) -> dict:
    """-> the measured part + the rule findings. Raises ValueError when the mesh cannot be used."""
    tri = triangles_from_input(payload)
    vol = mesh_volume(tri)
    if vol <= 0:
        raise ValueError("the geometry has no volume (is the mesh closed?)")
    process = str(payload.get("process") or "cnc").lower()
    material = str(payload.get("material") or "aluminium").lower()
    sp = shop_profile.parse(payload.get("shop_profile"))       # IDRIS Shopfloor (#8); raises ValueError

    wall, _samp, per_sample, measured, res = wall_thickness(tri)
    checks: list[dict] = []

    # 1) minimum wall, from the rules table, against the thickness measured here
    limit_wall = (dfm_rules.WALL_MIN_MM.get(process) or {}).get(material)
    rule = dfm_rules.WALL_SOURCE.get(process) or {}
    if sp and sp.get("min_wall_mm"):
        # the shop's own minimum is that shop's fact: judged (pass/fail), not a guideline warning
        limit_wall, rule = sp["min_wall_mm"], {"text": shop_profile.source(sp), "status": dfm_rules.VERIFIED}
    ref = wall["p5_mm"] if wall["p5_mm"] is not None else wall["min_mm"]
    if ref is None:
        checks.append(_check("min_wall", "minimum wall (measured)", "not_checked",
                             message="no wall could be measured from this mesh"
                                     + (f": {wall['unresolved']} of {wall['samples_total']} rays hit no other "
                                        f"surface, so the mesh is not closed along them"
                                        if wall["unresolved"] else "")))
    elif limit_wall is None:
        checks.append(_check("min_wall", "minimum wall (measured)", "not_checked", value=ref, unit="mm",
                             message=f"no minimum-wall rule for process '{process}' and material "
                                     f"'{material}'; not guessed"))
    elif float(res) > float(limit_wall) / 4.0:
        # a measurement coarser than a quarter of the limit can neither pass nor fail the wall
        checks.append(_check("min_wall", "minimum wall (measured)", "not_checked", value=ref, unit="mm",
                             limit=limit_wall, source=rule.get("text"), source_status=rule.get("status"),
                             message=f"measurement too coarse for this wall limit: resolution {res:g} mm is "
                                     f"more than a quarter of the {limit_wall:g} mm limit"))
    else:
        ok = ref + float(res) + 1e-9 >= limit_wall      # the measurement's resolution is allowed for
        status = "pass" if ok else ("fail" if rule.get("status") == dfm_rules.VERIFIED else "warn")
        msg = (f"measured 5th-percentile wall {ref:g} mm (resolution {res:g} mm) >= {limit_wall:g} mm for "
               f"{process} {material}" if ok else
               f"measured 5th-percentile wall {ref:g} mm (resolution {res:g} mm) is below the {limit_wall:g} mm "
               f"{'minimum' if status == 'fail' else 'guideline'} for {process} {material}")
        if status == "warn":
            msg += "; the guideline's source is not verified, so this is a warning, not a failure"
        checks.append(_check("min_wall", "minimum wall (measured)", status, value=ref, limit=limit_wall,
                             unit="mm", source=rule.get("text"), source_status=rule.get("status"), message=msg))

    # 2) hole diameters: declared holes are checked against the drill series; the mesh is not asked to
    #    recognise a hole, because a faceted bore can also be a slot, a fillet or a tessellation artefact
    holes = [x for x in (payload.get("holes") or []) if isinstance(x, dict)]
    if holes and process in ("sheet", "sheet-metal", "sheet_metal", "laser-cut", "waterjet"):
        # Manual test 21 Dec 2026: a 2 mm bracket failed "hole diameters in the drill series" for its Ø6.6 holes.
        # Holes in sheet are laser cut or punched, so the twist-drill series is not their rule.
        checks.append(_check("drill_size", "hole diameters in the drill series", "not_checked", applicable=False,
                             message="holes in sheet metal are laser cut or punched, so the twist-drill series "
                                     "does not apply"))
    elif holes and sp and sp.get("drill_sizes_mm"):
        checks.append(shop_profile.drill_row(holes, sp))
    elif holes:
        rule_r = dfm_rules.check({"process": process, "material": material, "params": [], "holes": holes})
        drill = [c for c in rule_r["checks"] if c["id"] == "drill_size"]
        for c in drill:
            c.setdefault("applicable", True)
        checks.extend(drill)
    else:
        checks.append(_check("drill_size", "hole diameters in the drill series", "not_checked",
                             applicable=False,
                             message="no holes were declared; a hole cannot be recognised reliably in a "
                                     "triangle mesh, so send {\"holes\": [{\"d\": ...}]} to have them checked"))

    # 3) process-specific geometry
    if process == "fdm":
        oh = overhang(tri, payload.get("build_direction") or BUILD_DIR,
                      float(payload.get("overhang_deg") or 45.0))
        msg = (f"{100 * oh['area_fraction']:.1f} % of the surface ({oh['area_mm2']:g} mm2) needs support: "
               f"faces lean more than {oh['threshold_deg']:g} deg from the build direction")
        checks.append(_check("overhang", "supported overhang", "warn" if oh["area_fraction"] > 0.02 else "pass",
                             unit="fraction", value=oh["area_fraction"],
                             source="FDM practice: 45 deg from vertical is printable without support. A rule of "
                                    "thumb, not a clause in a standard.",
                             source_status=dfm_rules.UNVERIFIED, message=msg))
    else:
        oh = None
        for cid, why in (("overhang", "overhang is an FDM rule; this part is not FDM"),
                         ("support", "support is an FDM rule; this part is not FDM")):
            checks.append(_check(cid, cid, "not_checked", applicable=False, message=why))

    if process == "lpbf":
        # 21 Dec 2026: the LPBF overhang limit was registered (WALL_SOURCE["lpbf"], design_flow.LPBF_LIMITS) but only
        # FDM was measured, so a metal print never had its overhang judged.
        oh = overhang(tri, payload.get("build_direction") or BUILD_DIR, float(payload.get("overhang_deg") or 45.0))
        checks = [c for c in checks if c["id"] not in ("overhang", "support")]
        checks.append(_check("overhang", "supported overhang", "warn" if oh["area_fraction"] > 0.02 else "pass",
                             unit="fraction", value=oh["area_fraction"],
                             source=dfm_rules.WALL_SOURCE["lpbf"]["text"], source_status=dfm_rules.UNVERIFIED,
                             message=(f"{100 * oh['area_fraction']:.1f} % of the surface ({oh['area_mm2']:g} mm2) "
                                      f"leans more than {oh['threshold_deg']:g} deg from the build direction and "
                                      f"needs support in PBF-LB/M")))

    if process == "mold":
        checks.extend(mold_rows(tri, payload, wall, res, material))

    if process == "cast":
        dr = draft(tri, payload.get("pull_direction") or BUILD_DIR, float(payload.get("draft_deg") or 1.0))
        msg = (f"{100 * dr['area_fraction']:.1f} % of the surface ({dr['area_mm2']:g} mm2) is within "
               f"{dr['draft_deg']:g} deg of parallel to the pull direction, so it needs draft")
        checks.append(_check("draft", "draft on walls parallel to the pull", "warn" if dr["area_fraction"] else "pass",
                             value=dr["area_fraction"], unit="fraction",
                             source="Casting practice: 1-3 deg draft on walls parallel to the pull. A workshop "
                                    "guideline, not a clause in a standard.",
                             source_status=dfm_rules.UNVERIFIED, message=msg))
        checks.extend(cast_rows(tri, payload, wall))
    elif process != "mold":
        dr = None
        checks.append(_check("draft", "draft", "not_checked", applicable=False,
                             message="draft is a casting and molding rule; this part is neither cast nor molded"))
    else:
        dr = next((c.get("draft") for c in checks if c["id"] == "draft"), None)

    # 4) P1a: the two CNC questions a triangle mesh CAN answer, measured here
    wd = winding(tri)
    if process.startswith(("cnc", "mill", "3-axis", "3axis")) or process in ("milling", "turning", "lathe"):
        single = payload.get("tool_axis")
        ax = single or BUILD_DIR
        if wd["same_direction"] > max(2, WINDING_TOL * wd["shared_edges"]):
            # without a consistent winding a normal does not say which side the material is on
            ta = {"axis": [round(float(x), 3) for x in _unit(ax)], "winding": wd, "fraction": None}
            for cid, name in (("undercuts", "3-axis tool access (undercut)"),
                              ("inside_corner_radius", "inside corner radius")):
                checks.append(_check(cid, name, "not_checked", source=TOOL_ACCESS_SOURCE,
                                     source_status=dfm_rules.VERIFIED,
                                     message=(f"the mesh is not wound consistently ({wd['same_direction']} of "
                                              f"{wd['shared_edges']} shared edges are traversed the same way by "
                                              f"both faces), so a normal does not say which side the material "
                                              f"is on; neither an undercut nor a fold is judged")))
            ta = None
        else:
            # an engineer who declares one tool axis gets that setup judged; otherwise the six directions are
            # tested, because a mill can turn the part over, and only a face no direction reaches is an undercut
            ta = tool_access(tri, single) if single else tool_access6(tri)
        if ta is not None and "axis" in ta:
            frac = ta["fraction"]
            checks.append(_check("undercuts", "3-axis tool access (undercut)",
                                 "fail" if frac > UNDERCUT_FRACTION_FAIL else "pass",
                                 value=frac, limit=UNDERCUT_FRACTION_FAIL, unit="fraction",
                                 source=TOOL_ACCESS_SOURCE, source_status=dfm_rules.VERIFIED,
                                 message=((f"{100 * frac:.2f} % of the surface ({ta['area_mm2']:g} mm2, "
                                           f"{ta['faces']} face(s): {ta['faces_facing_away']} facing away from the "
                                           f"tool axis, {ta['faces_blocked']} with material above) cannot be cut from "
                                           f"{ta['axis']} in one setup; add a second setup, turn the part, or change "
                                           f"the design") if frac > UNDERCUT_FRACTION_FAIL else
                                          (f"{100 * frac:.2f} % of the surface is an undercut for the tool axis "
                                           f"{ta['axis']}; every face is reachable in one 3-axis setup "
                                           f"({ta['method']})")),
                                 extra={"tool_access": ta}))
        elif ta is not None:
            frac = ta["undercut_fraction"]
            axes_txt = ", ".join(ta["setup_axes"]) or "none"
            checks.append(_check("undercuts", "3-axis tool access (undercut)",
                                 "fail" if frac > UNDERCUT_FRACTION_FAIL else "pass",
                                 value=frac, limit=UNDERCUT_FRACTION_FAIL, unit="fraction",
                                 source=TOOL_ACCESS_SOURCE, source_status=dfm_rules.VERIFIED,
                                 message=((f"{100 * frac:.2f} % of the surface ({ta['undercut_area_mm2']:g} mm2, "
                                           f"{ta['faces']} face(s)) is a true undercut: no tool axis of the six "
                                           f"(+Z, -Z, +X, -X, +Y, -Y) reaches it, so no setup can cut it. A "
                                           f"redesign is the fix, not another setup") if frac > UNDERCUT_FRACTION_FAIL else
                                          (f"every face is reachable from one of the six tool axes; the part is "
                                           f"cut in {ta['setups']} setup(s) by line of sight: {axes_txt}. Tool "
                                           f"length is the separate reach check, so a side setup can still need a "
                                           f"long-reach cutter ({ta['method']})")),
                                 extra={"tool_access": ta}))
            checks.append(_check("tool_access", "tool access (setups needed)", "not_checked",
                                 applicable=False, value=ta["setups"], unit="count",
                                 source=TOOL_ACCESS_SOURCE, source_status=dfm_rules.VERIFIED,
                                 message=(f"{ta['setups']} setup(s) reach every face by line of sight: {axes_txt}"
                                          f" (a lower bound: the reach row judges the cutter length)"),
                                 extra={"setups": ta["setups"], "setup_axes": ta["setup_axes"]}))
        if ta is not None:
            tool_decl = payload.get("tool_radius_mm")
            if tool_decl is None and sp and sp.get("min_tool_diameter_mm"):
                tool_decl = sp["min_tool_diameter_mm"] / 2.0         # the shop's smallest cutter
            corner, _folds = inside_corner_radius(tri, tool_decl)
            if sp and sp.get("min_tool_diameter_mm") and payload.get("tool_radius_mm") is None:
                corner["shop_profile"] = sp["name"]
                corner["message"] = (corner.get("message") or "") + (
                    f" (tool radius R{tool_decl:g} mm from {shop_profile.source(sp)})")
            checks.append(corner)
            pr = pocket_reach(tri, ax)
            try:
                tool_r = float(tool_decl)
            except (TypeError, ValueError):
                tool_r = 0.0
            if tool_r <= 0:
                tool_r = dfm_rules.INSIDE_CORNER_MIN_MM
            tool_d = 2.0 * tool_r
            if not pr.get("depth_mm"):
                checks.append(_check("tool_reach", "tool reach (pocket depth against the cutter diameter)",
                                     "not_checked", applicable=False, unit="ratio",
                                     message=(f"the deepest surface a tool can see from above is the top face "
                                              f"itself, so there is no reach to compare with the cutter "
                                              f"diameter ({tool_d:g} mm)"), extra={"pocket_reach": pr}))
            else:
                ratio = pr["depth_mm"] / tool_d
                shop_reach = sp.get("max_reach_ratio") if sp else None
                reach_max = shop_reach or REACH_RATIO_MAX
                ok = ratio <= reach_max + 1e-9
                checks.append(_check("tool_reach", "tool reach (pocket depth against the cutter diameter)",
                                     "pass" if ok else ("fail" if shop_reach else "warn"), value=round(ratio, 2),
                                     limit=reach_max, unit="ratio",
                                     source=shop_profile.source(sp) if shop_reach else REACH_SOURCE,
                                     source_status="shop" if shop_reach else dfm_rules.UNVERIFIED,
                                     message=(f"the deepest surface reached from above is {pr['depth_mm']:g} mm "
                                              f"below the top face (at {pr['at']}), {ratio:.2f} x the "
                                              f"{tool_d:g} mm cutter diameter" + (
                                                  (f"; within the shop's {reach_max:g}x reach" if shop_reach
                                                   else "; within the usual 4x reach") if ok else
                                                  (f"; past the {reach_max:g}x reach the shop '{sp['name']}' "
                                                   f"stated, so this shop cannot cut it: a shallower pocket, a "
                                                   f"bigger cutter or another shop" if shop_reach else
                                                   "; past 4x the tool deflects, so it needs a long-reach "
                                                   "cutter or a shallower pocket (a guideline, so this warns)"))),
                                     extra={"pocket_reach": pr, "tool_d_mm": tool_d}))
    else:
        ta = None
        for cid, why in (("undercuts", "tool access is a machining rule; this part is not machined"),
                         ("inside_corner_radius", "the inside corner radius is a machining rule; this part is not "
                                                   "machined")):
            checks.append(_check(cid, cid.replace("_", " "), "not_checked", applicable=False, message=why))

    # 5) E2: the registered rules dfm_part used to skip — cavity (all processes, measured from the shells),
    # sheet bend / hole-to-bend (sheet, or a declared bend), weld fillet (weld, or a declared leg). Each
    # emits a numeric row or not_checked with its reason; none is absent.
    cavity_row, cavity_meas = cavity_check(tri, process)
    checks.append(cavity_row)
    checks.extend(sheet_rows(payload, process, ref))
    checks.append(weld_row(payload, process, ref))
    if sp:
        if sp.get("machine_travel_mm"):
            checks.append(shop_profile.travel_row(tri, sp))
        if sp.get("achievable_tolerance_mm"):
            checks.append(shop_profile.tolerance_row(payload.get("tolerances"), sp))

    failed = [c for c in checks if c["status"] == "fail"]
    warned = [c for c in checks if c["status"] == "warn"]

    # 3D contour: per-vertex measured thickness, so the Studio can colour the model
    tri_all, _n, _a = _normals_areas(tri)
    pos_all = tri_all.reshape(-1, 3)
    pos_s = _samp.reshape(-1, 3)               # the sampled triangles, with replacement
    key_all = np.round(pos_all / 1e-6).astype(np.int64)
    key_s = np.round(pos_s / 1e-6).astype(np.int64)
    _u, inv = np.unique(np.vstack([key_all, key_s]), axis=0, return_inverse=True)
    inv = np.asarray(inv).reshape(-1)          # numpy 2 returns it shaped like the input
    inv_s = inv[len(key_all):]
    vert_t = np.full(len(_u), np.inf)
    assigned = per_sample.copy()
    assigned[~measured] = np.inf
    np.minimum.at(vert_t, inv_s, np.repeat(assigned, 3))
    vmin = float(vert_t[np.isfinite(vert_t)].min()) if np.isfinite(vert_t).any() else None
    vmax = float(vert_t[np.isfinite(vert_t)].max()) if np.isfinite(vert_t).any() else None
    thickness = [None if not np.isfinite(v) else round(float(v), 3) for v in vert_t]

    return {
        "ok": not failed,
        "process": process, "material": material,
        "volume_mm3": round(vol, 2), "surface_area_mm2": round(float(_a.sum()), 2),
        "wall": wall,
        "overhang": oh, "draft": dr, "tool_access": ta, "winding": wd,
        "winding_inconsistent": bool(wd["same_direction"] > max(2, WINDING_TOL * wd["shared_edges"])),
        "cavity": cavity_meas,
        "pocket_reach": pr if ta is not None else None,
        "shop_profile": sp,
        "checks": checks, "failed": failed, "warned": warned,
        "not_checked": [c for c in checks if c["status"] == "not_checked"],
        "surface": {"positions": np.round(_u / 1e6, 3).ravel().tolist(),
                    "thickness": thickness, "min_mm": vmin, "max_mm": vmax},
    }


def summary(m: dict) -> str:
    """One line for an answer or a report."""
    if not isinstance(m, dict):
        return "Manufacturability: not measured."
    wall = m.get("wall") or {}
    failed = m.get("failed") or []
    warned = m.get("warned") or []
    _belum = [c for c in (m.get("checks") or [])
              if c.get("status") == "not_checked" and c.get("applicable", True)]
    verdict = "FAILED" if failed else ("OK WITH WARNINGS" if (warned or _belum) else "OK")
    bits = [f"verdict {verdict}",
            f"measured wall {wall.get('min_mm')}-{wall.get('median_mm')} mm (5th pct {wall.get('p5_mm')} mm, "
            f"{wall.get('method_id') or 'measured'}, resolution {wall.get('resolution_mm')} mm)"]
    if failed:
        bits.append("FAILED — " + "; ".join(f"{c['check']}: {c['message']}" for c in failed[:3]))
    if warned:
        # P12 of 14 Dec 2026: every guideline that did not pass is named with its number and its limit, in the one
        # line a report shows. It used to print two and call the rest a count, so a third warning read as nothing.
        bits.append(f"{len(warned)} warning(s), guideline not met — " + "; ".join(
            f"{c['check']} {c.get('value')}{' ' + c.get('unit') if c.get('unit') else ''} "
            f"(limit {c.get('limit')}{' ' + c.get('unit') if c.get('unit') else ''}): {c['message']}"
            if c.get("value") is not None and c.get("limit") is not None else
            f"{c['check']}: {c['message']}" for c in warned))
    # E2: "every check that could be made passed" is forbidden while an applicable rule is not_checked — it
    # read as a clean pass over rules that never ran (briefs 40/41/43/99). The line always counts what
    # passed and names what is still unchecked; rules of another process (applicable=False) are not counted.
    checks = m.get("checks") or []
    passed = [c for c in checks if c.get("status") == "pass"]
    belum = [c for c in checks if c.get("status") == "not_checked" and c.get("applicable", True)]
    bits.append(f"{len(passed)} cek lulus, {len(belum)} belum dicek"
                + (": " + ", ".join(str(c.get("check") or c.get("id")) for c in belum) if belum else ""))
    return "Manufacturability (" + m.get("process", "?") + "/" + m.get("material", "?") + "): " + "; ".join(bits) + "."
