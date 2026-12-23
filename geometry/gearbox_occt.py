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


ROOT_RHO_M = 0.38          # ISO 53:1998 basic rack profile A: tip radius of the generating rack 0.38 m
ROOT_DEDENDUM_M = 1.25     # ISO 53: dedendum of the gear = addendum of the rack 1.25 m


def root_profile(m, z, x=0.0, alpha_deg=20.0, backlash_mm=0.0, n_fillet=24, n_involute=17):
    """Tooth flank of a spur gear generated by an ISO 53 profile A rack (hob), as space half angle against radius.
    Fillet: the envelope of the rack's tip round (radius 0.38 m). At each rolling angle phi the generated point
    is where the round's normal passes through the pitch point (Willis), from the flat tip (phi0, on the root
    circle, tangent to it) to the round/flank tangent (phi1). Involute: exact, above where the fillet meets it
    (the form radius; with undercut the fillet crosses the involute higher up and the profile has a corner there).
    -> {"fillet": [(r, space_half_angle)], "involute_radii", "radii", "half_angle", "n_fillet", "form_radius",
        "undercut", "base_radius"}"""
    g = gear_geometry(m, z, alpha_deg, x)
    rp, rb, ra, rf, a = g["rp"], g["rb"], g["ra"], g["rf"], g["alpha"]
    psi_p = math.pi / (2 * z) + 2 * x * math.tan(a) / z - (backlash_mm / 2.0) / (2.0 * rp)
    w = (math.pi / z - psi_p) * rp                     # rack tooth half thickness on the rolling line
    rho = ROOT_RHO_M * m
    v_c = -(ROOT_DEDENDUM_M - x) * m + rho             # tip-round centre below the rolling line (v < 0)
    u_c = w + v_c * math.tan(a) - rho / math.cos(a)
    if u_c < -1e-9:
        raise Refused(f"the rack tip round does not fit (z {z}, x {x}): no generated root")
    h_f = -(v_c - rho * math.sin(a))                    # depth of the round/flank tangent point
    under = h_f > rp * math.sin(a) ** 2 + 1e-9
    los = rp * math.sin(a) - h_f / math.sin(a)
    r_form = rb if los <= 0 else math.hypot(rb, los)

    def s_inv(r):
        return math.pi / z - (psi_p + _inv(a) - _inv(math.acos(min(1.0, rb / r))))
    phi0 = -u_c / rp
    phi1 = (-v_c / math.tan(a) - u_c) / rp           # normal of the round along the flank normal (cos a, -sin a)
    fil = []
    for k in range(n_fillet + 1):
        ph = phi0 + (phi1 - phi0) * k / n_fillet
        cx, cy = u_c + rp * ph, rp + v_c                # round centre, fixed frame (pitch point at (0, rp))
        nx, ny = cx, cy - rp
        nn = math.hypot(nx, ny)
        qx, qy = cx + rho * nx / nn, cy + rho * ny / nn
        X, Y = qx * math.cos(ph) - qy * math.sin(ph), qx * math.sin(ph) + qy * math.cos(ph)
        r, th = math.hypot(X, Y), math.atan2(X, Y)
        if k > 0 and r < fil[-1][0]:
            break                                       # undercut: the trochoid turns back below the base circle
        if k > 0 and r >= r_form - 1e-9 and th <= s_inv(r) + 1e-12 and k < n_fillet:
            # the involute takes over: cut the fillet where it crosses the involute
            r0_, t0_ = fil[-1]
            d0, d1 = t0_ - (s_inv(r0_) if r0_ >= rb else t0_ + 1.0), th - s_inv(r)
            f_ = d0 / (d0 - d1) if d0 > 0 and d0 != d1 else 1.0
            fil.append((r0_ + f_ * (r - r0_), t0_ + f_ * (th - t0_)))
            break
        fil.append((r if k else rf, th))
    r_start = max(fil[-1][0], rb)
    inv_r = [r_start + (ra - r_start) * i / (n_involute - 1) for i in range(n_involute)]
    if math.pi / z - s_inv(ra) <= 0:
        raise Refused(f"the tooth comes to a point below the tip circle (z {z}, x {x}): pointed teeth")
    radii = [r for r, _ in fil] + inv_r
    half = [math.pi / z - th for _, th in fil] + [math.pi / z - s_inv(r) for r in inv_r]
    return {"fillet": fil, "involute_radii": inv_r, "radii": radii, "half_angle": half, "n_fillet": len(fil),
            "form_radius": r_form, "undercut": under, "base_radius": rb, "r_junction": r_start}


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
    tooth = root_profile(m, z, x, alpha_deg, backlash_mm)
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

    nf = tooth["n_fillet"]
    fr, fth = tooth["radii"][:nf], tooth["half_angle"][:nf]
    ir, ith = tooth["radii"][nf:], tooth["half_angle"][nf:]
    for k in range(z):
        phi = 2 * math.pi * k / z
        left = [pol(r, phi - t_) for r, t_ in zip(fr, fth)]
        left_inv = [pol(r, phi - t_) for r, t_ in zip(ir, ith)]
        if len(left) >= 2:
            for e in spline(left + ([left_inv[0]] if left_inv[0].Distance(left[-1]) > 1e-7 else [])):
                wire.Add(e)
        for e in spline(left_inv):
            wire.Add(e)
        wire.Add(arc(ra, phi - ith[-1], phi + ith[-1]))
        right_inv = [pol(r, phi + t_) for r, t_ in zip(reversed(ir), reversed(ith))]
        right = [pol(r, phi + t_) for r, t_ in zip(reversed(fr), reversed(fth))]
        for e in spline(right_inv):
            wire.Add(e)
        if len(right) >= 2:
            for e in spline(([right_inv[-1]] if right_inv[-1].Distance(right[0]) > 1e-7 else []) + right):
                wire.Add(e)
        wire.Add(arc(rf, phi + fth[0], phi + 2 * math.pi / z - fth[0]))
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
            "flank": used[0] if used else "B-spline through the involute",
            "root": f"trochoidal fillet generated by an ISO 53 profile A rack (tip radius {ROOT_RHO_M:g} m), "
                    f"involute from r {tooth['r_junction']:.3f} mm" + (" (undercut)" if tooth["undercut"] else "")}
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
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    names = list(parts)
    boxes = {}
    for n in names:
        bb = Bnd_Box()
        BRepBndLib.Add_s(parts[n], bb)
        boxes[n] = bb
    found, fitted = [], []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            if boxes[names[i]].IsOut(boxes[names[j]]):
                continue                     # bounding boxes apart: no common volume possible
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


