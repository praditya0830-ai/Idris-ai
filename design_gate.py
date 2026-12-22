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
_DIGIT = re.compile(r"\d")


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
    # 22 Dec 2026 (uji-100 briefs 23 and 92): "bearing 6310" and "cable clip for 6 mm cable, screw mount" were sent to
    # the chat as questions because they hold one number and no verb. A statement (not a question form, no "?") that
    # carries a size or a designation is a bill for a part, the same as one with two sizes. Words alone ("hello",
    # "toggle clamp base plate") still go to the chat, which asks for the sizes instead of starting a job.
    if _DIGIT.search(body) and not body.rstrip().endswith("?") and not _QUESTION.match(first):
        return {"kind": "brief", "why": "it names a part with a size or a designation"}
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
        # Phase 2 of 12 Dec 2026: the DFM evidence travels with the variant, so `variant_status.dfm_status` reads what
        # really ran instead of a constant "not checked", and the card and the answer say the same word.
        "dfm": result.get("dfm") if isinstance(result.get("dfm"), dict) else None,
        "fea": result.get("fea") if isinstance(result.get("fea"), dict) else None,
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
    # S2 of 11 Dec 2026: DFM and strength are what this variant's own evidence says (`dfm`, `fea`), not a constant.
    six = variant_status.statuses(row)
    row["dfm_status"], row["fea_status"] = six["dfm_status"], six["fea_status"]
    row["status_why"] = {k: v for k, v in six["why"].items() if k in ("dfm_status", "fea_status")}
    one = variant_status.root([row])
    row["status"] = one.get("state") if result.get("done") else (
        "not_finished" if built else "build_failed")
    row["status_reason"] = one.get("reason") or (None if result.get("done") else str(out.get("error") or ""))
    row["one_status"] = one
    row["exportable"] = row["status"] == "done"
    return row


def _wants_report(brief: str) -> bool:
    return bool(re.search(r"\breport\b|\blaporkan\b|\bsebutkan\b|\blaporan\b", str(brief or ""), re.I))


# DFM display names by rule id (the suffix of a contract row's "dfm:<rule>" id).
# Which rules were checked always comes from the kind:"dfm" rows themselves;
# this map only labels a rule already in those rows, so the reply never
# claims a rule IDRIS does not have.
_DFM_RULE_LABELS = {
    "cavity": ("enclosed cavity", "rongga tertutup"),
    # P1w (13 Dec 2026): the weld rules a welded brief now carries.
    "weld_size": ("fillet weld leg (AWS D1.1 Table 7.7)", "ukuran las (AWS D1.1 Tabel 7.7)"),
    "weld_access": ("weld access angle", "akses las"),
    "haz": ("heat-affected zone", "daerah terpengaruh panas"),
}


def _dfm_checked_text(out: dict, indonesian: bool = False) -> str:
    """'1 rule checked (enclosed cavity). Other CNC rules (...) do not exist
    in IDRIS yet.' -- or '' when no DFM row ran."""
    result = out.get("result") or {}
    rows = [r for r in (result.get("items") or [])
            if isinstance(r, dict) and r.get("kind") == "dfm"
            and r.get("state") in ("pass", "fail")]
    if not rows:
        return ""
    names: list[str] = []
    for row in rows:
        rule = str(row.get("id") or "").split(":")[-1]
        label = _DFM_RULE_LABELS.get(rule)
        name = label[1 if indonesian else 0] if label else str(row.get("name") or rule)
        if name and name not in names:
            names.append(name)
    if not names:
        return ""
    process = str((result.get("dfm") or {}).get("process") or "")
    if not process:
        for row in rows:
            target = str(row.get("target") or "")
            if target.startswith("process:"):
                process = target.split(":", 1)[1].strip()
                break
    machining = any(k in process.lower()
                    for k in ("cnc", "mill", "turn", "drill", "machin"))
    welding = any(str(r.get("id") or "").split(":")[-1] in ("weld_size", "weld_access", "haz") for r in rows)
    if welding and not machining:
        # a welded part: the weld rules above are the ones that ran, and the reply must not pretend otherwise
        other = ("Aturan lain (sisa set CNC dan las) tidak ikut dicek." if indonesian else
                 "Other rules (the rest of the CNC and weld set) were not part of this check.")
        noun = "aturan" if indonesian else ("rule" if len(names) == 1 else "rules")
        return (f"{len(names)} {noun} dicek ({', '.join(names)}). {other}" if indonesian else
                f"{len(names)} {noun} checked ({', '.join(names)}). {other}")
    if indonesian:
        other = ("Aturan CNC lain (radius sudut dalam, akses tool) "
                 "belum ada di IDRIS." if machining else
                 f"Aturan {process or 'DFM'} lain belum ada di IDRIS.")
        return f"{len(names)} aturan dicek ({', '.join(names)}). {other}"
    other = ("Other CNC rules (internal corner radius, tool access) "
             "do not exist in IDRIS yet." if machining else
             f"Other {process or 'DFM'} rules do not exist in IDRIS yet.")
    noun = "rule" if len(names) == 1 else "rules"
    return f"{len(names)} {noun} checked ({', '.join(names)}). {other}"


