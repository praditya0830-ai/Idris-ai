"""ACE solver contract — every solver (gear, shaft, FEA, CFD, thermal, ...) obeys this.

Rules (enforced by registry.run):
1. Input  is a JSON object, validated against the solver's schema BEFORE any math.
2. Output is the Result envelope below — the UI and the LLM only ever read this shape.
3. Physics is deterministic and traceable (closed-form or numerical method), never an LLM.
4. Every solver ships benchmarks with a published source; /verify runs them live.
5. A solver states its fidelity level honestly (see FIDELITY).
"""
from dataclasses import dataclass, field
from typing import Callable, Optional

CONTRACT_VERSION = "1.0"
NOT_JUDGED_REASON = ("no limit/yield was given; the numbers are returned, the result is not judged")

# How "deep" the physics is. Each tier is slower and more general than the one above.
FIDELITY = {
    "L0": "closed-form handbook / standard (Shigley, AGMA, ISO) — milliseconds",
    "L1": "1D numerical (beam integration, lumped networks, Rayleigh) — < 1 s",
    "L2": "2D/3D field solver: FEM structural / thermal — seconds",
    "L3": "CFD / coupled multiphysics (FVM, FSI) — minutes",
    "L4": "physical test correlation (prototype data) — the final truth",
}


@dataclass
class Check:
    """One pass/fail engineering criterion — the UI renders these as the verdict panel.

    `status` is empty for a criterion that can be decided. It is "not_checked" for a number that is shown beside
    its limit but is not a decision, which is what a screening result is (P0-A of 12 Dec 2026): the value stays
    visible, `pass` stays False, and the verdict is neither PASS nor FAIL.
    """
    name: str
    value: float
    limit: float
    unit: str
    kind: str = "max"          # "max": value <= limit passes; "min": value >= limit passes
    note: str = ""
    status: str = ""           # "" = decided (pass/fail); "not_checked" = shown, not a decision

    @property
    def decided(self) -> bool:
        return self.status != "not_checked"

    @property
    def passed(self) -> bool:
        if not self.decided:
            return False
        return self.value <= self.limit if self.kind == "max" else self.value >= self.limit

    def to_dict(self):
        return {"name": self.name, "value": self.value, "limit": self.limit, "unit": self.unit,
                "kind": self.kind, "pass": self.passed, "note": self.note,
                "status": self.status or ("pass" if self.passed else "fail")}


@dataclass
class Benchmark:
    """A known answer from a published source. Tolerance is relative (0.02 = 2 %)."""
    id: str
    source: str                          # citation, e.g. "Shigley 10e, Ex. 7-1"
    inputs: dict
    expected: dict                       # {"path.to.output": value}
    rel_tol: float = 0.02
    extract: Optional[Callable] = None   # optional custom extractor(result) -> dict of actuals


@dataclass
class SolverSpec:
    name: str                            # url-safe id, e.g. "shaft_bearing"
    version: str                         # e.g. "0.1.0"
    domain: str                          # "machine_elements" | "structural_fea" | "cfd" | ...
    fidelity: str                        # key of FIDELITY
    summary: str
    method: str                          # human-readable method + references
    schema: dict                         # input schema (see schema.py)
    run: Callable                        # run(validated_inputs: dict) -> dict (outputs, checks, ...)
    benchmarks: list = field(default_factory=list)
    limitations: list = field(default_factory=list)
    example: Optional[dict] = None       # example payload for UI / LLM tool docs
    progress: bool = False               # run(inputs, on_progress) receives a progress callback
    warn_verdict: bool = False           # P12: a guideline that warns gives OK_WITH_WARNINGS, never a plain OK

    def describe(self):
        return {"name": self.name, "version": self.version, "domain": self.domain,
                "fidelity": self.fidelity, "fidelity_meaning": FIDELITY[self.fidelity],
                "summary": self.summary, "method": self.method, "schema": self.schema,
                "benchmarks": [{"id": b.id, "source": b.source} for b in self.benchmarks],
                "limitations": self.limitations, "example": self.example}


