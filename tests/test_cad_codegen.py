import json

import cad_codegen as cg
import llm

GOOD = {"title": "L bracket", "kind": "functional", "process": "fdm", "material": "pla",
        "params": [{"k": "L", "value": 40, "min": 10, "max": 200, "source": "user"},
                   {"k": "t", "value": 3, "min": 1.2, "max": 10, "source": "user", "wall": True},
                   {"k": "W", "value": 20, "min": 10, "max": 100, "source": "user"}],
        "code": "const { L, t, W } = P;\nconst body = makeBox([0,0,0],[L,W,t]).fuse(makeBox([0,0,0],[t,W,L]));\nreturn { body };",
        "expect": [{"label": "Leg X", "axis": "x", "value": 40}, {"label": "Width", "axis": "y", "value": 20}],
        "missing": [], "variants": [{"name": "Sturdy", "params": {"t": 5, "W": 999}}]}
MSG = "bracket L 40 mm tebal 3 mm"


def _fake(monkeypatch, answers):
    calls = []
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("IDRIS_CAD_ORDER", "gemini")

    def fake(prov, system, user, max_tokens=500, timeout=None, **kw):
        calls.append(user)
        a = answers[min(len(calls) - 1, len(answers) - 1)]
        return (a if isinstance(a, str) else json.dumps(a)), "gemini-test"
    monkeypatch.setattr(llm, "call_provider", fake)
    return calls


def test_validate_marks_invented_numbers_and_drops_expect():
    cad, errs, warns = cg.validate(GOOD, MSG)
    assert not errs
    src = {p["k"]: p["source"] for p in cad["params"]}
    assert src == {"L": "user", "t": "user", "W": "default"}         # 20 is not in the sentence
    assert [e["axis"] for e in cad["expect"]] == ["x"]               # width 20 was never asked
    assert cad["variants"][0]["params"] == {"t": 5.0}                 # W = 999 is out of range -> dropped
    assert any("20" in w for w in warns)


def test_forbidden_words_and_missing_return_are_errors():
    for code, word in (("const x = fetch('a'); return { body };", "fetch"),
                       ("const b = P['L']; return { body };", "string"),
                       ("const body = makeBox([0,0,0],[1,1,1]);", "return"),
                       ("const s = drawPointsInterpolation([[0,0],[1,1]]); return { body };", "drawPointsInterpolation")):
        assert any(word in e for e in cg.check_code(code)), code


def test_missing_sizes_send_no_code():
    raw = {"title": "Phone stand", "params": [], "code": "return { body };",
           "missing": [{"k": "T", "question": "Berapa tebal HP?"}]}
    cad, errs, _ = cg.validate(raw, "holder hp")
    assert not errs and cad["code"] is None and cad["missing"][0]["k"] == "T"
    assert "tebal HP" in cg.answer_text({**cad, "read_by": "x"})


def test_generate_retries_once_after_bad_code(monkeypatch):
    bad = {**GOOD, "code": "return { body: fetch('x') };"}
    calls = _fake(monkeypatch, [bad, GOOD])
    r = cg.generate(MSG)
    assert r["ok"] and len(calls) == 2 and "rejected by the server check" in calls[1]
    assert r["cad"]["read_by"].startswith("gemini")


def test_repair_loop_sends_error_and_stops_after_two(monkeypatch):
    calls = _fake(monkeypatch, [GOOD])
    ctx = {"cad_error": {"title": "L bracket", "code": "old code", "error": "BRep_API: command not done",
                         "params": {"L": 40}, "attempt": 1}}
    r = cg.generate(MSG, ctx)
    assert r["ok"] and "BRep_API" in calls[0] and "old code" in calls[0]
    r = cg.generate(MSG, {"cad_error": {**ctx["cad_error"], "attempt": 3}})
    assert not r["ok"] and len(calls) == 1                           # no AI call after 2 repairs


