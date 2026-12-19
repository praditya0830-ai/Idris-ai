"""Material names, their equivalents, and the source for each one (review item B).

An engineer writes "X5CrNi18-10" or "1.4301" or "Inconel 718", not "stainless" or "steel". Before this module the
engine matched a handful of plain words and, when nothing matched, quietly took a default - which is how an
unknown steel became S235 and an unknown polymer became PLA. Rule 3 forbids that: a number nobody can source is
not used, and a material nobody can name is not replaced.

Designations and their sources, all standard-system names, not handbook guesses:

  X5CrNi18-10 = 1.4301 (AISI 304)   EN 10088-1 names the steel, EN 10027-2 the number
  42CrMo4     = 1.7225 (AISI 4140)  EN 10083-3, EN 10027-2
  AlMgSi1 F31 = EN AW-6082 T6       EN 573-3 (chemical composition), EN 515 (temper F31 = T6)
  S235JRG1                          EN 10025-2 (S235JR with a guaranteed impact test)
  S355J0                            EN 10025-2
  Inconel 718 = UNS N07718          ASTM B637 / UNS

`resolve()` never returns a stand-in: a material IDRIS cannot name comes back `known: False` with the words the
engineer wrote, and no density, strength or label is invented for it. A family row (the Studio's density table)
is returned only when the designation really is that family, and the grade is kept next to it, so S355 never
borrows S235's yield.
"""
from __future__ import annotations

import re

