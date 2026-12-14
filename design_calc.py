"""P3 (13 Dec 2026): a physics quantity in the contract is answered by its solver, in the loop.

Rule 4 decides the shape of this module: a number only counts when a solver computed it and the formula is named.
So a brief that states a load on a bearing, a heat path, a pipe flow or a gear pair gets one row per quantity, and
the row carries the value, the limit it was checked against, the solver's name and the method it used. When an
input that sets the verdict is missing (required life, K_Hbeta, gear material, fluid) a logical, conservative
value with its source is assumed and listed on the row; a load, a speed or a size is never assumed and is asked.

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

# Assumed, never hidden (Arya, 13 Dec 2026). A brief that is silent on one of these gets a logical, conservative
# value with its source, the row says it was assumed, and the answer lists it so the engineer can state another
# number ("umur bearing 30000 jam") and run again. Each value leans to the safe side: a part that passes on an
# assumption must not pass only because the assumption was generous.
_DEFAULTS: dict = {
    "required_life_h": (20000.0,
                        "umur bearing diasumsikan 20.000 jam: mesin 8 jam/hari yang dipakai penuh "
                        "(SKF, pedoman umur spesifikasi per jenis mesin: 20.000-30.000 jam); sebutkan umur lain "
                        "kalau mesinnya beda"),
    "K_Hbeta": (1.3,
                "K_Hbeta diasumsikan 1,3: nilai konservatif untuk gearbox tertutup kelas komersial (praktik umum "
                "1,2-1,5); nilai tepat dihitung ISO 6336-1 dari kekakuan poros dan posisi roda gigi"),
    "sigma_Hlim1": (750.0,
                    "material roda gigi diasumsikan baja paduan dikeraskan-temper (mis. 42CrMo4 QT, ~300 HV), "
                    "sigma_Hlim 750 MPa (ISO 6336-5, kualitas MQ) -- lebih aman daripada mengandaikan baja "
                    "karburasi 1500 MPa; sebutkan materialnya kalau lain"),
    "fluid": ("water_20c",
              "fluida diasumsikan air 20 C karena brief tidak menyebut fluida; sebutkan fluidanya kalau lain"),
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


# A gear material the brief names sets sigma_Hlim1 and the solver's material class. Only the two classes whose
# ISO 6336-5 (MQ) value is well established are read: a carburised case-hardening steel (1500 MPa) and a
# through-hardened (quenched and tempered) alloy steel, taken at ~300 HV (750 MPa, the safe end). A nitrided or
# induction-hardened gear is not guessed: the brief's material word is quoted and the 750 MPa assumption stays.
_GEAR_MATERIALS = (
    (r"\b(17crnimo6|18crnimo7-?6|20mncr5|16mncr5|20crmo|9310|ams ?6265|8620|karburasi|carburi[sz]ed|case[- ]hardened)\b",
     1500.0, "case_hardened", "baja karburasi (case-hardened), sigma_Hlim 1500 MPa (ISO 6336-5, MQ)"),
    (r"\b(42crmo4|4140|4340|34crnimo6|34crmo4|c45|s45c|1045|qt|dikeraskan-temper|quenched and tempered)\b",
     750.0, "through_hardened", "baja dikeraskan-temper, ~300 HV, sigma_Hlim 750 MPa (ISO 6336-5, MQ)"),
)


def _gear_material(brief: str):
    """-> (sigma_Hlim1, material_type, why, nitrided) from a material the brief names, or None."""
    for pat, lim, kind, why in _GEAR_MATERIALS:
        m = re.search(pat, brief, re.I)
        if m:
            nitrided = bool(re.search(r"\b(nitrid\w*|induksi|induction)\b", brief, re.I))
            return lim, kind, f"{m.group(1)}: {why}", nitrided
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
            # A fluid is a word, not a number, matched as a whole word ("repair" is not "air"). "udara" is air,
            # "water" is water, "oli"/"oil" is oil. "air" is water in Indonesian and air in English, so the brief's
            # language decides. A brief that names no fluid gets water at 20 C, assumed and listed.
            fluid = None
            indonesian = re.search(r"\b(aliran|pipa|dalam|panjang|debit|jam|dengan|untuk)\b", brief)
            if re.search(r"\b(water)\b", brief) or (indonesian and re.search(r"\bair\b", brief)):
                fluid = "water_20c"
            elif re.search(r"\b(udara)\b", brief) or re.search(r"\bair\b", brief):
                fluid = "air_20c"
            elif re.search(r"\b(oli|oil)\b", brief):
                fluid = "oil_iso_vg46"
            if not fluid:
                fluid, why = _DEFAULTS["fluid"]
                assumed.append({"input": key, "value": fluid, "why": why})
            payload[key] = fluid
            continue
        v, _src = _from_items(contract, key)
        if v is None and key == "designation":
            m = re.search(r"(?:bearing|bantalan|laher)[^\d]{0,12}(\d{3,5})", brief, re.I)
            v = m.group(1) if m else None
        if v is None:
            v = _from_text(brief, key)
        if v is None and key == "sigma_Hlim1":
            named = _gear_material(brief)
            if named and not named[3]:
                v = named[0]
                payload["material_type"] = named[1]
            elif named:
                assumed.append({"input": key, "value": 750.0,
                                "why": f"{named[2].split(':')[0]} nitrided/induction-hardened is not read from a "
                                       "table here: sigma_Hlim 750 MPa (through-hardened, the safe end) is assumed; "
                                       "state sigma_Hlim from the supplier to use the real value"})
                v = 750.0
                payload["material_type"] = "through_hardened"
        if v is None and key in _DEFAULTS:
            v, why = _DEFAULTS[key]
            assumed.append({"input": key, "value": v, "why": why})
        if v is None:
            missing.append(key)
            continue
        payload[key] = v
    # A gear pair needs both gear tooth counts; a lone "20 gigi" is ambiguous and is left to the engineer: z1 is
    # never copied from z2 (that would invent a 1:1 ratio). A missing z1 stays in `missing` and is asked for.
    # A tooth count is a whole number: the brief's "z1 20" is read as 20.0, and the solver refuses a float.
    for key in ("z1", "z2"):
        if isinstance(payload.get(key), float) and payload[key].is_integer():
            payload[key] = int(payload[key])
    # The assumed gear material is through-hardened, so the solver's material class must say the same.
    if family["id"] == "gear_strength" and any(a["input"] == "sigma_Hlim1" for a in assumed):
        payload["material_type"] = "through_hardened"
    for key, v in _limit_params(brief, family).items():
        payload[key] = v
    # "aliran air 1 m3/jam" names the fluid in words: the solver takes its own fluid id, so map the word to it.
    return payload, missing, assumed


def _run(family: dict, payload: dict) -> dict:
    importlib.import_module(family["module"])
    from ace_core.registry import run as registry_run
    return registry_run(family["solver"], payload)


def _question(family: dict, missing: list) -> str:
    names = ", ".join(missing)
    return f"which {names}? the {family['id']} check needs it, and the brief does not give it"


def _checks(family: dict, res: dict) -> list:
    """The solver's own checks with a value; for the gear pair, pitting S_H of both gears from outputs.contact."""
    checks = [c for c in res.get("checks") or [] if isinstance(c, dict) and c.get("value") is not None]
    # The gear solver reports pitting (ISO 6336-2) in outputs.contact, not in checks: read S_H of both gears
    # from there, against the solver's own S_Hmin, so the row is judged on the rating the solver computed.
    contact = (res.get("outputs") or {}).get("contact") or {}
    if family["id"] == "gear_strength" and contact.get("S_Hmin") is not None:
        pit = [{"name": f"S_H {who} (pitting, ISO 6336-2)", "value": contact.get(k), "limit": contact["S_Hmin"],
                "unit": "-", "kind": "min", "pass": contact.get(k) is not None and contact[k] >= contact["S_Hmin"]}
               for who, k in (("pinion", "S_H1"), ("wheel", "S_H2")) if contact.get(k) is not None]
        checks = sorted(pit, key=lambda c: c["value"]) + checks
    return checks


