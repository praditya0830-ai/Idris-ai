"""POST /fea3d/static: the 3D FEA worker, reached through the route hook.

`fea3d.py` owns the client (timeouts, token handling, the reason string when the
worker is not deployed). This module only registers the route with `http_ext`, so
the section never has to edit main.py's POST allowlist — the same pattern
`assembly_ext` and `report_ext` use.
"""
from __future__ import annotations

POST_ROUTES = ("/fea3d/static",)


def handle_post(base, params):
    import fea3d
    return fea3d.handle_post(base, params)