# -- the gearbox of a variant, as named OCCT solids (G1), with G2/G3/G4/G5 on it ----------------------
ISO273_CLEARANCE = {"M4": 4.5, "M5": 5.5, "M6": 6.6, "M8": 9.0, "M10": 11.0, "M12": 13.5}   # ISO 273 medium series
DEFAULT_BACKLASH_MM = 0.1       # modelled normal backlash (assumed; the drawing's tolerance governs)


def _ring(x, y, z0, z1, d_in, d_out):
    outer = _cylinder(x, y, z0, d_out / 2, z1 - z0)
    if d_in <= 0:
        return outer
    return _bool("cut", outer, _cylinder(x, y, z0 - 1, d_in / 2, z1 - z0 + 2))


def _plate_with_holes(x0, y0, z0, x1, y1, z1, holes):
    s = _box(x0, y0, z0, x1 - x0, y1 - y0, z1 - z0)
    for hx, hy, hd in holes:
        s = _bool("cut", s, _cylinder(hx, hy, z0 - 1, hd / 2, z1 - z0 + 2))
    return s


def _fuse_all(shapes):
    out = None
    for s in shapes:
        out = s if out is None else _bool("fuse", out, s)
    return out


def build_gearbox(variant, backlash_mm=DEFAULT_BACKLASH_MM):
    """The variant's gearbox (layout of physics.variant_shafts.shaft_plan, the same plan assembly3d uses) as
    named OCCT solids. -> {"parts": {name: shape}, "features": [...], "plan": L, "fits": [(a, b)], "notes": [...]}"""
    kernel.require()
    from physics.variant_shafts import shaft_plan
    from physics.bolted_joint import METRIC
    design = variant["design"]
    plan = shaft_plan({"design": design, "kinematics": variant.get("kinematics", {}), "shaft": variant.get("shaft", {}),
                       "housing_params": variant.get("housing_params", {}), "loads": {}, "materials": variant.get("materials") or {}})
    if plan is None:
        raise Refused("no shaft + bearing design exists for this variant")
    L = plan["L"]
    m, b = float(design["module_mm"]), float(design["face_width_mm"])
    zp, zg, stages = int(design["pinion_teeth"]), int(design["gear_teeth"]), int(design["stages"])
    W, H, D, t, yc, tc = L["W"], L["H"], L["D"], L["wall_mm"], L["yc"], L.get("cover_mm", L["wall_mm"])
    inner = L["inner"]
    axes = [sh["x"] for sh in L["shafts"]]
    names = [sh["name"] for sh in L["shafts"]]
    parts, feats, fits, notes = {}, [], [], []
    brg_at = {"front": [], "back": [], "web": []}
    for si, ps in enumerate(plan["shafts"]):
        for br in ps["bearings"]:
            brg_at[br["seat"]].append((si, br))
    exit_shafts = {0: "front", len(names) - 1: "back"}
    holes = {w: [(axes[si], yc, float(br["D"])) for si, br in brg_at[w]] for w in ("front", "back")}

    # housing body: walls around the inner space, front wall integral for one stage, web for two
    z_body0 = 0.0 if stages == 1 else tc
    body = _box(0, 0, z_body0, W, H, (D - tc) - z_body0)
    body = _bool("cut", body, _box(inner["x0"], inner["y0"], inner["z0"], inner["x1"] - inner["x0"],
                                   inner["y1"] - inner["y0"], inner["z1"] - inner["z0"] + (tc if stages == 1 else 0)))
    if stages == 1:
        for hx, hy, hd in holes["front"]:
            body = _bool("cut", body, _cylinder(hx, hy, -1, hd / 2, tc + 2))
    else:
        web = L["web"]
        b_in = [br for si, br in brg_at["web"] if si == 0][0]
        b_out = [br for si, br in brg_at["web"] if si == len(names) - 1][0]
        # ribbed web as the mesh path: a plate across the section over the septum (web["plate"]) and a bearing
        # hub around the input/output axis over the whole web length (web["hub_d"])
        zp0, zp1 = web.get("plate", (web["z0"], web["z1"]))
        hub_r = float(web.get("hub_d", max(float(b_in["D"]), float(b_out["D"])) + 12.0)) / 2.0
        plate = _box(inner["x0"], inner["y0"], zp0, inner["x1"] - inner["x0"], inner["y1"] - inner["y0"], zp1 - zp0)
        plate = _bool("fuse", plate, _cylinder(axes[0], yc, web["z0"], hub_r, web["z1"] - web["z0"]))
        # pockets follow the bearings actually placed and the shaft ends (0.5 mm relief), so the septum
        # between them is what is left; none left -> refused
        sh_in, sh_out = L["shafts"][0], L["shafts"][-1]
        in_end = max(float(b_in["z"]) + float(b_in["B"]) / 2, float(sh_in["z1"]) + 0.5)
        out_start = min(float(b_out["z"]) - float(b_out["B"]) / 2, float(sh_out["z0"]) - 0.5)
        if in_end >= out_start:
            raise Refused(f"the web has no septum left between the input pocket (to z {in_end:g}) and the output "
                          f"pocket (from z {out_start:g})")
        plate = _bool("cut", plate, _cylinder(axes[0], yc, web["z0"] - 1, float(b_in["D"]) / 2, in_end - web["z0"] + 1))
        plate = _bool("cut", plate, _cylinder(axes[-1], yc, out_start, float(b_out["D"]) / 2, web["z1"] - out_start + 1))
        plate = _bool("cut", plate, _cylinder(axes[1], yc, web["z0"] - 1, float(L["web_hole_mm"]) / 2, web["z1"] - web["z0"] + 2))
        body = _bool("fuse", body, plate)
        notes.append(f"central web: plate z {zp0:g}-{zp1:g} mm across the section and a bearing hub Ø{2 * hub_r:g} mm, "
                     "with the two bearing pockets and the shaft hole (same layout as the mesh path)")
    # bearing bosses outside the walls
    for wall in ("front", "back"):
        for si, br in brg_at[wall]:
            B, Dbr = float(br["B"]), float(br["D"])
            wb = max(4.0, 0.12 * Dbr)
            out_len = max(0.0, B - tc)
            extra = 7.0 if exit_shafts.get(si) == wall else 3.0
            z_lo, z_hi = ((-(out_len + extra), 0.0) if wall == "front" else (D, D + out_len + extra))
            boss = _ring(axes[si], yc, z_lo, z_hi, Dbr, Dbr + 2 * wb)
            if exit_shafts.get(si) != wall:
                cap = (z_lo, z_lo + 3.0) if wall == "front" else (z_hi - 3.0, z_hi)
                boss = _bool("fuse", boss, _cylinder(axes[si], yc, cap[0], Dbr / 2, 3.0))
            parts[f"Boss ({names[si].lower()}, {wall})"] = boss
            if stages == 1 and wall == "front":
                fits.append((f"Boss ({names[si].lower()}, {wall})", "Housing"))
    # covers
    covers = [("back", D - tc, D)] if stages == 1 else [("front", 0.0, tc), ("back", D - tc, D)]
    for wall, c0, c1 in covers:
        parts[f"Cover ({wall})"] = _plate_with_holes(0, 0, c0, W, H, c1, holes[wall])
        for si, br in brg_at[wall]:
            fits.append((f"Boss ({names[si].lower()}, {wall})", f"Cover ({wall})"))
    # cover screws: tapped holes (named features) in columns of the body, clearance holes in the cover
    joints = plan.get("joints") or {}
    screws = {}
    for wall, c0, c1 in covers:
        j = joints.get(wall)
        if not j or not j.get("pass"):
            notes.append(f"{wall} cover joint not sized: no screws modelled")
            continue
        size, d = j["size"], METRIC[j["size"]][0]
        depth = float(j.get("pad_depth_mm") or 2.5 * d + 3)
        Ls = float(j.get("screw_length_mm") or tc + 2 * d)
        cols = []
        for (x0_, y0_, w_, h_) in (j.get("column_rects") or [[a_, b_, c_, c_] for a_, b_, c_ in j["columns"]]):
            z0_, z1_ = (c1, c1 + depth + 2) if wall == "front" else (c0 - depth - 2, c0)
            cols.append(_box(x0_, y0_, z0_, w_, h_, z1_ - z0_))
        # short screw pads along the walls and outside lugs (with the cover ears over them), as the mesh path
        pd_ = float(j.get("pad_depth_mm") or depth)
        for rect in (j.get("pads") or []) + (j.get("lugs") or []):
            x0_, y0_, w_, h_ = rect
            z0_, z1_ = (c1, c1 + pd_) if wall == "front" else (c0 - pd_, c0)
            cols.append(_box(x0_, y0_, z0_, w_, h_, z1_ - z0_))
        for x0_, y0_, w_, h_ in (j.get("lugs") or []):
            parts[f"Cover ({wall})"] = _bool("fuse", parts[f"Cover ({wall})"], _box(x0_, y0_, c0, w_, h_, c1 - c0))
        if cols:
            body = _bool("fuse", body, _fuse_all(cols))
        for k, (px, py) in enumerate(j["positions"]):
            face = c1 if wall == "front" else c0
            direction = 1 if wall == "front" else -1
            f = {"feature": "tapped_hole", "thread": size, "drill_mm": TAP_DRILL.get(size, 0.85 * d), "depth_mm": depth,
                 "at_xy": [px, py], "face_z": face, "direction": direction, "bottom_z": face + direction * depth,
                 "wall": wall}
            feats.append(f)
            z_lo = min(face, f["bottom_z"])
            body = _bool("cut", body, _cylinder(px, py, z_lo, f["drill_mm"] / 2, depth))
            parts[f"Cover ({wall})"] = _bool("cut", parts[f"Cover ({wall})"],
                                             _cylinder(px, py, c0 - 1, ISO273_CLEARANCE.get(size, d + 1) / 2, tc + 2))
            head = c0 if wall == "front" else c1
            z_s = (head - 0.0) if wall == "back" else head
            screw = _cylinder(px, py, (head - Ls) if wall == "back" else head, d / 2, Ls)
            name = f"Screw {size}x{Ls:g} ({wall} {k + 1})"
            screws[name] = screw
            fits.append((name, "Housing"))
            fits.append((name, f"Cover ({wall})"))
    # cover O-rings: a face-seal groove in each cover on the sealing land, the O-ring in it, drawn compressed
    # (cord width, groove depth), as the mesh path; sizes ISO 3601 / Parker static face seal
    from assembly3d import ORING_CORD, ORING_GROOVE_W, ORING_GROOVE_D, oil_ports
    lip = float((L.get("lip") or {}).get("width_mm", 3.0))
    c_ = (t + lip) / 2.0

    def frame(width, z0_, z1_):
        h_ = width / 2.0
        return _fuse_all([_box(c_ - h_, c_ - h_, z0_, W - 2 * c_ + width, width, z1_ - z0_),
                          _box(c_ - h_, H - c_ - h_, z0_, W - 2 * c_ + width, width, z1_ - z0_),
                          _box(c_ - h_, c_ + h_, z0_, width, H - 2 * c_ - width, z1_ - z0_),
                          _box(W - c_ - h_, c_ + h_, z0_, width, H - 2 * c_ - width, z1_ - z0_)])
    for wall, c0, c1 in covers:
        face = c1 if wall == "front" else c0
        g0, g1 = (face - ORING_GROOVE_D, face) if wall == "front" else (face, face + ORING_GROOVE_D)
        parts[f"Cover ({wall})"] = _bool("cut", parts[f"Cover ({wall})"], frame(ORING_GROOVE_W, g0, g1))
        parts[f"O-ring ({wall} cover)"] = frame(ORING_CORD, g0, g1)
        fits.append((f"O-ring ({wall} cover)", f"Cover ({wall})"))
        fits.append((f"O-ring ({wall} cover)", "Housing"))
    notes.append(f"O-rings drawn compressed in their grooves: {ORING_CORD:g} mm cord, groove {ORING_GROOVE_W:g} x "
                 f"{ORING_GROOVE_D:g} mm")
    # lip seals where a shaft leaves: in the outer {7} mm of the boss bore, on the shaft diameter outside the wall
    from physics.assembly_checks import DEFAULT_SEAL
    chosen = (variant.get("housing_params") or {}).get("seals") or {}
    for si, wall in exit_shafts.items():
        for sj, br in brg_at[wall]:
            if sj != si:
                continue
            B, Dbr = float(br["B"]), float(br["D"])
            out_len = max(0.0, B - tc)
            z_lo, z_hi = ((-(out_len + 7.0), 0.0) if wall == "front" else (D, D + out_len + 7.0))
            segs = plan["shafts"][si]["segments"]
            outside = [float(d_) for a_, b_, d_ in segs if (float(a_) < z_lo + 7.0 if wall == "front" else float(b_) > z_hi - 7.0)]
            d_sh = min(outside) if outside else float(br["d"])
            sz = (z_lo, z_lo + 7.0) if wall == "front" else (z_hi - 7.0, z_hi)
            nm = f"Seal {chosen.get(names[si]) or DEFAULT_SEAL} ({names[si].lower()})"
            parts[nm] = _ring(axes[si], yc, sz[0], sz[1], d_sh, Dbr)
            fits += [(nm, names[si]), (nm, f"Boss ({names[si].lower()}, {wall})")]
    # oil plugs at the positions the mesh path uses (assembly3d.oil_ports): threaded holes (tap drill, ISO 2306
    # fine pitch) through the wall / back cover and the plug (head + shank on the tap drill, thread not modelled)
    ports_out = []
    op = oil_ports(W, H, D, t, yc, m, zg, [(axes[si], br) for si, br in brg_at["back"]], joints.get("back") or {})
    drill = {"M16x1.5": 14.5, "M12x1.5": 10.5}
    for key, pt in op["ports"].items():
        if not pt:
            continue
        x_, y_, z_ = pt["at"]
        dr = drill[pt["thread"]]
        if pt["axis"] == "y":                          # breather on top: through the top wall
            from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
            from OCP.gp import gp_Ax2, gp_Dir
            def ycyl(r_, y0_, h_):
                return BRepPrimAPI_MakeCylinder(gp_Ax2(_pnt(x_, y0_, z_), gp_Dir(0, 1, 0)), r_, h_).Shape()
            body = _bool("cut", body, ycyl(dr / 2, H - t, t + 1))
            plug = _bool("fuse", ycyl(pt["head_r"], H, pt["head_h"]), ycyl(dr / 2, H - t, t))
            host = "Housing"
        else:                                          # drain / level: through the back cover
            cov = "Cover (back)"
            parts[cov] = _bool("cut", parts[cov], _cylinder(x_, y_, D - tc - 1, dr / 2, tc + 2))
            plug = _bool("fuse", _cylinder(x_, y_, D, pt["head_r"], pt["head_h"]), _cylinder(x_, y_, D - tc, dr / 2, tc))
            host = cov
        nm = f"Plug {pt['thread']} ({key})"
        parts[nm] = plug
        fits.append((nm, host))
        ports_out.append({"port": key, "thread": pt["thread"], "drill_mm": dr, "at": pt["at"], "part": nm})
    notes += op["warnings"]
    parts["Housing"] = body
    # shafts, gears, bearings
    mounts = ({0: [("Pinion", zp, L["z1"], 0.0)], 1: [("Gear", zg, L["z1"], 180.0 - 180.0 / zg)]} if stages == 1 else
              {0: [("Pinion (stage 1)", zp, L["z1"], 0.0)],
               1: [("Gear (stage 1)", zg, L["z1"], 180.0 - 180.0 / zg), ("Pinion (stage 2)", zp, L["z2"], 180.0)],
               2: [("Gear (stage 2)", zg, L["z2"], -180.0 / zg)]})
    for si, ps in enumerate(plan["shafts"]):
        segs = [(float(a_), float(b_), float(c_)) for a_, b_, c_ in ps["segments"]]
        sh, _ = stepped_shaft(segs)
        parts[names[si]] = transformed(sh, 0.0, (axes[si], yc, 0.0))
        for gname, zt, gz0, rot in mounts[si]:
            zone = [c_ for a_, b_, c_ in segs if a_ <= gz0 + 1e-6 and b_ >= gz0 + b - 1e-6]
            bore = zone[0] if zone else float(ps["seat_mm"])
            g, info = involute_gear(m, zt, b, backlash_mm=backlash_mm, bore_mm=bore)
            parts[gname] = transformed(transformed(g, rot), 0.0, (axes[si], yc, gz0))
            fits.append((gname, names[si]))
        for br in ps["bearings"]:
            nm = f"Bearing {br['designation']} ({names[si].lower()}, {br['seat']})"
            parts[nm] = _ring(axes[si], yc, br["z"] - br["B"] / 2, br["z"] + br["B"] / 2, float(br["d"]), float(br["D"]))
            fits += [(nm, names[si]), (nm, "Housing")] + [(nm, k) for k in parts if k.startswith("Boss") or k.startswith("Cover")]
    parts.update(screws)
    for k in [k for k in parts if k.startswith("Boss")]:
        fits.append((k, "Housing"))
    return {"parts": parts, "features": feats, "plan": L, "fits": fits, "notes": notes, "shaft_plan": plan["shafts"],
            "ports": ports_out,
            "ratio_from_teeth": (zg / zp) ** stages, "backlash_mm": backlash_mm, "stages": stages,
            "teeth": (zp, zg), "module_mm": m, "face_width_mm": b}


