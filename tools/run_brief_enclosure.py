"""Run the exact enclosure brief through the server kernel and print what the loop did, round by round.

    IDRIS_CAD_WORKER_URL=http://127.0.0.1:8080 python3 tools/run_brief_enclosure.py

The brief is Manus's, word for word (docs/uji-kontrak-dan-putaran-5des.md). The reading below is a fixture of the
same brief - no model is called - so the run is about the kernel, the contract, the DFM rule and the loop, not about
the provider. The worker is the real one: `cad_worker_client` against `IDRIS_CAD_WORKER_URL`.

Part 3a of 5 Dec 2026 changed what this run proves. Round 1 builds the "internal pocket" the review of #95-#98 found
in this script: a 28 x 20 x 20 void **shut inside the body**, which is a valid solid and an impossible machined part.
The kernel's new closed-cavity rule catches it (\"closed internal cavity cannot be machined: no tool access\"), so the
loop cannot call it done. Round 2 is the rewrite the loop asks for - the same pocket cut in from the top face - and
the part is green: the numbers and the DFM verdict hold in the same round.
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
import work_loop_ai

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

# The numbers the brief does not state, written down as assumptions:
#   * the internal pocket is 28 x 20 mm and 20 mm deep, its lower-left corner at (31, 4), clear of the datum hole
#     and of the corner fasteners, because the brief does not size or place it;
#   * a "corner fastener hole" with no size is an M6 bolt hole - Ø6.6 (ISO 273 medium clearance), 6 mm in from each
#     corner: outside the R5 corner, so the fillet does not cut into the hole, and inside the plate.
PLATE = {"length_mm": 80, "width_mm": 50, "thickness_mm": 30}
POCKET = {"w": 28, "h": 20, "depth": 20, "u": 31, "v": 4, "floor_mm": 6}
FASTENER = {"d": 6.6, "inset": 6}      # M6 bolt hole = ISO 273 medium clearance Ø6.6, not Ø6 (Part 3c)

BASE = [
    {"id": "base", "type": "sketch", "p": {"prof": "rect", "W": 80, "Hh": 50, "plane": "XY", "u": 0, "v": 0}},
    {"id": "body", "type": "push", "p": {"dist": 30, "op": "add"}},
    {"id": "corners", "type": "edge", "p": {"mode": "fillet", "r": 5, "which": "vertical"}},
]
# 20 mm from the short (50 mm) edge and 25 mm from the other datum, on the plate that starts at the origin.
HOLES = [
    {"id": "datum", "type": "hole", "p": {"D": 15, "x": 20, "y": 25, "depthMode": "thru"}},
    {"id": "corner1", "type": "hole", "p": {"D": FASTENER["d"], "x": FASTENER["inset"],
                                            "y": FASTENER["inset"], "depthMode": "thru"}},
    {"id": "corner2", "type": "hole", "p": {"D": FASTENER["d"], "x": 80 - FASTENER["inset"],
                                            "y": FASTENER["inset"], "depthMode": "thru"}},
    {"id": "corner3", "type": "hole", "p": {"D": FASTENER["d"], "x": FASTENER["inset"],
                                            "y": 50 - FASTENER["inset"], "depthMode": "thru"}},
    {"id": "corner4", "type": "hole", "p": {"D": FASTENER["d"], "x": 80 - FASTENER["inset"],
                                            "y": 50 - FASTENER["inset"], "depthMode": "thru"}},
]
# Round 1: the void is shut inside the body - 6 mm of floor under it, 4 mm of lid over it. Everything else matches.
STEPS_CLOSED = BASE + [
    {"id": "pocket", "type": "sketch", "p": {"prof": "rect", "W": POCKET["w"], "Hh": POCKET["h"], "plane": "XY",
                                             "u": POCKET["u"], "v": POCKET["v"]}},
    {"id": "pocket_cut", "type": "push", "p": {"dist": POCKET["depth"], "op": "cut", "z": POCKET["floor_mm"]}},
] + HOLES
# Round 2: the same pocket, cut in from the top face. A cutter reaches it, so the part can be made.
STEPS_OPEN = BASE + [
    {"id": "pocket", "type": "sketch", "p": {"prof": "rect", "W": POCKET["w"], "Hh": POCKET["h"], "plane": "XY",
                                             "u": POCKET["u"], "v": POCKET["v"]}},
    {"id": "pocket_cut", "type": "push", "p": {"dist": POCKET["depth"], "op": "cut", "z": "top"}},
] + HOLES


def analytic() -> dict:
    """The volume of both recipes worked out by hand: a rounded-corner plate less the pocket, the Ø15 and 4 x M6.

    The pocket is the same 28 x 20 x 20 in both rounds (closed in the first, open in the second), so the volume is the
    same - the difference the loop has to see is manufacturability, not a number.
    """
    plate = (PLATE["length_mm"] * PLATE["width_mm"] - (4 - math.pi) * 25) * PLATE["thickness_mm"]
    pocket = POCKET["w"] * POCKET["h"] * POCKET["depth"]
    datum = math.pi * 7.5 ** 2 * PLATE["thickness_mm"]
    corners = 4 * math.pi * (FASTENER["d"] / 2) ** 2 * PLATE["thickness_mm"]
    return {"plate": plate, "pocket": pocket, "datum": datum, "corners": corners,
            "volume": plate - pocket - datum - corners}


def rewrite_after_cavity(ctx: dict) -> dict:
    """The fixture standing in for Claude's rewrite: the loop asked to open the cavity, so it is opened.

    Round 2 uses `re_recipe` the way the live one does (`work_loop_ai.ask`): a complete recipe with a different
    approach, and a hash so the loop can refuse a repeat. No model is called.
    """
    steps = [dict(s) for s in STEPS_OPEN]
    return {"state": "ok", "steps": steps, "hash": work_loop_ai.hash_steps(steps), "model": "fixture",
            "approach": "cut the pocket in from the top face instead of leaving a lid over it, so a cutter reaches it"}


def main() -> int:
    if not cad_worker_client.configured():
        print("no worker: set IDRIS_CAD_WORKER_URL", file=sys.stderr)
        return 2
    contract = brief_contract.from_read({**READ, "brief": BRIEF})
    out = design_loop.run_variant(brief=BRIEF, steps=STEPS_CLOSED, worker=cad_worker_client, contract=contract,
                                  read_out={**READ, "brief": BRIEF}, material="aluminium", max_rounds=4,
                                  ai=rewrite_after_cavity)
    got = analytic()
    print("brief:", BRIEF)
    print("contract:", json.dumps({k: contract.get(k) for k in ("holes", "patterns", "pockets", "fillets")},
                                  ensure_ascii=False))
    print("dfm process:", json.dumps(out.get("dfm_process") or {}, ensure_ascii=False))
    print("analytic: plate %.2f mm3, pocket %.2f, datum %.2f, corners %.2f -> %.2f mm3"
          % (got["plate"], got["pocket"], got["datum"], got["corners"], got["volume"]))
    print("status:", out.get("status"), "| rounds:", out.get("rounds"))
    for i, rnd in enumerate(out.get("history") or [], 1):
        checks = (rnd.get("checks") or {}).get("checks") or []
        red = [c for c in checks if c.get("state") == "fail"]
        print("  round", i, "| remedy:", ((rnd.get("remedy") or {}).get("kind") or "first build"),
              "| contract:", (rnd.get("contract") or {}).get("status"),
              "| red:", json.dumps([{"name": c.get("name"), "observed": c.get("observed")} for c in red],
                                   ensure_ascii=False)[:400])
        print("           why:", ((rnd.get("remedy") or {}).get("what") or "")[:200])
    # The loop reports the verdicts, not the raw build; the recipe it ended with is built once more here so the
    # numbers the kernel answered with can be printed beside the hand calculation.
    final_steps = out.get("steps") or STEPS_CLOSED
    asked = (out.get("dfm_process") or {}).get("asked") or {}
    built = cad_worker_client.build(cad_steps.to_worker(final_steps)["steps"], dfm=asked)
    volume = built.get("volume")
    print("kernel: state %s, volume %s mm3, bounds %s, %s hole(s), %s ms"
          % (built.get("state"), ("%.2f" % volume) if isinstance(volume, (int, float)) else volume,
             built.get("bounds"), len(built.get("holes") or []), built.get("ms")))
    if isinstance(volume, (int, float)):
        print("kernel vs analytic: %.2f vs %.2f mm3 (%.3f %% off)"
              % (volume, got["volume"], 100.0 * (volume - got["volume"]) / got["volume"]))
    dfm = (built.get("dfm") or {}).get("checks") or []
    print("dfm on the final recipe:", json.dumps([{"check": c.get("check"), "status": c.get("status"),
                                                   "message": c.get("message")} for c in dfm],
                                                 ensure_ascii=False)[:600])
    print("message:", (out.get("message") or "")[:400])
    return 0 if out.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
