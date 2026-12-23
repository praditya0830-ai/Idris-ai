"""Gearbox parts as OCCT solids built from features (perintah solver G1-G4, 23 Dec 2026).

The old path builds the gearbox as meshes (assembly3d.py) and exports faceted STEP. This module builds
the same parts in OpenCascade as feature sequences, so a hole is a named feature, a gear flank is a
curve and the STEP is exact. The mesh path stays as the fallback until the drawings come from these
solids (G5); nothing here replaces it silently.

* G1 parts: involute spur gear (B-spline through the involute, radial line below the base circle,
  root and tip arcs; the trochoidal root fillet of a hobbed gear is not modelled and is said so),
  stepped shaft (one cylinder per step, fused), housing block with a flange and named tapped holes
  that follow the flange face when its thickness changes.
* G2 assembly: parts placed with a frame; interference = volume common to two parts above a
  tolerance, checked at rest and over a rotation of the gears that follows their ratio.
* G3 manufacturability on the solid: a hole that breaks out of its wall (the drilled volume not fully
  inside the material), and a gap between two bosses narrower than the smallest cutter.
* G4 exact STEP: written, read back, and accepted only if the volume and the number of cylindrical
  faces match; otherwise refused (never a silent faceted file).

Without OCP every entry point raises kernel.KernelUnavailable.
Units: mm, degrees for the pressure angle.
"""
from __future__ import annotations

import math
import os

from geometry import kernel

TAP_DRILL = {"M4": 3.3, "M5": 4.2, "M6": 5.0, "M8": 6.8, "M10": 8.5, "M12": 10.2}   # ISO 2306 coarse tap drills
MIN_LIGAMENT_MM = 1.0       # material left between a hole and the wall edge (manufacturing guideline, stated)


class Refused(ValueError):
    """The kernel (or a check before it) refused the feature; the message says why."""


# -- small OCP helpers --------------------------------------------------------------------------------
def _pnt(x, y, z=0.0):
    from OCP.gp import gp_Pnt
    return gp_Pnt(float(x), float(y), float(z))


def volume(shape):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, p)
    return abs(p.Mass())


def valid(shape):
    from OCP.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _common_volume(a, b):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    op = BRepAlgoAPI_Common(a, b)
    op.Build()
    if not op.IsDone():
        raise Refused("the kernel could not intersect the two parts")
    return volume(op.Shape())


def transformed(shape, rot_z_deg=0.0, translate=(0.0, 0.0, 0.0), axis_point=(0.0, 0.0, 0.0)):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax1, gp_Dir, gp_Trsf, gp_Vec
    t = gp_Trsf()
    if rot_z_deg:
        t.SetRotation(gp_Ax1(_pnt(*axis_point), gp_Dir(0, 0, 1)), math.radians(rot_z_deg))
    shape = BRepBuilderAPI_Transform(shape, t, True).Shape()
    m = gp_Trsf()
    m.SetTranslation(gp_Vec(*[float(v) for v in translate]))
    return BRepBuilderAPI_Transform(shape, m, True).Shape()


def _cylinder(x, y, z0, r, h):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir
    return BRepPrimAPI_MakeCylinder(gp_Ax2(_pnt(x, y, z0), gp_Dir(0, 0, 1)), float(r), float(h)).Shape()


def _box(x0, y0, z0, dx, dy, dz):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    return BRepPrimAPI_MakeBox(_pnt(x0, y0, z0), float(dx), float(dy), float(dz)).Shape()


def _array1_of_pnt():
    """TColgp_Array1OfPnt under whatever module this OCP build exposes it from."""
    import importlib
    import pkgutil
    import OCP
    for mod in ("OCP.TColgp", "OCP.NCollection"):
        try:
            m = importlib.import_module(mod)
        except Exception:
            continue
        if hasattr(m, "TColgp_Array1OfPnt"):
            return getattr(m, "TColgp_Array1OfPnt")
    hits = []
    for info in pkgutil.iter_modules(OCP.__path__):
        try:
            m = importlib.import_module("OCP." + info.name)
        except Exception:
            continue
        for n in dir(m):
            if n.endswith("Array1OfPnt"):
                hits.append("OCP.%s.%s" % (info.name, n))
                if n == "TColgp_Array1OfPnt":
                    return getattr(m, n)
    raise kernel.KernelUnavailable("no TColgp_Array1OfPnt in this OCP build (found: %s)" % ", ".join(hits[:10]))


