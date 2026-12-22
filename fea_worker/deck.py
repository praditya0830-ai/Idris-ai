"""CalculiX input writer.

The worker writes one deck per request into its own temporary directory: nodes,
C3D10/C3D4 elements, an elastic material, displacement constraints and nodal
forces. Two CalculiX input rules are easy to trip over and are handled here:

* a line may not exceed 1320 characters, so long node sets are wrapped;
* reaction forces only appear in the .frd file when `RF` is requested.

Units are the caller's: the worker works in mm, N, MPa, tonne, s throughout.
"""
from __future__ import annotations

import os

PER_LINE = 8


def _chunks(values):
    values = list(values)
    return [values[i:i + PER_LINE] for i in range(0, len(values), PER_LINE)]


def _fmt(x):
    return "%.9g" % float(x)


def write_static(path, mesh, material, constraints, loads, pressures=None,
                 title="IDRIS static linear", thermal=None):
    """Write `path`; `loads` maps a 0-based node index to [fx, fy, fz] in N.

    `pressures` is a list of `{"faces": [(element, "S3"), ...], "magnitude": p}`.
    They are written as `*SURFACE` + `*DLOAD P` so CalculiX integrates the
    pressure with the face shape functions itself; a hand-made nodal split of a
    pressure is only ever an approximation of that load.

    `thermal` (optional) is `{"alpha": 1/K, "reference_c": T0, "temperatures": {node: T}}`
    with 0-based nodes. It adds `*EXPANSION` to the material, the stress-free state
    as `*INITIAL CONDITIONS, TYPE=TEMPERATURE` and the operating field as
    `*TEMPERATURE` inside the step, so CalculiX takes the thermal strain
    alpha * (T - T0) itself (CalculiX 2.x manual, *EXPANSION, *INITIAL CONDITIONS,
    *TEMPERATURE).
    """
    element_type = "C3D10" if mesh.order == 2 else "C3D4"
    lines = ["*HEADING", title, "** written by the IDRIS FEA worker", "*NODE, NSET=NALL"]
    for i, (x, y, z) in enumerate(mesh.nodes, start=1):
        lines.append("%d, %s, %s, %s" % (i, _fmt(x), _fmt(y), _fmt(z)))

    lines.append("*ELEMENT, TYPE=%s, ELSET=EALL" % element_type)
    for i, element in enumerate(mesh.tets, start=1):
        nodes = [int(n) + 1 for n in element]
        lines.append("%d, %s" % (i, ", ".join(str(n) for n in nodes)))

    surfaces = []
    for k, pressure in enumerate(pressures or [], start=1):
        name = pressure.get("name") or "PLOAD%d" % k
        surfaces.append((name, pressure))
        lines.append("*SURFACE, NAME=%s, TYPE=ELEMENT" % name)
        for element, face in pressure["faces"]:
            lines.append("%d, S%d" % (int(element) + 1, int(face)))

    names = []
    for k, constraint in enumerate(constraints, start=1):
        name = "NFIX%d" % k
        names.append((name, constraint["dofs"]))
        lines.append("*NSET, NSET=%s" % name)
        for chunk in _chunks(int(n) + 1 for n in constraint["nodes"]):
            lines.append(", ".join(str(n) for n in chunk))

    lines += [
        "*MATERIAL, NAME=MAT",
        "*ELASTIC",
        "%s, %s" % (_fmt(material["E_mpa"]), _fmt(material["nu"])),
    ]
    if thermal is not None:
        lines += ["*EXPANSION", _fmt(thermal["alpha"])]
    lines.append("*SOLID SECTION, ELSET=EALL, MATERIAL=MAT")
    if thermal is not None:
        lines += ["*INITIAL CONDITIONS, TYPE=TEMPERATURE", "NALL, %s" % _fmt(thermal["reference_c"])]
    lines += ["*STEP", "*STATIC", "*BOUNDARY"]
    for name, dofs in names:
        for dof in dofs:
            lines.append("%s, %d, %d, 0.0" % (name, dof, dof))

    for name, pressure in surfaces:
        lines.append("*DLOAD")
        lines.append("%s, P, %s" % (name, _fmt(pressure["magnitude"])))

    if loads:
        lines.append("*CLOAD")
        for node, force in sorted(loads.items()):
            for dof, value in enumerate(force, start=1):
                if abs(value) > 0.0:
                    lines.append("%d, %d, %s" % (int(node) + 1, dof, _fmt(value)))

    if thermal is not None:
        lines.append("*TEMPERATURE")
        for node, value in sorted(thermal["temperatures"].items()):
            lines.append("%d, %s" % (int(node) + 1, _fmt(value)))

    lines += ["*NODE FILE", "U, RF", "*EL FILE", "S", "*END STEP"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def deck_path(workdir, name="job"):
    return os.path.join(workdir, name + ".inp")


def write_thermal(path, mesh, conductivity, fixed, flux_groups, film_groups, generation=None,
                  title="IDRIS thermal steady"):
    """Write a `*HEAT TRANSFER, STEADY STATE` deck.

    `fixed` is `[{"nodes": [...], "value_c": float}]` (dof 11 is temperature).
    `flux_groups` is `[(face_label, [element, ...], mW_per_mm2)]` and
    `film_groups` is `[(face_label, [element, ...], sink_c, mW_per_mm2K)]`:
    CalculiX puts both on an *element face*, so the caller resolves the picked
    surface back to elements first (see `Mesh.element_faces`).
    """
    element_type = "C3D10" if mesh.order == 2 else "C3D4"
    lines = ["*HEADING", title, "** written by the IDRIS FEA worker", "*NODE, NSET=NALL"]
    for i, (x, y, z) in enumerate(mesh.nodes, start=1):
        lines.append("%d, %s, %s, %s" % (i, _fmt(x), _fmt(y), _fmt(z)))

    lines.append("*ELEMENT, TYPE=%s, ELSET=EALL" % element_type)
    for i, element in enumerate(mesh.tets, start=1):
        nodes = [int(n) + 1 for n in element]
        lines.append("%d, %s" % (i, ", ".join(str(n) for n in nodes)))

    names = []
    for k, item in enumerate(fixed, start=1):
        name = "NFIX%d" % k
        names.append((name, item["value_c"]))
        lines.append("*NSET, NSET=%s" % name)
        for chunk in _chunks(int(n) + 1 for n in item["nodes"]):
            lines.append(", ".join(str(n) for n in chunk))

    flux_sets = []
    for k, group in enumerate(flux_groups, start=1):
        name = "EFLUX%d" % k
        flux_sets.append((name, group))
        lines.append("*ELSET, ELSET=%s" % name)
        for chunk in _chunks(int(e) + 1 for e in group[1]):
            lines.append(", ".join(str(e) for e in chunk))

    film_sets = []
    for k, group in enumerate(film_groups, start=1):
        name = "EFILM%d" % k
        film_sets.append((name, group))
        lines.append("*ELSET, ELSET=%s" % name)
        for chunk in _chunks(int(e) + 1 for e in group[1]):
            lines.append(", ".join(str(e) for e in chunk))

    lines += [
        "*MATERIAL, NAME=MAT",
        "*CONDUCTIVITY",
        _fmt(conductivity),
        "*SOLID SECTION, ELSET=EALL, MATERIAL=MAT",
        "*STEP",
        "*HEAT TRANSFER, STEADY STATE",
        "*BOUNDARY",
    ]
    for name, value in names:
        lines.append("%s, 11, 11, %s" % (name, _fmt(value)))

    if flux_groups:
        lines.append("*DFLUX")
        for name, (label, _elements, value) in flux_sets:
            lines.append("%s, S%d, %s" % (name, int(label), _fmt(value)))
    if film_groups:
        lines.append("*FILM")
        for name, (label, _elements, sink, h) in film_sets:
            lines.append("%s, F%d, %s, %s" % (name, int(label), _fmt(sink), _fmt(h)))
    if generation is not None:
        lines += ["*DFLUX", "EALL, BF, %s" % _fmt(generation)]

    lines += ["*NODE FILE", "NT, RFL", "*END STEP"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return path
