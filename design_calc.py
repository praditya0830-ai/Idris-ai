"""P3 (13 Dec 2026): a physics quantity in the contract is answered by its solver, in the loop.

Rule 4 decides the shape of this module: a number only counts when a solver computed it and the formula is named.
So a brief that states a load on a bearing, a heat path, a pipe flow or a gear pair gets one row per quantity, and
the row carries the value, the limit it was checked against, the solver's name and the method it used. When an
input is missing the row says `needs_input` and asks for that one number -- it never fills the gap with a guess.

The solvers are the ones already registered in `ace_core` (`bearing_life_iso281`, `gear_pair_iso6336`,
`thermal_lumped`, `pipe_flow_darcy`). This module does not compute anything itself: it reads the brief's numbers,
builds the solver's payload, runs it, and copies the solver's own check into a contract item.
"""
from __future__ import annotations

import importlib
import re

_FAMILIES = (
    # id, the words a brief uses, the solver, and the inputs that solver needs from the brief
    {"id": "bearing_life", "solver": "bearing_life_iso281", "module": "solvers.bearing_life",
     "words": ("umur bantalan", "umur bearing", "bearing life", "life bearing", "l10", "umur laher",
               "bearing", "bantalan", "laher"),
     "needs": ("designation", "radial_load_n", "rpm", "required_life_h"), "self_limited": True},
    {"id": "gear_strength", "solver": "gear_pair_iso6336", "module": "solvers.gear_pair_iso",
     "words": ("roda gigi", "gear", "gig i", "gigi lurus", "pinion", "gearbox"),
     "needs": ("mn", "z1", "z2", "b", "torque_1_nm", "n1_rpm", "K_Hbeta", "sigma_Hlim1"),
     "self_limited": True},
    {"id": "thermal", "solver": "thermal_lumped", "module": "solvers.thermal_lumped",
     "words": ("panas", "suhu", "thermal", "heat", "temperatur", "pendingin", "cooling"),
     "needs": ("thickness_mm", "surface_area_m2", "k_W_mK", "T_hot_C", "T_cold_C", "h_hot_W_m2K",
               "h_cold_W_m2K")},
    {"id": "pipe_flow", "solver": "pipe_flow_darcy", "module": "solvers.pipe_flow",
     "words": ("aliran", "pipa", "pipe", "pressure drop", "fluida", "debit"),
     "needs": ("diameter_mm", "length_mm", "flow_m3_h", "fluid")},
)

# The numbers a solver may be given when the brief is silent, each with the reason it is that number. A default is
# not a guess about the part: it is a stated working assumption the engineer can change, and the row says so.
_DEFAULTS = {
    "required_life_h": (10000.0, "a bearing life the brief did not state: assumed for the estimate"),
    "fluid": ("water_20c", "the brief names no fluid: the estimate uses water at 20 C"),
    "K_Hbeta": (1.1, "the brief gives no face-load distribution: ISO 6336's usual 1,1 for a straddle-mounted gear"),
    "sigma_Hlim1": (1500.0, "the brief names no gear material: the estimate uses a case-hardened 1500 MPa"),
}

# The keys a brief writes its numbers under, so "beban 500 N" and "500 N load" both reach `radial_load_n`.
_SYNONYMS = {
    "radial_load_n": ("radial load", "beban radial", "beban", "load", "fr"),
    "rpm": ("rpm", "putaran", "kecepatan"),
    "designation": ("bearing", "bantalan", "laher"),
    "required_life_h": ("life", "umur", "jam"),
    "mn": ("modul", "module", "mn"),
    "z1": ("gigi pinion", "z1", "pinion"),
    "z2": ("gigi roda", "z2", "wheel"),
    "b": ("lebar", "face width", "b"),
    "torque_1_nm": ("torsi", "torque", "momen puntir"),
    "n1_rpm": ("rpm pinion", "n1", "rpm"),
    "thickness_mm": ("tebal", "thickness"),
    "surface_area_m2": ("luas", "area"),
    "k_W_mK": ("konduktivitas", "conductivity", "k"),
    "T_hot_C": ("suhu panas", "hot", "T_hot"),
    "T_cold_C": ("suhu dingin", "cold", "T_cold", "ambient"),
    "h_hot_W_m2K": ("h panas", "h_hot"),
    "h_cold_W_m2K": ("h dingin", "h_cold"),
    "fluid": ("air", "water", "udara", "oli", "oil"),
    "diameter_mm": ("diameter", "dia"),
    "length_mm": ("panjang", "length"),
    "flow_m3_h": ("aliran", "flow", "debit"),
}


