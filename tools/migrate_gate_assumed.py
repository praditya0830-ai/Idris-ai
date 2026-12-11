"""Move the gate recordings' `assumed` rows to the contract-row shape S1 of 11 Dec 2026 asks for.

The recordings in `tests/fixtures/gate_recipes/` were made by a live Claude writer before the rule that an
`assumed` row is a contract row (`kind` + `quote_or_name`). This tool rewrites each old row:

  * a scalar size (a length, a diameter, a count, a material) becomes an `assumed` row with its kind and name, so
    the judge measures it - the same row Claude writes today;
  * a value that is not a size the kernel can measure (a hole position, a phrase) becomes a `derived` row, which
    carries its reason and its numbers without adding a contract item nobody can measure;
  * a size written as "40 x 26" becomes two rows, one 40 and one 26.

Nothing invents a number: every value is the recording's own. The run is idempotent.

    python3 tools/migrate_gate_assumed.py            # rewrite the fixtures
    python3 tools/migrate_gate_assumed.py --check    # report what would change
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "gate_recipes")

# field words -> the kind the row gets. A diameter or a hole is a feature the kernel measures; a count is a count;
# everything else with a length is a dimension.
FEATURE = re.compile(r"diameter|hole|lubang|pocket|rongga|keyway|pasak", re.I)
COUNT = re.compile(r"teeth|count|jumlah|gigi", re.I)
MATERIAL = re.compile(r"material|bahan", re.I)
KEYWAY = re.compile(r"keyway|pasak", re.I)
# A gear module is arithmetic, not a length the kernel can read off the part: tip = module x (teeth + 2).
DERIVED_ONLY = re.compile(r"module", re.I)
# A position or an angle is not a size on the solid. Its row keeps its numbers in `derived`, with its reason.
POSITION = re.compile(r"position|posisi|_at|inset|start_deg|angle|sudut|corner", re.I)
# "40 x 26" is two sizes; "25/48" in a position row is not.
TWO_SIZES = re.compile(r"^\s*\d+(?:[.,]\d+)?\s*[x\u00d7]\s*\d+(?:[.,]\d+)?\s*$")


def kind_of(field: str, value) -> str:
    if MATERIAL.search(field):
        return "material"
    if COUNT.search(field):
        return "count"
    if FEATURE.search(field):
        return "feature"
    if isinstance(value, (int, float)):
        return "dimension"
    return "derived"


def numbers_in(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [float(value)]
    if isinstance(value, (list, tuple)):
        return [float(v) for v in value if isinstance(v, (int, float)) and not isinstance(v, bool)]
    text = str(value or "")
    found = re.findall(r"\d+(?:[.,]\d+)?", text)
    return [float(x.replace(",", ".")) for x in found]


def migrate_recipe(recipe: dict) -> bool:
    rows = recipe.get("assumed")
    if not isinstance(rows, list) or not rows:
        return False
    changed = False
    new_rows, derived = [], list(recipe.get("derived") or [])
    for n, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("kind"):
            new_rows.append(row)
            continue
        field = str(row.get("field") or f"assumed_{n + 1}")
        value = row.get("value")
        why = str(row.get("why") or "").strip()
        source = str(row.get("source") or "").strip()
        vals = numbers_in(value)
        kind = kind_of(field, value)
        # A position or an angle is not a size on the solid: that row goes to `derived`, where its numbers and its
        # reason stay, without becoming a diameter nobody built. A keyway keeps its pair of sizes, which the table
        # in `keyways.py` reads.
        if isinstance(value, (list, tuple)) and not KEYWAY.search(field):
            kind = "derived"
        if (POSITION.search(field) or DERIVED_ONLY.search(field)) and not KEYWAY.search(field):
            kind = "derived"
        if KEYWAY.search(field):
            new_rows.append({"id": row.get("id") or f"a{n + 1}", "kind": "feature", "quote_or_name": field,
                             "value": value, "unit": "mm", "why": why, "source": source})
            changed = True
            continue
        if kind == "derived" or not vals:
            # A phrase or a position: its numbers are the recipe's arithmetic, not a size on the solid.
            derived.append({"numbers": vals, "why": " ".join(x for x in (field + ":", why, source) if x).strip()})
        elif kind in ("dimension", "feature", "count") and isinstance(value, str) and TWO_SIZES.match(value):
            # "40 x 26" is two sizes, and the sketch uses both.
            for suffix, v in zip(("w", "h", "d"), vals):
                new_rows.append({"id": f"{row.get('id') or 'a' + str(n + 1)}-{suffix}", "kind": kind,
                                 "quote_or_name": f"{field} {suffix}", "value": v, "unit": "mm",
                                 "why": why, "source": source})
        else:
            new_rows.append({"id": row.get("id") or f"a{n + 1}", "kind": kind, "quote_or_name": field,
                             "value": vals[0], "unit": ("pcs" if kind == "count" else
                                                        "grade" if kind == "material" else "mm"),
                             "why": why, "source": source})
        changed = True
    # Two keyway rows (a width and a depth) are one keyway: the table in `keyways.py` matches the pair.
    keys = [r for r in new_rows if isinstance(r, dict) and KEYWAY.search(str(r.get("quote_or_name") or ""))]
    if len(keys) > 1:
        pair = [r.get("value") for r in keys]
        first = keys[0]
        new_rows = [r for r in new_rows if r not in keys] + [{
            "id": first.get("id") or "a-keyway", "kind": "feature", "quote_or_name": "keyway",
            "value": pair, "unit": "mm", "why": " ".join(str(r.get("why") or "") for r in keys).strip(),
            "source": " ".join(str(r.get("source") or "") for r in keys).strip()}]
    recipe["assumed"] = new_rows
    if derived:
        recipe["derived"] = derived
    if changed and "edited_by_hand" not in recipe:
        recipe["edited_by_hand"] = ("the `assumed` rows were rewritten to the contract-row shape of S1, "
                                    "11 Dec 2026; every value is the recording's own")
    return changed


def main(argv):
    check = "--check" in argv
    total = 0
    for path in sorted(glob.glob(os.path.join(FIXTURES, "*.json"))):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        touched = [i for i, r in enumerate(doc.get("recipes") or [])
                   if isinstance(r, dict) and migrate_recipe(r)]
        if touched:
            total += len(touched)
            print(f"{os.path.basename(path)}: recipes {touched}")
            if not check:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False, indent=1)
                    f.write("\n")
    print(f"{total} recipe(s) {'would change' if check else 'changed'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
