"""P7 of 14 Dec 2026: the material block the Studio reads, so the browser never matches material words itself.

The Studio kept its own catalogue of nine materials and matched the brief's words against it. "baja (steel plate)"
matched nothing, so the part had no density and the mass printed as 0.0 g. The solver already resolves the material
(`materials.py`), names its grade and its standard, and carries the row of the contract with `resolved`; this module
turns that into one block on the variant's `cad`:

    material_resolved = {
        text, known, grade, standard, source,
        density_kg_m3, density_source,        # only from a sourced row, never a family guess
        provenance, assumed_why,              # "given" when the brief named the grade, "assumed" when it did not
    }

A material the table cannot name comes back `known: False` with the engineer's own words and no density, so the
Studio can say "Massa: belum dicek" instead of a measurement that was never made.
"""
from __future__ import annotations


def _material_item(contract):
    """The contract row that holds the material, or None."""
    items = (contract or {}).get("items") if isinstance(contract, dict) else None
    for it in items or []:
        if isinstance(it, dict) and str(it.get("kind") or "") == "material":
            return it
    return None


def _density(resolved, text):
    """(kg/m3, source) from a sourced row: the engine's exact row for this grade, or the row's own sourced density.

    A family value is never borrowed: a bronze does not get the brass row, an unknown steel does not get S235's.
    """
    import materials
    row = None
    try:
        row = materials.properties(resolved) if resolved else None
    except Exception:
        row = None
    if row and row.get("rho_kg_m3"):
        return float(row["rho_kg_m3"]), str(row.get("source_of_row") or row.get("source") or "")[:300]
    try:
        got = resolved if isinstance(resolved, dict) and resolved else materials.resolve(text)
    except Exception:
        return None, None
    rho = got.get("density_kg_m3") if isinstance(got, dict) else None
    if rho:
        return float(rho), str(got.get("density_source") or "")[:300]
    return None, None


def payload(cad, contract=None):
    """The `material_resolved` block for one variant, from the contract row when it has one."""
    import materials
    cad = cad if isinstance(cad, dict) else {}
    item = _material_item(contract)
    resolved = (item or {}).get("resolved") if isinstance(item, dict) else None
    resolved = resolved if isinstance(resolved, dict) else {}
    text = str((item or {}).get("value") or (item or {}).get("quote") or resolved.get("name")
               or cad.get("material") or "").strip()
    grade = resolved.get("grade") or cad.get("material_grade")
    known = bool(resolved.get("known")) if resolved else bool(cad.get("material_known") and grade)
    standard = resolved.get("standard") or cad.get("material_standard")
    source = resolved.get("source") or cad.get("material_source")
    if resolved or grade:
        rho, rho_src = _density(resolved or materials.resolve(str(grade or text)), str(grade or text))
    else:
        rho, rho_src = None, None
    prov = ""
    if isinstance(item, dict):
        prov = str(item.get("provenance") or "").strip()
        if not prov:
            label = str(item.get("label") or "").strip()
            prov = "assumed" if label == "assumed" else ("given" if label == "given" else "")
    assumed = bool(resolved.get("assumed")) or prov == "assumed" or str((item or {}).get("label")) == "assumed"
    if not prov:
        prov = "assumed" if (assumed or not known) else "given"
    return {
        "text": text[:120], "known": known, "grade": grade, "standard": standard, "source": source,
        "density_kg_m3": rho, "density_source": rho_src,
        "provenance": "assumed" if assumed else prov,
        "assumed_why": (resolved.get("assumed_why") or (item or {}).get("assumed_why")
                        or (None if not assumed else
                            f"the brief's material '{text}' is used as a grade of the IDRIS table; confirm it")),
    }


def attach(result, contract=None):
    """Write `material_resolved` on every variant's `cad` in a job result. Returns the same result."""
    if not isinstance(result, dict):
        return result
    contract = contract if isinstance(contract, dict) else result.get("contract")
    for row in result.get("variants") or result.get("concepts") or []:
        if not isinstance(row, dict):
            continue
        cad = row.get("cad")
        if isinstance(cad, dict):
            cad["material_resolved"] = payload(cad, contract)
    return result