def _dfm_separator(out: dict, indonesian: bool, code: str) -> str:
    """' -- 1 rule checked (...). Other ... yet. ' after a DFM verdict,
    or the plain ' \u00b7 ' separator when no DFM row ran."""
    checked = _dfm_checked_text(out, indonesian) if code in ("pass", "fail") else ""
    return f" \u2014 {checked} " if checked else " \u00b7 "


def _report(out: dict, brief: str) -> str:
    """A.7 of 11 Dec 2026: the three lists a brief that asks for a report gets, from the contract rows.

    Nothing here is written by the model: the measured rows carry the number the kernel read, the assumed rows
    carry the source the recipe wrote, and DFM / FEA say whether they ran and why. A brief that does not ask for a
    report gets no block.
    """
    if not _wants_report(brief):
        return ""
    rows = [r for r in ((out.get("result") or {}).get("items") or []) if isinstance(r, dict)]
    measured = [r for r in rows if r.get("state") == "pass" and r.get("label") != "assumed"]
    assumed = [r for r in rows if r.get("label") == "assumed"]
    lines = ["", "Dimensions measured on the part:"]
    lines += [f"- {r.get('quote') or r.get('id')}: {r.get('observed_display') or r.get('observed') or '-'}"
              for r in measured[:12]] or ["- none"]
    lines.append("Dimensions assumed, with their source:")
    lines += [f"- {r.get('quote') or r.get('id')}: {r.get('assumed_why') or 'no source stated'}"
              for r in assumed[:12]] or ["- none"]
    dfm = str(out.get("dfm_status") or "not_run")
    fea = str(out.get("fea_status") or "not_run")
    checked = _dfm_checked_text(out) if dfm in ("done", "pass") else ""
    lines.append(f"DFM: {'ran' if dfm in ('done', 'pass') else 'did not run'} ({dfm})"
                 + (f" \u2014 {checked} " if checked else ". ")
                 + f"FEA: {'ran' if fea in ('done', 'pass') else 'did not run'} ({fea}).")
    return "\n".join(lines)


def _conflict_text(out: dict) -> str:
    """G3 of 11 Dec 2026: the answer names both sides of the conflict, with both numbers.

    Muse and Manus both saw "...cannot both hold:" followed by nothing, because the answer read `out[\"conflicts\"]`
    and a declared conflict lives in the contract, not there. The text is built from the contract rows, so both
    quotes and both numbers are always in it.
    """
    contract = out.get("contract") or {}
    items = {str(i.get("id")): i for i in contract.get("items") or [] if isinstance(i, dict)}
    bits = []
    for c in contract.get("conflicts") or out.get("conflicts") or []:
        ids = [str(i) for i in (c.get("items") or [])]
        sides = [f"{items[i].get('quote')} ({i}: {items[i].get('value') or items[i].get('value_mm')} "
                 f"{items[i].get('unit') or 'mm'})" for i in ids if i in items]
        why = str(c.get("why") or "these two numbers cannot both hold")
        bits.append(" and ".join(sides) + f" cannot both hold ({why})" if sides else why)
    return "; ".join(bits) or "the brief's own numbers cannot both hold"


