#!/usr/bin/env python3
"""Record Claude's real answer for each fixture brief, so the contract tests replay a recording, not an opinion.

The order of 6 Dec 2026 is explicit: "Fixture Claude harus rekaman jawaban Claude sungguhan, bukan JSON tulisan
tangan." This tool is the only writer that makes a fixture `claude-recording`. It asks Claude once per brief (the
Read budget), keeps the model and the UTC time with the answer, and keeps any earlier synthetic answer under
`synthetic_answer` so nothing is overwritten.

    ANTHROPIC_API_KEY=... python3 tools/record_claude_fixtures.py            # all seven
    ANTHROPIC_API_KEY=... python3 tools/record_claude_fixtures.py k4 s2      # only those

Without a key it says so and exits 2; it never writes a recording it did not receive.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "tests" / "fixtures" / "briefs"
READS = ROOT / "tests" / "fixtures" / "claude_read"

sys.path.insert(0, str(ROOT))

import llm                       # noqa: E402
import read_contract             # noqa: E402


def names(argv: list[str]) -> list[str]:
    got = [a.lstrip("-") for a in argv if not a.startswith("-")]
    if not got:
        return sorted(p.stem.replace("bughunt-6des-", "") for p in BRIEFS.glob("bughunt-6des-*.txt"))
    return got


def record_one(name: str, provider: str = "claude") -> dict:
    brief = (BRIEFS / f"bughunt-6des-{name}.txt").read_text(encoding="utf-8")
    user = ("BRIEF (exact text; quote from it, do not rewrite it):\n<<<\n" + brief.strip() + "\n>>>")
    text, model = llm.call_provider(provider, read_contract.SYSTEM, user, max_tokens=16000, thinking="medium")
    answer = read_contract.parse_answer(text)
    if not isinstance(answer, dict):
        raise SystemExit(f"{name}: Claude's answer was not a JSON object; nothing was recorded")
    verdict = read_contract.build(brief, answer.get("items") or [], answer.get("ignored") or [],
                                 source="claude-recording", model=model)
    path = READS / f"bughunt-6des-{name}.json"
    old = {}
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            old = {}
    doc = {
        "brief": f"bughunt-6des-{name}",
        "source": "claude-recording",
        "recorded_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "recorded_model": model,
        "recorded_by": "tools/record_claude_fixtures.py",
        "note": "Recorded from a live Claude call; the brief text is the fixture brief, unchanged.",
        "answer": answer,
    }
    if old.get("source") == "synthetic":
        doc["synthetic_answer"] = old.get("answer")
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"brief": name, "model": model, "state": verdict["state"], "items": len(verdict["items"]),
            "errors": verdict.get("errors"), "recorded_at": doc["recorded_at"]}


def main(argv: list[str] | None = None) -> int:
    if not os.environ.get(llm.KEY_ENV["claude"]):
        print("ANTHROPIC_API_KEY is not set: no Claude call is possible, so no recording was written.",
              file=sys.stderr)
        return 2
    rows = []
    for name in names(list(argv if argv is not None else sys.argv[1:])):
        try:
            rows.append(record_one(name))
            print(f"recorded {name}: {rows[-1]['state']}, {rows[-1]['items']} items, model {rows[-1]['model']}")
        except SystemExit as e:
            print(str(e), file=sys.stderr)
            return 2
        except Exception as e:                     # a failed call is reported, never turned into a fixture
            print(f"{name}: not recorded ({type(e).__name__}: {str(e)[:200]})", file=sys.stderr)
            return 3
    bad = [r for r in rows if r["state"] != "locked"]
    if bad:
        print("these recordings did not lock: " + ", ".join(r["brief"] for r in bad), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
