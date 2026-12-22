"""gmsh front end: geometry in, a CalculiX-ready mesh out.

Three things here are easy to get wrong, so they are handled explicitly:

* **Element order.** gmsh's 10-node tetrahedron numbers its midside nodes
  differently from Abaqus/CalculiX's C3D10. The permutation is not hardcoded:
  `_tet10_permutation` finds which midside node sits on which corner-corner
  midpoint from the coordinates themselves, so a gmsh upgrade cannot silently
  write a mesh CalculiX reads as a negative Jacobian.
* **Face picking.** A click gives a point and a normal. A tolerance on the
  distance to that point would only catch triangles near the click, so the
  picker keeps the triangles within tolerance of the *plane* and then floods
  through shared edges from the nearest one: the whole face is selected, not a
  disc around the click.
* **Threading.** The gmsh API is process-global. The worker serves requests on
  threads, so every meshing call holds `GMSH_LOCK`; CalculiX itself runs as a
  separate process and is safe to call concurrently.
"""
from __future__ import annotations

import base64
import math
import os
import threading

import numpy as np

GMSH_LOCK = threading.Lock()

# gmsh element type numbers
_TRI3, _TRI6, _TET4, _TET10 = 2, 9, 4, 11

# Abaqus/CalculiX C3D10 edge order: 12, 23, 31, 14, 24, 34 (1-based corners).
_C3D10_EDGES = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))

# CalculiX/Abaqus tetrahedron faces, in the order of the S1..S4 labels. The
# numbers index the element's corner columns, not node ids.
_TET_FACES = ((0, 1, 2), (0, 3, 1), (1, 3, 2), (2, 3, 0))


class MeshError(ValueError):
    """Geometry or meshing failed; the message is shown to the engineer."""


class Selection:
    """A picked face: its nodes, the triangles it came from, and its area."""

    def __init__(self, nodes, triangles, area):
        self.nodes = nodes
        self.triangles = triangles
        self.area = float(area)

    def __len__(self):
        return len(self.nodes)