def section_diameters(shape, z, x, y, tol=1e-4):
    """G5: diameters of the circles a plane z = const cuts from the solid around (x, y): what a drawing's
    section A-A shows, taken from the solid (not a mesh slice)."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Circle
    from OCP.gp import gp_Dir, gp_Pln
    sec = BRepAlgoAPI_Section(shape, gp_Pln(_pnt(0, 0, z), gp_Dir(0, 0, 1)))
    sec.Build()
    out = set()
    for e in kernel.shapes_of(sec.Shape(), "edge"):
        c = BRepAdaptor_Curve(kernel.as_edge(e))
        if c.GetType() == GeomAbs_Circle:
            circ = c.Circle()
            loc = circ.Location()
            if math.hypot(loc.X() - x, loc.Y() - y) < 1e-3:
                out.add(round(2 * circ.Radius(), 4))
    return sorted(out)


def check_gearbox(gb, sweep_steps=4):
    """G2-G5 on a built gearbox. -> {"interferences", "fits", "gear_sweep", "ratio", "holes", "sections"}."""
    parts = gb["parts"]
    found, fitted = interferences(parts, fits=gb["fits"])
    sweeps = []
    zp, zg = gb["teeth"]
    r = gear_pair_sweep(gb["module_mm"], zp, zg, gb["face_width_mm"], steps=sweep_steps, backlash_mm=gb["backlash_mm"])
    sweeps.append(r)
    holes = []
    body = parts["Housing"]
    for f in gb["features"]:
        x, y = f["at_xy"]
        tool = _cylinder(x, y, min(f["face_z"], f["bottom_z"]), f["drill_mm"] / 2 + 1.0, f["depth_mm"])
        broke, info = hole_breaks_out(_bool("fuse", body, _cylinder(x, y, min(f["face_z"], f["bottom_z"]),
                                                                    f["drill_mm"] / 2, f["depth_mm"])), tool)
        holes.append({"thread": f["thread"], "at_xy": f["at_xy"], "wall": f["wall"],
                      "ok": not broke, "note": "1 mm of material around the drill checked", **info})
    sections = []
    seat = _fuse_all([parts[k] for k in parts if k == "Housing" or k.startswith("Boss") or k.startswith("Cover")])
    for name, shp in parts.items():
        if not name.startswith("Bearing"):
            continue
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        bb = Bnd_Box()
        BRepBndLib.Add_s(shp, bb)
        lo, hi = bb.CornerMin(), bb.CornerMax()
        x, y, z = (lo.X() + hi.X()) / 2, (lo.Y() + hi.Y()) / 2, (lo.Z() + hi.Z()) / 2
        D_model = round(hi.X() - lo.X(), 4)
        ds = section_diameters(seat, z, x, y)
        sections.append({"bearing": name, "z_mm": round(z, 3), "model_outer_mm": D_model, "section_mm": ds,
                         "match": any(abs(d - D_model) < 1e-3 for d in ds)})
    ratio = {"from_teeth": round(gb["ratio_from_teeth"], 6), "one_input_turn_gives_output_turns": round(1 / gb["ratio_from_teeth"], 6)}
    return {"interferences": found, "fits": fitted, "gear_sweep": sweeps, "ratio": ratio, "holes": holes, "sections": sections}


def gearbox_step(gb, path):
    """G4 for the whole gearbox: one compound, written, read back, checked."""
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    comp = TopoDS_Compound()
    bld = BRep_Builder()
    bld.MakeCompound(comp)
    for s in gb["parts"].values():
        bld.Add(comp, s)
    return export_step_checked(comp, path)


# -- G3: the shop rules of dfm_part, run on the solids -------------------------------------------------
MACHINED = ("Housing", "Cover")


def dfm_on_solids(gb, shop_profile=None, deflection=0.05):
    """Each machined part (housing, covers) is tessellated from its OCCT solid and judged by physics.dfm_part,
    the same rules and sources as the DFM panel: minimum wall, cutter access from the six setups (undercuts),
    pocket reach, inside corner radius, drill sizes. Gears are left out: the tooth root is hobbed or ground,
    not milled (a note for the shop). -> {part: {"verdict", "findings"}}"""
    from physics import dfm_part as dp
    out = {}
    for name, shp in gb["parts"].items():
        if not name.startswith(MACHINED):
            continue
        pos, idx = kernel.tessellate(shp, deflection=deflection)
        flat = [c for p in pos for c in p]
        payload = {"positions": flat, "indices": idx, "process": "cnc", "material": "aluminium"}
        if shop_profile:
            payload["shop_profile"] = shop_profile
        try:
            m = dp.measure(payload)
        except ValueError as e:
            out[name] = {"verdict": "not_checked", "error": str(e), "findings": []}
            continue
        rows = [{k: c.get(k) for k in ("id", "check", "status", "value", "limit", "unit", "message", "source", "at")}
                for c in m["checks"]]
        verdict = "fail" if m["failed"] else ("warn" if m["warned"] else "pass")
        out[name] = {"verdict": verdict, "findings": rows, "source": "physics.dfm_part on the OCCT solid's tessellation "
                     f"(deflection {deflection} mm)"}
    out["_note"] = "gear teeth not judged by milling rules: the tooth root is hobbed or ground"
    return out


# -- G5: views and section from the solid --------------------------------------------------------------
def _edges_2d(compound, deflection=0.05):
    """Polylines (x, y) of the edges of a projected (HLR) or planar compound."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    lines = []
    if compound is None or compound.IsNull():
        return lines
    for e in kernel.shapes_of(compound, "edge"):
        c = BRepAdaptor_Curve(kernel.as_edge(e))
        try:
            d = GCPnts_QuasiUniformDeflection(c, deflection)
            pts = [d.Value(i) for i in range(1, d.NbPoints() + 1)] if d.IsDone() else []
        except Exception:
            pts = []
        if len(pts) < 2:
            pts = [c.Value(c.FirstParameter()), c.Value(c.LastParameter())]
        lines.append([(p.X(), p.Y(), p.Z()) for p in pts])
    return lines


