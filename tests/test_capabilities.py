"""P6 of 14 Dec 2026 (Tim solver): GET /v1/capabilities says what IDRIS really builds, from one address.

An agent that writes a recipe needs the steps the builder accepts, the tables the numbers come from, and the DFM rules
with their sources. It gets them from /v1/capabilities (and its alias /capabilities), together with the solver
declarations that GET /solvers/tools already returned, under `solvers`.

Nothing here is invented: every list is checked against the module that owns it, and a rule that carries no verified
source must say so.
"""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

import cad_steps
import capabilities
import main
from ace_core import http_routes
from physics import dfm_rules


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}"
    finally:
        srv.shutdown()


def _get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode())


def test_both_addresses_answer_the_same_body(server):
    a = _get(server + "/capabilities")
    b = _get(server + "/v1/capabilities")
    assert a["success"] is True and b["success"] is True
    assert a == b, "the alias and the short address answer differently"


def test_it_carries_the_builder_steps_the_worker_really_builds(server):
    d = _get(server + "/v1/capabilities")
    assert d["version"] == 1
    assert d["builder"]["worker_types"] == list(cad_steps.WORKER_TYPES)
    assert "sketch" in d["builder"]["worker_types"] and "fillet" in d["builder"]["worker_types"]
    assert d["builder"]["studio_types"], "no Studio step list"


def test_it_carries_the_tables_with_their_sources(server):
    d = _get(server + "/v1/capabilities")
    t = d["tables"]
    assert t["hole_sizes"]["bolts"]["M6"]["clearance_iso273_mm"]["medium"] == 6.6, t["hole_sizes"]["bolts"].get("M6")
    assert t["hole_sizes"]["sources"].get("clearance"), "the clearance table has no source"
    assert t["wall_min_mm"] == dfm_rules.WALL_MIN_MM
    assert t["drill_mm"] == list(dfm_rules.DRILL_MM)


def test_every_dfm_rule_has_its_limit_and_a_status(server):
    rules = _get(server + "/v1/capabilities")["dfm"]["rules"]
    assert rules, "no DFM rules"
    ids = {r["id"] for r in rules}
    assert {"wall_min", "inside_corner", "drill_series", "weld_min_fillet", "sheet_bend"} <= ids, ids
    for r in rules:
        assert r.get("status") in (dfm_rules.VERIFIED, dfm_rules.VERIFIED_SERIES, dfm_rules.UNVERIFIED), r
        assert r.get("source") or r.get("basis") or r["id"] == "cavity", r


def test_the_solvers_field_is_the_solvers_tools_answer(server):
    d = _get(server + "/v1/capabilities")
    tools = http_routes.handle_get("/solvers/tools")[1]
    assert d["solvers"]["function_declarations"] == tools["function_declarations"]
    assert d["solvers"]["function_declarations"], "no solver declarations"


def test_the_module_alone_answers_without_a_server():
    d = capabilities.get()
    json.dumps(d)                     # plain JSON, nothing left as a tuple or a set
    assert d["solvers"]["function_declarations"]


def test_iso273_clearance_fine_medium_coarse_are_not_swapped():
    bolts = capabilities.tables()["hole_sizes"]["bolts"]
    assert bolts["M12"]["clearance_iso273_mm"] == {"fine": 13.0, "medium": 13.5, "coarse": 14.5}
    assert bolts["M6"]["clearance_iso273_mm"] == {"fine": 6.4, "medium": 6.6, "coarse": 7.0}
    assert bolts["M8"]["clearance_iso273_mm"] == {"fine": 8.4, "medium": 9.0, "coarse": 10.0}
