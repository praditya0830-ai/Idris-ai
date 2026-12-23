"""POST /fea3d/static and /fea3d/thermal: the 3D FEA worker, through the hook.

`fea3d.py` owns the client (timeouts, token handling, the reason string when the
worker is not deployed). This module only registers the routes with `http_ext`, so
the section never has to edit main.py's POST allowlist — the same pattern
`assembly_ext` and `report_ext` use.
"""
from __future__ import annotations

POST_ROUTES = ("/fea3d/static", "/fea3d/thermal", "/fea3d/heatstress", "/fea3d/joint", "/fea3d/yield",
               "/fea3d/impact", "/fea3d/carve", "/fea3d/modal", "/fea3d/layup")


def handle_post(base, params):
    import fea3d
    return fea3d.handle_post(base, params)