# name (normalised) -> one row. `family` is the Studio's density class, `grade` the specific designation, and
# `properties` an exact row of ai.engineer.MATERIALS only when that row really is this grade.
_ROWS = (
    # H1b (18 Dec 2026): no plain "304" alias - a bare 304 is a size ("plate 304 x 200 x 5 mm",
    # "bracket length 304 mm"), not a material. 304 names this grade only with a material word in
    # front of it (stainless/SS/SUS/AISI/inox/grade/material/bahan), and "stainless 304" is this
    # same row - one material, one density, one source - not the generic stainless row below.
    {"names": ("x5crni18-10", "x5crni1810", "1.4301", "aisi 304", "aisi304", "en 1.4301",
               "ss304", "sus304", "ss 304", "sus 304",
               "stainless 304", "stainless steel 304", "stainless-304", "inox 304",
               "grade 304", "material 304", "bahan 304"),
     "family": "stainless", "grade": "X5CrNi18-10 (1.4301, AISI 304)", "properties": None,
     "standard": "EN 10088-1 (steel), EN 10027-2 (number 1.4301)",
     "source": "X5CrNi18-10 is the EN 10027-1 name of 1.4301, the austenitic stainless also sold as AISI 304",
     "rho_kg_m3": 8000.0,
     "rho_source": "ASM Handbook Vol. 2: AISI 304, 8.00 g/cm^3"},
    {"names": ("42crmo4", "1.7225", "aisi 4140", "aisi4140", "4140", "en 1.7225"),
     "family": "steel", "catalog": "42crmo4", "grade": "42CrMo4 (1.7225, AISI 4140)", "properties": None,
     "standard": "EN ISO 683-2 (steel, formerly EN 10083-3), EN 10027-2 (number 1.7225)",
     "source": "42CrMo4 is the EN 10027-1 name of 1.7225, the quenched and tempered alloy steel also sold as AISI 4140; "
               "4140 and 42CrMo4 are near-equivalents, not certificate-identical",
     "rho_kg_m3": 7850.0,
     "rho_source": "catalog:Saf Steel 4140/42CrMo4/1.7225 page (accessed 2026-12-19): density approx. 7.85 g/cm3, "
                   "E approx. 210000 N/mm2",
     "e_mpa": 210000.0,
     "condition": "assumed +QT (quenched and tempered) when the brief names no condition; confirm the condition",
     "strength_source": "standard:EN ISO 683-2 +QT minimums by ruling section (Siderticino 42CrMo4 datasheet Rev.7, "
                        "accessed 2026-12-19): d<=16 ReH>=900 Rm1100-1300; 16<d<=40 ReH>=750 Rm1000-1200; "
                        "40<d<=100 ReH>=650 Rm900-1100 MPa; no single yield is used without section+condition"},
    # The 5 Dec 2026 enclosure brief wrote "AlMgSi 1 F31" with a space, which the table did not know: the alloy
    # was read as no material at all. The aliases below are the same designation as written in EN 573-3 / EN 515
    # (AlMgSi1 = EN AW-6082, F31 = T6) and its EN 10027-2 number, 3.2315. Nothing here is invented.
    {"names": ("almgsi1 f31", "almgsi 1 f31", "almgsi1", "almgsi 1", "almgsi-1 f31", "al mgsi 1",
               "en aw-6082 t6", "en aw-6082", "en aw 6082 t6", "en aw 6082", "6082 t6", "6082-t6", "6082",
               "aw-6082", "3.2315", "en 3.2315"),
     "family": "aluminium", "catalog": "en_aw_6082_t6", "grade": "AlMgSi1 F31 (EN AW-6082 T6)", "properties": None,
     "standard": "EN 573-3 (composition), EN 515 (temper F31 = T6), EN 755-2 (extruded properties)",
     "source": "AlMgSi1 is the EN AW-6082 alloy; temper F31 is the EN 515 name of T6",
     "rho_kg_m3": 2710.0,
     "rho_source": "catalog:Hydro EN AW-6082 extruded datasheet Rev.4 03/2023 p.2 (accessed 2026-12-19): "
                   "density 2.71 g/cm3, E 70 GPa (the 6061 row is not borrowed for it)",
     "e_mpa": 70000.0,
     "condition": "T6 (solution heat treated and artificially aged)",
     "strength_source": "standard:EN 755-2 minimums, Hydro Rev.4 03/2023 p.1: T6 open/hollow profile t<=5 mm "
                        "Rp0.2>=250 Rm>=290 MPa; 5<t<=25 mm Rp0.2>=260 Rm>=310 MPa"},
    {"names": ("s235jrg1", "s235jr", "s235j0", "s235", "1.0038"),
     "family": "steel", "grade": "S235JR / S235JRG1 (EN 10025-2)", "properties": "steel_s235",
     "standard": "EN 10025-2",
     "source": "EN 10025-2 S235JR; the G1 suffix adds a guaranteed Charpy impact test"},
    {"names": ("s355j0", "s355j2", "s355jr", "s355", "1.0553"),
     "family": "steel", "grade": "S355J0 (EN 10025-2)", "properties": None,
     "standard": "EN 10025-2",
     "source": "EN 10025-2 S355J0: minimum yield 355 MPa at 16 mm, no S235 number is used for it here"},
    {"names": ("inconel 718", "inconel718", "uns n07718", "n07718", "alloy 718", "gh4169"),
     "family": None, "grade": "Inconel 718 (UNS N07718)", "properties": None,
     "standard": "ASTM B637 / UNS N07718",
     "source": "Inconel 718 is the trade name of UNS N07718, a precipitation-hardened nickel alloy"},
    {"names": ("aluminium", "aluminum", "alumunium", "al 6061", "6061", "6061-t6", "al_6061_t6"),
     "family": "aluminium", "grade": "Aluminium 6061-T6", "properties": "al_6061_t6",
     "standard": "ASTM B221 / Shigley App. A-5 (typical)",
     "source": "the engine's aluminium row is 6061-T6"},
    # Generic stainless with no grade stated: family only, no density row (H1b - "stainless 304"
    # itself resolves to the X5CrNi18-10 row above, with its sourced density).
    {"names": ("stainless", "stainless steel", "baja stainless"),
     "family": "stainless", "grade": "Stainless 304", "properties": None,
     "standard": "AISI 304 / EN 1.4301",
     "source": "the engine's stainless row is AISI 304"},
    {"names": ("steel", "baja", "besi", "mild steel", "structural steel"),
     "family": "steel", "grade": "Structural steel S235 (EN 10025-2)", "properties": "steel_s235",
     "standard": "EN 10025-2",
     "source": "the engine's steel row is S235JR, and the answer says so"},
    {"names": ("titanium", "ti-6al-4v", "ti6al4v", "6al4v", "grade 5"),
     "family": "titanium", "grade": "Ti-6Al-4V", "properties": "ti_6al4v",
     "standard": "ASTM B348 (typical, annealed)",
     "source": "the engine's titanium row is Ti-6Al-4V annealed"},
    {"names": ("brass", "kuningan", "cw614n"),
     "family": "brass", "grade": "Brass CW614N", "properties": None,
     "standard": "EN 12164 (CW614N)",
     "source": "the Studio's brass row is CW614N"},
    # P9 of 14 Dec 2026: the grades Sesi 1 wrote that the table could not name. The designation and the standard
    # are the standard's; the density is the one its material group is listed with, and the source says which.
    # C45 is a ferritic-pearlitic carbon steel; CuSn8 (CW453K) is a phosphor bronze strip grade of EN 1652.
    {     "names": ("c45", "1.0503", "en 1.0503", "c45 steel", "45 steel", "steel 45", "c 45"),
     "family": "steel", "catalog": "c45", "grade": "C45 (1.0503)", "properties": None,
     "standard": "EN ISO 683-1 (steel, formerly EN 10083-2), EN 10027-2 (number 1.0503)",
     "source": "C45 is the EN 10027-1 name of 1.0503, the medium-carbon quench-and-temper steel also sold as 1045",
     "rho_kg_m3": 7850.0,
     "rho_source": "catalog:Siderticino C45 datasheet Table 5 (accessed 2026-12-19): density 7.85 g/cm3, "
                   "E 210 GPa indicative",
     "e_mpa": 210000.0,
     "condition": "not stated in the brief: +N and +QT differ, so no single yield is used until the condition is named",
     "strength_source": "standard:EN ISO 683-1 minimums (Siderticino C45 Tables 2-3, accessed 2026-12-19): "
                        "+N d<=16 Rp0.2>=340 Rm>=620 MPa; +QT d<=16 Rp0.2>=490 Rm700-850 MPa"},
    {"names": ("cusn8", "cw453k", "en cw453k", "cu sn8", "cusn 8", "bronze cusn8", "phosphor bronze"),
     "family": None, "catalog": "bronze_cusn8", "grade": "CuSn8 (CW453K)", "properties": None,
     "standard": "EN 1652 / EN 12163 (copper and copper alloys)",
     "source": "CuSn8 is the EN 1412 name of CW453K, the phosphor bronze of EN 1652; it is a bronze, so the brass "
               "row's density and strength are not borrowed for it",
     "rho_kg_m3": 8790.0,
     "rho_source": "catalog:Alumeco CuSn8/CW453K datasheet 02-04-2025 p.1 (accessed 2026-12-19): density 8.79 g/cm3, "
                   "E 109000 N/mm2",
     "e_mpa": 109000.0,
     "condition": "assumed R450 when the brief names no temper; confirm the temper",
     "strength_source": "standard:EN 12163 R450 (Alumeco 02-04-2025 p.1): Rm>=450 Rp0.2>=280 MPa"},
    # A word without a grade is a grade chosen as an approach, never presented as the engineer's word (P9).
    {"names": ("bronze", "perunggu"),
     "family": None, "catalog": "bronze_cusn8", "grade": "CuSn8 (CW453K)", "properties": None,
     "standard": "EN 1652 / EN 12163 (copper and copper alloys)",
     "source": "the brief says bronze without a grade; CuSn8 (CW453K) is the bronze of EN 1652 in this table",
     "rho_kg_m3": 8790.0,
     "rho_source": "catalog:Alumeco CuSn8/CW453K datasheet 02-04-2025 p.1 (accessed 2026-12-19): density 8.79 g/cm3, "
                   "E 109000 N/mm2",
     "e_mpa": 109000.0,
     "condition": "assumed grade CuSn8 and temper R450; confirm the grade and temper",
     "strength_source": "standard:EN 12163 R450 (Alumeco 02-04-2025 p.1): Rm>=450 Rp0.2>=280 MPa",
     "assumed": True,
     "assumed_why": "the brief says 'bronze' without a grade; CuSn8 (CW453K) of EN 1652 is used as the nearest "
                    "grade in the table, so confirm the grade"},
    {"names": ("steel plate", "pelat baja", "plat baja", "plate steel"),
     "family": "steel", "grade": "Structural steel S235JR / S235JRG1 (EN 10025-2)", "properties": "steel_s235",
     "standard": "EN 10025-2",
     "source": "the brief says steel plate without a grade; S235JR of EN 10025-2 is the structural plate steel of "
               "this table",
     "assumed": True,
     "assumed_why": "the brief says 'steel plate' without a grade; S235JR (EN 10025-2) is used as the nearest "
                    "plate steel in the table, so confirm the grade"},
    {"names": ("nylon", "pa66", "pa12", "nylon pa66", "nylon pa12"),
     "family": "nylon", "grade": "Nylon PA66 (dry)", "properties": "nylon_pa66",
     "standard": "supplier datasheets (typical, dry as moulded)",
     "source": "the engine's nylon row is PA66 dry"},
    {"names": ("pla",), "family": "pla", "grade": "PLA (3D printed, 100 % infill)", "properties": "pla",
     "standard": "typical filament datasheet",
     "source": "the engine's PLA row is printed at 100 % infill"},
    {"names": ("abs",), "family": "abs", "grade": "ABS (FDM, 100 % infill)", "properties": None,
     "standard": "typical filament datasheet",
     "source": "the Studio's ABS row is FDM at 100 % infill"},
)
_INDEX = {n: row for row in _ROWS for n in row["names"]}
# Longest names first, so "stainless steel" wins over "steel" and "42CrMo4" over "4".
_BY_LENGTH = sorted(_INDEX, key=len, reverse=True)


