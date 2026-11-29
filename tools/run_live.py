"""Live acceptance run for rule A (review item F): the five fixed briefs, with time and tokens per stage.

This is the live half of the acceptance gate. The CI half (`tests/test_design_flow_acceptance.py`) proves the flow's
behaviour with the search, the concept list and the writer injected; this script runs the same five briefs through
the real model and the real search, and writes down what each stage cost.

    python -m tools.run_live                          # all five briefs, the default provider order
    python -m tools.run_live --only uji-03            # one brief
    python -m tools.run_live --provider claude --count 5
    python -m tools.run_live --out rounds_data/acceptance-live.json

It spends the account's AI budget, so it is never part of CI. It is honest by construction:

  * the seconds of a stage are the distance between that stage's own `running` event and its terminal event;
  * the tokens are the ones the provider reported, counted through `ai_budget.record` for the calls made inside the
    stage. A provider that does not report usage leaves `tokens_in`/`tokens_out` at 0 and `tokens_reported` false, so
    a 0 means "not reported", never "free" and never an estimate;
  * a stage that did not run stays `not_run`, and a brief that fails is written out with its failure instead of
    being dropped;
  * the exit code is 1 when any brief fails the acceptance questions, so a person can gate a release on it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import design_acceptance as acc          # noqa: E402  (the path is set above so `python tools/run_live.py` works too)
import design_flow as flow               # noqa: E402
import design_rules as rules             # noqa: E402


def _meter():
    """Count the tokens the provider reports for the AI calls, and let the stages be attributed to them."""
    import ai_budget

    real = ai_budget.record
    box = {"stage": None, "in": 0, "out": 0, "calls": 0, "reported": 0}

    def record(url, body=None, response=None):
        pin = pout = 0
        if response is not None:
            try:
                pin, pout = ai_budget.tokens(response)
            except Exception:                  # noqa: BLE001 - a reply without usage is not a failure
                pin = pout = 0
        box["calls"] += 1
        if pin or pout:
            box["reported"] += 1
        box["in"] += int(pin or 0)
        box["out"] += int(pout or 0)
        return real(url, body, response)

    ai_budget.record = record
    return box


class _Stages:
    """Time and tokens per stage, read from the flow's own events (never from a clock around the whole run)."""

    def __init__(self, box):
        self.box = box
        self.rows = {}

    def __call__(self, event):
        stage = event.get("stage")
        if not stage:
            return
        row = self.rows.get(stage)
        if row is None:
            row = {"stage": stage, "t_start": event.get("t"), "t_end": event.get("t"),
                   "in_start": self.box["in"], "out_start": self.box["out"], "calls_start": self.box["calls"],
                   "status": None, "steps": []}
            self.rows[stage] = row
        row["t_end"] = event.get("t")
        row["status"] = event.get("status") or row["status"]
        row["steps"].append(str(event.get("step") or ""))
        row["in_end"] = self.box["in"]
        row["out_end"] = self.box["out"]
        row["calls_end"] = self.box["calls"]

    def report(self, order) -> list:
        out = []
        for name in order:
            row = self.rows.get(name)
            if not row:
                out.append({"stage": name, "state": "not_run", "seconds": None,
                            "tokens_in": None, "tokens_out": None, "ai_calls": None})
                continue
            out.append({"stage": name, "state": row.get("status") or "running",
                        "seconds": round(float(row["t_end"] or 0) - float(row["t_start"] or 0), 2),
                        "tokens_in": int(row.get("in_end", 0) - row.get("in_start", 0)),
                        "tokens_out": int(row.get("out_end", 0) - row.get("out_start", 0)),
                        "ai_calls": int(row.get("calls_end", 0) - row.get("calls_start", 0))})
        return out


def run_one(name: str, prompt: str, provider: str | None, count: int) -> dict:
    box = _meter()
    stages = _Stages(box)
    started = time.time()
    error = None
    try:
        result = flow.run(prompt, provider=provider, variant_count=count, on_event=stages)
    except Exception as e:                     # noqa: BLE001 - the run must be written out even when it broke
        result = {"answer": f"{type(e).__name__}: {e}", "events": [], "variants": []}
        error = f"{type(e).__name__}: {e}"[:400]
    s = acc.summary(result)
    checks = {
        "intent_design": s["intent"] == "design",
        "stages_in_order": s["stage_order"] == list(rules.PART_STAGES),
        "five_variants": s["variants"] == count,
        "numbers_labelled": s["unlabelled"] == [],
        "no_refusal": s["refusals"] == [],
        "no_silent_s235": not acc.silent_material(result, prompt),
    }
    return {"id": name, "prompt": prompt, "provider": provider, "asked": count,
            "seconds_total": round(time.time() - started, 2),
            "stages": stages.report(list(rules.PART_STAGES)),
            "tokens": {"reported_calls": box["reported"], "ai_calls": box["calls"],
                       "note": ("input/output tokens are the ones the provider reported for the AI calls inside each "
                                "stage; 0 means the provider did not report them, not that the call was free")},
            "variants": s["variants"], "numbers": s["numbers"], "unlabelled": s["unlabelled"],
            "refusals": s["refusals"], "stage_states": s["stages"],
            "checks": checks, "passed": all(checks.values()), "error": error,
            "answer": str((result or {}).get("answer") or "")[:1500]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Live acceptance run of rule A's design flow (five fixed briefs).")
    ap.add_argument("--only", help="one prompt id, e.g. uji-03")
    ap.add_argument("--provider", default=None, help="provider to use (default: the server's own order)")
    ap.add_argument("--count", type=int, default=rules.variants_for(rules.RULE_PART),
                    help=f"variants per brief (default {rules.variants_for(rules.RULE_PART)})")
    ap.add_argument("--out", default=None, help="where to write the JSON (default rounds_data/acceptance-live-*.json)")
    args = ap.parse_args(argv)

    prompts = [p for p in acc.PROMPTS if not args.only or p[0] == args.only]
    if not prompts:
        print(f"no prompt with id {args.only!r}; known ids: {', '.join(n for n, _ in acc.PROMPTS)}")
        return 2
    runs = []
    for name, prompt in prompts:
        print(f"· {name}: {prompt[:80]}…", flush=True)
        row = run_one(name, prompt, args.provider, args.count)
        runs.append(row)
        mark = "pass" if row["passed"] else "FAIL"
        print(f"  {mark}  {row['seconds_total']}s  variants {row['variants']}  "
              f"numbers {row['numbers']}  unlabelled {row['unlabelled'] or 'none'}"
              + (f"  error {row['error']}" if row["error"] else ""), flush=True)
        for st in row["stages"]:
            print(f"    {st['stage']:<15} {st['state']:<12} {str(st['seconds']):>6}s  "
                  f"in {st['tokens_in']}  out {st['tokens_out']}  calls {st['ai_calls']}", flush=True)

    out = args.out or os.path.join(HERE, "rounds_data",
                                   f"acceptance-live-{time.strftime('%Y%m%d-%H%M%S')}.json")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    payload = {"about": ("live acceptance run of rule A's design flow: the five fixed briefs of design_acceptance.py, "
                         "time and provider-reported tokens per stage"),
               "when": time.strftime("%Y-%m-%dT%H:%M:%S"), "provider": args.provider, "count": args.count,
               "runs": runs}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    failed = [r["id"] for r in runs if not r["passed"]]
    print(f"\n{len(runs) - len(failed)}/{len(runs)} briefs passed; written to {out}")
    if failed:
        print("failed: " + ", ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
