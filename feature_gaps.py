"""Which Studio features are still missing, counted from the parts that had to be made with code.

Part 2b of the 6 Dec 2026 order: every code part names the feature the feature tree lacks, and the count is kept in
`docs/fitur-studio-yang-kurang.md` so the next Studio feature is chosen from real need, not from a wish list.

The markdown table between the two markers is rewritten from the sidecar JSON on every record; the rest of the
document is left alone. Two parts with the same missing feature add to one row.
"""
from __future__ import annotations

import json
import pathlib
import re
from datetime import date

DOC = pathlib.Path(__file__).resolve().parent / "docs" / "fitur-studio-yang-kurang.md"
DATA = pathlib.Path(__file__).resolve().parent / "docs" / "fitur-studio-yang-kurang.json"
BEGIN = "<!-- gap-table:begin -->"
END = "<!-- gap-table:end -->"


def load() -> dict:
    try:
        got = json.loads(DATA.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except Exception:
        return {}


def _table(rows: dict) -> str:
    out = ["| missing feature | times seen | where it came from | last seen |",
           "|---|---|---|---|"]
    for name, row in sorted(rows.items(), key=lambda kv: (-int(kv[1].get("count") or 0), kv[0])):
        examples = [str(e) for e in (row.get("examples") or []) if str(e).strip()]
        example = "; ".join(examples[:3]) or str(row.get("example") or "")
        example = example.replace("|", "/")[:160]
        where = str(row.get("part") or row.get("source") or "").replace("|", "/")[:80]
        out.append(f"| {name.replace('|', '/')[:80]} | {int(row.get('count') or 0)} | "
                   f"{example or where} | {row.get('last_seen') or ''} |")
    return "\n".join(out)


def render(rows: dict | None = None) -> str:
    """The document with its table rewritten. Missing document is created with the markers and the table."""
    rows = load() if rows is None else rows
    table = _table(rows)
    if DOC.exists():
        text = DOC.read_text(encoding="utf-8")
    else:
        text = ("# Fitur Studio yang belum ada\n\n"
                "Dicatat dari part yang harus dibuat dengan kode (perintah 6 Des 2026, Bagian 2b). Angka di tabel "
                "adalah berapa kali fitur itu benar-benar dibutuhkan, bukan perkiraan.\n\n"
                f"{BEGIN}\n{END}\n")
    if BEGIN in text and END in text:
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), f"{BEGIN}\n{table}\n{END}", text, flags=re.S)
    else:
        text += f"\n{BEGIN}\n{table}\n{END}\n"
    DOC.write_text(text, encoding="utf-8")
    return text


def record(name: str, *, example: str = "", part: str = "", source: str = "code part",
           today: str | None = None) -> dict:
    """Count one missing feature. -> {name, count, rows}. The table is rewritten at the same time."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("a missing feature needs a name")
    rows = load()
    row = rows.get(name) or {"count": 0, "examples": []}
    row["count"] = int(row.get("count") or 0) + 1
    if example and example not in row.setdefault("examples", []):
        row["examples"] = (row["examples"] + [example])[:8]
    row["example"] = example or row.get("example") or (row["examples"][-1] if row.get("examples") else "")
    row["part"] = part or row.get("part") or ""
    row["source"] = source
    row["last_seen"] = today or date.today().isoformat()
    rows[name] = row
    DATA.write_text(json.dumps(rows, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    render(rows)
    return {"name": name, "count": row["count"], "rows": len(rows)}


def record_answer(answer: dict, *, part: str = "", today: str | None = None) -> list[dict]:
    """Record every missing feature a code answer named (its `missing_features`), one row each."""
    out = []
    for row in (answer or {}).get("missing_features") or []:
        if isinstance(row, dict):
            name = str(row.get("name") or row.get("feature") or "").strip()
            example = str(row.get("example") or "")
        else:
            name, example = str(row).strip(), ""
        if name:
            out.append(record(name, example=example, part=part, today=today))
    return out
