"""The one door a design brief goes through (Bagian 3, 6 Dec 2026).

Before this, a brief could be caught by several doors in `main.py` before it ever reached a contract: the router's
part library (a "gear wheel" became a library gear), a primitive ("braket" became a box), the template ladder, the
code path in the browser, or the colleague layer. Each of those answered without a locked contract, and none of
them measured the part against what the brief said.

Now there is one door:

    a design brief  -> read_contract (Claude reads the whole brief, code validates it)
                    -> recipe_from_claude (Studio features, every step says what it satisfies)
                    -> the worker builds and measures it
                    -> contract_check is the only thing that can say `done`

    a question      -> the colleague/chat layer, which is allowed to talk and is not allowed to design

This module is the door: `classify()` says which of the two a message is, and `run_job()` runs a brief through the
pipeline and returns the shape `design_job` and the Studio already poll. It has no part library, no primitive, no
template and no second AI provider: if Claude is not there the answer is `ai_unavailable`, never a regex design.

The engine is `design_pipeline`; the judge is `contract_check`. A part the feature tree cannot make is reported as
`needs_feature: <name>` with the feature named, not quietly built another way.
"""
from __future__ import annotations

import re
import time

import design_pipeline

# The six stages the Studio's bar has always drawn, in that order. The new path fills the ones it really runs and
# says `not_run` for the ones it does not (a bar with a stage it did not run would be a lie, not a feature).
STAGES = ("read", "research", "calculate", "concept", "variants", "show_and_choose")

_ASK = re.compile(r"\b(?:design|make|create|build|draw|model|bikin|buat(?:kan)?|desain|cari(?:kan)?|rancang|"
                  r"gambar)\b", re.I)
_QUESTION = re.compile(r"^(?:what|why|how|which|who|when|where|is|are|does|do|can|could|should|apa|kenapa|"
                       r"mengapa|bagaimana|gimana|berapa|mana|apakah|bisakah)\b", re.I)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?")


def classify(text: str) -> dict:
    """-> {kind: "brief"|"question", why}. A brief asks for a part or an assembly; nothing else is a door.

    A question is a question even when it holds a number ("what is the ISO 273 clearance for M8?"); a brief is a
    request to design something, with or without numbers ("bikin braket" is the exact S2 brief). No part name routes
    anywhere: a gear wheel is a brief, not a library lookup.
    """
    body = str(text or "").strip()
    if not body:
        return {"kind": "question", "why": "an empty message is not a design brief"}
    first = body.split(".")[0].strip()
    if _QUESTION.match(first) and not _ASK.match(first):
        return {"kind": "question", "why": "it starts as a question and asks for no part"}
    if _ASK.search(first):
        return {"kind": "brief", "why": "it asks for a part or an assembly"}
    # A sentence with sizes but no verb ("braket L, pelat 3 mm, 60 x 40") is still a brief: the engineer wrote a
    # bill of sizes, not a question.
    if len(_NUMBER.findall(body)) >= 2 and not first.endswith("?"):
        return {"kind": "brief", "why": "it states sizes to design to"}
    return {"kind": "question", "why": "it asks for no part and states no sizes"}


def _event(stage: str, status: str, message: str, round_no: int = 0) -> dict:
    return {"t": round(time.time(), 2), "step": stage, "stage": stage, "status": status, "round": round_no,
            "message": message}


def _stages(out: dict) -> list[dict]:  # noqa: D401 - the six stages, from what ran
    """The six-stage bar, from what the pipeline really did."""
    contract = out.get("contract") or {}
    written = bool(out.get("recipe"))
    built = bool(out.get("measured"))
    judged = out.get("result") is not None
    state = str(out.get("state") or "")
    rows = [
        {"stage": "read", "state": "done" if contract.get("state") == "locked" else
         ("failed" if state in ("read_failed", "ai_unavailable", "ai_timeout") else "not_run"),
         "why": None if contract.get("state") == "locked" else out.get("error")},
        {"stage": "research", "state": "not_run",
         "why": "the new path does not research the market for a part; the brief and the material table are the "
                "sources it uses"},
        {"stage": "calculate", "state": "not_run",
         "why": "no size is calculated here: every number is the brief's or an assumption the recipe labels"},
        {"stage": "concept", "state": "done" if written else "not_run"},
        {"stage": "variants", "state": "done" if built else ("failed" if out.get("feed") else "not_run"),
         "why": None if built else "Claude wrote no recipe that the worker could build"},
        {"stage": "show_and_choose", "state": "done" if judged else "not_run",
         "why": None if judged else "nothing was measured, so nothing could be judged"},
    ]
    return rows