def _questions(contract: dict) -> list:
    """D.1 of 11 Dec 2026: a conflict becomes a question with BOTH sides, each side a button.

    The old question asked "which number is right" with no way to answer, and the answer text was empty. Each
    option names the side it keeps and what the other side becomes; the Studio shows them as buttons and sends the
    chosen side back with the job. `values` keeps both quotes and both numbers, so the panel never has to guess.
    """
    items = {str(i.get("id")): i for i in contract.get("items") or [] if isinstance(i, dict)}
    out = []
    for c in contract.get("conflicts") or []:
        ids = [str(i) for i in (c.get("items") or []) if i is not None]
        sides = [items[i] for i in ids if i in items]
        values = [{"id": i.get("id"), "quote": i.get("quote"),
                   "value": i.get("value") if i.get("value") is not None else i.get("value_mm"),
                   "unit": i.get("unit") or "mm"} for i in sides]
        # The hole is the side that is too big; the other side is the plate it is cut in.
        hole = next((s for s in sides if re.search(r"hole|lubang|Ø|⌀",
                                                   " ".join(str(s.get(k) or "") for k in ("quote", "value")))), None)
        plate = next((s for s in sides if s is not hole), None)
        options = []
        if hole is not None:
            options.append({"k": "keep-hole", "side": "hole", "item": hole.get("id"),
                            "label": (f"Pakai \u00d8{hole.get('value') or hole.get('value_mm')} \u2192 pelat "
                                      "diperbesar (ukuran pelat jadi assumed)"),
                            "effect": "the plate's size becomes assumed and the hole stays as the brief states"})
        if plate is not None:
            options.append({"k": "keep-plate", "side": "plate", "item": plate.get("id"),
                            "label": (f"Pertahankan pelat {plate.get('quote')} \u2192 lubang diperkecil "
                                      "(\u00d8 jadi assumed)"),
                            "effect": "the hole's diameter becomes assumed and the plate stays as the brief states"})
        out.append({"k": c.get("id") or "conflict", "kind": "conflict", "reason_code": "conflict",
                    "values": values, "quote": str(c.get("quote") or "").strip(),
                    "options": options, "free_text": True,
                    "question": ("Dua angka ini tidak bisa benar bersamaan: "
                                 + " dan ".join(f"{v.get('quote')} ({v.get('value')} {v.get('unit')})"
                                                for v in values)
                                 + ". Pilih satu sisi, atau tulis angkanya.")})
    return out[:3]


def _dfm_fea(out: dict, indonesian: bool = False) -> str:
    """S2 of 11 Dec 2026: DFM and strength from the job's own status and reason.

    The old sentence was a constant - "DFM: not checked · Strength: not checked (these two did not run)" - even on
    a job whose DFM had run. The word and the reason here come from `variant_status`, which reads the variant's own
    `dfm` / `fea` evidence.
    """
    why = (out.get("result") or {}).get("status_why") or out.get("status_why") or {}
    dfm = str(out.get("dfm_status") or "not_checked")
    fea = str(out.get("fea_status") or "not_checked")

    def word(code: str) -> str:
        if code == "pass":
            return "ran, pass" if not indonesian else "jalan, lolos"
        if code == "fail":
            return "ran, fail" if not indonesian else "jalan, gagal"
        if code == "running":
            return "running" if not indonesian else "berjalan"
        if code == "needs_input":
            return "not run: needs input" if not indonesian else "belum jalan: butuh masukan"
        if code == "unavailable":
            return "not run: unavailable" if not indonesian else "belum jalan: tidak tersedia"
        return "not checked" if not indonesian else "belum dicek"

    def one(label: str, code: str, key: str) -> str:
        reason = str(why.get(key) or "").strip()
        return f"{label}: {word(code)}" + (f" ({reason[:120]})" if reason and code != "pass" else "")

    return one("DFM", dfm, "dfm_status") + _dfm_separator(out, indonesian, dfm) + one("Strength" if not indonesian else "Kekuatan", fea,
                                                          "fea_status")


