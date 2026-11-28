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


def write_static(path, mesh, material, constraints, loads, title="IDRIS static linear"):
    """Write `path`; `loads` maps a 0-based node index to [fx, fy, fz] in N."""
    element_type = "C3D10" if mesh.order == 2 else "C3D4"
    lines = ["*HEADING", title, "** written by the IDRIS FEA worker", "*NODE, NSET=NALL"]
    for i, (x, y, z) in enumerate(mesh.nodes, start=1):
        lines.append("%d, %s, %s, %s" % (i, _fmt(x), _fmt(y), _fmt(z)))

    lines.append("*ELEMENT, TYPE=%s, ELSET=EALL" % element_type)
    for i, element in enumerate(mesh.tets, start=1):
        nodes = [int(n) + 1 for n in element]
        lines.append("%d, %s" % (i, ", ".join(str(n) for n in nodes)))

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
        "*SOLID SECTION, ELSET=EALL, MATERIAL=MAT",
        "*STEP",
        "*STATIC",
        "*BOUNDARY",
    ]
    for name, dofs in names:
        for dof in dofs:
            lines.append("%s, %d, %d, 0.0" % (name, dof, dof))

    if loads:
        lines.append("*CLOAD")
        for node, force in sorted(loads.items()):
            for dof, value in enumerate(force, start=1):
                if abs(value) > 0.0:
                    lines.append("%d, %d, %s" % (int(node) + 1, dof, _fmt(value)))

    lines += ["*NODE FILE", "U, RF", "*EL FILE", "S", "*END STEP"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def deck_path(workdir, name="job"):
    return os.path.join(workdir, name + ".inp")