def _variant_from(v: dict, contract: dict, brief: str) -> dict:
    """One row per design of a five-preview run: its own recipe, measurement, judgement and preview."""
    row = _variant({"contract": contract, "result": v.get("result"), "recipe": v.get("recipe"),
                    "measured": v.get("measured"), "code_path": False}, brief)
    row["variant"] = v.get("variant")
    if v.get("preview"):
        row["preview"] = v["preview"]
    if v.get("error"):
        row["error"] = v["error"]
    # X36: the state the variant writer ended in (`rejected`, `build_failed`) travels with the row, so the card can
    # say it was rejected, with the reason, instead of inviting the engineer to build it again.
    if v.get("state"):
        row["state"] = v.get("state")
        if v.get("state") in ("build_failed", "rejected") and not row.get("status_reason"):
            row["status_reason"] = row.get("error")
        row["status"] = "build_failed" if v.get("state") == "build_failed" else row["status"]
        row["exportable"] = row.get("status") == "done"
    return row


def _from_variants(vout: dict, brief: str) -> dict:
    """The five-preview run, in the shape the rest of the door reads (the selected design is the one judged)."""
    rows = vout.get("variants") or []
    chosen = next((v for v in rows if v.get("variant") == vout.get("selected")), None) or \
        next((v for v in rows if v.get("measured")), {})
    return {"state": vout.get("state"), "contract": vout.get("contract"), "recipe": chosen.get("recipe"),
            "measured": chosen.get("measured"), "result": chosen.get("result"),
            "views": (chosen.get("measured") or {}).get("png") and {"state": "ok"} or None,
            "feed": vout.get("feed") or [], "rounds": 1 if chosen.get("result") else 0,
            "error": vout.get("error"), "variants": rows, "selected": vout.get("selected")}