def _norm(name: str) -> str:
    text = re.sub(r"\s+", " ", str(name or "").strip().lower())
    return text.replace("_", " ")


def _density_of(row: dict) -> tuple:
    """(density kg/m3, its source) for a table row: the engine row when this grade really has one, else the row's
    own sourced density. Never another grade's row (P9 of 14 Dec 2026)."""
    key = row.get("properties")
    if key:
        try:
            from ai import engineer
            got = engineer.MATERIALS[key]
            return float(got["rho_kg_m3"]), str(got.get("source") or "")[:300]
        except Exception:
            pass
    if row.get("rho_kg_m3"):
        return float(row["rho_kg_m3"]), str(row.get("rho_source") or "")[:300]
    return None, None


def resolve(name: str) -> dict:
    """One material name -> its designation and source, or an honest unknown.

    -> {name, known, family, grade, standard, source, properties, density_kg_m3, density_source, assumed, assumed_why}
    `known: False` means IDRIS cannot name it: nothing is substituted, and `properties` is None.
    `assumed: True` means the brief named no grade and this row is the nearest one: the label is `assumed`, and
    `assumed_why` says which word was read and which grade was used for it.
    """
    raw = str(name or "").strip()
    row = _INDEX.get(_norm(raw))
    if row is None:
        return {"name": raw[:60], "known": False, "family": None, "catalog": None, "grade": raw[:60] or None,
                "e_mpa": None, "condition": None, "strength_source": None,
                "standard": None, "source": None, "properties": None,
                "density_kg_m3": None, "density_source": None, "assumed": False, "assumed_why": None,
                "why": "this material is not in the IDRIS table, so no density, strength or family is assumed"}
    short = str(row["grade"]).split(" (")[0]      # the designation without its equivalents, for a compact label
    rho, rho_src = _density_of(row)
    return {"name": short[:60], "known": True, "family": row["family"], "catalog": row.get("catalog"),
            "e_mpa": row.get("e_mpa"), "condition": row.get("condition"),
            "strength_source": row.get("strength_source"), "grade": row["grade"],
            "standard": row["standard"], "source": row["source"], "properties": row["properties"],
            "density_kg_m3": rho, "density_source": rho_src,
            "assumed": bool(row.get("assumed")), "assumed_why": row.get("assumed_why"),
            "assumed_source": row.get("rho_source") if row.get("assumed") else None}


