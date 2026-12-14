"""Part 1 of 10 Dec 2026: one builder, and the copy is checked by its own hash.

The Studio draws a design with the same builder the server uses, so `cad_worker/builder.mjs` is copied byte for byte
to `kernel/builder.mjs` in Idris-studio. Both repos record the same sha256 (`cad_worker/builder.sha256` here,
`kernel/builder.sha256` there), and a test in each repo fails when its copy stops matching the recorded hash. That is
what makes "the same builder" a fact a CI job can check, not a promise in a comment.

What this test holds:

  1. the recorded hash is the hash of the shipped `builder.mjs`;
  2. the schema is the one the recipe prompt is written from: `cut`, `pattern`, `extrude` and `edges` are words a
     recipe can say;
  3. the builder refuses a parameter a step does not take (a quiet drop is the failure this must not have);
  4. the same words are named in the document that tells the Studio where its copy comes from.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUILDER = ROOT / "cad_worker" / "builder.mjs"
RECORDED = ROOT / "cad_worker" / "builder.sha256"
DOC = ROOT / "docs" / "one-builder.md"
SCHEMA = ROOT / "cad_worker" / "schema.json"


def digest() -> str:
    return hashlib.sha256(BUILDER.read_bytes()).hexdigest()


def test_the_recorded_hash_is_the_hash_of_the_shipped_builder():
    assert RECORDED.is_file(), "cad_worker/builder.sha256 is missing: the copy has nothing to check against"
    assert RECORDED.read_text(encoding="utf-8").strip() == digest()


def test_the_schema_names_the_words_a_recipe_can_say():
    src = BUILDER.read_text(encoding="utf-8")
    for word in ('"cut"', '"pattern"', '"extrude"', "edges", "checkParams"):
        assert word in src, word
    snap = json.loads(SCHEMA.read_text(encoding="utf-8"))
    for word in ("cut", "pattern", "extrude", "sketch"):
        assert word in snap, f"the recorded schema has no {word}"


def test_a_parameter_a_step_does_not_take_is_an_error_not_a_silent_drop():
    src = BUILDER.read_text(encoding="utf-8")
    fn = src[src.index("function checkParams("):]
    fn = fn[:fn.index("\n}\n") + 3]
    assert "unknownParams" in fn and "throw new Error" in fn


def test_the_document_records_the_same_hash_and_source():
    assert DOC.is_file(), "docs/one-builder.md is missing"
    text = DOC.read_text(encoding="utf-8")
    assert digest() in text, "the document does not record the current hash"
    assert re.search(r"kernel/builder\.mjs", text), "the document does not name the Studio's copy"
