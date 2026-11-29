"""Reader for CalculiX's .frd result file.

Only the nodal datasets matter to the worker: `DISP` (U), `FORC` (RF) and
`STRESS` (S). The file is fixed width, and neighbouring negative numbers are
printed without a separator, so values are sliced by their 12-character fields
instead of being split on whitespace.

    -4  DISP        4    1
    -5  D1          1    2    1    0
    -1         1-1.23456E-03-2.34567E-02 ...
    -3
"""
from __future__ import annotations


class FrdError(ValueError):
    """The .frd file is missing or unreadable."""


def parse(path):
    """{dataset: {"components": [...], "values": {node_id: [...]}}} for nodal sets."""
    try:
        with open(path, "r", errors="replace") as fh:
            lines = fh.readlines()
    except OSError as ex:
        raise FrdError(f"CalculiX did not write a result file: {ex}")

    datasets = {}
    current = None
    components = []
    for line in lines:
        if line.startswith(" -4"):
            name = line[4:].split()[0] if len(line) > 4 else ""
            current = {"components": [], "values": {}}
            datasets[name] = current
            components = []
            continue
        if line.startswith(" -5"):
            if current is not None:
                name = line[4:].split()[0] if len(line) > 4 else ""
                components.append(name)
                current["components"] = components
            continue
        if line.startswith(" -3"):
            current = None
            continue
        if current is None or not line.startswith(" -1") or len(line) < 13:
            continue
        try:
            node = int(line[3:13])
        except ValueError:
            continue
        values = []
        for i in range(len(components)):
            field = line[13 + 12 * i: 25 + 12 * i]
            if not field.strip():
                break
            try:
                values.append(float(field.replace("D", "E")))
            except ValueError:
                break
        # CalculiX lists ALL (the magnitude) as a component but does not print it,
        # so a record may hold one value fewer than there are components. A
        # single-component set (NDTEMP, RFL) is one value, not three.
        if len(values) >= min(3, len(components)):
            current["values"][node] = values
    if not datasets:
        raise FrdError("the .frd file has no result datasets")
    return datasets


def displacement(datasets):
    """node -> [ux, uy, uz] from DISP (its ALL component is dropped)."""
    block = datasets.get("DISP")
    if not block:
        raise FrdError("the .frd file has no DISP dataset")
    return {node: values[:3] for node, values in block["values"].items() if len(values) >= 3}


def reactions(datasets):
    """node -> [rx, ry, rz] from FORC, or {} when RF was not requested."""
    block = datasets.get("FORC")
    if not block:
        return {}
    return {node: values[:3] for node, values in block["values"].items() if len(values) >= 3}


def stress(datasets):
    """node -> [sxx, syy, szz, sxy, syz, szx] from STRESS."""
    block = datasets.get("STRESS")
    if not block:
        raise FrdError("the .frd file has no STRESS dataset")
    return {node: values[:6] for node, values in block["values"].items()}


def temperature(datasets):
    """node -> temperature from NDTEMP, or {} when the run was not thermal.

    CalculiX names the nodal temperature dataset `NDTEMP` (the input keyword is
    `NT`, which is what you ask for in `*NODE FILE`).
    """
    block = datasets.get("NDTEMP") or datasets.get("NT")
    if not block:
        return {}
    return {node: values[0] for node, values in block["values"].items() if values}


def heat_flux_reactions(datasets):
    """node -> heat flow from RFL, or {} when it was not requested.

    Positive means heat flowing into the node from the element; the sum over a
    fixed-temperature node is the heat the support carried away, which is what
    the thermal energy balance checks.
    """
    block = datasets.get("RFL") or datasets.get("FLUX")
    if not block:
        return {}
    return {node: values[0] for node, values in block["values"].items() if values}


def von_mises(components):
    sxx, syy, szz, sxy, syz, szx = components[:6]
    return (
        0.5 * ((sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2)
        + 3.0 * (sxy ** 2 + syz ** 2 + szx ** 2)
    ) ** 0.5
