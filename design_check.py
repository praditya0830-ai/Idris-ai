"""Bagian 4: the eyes after a build — three views, one vision check, at most one repair round.

Where the pictures come from: the CAD kernel runs in IDRIS Studio's browser, so the three renders (iso, top,
front) are made there and sent with the build. Those are the three views the server's kernel really renders
(`GET /capabilities` on cad_worker/); asking for `side` made every check report "2 of 3 views supplied". This module never pretends to render a solid it does not have: with
fewer than three views it answers `unavailable` with that reason, and nothing is marked as checked.

What it does with them: one Claude vision call at effort `medium` that compares the part with the brief and the
concept and lists concrete defects (a blade that does not reach the shroud, a hole outside the part). When there
is at least one concrete defect, exactly one recipe repair round runs and the variant is rebuilt. A repair that
fails keeps the original variant and records the findings. The check never replaces a number: sizes still come
from the kernel, strength still comes from the solver.
"""
from __future__ import annotations

import llm

# the three views the worker renders (GET /capabilities). "side" is not one of them: asking for it made every
# visual check report "2 of 3 views supplied", so no design could ever be called done.
VIEWS = ("iso", "top", "front")

SYSTEM = ("You are a mechanical design reviewer looking at three views (iso, top, front) of one CAD part. "
          "Compare the part with the brief and the concept it came from. List only concrete, visible defects "
          "(a feature that is missing, a wall that does not meet another, a hole outside the material, a shape "
          "that contradicts the concept). Do not comment on style, and do not invent numbers. "
          'Answer with one JSON object only: {"matches_brief": true|false, "defects": [{"defect": "what is '
          'wrong", "where": "which view or feature"}]}. An empty defects list means it matches.')


def normalize(renders) -> list:
    """The three views as `call_vision` wants them, keeping only real images with a known view name."""
    out = []
    for r in renders or []:
        if not isinstance(r, dict):
            continue
        data, view = r.get("data"), str(r.get("view") or "").lower()
        if data and view in VIEWS:
            out.append({"mime": str(r.get("mime") or "image/png"), "data": str(data), "view": view})
    return out


def verdict(text: str) -> dict:
    """-> {ok, defects} from the model's answer. Unreadable or empty answers are not a pass."""
    d = llm.salvage_json(text) or {}
    if not isinstance(d, dict) or not d:
        return {"ok": False, "defects": [], "state": "unreadable",
                "reason": "the reviewer's answer could not be read, so nothing is claimed"}
    defects = []
    for item in d.get("defects") or []:
        if isinstance(item, str):
            words = item.strip()
        elif isinstance(item, dict):
            words = str(item.get("defect") or item.get("description") or item.get("what") or "").strip()
            where = str(item.get("where") or "").strip()
            words = f"{words} ({where})" if words and where else words
        else:
            words = ""
        if words:
            defects.append(words[:300])
    said_ok = d.get("matches_brief")
    ok = (bool(said_ok) if isinstance(said_ok, bool) else True) and not defects
    return {"ok": ok, "defects": defects[:8], "state": "running"}


def review(cad: dict, brief: str, concept: dict, renders, provider=None) -> dict:
    """One vision call on the three views. -> {state: running|unavailable, ok, defects, source, views}."""
    imgs = normalize(renders)
    if len(imgs) < len(VIEWS):
        missing = [v for v in VIEWS if v not in {i["view"] for i in imgs}]
        return {"state": "unavailable", "ok": None, "defects": [],
                "reason": (f"no visual check: {len(imgs)} of 3 views were supplied (missing: {', '.join(missing)}). "
                           "The kernel that renders them runs in IDRIS Studio's browser."),
                "views": [i["view"] for i in imgs], "source": "iso/top/front renders from the browser"}
    cad = cad if isinstance(cad, dict) else {}
    prompt = (f"Brief: {str(brief or '')[:800]}\n"
              f"Concept: {str((concept or {}).get('name') or '')} — {str((concept or {}).get('idea') or '')[:300]}\n"
              f"Built part: {str(cad.get('title') or '')} ({str(cad.get('shape_class') or '')}), "
              f"{len(cad.get('feature_tree') or [])} feature step(s).\n"
              "The three images are the iso, top and front views, in that order.")
    try:
        try:
            # rule 8 (2 Dec 2026): a design call has no total limit, only the stall watchdog. The 90 s this used
            # to take was the per-call design limit the rules delete, and a slow vision model was cut off by it.
            # rule 11 (3 Dec 2026): the visual check gets room for its thinking pass - at least 16k tokens, effort
            # `medium`, and still no total time limit (0 = the design call of rule 8)
            text, model = llm.call_vision(provider or (llm.provider_order() or [None])[0], SYSTEM, prompt,
                                          imgs, 16000, 0, thinking="medium")
        except TypeError as e:              # a build older than the effort parameter: the call still runs
            if "thinking" not in str(e):
                raise
            text, model = llm.call_vision(provider or (llm.provider_order() or [None])[0], SYSTEM, prompt,
                                          imgs, 800, 0)
    except Exception as e:
        return {"state": "unavailable", "ok": None, "defects": [],
                "reason": f"the visual check could not run ({type(e).__name__}: {str(e)[:180]})",
                "views": [i["view"] for i in imgs], "source": "vision check"}
    got = verdict(text)
    got.update({"views": [i["view"] for i in imgs], "model": model,
                "source": f"vision check on iso/top/front ({model})"})
    return got


def with_defects(concept: dict, defects: list) -> dict:
    """The same concept, with the findings written into its idea so the recipe writer repairs exactly those."""
    idea = str((concept or {}).get("idea") or "").strip()
    fix = "Fix these concrete defects found in the visual check: " + "; ".join(defects[:6])
    return {**(concept or {}), "idea": (idea + ". " + fix) if idea else fix}


def check_and_repair(cad: dict, brief: str, concept: dict, renders, provider=None, vision_fn=None,
                     build_fn=None) -> dict:
    """The whole pass: look at three views, and if something concrete is wrong, repair once and rebuild once.

    -> {visual_check, cad (the variant to keep), repaired: bool, note}. `vision_fn` and `build_fn(concept)` are
    injectable so a test never calls a provider or the ladder.
    """
    got = (vision_fn or review)(cad, brief, concept, renders, provider)
    out = {"visual_check": got, "cad": cad, "repaired": False, "note": None,
           "defects": list(got.get("defects") or [])}
    if got.get("state") != "running":
        return out
    if got.get("ok"):
        out["note"] = "visual check found no concrete defect"
        return out
    defects = list(got.get("defects") or [])
    if not defects:
        out["note"] = "the reviewer did not name a concrete defect, so nothing was changed"
        return out
    if build_fn is None:
        out["note"] = "a defect was found, but there is no builder to repair it with"
        return out
    try:
        rebuilt = build_fn(with_defects(concept, defects))
    except Exception as e:
        out["note"] = f"the repair round failed ({type(e).__name__}: {str(e)[:180]}); the first variant is kept"
        return out
    if isinstance(rebuilt, dict) and rebuilt.get("ok") and rebuilt.get("cad"):
        out.update({"cad": rebuilt["cad"], "repaired": True, "rebuilt": rebuilt,
                    "note": "fixed after visual check: " + "; ".join(defects[:4])})
    else:
        out["note"] = "the repair round did not build; the first variant is kept with the findings"
    return out