def test_pending_cad_answer_counts_as_user_numbers(monkeypatch):
    stand = {"title": "Phone stand", "params": [{"k": "T", "value": 9, "min": 5, "max": 20, "source": "user"}],
             "code": "const { T } = P; const body = makeBox([0,0,0],[T,T,T]); return { body };", "missing": []}
    calls = _fake(monkeypatch, [stand])
    r = cg.generate("9 mm", {"pending_cad": {"title": "Phone stand", "request": "holder hp",
                                             "missing": [{"k": "T", "question": "tebal?"}]}})
    assert r["ok"] and r["cad"]["params"][0]["source"] == "user" and "holder hp" in calls[0]


def test_routing_words():
    assert cg.looks_like_object_request("tolong desain roket model 600 mm")
    assert cg.looks_like_object_request("holder hp")
    assert not cg.looks_like_object_request("gearbox 5 kW rasio 8")
    assert not cg.looks_like_object_request("buat lebih ringan", has_gearbox=True)


def test_acceptance_list_is_well_formed():
    data = json.load(open("tests/cad_acceptance.json", encoding="utf-8"))
    assert len(data["cases"]) == 30
    for c in data["cases"]:
        assert c["q"] and isinstance(c["expect_mm"], dict) and isinstance(c["must_ask"], list)
        assert cg.looks_like_object_request(c["q"]), c["q"]


PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def _cad():
    cad, errs, _ = cg.validate(GOOD, MSG)
    assert not errs
    return {**cad, "read_by": "x"}


def _vision(monkeypatch, answer):
    seen = {}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("IDRIS_VISION_ORDER", "claude")

    def fake(prov, system, text, images, max_tokens=4000, timeout=90.0):
        seen.update(images=images, text=text)
        return json.dumps(answer), "claude-test"
    monkeypatch.setattr(llm, "call_vision", fake)
    return seen


def test_review_ok_verdict(monkeypatch):
    seen = _vision(monkeypatch, {"verdict": "ok", "critique": "Clean bracket."})
    r = cg.review(MSG, _cad(), [{"view": "iso", "png": "data:image/png;base64," + PNG}], {"bbox": [40, 20, 40]})
    assert r["ok"] and r["verdict"] == "ok" and seen["images"][0]["mime"] == "image/png"
    assert "bbox" in seen["text"]


def test_review_revision_must_keep_user_sizes(monkeypatch):
    changed = {**GOOD, "verdict": "revise", "critique": "longer",
               "expect": [{"label": "Leg X", "axis": "x", "value": 50}]}
    _vision(monkeypatch, changed)
    r = cg.review(MSG, _cad(), [{"view": "iso", "png": PNG}])
    assert not r["ok"] and "changed sizes" in r["attempts"][0]["error"]
    better = {**GOOD, "verdict": "revise", "critique": "Rounded the corner."}
    _vision(monkeypatch, better)
    r = cg.review(MSG, _cad(), [{"view": "iso", "png": PNG}])
    assert r["ok"] and r["verdict"] == "revise" and r["cad"]["code"]


def test_review_limits():
    assert cg.review(MSG, _cad(), [{"png": PNG}], round_=3)["verdict"] == "stop"
    imgs, errs = cg.clean_images([{"png": "not base64 !!"}, {"png": "A" * (cg.MAX_IMAGE_B64 + 4)}])
    assert not imgs and len(errs) == 2


def test_recipes_pass_server_check_and_are_in_prompt():
    import cad_recipes
    for r in cad_recipes.RECIPES:
        assert cg.check_code(r["code"]) == [], r["id"]
    sys_ = cg._system("en")
    assert "tangent ogive" in sys_ and "ENGLISH" in sys_