def from_text(text: str) -> dict | None:
    """The material a sentence names, if it names one. -> resolve() of it, or None."""
    low = _norm(text)
    if not low:
        return None
    for alias in _BY_LENGTH:
        if len(alias) < 3:
            continue
        if re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", low):
            return resolve(alias)
    return None


def text_of(text: str) -> str | None:
    """The exact words of the material designation in a sentence (keeps the engineer's spelling), or None."""
    src = str(text or "")
    if not src.strip():
        return None
    for alias in _BY_LENGTH:
        if len(alias) < 3:
            continue
        parts = [re.escape(p) for p in alias.split()]
        pat = r"(?<![A-Za-z0-9])" + r"\s+".join(parts) + r"(?![A-Za-z0-9])"
        hit = re.search(pat, src, re.IGNORECASE)
        if hit:
            return hit.group(0).strip()
    return None


# Material named after a common word. This is how an unknown grade reaches validate() without a word list of every
# material on earth: "bracket dari vibranium", "material Hastelloy X", "in PEEK GF30". A candidate that is an
# alias in the table above is read by from_text(), not here.
# G1: "in"/"from"/"dari" also introduce places and shapes ("a hole in the middle",
# "bracket from the drawing"), so shape/feature nouns after a trigger are never a
# material, and an explicit "material"/"bahan" statement decides over a later
# "from"/"dari": "bracket from the drawing, material unobtainium" is unobtainium.
_MATERIAL_STRONG = re.compile(r"\b(?P<trig>material(?:\s+is)?|bahan|made\s+of|made\s+from|terbuat\s+dari|dari|from)\b\s*[:=]?\s*", re.IGNORECASE)
_MATERIAL_WEAK = re.compile(r"\bin\b\s*[:=]?\s*", re.IGNORECASE)
_MATERIAL_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+/-]*")
# Words that follow a trigger but are not a material name (articles, units, process words, verbs).
_MATERIAL_STOP = {
    "a", "an", "the", "this", "that", "these", "those", "is", "are", "be", "been", "of", "for", "with",
    "and", "or", "to", "by", "on", "at", "as", "from", "using", "use", "ini", "itu", "yang", "dan", "atau",
    "untuk", "dengan", "di", "ke", "mm", "cm", "m", "s", "kg", "g", "3d", "2d", "cnc", "fdm", "cad", "part",
    "parts", "benda", "bagian", "desain", "design", "model", "tolong", "please", "buat", "buatkan", "bikin",
    "make", "create", "material", "bahan", "dari", "in", "made", "other", "each",
    "short", "long",
}
_SHAPE_STOP = {
    "middle", "end", "corner", "corners", "hole", "holes", "housing", "plate", "pelat", "drawing",
    "side", "top", "bottom", "center", "centre", "tengah", "sisi", "ujung", "edge", "face",
    "surface", "front", "back", "left", "right", "inside", "outside", "wall", "base", "flange",
    "bracket", "shaft", "mount", "cover", "lid", "box", "block", "bar", "rod", "tube",
    "pipe", "ring", "disc", "disk", "gear", "pin", "sudut", "lubang", "permukaan", "dinding",
    "alas", "poros", "gambar", "datum", "edges", "leg", "legs", "angle", "right-angle",
    "pendek", "panjang", "lainnya", "indonesian", "english", "bahasa",
}