class Mesh:
    """Nodes, C3D10 connectivity, and the boundary triangles for picking/output."""

    def __init__(self, nodes, tets, surface3, surface6, order):
        self.nodes = nodes                  # (N, 3) float64, mm
        self.tets = tets                    # (M, 10) or (M, 4) int32, 0-based
        self.surface3 = surface3            # (S, 3) int32, corners only
        self.surface6 = surface6            # (S, 6) int32 or None
        self.order = order
        lo, hi = nodes.min(axis=0), nodes.max(axis=0)
        self.diagonal = float(np.linalg.norm(hi - lo)) or 1.0
        corners = nodes[surface3]
        self.normals = np.cross(corners[:, 1] - corners[:, 0],
                                corners[:, 2] - corners[:, 0])
        norm = np.linalg.norm(self.normals, axis=1, keepdims=True)
        self.normals = np.divide(self.normals, norm, out=np.zeros_like(self.normals),
                                 where=norm > 0)
        self.areas = 0.5 * norm.ravel()

    # -- picking -----------------------------------------------------------
    def _plane_triangles(self, point, normal, tol):
        """Triangles within `tol` of the plane through `point`, facing `normal`."""
        point = np.asarray(point, dtype=float)
        if point.shape != (3,):
            raise MeshError("face.point must be [x, y, z] in mm")
        centroids = self.nodes[self.surface3].mean(axis=1)
        if normal is None:
            near = np.linalg.norm(centroids - point, axis=1) <= tol
        else:
            n = np.asarray(normal, dtype=float)
            length = float(np.linalg.norm(n))
            if length == 0:
                raise MeshError("face.normal must not be zero")
            n = n / length
            distance = np.abs((centroids - point) @ n)
            near = (distance <= tol) & (self.normals @ n >= 0.5)
        if near.any():
            return near
        # A normal that points the other way is still the same face: a caller may
        # have taken it from a viewer with the opposite winding.
        if normal is not None:
            n = -np.asarray(normal, dtype=float) / float(np.linalg.norm(normal))
            distance = np.abs((centroids - point) @ n)
            near = (distance <= tol) & (self.normals @ n >= 0.5)
        return near

    def select_face(self, ref, tol_ratio=0.01):
        """Connected face containing the triangle nearest to `ref["point"]`."""
        if not isinstance(ref, dict) or "point" not in ref:
            raise MeshError("a face needs {\"point\": [x, y, z]} in mm")
        tol = float(ref.get("tol_mm") or tol_ratio * self.diagonal)
        near = self._plane_triangles(ref["point"], ref.get("normal"), tol)
        if not near.any():
            raise MeshError(
                "no surface within %.1f mm of the point you picked; raise face.tol_mm "
                "or check that the point is on the part" % tol)
        centroids = self.nodes[self.surface3].mean(axis=1)
        point = np.asarray(ref["point"], dtype=float)
        candidates = np.where(near)[0]
        seed = candidates[np.argmin(np.linalg.norm(centroids[candidates] - point, axis=1))]

        neighbours = self._edge_adjacency()
        chosen = np.zeros(len(self.surface3), dtype=bool)
        stack = [int(seed)]
        chosen[seed] = True
        while stack:
            tri = stack.pop()
            for other in neighbours.get(tri, ()):
                if near[other] and not chosen[other]:
                    chosen[other] = True
                    stack.append(other)

        tris = np.where(chosen)[0]
        nodes = np.unique(self.surface3[tris])
        if self.surface6 is not None:
            nodes = np.unique(self.surface6[tris])
        return Selection(nodes, tris, self.areas[tris].sum())

    def select_line(self, ref, tol_ratio=0.01):
        """Nodes within `tol` of the infinite line through `point` along `direction`."""
        if not isinstance(ref, dict) or "point" not in ref or "direction" not in ref:
            raise MeshError("a line needs {\"point\": [x, y, z], \"direction\": [x, y, z]}")
        tol = float(ref.get("tol_mm") or tol_ratio * self.diagonal)
        p = np.asarray(ref["point"], dtype=float)
        d = np.asarray(ref["direction"], dtype=float)
        length = float(np.linalg.norm(d))
        if length == 0:
            raise MeshError("line.direction must not be zero")
        d = d / length
        rel = self.nodes - p
        perpendicular = rel - np.outer(rel @ d, d)
        nodes = np.where(np.linalg.norm(perpendicular, axis=1) <= tol)[0]
        if len(nodes) == 0:
            raise MeshError("no nodes within %.1f mm of that line" % tol)
        return Selection(nodes, np.zeros(0, dtype=int), 0.0)

    def _edge_adjacency(self):
        cached = getattr(self, "_adj", None)
        if cached is not None:
            return cached
        edges = {}
        tri = self.surface3
        for i, (a, b, c) in enumerate(tri):
            for u, v in ((a, b), (b, c), (c, a)):
                edges.setdefault((int(u), int(v)) if u < v else (int(v), int(u)), []).append(i)
        adj = {}
        for tris in edges.values():
            for t in tris:
                adj.setdefault(t, set()).update(x for x in tris if x != t)
        self._adj = adj
        return adj

    # -- loads -------------------------------------------------------------
    def traction_weights(self, selection):
        """Consistent nodal weights for a uniform traction over picked triangles.

        For a 6-node triangle the integral of the corner shape functions is zero,
        so a uniform pressure puts p*A/3 on each midside node and nothing on the
        corners. Using the weights rather than an equal split keeps the total
        force exact on a quadratic mesh.
        """
        weights = {}
        if self.surface6 is not None:
            if len(self.surface6) != len(self.surface3):
                raise MeshError("the quadratic and linear boundary triangles are out of "
                                "step; gmsh returned mixed surface element orders")
            for tri in selection.triangles:
                nodes = self.surface6[tri]
                share = self.areas[tri] / 3.0
                for n in nodes[3:]:
                    weights[int(n)] = weights.get(int(n), 0.0) + share
                for n in nodes[:3]:             # a vertex is shared by several triangles
                    weights.setdefault(int(n), 0.0)
        else:
            for tri in selection.triangles:
                share = self.areas[tri] / 3.0
                for n in self.surface3[tri]:
                    weights[int(n)] = weights.get(int(n), 0.0) + share
        return weights

    def element_faces(self, triangles):
        """Map boundary triangles to `(0-based element index, face label 1..4)`.

        `*DLOAD`/`*DFLUX`/`*FILM` need element faces, not a list of nodes. A
        boundary triangle's three corners identify exactly one solid face, so the
        mapping is done by sorted corner ids rather than by hoping the two meshes
        are ordered the same way. The label order was measured against CalculiX
        2.24: S1 = corners 1-2-3, S2 = 1-2-4, S3 = 2-3-4, S4 = 1-3-4 (Abaqus).
        """
        tris = np.asarray(triangles, dtype=np.int64)
        if tris.size == 0:
            return []
        corners = self.tets[:, :4].astype(np.int64)
        base = np.int64(len(self.nodes) + 1)
        marked = np.sort(self.surface3[tris], axis=1)
        wanted = (marked[:, 0] * base + marked[:, 1]) * base + marked[:, 2]
        found = {}
        for face, (i, j, k) in enumerate(_TET_FACES, start=1):
            tri = np.sort(corners[:, [i, j, k]], axis=1)
            keys = (tri[:, 0] * base + tri[:, 1]) * base + tri[:, 2]
            hits = np.flatnonzero(np.isin(keys, wanted))
            for element in hits:
                found.setdefault(int(keys[element]), (int(element), face))
        if len(found) != len(np.unique(wanted)):
            raise MeshError("could not match every loaded boundary triangle to a solid face")
        return [found[key] for key in sorted(found)]


