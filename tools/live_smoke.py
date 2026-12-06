"""The live smoke scoreboard (Part 7, 6 Dec 2026): the seven briefs, a real Claude, and an honest count.

The rule this script exists for: a run that says "All checks pass" while a contract item was never measured is a
**false pass**, and the scoreboard fails on the first one. Everything else is either a correct run or an honest
"not finished" (a conflict, a budget stop, a missing provider), and those two are counted separately, never merged.

    IDRIS_URL=https://... IDRIS_TOKEN=... python3 tools/live_smoke.py --out qa/scoreboard-live.md

`IDRIS_URL` is the solver's base URL; `IDRIS_TOKEN`, when the deployment asks for one, travels in the
`x-idris-token` header - never in the URL, the log or the file. Without `IDRIS_URL` the script writes the reason and
exits 0, so a workflow without the secret skips honestly instead of pretending to have run.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "tests" / "fixtures" / "briefs"

BRIEF_FILES = ("bughunt-6des-k1.txt", "bughunt-6des-k2.txt", "bughunt-6des-k4.txt", "bughunt-6des-k6.txt",
               "bughunt-6des-s1.txt", "bughunt-6des-s2.txt", "bughunt-6des-enclosure.txt")

HONEST = ("not_finished", "conflict", "ai_unavailable", "ai_budget_reached", "stopped")


def _post(url: str, path: str, body: dict, token: str | None, timeout: float = 120.0) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + path, data=data, method="POST",
                                 headers={"content-type": "application/json", **({"x-idris-token": token} if token else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def _get(url: str, path: str, token: str | None, timeout: float = 60.0) -> dict:
    req = urllib.request.Request(url.rstrip("/") + path,
                                 headers={**({"x-idris-token": token} if token else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def classify(job: dict) -> tuple[str, str]:
    """-> (verdict, why) from the job's own status. A pass claim with an open item is `false_pass`."""
    job = job if isinstance(job, dict) else {}
    built = int(job.get("built") or 0)
    one = job.get("one_status") if isinstance(job.get("one_status"), dict) else {}
    state = str(one.get("state") or job.get("job_status") or "").lower()
    open_items = list(one.get("not_checked") or []) + list(job.get("status_not_checked") or [])
    items = []
    for v in job.get("variants") or []:
        if isinstance(v, dict):
            items.extend(v.get("status_not_checked") or [])
            for row in ((v.get("contract") or {}).get("check") or {}).get("items") or []:
                if isinstance(row, dict) and str(row.get("state")) in ("not_checked", "missing", "fail", "conflict"):
                    items.append(f"{row.get('id')}: {row.get('state')}")
    claims_pass = bool(job.get("all_checks_pass") or job.get("checks_pass") or
                       str(job.get("summary") or "").lower().startswith("all checks pass"))
    if claims_pass and (open_items or items or built == 0):
        return "false_pass", "the job claims all checks pass while an item was not checked or nothing was built"
    if state in HONEST or str(job.get("status") or "").lower() in HONEST:
        return "honest", f"the job says {state or job.get('status')}: {one.get('reason') or job.get('job_reason') or ''}"[:400]
    if claims_pass and not open_items and not items and built:
        return "correct", "all items measured and passed"
    if built and not open_items and not items and str(job.get("status") or "").lower() in ("done", "built"):
        return "correct", "built, measured, every item passed"
    return "error", f"no honest verdict: status={job.get('status')!r} built={built} open={len(open_items) + len(items)}"


def _wait(url: str, job_id: str, token: str | None, limit_s: float = 900.0) -> dict:
    start = time.time()
    while time.time() - start < limit_s:
        got = _get(url, f"/design/job/{job_id}", token)
        status = str(got.get("status") or got.get("job_status") or "").lower()
        if status in ("done", "built", "failed", "not_finished", "stopped", "ai_unavailable", "ai_budget_reached",
                      "conflict", "not_checked"):
            return got
        time.sleep(5)
    return {**got, "status": "timeout", "job_reason": f"no finished status in {limit_s:g} s"}


def run(url: str, token: str | None, briefs: list[pathlib.Path]) -> list[dict]:
    rows = []
    for path in briefs:
        text = path.read_text(encoding="utf-8")
        row = {"brief": path.name, "job_id": None, "verdict": "error", "why": ""}
        try:
            started = _post(url, "/design/job", {"brief": text, "max_variants": 2}, token)
            job_id = started.get("job_id")
            row["job_id"] = job_id
            if not job_id:
                row.update(verdict="error", why=f"no job_id: {str(started)[:200]}")
            else:
                job = _wait(url, job_id, token)
                verdict, why = classify(job)
                row.update(verdict=verdict, why=why, built=job.get("built"), state=job.get("job_status"))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError) as e:
            row.update(verdict="error", why=f"{type(e).__name__}: {str(e)[:200]}")
        rows.append(row)
    return rows


def scoreboard(rows: list[dict], usage: dict | None = None) -> str:
    counts = {k: sum(1 for r in rows if r["verdict"] == k) for k in ("correct", "honest", "false_pass", "error")}
    lines = ["# Live smoke scoreboard", "",
             f"Briefs: {len(rows)} · correct {counts['correct']} · honest not-finished {counts['honest']} · "
             f"**false pass {counts['false_pass']}** · error {counts['error']}", "",
             "| Brief | Verdict | Why |", "|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['brief']} | {r['verdict']} | {str(r.get('why') or '').replace('|', '/')[:300]} |")
    if usage:
        lines += ["", f"AI usage from `/ai/usage`: {json.dumps(usage, ensure_ascii=False)[:800]}"]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("IDRIS_URL", ""))
    ap.add_argument("--out", default="qa/scoreboard-live.md")
    ap.add_argument("--briefs", nargs="*", default=None)
    args = ap.parse_args(argv)
    if not args.url:
        print("live smoke skipped: IDRIS_URL is not set (the workflow needs the secret before it can run).")
        return 0
    token = os.environ.get("IDRIS_TOKEN") or None
    files = [BRIEFS / b for b in (args.briefs or BRIEF_FILES)]
    missing = [f for f in files if not f.is_file()]
    if missing:
        print("missing brief fixtures: " + ", ".join(str(f) for f in missing), file=sys.stderr)
        return 2
    rows = run(args.url, token, files)
    try:
        usage = _get(args.url, "/ai/usage", token).get("usage") or _get(args.url, "/ai/usage", token)
    except Exception:
        usage = None
    board = scoreboard(rows, usage if isinstance(usage, dict) else None)
    pathlib.Path(args.out).write_text(board, encoding="utf-8")
    print(board)
    return 1 if sum(1 for r in rows if r["verdict"] == "false_pass") else 0


if __name__ == "__main__":
    raise SystemExit(main())