def _bool(op, a, b):
    return kernel.boolean(op, a, b)


# -- G1: involute spur gear --------------------------------------------------------------------------
def _inv(a):
    return math.tan(a) - a


def gear_geometry(m, z, alpha_deg=20.0, x=0.0):
    """Pitch, base, tip and root radii: d = m z, d_b = d cos(alpha), d_a = m (z + 2 + 2x), d_f = m (z - 2.5 + 2x)
    (ISO 53 basic rack: addendum 1.0 m, dedendum 1.25 m)."""
    a = math.radians(alpha_deg)
    rp = m * z / 2.0
    return {"rp": rp, "rb": rp * math.cos(a), "ra": rp + m * (1.0 + x), "rf": rp - m * (1.25 - x), "alpha": a}


def involute_gear(m, z, b, alpha_deg=20.0, x=0.0, backlash_mm=0.0, bore_mm=0.0, flank_points=17):
    """Spur gear solid, axis +z from z = 0 to b, tooth 0 centred on +x. -> (shape, info)."""
    kernel.require()
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.gp import gp_Vec
    g = gear_geometry(m, z, alpha_deg, x)
    rp, rb, ra, rf, a = g["rp"], g["rb"], g["ra"], g["rf"], g["alpha"]
    # half tooth angle at the pitch circle, thinned by half the backlash on this gear
    psi_p = math.pi / (2 * z) + 2 * x * math.tan(a) / z - (backlash_mm / 2.0) / (2.0 * rp)

    def psi(r):
        r = max(r, rb)
        return psi_p + _inv(a) - _inv(math.acos(min(1.0, rb / r)))
    if psi(ra) <= 0:
        raise Refused(f"the tooth comes to a point below the tip circle (z {z}, x {x}): pointed teeth")
    r0 = max(rb, rf)
    rs = [r0 + (ra - r0) * i / (flank_points - 1) for i in range(flank_points)]
    wire = BRepBuilderAPI_MakeWire()

    used = []

    def spline(pts):
        """B-spline through the involute points. OCP 8 has no TColgp_Array1OfPnt binding; it takes a Python
        list for the NCollection array. If neither works, the flank is a chain of 3-point circular arcs
        (curves through the involute points, said so in info), never a polygon."""
        try:
            arr_cls = _array1_of_pnt()
            arr = arr_cls(1, len(pts))
            for i, p in enumerate(pts, start=1):
                arr.SetValue(i, p)
            used.append("B-spline through the involute")
            return [BRepBuilderAPI_MakeEdge(GeomAPI_PointsToBSpline(arr).Curve()).Edge()]
        except kernel.KernelUnavailable:
            pass
        try:
            curve = GeomAPI_PointsToBSpline(list(pts)).Curve()
            used.append("B-spline through the involute")
            return [BRepBuilderAPI_MakeEdge(curve).Edge()]
        except Exception:
            pass
        used.append("circular arcs through the involute points")
        out = []
        for i in range(0, len(pts) - 2, 2):
            out.append(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(pts[i], pts[i + 1], pts[i + 2]).Value()).Edge())
        return out

    def pol(r, ang):
        return _pnt(r * math.cos(ang), r * math.sin(ang))

    def arc(r, a0, a1):
        return BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(pol(r, a0), pol(r, (a0 + a1) / 2), pol(r, a1)).Value()).Edge()

    for k in range(z):
        phi = 2 * math.pi * k / z
        if rf < r0:
            wire.Add(BRepBuilderAPI_MakeEdge(pol(rf, phi - psi(r0)), pol(r0, phi - psi(r0))).Edge())
        for e in spline([pol(r, phi - psi(r)) for r in rs]):
            wire.Add(e)
        wire.Add(arc(ra, phi - psi(ra), phi + psi(ra)))
        for e in spline([pol(r, phi + psi(r)) for r in reversed(rs)]):
            wire.Add(e)
        if rf < r0:
            wire.Add(BRepBuilderAPI_MakeEdge(pol(r0, phi + psi(r0)), pol(rf, phi + psi(r0))).Edge())
        wire.Add(arc(rf, phi + psi(r0), phi + 2 * math.pi / z - psi(r0)))
    if not wire.IsDone():
        raise Refused("the tooth outline did not close")
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    shape = BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, float(b))).Shape()
    if bore_mm:
        shape = _bool("cut", shape, _cylinder(0, 0, -1, bore_mm / 2, b + 2))
    if not valid(shape):
        raise Refused("the gear solid is not valid")
    info = {"module_mm": m, "teeth": z, "face_width_mm": b, "pressure_angle_deg": alpha_deg, "profile_shift": x,
            "backlash_mm": backlash_mm, "d_mm": 2 * rp, "d_b_mm": 2 * rb, "d_a_mm": 2 * ra, "d_f_mm": 2 * rf,
            "flank": used[0] if used else "B-spline through the involute", "note": "trochoidal root fillet not modelled (radial line + root arc)"}
    return shape, info