# Rule 2 of 13 Dec 2026 (Arya): an assumption is tried at the ends of its reasonable range. When the verdict moves,
# the assumption decides the result, so it is not kept: the row asks the engineer (`needs_input`). The ranges, and
# where they come from, are in docs/sensitivity-13des.md.
_SWEEP = {
    "required_life_h": ((10000.0, 40000.0), "SKF guideline lives for machines in daily use, 10 000-40 000 h"),
    "K_Hbeta": ((1.1, 1.6), "face-load factor of enclosed gear units, 1.1 (stiff, centred) to 1.6 (overhung)"),
    "sigma_Hlim1": ((650.0, 850.0), "through-hardened alloy steel, about 250-350 HV, ISO 6336-5 quality MQ"),
    "fluid": (("water_20c", "oil_iso_vg46"), "the two liquids a pipe brief most often means"),
}


def _passes(family: dict, payload: dict):
    """-> True / False for the solver's verdict on this payload, or None when it does not run."""
    try:
        res = _run(family, payload)
    except Exception:
        return None
    if not res.get("ok"):
        return None
    checks = _checks(family, res)
    marks = [ch.get("pass") for ch in checks if ch.get("pass") is not None]
    return all(marks) if marks else None


def _sensitivity(family: dict, payload: dict, assumed: list, base_ok: bool) -> list:
    """Each assumed input at the ends of its range: [{input, base, range, why, results, flips}]."""
    out = []
    for a in assumed:
        key = a.get("input")
        if key not in _SWEEP:
            continue
        probes, why = _SWEEP[key]
        results = []
        for v in probes:
            trial = dict(payload)
            trial[key] = v
            results.append({"value": v, "pass": _passes(family, trial)})
        flips = any(r["pass"] is not None and r["pass"] != base_ok for r in results)
        out.append({"input": key, "base": a.get("value"), "range": list(probes), "why": why,
                    "results": results, "flips": flips})
    return out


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
        checks = _checks(family, res)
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
        ok = all(ch.get("pass") for ch in checks if ch.get("pass") is not None)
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
        sens = _sensitivity(family, payload, assumed, ok) if judged and assumed else []
        deciding = [x for x in sens if x["flips"]]
        state = "reported" if not judged else ("pass" if ok else "fail")
        question = None
        if deciding:
            # the result rests on an assumption: ask, do not carry on with the guess
            state = "needs_input"
            question = "; ".join(
                f"{x['input']} decides the result: assumed {x['base']}, but at "
                + ", ".join(f"{r['value']} it {'passes' if r['pass'] else 'fails'}" for r in x["results"])
                + f" ({x['why']}). Which {x['input']}?" for x in deciding)
            note += f"; result depends on an assumption, so it is asked: {question}"
        out.append({**base, "state": state, "question": question, "sensitivity": sens,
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
