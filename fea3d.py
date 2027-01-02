"""3D FEA through the Cloud Run worker (CalculiX + gmsh).

The worker is a separate service, not part of this process: it scales to zero
between requests so it costs nothing while idle, which means the first call after a
quiet period pays a cold start. Measured on 12 Dec 2026: **12.6 s** for an idle
container to answer, benchmark gate included. A page load used to wait only 8 s,
so a sleeping worker was reported as "not deployed" while it was in fact starting.

This module therefore:

* reports a **state**, not one `deployed: false` for every failure —
  `not_configured` (env unset), `rejected` (`401`), and `waking` (the call timed
  out or the host hung up: the worker is starting, try again in a few seconds).
  A waking worker is `deployed: true`, because it is deployed;
* waits 30 s for `/capabilities`, and asks a second time before it gives up;
* wakes the worker with `GET /fea3d/wake`, which calls the worker's public
  `/health` without waiting for it: a request that arrives while the container is
  still booting is what pulls it out of sleep;
* uses the long timeout for a solve;
* keeps the token out of URLs and out of logs.

Nothing here is a 500. The Studio reads these answers to decide whether a button is
enabled, and shows the reason string next to it when it is not.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

# A sleeping Cloud Run container took 12.6 s to answer on 12 Dec 2026, benchmark gate included (F1 of that day).
CAP_TIMEOUT_S = 30.0
CAP_ATTEMPTS = 2             # a first call that times out on a cold start usually answers the second
WAKE_TIMEOUT_S = 3.0         # /wake must answer a page load quickly: it asks, it does not wait
# Uji ulang 100 design (29 Dec 2026): a 300 s wait for the worker left Static Stress with no answer at all in the
# Studio (its own limit is 240 s). A run now waits FEA_RUN_TIMEOUT_S (default 180 s since 2 Jan 2027); a worker that has not finished by
# then is reported as "timeout", and the part check answers with the voxel screening engine, labelled as such.
# Muse 2 Jan 2027 (v0.5.0 live): her box came back from CalculiX 7/7 in 60-105 s and never as a decision. The worker plans
# its second mesh (the convergence check) inside what this call waits, less 15 s; 105 s left a second mesh that fits on
# a quiet CI machine (box: first solve ~7 s) no room on a slower or busy one. The Studio waits 240 s for the whole run,
# retries included, so a run now waits 180 s and the worker gets 165 s; it also stops a second mesh at that budget
# instead of losing the answer (fea_worker/solvers/static_linear.py).
RUN_TIMEOUT_S = float(os.environ.get("FEA_RUN_TIMEOUT_S") or 180.0)
TIMEOUT = "the FEA worker did not finish within {:g} s"
NOT_CONFIGURED = ("the FEA worker is not configured: set FEA_WORKER_URL and FEA_WORKER_TOKEN")
WAKING = "the FEA worker is starting (cold start); retry in a few seconds"
NOT_DEPLOYED = NOT_CONFIGURED      # the old name, kept for the callers that import it


def worker_config():
    url = (os.environ.get("FEA_WORKER_URL") or "").strip().rstrip("/")
    token = (os.environ.get("FEA_WORKER_TOKEN") or "").strip()
    return url, token


def _status(state, reason=None):
    """One answer shape for every state: `deployed` is true while the worker is only waking."""
    out = {"deployed": state in ("waking", "ok"), "state": "ok" if state == "ok" else state}
    if reason:
        out["reason"] = reason
    return out


def _not_configured():
    return _status("not_configured", NOT_CONFIGURED)


def _waking():
    return _status("waking", WAKING)


def _rejected(reason):
    return _status("rejected", reason)


def _is_timeout(ex):
    import socket
    return isinstance(ex, (TimeoutError, socket.timeout)) or (
        isinstance(ex, urllib.error.URLError) and isinstance(getattr(ex, "reason", None), (TimeoutError, socket.timeout)))


def _call(path, payload=None, timeout=None, attempts=1):
    """(status_code, body_dict). Never raises: every failure becomes a reason string."""
    url, token = worker_config()
    if not url or not token:
        return 200, _not_configured()
    req = urllib.request.Request(url + path, method="POST" if payload is not None else "GET")
    req.add_header("Authorization", "Bearer " + token)
    data = None
    if payload is not None:
        data = json.dumps(payload, separators=(",", ":")).encode()
        req.add_header("Content-Type", "application/json")
    limit = CAP_TIMEOUT_S if timeout is None else timeout
    try:
        for attempt in range(max(1, int(attempts))):
            try:
                with urllib.request.urlopen(req, data=data, timeout=limit) as r:
                    return r.status, json.loads(r.read().decode() or "{}")
            except urllib.error.HTTPError as ex:
                detail = ""
                try:
                    detail = json.loads(ex.read().decode() or "{}").get("error", "")
                except Exception:
                    pass
                if ex.code == 401:
                    return 200, _rejected("the FEA worker rejected the token (401) - check FEA_WORKER_TOKEN")
                return ex.code, {"deployed": True, "error": detail or f"the FEA worker answered {ex.code}"}
            except Exception as ex:
                # A run that times out is a slow solve, not a cold start: said as such, so the caller can answer
                # with its screening engine instead of asking the engineer to retry the same slow request.
                if limit >= RUN_TIMEOUT_S and _is_timeout(ex):
                    return 200, _status("timeout", TIMEOUT.format(limit))
                # A timeout or a dropped connection from a cold container: try once more, then say it is waking.
                if attempt + 1 >= max(1, int(attempts)):
                    return 200, _waking()
        return 200, _waking()
    finally:
        del data


def capabilities():
    """What the deployed worker can actually run, or the state it is in."""
    code, body = _call("/capabilities", attempts=CAP_ATTEMPTS)
    if body.get("state") == "waking" or body.get("deployed") is False:
        return body
    if code != 200:
        return _rejected(body.get("error") or f"the FEA worker answered {code}")
    return {"deployed": True, "state": "ok", **body}


def wake():
    """Ask the worker's public `/health` and return at once: this is what wakes a sleeping container.

    The Studio calls it before asking for capabilities, so the container starts booting while the page is still
    drawing. It waits 3 s at most, and a cold worker that does not answer in that time is `waking`, not an error.
    """
    url, token = worker_config()
    if not url or not token:
        return _not_configured()
    req = urllib.request.Request(url + "/health")
    try:
        with urllib.request.urlopen(req, timeout=WAKE_TIMEOUT_S) as r:
            json.loads(r.read().decode() or "{}")
        return {"deployed": True, "state": "ok"}
    except urllib.error.HTTPError as ex:
        if ex.code == 401:
            return _rejected("the FEA worker rejected the token (401) - check FEA_WORKER_TOKEN")
        return _waking()
    except Exception:
        return _waking()


def verify():
    code, body = _call("/verify")
    if body.get("deployed") is False:
        return body
    return body if code == 200 else _rejected(body.get("error") or f"the FEA worker answered {code}")


def static_analysis(payload):
    """POST /fea/static on the worker, or a reason the Studio can show.

    A solve is long: the worker meshes, runs CalculiX at two element sizes and
    writes the surface field back, so this call uses the run timeout, not the
    capability one. A worker that is not usable is still a 200 with
    `deployed: false` (or `deployed: true, state: "waking"`): the Studio greys the
    button out instead of showing a failed request.
    """
    code, body = _call("/fea/static", payload or {}, timeout=RUN_TIMEOUT_S)
    if body.get("deployed") is False or body.get("state") == "waking":
        return 200, {"deployed": bool(body.get("deployed")), "state": body.get("state"), "ok": False,
                     "reason": body.get("reason", NOT_CONFIGURED)}
    if code == 200 and body.get("ok", True):
        return 200, {"deployed": True, "ok": True, **body}
    return (code if code != 200 else 400), {"deployed": True, "ok": False, **body}


def thermal_analysis(payload):
    """POST /fea/thermal on the worker: steady conduction, flux, film, generation.

    Same contract as `static_analysis`: a worker that is not usable is a 200 with
    `deployed: false` (or `state: "waking"`) and the reason the Studio shows next to
    a greyed button.
    """
    code, body = _call("/fea/thermal", payload or {}, timeout=RUN_TIMEOUT_S)
    if body.get("deployed") is False or body.get("state") == "waking":
        return 200, {"deployed": bool(body.get("deployed")), "state": body.get("state"), "ok": False,
                     "reason": body.get("reason", NOT_CONFIGURED)}
    if code == 200 and body.get("ok", True):
        return 200, {"deployed": True, "ok": True, **body}
    return (code if code != 200 else 400), {"deployed": True, "ok": False, **body}


# 23 Dec 2026: the CalculiX analyses of S1-S7 (specs/laporan-solver-calculix-22des.md), same contract as static
WORKER_ROUTES = ("heatstress", "joint", "yield", "impact", "carve", "modal", "layup")


def worker_analysis(route, payload):
    """POST /fea/<route> on the worker. A worker that is not usable is a 200 with `deployed: false`
    (or `state: "waking"`); a `not_checked` answer comes back as the worker wrote it."""
    code, body = _call("/fea/" + route, payload or {}, timeout=RUN_TIMEOUT_S)
    if body.get("deployed") is False or body.get("state") == "waking":
        return 200, {"deployed": bool(body.get("deployed")), "state": body.get("state"), "ok": False,
                     "reason": body.get("reason", NOT_CONFIGURED)}
    if code == 200 and body.get("ok", True):
        return 200, {"deployed": True, "ok": True, **body}
    return (code if code != 200 else 400), {"deployed": True, "ok": False, **body}


def handle_get(path):
    """Routes served under /fea3d/* (GET)."""
    base = path.split("?")[0].rstrip("/")
    if base == "/fea3d/capabilities":
        return 200, capabilities()
    if base == "/fea3d/wake":
        return 200, wake()
    if base == "/fea3d/verify":
        return 200, verify()
    return None


def handle_post(path, payload):
    """Routes served under /fea3d/* (POST)."""
    base = path.split("?")[0].rstrip("/")
    if base == "/fea3d/static":
        return static_analysis(payload)
    if base == "/fea3d/thermal":
        return thermal_analysis(payload)
    route = base[len("/fea3d/"):] if base.startswith("/fea3d/") else ""
    if route in WORKER_ROUTES:
        return worker_analysis(route, payload)
    return None
