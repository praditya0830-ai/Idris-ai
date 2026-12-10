"""X23 of 10 Dec 2026: every POST the Studio sends must pass the server's own route gate.

Muse read the two repos and found `/design/job/<id>/recheck` had a handler in `design_job` but no entry in
`http_ext.known_post`, so main.py answered 404 before the handler could run: the Studio's contract panel read
`contract.check.items`, which only a recheck ever wrote, so idle every row said "not checked".

What this test holds:

1. every path in `fixtures/ui_post_paths.json` (the paths `index.html` posts to) passes the gate main.py asks:
   the fixed tuple in `do_POST`, the ACE list, or `http_ext.known_post`;
2. the file is the one the Studio tests read as well (same bytes, checked by `test_ui_post_paths_copy.py`);
3. every design-job handler `http_ext` claims is reachable: `handle_post` answers it (a 404 for an unknown job is
   still an answer, `None` means nobody owns the route).
"""
from __future__ import annotations

import json
import os
import re

import http_ext

ROOT = os.path.dirname(__file__)


def _paths() -> list[str]:
    with open(os.path.join(ROOT, "fixtures", "ui_post_paths.json"), encoding="utf-8") as f:
        return json.load(f)["paths"]


def _main_routes() -> tuple[set, set]:
    src = open(os.path.join(ROOT, "..", "main.py"), encoding="utf-8").read()
    post = src[src.index("def do_POST"):]
    start = post.index("POST_ROUTES = (")
    allowed = set(re.findall(r'"(/[a-z0-9\-/]+)"', post[start:post.index(")", start)]))
    ace = set(re.findall(r'"(/[a-z0-9\-/]+)"',
                         post[post.index("is_ace = base in ("):post.index(")", post.index("is_ace = base in ("))]))
    return allowed, ace


def _gate_accepts(base: str) -> bool:
    allowed, ace = _main_routes()
    if base in allowed or base in ace or base.startswith("/solve/"):
        return True
    return http_ext.known_post(base)


def test_every_post_path_the_studio_sends_passes_the_gate():
    bad = []
    for path in _paths():
        base = path.replace("{id}", "job-1")
        if not _gate_accepts(base):
            bad.append(path)
    assert not bad, f"the server gate answers 404 for: {bad}"


def test_the_paths_are_normalised():
    paths = _paths()
    assert len(paths) == len(set(paths)), "a path appears twice"
    assert all(p.startswith("/") and not p.endswith("/") for p in paths), paths
    assert "/design/job/{id}/recheck" in paths, "the recheck route is the one that was 404 (X23)"


def test_every_design_job_route_http_ext_claims_is_reachable():
    """A route that names itself `known_post` but has no handler is a 404 with a lie in the allowlist."""
    routes = ["/design/job/x/feedback", "/design/job/x/choose", "/design/job/x/build",
              "/design/job/x/variants", "/design/job/x/stop", "/design/job/x/recheck"]
    for path in routes:
        assert http_ext.known_post(path), path
        # an unknown job is a 404 payload, not None: None would mean no module owns this path
        assert http_ext.handle_post(path, {}) is not None, path