def test_german_sentence_gives_english_answer(monkeypatch):
    stand = {"title": "Phone stand", "kind": "functional", "process": "fdm", "material": "pla",
             "params": [{"k": "T", "label": "Phone thickness", "value": 9, "min": 5, "max": 20, "source": "user"},
                        {"k": "Hp", "label": "Phone height", "value": 160, "min": 100, "max": 250, "source": "user"}],
             "code": "const { T, Hp } = P; const body = makeBox([0,0,0],[T,Hp,T]); return { body };", "missing": []}
    calls = _fake(monkeypatch, [stand])
    msg = "Handyhalter, 9 mm dick, 160 mm hoch"
    assert cg.looks_like_object_request(msg)
    r = cg.generate(msg, reply_language="en")
    assert r["ok"] and [p["source"] for p in r["cad"]["params"]] == ["user", "user"]
    assert r["answer"].startswith("Phone stand: CAD code written by") and "From you: Phone thickness 9 mm" in r["answer"]
    assert "ENGLISH" not in calls[0]           # language rule lives in the system prompt, not in the user block


def test_missing_question_heading_english():
    cad, _, _ = cg.validate({"title": "Phone stand", "params": [], "code": "",
                             "missing": [{"k": "T", "question": "How thick is the phone?"}]}, "uchwyt na telefon")
    assert cg.answer_text({**cad, "read_by": "x"}, lang="en", message="uchwyt na telefon").startswith(
        "Before designing the Phone stand")


def test_gearbox_reader_gets_english_rule(monkeypatch):
    seen = {}
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("IDRIS_LLM_ORDER", "gemini")

    def fake(prov, system, user, max_tokens=500, timeout=None, **kw):
        seen["user"] = user
        return json.dumps({"intent": "set_params", "params": {"gear_ratio": 8}, "answer": "Ratio 8.", "language": "id"}), "g"
    monkeypatch.setattr(llm, "call_provider", fake)
    r = llm.interpret(None, "gearbox rasio 8", reply_language="en")
    assert "REPLY LANGUAGE: English" in seen["user"] and r["language"] == "en"


def test_holes_are_validated_against_catalog():
    raw = {**GOOD, "holes": [{"x": 26, "y": 10, "z_top": 3, "d": 4.5, "kind": "clearance", "M": "M4", "thru": True},
                             {"x": 10, "y": 10, "z_top": 3, "d": 5.0, "kind": "clearance", "M": "M4"},
                             {"x": 5, "y": 5, "z_top": 3, "d": 3.3, "kind": "tapped", "M": "M4", "thru": False, "depth": 8},
                             {"y": 1}]}
    cad, errs, warns = cg.validate(raw, MSG)
    assert not errs and len(cad["holes"]) == 3
    assert [h["catalog_ok"] for h in cad["holes"]] == [True, False, True]
    assert any("not the ISO 273 clearance for M4" in w for w in warns) and any("hole 4 dropped" in w for w in warns)


def test_free_form_design_requests_route_to_cad():
    for q in ("Buatkan aku design kunci", "Buatkan aku design frame sepeda", "design a bottle opener", "bikin desain asbak"):
        assert cg.looks_like_object_request(q), q
    for q in ("buat lebih ringan", "make it stronger", "buat gearbox 5 kW", "design 3 kW 3000 rpm"):
        assert not cg.looks_like_object_request(q), q
    nums = cg.message_numbers("29 inch, 20 inch, 135 mm")
    assert {736.6, 508.0, 135.0} <= nums


def test_parts_not_in_library_go_to_cad_and_open_gearbox_is_safe():
    for q in ("circlip 10 mm", "dowel pin 6x20", "spur gear module 2 20 teeth", "shaft 20 mm panjang 100"):
        assert cg.looks_like_object_request(q), q
    assert not cg.looks_like_object_request("make the cover thicker", has_gearbox=True)
    assert not cg.looks_like_object_request("ganti seal", has_gearbox=True)
    assert cg.looks_like_object_request("design a phone holder", has_gearbox=True)


