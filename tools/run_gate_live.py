"""Live gate runs: the real briefs through `/chat` -> `design_gate` -> Claude -> the real CAD worker.

This is the half of the seven-brief gate that spends money, so it is never part of CI. It exists so the recorded
fixtures (`tests/fixtures/gate_recipes/*.json`) are made by the same route the test replays, and so the wider brief
list can be run once and written down with its rounds, its models and its cost.

    export IDRIS_CAD_WORKER_URL=http://127.0.0.1:8099 IDRIS_CAD_WORKER_TOKEN=dev
    python tools/run_gate_live.py --brief k6 --write-fixture
    python tools/run_gate_live.py --briefs-file qa/briefs-100.md --rows 8-30 --out rounds_data/live-23.json

What is recorded, per brief:

  * `read_answer`: the read's own JSON, as Claude wrote it (the accepted call, not a correction that was rejected);
  * `recipes`: every recipe the writer returned, in the order it was asked for;
  * `models`: which model wrote each round (`normal` / `hard`), and whether the round was features or code;
  * `expect`: the `/chat` result the replay test compares against - state, label, rounds, built and every check item
    with the size that decided it. An expectation is only ever what the run produced.

`--write-fixture` writes the four fields the e2e test needs plus the recording's own record; it never edits an
expectation to make a brief look better. The run's cost comes from `ai_budget` around the brief.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import design_gate            # noqa: E402
import design_job             # noqa: E402
import design_pipeline        # noqa: E402
import llm                    # noqa: E402
import read_contract          # noqa: E402


def _usage() -> dict:
    try:
        import ai_budget
        got = ai_budget.usage()
        return got if isinstance(got, dict) else {}
    except Exception:
        return {}


def _cost(usage: dict) -> float:
    for key in ("estimated_cost_usd_month", "cost_month_usd", "estimated_cost_usd_today", "cost_usd", "cost"):
        try:
            if usage.get(key) is not None:
                return float(usage[key])
        except (TypeError, ValueError):
            continue
    return 0.0


class Recorder:
    """Hooks on the read and the recipe writer: what they answered, and which model answered it."""

    def __init__(self):
        self.read_answers: list[str] = []
        self.recipes: list[dict] = []
        self.models: list[dict] = []
        self._safe_ask = read_contract.safe_ask
        self._factory = design_pipeline.default_ask_recipe
        self._code_factory = design_pipeline.default_ask_code
        self._path = "features"

    def __enter__(self):
        rec = self

        def safe_ask(provider, ask):
            inner = rec._safe_ask(provider, ask)

            def ask_with_record(system, user):
                text = inner(system, user)
                rec.read_answers.append(text if isinstance(text, str) else json.dumps(text))
                return text
            return ask_with_record

        read_contract.safe_ask = safe_ask

        def factory(provider=None, hard=False):
            ask = rec._factory(provider, hard)

            def ask_with_record(payload):
                got = ask(payload)
                rec.recipes.append(got)
                prov = provider or (llm.provider_order() or ["claude"])[0]
                rec.models.append({"round": (payload or {}).get("round"), "hard": bool(hard),
                                   "model": llm.design_model(prov, hard=hard), "path": rec._path})
                return got
            ask_with_record.default = True
            ask_with_record.hard = bool(hard)
            return ask_with_record

        design_pipeline.default_ask_recipe = factory

        def code_factory(provider=None, hard=False):
            ask = rec._code_factory(provider, hard)

            def ask_with_record(payload):
                got = ask(payload)
                rec.answers_code = getattr(rec, "answers_code", []) + [got]
                prov = provider or (llm.provider_order() or ["claude"])[0]
                rec.models.append({"round": (payload or {}).get("round"), "hard": bool(hard),
                                   "model": llm.design_model(prov, hard=hard), "path": "code"})
                return got
            ask_with_record.default = True
            ask_with_record.hard = bool(hard)
            return ask_with_record

        design_pipeline.default_ask_code = code_factory
        return self

    def __exit__(self, *exc):
        read_contract.safe_ask = self._safe_ask
        design_pipeline.default_ask_recipe = self._factory
        design_pipeline.default_ask_code = self._code_factory
        return False


def _post_chat(message: str, previews: int = 1) -> tuple[int, dict, dict]:
    """The real `/chat` handler in this process, with the job run on this thread so its result can be read."""
    import main

    ran: dict = {}
    real_submit = design_job.submit

    def submit(request, **kw):
        job_id = kw.pop("job_id", None) or "live-gate"
        keep = {k: v for k, v in kw.items() if k in ("context", "provider", "measurements", "concept_count")}
        # The door's own default is five designs; a recorded brief is one design through four rounds, so the replay
        # test and the recording compare the same thing.
        if keep.get("concept_count") is None:
            keep["concept_count"] = int(previews or 1)
        ran["result"] = design_job.run(request, job_id=job_id, **keep)
        return job_id

    design_job.submit = submit
    try:
        h = object.__new__(main.Handler)
        raw = json.dumps({"message": message, "context": {}}).encode()
        h.path = "/chat"
        h.headers = {"Content-Length": str(len(raw))}
        h.rfile = io.BytesIO(raw)
        h.client_address = ("127.0.0.1", 1)
        got: dict = {}
        h._send_json = lambda code, payload: got.update(code=code, d=payload)
        h.do_POST()
    finally:
        design_job.submit = real_submit
    if "d" not in got:
        raise RuntimeError("the chat handler sent no answer")
    job_id = got["d"].get("job_id") or "live-gate"
    return got["code"], got["d"], design_job.status(job_id)


def _accepted_read(rec: Recorder, brief: str) -> tuple[str, int]:
    """The read answer that produced the locked contract, and how many calls it took."""
    for i, text in enumerate(reversed(rec.read_answers), start=1):
        try:
            got = read_contract.parse_answer(text)
        except Exception:
            continue
        if not isinstance(got, dict):
            continue
        contract = read_contract.build(brief, got.get("items") or [], got.get("ignored") or [])
        if contract.get("state") == "locked":
            return text, i
    return (rec.read_answers[-1] if rec.read_answers else ""), len(rec.read_answers)


def _expect(job: dict) -> dict:
    res = job.get("result") or {}
    measured = res.get("measured") or {}
    keep = {k: measured.get(k) for k in ("state", "volume", "area", "bounds", "mass_g", "sections", "holes",
                                         "hole_counts", "bolt_circles", "faces", "removed", "gear", "error")
            if measured.get(k) is not None}
    # The shape the e2e test compares is `design_job.status()`'s `result`, which is this gate job itself: rounds,
    # built, label, checks and path live at its top level, not inside the pipeline's result.
    return {"state": job.get("design_state") or res.get("state") or job.get("state"),
            "label": job.get("label") or res.get("label"),
            "rounds": job.get("rounds") if job.get("rounds") is not None else res.get("rounds"),
            "built": job.get("built") if job.get("built") is not None else res.get("built"),
            "job_status": job.get("job_status") or res.get("job_status"),
            "measured": keep, "items": (res.get("checks") or job.get("checks") or res.get("items")
                                        or job.get("items") or []),
            "path": job.get("path"), "code_reason": job.get("code_reason") or res.get("code_reason")}


def fixture_from_run(run_path: pathlib.Path, *, rounds_budget: int = 12, recorded_date: str = "",
                     read_model: str = "claude-sonnet-5-5") -> dict:
    """Write a fixture from a run this tool made: its read, every recipe and its own measured result.

    The read and the recipes are copied as the model wrote them, and the expect is the replay's own result - the
    same pipeline, the same worker and the same recording, so it is the run again and not a number chosen by hand.
    The recording says it is live (`recorded_live`), which model read and wrote it, and on which day.
    """
    doc = replay_run(run_path, rounds=rounds_budget, write_fixture=False,
                     recorded_mode=f"live Sonnet run, {recorded_date}")
    target = HERE / "tests" / "fixtures" / "gate_recipes" / f"{doc['id']}.json"
    old = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {}
    run = json.loads(run_path.read_text(encoding="utf-8"))
    row = (run.get("results") or [run])[0]
    models = sorted({m.get("model") for m in row.get("models") or [] if m.get("model")})
    fixture = {"brief": doc["brief"], "brief_file": old.get("brief_file") or "", "read_answer": doc["read_answer"],
               "read_calls_replayed": max(1, int(row.get("read_calls") or 1)), "recipes": doc["recipes"],
               "expect": doc["expect"],
               "recorded_live": True, "recorded_date": recorded_date,
               "recorded_model": read_model, "recorded_models": models,
               "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(run_path.stat().st_mtime)),
               "recorded_mode": (f"live Sonnet run of {recorded_date}: the read and every recipe are the model's "
                                 "own; the expect is that run replayed on the same worker"),
               "seconds": row.get("seconds"), "cost_usd": row.get("cost_usd"),
               "previews": 1, "rounds_budget": rounds_budget, "recorded_from": run_path.name}
    target.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    fixture["fixture"] = str(target.relative_to(HERE))
    return fixture


def replay_run(run_path: pathlib.Path, *, rounds: int = 4, write_fixture: bool = True,
               recorded_mode: str = "replay of a live run") -> dict:
    """Run a recorded brief again through the current pipeline, with no model call at all.

    The read and every recipe come from a run that was recorded live; the pipeline, the worker and the judge are
    the current ones. This is how a fixture's `expect` is refreshed after a fix without spending money - and how a
    recording made before a fix is checked against the code that ships.
    """
    import read_contract

    doc = json.loads(run_path.read_text(encoding="utf-8"))
    row = (doc.get("results") or [doc])[0]
    if "brief" not in row and doc.get("brief"):
        row = dict(doc)
    read_answer = row.get("read_answer") or ""
    if not read_answer:
        # the live run keeps the read answer in the fixture it wrote, not in its own row
        old = HERE / "tests" / "fixtures" / "gate_recipes" / f"{row.get('id')}.json"
        if old.exists():
            read_answer = (json.loads(old.read_text(encoding="utf-8")) or {}).get("read_answer") or ""
    recipes = row.get("recipes") or []
    if not read_answer:
        raise SystemExit(f"{run_path}: no recorded read")    # k4 is a conflict: it has a read and no recipe

    t0 = time.time()
    out = design_gate.run_job(row["brief"], ask_read=lambda *a, **k: read_answer,
                              ask_recipe=_replay_recipes(recipes), previews=1, rounds=rounds)
    brief_id = row.get("id") or run_path.stem
    got = {"id": brief_id, "brief": row.get("brief"), "state": out.get("design_state") or out.get("state"),
           "rounds": out.get("rounds"), "built": (out.get("variants") or [{}])[0].get("built") if out.get("variants") else None,
           "seconds": round(time.time() - t0, 1), "cost_usd": 0.0, "expect": _expect(out),
           "feed": [{k: v for k, v in e.items() if k in ("stage", "round", "state", "why")} for e in out.get("events") or []],
           "recipes": recipes, "read_answer": read_answer, "models": [{"path": "replay", "model": "recorded"}]}
    del read_contract
    if write_fixture:
        fixture = {"brief": row["brief"], "brief_file": row.get("brief_file") or "",
                   "read_answer": read_answer, "read_calls_replayed": 1, "recipes": recipes,
                   "expect": got["expect"], "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "seconds": got["seconds"], "previews": 1, "rounds_budget": rounds,
                   "recorded_from": str(run_path.name), "recorded_mode": recorded_mode}
        target = HERE / "tests" / "fixtures" / "gate_recipes" / f"{got['id']}.json"
        target.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        got["fixture"] = str(target.relative_to(HERE))
    return got


def _replay_recipes(recipes: list):
    box = {"i": 0}

    def ask(payload):
        i = min(box["i"], len(recipes) - 1)
        box["i"] += 1
        return recipes[i]
    return ask


def run_one(brief_id: str, brief: str, *, rounds: int = 4, write_fixture: bool = False,
            previews: int = 1) -> dict:
    t0 = time.time()
    before = _usage()
    with Recorder() as rec:
        code, answer, job = _post_chat(brief, previews=previews)
    after = _usage()
    res = job.get("result") or {}
    # The read that produced the locked contract is kept in the row itself: a later replay of this run then uses the
    # same contract the live recipe was written against, and a fixture made from it is consistent by construction.
    read_answer, read_calls = _accepted_read(rec, brief)
    doc = {"id": brief_id, "brief": brief, "http": code, "answer": answer.get("answer"),
           "read_answer": read_answer, "read_calls": read_calls,
           "state": res.get("state"), "rounds": res.get("rounds"), "built": res.get("built"),
           "models": rec.models, "recipes_returned": len(rec.recipes), "recipes": rec.recipes,
           "read_calls": len(rec.read_answers), "seconds": round(time.time() - t0, 1),
           "cost_usd": round(_cost(after) - _cost(before), 6), "expect": _expect(job),
           "feed": [{k: v for k, v in e.items() if k in ("stage", "round", "state", "why", "path", "model",
                                                         "features", "error", "failed", "unchecked")}
                    for e in job.get("events") or []][:40]}
    if write_fixture:
        read_answer, calls = (read_answer or "", read_calls or 0)
        fixture = {"brief": brief, "brief_file": f"tests/fixtures/briefs/bughunt-6des-{brief_id}.txt",
                   "read_answer": read_answer, "read_calls_replayed": max(1, calls),
                   "recipes": rec.recipes or [], "expect": doc["expect"],
                   "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "recorded_mode": "live Sonnet run (run_gate_live, this working tree)",
                   "seconds": doc["seconds"], "previews": previews, "rounds_budget": rounds}
        out = HERE / "tests" / "fixtures" / "gate_recipes" / f"{brief_id}.json"
        out.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        doc["fixture"] = str(out.relative_to(HERE))
    return doc


INTI30_DOC = HERE / "qa" / "30-brief-inti-target-23des.md"
INTI30_FIXTURES = HERE / "tests" / "fixtures" / "briefs"


def _inti30() -> list[tuple[str, str, str]]:
    """The thirty core briefs, with the result each one must reach (Bagian 1 of 9 Dec 2026).

    The table has four columns: number, origin, the brief exactly as Arya's list gives it, and the expected result.
    The brief text must also be the one-line fixture under `tests/fixtures/briefs/inti30-NN.txt`, so a run and a
    file cannot drift; the backticks around the brief in the table are markup and are not part of the text.
    -> [(id, brief, expected)]
    """
    out = []
    for line in INTI30_DOC.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 4 or not cells[0].isdigit():
            continue
        no, _origin, brief, expected = cells
        if len(brief) >= 2 and brief.startswith("`") and brief.endswith("`"):
            brief = brief[1:-1]
        path = INTI30_FIXTURES / f"inti30-{int(no):02d}.txt"
        text = path.read_text(encoding="utf-8").strip()
        if text != brief:
            raise SystemExit(f"{path.name} is not the brief in the target file: {text!r}")
        out.append((f"inti30-{int(no):02d}", brief, expected))
    if len(out) != 30:
        raise SystemExit(f"the target file lists {len(out)} briefs, not 30")
    return out


def _briefs_from(path: pathlib.Path, rows: tuple[int, int] | None) -> list[tuple[str, str]]:
    out = []
    lines = path.read_text(encoding="utf-8").splitlines()
    picked = lines[rows[0] - 1:rows[1]] if rows else lines
    for line in picked:
        if "|" not in line:
            continue
        left, right = line.split("|", 1)
        left = left.strip()
        if not left.isdigit():
            continue
        out.append((f"brief-{int(left):02d}", right.strip()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", help="a brief id under tests/fixtures/briefs (bughunt-6des-<id>.txt)")
    ap.add_argument("--briefs", help="a named set: `inti30` is the thirty core briefs of 23 Dec 2026")
    ap.add_argument("--briefs-file", help="a `id | text` file, e.g. qa/briefs-100.md")
    ap.add_argument("--rows", help="1-based inclusive row range in that file, e.g. 8-30")
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--previews", type=int, default=1)
    ap.add_argument("--write-fixture", action="store_true")
    ap.add_argument("--replay-run", help="a JSON written by this tool: replay its read and recipes, no model call")
    ap.add_argument("--fixture-from-run", help="a JSON written by this tool: write its own row as the fixture, no model call")
    ap.add_argument("--recorded-date", default="", help="the day the live run was made (YYYY-MM-DD)")
    ap.add_argument("--recorded-mode", default="replay of a live run",
                    help="what the fixture's own record says its recipes are (a live run, or a hand-written one)")
    ap.add_argument("--out", default="rounds_data/gate-live.json")
    args = ap.parse_args()

    if args.fixture_from_run:
        got = fixture_from_run(HERE / args.fixture_from_run, rounds_budget=args.rounds,
                               recorded_date=args.recorded_date)
        print(f"{got['brief'][:60]}: {got['expect'].get('state')} after {got['expect'].get('rounds')} round(s), "
              f"{len(got['recipes'])} recipe(s) -> {got['fixture']}")
        return 0

    if args.replay_run:
        doc = replay_run(HERE / args.replay_run, rounds=args.rounds, write_fixture=args.write_fixture,
                         recorded_mode=args.recorded_mode)
        print(f"{doc['id']}: {doc['state']} after {doc['rounds']} round(s) -> {doc.get('fixture')}")
        for item in (doc.get("expect") or {}).get("items") or []:
            if item.get("state") != "pass":
                print(f"   {item.get('state')}: {item.get('id')} {item.get('reason')}")
        return 0

    rows = None
    if args.rows:
        a, _, b = args.rows.partition("-")
        rows = (int(a), int(b or a))
    jobs: list[tuple[str, str]] = []
    expected: dict[str, str] = {}
    if args.briefs:
        if args.briefs != "inti30":
            ap.error("unknown --briefs set; only `inti30` is defined")
        for brief_id, brief, want in _inti30():
            jobs.append((brief_id, brief))
            expected[brief_id] = want
    if args.brief:
        path = HERE / "tests" / "fixtures" / "briefs" / f"bughunt-6des-{args.brief}.txt"
        jobs.append((args.brief, path.read_text(encoding="utf-8").strip()))
    if args.briefs_file:
        jobs += _briefs_from(HERE / args.briefs_file, rows)
    if not jobs:
        ap.error("give --brief, --briefs inti30 or --briefs-file")

    results = []
    for brief_id, brief in jobs:
        print(f"== {brief_id}: {brief[:90]}", flush=True)
        try:
            doc = run_one(brief_id, brief, rounds=args.rounds, write_fixture=args.write_fixture,
                          previews=args.previews)
        except Exception as e:                      # a crashed brief is a result, not a lost brief
            doc = {"id": brief_id, "brief": brief, "state": "crashed", "error": f"{type(e).__name__}: {e}"}
        if brief_id in expected:
            doc["expected"] = expected[brief_id]
            print(f"   expected: {doc['expected'][:160]}", flush=True)
        results.append(doc)
        print(f"   {doc.get('state')} after {doc.get('rounds')} round(s), cost {doc.get('cost_usd')} USD, "
              f"{doc.get('seconds')} s", flush=True)
        for row in (doc.get("expect") or {}).get("items") or []:
            if row.get("state") != "pass":
                print(f"   {row.get('state')}: {row.get('id')} {row.get('reason')}", flush=True)

    out = HERE / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"results": results, "usage": _usage()}, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"wrote {out.relative_to(HERE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
