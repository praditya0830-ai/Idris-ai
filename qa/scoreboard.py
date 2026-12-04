"""The nightly scoreboard (Bagian 3, PR 6): one table of what still works, every night.

What it is for: a green pull request only proves the checks that ran on that commit. The scoreboard runs the same
gates every night on `main` and keeps the numbers — how long the fast suite took, whether the solver still answers a
real design brief with a feature tree, and how long each step took — so a regression shows up as a row that changed,
not as a surprise a week later.

Design: gates are data. Each gate is `{"id", "kind", ...}` and a runner turns it into
`{"status": "pass"|"fail"|"skip", "detail", "seconds"}`. That keeps the scoreboard testable without a solver, an AI
key or a network: the tests inject a runner.

    python3 -m qa.scoreboard                       # every gate this environment can run
    python3 -m qa.scoreboard --out qa/scoreboard.json --markdown qa/SCOREBOARD.md
    python3 -m qa.scoreboard --only fast-tests

A gate that cannot run (no key, no solver URL) is `skip`, never `pass`: the scoreboard does not count what it did
not measure, and the exit code is non-zero only for a real failure.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The brief of Uji A: the nozzle the solver must read as a body of revolution with its numbers labelled.
UJI_A_BRIEF = (
    "Rocket nozzle, stainless 316L. Inlet diameter 70 mm, chamber diameter 60 mm, throat diameter 22 mm at 96 mm "
    "from the inlet, exit diameter 50 mm at 180 mm from the inlet, wall thickness 3 mm, overall length 180 mm. "
    "One helical cooling channel inside the wall. Bolted flange 110 x 8 mm, 8 x M6 on a 95 mm PCD."
)

GATES = (
    {"id": "fast-tests", "kind": "pytest", "label": "the fast suite (the gate CI runs on every push)"},
    {"id": "uji-a", "kind": "scenario", "label": "Uji A: one real Uji A brief through /chat, checked for a feature tree"},
    {"id": "health", "kind": "http", "path": "/health", "label": "the deployed solver answers /health"},
)


def _now() -> float:
    return time.time()


def solver_url() -> str:
    return (os.environ.get("IDRIS_SOLVER_URL") or "").strip().rstrip("/")


def run_fast_tests(gate: dict) -> dict:
    """`pytest -q` on the files the fast gate names, exactly as CI runs them."""
    files = gate.get("files") or ["tests"]
    cmd = [sys.executable, "-m", "pytest", "-q"] + list(files)
    t0 = _now()
    try:
        got = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"status": "fail", "detail": f"the suite could not run: {type(e).__name__}", "seconds": round(_now() - t0, 1)}
    tail = (got.stdout or "").strip().splitlines()[-1:] or [""]
    return {"status": "pass" if got.returncode == 0 else "fail",
            "detail": tail[0][:300], "seconds": round(_now() - t0, 1), "returncode": got.returncode}


def _post(url: str, body: dict, timeout: float = 300.0) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def run_scenario(gate: dict) -> dict:
    """POST the brief to the solver's /chat and check the answer has a feature tree with the labels the rules need."""
    base = solver_url()
    if not base:
        return {"status": "skip", "detail": "IDRIS_SOLVER_URL is not set, so no real brief was sent", "seconds": 0.0}
    t0 = _now()
    try:
        got = _post(base + "/chat", {"message": gate.get("brief") or UJI_A_BRIEF})
    except urllib.error.HTTPError as e:
        return {"status": "fail", "detail": f"/chat answered HTTP {e.code}", "seconds": round(_now() - t0, 1)}
    except Exception as e:
        return {"status": "fail", "detail": f"/chat could not be reached ({type(e).__name__})", "seconds": round(_now() - t0, 1)}
    cad = got.get("cad") if isinstance(got.get("cad"), dict) else {}
    tree = cad.get("feature_tree") or (got.get("feature_tree") if isinstance(got.get("feature_tree"), list) else [])
    nums = cad.get("numbers") or got.get("numbers") or []
    bad = []
    if not isinstance(tree, list) or len(tree) < 5:
        bad.append(f"a feature tree of {len(tree) if isinstance(tree, list) else 0} steps (expected the nozzle's features)")
    unlabelled = [n for n in nums if isinstance(n, dict) and n.get("label") not in ("given", "computed", "assumed")]
    if unlabelled:
        bad.append(f"{len(unlabelled)} number(s) without a given/computed/assumed label")
    if got.get("refused") or "cannot" in str(got.get("answer") or "").lower():
        bad.append("the answer contains a refusal")
    return {"status": "fail" if bad else "pass", "detail": "; ".join(bad) or f"{len(tree)} feature steps, "
            f"{len(nums)} labelled numbers", "seconds": round(_now() - t0, 1)}