def test_gemini_thinking_level_sent_and_dropped_on_400(monkeypatch):
    seen = []

    def fake_post(url, headers, body, timeout=25.0):
        seen.append(body["generationConfig"].get("thinkingConfig"))
        if body["generationConfig"].get("thinkingConfig"):
            raise llm.LLMError("provider returned HTTP 400: unknown field thinkingLevel", http=400)
        return {"candidates": [{"content": {"parts": [{"text": "hidden", "thought": True}, {"text": '{"ok": true}'}]}}]}
    monkeypatch.setattr(llm, "_post", fake_post)
    llm._GEMINI_NO_THINKING_CFG.clear()
    d = llm._gemini_post("https://x/models/m:generateContent", "k", {"generationConfig": {}}, 10)
    assert llm._gemini_text(d) == '{"ok": true}'
    assert seen == [{"thinkingLevel": "low"}, None]
    llm._gemini_post("https://x/models/m:generateContent", "k", {"generationConfig": {}}, 10)
    assert seen[-1] is None and len(seen) == 3                    # remembered: not sent again
    llm._GEMINI_NO_THINKING_CFG.clear()


def test_slow_first_ai_falls_through_to_next_and_reports_all(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.setenv("IDRIS_CAD_ORDER", "gemini,nvidia")
    timeouts = []

    def fake(prov, system, user, max_tokens=500, timeout=None, **kw):
        timeouts.append(timeout)
        if prov.startswith("gemini"):
            raise llm.LLMError("could not reach the AI provider (TimeoutError)")
        return json.dumps(GOOD), "nemotron"
    monkeypatch.setattr(llm, "call_provider", fake)
    r = cg.generate(MSG)
    assert r["ok"] and r["cad"]["read_by"].startswith("nvidia") and max(timeouts) <= 45
    assert r["attempts"][0]["provider"] == "gemini"
    monkeypatch.setattr(llm, "call_provider", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("HTTP 429 quota")))
    r = cg.generate(MSG)
    assert not r["ok"] and "gemini: HTTP 429" in r["answer"] and "nvidia: HTTP 429" in r["answer"]


def test_busy_gemini_falls_to_next_model_then_second_chance(monkeypatch):
    """v0.30.2: HTTP 503 on one model -> the next model is asked; overloaded models get one more turn at the end."""
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.setenv("IDRIS_CAD_ORDER", "gemini")
    monkeypatch.setenv("IDRIS_MODEL_GEMINI", "g-a,g-b")
    monkeypatch.setenv("IDRIS_LLM_RETRY_SLEEP", "0")
    seen = []

    def fake(prov, system, user, max_tokens=500, timeout=None, **kw):
        seen.append(prov)
        if prov == "gemini:g-a":
            raise llm.LLMError("provider returned HTTP 503: high demand", http=503)
        return json.dumps(GOOD), "g-b"
    monkeypatch.setattr(llm, "call_provider", fake)
    r = cg.generate(MSG)
    assert r["ok"] and r["cad"]["read_by"] == "gemini (g-b)" and seen == ["gemini:g-a", "gemini:g-b"]

    seen.clear()
    state = {"n": 0}

    def flaky(prov, system, user, max_tokens=500, timeout=None, **kw):
        seen.append(prov)
        state["n"] += 1
        if state["n"] <= 2:
            raise llm.LLMError("provider returned HTTP 503: high demand", http=503)
        return json.dumps(GOOD), prov.split(":")[1]
    monkeypatch.setattr(llm, "call_provider", flaky)
    r = cg.generate(MSG)
    assert r["ok"] and seen == ["gemini:g-a", "gemini:g-b", "gemini:g-a"]