def center_distance(m, z1, z2):
    return m * (z1 + z2) / 2.0


def mesh_phase_deg(z2):
    """Rotation of the wheel (at +x of the pinion) so a tooth gap faces the pinion's tooth 0."""
    return 180.0 + 180.0 / z2


# -- G1: shaft and housing ---------------------------------------------------------------------------
def stepped_shaft(segments):
    """segments: [(z0, z1, d)] along +z. -> (shape, expected volume)."""
    kernel.require()
    shape, expect = None, 0.0
    for z0, z1, d in segments:
        c = _cylinder(0, 0, z0, d / 2, z1 - z0)
        expect += math.pi * d * d / 4 * (z1 - z0)
        shape = c if shape is None else _bool("fuse", shape, c)
    return shape, expect


def tapped_hole(size, depth, at_xy, face_z, direction=-1):
    """A named tapped-hole feature: drilled to `depth` from the face at z = face_z."""
    if size not in TAP_DRILL:
        raise Refused(f"no tap drill on file for {size}")
    return {"feature": "tapped_hole", "thread": size, "drill_mm": TAP_DRILL[size], "depth_mm": float(depth),
            "at_xy": [float(v) for v in at_xy], "face_z": float(face_z), "direction": direction,
            "bottom_z": float(face_z) + direction * float(depth)}


def housing_block(W, H, wall, flange_t, holes=()):
    """A flanged block: base W x H x flange_t at z 0..flange_t with the holes drilled from its top face.

    holes: [{"size", "depth", "at_xy"}]. The holes are features of the flange face, so changing flange_t
    moves them with it. A hole too close to an edge (ligament below MIN_LIGAMENT_MM) is refused before
    any boolean, with the reason."""
    kernel.require()
    shape = _box(0, 0, 0, W, H, flange_t)
    feats = []
    for hspec in holes:
        f = tapped_hole(hspec["size"], hspec["depth"], hspec["at_xy"], flange_t)
        x, y = f["at_xy"]
        r = f["drill_mm"] / 2
        lig = min(x - r, W - x - r, y - r, H - y - r)
        if lig < MIN_LIGAMENT_MM:
            raise Refused(f"{f['thread']} hole at ({x:g}, {y:g}) leaves {lig:.2f} mm to the edge "
                          f"(< {MIN_LIGAMENT_MM:g} mm): the drill would break out; nothing was built")
        if f["depth_mm"] > flange_t - MIN_LIGAMENT_MM and hspec.get("blind", True):
            raise Refused(f"{f['thread']} hole {f['depth_mm']:g} mm deep in a {flange_t:g} mm flange leaves less than "
                          f"{MIN_LIGAMENT_MM:g} mm at the bottom; nothing was built")
        shape = _bool("cut", shape, _cylinder(x, y, f["bottom_z"], r, f["depth_mm"] + 0.5))
        feats.append(f)
    if not valid(shape):
        raise Refused("the housing solid is not valid")
    return shape, feats


