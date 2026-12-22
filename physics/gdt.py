"""IDRIS Datum (#12, 22 Dec 2026): geometrical tolerances (ISO 1101) for the gearbox drawings, each with its basis.

Datums:
  housing   A = back joint face (flat 0.05), B = axis of the input/output bore (axis A of the layout)
  shafts    A, B = the two bearing seats; A-B = their common axis

Values and where they come from:
  * Shaft bearing seats, Normal tolerance class bearings (SKF Rolling bearings catalogue, "Tolerances for bearing
    seats and abutments", table of geometrical tolerances): total radial runout of the seat t3 = IT5/2, total axial
    runout of the abutment t4 = IT5, IT values from ISO 286-1 (physics/iso286.py).
  * Housing: parallelism of the intermediate-shaft bore axis to datum B, from the gear axis-parallelism limits of
    ISO/TR 10064-3:1996: f_Sigma_beta = 0.5 (L / b) F_beta (out of plane), f_Sigma_delta = 2 f_Sigma_beta (in plane),
    L = bearing span, b = face width; F_beta (helix total deviation) from ISO 1328-1:1995:
    F_beta = 2^(0.5 (Q - 5)) (0.1 sqrt(d) + 0.63 sqrt(b) + 4.2) um, Q = ISO accuracy grade (engineer's, or 6 assumed).
  * Joint face flatness 0.05 mm: the value the sealing check already uses (unchanged).
Outside the ISO 286 table (above 120 mm in physics/iso286.py) the runout is not given (not_checked), not guessed.
"""
import math

from . import iso286

SKF_SOURCE = ("SKF Rolling bearings catalogue, geometrical tolerances for bearing seats (Normal tolerance class): "
              "total radial runout IT5/2, total axial runout of the abutment IT5")
AXIS_SOURCE = ("ISO/TR 10064-3:1996 axis parallelism f_Sigma_beta = 0.5 (L/b) F_beta, f_Sigma_delta = 2 f_Sigma_beta; "
               "F_beta from ISO 1328-1:1995")
SYM = {"flatness": "\u23E5", "parallelism": "\u2225", "total_runout": "\u2330", "perpendicularity": "\u27C2"}


def it_um(d_mm: float, grade: int):
    """ISO 286-1 IT value in um, or None outside physics/iso286.py's table."""
    if grade not in iso286.IT or d_mm <= 0 or d_mm > iso286.RANGES[-1]:
        return None
    for i, up in enumerate(iso286.RANGES):
        if d_mm <= up:
            return iso286.IT[grade][i]
    return None


def shaft_seat(d_mm: float) -> dict:
    it5 = it_um(d_mm, 5)
    if it5 is None:
        return {"d_mm": d_mm, "status": "not_checked",
                "reason": f"Ø{d_mm:g} is outside the ISO 286 table held by IDRIS (up to 120 mm)"}
    return {"d_mm": d_mm, "status": "given", "seat_total_runout_mm": round(it5 / 2 / 1000, 4),
            "abutment_axial_runout_mm": round(it5 / 1000, 4), "it5_um": it5, "source": SKF_SOURCE}


def f_beta_um(d_mm: float, b_mm: float, q: int) -> float:
    return 2 ** (0.5 * (q - 5)) * (0.1 * math.sqrt(d_mm) + 0.63 * math.sqrt(b_mm) + 4.2)


def axis_parallelism(d_mm: float, b_mm: float, span_mm: float, q: int = 6) -> dict:
    fb = f_beta_um(d_mm, b_mm, q)
    f_beta_sigma = 0.5 * (span_mm / b_mm) * fb
    return {"F_beta_um": round(fb, 2), "f_sigma_beta_mm": round(f_beta_sigma / 1000, 4),
            "f_sigma_delta_mm": round(2 * f_beta_sigma / 1000, 4), "span_mm": span_mm, "face_width_mm": b_mm,
            "gear_d_mm": d_mm, "iso_grade": q, "source": AXIS_SOURCE}


def gearbox_tolerances(plan: dict, design: dict | None = None, iso_grade: int | None = None) -> dict:
    """The GD&T table of a 2-stage gearbox: shaft seats from the shaft plan, axis parallelism from the design."""
    shafts = []
    for ps in plan.get("shafts", []):
        seats = []
        for b in ps.get("bearings", []):
            d = float(b.get("d") or ps.get("seat_mm") or 0)
            if d > 0:
                seats.append({"bearing": b.get("designation"), "z_mm": b.get("z"), **shaft_seat(d)})
        shafts.append({"shaft": ps.get("name"), "seats": seats})
    out = {"datums": {"housing": {"A": "back joint face", "B": "axis of the input/output bore"},
                      "shafts": {"A-B": "common axis of the two bearing seats"}},
           "shafts": shafts, "joint_face_flatness_mm": 0.05, "assumptions": []}
    q = iso_grade
    if q is None:
        q = 6
        out["assumptions"].append("ISO 1328-1 accuracy grade 6 (ground gears) assumed for the axis parallelism")
    if design and len(plan.get("shafts", [])) >= 2:
        inter = plan["shafts"][1]
        zs = [float(b["z"]) for b in inter.get("bearings", []) if b.get("z") is not None]
        if len(zs) >= 2:
            span = max(zs) - min(zs)
            d = float(design["module_mm"]) * float(design["gear_teeth"])
            out["axis_parallelism"] = axis_parallelism(d, float(design["face_width_mm"]), span, q)
    if "axis_parallelism" not in out:
        out["axis_parallelism"] = {"status": "not_checked", "reason": "no gear design or bearing span given"}
    return out


def frame(sheet, x, y, symbol: str, value_mm: float, datums: str = "", h: float = 5.0):
    """Draw an ISO 1101 feature control frame at (x, y) (top-left) on a physics.drawing.Sheet."""
    cells = [SYM.get(symbol, symbol), f"{value_mm:g}"] + ([datums] if datums else [])
    widths = [7.0] + [max(10.0, 2.1 * len(c) + 4) for c in cells[1:]]
    cx = x
    for c, w in zip(cells, widths):
        sheet.body.append(f'<rect x="{cx:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="none" '
                          f'stroke="#1b1f24" stroke-width="0.3"/>')
        sheet.text(cx + w / 2, y + h * 0.72, c, 3.0, "#1b1f24", "middle")
        cx += w
    return cx


def datum(sheet, x, y, letter: str):
    """A datum feature symbol: a filled triangle on the feature and the letter in a square."""
    sheet.body.append(f'<path d="M{x - 2:.2f},{y:.2f} L{x + 2:.2f},{y:.2f} L{x:.2f},{y - 3:.2f} Z" fill="#1b1f24"/>')
    sheet.line(x, y - 3, x, y - 7)
    sheet.body.append(f'<rect x="{x - 3:.2f}" y="{y - 13:.2f}" width="6" height="6" fill="none" stroke="#1b1f24" '
                      f'stroke-width="0.3"/>')
    sheet.text(x, y - 8.6, letter, 3.2, "#1b1f24", "middle")