def _material_candidate(src: str, start: int) -> str | None:
    """Material words starting at ``start``, or None for a known grade or a shape noun.

    G1: a shape/feature noun first ("dari pelat", "from the drawing") names no
    material at all, while a stop word first ("from the unobtainium") is skipped.
    """
    tail = re.split(r"[,.;:!?()\[\]\n]", src[start:], 1)[0]
    words = []
    for word in _MATERIAL_WORD.findall(tail):
        low = word.lower().strip("-/")
        if (not low or low in _MATERIAL_STOP or low in _SHAPE_STOP or low.isdigit()
                or re.fullmatch(r"\d+(?:\.\d+)?", low)):
            if words and (low.isdigit() or re.fullmatch(r"\d+(?:\.\d+)?", low)) \
                    and from_text(" ".join(words + [word])) is not None:
                words.append(word)   # H1: grade number of a known alias, e.g. Inconel 718
                break
            if words:
                break
            if low in _SHAPE_STOP:
                return None
            continue
        words.append(word)
        if len(words) >= 4:
            break
    candidate = " ".join(words).strip(" -/.")[:80]
    if len(candidate) < 2 or from_text(candidate) is not None:
        return None
    return candidate


def unknown_from_text(text: str) -> str | None:
    """The material words after a material trigger that are not an alias in the table, or None.

    Keeps the engineer's own spelling. Used for an unlisted material that has no row: the caller says so instead of
    borrowing a family density or secretly using the raw material the AI guessed.

    G1: strong triggers (material/bahan/made of/made from/terbuat dari/dari/from)
    are read first, and an explicit material/bahan statement decides, so a known
    grade there returns None with no fallback to a later from/dari. Weak "in" is
    read last and only before a word with a digit or a capital, so "a hole in the
    middle" never makes "middle" a material, while "housing in Hastelloy X" does.
    """
    src = str(text or "")
    if not src.strip():
        return None
    strong = list(_MATERIAL_STRONG.finditer(src))
    explicit = [hit for hit in strong if hit.group("trig").lower().startswith(("material", "bahan"))]
    if explicit:
        for hit in explicit:
            candidate = _material_candidate(src, hit.end())
            if candidate:
                return candidate
        return None
    for hit in strong:
        candidate = _material_candidate(src, hit.end())
        if candidate:
            return candidate
    for hit in _MATERIAL_WEAK.finditer(src):
        tail = re.split(r"[,.;:!?()\[\]\n]", src[hit.end():], 1)[0]
        first = _MATERIAL_WORD.search(tail)
        if first is None:
            continue
        word = first.group(0)
        if word.lower().strip("-/") in _MATERIAL_STOP or word.lower().strip("-/") in _SHAPE_STOP:
            continue
        if not any(ch.isdigit() or ch.isupper() for ch in word):
            continue
        candidate = _material_candidate(src, hit.end())
        if candidate:
            return candidate
    return None