def test_all_busy_message_blames_the_service_not_the_sentence(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.setenv("IDRIS_CAD_ORDER", "gemini,nvidia")
    monkeypatch.setenv("IDRIS_LLM_RETRY_SLEEP", "0")
    # P5 of 14 Dec 2026: three Gemini models are named here, because two of the old defaults (3.8 and 3.7-flash) are
    # no longer used at all - they timed out on every call. "3 models tried" below is the same assertion as before.
    monkeypatch.setenv("IDRIS_MODEL_GEMINI", "g-a,g-b,g-c")

    def down(prov, system, user, max_tokens=500, timeout=None, **kw):
        if prov.startswith("gemini"):
            raise llm.LLMError("provider returned HTTP 503: high demand", http=503)
        raise llm.LLMError("could not reach the AI provider (TimeoutError)")
    monkeypatch.setattr(llm, "call_provider", down)
    r = cg.generate(MSG)
    assert not r["ok"] and "not caused by your sentence" in r["answer"]
    assert "gemini: provider returned HTTP 503" in r["answer"] and "3 models tried" in r["answer"]


def test_nvidia_honours_the_callers_time_limit_and_cad_model_order(monkeypatch):
    got = {}
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.delenv("IDRIS_MODEL_NVIDIA", raising=False)
    monkeypatch.delenv("IDRIS_MODEL_NVIDIA_CAD", raising=False)

    def post(url, headers, body, timeout=25.0):
        got["timeout"], got["model"] = timeout, body["model"]
        return {"choices": [{"message": {"content": "{}"}}]}
    monkeypatch.setattr(llm, "_post", post)
    llm.call_provider("nvidia:" + llm.cad_models_for("nvidia")[0], "s", "u", 500, timeout=30)
    assert got["timeout"] == 30 and got["model"] == "openai/gpt-oss-20b"
    monkeypatch.setenv("IDRIS_MODEL_NVIDIA", "a/b")
    assert llm.cad_models_for("nvidia") == ["a/b"]
    monkeypatch.setenv("IDRIS_MODEL_NVIDIA_CAD", "c/d,e/f")
    assert llm.cad_models_for("nvidia") == ["c/d", "e/f"]


def test_door_key_is_not_a_machine_key():
    from physics import parts_library as lib
    assert lib.match_sentence("design a door key 60 mm long") is None
    assert lib.match_sentence("a keychain tag 40 mm") is None
    assert lib.match_sentence("parallel key shaft 20 length 32")[0] == "parallel_key"
    assert lib.match_sentence("pasak poros 20 panjang 32")[0] == "parallel_key"


def test_repair_keeps_which_sizes_came_from_the_engineer(monkeypatch):
    """v0.31.3: after an automatic fix the design tree showed the engineer's 60/30/5 as 'default'."""
    fixed = json.loads(json.dumps(GOOD))
    fixed["params"] = [{"k": "PH", "label": "Plate height", "unit": "mm", "value": 60, "min": 40, "max": 120},
                       {"k": "t", "label": "Thickness", "unit": "mm", "value": 5, "min": 3, "max": 10},
                       {"k": "Lh", "label": "Arm reach", "unit": "mm", "value": 35, "min": 20, "max": 60}]
    fixed["code"] = "const { PH, t, Lh } = P;\nconst body = makeBaseBox(Lh, t, PH);\nreturn { body };"
    fixed["expect"] = []
    _fake(monkeypatch, [fixed])
    ctx = {"cad_error": {"attempt": 1, "error": "Cannot read properties of undefined (reading 'firstPoint')",
                         "code": "x", "params": [{"k": "H", "value": 60, "source": "user"},
                                                 {"k": "t", "value": 5, "source": "user"},
                                                 {"k": "Lh", "value": 35, "source": "default"}]}}
    r = cg.generate("", ctx)
    assert r["ok"], r
    src = {p["k"]: p["source"] for p in r["cad"]["params"]}
    assert src["PH"] == "user" and src["t"] == "user" and src["Lh"] != "user"
    assert "From you" in r["answer"]


def test_wrong_shaped_answers_never_crash_the_request(monkeypatch):
    """14 Nov, live: complex requests ended in HTTP 500 'chat failed' and 502. An AI answer with a list sent as an
    object, or code sent as a list of lines, raised inside validate() and nothing caught it."""
    import copy
    base = json.loads(json.dumps(GOOD))
    shapes = [("variants", {"Sturdy": {"params": {}}}), ("variants", 7), ("params", {"L": {"label": "Length", "value": 40}}),
              ("missing", {}), ("holes", True), ("expect", {"a": 1}), ("code", ["const { L } = P;", "return { body };"]),
              ("code", 3.5), ("title", ["x"]), ("material", {"a": 1}), ("kind", []), ("note", {"x": 1}),
              ("requirements", {"loads": {"force_N": [0, 0, -5]}, "supports": 4})]
    for k, v in shapes:
        raw = copy.deepcopy(base)
        raw[k] = v
        cad, errs, warns = cg.validate(raw, MSG)                      # must return, whatever the verdict
        assert cad is not None or errs
    raw = copy.deepcopy(base)
    raw["variants"] = {"Sturdy": {"params": {}}, "Slim": {"params": {}}}
    cad, errs, warns = cg.validate(raw, MSG)
    assert not errs and any("wrong shape" in w for w in warns)


def test_an_unreadable_answer_is_a_rejected_answer_not_a_crash(monkeypatch):
    _fake(monkeypatch, [GOOD, GOOD])
    real = cg.validate
    state = {"n": 0}

    def boom(raw, message=""):
        state["n"] += 1
        if state["n"] == 1:
            raise TypeError("'float' object is not subscriptable")
        return real(raw, message)
    monkeypatch.setattr(cg, "validate", boom)
    r = cg.generate(MSG)
    assert r["ok"] and "could not read the answer (TypeError" in r["attempts"][0]["error"]


def test_faults_are_reported_not_hidden():
    import os
    src = open(os.path.join(os.path.dirname(__file__), "..", "main.py"), encoding="utf-8").read()
    assert src.count('"detail": _fault(e)') >= 2                      # /chat and /cad/try say what failed and where
    assert '"error": "cad/try failed"' in src


def test_unlisted_material_is_named_not_silently_replaced():
    """14 Nov, live: a cast iron brake disc got steel density (7.85) without a word: mass about 9 % too high."""
    raw = json.loads(json.dumps(GOOD))
    raw["material"] = "steel"
    cad, errs, warns = cg.validate(raw, MSG + ", cast iron")
    # UI v65: cast iron is in the solver table now, so the warning says that instead of pretending it is nowhere
    assert not errs and any("Cast iron is not in the Studio density table" in w and "steel" in w for w in warns)
    assert any("cast_iron" in w and "7200" in w for w in warns)
    cad, errs, warns = cg.validate(json.loads(json.dumps(GOOD)), MSG)
    assert not any("density table" in w or "material list" in w for w in warns)


def test_concepts_are_written_in_parallel_and_keep_the_user_sizes(monkeypatch):
    import threading
    seen, lock = [], threading.Lock()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("IDRIS_CAD_ORDER", "claude")

    def fake(prov, system, user, max_tokens=500, timeout=None, **kw):
        with lock:
            seen.append(user)
        if "THIS concept: Broken" in user:
            return "not json at all", "m"
        return json.dumps(GOOD), "m"
    monkeypatch.setattr(llm, "call_provider", fake)
    r = cg.generate_concepts(MSG, [{"name": "Gusset", "idea": "a"}, {"name": "Channel", "idea": "b"},
                                   {"name": "Broken", "idea": "c"}])
    assert r["ok"] and [c["ok"] for c in r["concepts"]] == [True, True, False]
    assert r["concepts"][0]["cad"]["title"] == "Gusset" and r["concepts"][1]["cad"]["concept"]["name"] == "Channel"
    assert "IDRIS designed 2 concepts" in r["answer"] and "Not built: Broken" in r["answer"]
    assert sum("THIS concept: Gusset" in u for u in seen) == 1
    for c in r["concepts"][:2]:
        assert [p["source"] for p in c["cad"]["params"]] == [p["source"] for p in cg.validate(GOOD, MSG)[0]["params"]]