def _has_limit(row: dict) -> bool:
    """A check row counts for a verdict only with a numeric value and a numeric limit."""
    v, lim = row.get("value"), row.get("limit")
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and isinstance(lim, (int, float)) and not isinstance(lim, bool))


def envelope(spec: SolverSpec, *, ok, inputs=None, outputs=None, checks=None,
             warnings=None, errors=None, iterations=None, elapsed_ms=None, method=None):
    """The ONE response shape every solver returns."""
    checks = checks or []
    cd = [c.to_dict() if isinstance(c, Check) else c for c in checks]
    # A screening number is neither a pass nor a fail. The verdict keeps its three words: PASS only when every
    # check decided and passed, FAIL when one decided and failed, OK when the solver ran and no check could decide.
    # A3 of 15 Dec 2026: a row without a numeric value/limit may never be a pass, but a row that itself says
    # fail (`pass: False` or status fail) stays a fail so a decided failure is never hidden as not_checked.
    def _row_status(c):
        s = c.get("status") or ("pass" if c.get("pass") else "fail")
        if s == "not_checked":
            # E1 of 15 Dec 2026: an explicitly not-checked row (e.g. gear bending without σFlim, value None)
            # stays not_checked; its `pass: False` means "not a pass", not a decided failure.
            return "not_checked"
        if _has_limit(c):
            return s
        return "fail" if (s == "fail" or c.get("pass") is False) else "not_checked"
    status = [_row_status(c) for c in cd]
    # P12 of 14 Dec 2026: a solver that sets `warn_verdict` reports its guideline rows that did not pass as
    # OK_WITH_WARNINGS, and a failed row without a numeric value/limit (the drill series) as FAIL. A plain OK is
    # kept only for a run where nothing warned and nothing failed.
    verdict_warnings = list((outputs or {}).get("verdict_warnings") or []) if spec.warn_verdict else []
    verdict_failed = list((outputs or {}).get("verdict_failed") or []) if spec.warn_verdict else []
    # S2-2 of 15 Dec 2026: plain OK means at least one check had a value, a limit and a pass. A solver that only
    # returns factors (no checks, or no decided pass row) ran, but did not judge: RAN_NOT_JUDGED, never OK.
    judged_pass = any(s == "pass" and _has_limit(c) for c, s in zip(cd, status))
    # F1 of 16 Dec 2026: a judged pass beside a not_checked row is not a plain OK — the unjudged rows are
    # named, so e.g. a gear pair without sigma_Flim (S_H pass, S_F not_checked) warns instead of passing clean.
    not_checked_names = [str(c.get("name") or "?") for c, s in zip(cd, status) if s == "not_checked"]
    verdict = ("PASS" if ok and cd and all(c.get("pass") for c in cd) and all(s == "pass" for s in status)
               and "fail" not in status and not verdict_warnings and not verdict_failed else
               "FAIL" if ok and (verdict_failed or (cd and "fail" in status)) else
               "OK_WITH_WARNINGS" if ok and (verdict_warnings or (judged_pass and not_checked_names)) else
               "OK" if ok and judged_pass else
               "RAN_NOT_JUDGED" if ok else "ERROR")
    body = {
        "contract": CONTRACT_VERSION,
        "ok": bool(ok),
        "solver": spec.name, "version": spec.version, "domain": spec.domain,
        "fidelity": spec.fidelity, "method": method or spec.method,
        "verdict": verdict,
        "inputs": inputs or {}, "outputs": outputs or {}, "checks": cd,
        "warnings": warnings or [], "errors": errors or [],
        "iterations": iterations or [], "limitations": spec.limitations,
        "elapsed_ms": elapsed_ms,
    }
    if verdict == "RAN_NOT_JUDGED":
        body["reason"] = NOT_JUDGED_REASON
    elif verdict == "OK_WITH_WARNINGS" and judged_pass and not_checked_names:
        body["reason"] = (f"{len(not_checked_names)} cek belum dinilai: "
                          + ", ".join(not_checked_names))
    return body