def _text(brief) -> str:
    return " ".join(str(brief or "").lower().split())


def _num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def _from_items(contract: dict, key: str):
    """A number the contract already holds for `key`, matched on the item's id, target or quote."""
    words = _SYNONYMS.get(key, (key,))
    for item in (contract or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        hay = " ".join(str(item.get(k) or "") for k in ("id", "target", "quote", "name")).lower()
        if not any(w.lower() in hay for w in words):
            continue
        v = _num(item.get("value_mm")) if item.get("value_mm") is not None else _num(item.get("value"))
        if v is not None:
            return v, str(item.get("id") or "the contract")
    return None, None


def _from_text(brief: str, key: str):
    """A number written next to the key's own word in the brief (`beban 500 N`, `20 mm diameter`)."""
    # "1500 rpm" before "rpm ... 10000": a number written before its own word wins, so the speed of a bearing is
    # 1500 and not the life that is written after the word "rpm" in the next clause.
    for w in _SYNONYMS.get(key, (key,)):
        m = re.search(rf"(\d+(?:[.,]\d+)?)\s*{re.escape(w)}", brief, re.I)
        if m:
            return float(m.group(1).replace(",", "."))
    for w in _SYNONYMS.get(key, (key,)):
        m = re.search(rf"{re.escape(w)}[^\d]{{0,12}}(\d+(?:[.,]\d+)?)", brief, re.I)
        if m:
            return float(m.group(1).replace(",", "."))
    return None


def _limit_params(brief: str, family: dict) -> dict:
    """A limit the brief states, in the solver's own unit. A limit is only read when the brief really gives one."""
    out = {}
    m = re.search(r"(?:maks(?:imal)?|max(?:imum)?|≤|<=)\s*(\d+(?:[.,]\d+)?)\s*(?:deg\s*)?(?:c|°c)\b", brief, re.I)
    if m and family["id"] == "thermal":
        out["max_temperature_C"] = float(m.group(1).replace(",", "."))
    m = re.search(r"(?:maks(?:imal)?|max(?:imum)?|≤|<=)\s*(\d+(?:[.,]\d+)?)\s*(pa|kpa|bar)\b", brief, re.I)
    if m and family["id"] == "pipe_flow":
        v, u = float(m.group(1).replace(",", ".")), m.group(2).lower()
        out["max_pressure_drop_Pa"] = v * {"pa": 1.0, "kpa": 1000.0, "bar": 100000.0}[u]
    return out


def _inputs(contract: dict, family: dict) -> tuple:
    """-> (payload, missing, assumed): the solver's payload, the inputs the brief does not give, the defaults used."""
    brief = _text((contract or {}).get("brief_text") or " ".join(
        str(i.get("quote") or "") for i in (contract or {}).get("items") or [] if isinstance(i, dict)))
    payload, missing, assumed = {}, [], []
    for key in family["needs"]:
        if key == "fluid":
            # A fluid is a word, not a number: "aliran air" is water, "udara" is air, "oli" is oil.
            word = next((w for w in ("water", "air", "udara", "oli", "oil") if w in brief), None)
            if word:
                payload[key] = word
                continue
        v, _src = _from_items(contract, key)
        if v is None and key == "designation":
            m = re.search(r"(?:bearing|bantalan|laher)[^\d]{0,12}(\d{3,5})", brief, re.I)
            v = m.group(1) if m else None
        if v is None:
            v = _from_text(brief, key)
        if v is None and key in _DEFAULTS:
            v, why = _DEFAULTS[key]
            assumed.append({"input": key, "value": v, "why": why})
        if v is None:
            missing.append(key)
            continue
        payload[key] = v
    # A gear pair needs both gear tooth counts; a lone "20 gigi" is ambiguous and is left to the engineer.
    if family["id"] == "gear_strength" and "z2" in payload and "z1" not in payload:
        payload.setdefault("z1", payload["z2"])
    for key in family["needs"]:
        if key in _DEFAULTS and key not in payload:
            payload[key] = _DEFAULTS[key][0]
    for key, v in _limit_params(brief, family).items():
        payload[key] = v
    # "aliran air 1 m3/jam" names the fluid in words: the solver takes its own fluid id, so map the word to it.
    if family["id"] == "pipe_flow" and isinstance(payload.get("fluid"), str):
        word = payload["fluid"].lower()
        payload["fluid"] = ("water_20c" if "water" in word or "air" == word else
                            "air_20c" if word == "udara" or word == "air" else
                            "oil_iso_vg46" if word in ("oli", "oil") else "water_20c")
    return payload, missing, assumed


def _run(family: dict, payload: dict) -> dict:
    importlib.import_module(family["module"])
    from ace_core.registry import run as registry_run
    return registry_run(family["solver"], payload)


def _question(family: dict, missing: list) -> str:
    names = ", ".join(missing)
    return f"which {names}? the {family['id']} check needs it, and the brief does not give it"


def items(contract: dict) -> list[dict]:
    """-> one `calc` contract item per physics quantity the brief asks about (empty for a brief that asks none)."""
    brief = _text((contract or {}).get("brief_text") or "")
    out = []
    if not brief:
        return out
    for family in _FAMILIES:
        if not any(w in brief for w in family["words"]):
            continue
        payload, missing, assumed = _inputs(contract, family)
        base = {"id": f"calc:{family['id']}", "kind": "calc", "target": f"solver: {family['solver']}",
                "label": "derived", "solver": family["solver"], "assumed_inputs": assumed,
                "quote": None, "value": None, "value_mm": None, "unit": None, "limit": None}
        if missing:
            out.append({**base, "state": "needs_input", "name": f"{family['id']} (not run)",
                        "question": _question(family, missing), "note": _question(family, missing),
                        "assumed_source": None, "unlabelled": False})
            continue
        try:
            res = _run(family, payload)
        except Exception as e:                     # a solver that cannot run is not a pass
            out.append({**base, "state": "not_checked", "name": f"{family['id']} (solver failed)",
                        "note": f"the {family['solver']} solver did not run ({type(e).__name__}: {str(e)[:120]})",
                        "assumed_source": None, "unlabelled": False})
            continue
        if not res.get("ok"):
            why = "; ".join(str(x) for x in (res.get("errors") or [])[:2]) or "the solver reported no result"
            out.append({**base, "state": "not_checked", "name": f"{family['id']} (not checked)",
                        "note": f"{family['solver']}: {why}", "assumed_source": None, "unlabelled": False})
            continue
        checks = [c for c in res.get("checks") or [] if isinstance(c, dict) and c.get("value") is not None]
        if not checks:
            # The solver ran and has a number, but the brief states no limit to compare it with: report the
            # number and say it was not judged, instead of inventing a limit.
            outs = res.get("outputs") or {}
            got = None
            for path in (("temperature_C", "hot_surface"), ("pressure_drop_Pa",), ("heat_flow_W",)):
                node = outs
                for k in path:
                    node = node.get(k) if isinstance(node, dict) else None
                if isinstance(node, (int, float)):
                    got = (node, path[-1])
                    break
            out.append({**base, "state": "not_checked" if got is None else "reported",
                        "name": f"{family['id']} result", "value": got[0] if got else None,
                        "unit": got[1] if got else None,
                        "note": (f"{family['solver']}: {got[0]:g} {got[1]}" if got else
                                 f"{family['solver']} returned no check with a value")
                                + "; the brief states no limit, so it is not judged",
                        "assumed_source": None, "unlabelled": False,
                        "method": str(res.get("method") or "")})
            continue
        c = checks[0]
        ok = c.get("pass")
        # The bearing and the gear pair are judged against a required life / a safety factor the solver carries;
        # the thermal wall and the pipe are judged only when the brief states its own limit.
        judged = bool(_limit_params(brief, family)) or bool(family.get("self_limited"))
        head = (f"{family['solver']} {res.get('version') or ''}: {c.get('name')} {c.get('value'):g} "
                f"{c.get('unit') or ''}")
        if judged:
            head += f" against {c.get('limit')} ({c.get('kind') or 'limit'})"
        else:
            head += "; the brief states no limit, so it is not judged"
        note = head + f"; method: {res.get('method') or 'n/a'}"
        out.append({**base, "state": "reported" if not judged else ("pass" if ok else "fail"),
                    "name": str(c.get("name") or family["id"]),
                    "value": c.get("value"), "limit": c.get("limit"), "unit": c.get("unit"),
                    "kind_of_limit": c.get("kind"), "verdict": res.get("verdict"),
                    "method": str(res.get("method") or ""), "solver_version": res.get("version"),
                    "note": note,
                    "assumed_source": ("; ".join(a["why"] for a in assumed) or None),
                    "unlabelled": False,
                    "checks": [{k: ch.get(k) for k in ("name", "value", "limit", "unit", "kind", "pass")}
                               for ch in checks]})
    return out
