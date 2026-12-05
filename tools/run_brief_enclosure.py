"""Run the exact enclosure brief through the server kernel and print what the loop did.

    IDRIS_CAD_WORKER_URL=http://127.0.0.1:8080 python3 tools/run_brief_enclosure.py

The brief is Manus's, word for word (docs/uji-kontrak-dan-putaran-5des.md). The reading below is a fixture of the
same brief - no model is called - so the run is about the kernel, the contract and the loop, not about the
provider. The worker is the real one: `cad_worker_client` against `IDRIS_CAD_WORKER_URL`.
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import brief_contract
import cad_steps
import cad_worker_client
import design_loop

BRIEF = ("Design a 80 x 50 x 30 mm aluminium enclosure with R5 outer corners, a Ø15 mm through hole centered 20 mm "
         "from the short edge and 25 mm from the other datum, an internal pocket, and four corner fastener holes. "
         "Use AlMgSi 1 F31.")

# What a reader gets off this brief: the three sizes, the fillet, the datum hole, the pocket and the fastener group.
READ = {"object": "enclosure", "process": None, "material": "AlMgSi 1 F31", "shape_class": "prismatic",
        "parameters": [{"k": "length_mm", "value": 80, "unit": "mm", "quote": "80 x 50 x 30 mm"},
                       {"k": "width_mm", "value": 50, "unit": "mm", "quote": "80 x 50 x 30 mm"},
                       {"k": "height_mm", "value": 30, "unit": "mm", "quote": "80 x 50 x 30 mm"}],
        "features": [
            {"type": "fillet", "r": 5, "edges": "vertical", "quote": "R5 outer corners"},
            {"type": "hole", "count": 1, "d": 15, "at": [20, 25],
             "quote": "a Ø15 mm through hole centered 20 mm from the short edge and 25 mm from the other datum"},
            {"type": "pocket", "count": 1, "quote": "an internal pocket"},
            {"type": "hole", "count": 4, "d": "M6", "pattern": "corner", "quote": "four corner fastener holes"}],
        "requested_analyses": ["dfm"]}

# The recipe the brief asks for, with the two numbers it does not state written down as assumptions:
#   * the internal pocket is a closed cavity (not a window through the part) 30 x 20 mm, 20 mm deep, sited clear of
#     the datum hole and the fasteners, because the brief does not size or place it;
#   * a "corner fastener hole" with no size is M6, 6 mm in from each corner (inside the R5 corner, so the fillet
#     does not cut into the hole).
PLATE = {"length_mm": 80, "width_mm": 50, "thickness_mm": 30}
POCKET = {"w": 30, "h": 20, "depth": 20, "u": 40, "v": 15}
STEPS = [
    {"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 80, "Hh": 50, "plane": "XY", "u": 0, "v": 0}},
    {"id": "body", "type": "push", "p": {"dist": 30, "op": "add"}},
    {"id": "corners", "type": "edge", "p": {"mode": "fillet", "r": 5, "which": "vertical"}},
    {"id": "pocket", "type": "sketch", "p": {"prof": "rect", "W": POCKET["w"], "Hh": POCKET["h"], "plane": "XY",
                                             "at": "top", "u": POCKET["u"], "v": POCKET["v"]}},
    {"id": "pocket_cut", "type": "push", "p": {"dist": -POCKET["depth"], "op": "cut"}},
    # 20 mm from the short (50 mm) edge and 25 mm from the other datum, on the plate that starts at the origin.
    # The corner fasteners sit 6 mm in from each corner: inside the R5 corner's own radius, so the fillet does not
    # cut into the hole, and still a corner hole by the brief's own reading.
    {"id": "datum", "type": "hole", "p": {"D": 15, "x": 20, "y": 25, "depthMode": "thru"}},
    {"id": "corner1", "type": "hole", "p": {"D": 6, "x": 6, "y": 6, "depthMode": "thru"}},
    {"id": "corner2", "type": "hole", "p": {"D": 6, "x": 74, "y": 6, "depthMode": "thru"}},
    {"id": "corner3", "type": "hole", "p": {"D": 6, "x": 6, "y": 44, "depthMode": "thru"}},
    {"id": "corner4", "type": "hole", "p": {"D": 6, "x": 74, "y": 44, "depthMode": "thru"}},
]


def analytic() -> dict:
    """The volume of that recipe worked out by hand: a rounded-corner plate less the pocket, the Ø15 and four M6."""
    plate = (PLATE["length_mm"] * PLATE["width_mm"] - (4 - math.pi) * 25) * PLATE["thickness_mm"]
    pocket = POCKET["w"] * POCKET["h"] * POCKET["depth"]
    datum = math.pi * 7.5 ** 2 * PLATE["thickness_mm"]
    corners = 4 * math.pi * 3 ** 2 * PLATE["thickness_mm"]
    return {"plate": plate, "pocket": pocket, "datum": datum, "corners": corners,
            "volume": plate - pocket - datum - corners}


def main() -> int:
    if not cad_worker_client.configured():
        print("no worker: set IDRIS_CAD_WORKER_URL", file=sys.stderr)
        return 2
    contract = brief_contract.from_read({**READ, "brief": BRIEF})
    out = design_loop.run_variant(brief=BRIEF, steps=STEPS, worker=cad_worker_client, contract=contract,
                                  read_out={**READ, "brief": BRIEF}, material="aluminium", max_rounds=4)
    got = analytic()
    print("brief:", BRIEF)
    print("contract:", json.dumps({k: contract.get(k) for k in ("holes", "patterns", "pockets", "fillets")},
                                 ensure_ascii=False))
    print("analytic: plate %.2f mm3, pocket %.2f, datum %.2f, corners %.2f -> %.2f mm3"
          % (got["plate"], got["pocket"], got["datum"], got["corners"], got["volume"]))
    print("status:", out.get("status"), "| rounds:", out.get("rounds"))
    print("checks:", json.dumps(out.get("checks"), ensure_ascii=False)[:800])
    print("red:", json.dumps(out.get("red"), ensure_ascii=False)[:600])
    for i, rnd in enumerate(out.get("history") or [], 1):
        print("  round", i, rnd.get("contract"), "|", json.dumps(rnd.get("mismatches") or [], ensure_ascii=False)[:300],
              "|", (rnd.get("why") or rnd.get("message") or "")[:200])
    # The loop reports the verdicts, not the raw build; the same recipe is built once more here so the numbers the
    # kernel answered with can be printed beside the hand calculation.
    built = cad_worker_client.build(cad_steps.to_worker(STEPS)["steps"])
    volume = built.get("volume")
    print("kernel: state %s, volume %s mm3, bounds %s, %s hole(s), %s ms"
          % (built.get("state"), ("%.2f" % volume) if isinstance(volume, (int, float)) else volume,
             built.get("bounds"), len(built.get("holes") or []), built.get("ms")))
    if isinstance(volume, (int, float)):
        print("kernel vs analytic: %.2f vs %.2f mm3 (%.3f %% off)"
              % (volume, got["volume"], 100.0 * (volume - got["volume"]) / got["volume"]))
    print("message:", (out.get("message") or "")[:400])
    return 0 if out.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