def hlr_view(shape, direction, up):
    """Visible edges of the solid seen along `direction` (hidden-line removal in OCCT, not a mesh)."""
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCP.gp import gp_Ax2, gp_Dir
    algo = HLRBRep_Algo()
    algo.Add(shape)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(_pnt(0, 0, 0), gp_Dir(*direction), gp_Dir(*up))))
    algo.Update()
    algo.Hide()
    hlr = HLRBRep_HLRToShape(algo)
    lines = []
    for comp in (hlr.VCompound(), hlr.OutLineVCompound()):
        lines += [[(p[0], p[1]) for p in pl] for pl in _edges_2d(comp)]
    return lines


def section_xz(shape, y):
    """Cut of the solid by the plane y = const (through the shaft axes): polylines in (x, z)."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.gp import gp_Dir, gp_Pln
    sec = BRepAlgoAPI_Section(shape, gp_Pln(_pnt(0, y, 0), gp_Dir(0, 1, 0)))
    sec.Build()
    return [[(p[0], p[2]) for p in pl] for pl in _edges_2d(sec.Shape())]


def _svg(views, title, notes):
    """One A3-sized SVG (420 x 297 mm) with the views placed side by side, scaled to fit."""
    import html
    W, H, m = 420.0, 297.0, 12.0
    boxes = []
    for name, lines in views:
        xs = [x for pl in lines for x, _ in pl] or [0, 1]
        ys = [y for pl in lines for _, y in pl] or [0, 1]
        boxes.append((name, lines, min(xs), max(xs), min(ys), max(ys)))
    cell_w = (W - m * (len(boxes) + 1)) / max(1, len(boxes))
    cell_h = H - 2 * m - 40
    scale = min(min(cell_w / max(1e-6, b[3] - b[2]), cell_h / max(1e-6, b[5] - b[4])) for b in boxes)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}">',
           f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" fill="none" stroke="black" stroke-width="0.5"/>',
           f'<text x="{m}" y="{H - 10}" font-size="5">{html.escape(title)}</text>']
    for k, (name, lines, x0, x1, y0, y1) in enumerate(boxes):
        ox = m + k * (cell_w + m)
        out.append(f'<text x="{ox:.2f}" y="{m + 4:.2f}" font-size="4">{html.escape(name)} (1:{1 / scale:.2f})</text>')
        for pl in lines:
            pts = " ".join(f"{ox + (x - x0) * scale:.3f},{m + 8 + (y1 - y) * scale:.3f}" for x, y in pl)
            out.append(f'<polyline points="{pts}" fill="none" stroke="black" stroke-width="0.25"/>')
    for i, n in enumerate(notes):
        out.append(f'<text x="{m}" y="{H - 34 + i * 5:.2f}" font-size="3.2">{html.escape(n)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def housing_drawing(gb, housing_material="Al7075-T6"):
    """G5: housing working drawing from the solid: front view (HLR), section A-A through the shaft axes, and the
    bearing seat dimensions read from that section with the fit the mesh drawing uses (physics/drawing.py:
    N7 in aluminium / magnesium, H7 otherwise). -> {"svg", "seats", "views"}"""
    parts = gb["parts"]
    seat = _fuse_all([parts[k] for k in parts if k == "Housing" or k.startswith("Boss") or k.startswith("Cover")])
    L = gb["plan"]
    fit = "N7" if str(housing_material).startswith(("Al", "A356", "Mg")) else "H7"
    seats = []
    for name, shp in parts.items():
        if not name.startswith("Bearing"):
            continue
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        bb = Bnd_Box()
        BRepBndLib.Add_s(shp, bb)
        lo, hi = bb.CornerMin(), bb.CornerMax()
        x, y, z = (lo.X() + hi.X()) / 2, (lo.Y() + hi.Y()) / 2, (lo.Z() + hi.Z()) / 2
        D_model = round(hi.X() - lo.X(), 4)
        ds = section_diameters(seat, z, x, y)
        on_dwg = min(ds, key=lambda d: abs(d - D_model)) if ds else None
        seats.append({"bearing": name, "x_mm": round(x, 3), "z_mm": round(z, 3), "model_mm": D_model,
                      "drawing_mm": on_dwg, "fit": fit, "callout": f"Ø{on_dwg:g} {fit}" if on_dwg else None,
                      "match": on_dwg is not None and abs(on_dwg - D_model) < 1e-3})
    front = hlr_view(seat, (0, 0, -1), (0, 1, 0))
    sec = section_xz(seat, L["yc"])
    notes = ["Views from the OCCT solid (hidden-line removal and a planar section), not from a mesh slice.",
             "Bearing seats (section A-A): " + "; ".join(f"{s['callout']} at x {s['x_mm']:g}, z {s['z_mm']:g}"
                                                         for s in seats if s["callout"]),
             f"Seat fit {fit} (as physics/drawing.py for this housing material); general tolerances ISO 2768-m."]
    svg = _svg([("Front view", front), ("Section A-A (y = %.1f)" % L["yc"], sec)], "Housing - IDRIS (OCCT)", notes)
    return {"svg": svg, "seats": seats, "views": {"front_polylines": len(front), "section_polylines": len(sec)}}


# -- G4: AP242 with semantic GD&T on the housing --------------------------------------------------------
def _enum(mod, cls, member):
    import importlib
    m = importlib.import_module(mod)
    c = getattr(m, cls, None)
    if c is not None and hasattr(c, member):
        return getattr(c, member)
    return getattr(m, member)


def _label_seq(*labels):
    import importlib
    for mod in ("OCP.collections", "OCP.TDF"):
        try:
            m = importlib.import_module(mod)
        except Exception:
            continue
        for name in ("Sequence_TDF_Label", "TDF_LabelSequence"):
            cls = getattr(m, name, None)
            if cls is not None:
                seq = cls()
                for label in labels:
                    seq.Append(label)
                return seq
    raise kernel.KernelUnavailable("no TDF label sequence binding in this OCP build")


def _link(fn, shape_label, attr_label):
    """XCAF link calls take one label on some OCP builds and a label sequence on others (OCP 8)."""
    try:
        return fn(shape_label, attr_label)
    except TypeError:
        return fn(_label_seq(shape_label), attr_label)


def housing_ap242(gb, path, tolerances=None):
    """The housing as STEP AP242 with its GD&T as semantic PMI (XCAF): datum A on the back joint face with its
    flatness, datum B on the output bore. Values from physics/gdt.py (#12 Datum). Read back: the file must carry the
    datum and the tolerance entities, or the export is refused. -> report"""
    kernel.require()
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString, TCollection_HAsciiString
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDimTolObjects import XCAFDimTolObjects_DatumObject, XCAFDimTolObjects_GeomToleranceObject
    from OCP.XCAFDoc import XCAFDoc_Datum, XCAFDoc_DocumentTool, XCAFDoc_GeomTolerance
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    housing = gb["parts"]["Housing"]
    L = gb["plan"]
    D, tc = L["D"], L.get("cover_mm", L["wall_mm"])
    tol = tolerances or {}
    flat = float(tol.get("joint_face_flatness_mm", 0.05))
    # faces: the back joint face (plane z = D - tc, normal +z) and the largest bore on the output axis
    joint, bore = None, None
    out_x = L["shafts"][-1]["x"]
    for f in kernel.shapes_of(housing, "face"):
        ad = BRepAdaptor_Surface(kernel.as_face(f))
        if ad.GetType() == GeomAbs_Plane and joint is None:
            pl = ad.Plane()
            loc, n = pl.Location(), pl.Axis().Direction()
            if abs(abs(n.Z()) - 1) < 1e-9 and abs(loc.Z() - (D - tc)) < 1e-6:
                joint = f
        elif ad.GetType() == GeomAbs_Cylinder:
            cy = ad.Cylinder()
            if abs(cy.Location().X() - out_x) < 1e-6 and (bore is None or cy.Radius() > bore[1]):
                bore = (f, cy.Radius())
    if joint is None:
        raise Refused("no back joint face found on the housing for datum A")
    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    app.InitDocument(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    dt = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    root = st.AddShape(housing, False)

    def datum(face, letter):
        fl = st.AddSubShape(root, face)
        dl = dt.AddDatum()
        attr = XCAFDoc_Datum.Set_s(dl)
        obj = XCAFDimTolObjects_DatumObject()
        obj.SetName(TCollection_HAsciiString(letter))
        attr.SetObject(obj)
        _link(dt.SetDatum, fl, dl)
        return fl, dl

    fa, da = datum(joint, "A")
    gl = dt.AddGeomTolerance()
    g = XCAFDoc_GeomTolerance.Set_s(gl)
    go = XCAFDimTolObjects_GeomToleranceObject()
    go.SetType(_enum("OCP.XCAFDimTolObjects", "XCAFDimTolObjects_GeomToleranceType",
                     "XCAFDimTolObjects_GeomToleranceType_Flatness"))
    go.SetValue(flat)
    g.SetObject(go)
    _link(dt.SetGeomTolerance, fa, gl)
    made = [{"datum": "A", "face": "back joint face", "flatness_mm": flat}]
    if bore is not None:
        datum(bore[0], "B")
        made.append({"datum": "B", "face": f"output bore Ø{2 * bore[1]:g}"})
    Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
    w = STEPCAFControl_Writer()
    modes = [n for n in ("SetGDTMode", "SetDimTolMode", "SetPMIMode") if hasattr(w, n)]
    if not modes:
        raise kernel.KernelUnavailable("this OCP build's STEPCAFControl_Writer has no GD&T mode setter")
    for n in modes:
        getattr(w, n)(True)
    w.Transfer(doc, STEPControl_AsIs)
    if w.Write(path) != IFSelect_RetDone:
        raise Refused("the AP242 writer failed")
    text = open(path, errors="replace").read().upper()
    has = {"schema_ap242": "AP242" in text or "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING" in text,
           "datum": "DATUM" in text, "flatness": "FLATNESS_TOLERANCE" in text}
    if not all(has.values()):
        raise Refused(f"the AP242 file does not carry the GD&T it was given ({has}): refused")
    return {"path": path, "gdt": made, "read_back": has, "source": "physics/gdt.py (#12 Datum); "
            + "; ".join(tol.get("assumptions", []))}


# -- G5 for the other parts: covers and shafts from the solid --------------------------------------------
def _bbox(shp):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    bb = Bnd_Box()
    BRepBndLib.Add_s(shp, bb)
    lo, hi = bb.CornerMin(), bb.CornerMax()
    return (lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z())


def cover_drawing(gb, name, housing_material="Al7075-T6"):
    """A bolted cover from its solid: view along the shaft axes (HLR) and section A-A through the axes; the
    bearing bores it carries are read from the solid and called out with the housing's seat fit
    (N7 in Al / Mg, H7 otherwise, as physics/drawing.py)."""
    from physics.iso286 import label as fit_label
    parts, L = gb["parts"], gb["plan"]
    cov = parts[name]
    fit = "N7" if str(housing_material).startswith(("Al", "A356", "Mg")) else "H7"
    lo, hi = _bbox(cov)
    zc = (lo[2] + hi[2]) / 2
    bores = []
    for sh in L["shafts"]:
        ds = section_diameters(cov, zc, sh["x"], L["yc"])
        if ds:
            d = max(ds)
            try:
                call = fit_label(d, fit)
            except Exception:
                call = f"\u00d8{d:g} {fit}"
            bores.append({"shaft": sh["name"], "x_mm": round(sh["x"], 3), "bore_mm": d, "fit": fit, "callout": call})
    view = hlr_view(cov, (0, 0, -1), (0, 1, 0))
    sec = section_xz(cov, L["yc"])
    notes = ["Views from the OCCT solid (hidden-line removal and a planar section), not from a mesh slice.",
             "Bores: " + ("; ".join(f"{b['callout']} at x {b['x_mm']:g}" for b in bores) or "none on this cover"),
             f"Thickness {hi[2] - lo[2]:.2f} mm; general tolerances ISO 2768-m."]
    svg = _svg([("View along the axes", view), ("Section A-A (y = %.1f)" % L["yc"], sec)], f"{name} - IDRIS (OCCT)", notes)
    return {"svg": svg, "bores": bores, "views": {"view_polylines": len(view), "section_polylines": len(sec)}}


def shaft_drawing(gb, si):
    """A shaft from its solid: side view (HLR), every step's diameter read back from a section of the solid at its
    middle, bearing seats called out k5 (d <= 40) / m5 as physics/drawing.py, datums A-B on the two seats and the
    seat runout of physics/gdt.py (IT5/2 total radial, SKF). A diameter that does not match the plan is reported."""
    from physics import gdt
    from physics.iso286 import label as fit_label
    L = gb["plan"]
    name = L["shafts"][si]["name"]
    shp = gb["parts"][name]
    ps = gb["shaft_plan"][si]
    x, y = L["shafts"][si]["x"], L["yc"]
    steps = []
    for a_, b_, d_ in ps["segments"]:
        a_, b_, d_ = float(a_), float(b_), float(d_)
        ds = section_diameters(shp, (a_ + b_) / 2, x, y)
        got = max(ds) if ds else None
        steps.append({"z0": a_, "z1": b_, "plan_mm": d_, "solid_mm": got, "match": got is not None and abs(got - d_) < 1e-3})
    seats = []
    brs = sorted(ps.get("bearings", []), key=lambda q: q["z"])
    for k, br in enumerate(brs):
        seg = next((g for g in steps if g["z0"] - 1e-6 <= float(br["z"]) <= g["z1"] + 1e-6), None)
        if not seg or seg["solid_mm"] is None:
            continue
        d = seg["solid_mm"]
        fit = "k5" if d <= 40 else "m5"
        tol = gdt.shaft_seat(d)
        seats.append({"bearing": br["designation"], "z_mm": float(br["z"]), "d_mm": d, "fit": fit,
                      "callout": fit_label(d, fit), "datum": "AB"[k] if len(brs) >= 2 and k < 2 else None,
                      "total_runout_mm": tol.get("seat_total_runout_mm"), "runout_ref": "A-B",
                      "tolerance_status": tol.get("status"), "source": tol.get("source")})
    # the shaft lies along z: view it from -y with x up, then turn the picture so the axis runs left to right
    view = [[(zz, xx) for xx, zz in pl] for pl in hlr_view(shp, (0, -1, 0), (1, 0, 0))]
    notes = ["Side view from the OCCT solid (hidden-line removal), not from a mesh.",
             "Steps (solid): " + ", ".join(f"\u00d8{s['solid_mm']:g} {s['z0']:g}-{s['z1']:g}" for s in steps if s["solid_mm"]),
             "Seats: " + "; ".join(f"{s['callout']} {s['bearing']}" + (f" datum {s['datum']}" if s["datum"] else "")
                                  + (f", total runout {s['total_runout_mm']:g} to A-B" if s["total_runout_mm"] else "") for s in seats),
             "Gear seats k6 with parallel key DIN 6885-A (keyway not modelled). General tolerances ISO 2768-m."]
    svg = _svg([("Side view", view)], f"{name} - IDRIS (OCCT)", notes)
    return {"svg": svg, "steps": steps, "seats": seats, "ok": all(s["match"] for s in steps)}


def drawings(gb, housing_material="Al7075-T6"):
    """Every sheet that comes from the solids: housing, each cover, each shaft. -> [{"sheet", "svg", ...}]"""
    out = []
    h = housing_drawing(gb, housing_material)
    out.append({"sheet": "housing", "title": "Housing", **h})
    for name in sorted(k for k in gb["parts"] if k.startswith("Cover")):
        d = cover_drawing(gb, name, housing_material)
        out.append({"sheet": "cover_" + name.split("(")[-1].rstrip(")").strip().lower(), "title": name, **d})
    for si, sh in enumerate(gb["plan"]["shafts"]):
        d = shaft_drawing(gb, si)
        out.append({"sheet": "shaft_" + str(si + 1), "title": sh["name"], **d})
    return out


def shaft_ap242(gb, si, path):
    """A shaft as STEP AP242 with semantic PMI: datums A and B on the two bearing seats and a total runout on each
    seat (physics/gdt.py: IT5/2, SKF), linked to the datums where this OCP build can link them. Read back: the file
    must carry the datums and the runout, or it is refused."""
    kernel.require()
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString, TCollection_HAsciiString
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDimTolObjects import XCAFDimTolObjects_DatumObject, XCAFDimTolObjects_GeomToleranceObject
    from OCP.XCAFDoc import XCAFDoc_Datum, XCAFDoc_DocumentTool, XCAFDoc_GeomTolerance
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    d = shaft_drawing(gb, si)
    seats = [s for s in d["seats"] if s["total_runout_mm"]]
    if len(seats) < 2:
        raise Refused("the shaft has fewer than two seats with a sourced runout: no datum system A-B")
    L = gb["plan"]
    name = L["shafts"][si]["name"]
    shp = gb["parts"][name]
    faces = []
    for s in seats[:2]:
        best = None
        for f in kernel.shapes_of(shp, "face"):
            ad = BRepAdaptor_Surface(kernel.as_face(f))
            if ad.GetType() != GeomAbs_Cylinder or abs(2 * ad.Cylinder().Radius() - s["d_mm"]) > 1e-3:
                continue
            lo, hi = _bbox(f)
            if lo[2] - 1e-6 <= s["z_mm"] <= hi[2] + 1e-6:
                best = f
                break
        if best is None:
            raise Refused(f"seat face \u00d8{s['d_mm']:g} at z {s['z_mm']:g} not found on the solid")
        faces.append(best)
    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    app.InitDocument(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    dt = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    root = st.AddShape(shp, False)
    runout = _enum("OCP.XCAFDimTolObjects", "XCAFDimTolObjects_GeomToleranceType",
                   "XCAFDimTolObjects_GeomToleranceType_TotalRunout")
    # one common datum A-B on both seat faces (the axis through the two seats, as the drawing calls it), position 1,
    # so the writer can build the datum system every runout needs
    fls = [st.AddSubShape(root, f) for f in faces]
    dl = dt.AddDatum()
    obj = XCAFDimTolObjects_DatumObject()
    obj.SetName(TCollection_HAsciiString("A-B"))
    if hasattr(obj, "SetPosition"):
        obj.SetPosition(1)
    XCAFDoc_Datum.Set_s(dl).SetObject(obj)
    try:
        dt.SetDatum(_label_seq(*fls), dl)
    except TypeError:
        for fl in fls:
            _link(dt.SetDatum, fl, dl)
    made, linked = [], True
    for fl, s in zip(fls, seats):
        gl = dt.AddGeomTolerance()
        go = XCAFDimTolObjects_GeomToleranceObject()
        go.SetType(runout)
        go.SetValue(float(s["total_runout_mm"]))
        XCAFDoc_GeomTolerance.Set_s(gl).SetObject(go)
        _link(dt.SetGeomTolerance, fl, gl)
        try:
            dt.SetDatumToGeomTol(dl, gl)
        except Exception:
            linked = False
        made.append({"datum": "A-B", "seat": s["callout"], "total_runout_mm": s["total_runout_mm"]})
    Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
    w = STEPCAFControl_Writer()
    modes = [n for n in ("SetGDTMode", "SetDimTolMode", "SetPMIMode") if hasattr(w, n)]
    if not modes:
        raise kernel.KernelUnavailable("this OCP build's STEPCAFControl_Writer has no GD&T mode setter")
    for n in modes:
        getattr(w, n)(True)
    w.Transfer(doc, STEPControl_AsIs)
    if w.Write(path) != IFSelect_RetDone:
        raise Refused("the AP242 writer failed")
    text = open(path, errors="replace").read().upper()
    has = {"datum": "DATUM" in text, "total_runout": "TOTAL_RUNOUT_TOLERANCE" in text}
    if not all(has.values()):
        raise Refused(f"the AP242 file does not carry the GD&T it was given ({has}): refused")
    return {"path": path, "shaft": name, "gdt": made, "datums_linked_to_runout": linked, "read_back": has,
            "source": seats[0]["source"]}


def solid_meshes(gb, deflection=0.1):
    """Each named solid tessellated for the viewer and the STL files. -> [{"name", "kind", "positions", "indices"}]"""
    def kind(n):
        if n.startswith(("Housing", "Cover", "Boss")):
            return "housing"
        if n.startswith("Bearing"):
            return "bearing"
        if n.startswith(("Pinion", "Gear")):
            return "gear"
        if n.startswith(("Screw", "Bolt")):
            return "fastener"
        if n.startswith(("Seal", "O-ring")):
            return "seal"
        if n.startswith("Plug"):
            return "plug"
        return "shaft" if "shaft" in n.lower() else "part"
    out = []
    for name, shp in gb["parts"].items():
        pos, idx = kernel.tessellate(shp, deflection=deflection)
        out.append({"name": name, "kind": kind(name), "positions": pos, "indices": idx})
    return out
