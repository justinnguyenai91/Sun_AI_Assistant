# -*- coding: utf-8 -*-
"""Chart spec builder: pick the chart type, x axis and value columns from a
result table. Moved here from app/app.py (C2, GS E64) so it stays importable
without the app's heavy deps; app.py re-exports _build_chart_spec."""
import re

from app.planner import time_expressions as _te
from app.planner.chi_so import so as _so_chung


# Chart type words, read only to pick the chart type when the LLM gave none (1B.5: routing is the LLM's).
_CHART_TYPES = [
    ("line", r"(\u0111\u01b0\u1eddng|duong|line\s*chart|xu\s*h\u01b0\u1edbng|xu\s*huong|trend)"),
    ("pie", r"(tr\u00f2n|tron|pie|ph\u1ea7n\s*tr\u0103m\s*c\u01a1\s*c\u1ea5u)"),
    ("bar", r"(c\u1ed9t|cot|bar|column)"),
]
# Cot dung lam truc ngang, theo do uu tien.
_CHART_X_CANDIDATES = ("lineCode", "line", "lineName", "month", "date", "week",
                       "model", "shift", "equipment", "process", "symptom", "partner")
# Cot khong bao gio dung lam gia tri cot (ma/dem ky thuat).
_CHART_Y_SKIP = {"orderCount", "version", "work_days", "so_dong", "loss_count",
                 "productionStatusCount", "processTypeCount",
                 # Tact time tinh bang GIAY, ve chung truc voi san luong (cai) thi
                 # cot san luong bi dim xuong gan nhu bang 0.
                 "avgTactTime", "tactTime", "ideal_minutes"}


def _chart_num(v):
    # B65-2: cung luat doc so voi _num / columns / chi_ra_top (chi_so.so) — "95,5" la 95.5, khong phai 955
    return _so_chung(v)


# C2 (GS E64): chart types the data itself picks when the user named none.
_CHART_TIME_X = ("date", "month", "week")


def _default_chart_type(x, value_type):
    """Pick a chart type from the data: a time axis is a line, a share is a
    pie, a group comparison is bars. Only called for ctype 'default'."""
    if x in _CHART_TIME_X:
        return "line"
    if value_type == "percent":
        return "pie"
    return "bar"


def _build_chart_spec(rows: list, text: str, ctype: str | None = None) -> dict | None:
    """Chon kieu bieu do, truc ngang va cac cot gia tri tu chinh bang du lieu. ctype: the LLM's chart type (1B.5)."""
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        return None
    cols = []
    for r in rows:
        if isinstance(r, dict):
            for k in r.keys():
                if k not in cols:
                    cols.append(k)

    if ctype in ("bar", "line", "pie"):
        _types = ()
    elif ctype == "default":
        # C2 (GS E64): the user asked for a chart without naming a type; the
        # type is picked from the data below, never guessed from the text.
        _types = ()
        ctype = None
    else:
        ctype, _types = "bar", _CHART_TYPES
    for name, pat in _types:
        if re.search(pat, str(text or ""), re.IGNORECASE):
            ctype = name
            break

    # Nguoi dung neu ro chieu ("theo thang") thi uu tien chieu do.
    # Time dimensions come from the central time reader (B64-0: no local
    # time regex in this file); the other dimensions are matched here.
    x = None
    want = None
    want_at = None
    for _e in _te.hieu_thoi_gian(str(text or "")):
        if _e.get("loai") == "chia_nhom" and _e.get("key") in ("month", "day"):
            want = "month" if _e["key"] == "month" else "date"
            _span = _e.get("span")
            want_at = _span[0] if _span else 0
            break
    m = re.search(r"theo\s+(line|d\u00e2y\s*chuy\u1ec1n|model|ca|m\u00e1y|may)", str(text or ""), re.IGNORECASE)
    if m and (want_at is None or m.start() < want_at):
        want = {"line": "lineCode", "dây chuyền": "lineCode", "model": "model",
                "ca": "shift", "máy": "equipment", "may": "equipment"}.get(m.group(1).lower())
    if want:
        for c in ([want, "line", "lineName"] if want else []):
            if c and c in cols:
                x = c
                break
    if not x:
        x = next((c for c in _CHART_X_CANDIDATES if c in cols), None)
    if not x:
        return None

    qty_cols, pct_cols = [], []
    for c in cols:
        if c == x or c in _CHART_Y_SKIP or c in ("lineName", "factoryCode", "factory_code"):
            continue
        vals = [r.get(c) for r in rows if isinstance(r, dict)]
        if not any(_chart_num(v) is not None for v in vals):
            continue
        is_pct = ("%" in c or c.lower().endswith("_pct") or c.lower().endswith("percent")
                  or any(isinstance(v, str) and v.strip().endswith("%") for v in vals))
        (pct_cols if is_pct else qty_cols).append(c)
    # KHONG tron don vi tren cung mot truc: "Ty le dat" (%) ve chung voi san
    # luong (hang chuc nghin cai) thi cot % bi di sat 0, nhin nhu khong co.
    # Nguoi dung noi toi ty le / % / OEE thi ve cot %, con lai ve so luong.
    wants_pct = bool(re.search(r"(t[ỷy]\s*l[ệe]|%|oee|\boa\b|\bop\b|\boq\b|ph[ầa]n\s*tr[ăa]m|percent|rate)",
                               str(text or ""), re.IGNORECASE))
    ys = (pct_cols or qty_cols) if wants_pct else (qty_cols or pct_cols)
    value_type = "percent" if ys and ys is pct_cols else "number"
    if not ys:
        return None
    if ctype is None:  # C2 (GS E64): no type named -> pick from the data.
        ctype = _default_chart_type(x, value_type)
    # Bieu do tron chi doc duoc mot chuoi gia tri.
    if ctype == "pie":
        ys = ys[:1]
    else:
        ys = ys[:4]
    return {"type": ctype, "x": x, "y": ys, "value_type": value_type}