def _variant(out: dict, brief: str) -> dict:
    """One row in the shape the card reads: the recipe, the measurement, the contract and its check."""
    contract = out.get("contract") or {}
    result = out.get("result") or {}
    recipe = out.get("recipe") or {}
    measured = out.get("measured") or {}
    # A measurement the worker refused is not a build: the seven-brief run of 7 Dec 2026 showed `built: 1` next to
    # `{"state": "failed", "http": 400}`, which reads as a part that exists when nothing does.
    built = bool(measured) and measured.get("state") != "failed"
    steps = recipe.get("steps") or []
    vol = measured.get("volume")
    bounds = measured.get("bounds")
    # Part 1 of 10 Dec 2026: the worker's own mesh travels with the row, so the Studio shows the solid the worker
    # built and measured instead of building the recipe again in the browser.
    mesh = measured.get("mesh") if isinstance(measured.get("mesh"), dict) else None
    kernel = {"state": "ok" if built else str(measured.get("state") or "failed"),
              "volume_mm3": vol, "bounds": bounds, "solid": built}
    row = {
        "name": str(recipe.get("approach") or "the judged design")[:120],
        "idea": "read by Claude, built by the worker, judged item by item",
        "built": built,
        # X35 of 10 Dec 2026: `ok` is the judge's word, never "a solid exists". The Studio used to read `built`
        # and write `done`, so a variant with four red items said "All checks pass".
        "ok": bool(result.get("done")),
        "rung": "contract pipeline",
        "steps": steps,
        # The evidence `variant_status` reads, so a row the worker built and measured is counted as built there too.
        # Without this the job said `done` while `one_status` said "0 of 1 variants were built and measured"
        # (Manus session A, 10 Dec 2026).
        "kernel": kernel,
        # "Measured" means the worker measured something on the solid: a volume, its bounds, or the faces and the
        # holes it found. A payload with none of those is an answer, not a measurement.
        "measure": {"measured": any(measured.get(k) is not None for k in
                                     ("volume", "bounds", "planes", "cylinders", "angles", "holes")),
                    "kernel": kernel, "numbers": measured.get("numbers")},
        "mesh": mesh,
        "bbox": bounds,
        "cad": {"title": str(recipe.get("approach") or "design")[:80], "material": recipe.get("material"),
                "steps": steps, "feature_tree": steps, "numbers": [],
                "contract": contract, "check": result, "measured": measured,
                "mesh": mesh, "bbox": bounds},
        "contract": contract, "check": result,
        "preview": {"state": "ok" if (measured.get("png") or {}).get("iso") else "unavailable",
                    "reason": None if (measured.get("png") or {}).get("iso") else "the worker supplied no view"},
        "checks": result.get("items") or [],
        "status_why": {}, "recipe_validated": bool(steps) and not out.get("code_path"),
        "geometry_built": built, "geometry_measured": built and measured.get("volume") is not None,
        "dfm_status": "not_checked", "fea_status": "not_checked",
        # Part 3 of 7 Dec 2026: a code part says so, with the reason it was made that way.
        "path": "code" if out.get("code_path") else "features",
        "code_reason": out.get("code_reason"),
        "label": ("part kode" if out.get("code_path") else
                  ("judged by the contract" if result.get("done") else "not finished")),
    }
    # One word per variant, from the variant's own evidence (Bagian 1, 10 Dec 2026): the row carries `status` and
    # `exportable`, so the Studio never has to derive them, and `ok` cannot disagree with the contract result.
    import variant_status
    one = variant_status.root([row])
    row["status"] = one.get("state") if result.get("done") else (
        "not_finished" if built else "build_failed")
    row["status_reason"] = one.get("reason") or (None if result.get("done") else str(out.get("error") or ""))
    row["one_status"] = one
    row["exportable"] = row["status"] == "done"
    return row


def _answer(out: dict, brief: str = "") -> str:
    if _indonesian(brief):
        return _answer_id(out)
    contract = out.get("contract") or {}
    result = out.get("result") or {}
    state = out.get("state")
    if state == "ai_unavailable":
        return ("Claude isn't configured on the server, so no design was made. The brief is kept as it was written; "
                "nothing is designed from regexes.")
    if state == "ai_budget_reached":
        return ("Today's AI budget is spent, so no design was made: " + str(out.get("error") or "") +
                ". The brief is kept as it was written; nothing is designed from regexes.")
    if state == "read_failed":
        return f"Claude's reading did not produce a valid contract: {out.get('error')}"
    if state == "conflict":
        why = "; ".join(str(c.get("why") or "") for c in out.get("conflicts") or [])
        return ("The brief states two numbers that cannot both hold: " + why +
                ". IDRIS keeps both numbers and does not design against a conflict; say which one is right and the "
                "design runs again.")
    if state == "needs_feature":
        return ("This part needs a feature the worker does not have: " + str(out.get("needs_feature") or "") +
                ". IDRIS says so instead of building a different part.")
    items = result.get("items") or []
    passed = [r for r in items if r.get("state") == "pass"]
    failed = [r for r in items if r.get("state") not in ("pass",)]
    head = (f"Built and judged: {len(passed)} of {len(items)} contract items pass"
            + (f" after {out.get('rounds')} round(s)." if out.get("rounds") else "."))
    if not failed:
        return head + " Every item the brief states is measured on the part."
    lines = [head, "Not passing:"]
    for r in failed[:12]:
        lines.append(f"- {r.get('id')} ({r.get('kind')}): {r.get('state')} - {r.get('reason') or ''}".strip())
    return "\n".join(lines)


