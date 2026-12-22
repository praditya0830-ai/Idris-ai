"""IDRIS Glance (#21): the preview follows CalculiX on the cantilever, is fast, and never judges."""
import time

import pytest

import solvers  # noqa: F401  registers every solver
from ace_core import registry
from solvers import glance


def _solve(p):
    return registry.get("glance").run(p, lambda *a, **k: None)


def test_preview_within_the_measured_limit_of_calculix():
    out = _solve(glance.EX)["outputs"]
    err = abs(out["max_displacement_mm"] - glance.CALCULIX_CANTILEVER_TIP_MM) / glance.CALCULIX_CANTILEVER_TIP_MM
    assert err * 100 < glance.PREVIEW_LIMIT_PCT
    assert out["element_size_mm"] == pytest.approx(2.5)


def test_preview_answers_fast():
    t = time.perf_counter()
    _solve(glance.EX)
    assert time.perf_counter() - t < 2.0          # measured 0.03 s here; CI machines vary


def test_preview_is_screening_and_never_a_pass():
    out = _solve(glance.EX)
    assert out["checks"] == [] and out["outputs"]["level"] == "screening"
    text = repr(out).lower()
    assert "'pass'" not in text and "lolos" not in text


def test_benchmark_passes_in_the_registry():
    rep = registry.verify("glance")
    assert rep["all_pass"] and rep["report"][0]["benchmark"] == "cantilever-preview-vs-calculix"