def run_http(gate: dict) -> dict:
    base = solver_url()
    if not base:
        return {"status": "skip", "detail": "IDRIS_SOLVER_URL is not set", "seconds": 0.0}
    t0 = _now()
    try:
        with urllib.request.urlopen(base + str(gate.get("path") or "/health"), timeout=30) as r:
            body = json.loads(r.read().decode() or "{}")
        return {"status": "pass" if r.status == 200 else "fail", "detail": f"HTTP {r.status}",
                "seconds": round(_now() - t0, 1), "service": body.get("service")}
    except Exception as e:
        return {"status": "fail", "detail": f"{type(e).__name__}: {str(e)[:160]}", "seconds": round(_now() - t0, 1)}


def default_runner(gate: dict) -> dict:
    kind = gate.get("kind")
    if kind == "pytest":
        return run_fast_tests(gate)
    if kind == "scenario":
        return run_scenario(gate)
    if kind == "http":
        return run_http(gate)
    return {"status": "fail", "detail": f"unknown gate kind '{kind}'", "seconds": 0.0}


def run(gates=GATES, runner=default_runner, only=None) -> dict:
    """Run the gates and return the report. A gate that raises is a failure with the error, never a pass."""
    rows = []
    t0 = _now()
    for gate in gates:
        if only and gate.get("id") != only:
            continue
        started = _now()
        try:
            got = runner(gate) or {}
        except Exception as e:
            got = {"status": "fail", "detail": f"the gate itself raised {type(e).__name__}: {str(e)[:200]}"}
        status = got.get("status") if got.get("status") in ("pass", "fail", "skip") else "fail"
        rows.append({"id": gate.get("id"), "label": gate.get("label"), "status": status,
                     "detail": got.get("detail") or "", "seconds": got.get("seconds") if got.get("seconds") is not None
                     else round(_now() - started, 1)})
    failed = [r for r in rows if r["status"] == "fail"]
    skipped = [r for r in rows if r["status"] == "skip"]
    return {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "commit": os.environ.get("GITHUB_SHA") or os.environ.get("IDRIS_COMMIT") or None,
        "solver_url": solver_url() or None,
        "rows": rows, "passed": len([r for r in rows if r["status"] == "pass"]),
        "failed": len(failed), "skipped": len(skipped),
        "seconds": round(_now() - t0, 1),
        "ok": not failed,
    }


def markdown(report: dict) -> str:
    icon = {"pass": "✅", "fail": "❌", "skip": "⏭️"}
    lines = ["# IDRIS nightly scoreboard", "",
             f"`{report.get('generated')}` · commit `{(report.get('commit') or 'local')[:7]}` · "
             f"{report.get('passed')} passed, {report.get('failed')} failed, {report.get('skipped')} skipped "
             f"({report.get('seconds')} s)", "",
             "| gate | result | detail | time |", "| --- | --- | --- | --- |"]
    for r in report.get("rows") or []:
        lines.append(f"| {r.get('label') or r.get('id')} | {icon.get(r.get('status'), '?')} {r.get('status')} | "
                     f"{str(r.get('detail') or '').replace('|', '/')[:160]} | {r.get('seconds')} s |")
    lines.append("")
    lines.append("A skipped gate was not measured: it is not counted as a pass.")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="IDRIS nightly scoreboard")
    ap.add_argument("--out", default=str(ROOT / "qa" / "scoreboard.json"))
    ap.add_argument("--markdown", default=str(ROOT / "qa" / "SCOREBOARD.md"))
    ap.add_argument("--only", default=None)
    args = ap.parse_args(argv)
    report = run(only=args.only)
    for path in (args.out, args.markdown):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    Path(args.markdown).write_text(markdown(report), encoding="utf-8")
    print(markdown(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