def _indonesian(brief: str) -> bool:
    try:
        import brief as brief_mod
        return brief_mod.language(brief) == "id"
    except Exception:
        return False


def _answer_id(out: dict) -> str:
    """The same honest answer in the brief's own language (S2 is exactly `bikin braket`)."""
    result = out.get("result") or {}
    state = out.get("state")
    if state == "ai_unavailable":
        return ("Claude belum terpasang di server, jadi tidak ada desain yang dibuat. Brief-nya disimpan apa adanya; "
                "IDRIS tidak mendesain dari pola teks.")
    if state == "ai_budget_reached":
        return ("Anggaran AI hari ini sudah habis, jadi tidak ada desain yang dibuat: " +
                str(out.get("error") or "") + ". Brief-nya disimpan apa adanya; IDRIS tidak mendesain dari pola teks.")
    if state == "read_failed":
        return f"Pembacaan Claude tidak menghasilkan kontrak yang sah: {out.get('error')}"
    if state == "conflict":
        why = "; ".join(str(c.get("why") or "") for c in out.get("conflicts") or [])
        return ("Brief ini menyebut dua angka yang tidak bisa benar bersamaan: " + why +
                ". IDRIS menyimpan kedua angka dan tidak mendesain di atas konflik; sebutkan mana yang benar, "
                "lalu desain dijalankan lagi.")
    if state == "needs_feature":
        return ("Part ini butuh fitur yang belum ada di worker: " + str(out.get("needs_feature") or "") +
                ". IDRIS mengatakannya, bukan membangun part lain.")
    items = result.get("items") or []
    passed = [r for r in items if r.get("state") == "pass"]
    rest = [r for r in items if r.get("state") != "pass"]
    head = (f"Sudah dibangun dan dinilai: {len(passed)} dari {len(items)} butir kontrak lolos"
            + (f" setelah {out.get('rounds')} putaran." if out.get("rounds") else "."))
    if not rest:
        return head + " Setiap angka yang disebut brief terukur di part."
    lines = [head, "Yang belum lolos:"]
    for r in rest[:12]:
        lines.append(f"- {r.get('id')} ({r.get('kind')}): {r.get('state')} - {r.get('reason') or ''}".strip())
    assumed = [r for r in items if r.get("label") == "assumed"]
    if assumed:
        lines.append("Angka yang saya asumsikan: " + ", ".join(str(r.get("quote") or r.get("id")) for r in assumed[:8]) +
                     ". Sebutkan angkanya kalau mau saya pakai angka lain.")
    return "\n".join(lines)