def hole_in_wall(wall_t, wall_len, d, at, wall_height=40.0):
    """G1/G3 wrong case: a through hole Ø d across a wall wall_t thick at distance `at` from its end."""
    kernel.require()
    r = d / 2
    lig = at - r
    if lig < MIN_LIGAMENT_MM:
        raise Refused(f"Ø{d:g} hole {at:g} mm from the edge of a {wall_t:g} mm wall leaves {lig:.2f} mm "
                      f"(< {MIN_LIGAMENT_MM:g} mm): it breaks out of the wall; nothing was built")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir
    wall = _box(0, 0, 0, wall_len, wall_t, wall_height)
    drill = BRepPrimAPI_MakeCylinder(gp_Ax2(_pnt(at, -1, wall_height / 2), gp_Dir(0, 1, 0)), r, wall_t + 2).Shape()
    return _bool("cut", wall, drill)


# -- G2: interference --------------------------------------------------------------------------------
def interferences(parts, tol_mm3=1e-3, fits=()):
    """parts: {name: shape}. -> [{"a", "b", "volume_mm3"}] for every pair sharing more than tol_mm3.

    fits: pairs (a, b) that are meant to overlap (a screw thread in its tapped hole): listed as fits."""
    names = list(parts)
    found, fitted = [], []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            v = _common_volume(parts[names[i]], parts[names[j]])
            if v > tol_mm3:
                pair = {"a": names[i], "b": names[j], "volume_mm3": round(v, 4)}
                ((fitted if (names[i], names[j]) in fits or (names[j], names[i]) in fits else found)).append(pair)
    return found, fitted


def gear_pair_sweep(m, z1, z2, b, steps=6, backlash_mm=0.1):
    """Pinion at the origin, wheel at the centre distance; turn the pinion over one tooth pitch in `steps`,
    the wheel following the ratio z1/z2; -> worst common volume over the sweep."""
    p, _ = involute_gear(m, z1, b, backlash_mm=backlash_mm)
    w, _ = involute_gear(m, z2, b, backlash_mm=backlash_mm)
    a = center_distance(m, z1, z2)
    worst = 0.0
    for k in range(steps):
        th1 = 360.0 / z1 * k / steps
        th2 = mesh_phase_deg(z2) - th1 * z1 / z2
        pk = transformed(p, th1)
        wk = transformed(w, th2, (a, 0.0, 0.0))
        worst = max(worst, _common_volume(pk, wk))
    return {"center_distance_mm": a, "ratio": z2 / z1, "steps": steps, "worst_common_mm3": worst}


# -- G3: manufacturability on the solid --------------------------------------------------------------
def hole_breaks_out(solid, hole_tool):
    """True when the drilled volume is not fully inside the material (part of the drill is in air)."""
    v_tool = volume(hole_tool)
    v_in = _common_volume(solid, hole_tool)
    return v_in < v_tool * (1 - 1e-6), {"drill_mm3": round(v_tool, 3), "in_material_mm3": round(v_in, 3)}


def cutter_reach(boss_a, boss_b, cutter_d_min):
    """Gap between two bosses against the smallest cutter: -> (ok, gap_mm, point_mm)."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    d = BRepExtrema_DistShapeShape(boss_a, boss_b)
    if not d.IsDone():
        raise Refused("the kernel could not measure the gap")
    gap = float(d.Value())
    pa, pb = d.PointOnShape1(1), d.PointOnShape2(1)
    mid = [round((pa.X() + pb.X()) / 2, 3), round((pa.Y() + pb.Y()) / 2, 3), round((pa.Z() + pb.Z()) / 2, 3)]
    return gap >= cutter_d_min, gap, mid


# -- G4: exact STEP ----------------------------------------------------------------------------------
def count_cylinders(shape):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    return sum(1 for f in kernel.shapes_of(shape, "face")
               if BRepAdaptor_Surface(kernel.as_face(f)).GetType() == GeomAbs_Cylinder)


def export_step_checked(shape, path, rel_tol=1e-6):
    """Write STEP, read it back, compare volume and cylindrical faces; refuse a mismatch."""
    kernel.require()
    kernel.write_step(shape, path)
    back = kernel.read_step(path)
    v0, v1 = volume(shape), volume(back)
    c0, c1 = count_cylinders(shape), count_cylinders(back)
    if abs(v1 - v0) > rel_tol * max(v0, 1e-9) or c0 != c1:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise Refused(f"the STEP read back differs (volume {v0:.4f} -> {v1:.4f} mm3, cylinders {c0} -> {c1}): "
                      "export refused, no faceted file written instead")
    return {"path": path, "volume_mm3": round(v0, 4), "cylindrical_faces": c0, "exact": True}
