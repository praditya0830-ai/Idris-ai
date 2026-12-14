"""Capture the golden fixtures from the real server (Bagian 6, first item, 10 Dec 2026).

Every fixture in `tests/fixtures/golden/` is the payload `design_gate.run_job` really returned for a brief: the
recorded Claude answer (`IDRIS_REPLAY_BRIEFS`, the seven-brief gate's own recordings) and the real worker building
and measuring it. Nothing here is written by hand, so a change in behaviour shows up as a diff in these files and
not as a test that agreed with the old bug.

    cd ai && IDRIS_REPLAY_BRIEFS=$PWD/tests/fixtures/gate_recipes \\
        IDRIS_CAD_WORKER_URL=http://127.0.0.1:8099 IDRIS_CAD_WORKER_TOKEN=dev \\
        python3 tools/capture_golden.py

The same files are copied to the Studio (`tests/fixtures/golden/`) and a hash test in both repos proves the copies
are identical.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "fixtures" / "golden"

CASES = (
    ("k1", "bughunt-6des-k1.txt"),
    ("k4", "bughunt-6des-k4.txt"),
    ("k6", "bughunt-6des-k6.txt"),
    ("s2", "bughunt-6des-s2.txt"),
)


def _strip(doc):
    """Drop the big base64 pictures and meshes: the fixtures are about states and numbers, not about pixels.

    A file of 1.6 MB in two repos costs every clone, and the Studio test reads `status`, `items` and `observed`. The
    mesh keeps its shape, so a reader can still see that a mesh was sent.
    """
    def walk(node):
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if k in ("b64", "svg") and isinstance(v, str):
                    node[k] = ""
                    node["stripped"] = True
                elif k == "png" and isinstance(v, dict):
                    node[k] = {kk: ("" if isinstance(vv, str) else vv) for kk, vv in v.items()}
                    node["png_stripped"] = True
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(doc)
    return doc


def main() -> int:
    if not os.environ.get("IDRIS_REPLAY_BRIEFS"):
        print("set IDRIS_REPLAY_BRIEFS to the recordings (tests/fixtures/gate_recipes)")
        return 2
    sys.path.insert(0, str(ROOT))           # the modules live at the repo root, like the server's own
    import design_gate                       # imported here so the env is read the way a server reads it
    import replay_briefs

    OUT.mkdir(parents=True, exist_ok=True)
    states = {}
    for name, brief_file in CASES:
        brief = (ROOT / "tests" / "fixtures" / "briefs" / brief_file).read_text(encoding="utf-8")
        # The recording's own round budget, not this tool's default: a brief that is not done after four rounds must
        # be captured as the run that was recorded, not cut short.
        rec = replay_briefs.find(brief) or {}
        job = design_gate.run_job(brief, rounds=int(rec.get("rounds_budget") or 4))
        states[name] = job.get("state")
        doc = {"case": name, "brief": brief, "captured": "11 Dec 2026",
               "how": "design_gate.run_job on the recorded Claude answer, built and measured by the real worker",
               "job": job}
        (OUT / f"{name}.json").write_text(json.dumps(_strip(doc), indent=1, sort_keys=True), encoding="utf-8")
        print(f"{name}: state={job.get('state')} job_status={job.get('job_status')} "
              f"variants={len(job.get('variants') or [])} items={len((job.get('result') or {}).get('items') or [])}")
    # One job that is not finished, produced by the same server code: the K1 contract, judged against a plate the
    # same worker built to a different height (one number of the recording changed on purpose). The payload is the
    # server's own; only the recipe is not the recorded one, and the file says so.
    import copy
    brief = (ROOT / "tests" / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
    ask_read, ask_recipe = replay_briefs.asks(brief)      # the recording the seven-brief gate uses

    def short_leg(payload):
        """The recorded recipe with the 60 mm leg cut to 50 mm, every round: the height item can never pass.

        The 50 is declared in `derived` (S1 of 11 Dec 2026): a number the recipe uses must have a source, and the
        source here is this fixture's own change, stated in the recipe. Without it the door refuses the recipe for
        an orphan number before the build and the fixture would show the wrong kind of failure.
        """
        recipe = copy.deepcopy(ask_recipe(payload))
        for step in recipe.get("steps") or []:
            for point in (step.get("p") or {}).get("points") or []:
                if isinstance(point, list) and len(point) == 2 and float(point[1]) > 50:
                    point[1] = 50
        recipe.setdefault("derived", []).append({
            "numbers": [50],
            "why": "this fixture cuts the 60 mm leg to 50 mm on purpose, so the height item can fail"})
        return recipe

    job = design_gate.run_job(brief, ask_read=ask_read, ask_recipe=short_leg)
    doc = {"case": "k1-not-finished", "brief": brief, "captured": "11 Dec 2026",
           "how": ("design_gate.run_job on the K1 contract and a recipe built 10 mm too deep: the server's own "
                   "payload for a job that is not finished"),
           "job": job}
    (OUT / "k1-not-finished.json").write_text(json.dumps(_strip(doc), indent=1, sort_keys=True), encoding="utf-8")
    print(f"k1-not-finished: state={job.get('state')} job_status={job.get('job_status')}")

    # The five-preview run: one design of five passes its contract, the other four do not have to.
    brief = (ROOT / "tests" / "fixtures" / "briefs" / "bughunt-6des-k1.txt").read_text(encoding="utf-8")
    job = design_gate.run_job(brief, previews=5)
    doc = {"case": "k1-five", "brief": brief, "captured": "11 Dec 2026",
           "how": "design_gate.run_job(previews=5): five designs, one contract",
           "job": job}
    (OUT / "k1-five.json").write_text(json.dumps(_strip(doc), indent=1, sort_keys=True), encoding="utf-8")
    print(f"k1-five: state={job.get('state')} variants={len(job.get('variants') or [])} "
          f"one_status={job.get('one_status')}")
    print("states:", states)
    return 0


if __name__ == "__main__":
    sys.exit(main())