def _answer(out: dict, brief: str = "") -> str:
    if _indonesian(brief):
        return _answer_id(out, brief)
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
        why = _conflict_text(out)
        return ("The brief states two numbers that cannot both hold: " + why +
                ". IDRIS keeps both numbers and does not design against a conflict; say which one is right and the "
                "design runs again.")
    if state == "needs_feature":
        return ("This part needs a feature the worker does not have: " + str(out.get("needs_feature") or "") +
                ". IDRIS says so instead of building a different part.")
    items = result.get("items") or []
    # P3 of 12 Dec 2026: a report instruction is answered by the three lists below, so it is not a red item.
    judged = [r for r in items if r.get("state") not in ("cited", "named", "reported")]
    passed = [r for r in judged if r.get("state") == "pass"]
    failed = [r for r in judged if r.get("state") != "pass"]
    head = (f"Built and judged: {len(passed)} of {len(judged)} contract items pass"
            + (f" after {out.get('rounds')} round(s)." if out.get("rounds") else "."))
    if not failed:
        # E.4/G4 of 11 Dec 2026: "all checks pass" is not said while DFM and strength did not run. S2 of
        # 11 Dec 2026: the words come from the job's own status, so a DFM that ran is never printed as unchecked.
        return (head + " All contract items pass. " + _dfm_fea(out, False) + "." + _report(out, brief))
    lines = [head, "Not passing:"]
    for r in failed[:12]:
        lines.append(f"- {r.get('id')} ({r.get('kind')}): {r.get('state')} - {r.get('reason') or ''}".strip())
    return "\n".join(lines) + _report(out, brief)


def _indonesian(brief: str) -> bool:
    try:
        import brief as brief_mod
        return brief_mod.language(brief) == "id"
    except Exception:
        return False


def _answer_id(out: dict, brief: str = "") -> str:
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
        why = _conflict_text(out)
        return ("Brief ini menyebut dua angka yang tidak bisa benar bersamaan: " + why +
                ". IDRIS menyimpan kedua angka dan tidak mendesain di atas konflik; sebutkan mana yang benar, "
                "lalu desain dijalankan lagi.")
    if state == "needs_feature":
        return ("Part ini butuh fitur yang belum ada di worker: " + str(out.get("needs_feature") or "") +
                ". IDRIS mengatakannya, bukan membangun part lain.")
    items = result.get("items") or []
    # P3 of 12 Dec 2026: a report instruction is answered by the three lists below, so it is not a red item.
    judged = [r for r in items if r.get("state") not in ("cited", "named", "reported")]
    passed = [r for r in judged if r.get("state") == "pass"]
    rest = [r for r in judged if r.get("state") != "pass"]
    head = (f"Sudah dibangun dan dinilai: {len(passed)} dari {len(items)} butir kontrak lolos"
            + (f" setelah {out.get('rounds')} putaran." if out.get("rounds") else "."))
    if not rest:
        # G4 of 11 Dec 2026: no "semua lolos" while DFM and strength did not run. S2: from the job's own status.
        return (head + " Semua item kontrak lolos. " + _dfm_fea(out, True) + "." + _assumed_line(items)
                + _report(out, brief))
    lines = [head, "Yang belum lolos:"]
    for r in rest[:12]:
        lines.append(f"- {r.get('id')} ({r.get('kind')}): {r.get('state')} - {r.get('reason') or ''}".strip())
    line = _assumed_line(items).strip()
    if line:
        lines.append(line)
    return "\n".join(lines)


