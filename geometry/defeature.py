"""IDRIS Reform: remove a fillet (or another blend face) from an imported STEP part.

The Studio's in-browser OCCT build has no BRepAlgoAPI_Defeaturing, so this runs on the
solver, whose OCCT (cadquery-ocp >= 7.7) has it. The faces to remove are named by a point
on each face (the Studio sends the point the engineer clicked), not by a face index,
because face order is not guaranteed to match between two OCCT builds.

What is refused, with the reason and the file left as it was:

* a point that lies on no face (farther than 0.01 mm from every face);
* a face that is not a blend: only cylinders, tori, cones, spheres and free-form
  (B-spline / Bezier) faces are removed; a plane is the body itself;
* a result that is not one valid solid (BRepCheck_Analyzer), or that the kernel did
  not finish;
* a volume that does not move the way the caller expects, when the caller gives the
  expected change (`expect_delta_mm3`, checked within 0.2 % of the part volume).

Units: mm.
"""
from __future__ import annotations

import base64
import os
import tempfile

from geometry import kernel

POINT_TOL_MM = 0.01
VOLUME_TOL = 0.002
BLEND_KINDS = ("Cylinder", "Torus", "Cone", "Sphere", "BSplineSurface", "BezierSurface",
               "SurfaceOfRevolution", "SurfaceOfExtrusion", "OffsetSurface", "OtherSurface")


class Refused(ValueError):
    """The edit was refused; the message says why and the original part is unchanged."""


def _surface_kind(face):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    import OCP.GeomAbs as GA
    t = BRepAdaptor_Surface(kernel.as_face(face)).GetType()
    for name in ("Plane", "Cylinder", "Cone", "Sphere", "Torus", "BezierSurface", "BSplineSurface",
                 "SurfaceOfRevolution", "SurfaceOfExtrusion", "OffsetSurface", "OtherSurface"):
        if getattr(GA, "GeomAbs_" + name, None) == t:
            return name
    return "OtherSurface"


def _distance(point, shape):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.gp import gp_Pnt
    v = BRepBuilderAPI_MakeVertex(gp_Pnt(*[float(c) for c in point])).Vertex()
    d = BRepExtrema_DistShapeShape(v, shape)
    if not d.IsDone():
        return float("inf")
    return float(d.Value())


def volume(shape):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return abs(props.Mass())


def valid(shape):
    from OCP.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def faces_at(shape, points):
    """For each point, the face it lies on: -> list of (face, kind, distance)."""
    faces = kernel.shapes_of(shape, "face")
    out = []
    for p in points:
        best = min(((f, _distance(p, f)) for f in faces), key=lambda fd: fd[1], default=(None, float("inf")))
        if best[0] is None or best[1] > POINT_TOL_MM:
            raise Refused("no face at %s (nearest %.4g mm): nothing was changed" % (list(p), best[1]))
        kind = _surface_kind(best[0])
        if kind not in BLEND_KINDS:
            raise Refused("the face at %s is a %s, not a fillet or blend: nothing was changed" % (list(p), kind.lower()))
        out.append((best[0], kind, best[1]))
    return out


def remove(shape, points, expect_delta_mm3=None):
    """Remove the faces at `points`. -> (new shape, report). Raises Refused."""
    kernel.require()
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    if not points:
        raise Refused("name at least one face to remove (a point on it)")
    if not valid(shape):
        raise Refused("the imported part is not a valid solid, so it cannot be edited")
    v0 = volume(shape)
    picked = faces_at(shape, points)
    algo = BRepAlgoAPI_Defeaturing()
    algo.SetShape(shape)
    for face, _, _ in picked:
        algo.AddFaceToRemove(kernel.as_face(face))
    algo.SetRunParallel(False)
    algo.Build()
    if not algo.IsDone():
        raise Refused("the kernel could not remove these faces (the faces around them cannot be extended "
                      "to close the gap): nothing was changed")
    result = algo.Shape()
    solids = kernel.shapes_of(result, "solid")
    if len(solids) != 1 or not valid(result):
        raise Refused("the result is not one valid solid: nothing was changed")
    v1 = volume(result)
    report = {"faces_removed": len(picked), "kinds": [k for _, k, _ in picked],
              "volume_before_mm3": round(v0, 4), "volume_after_mm3": round(v1, 4),
              "delta_mm3": round(v1 - v0, 4), "valid": True, "solids": 1,
              "kernel": "OCCT BRepAlgoAPI_Defeaturing (solver side)"}
    if expect_delta_mm3 is not None:
        err = abs((v1 - v0) - float(expect_delta_mm3))
        report["expected_delta_mm3"] = float(expect_delta_mm3)
        if err > VOLUME_TOL * v0:
            raise Refused("the volume changed by %.4g mm3, expected %.4g mm3 (0.2 %% of the part): nothing was "
                          "changed" % (v1 - v0, float(expect_delta_mm3)))
    return result, report


def remove_from_step_b64(step_b64, points, expect_delta_mm3=None):
    """STEP (base64) in, STEP (base64) out, with the report."""
    kernel.require()
    work = tempfile.mkdtemp(prefix="idris-defeature-")
    try:
        src = os.path.join(work, "in.step")
        with open(src, "wb") as fh:
            fh.write(base64.b64decode(step_b64))
        try:
            shape = kernel.read_step(src)
        except Exception as exc:
            raise Refused("the STEP could not be read (%s)" % exc)
        result, report = remove(shape, points, expect_delta_mm3)
        dst = os.path.join(work, "out.step")
        kernel.write_step(result, dst)
        with open(dst, "rb") as fh:
            out = base64.b64encode(fh.read()).decode()
        return out, report
    finally:
        for name in os.listdir(work):
            try:
                os.unlink(os.path.join(work, name))
            except OSError:
                pass
        os.rmdir(work)
