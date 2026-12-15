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
        folds.append({"fold_deg": round(fold, 3), "at": [round(float(x), 2) for x in at],
                      "length_mm": round(float(np.linalg.norm(P[hi[i]] - P[lo[i]])), 3),
                      "area_mm2": round(float(area[f0] + area[f1]), 3)})
    folds.sort(key=lambda r: -r["fold_deg"])
    big = [r for r in folds if r["fold_deg"] >= float(min_fold_deg)]
    return {"edges": int(len(lo)), "concave_edges": len(folds), "at_least_min_deg": len(big),
            "min_fold_deg": float(min_fold_deg),
            "max_fold_deg": folds[0]["fold_deg"] if folds else None,
            "sharpest_at": folds[0]["at"] if folds else None,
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
        return {**base, "status": "not_checked",
                "message": "no concave fold in this mesh: the part has no inside corner, so no corner radius "
                           "applies"}, f
    top = float(f["max_fold_deg"])
    if top < SHARP_FOLD_DEG:
        return {**base, "status": "not_checked", "max_fold_deg": top,
                "message": (f"the sharpest inside corner folds {top:g} deg, so the corner is already rounded or "
                            f"faceted; the radius cannot be separated from the facet size at this mesh "
                            f"tolerance, so no radius is claimed")}, f
    return {**base, "status": "warn", "value": 0.0, "max_fold_deg": top, "tool_radius_mm": limit,
            "at": f["sharpest_at"],
            "message": (f"sharp inside corner: two faces meet at {top:g} deg with no radius between them (at "
                        f"{f['sharpest_at']}). A round cutter leaves at least its own radius (R{limit:g} mm), so "
                        f"the drawing must state R >= {limit:g} mm; a sharp corner cannot be cut as drawn")}, f


def _check(cid, name, status, *, value=None, limit=None, unit=None, source=None, source_status=None, message="",
           extra=None):
    out = {"id": cid, "check": name, "status": status, "unit": unit, "message": message}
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


def measure(payload: dict) -> dict:
    """-> the measured part + the rule findings. Raises ValueError when the mesh cannot be used."""
    tri = triangles_from_input(payload)
    vol = mesh_volume(tri)
    if vol <= 0:
        raise ValueError("the geometry has no volume (is the mesh closed?)")
    process = str(payload.get("process") or "cnc").lower()
    material = str(payload.get("material") or "aluminium").lower()

    wall, _samp, per_sample, measured, res = wall_thickness(tri)
    checks: list[dict] = []

    # 1) minimum wall, from the rules table, against the thickness measured here
    limit_wall = (dfm_rules.WALL_MIN_MM.get(process) or {}).get(material)
    rule = dfm_rules.WALL_SOURCE.get(process) or {}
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
    if holes:
        rule_r = dfm_rules.check({"process": process, "material": material, "params": [], "holes": holes})
        drill = [c for c in rule_r["checks"] if c["id"] == "drill_size"]
        checks.extend(drill)
    else:
        checks.append(_check("drill_size", "hole diameters in the drill series", "not_checked",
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
            checks.append(_check(cid, cid, "not_checked", message=why))

    if process == "cast":
        dr = draft(tri, payload.get("pull_direction") or BUILD_DIR, float(payload.get("draft_deg") or 1.0))
        msg = (f"{100 * dr['area_fraction']:.1f} % of the surface ({dr['area_mm2']:g} mm2) is within "
               f"{dr['draft_deg']:g} deg of parallel to the pull direction, so it needs draft")
        checks.append(_check("draft", "draft on walls parallel to the pull", "warn" if dr["area_fraction"] else "pass",
                             value=dr["area_fraction"], unit="fraction",
                             source="Casting practice: 1-3 deg draft on walls parallel to the pull. A workshop "
                                    "guideline, not a clause in a standard.",
                             source_status=dfm_rules.UNVERIFIED, message=msg))
    else:
        dr = None
        checks.append(_check("draft", "draft", "not_checked", message="draft is a casting rule; this part is not cast"))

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
                                 value=ta["setups"], unit="count",
                                 source=TOOL_ACCESS_SOURCE, source_status=dfm_rules.VERIFIED,
                                 message=(f"{ta['setups']} setup(s) reach every face by line of sight: {axes_txt}"
                                          f" (a lower bound: the reach row judges the cutter length)"),
                                 extra={"setups": ta["setups"], "setup_axes": ta["setup_axes"]}))
        if ta is not None:
            corner, _folds = inside_corner_radius(tri, payload.get("tool_radius_mm"))
            checks.append(corner)
            pr = pocket_reach(tri, ax)
            try:
                tool_r = float(payload.get("tool_radius_mm"))
            except (TypeError, ValueError):
                tool_r = 0.0
            if tool_r <= 0:
                tool_r = dfm_rules.INSIDE_CORNER_MIN_MM
            tool_d = 2.0 * tool_r
            if not pr.get("depth_mm"):
                checks.append(_check("tool_reach", "tool reach (pocket depth against the cutter diameter)",
                                     "not_checked", unit="ratio",
                                     message=(f"the deepest surface a tool can see from above is the top face "
                                              f"itself, so there is no reach to compare with the cutter "
                                              f"diameter ({tool_d:g} mm)"), extra={"pocket_reach": pr}))
            else:
                ratio = pr["depth_mm"] / tool_d
                ok = ratio <= REACH_RATIO_MAX + 1e-9
                checks.append(_check("tool_reach", "tool reach (pocket depth against the cutter diameter)",
                                     "pass" if ok else "warn", value=round(ratio, 2), limit=REACH_RATIO_MAX,
                                     unit="ratio", source=REACH_SOURCE, source_status=dfm_rules.UNVERIFIED,
                                     message=(f"the deepest surface reached from above is {pr['depth_mm']:g} mm "
                                              f"below the top face (at {pr['at']}), {ratio:.2f} x the "
                                              f"{tool_d:g} mm cutter diameter" + (
                                                  "; within the usual 4x reach" if ok else
                                                  "; past 4x the tool deflects, so it needs a long-reach "
                                                  "cutter or a shallower pocket (a guideline, so this warns)")),
                                     extra={"pocket_reach": pr, "tool_d_mm": tool_d}))
    else:
        ta = None
        for cid, why in (("undercuts", "tool access is a machining rule; this part is not machined"),
                         ("inside_corner_radius", "the inside corner radius is a machining rule; this part is not "
                                                   "machined")):
            checks.append(_check(cid, cid.replace("_", " "), "not_checked", message=why))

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
        "pocket_reach": pr if ta is not None else None,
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
    verdict = "FAILED" if failed else ("OK WITH WARNINGS" if warned else "OK")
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
    if not failed and not warned:
        bits.append("every check that could be made passed")
    return "Manufacturability (" + m.get("process", "?") + "/" + m.get("material", "?") + "): " + "; ".join(bits) + "."