def properties(name_or_resolved) -> dict | None:
    """The exact engine row for this material, or None. Never another grade's row."""
    got = name_or_resolved if isinstance(name_or_resolved, dict) else resolve(name_or_resolved)
    key = got.get("properties") if got.get("known") else None
    if not key:
        return None
    try:
        from ai import engineer
        row = dict(engineer.MATERIALS[key])
    except Exception:
        return None
    row["key"] = key
    row["source_of_row"] = str(row.get("source") or "")[:300]
    return row


def density_kg_m3(name_or_resolved) -> float | None:
    """Density only from a sourced row (the engine's exact row, or a row's own sourced density). An unknown
    material gets None, never a family guess."""
    got = name_or_resolved if isinstance(name_or_resolved, dict) else resolve(name_or_resolved)
    if not got.get("known"):
        return None
    rho = got.get("density_kg_m3")
    if rho is not None:
        return float(rho)
    return _density_of(_INDEX.get(_norm(str(got.get("name") or "")), {}))[0]


def summary(name: str) -> dict:
    """What a report shows about the material: its designation, its source, its density and whether it is known."""
    got = resolve(name)
    return {"material": got["name"], "known": got["known"], "grade": got.get("grade"),
            "standard": got.get("standard"), "source": got.get("source"),
            "density_kg_m3": density_kg_m3(got), "density_source": got.get("density_source"),
            "assumed": got.get("assumed"), "assumed_why": got.get("assumed_why"),
            "note": got.get("why") or got.get("assumed_why") or got.get("source")}