# -- geometry builders ------------------------------------------------------
def box_builder(length, width, height, origin=(0.0, 0.0, 0.0)):
    def build(gmsh):
        gmsh.model.occ.addBox(origin[0], origin[1], origin[2], length, width, height)
        gmsh.model.occ.synchronize()
    return build


def step_builder(path):
    def build(gmsh):
        try:
            gmsh.model.occ.importShapes(path)
            gmsh.model.occ.synchronize()
        except Exception as ex:
            raise MeshError(f"gmsh could not read the STEP file: {ex}")
        if not gmsh.model.getEntities(3):
            raise MeshError("the STEP file has no solid volume; export it as a solid, not a shell")
    return build


STL_FACE_ANGLE = 0.7      # 40 degrees: split patches at an edge sharper than this, so each planar face stays a face


def stl_builder(path):
    def build(gmsh):
        try:
            gmsh.merge(path)
            gmsh.model.mesh.removeDuplicateNodes()
            # Without this, createGeometry answers "Invalid exterior boundary mesh for parametrization" on a closed,
            # manifold box (measured 13 Dec 2026, gmsh 4.15.2): the surface mesh was never classified into patches,
            # so the reparametrisation had no boundary to work from. classifySurfaces is the documented step between
            # a merged STL and createGeometry.
            gmsh.model.mesh.classifySurfaces(STL_FACE_ANGLE, True, True, math.pi)
            gmsh.model.mesh.createGeometry()
            gmsh.model.geo.synchronize()
        except Exception as ex:
            raise MeshError(f"gmsh could not read the STL file: {ex}")
        surfaces = gmsh.model.getEntities(2)
        if not surfaces:
            raise MeshError("the STL file has no triangles")
        loop = gmsh.model.geo.addSurfaceLoop([s[1] for s in surfaces])
        gmsh.model.geo.addVolume([loop])
        gmsh.model.geo.synchronize()
    return build


def write_geometry_file(payload, workdir):
    """Materialise `geometry.step_b64` / `stl_b64` (or plain text) into `workdir`."""
    geometry = payload.get("geometry") or {}
    if not isinstance(geometry, dict):
        raise MeshError("geometry must be an object")
    for key, suffix, builder in (("step_b64", ".step", step_builder),
                                 ("step", ".step", step_builder),
                                 ("stl_b64", ".stl", stl_builder),
                                 ("stl", ".stl", stl_builder)):
        value = geometry.get(key) if key in geometry else payload.get(key)
        if not value:
            continue
        path = os.path.join(workdir, "part" + suffix)
        try:
            if key.endswith("_b64"):
                data = base64.b64decode(value, validate=True)
            else:
                data = value.encode() if isinstance(value, str) else bytes(value)
        except Exception as ex:
            raise MeshError(f"{key} is not valid base64: {ex}")
        with open(path, "wb") as fh:
            fh.write(data)
        return builder(path)
    return None


# -- meshing ---------------------------------------------------------------
def _nodes_and_elements(gmsh):
    tags, coords, _ = gmsh.model.mesh.getNodes()
    tags = np.asarray(tags, dtype=np.int64)
    nodes = np.asarray(coords, dtype=float).reshape(-1, 3)
    tag_to_index = {int(t): i for i, t in enumerate(tags)}

    etypes, _, enodes = gmsh.model.mesh.getElements(3)
    if not etypes:
        raise MeshError("gmsh produced no volume elements; the geometry may not be a closed solid")
    tets = None
    order = 1
    for etype, conn in zip(etypes, enodes):
        if etype == _TET10:
            tets = np.asarray(conn, dtype=np.int32).reshape(-1, 10)
            order = 2
            break
        if etype == _TET4 and tets is None:
            tets = np.asarray(conn, dtype=np.int32).reshape(-1, 4)
    if tets is None:
        raise MeshError("gmsh only produced non-tetrahedral elements; the worker solves C3D10/C3D4")
    renumber = np.vectorize(lambda t: tag_to_index[int(t)], otypes=[np.int32])
    tets = renumber(tets)

    # Keep the first- and second-order boundary triangles from the same element
    # blocks. gmsh may return several blocks per type; taking the corners from
    # one block and the midside nodes from another shifts every face index and
    # turns a pressure load into an IndexError.
    stypes, _, snodes = gmsh.model.mesh.getElements(2)
    tri6, tri3 = [], []
    for stype, conn in zip(stypes, snodes):
        arr = np.asarray(conn, dtype=np.int32)
        if stype == _TRI6:
            tri6.append(renumber(arr.reshape(-1, 6)))
        elif stype == _TRI3:
            tri3.append(renumber(arr.reshape(-1, 3)))
    if tri6:
        surface6 = np.vstack(tri6)
        surface3 = surface6[:, :3]
    elif tri3:
        surface6 = None
        surface3 = np.vstack(tri3)
    else:
        raise MeshError("gmsh produced no boundary triangles")

    if order == 2:
        tets = tets[:, _tet10_permutation(nodes, tets[0])]
    return nodes, tets, surface3, surface6, order