def _assumed_line(items: list) -> str:
    """Every number Idris assumed, in one line, so the engineer sees it and can state another (Arya, 13 Dec 2026).

    The recipe's `assumed` rows and the inputs a physics check assumed (bearing life, K_Hbeta, gear material,
    fluid) are both listed: a verdict that rests on an assumption must never read as if the engineer gave it.
    """
    names = [str(r.get("quote") or r.get("id")) for r in items if r.get("label") == "assumed"]
    for r in items:
        for a in r.get("assumed_inputs") or []:
            if isinstance(a, dict) and a.get("input"):
                names.append(f"{a['input']} = {a.get('value')} ({str(r.get('id') or '').replace('calc:', '')})")
    if not names:
        return ""
    return (" Angka yang saya asumsikan: " + ", ".join(names[:10])
            + ". Sebutkan angkanya kalau mau saya pakai angka lain.")


def run_job(brief: str, *, provider=None, ask_read=None, ask_recipe=None, build=None, material=None,
            process=None, rounds: int = design_pipeline.MAX_ROUNDS, feed: list | None = None,
            on_event=None, previews: int = 1, decision: dict | None = None,
            measured: dict | None = None) -> dict:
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
            ask_recipe=ask_recipe, build=build, material=material, process=process, feed=feed,
            decision=decision), brief)
    else:
        out = design_pipeline.run(str(brief or ""), provider=provider, ask_read=ask_read, ask_recipe=ask_recipe,
                                  build=build, material=material, process=process, rounds=rounds, feed=feed,
                                  decision=decision, measured=measured)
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
    # S3-2: sanity `not_checked` rows stay in result.items (with their reason); the old contract checks list keeps
    # its exact Sesi 1-2 rows, while sanity pass/warning/conflict rows are listed there.
    checks = [r for r in ((out.get("result") or {}).get("items") or [])
              if not (r.get("kind") == "sanity" and r.get("state") == "not_checked")]
    built_parts = []
    if out.get("assembly"):
        checks = []
        for name, row in (out.get("parts") or {}).items():
            for item in ((row or {}).get("result") or {}).get("items") or []:
                if item.get("kind") == "sanity" and item.get("state") == "not_checked":
                    continue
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
        elif state in ("ai_timeout", "ai_budget_reached", "conflict", "needs_feature", "read_failed",
                       "needs_input"):
            job_state = state
        else:
            job_state = "not_finished"
        job_status = ("ai_timeout" if job_state == "ai_timeout" else
                      "needs_input" if job_state in ("conflict", "needs_input") else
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
    questions = _questions(contract_out or {})
    questions += [q for q in out.get("questions") or [] if isinstance(q, dict)]
    # S2 of 11 Dec 2026: the answer's DFM and strength sentence is written from the statuses this job really has,
    # never from a fixed sentence. The one status is the first source; the variant's own reason comes next.
    out = {**out, "dfm_status": out.get("dfm_status") or root.get("dfm_status"),
           "fea_status": out.get("fea_status") or root.get("fea_status"),
           "status_why": out.get("status_why") or (variants[0].get("status_why") if variants else {})}
    job = {
        "ok": bool(variants), "state": job_state, "design_state": state,
        "rule": "one door: contract -> recipe -> worker -> judge",
        "contract": contract_out, "result": out.get("result"), "measured": out.get("measured"),
        "questions": questions[:3], "decision": decision if isinstance(decision, dict) else None,
        # D.3 of 11 Dec 2026: Revert is the same brief with no decision, so it goes back to `conflict`.
        "revert": {"brief": str(brief or ""), "how": "run this brief again with no decision"},
        "changed": [{"id": i.get("id"), "from": i.get("changed_from_given"), "label": i.get("label")}
                    for i in (contract_out or {}).get("items") or []
                    if isinstance(i, dict) and i.get("changed_from_given")],
        "job_reason_code": (None if done else (
            "conflict" if job_state == "conflict" else "needs_input" if job_state == "needs_input"
            else "not_finished" if job_state in ("not_finished", "needs_feature")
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