def run_job(brief: str, *, provider=None, ask_read=None, ask_recipe=None, build=None, material=None,
            process=None, rounds: int = design_pipeline.MAX_ROUNDS, feed: list | None = None,
            on_event=None, previews: int = 1) -> dict:
    """One brief through the one door -> the result shape `design_job` and the Studio poll.

    No `cad_fn`, no template, no rules: the engine and the judge are the pipeline. `ask_read`, `ask_recipe` and
    `build` are injectable so a test drives it with a recorded answer and a stub worker; in a real run they are
    Claude and `cad_worker_client`.
    """
    t0 = time.time()
    # Part 4 of 10 Dec 2026: the Studio's real-stack test runs this door on recorded Claude answers, so it needs no
    # key and spends nothing. Only a brief that was recorded takes this path.
    if ask_read is None and ask_recipe is None:
        try:
            import replay_briefs
            got = replay_briefs.asks(brief)
        except Exception:
            got = None
        if got:
            ask_read, ask_recipe = got
    gate = classify(brief)
    if gate["kind"] != "brief":
        return {"ok": False, "state": "not_a_design", "design_state": "not_a_design", "error": gate["why"],
                "brief": str(brief or ""), "events": [], "stages": [], "variants": [], "concepts": [],
                "contract": None, "answer": "That is a question, not a design brief. The chat answers it; no "
                                            "design job was started.", "elapsed_s": 0.0}
    if int(previews) > 1:
        # Rule 10: the engineer chooses from pictures, so the door asks for that many designs, builds each one and
        # shows each one's own preview; the selected design is still the only one whose measurement decides `done`.
        out = _from_variants(design_pipeline.run_variants(
            str(brief or ""), count=int(previews), provider=provider, ask_read=ask_read,
            ask_recipe=ask_recipe, build=build, material=material, process=process, feed=feed), brief)
    else:
        out = design_pipeline.run(str(brief or ""), provider=provider, ask_read=ask_read, ask_recipe=ask_recipe,
                                  build=build, material=material, process=process, rounds=rounds, feed=feed)
    state = str(out.get("state") or "")
    rows = _stages(out)
    events = []
    for f in out.get("feed") or []:
        stage = str(f.get("stage") or "read")
        status = str(f.get("state") or f.get("verdict") or "pass")
        message = " ".join(str(f.get(k) or "") for k in ("why", "reason", "error", "path")).strip() or stage
        # X39 of 10 Dec 2026: one set of stage words for the events and the bar: done | failed | not_checked |
        # not_run. A failed round used to arrive as `fail`, which no reader knew, and the bar drew it as done.
        events.append(_event(stage, "failed" if status in ("failed", "rejected", "build_failed", "unsupported") else
                             ("not_checked" if status in ("conflict",) else "done"),
                             message[:300], int(f.get("round") or 0)))
    for r in rows:
        if r["state"] != "not_run":
            events.append(_event(r["stage"], r["state"] if r["state"] in ("done", "failed", "not_checked")
                                 else "failed",
                                 str(r.get("why") or f"stage {r['stage']} {r['state']}")))
    if out.get("variants"):
        variants = [_variant_from(v, out.get("contract") or {}, brief) for v in out["variants"]]
    else:
        variant = _variant(out, brief) if (out.get("recipe") or out.get("measured")) else None
        variants = [variant] if variant else []
    if state == "needs_feature" and out.get("needs_feature"):
        events.append(_event("variants", "not_checked", "needs feature: " + str(out["needs_feature"])))
    # An assembly's verdict lives in its parts, not in one `result`: lift each part's judged items so the door's
    # answer shows the numbers that decided it (Bagian 2 of 9 Dec 2026), and count the parts that are done.
    checks = (out.get("result") or {}).get("items") or []
    built_parts = []
    if out.get("assembly"):
        checks = []
        for name, row in (out.get("parts") or {}).items():
            for item in ((row or {}).get("result") or {}).get("items") or []:
                checks.append({**item, "id": f"{name}.{item.get('id')}", "part": name})
            if (row or {}).get("state") == "done":
                built_parts.append(name)
    import variant_status
    # Part 2 of 10 Dec 2026: ONE status, from the variants. `done` is not decided here from one contract result and
    # then written next to a `one_status` that says otherwise; it is what `variant_status.root` says, and nothing
    # else. `done` therefore needs every variant built AND measured AND every item passed.
    if out.get("assembly"):
        # An assembly is judged part by part, so its one status counts the parts, not the variants (it has none).
        parts_n = len(out.get("parts") or {})
        all_done = state == "done" and bool(parts_n) and len(built_parts) == parts_n
        root = {"state": "done" if all_done else "not_finished", "built": len(built_parts), "variants": parts_n,
                "assembly": True,
                "reason": None if all_done else f"{len(built_parts)} of {parts_n} parts were built and judged"}
    else:
        root = variant_status.root(variants, ai_unavailable=state == "ai_unavailable")
    root_state = str(root.get("state") or "not_finished")
    done = root_state == "done" and state == "done"
    if done:
        job_state, job_status = "done", "done"
    else:
        # `done` is the only word the one status can give; every other word comes from it too, so the job can never
        # be finished while the variants it is made of are not.
        if out.get("assembly") and state in ("not_finished", "needs_input", "conflict", "failed", "stopped",
                                             "not_checked", "ai_unavailable", "ai_timeout"):
            job_state = state
        elif root_state in ("ai_unavailable", "ai_timeout", "stopped", "not_checked"):
            job_state = root_state
        elif state in ("ai_timeout", "ai_budget_reached", "conflict", "needs_feature", "read_failed"):
            job_state = state
        else:
            job_state = "not_finished"
        job_status = ("ai_timeout" if job_state == "ai_timeout" else
                      "needs_input" if job_state == "conflict" else
                      "not_finished" if job_state in ("not_finished", "needs_feature", "not_checked") else
                      "ai_unavailable" if job_state == "ai_unavailable" else "failed")
    # X42 of 10 Dec 2026: the Studio's contract panel reads `contract.check.items`, and only a recheck ever wrote
    # it. The gate now writes the check it made, so a job that is done carries the rows the panel draws.
    contract_out = out.get("contract")
    if isinstance(contract_out, dict) and isinstance(out.get("result"), dict):
        import contract_check
        check_rows = []
        for r in out["result"].get("items") or []:
            r = dict(r) if isinstance(r, dict) else r
            if isinstance(r, dict) and r.get("observed_display") is None and r.get("observed") is not None:
                r["observed_display"] = contract_check.display(r.get("observed"))
            check_rows.append(r)
        contract_out = {**contract_out,
                        "check": {**out["result"], "items": check_rows,
                                  "source": "the contract check of this job"}}
    # X37: a conflict is a question the engineer can answer, with both numbers and the brief's own words.
    questions = []
    for c in (contract_out or {}).get("conflicts") or []:
        ids = [i for i in (c.get("items") or []) if i is not None]
        nums = [f"{i.get('value') or i.get('value_mm')} {i.get('unit') or 'mm'}"
                for i in (contract_out.get("items") or [])
                if isinstance(i, dict) and i.get("id") in ids and i.get("value") is not None]
        quote = str(c.get("quote") or "").strip()
        questions.append({"k": c.get("id") or "conflict", "kind": "conflict", "reason_code": "conflict",
                          "values": nums, "quote": quote,
                          "question": ("Which number is right: " + " or ".join(nums or ["(the brief's numbers)"])
                                       + (f" (\u201c{quote}\u201d)?" if quote else "?"))})
    job = {
        "ok": bool(variants), "state": job_state, "design_state": state,
        "rule": "one door: contract -> recipe -> worker -> judge",
        "contract": contract_out, "result": out.get("result"), "measured": out.get("measured"),
        "questions": questions[:3], "job_reason_code": (None if done else (
            "conflict" if job_state == "conflict" else "not_finished" if job_state in ("not_finished", "needs_feature")
            else "ai_timeout" if job_state == "ai_timeout" else "ai_unavailable" if job_state == "ai_unavailable"
            else "failed")),
        "views": out.get("views"), "rounds": out.get("rounds") or 0, "recipe": out.get("recipe"),
        "variants": variants, "concepts": variants, "variants_of": len(variants),
        "steps": (out.get("recipe") or {}).get("steps") or [],
        "events": events, "stages": rows, "stage": next((r["stage"] for r in rows if r["state"] not in ("done", "not_run")), None),
        "feed": out.get("feed") or [], "answer": _answer(out, brief),
        "checks": checks,
        "not_checked": [r.get("id") for r in (out.get("result") or {}).get("unchecked") or []],
        "label": "Validated" if done else "Not validated",
        # One source for the count too: a row that says `built` while the one status counted nothing is the old bug.
        "built": int(root.get("built") or 0),
        "assembly": out.get("checks_assembly") if out.get("assembly") else None, "one_status": root,
        # A job that ran and did not pass is `not_finished`, not `failed`: it has a contract, its variants and the
        # items that are red, and the Studio draws them. `failed` is kept for a job that could not design at all.
        "job_status": job_status,
        "job_reason": None if done else (out.get("error") or root.get("reason")),
        "elapsed_s": round(time.time() - t0, 1),
        "path": "design_gate",
    }
    if on_event:
        for e in events:
            try:
                on_event(e)
            except Exception:
                pass
    return job