def _tet10_permutation(nodes, first):
    """Column order that turns gmsh's tet10 into Abaqus/CalculiX's C3D10."""
    corners = first[:4]
    out = [0, 1, 2, 3]
    for a, b in _C3D10_EDGES:
        midpoint = (nodes[corners[a]] + nodes[corners[b]]) / 2.0
        distances = np.linalg.norm(nodes[first[4:]] - midpoint, axis=1)
        k = int(np.argmin(distances))
        if distances[k] > 1e-6 * (1.0 + np.linalg.norm(midpoint)):
            raise MeshError("could not match gmsh's midside nodes to C3D10 edges")
        out.append(4 + k)
    if len(set(out)) != 10:
        raise MeshError("gmsh's 10-node tetrahedron does not match C3D10 connectivity")
    return out


def _local_sizes(gmsh, refine, size_mm):
    """Refine the mesh around picked points with a background size field.

    A uniform mesh cannot resolve a stress concentration or a point where a
    benchmark is read, so `refine` puts a ball of smaller elements around each
    point and lets the size grow back to `size_mm` over `radius_mm`. Only the
    ball's interior is refined; the rest of the part keeps the uniform size.
    """
    fields = []
    for i, item in enumerate(refine, start=1):
        gmsh.model.mesh.field.add("Ball", i)
        gmsh.model.mesh.field.setNumber(i, "XCenter", item["point"][0])
        gmsh.model.mesh.field.setNumber(i, "YCenter", item["point"][1])
        gmsh.model.mesh.field.setNumber(i, "ZCenter", item["point"][2])
        gmsh.model.mesh.field.setNumber(i, "Radius", item["radius_mm"])
        gmsh.model.mesh.field.setNumber(i, "Thickness", item["radius_mm"])
        gmsh.model.mesh.field.setNumber(i, "VIn", item["size_mm"])
        gmsh.model.mesh.field.setNumber(i, "VOut", size_mm)
        fields.append(i)
    smallest = len(refine) + 1
    gmsh.model.mesh.field.add("Min", smallest)
    gmsh.model.mesh.field.setNumbers(smallest, "FieldsList", fields)
    gmsh.model.mesh.field.setAsBackgroundMesh(smallest)
    # The background field is the only size source; otherwise gmsh keeps the
    # coarse size it inferred from the boundary curves.
    gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
    gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)


def geometry_mesh(builder, size_mm, order=2, refine=None, size_min_mm=None):
    """Mesh the geometry `builder(gmsh)` builds at roughly `size_mm`.

    `size_min_mm` lowers gmsh's floor below the default 0.2 * size_mm, so a refine
    ball can reach a contact zone that is far smaller than the part.
    """
    size_mm = float(size_mm)
    if not (size_mm > 0) or not math.isfinite(size_mm):
        raise MeshError("mesh.size_mm must be a positive number of millimetres")
    import gmsh

    with GMSH_LOCK:
        # interruptible=False: the default installs a SIGINT handler, which is only
        # allowed on the main thread. The worker meshes on request threads. gmsh
        # older than 4.11 has neither the flag nor isInitialized().
        try:
            gmsh.initialize(interruptible=False)
        except TypeError:
            gmsh.initialize()
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            if getattr(gmsh, "isInitialized", lambda: True)():
                gmsh.clear()
            gmsh.model.add("idris")
            builder(gmsh)
            gmsh.option.setNumber("Mesh.MeshSizeMax", size_mm)
            gmsh.option.setNumber("Mesh.MeshSizeMin",
                                  float(size_min_mm) if size_min_mm else size_mm * 0.2)
            gmsh.option.setNumber("Mesh.ElementOrder", int(order))
            if refine:
                _local_sizes(gmsh, refine, size_mm)
            gmsh.option.setNumber("Mesh.Optimize", 1)
            gmsh.option.setNumber("Mesh.HighOrderOptimize", 1)
            gmsh.option.setNumber("Mesh.Algorithm3D", 1)
            try:
                gmsh.model.mesh.generate(3)
            except Exception as ex:
                raise MeshError(f"gmsh could not mesh this geometry: {ex}")
            if not gmsh.model.mesh.getElements(3)[0]:
                raise MeshError("gmsh meshed the surfaces but not the volume; the solid may be open")
            return Mesh(*_nodes_and_elements(gmsh))
        finally:
            gmsh.finalize()
