"""TEN COT CHUAN cho moi bang Sun tra ra.

Truoc day cung mot y nghia co nhieu ten tuy nguon va tuy ngon ngu:
  - line: "lineCode" (san xuat, lich) / "line" (OEE, loss time) / "line_code"
  - ty le dat: "Tỷ lệ đạt" (giao dien vi) / "Achievement %" (giao dien en), gia tri chuoi "95.2%"
Client (FE Sun, FE MES, file CSV, cau hoi tiep noi) phai doan ten cot -> de sai.

Quy uoc: KHOA du lieu la ten ky thuat co dinh, khong doi theo ngon ngu, gia tri
so; NHAN hien thi nam o response_blocks (_LABELS_VI / _LABELS_EN).
Chuan hoa MOT lan o dau ra (app.py), sau khi planner xong.

Kiem thu: python tests/test_columns.py
"""
from __future__ import annotations

from typing import Any, Dict

from app.planner.chi_so import so as _so_chung

# ten cu -> ten chuan. Chi doi khi dong CHUA co ten chuan (khong ghi de).
ALIASES: Dict[str, str] = {
    "line": "lineCode",
    "line_code": "lineCode",
    "Tỷ lệ đạt": "plan_attainment_percent",
    "Achievement %": "plan_attainment_percent",
    "Lỗi %": "defect_percent",
    "Defect %": "defect_percent",
    "Chất lượng %": "yield_percent",
    "Yield %": "yield_percent",
    # OEE ghep vao bang san xuat (planner) vs bang OEE rieng (oee_service)
    "OA %": "oa_pct",
    "OP %": "op_pct",
    "OQ %": "oq_pct",
    "OEE %": "oee_pct",
}


def nhan(khoa: str, locale: Any = "vi") -> str:
    """Nhan hien thi cua khoa cot theo ngon ngu nguoi hoi."""
    from app.response_blocks import column_label  # tre: response_blocks -> ktl -> (goi) columns
    return column_label(khoa, locale)


def _num(v: Any) -> Any:
    """'95.2%' -> 95.2; so giu nguyen; con lai giu nguyen."""
    if isinstance(v, str):
        # B65-2: cung luat doc so voi moi duong (chi_so.so) — truoc day bo moi dau phay nen "95,5%" thanh 955.
        # Doc khong chac ("1.234,5,6", "nan", "N/A") -> giu chuoi goc nhu cu, khong doan.
        f = _so_chung(v)
        return v if f is None else f
    return v


def standardize(rows: Any) -> Any:
    """Doi ten cot ve ten chuan, tai cho. Tra lai chinh rows."""
    if not isinstance(rows, list):
        return rows
    for r in rows:
        if not isinstance(r, dict) or not any(k in r for k in ALIASES):
            continue
        items = list(r.items())
        r.clear()
        for k, v in items:
            new = ALIASES.get(k)
            if new is None:                      # cot goc luon thang cot bi dat ten cu
                if k not in r or v not in (None, ""):
                    r[k] = v
                continue
            # "line" cua OEE doi khi la object {"code":...}
            if new == "lineCode" and isinstance(v, dict):
                v = v.get("code") or v.get("name")
            if new.endswith(("_percent", "_pct")):
                v = _num(v)
            if new not in r or r[new] in (None, ""):
                r[new] = v
    return rows
