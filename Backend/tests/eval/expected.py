# -*- coding: utf-8 -*-
"""Tinh DAP AN CHUAN tu du lieu MES tho da ghi lai.

Nguyen tac: KHONG import bat ky module nao cua Sun. Neu lay chinh Sun tinh dap
an thi Sun luon dung 100% va bo eval vo nghia. Moi cong thuc o day duoc viet
lai doc lap tu tai lieu API (docs/api-mes-da-cung-cap.md).
"""
from __future__ import annotations

import gzip
import json
import os
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR = os.path.join(HERE, "snapshots")

_INDEX: Dict[str, List[dict]] = {}


def _index(factory: str) -> List[dict]:
    """Doc toan bo ban ghi cua mot nha may (co nho dem trong phien)."""
    if factory in _INDEX:
        return _INDEX[factory]
    out = []
    d = os.path.join(SNAP_DIR, factory)
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if not name.endswith(".json.gz"):
                continue
            with gzip.open(os.path.join(d, name), "rt", encoding="utf-8") as f:
                out.append(json.load(f))
    _INDEX[factory] = out
    return out


def _content(rec: dict) -> List[dict]:
    try:
        d = json.loads(rec["body"])
    except Exception:
        return []
    data = d.get("data", d) if isinstance(d, dict) else d
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        c = data.get("content")
        if isinstance(c, list):
            return [r for r in c if isinstance(r, dict)]
        return [data]
    return []


def _row_id(r: dict) -> str:
    """Dinh danh mot ban ghi MES de bo trung."""
    for k in ("factoryPk", "pk", "id"):
        v = r.get(k)
        if isinstance(v, str) and v:
            return k + ":" + v
        if isinstance(v, dict) and v.get("id") is not None:
            return k + ":" + str(v.get("factoryCode")) + "-" + str(v.get("id"))
    return json.dumps(r, sort_keys=True, ensure_ascii=False)[:400]


def rows(factory: str, path_ends: str, must: Dict[str, str] | None = None) -> List[dict]:
    """Gop moi ban ghi khop duong dan + tham so, BO TRUNG.

    Cung mot cau hoi co the duoc ghi nhieu lan voi tham so hoi khac nhau
    (vd co them linePks). Gop thang vao nhau se cong doi so lieu — da dinh
    mot lan: dap an ra gap doi thuc te.
    """
    must = must or {}
    out: List[dict] = []
    seen = set()
    for rec in _index(factory):
        if not str(rec.get("path", "")).endswith(path_ends):
            continue
        params = {k: str(v) for k, v in (rec.get("params") or [])}
        if any(params.get(k) != str(v) for k, v in must.items()):
            continue
        for r in _content(rec):
            rid = _row_id(r)
            if rid in seen:
                continue
            seen.add(rid)
            out.append(r)
    return out


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _code(o: Any) -> str:
    return str((o or {}).get("code") or "") if isinstance(o, dict) else ""


def _name(o: Any) -> str:
    return str((o or {}).get("name") or "") if isinstance(o, dict) else ""


def _in_range(d: Any, d_from: str, d_to: str) -> bool:
    s = str(d or "")[:10]
    return bool(s) and d_from <= s <= d_to


# ----------------------------------------------------------------- san xuat
def _po_rows(factory: str, d_from: str, d_to: str) -> List[dict]:
    raw = rows(factory, "/productionOrder/search", {"from": d_from, "to": d_to})
    return [r for r in raw if _in_range(r.get("planDate"), d_from, d_to)]


def prod_by_line(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    """Ke hoach / thuc te / loi, gom theo line (tu lenh san xuat)."""
    out: Dict[str, Dict[str, float]] = {}
    for r in _po_rows(factory, d_from, d_to):
        k = _code(r.get("line"))
        if not k:
            continue
        g = out.setdefault(k, {"plan": 0.0, "actual": 0.0, "defect": 0.0})
        g["plan"] += _f(r.get("planQty"))
        g["actual"] += _f(r.get("actualQty"))
        g["defect"] += _f(r.get("defectQty"))
    for k, g in out.items():
        g["achievement_pct"] = round(g["actual"] / g["plan"] * 100, 2) if g["plan"] else 0.0
    return out


def prod_by_model(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for r in _po_rows(factory, d_from, d_to):
        m = (r.get("modelId") or {}).get("parentCode") or {}
        k = _code(m)
        if not k:
            continue
        g = out.setdefault(k, {"plan": 0.0, "actual": 0.0, "defect": 0.0})
        g["plan"] += _f(r.get("planQty"))
        g["actual"] += _f(r.get("actualQty"))
        g["defect"] += _f(r.get("defectQty"))
    return out


def prod_by_month(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    """Ke hoach / thuc te / loi theo thang 'YYYY-MM' (B53a: chuoi "so T7/T8 -> giam bao nhieu?").
    Thang lay tu planDate cua lenh, khong tu tham so goi: mot lan goi 07-01..08-31 phai tach dung hai thang.
    Chenh lech giua hai thang = hieu hai dong nay -> kiem duoc ca so "giam bao nhieu" ma khong can cot rieng."""
    out: Dict[str, Dict[str, float]] = {}
    for r in _po_rows(factory, d_from, d_to):
        k = str(r.get("planDate") or "")[:7]
        if len(k) != 7:
            continue
        g = out.setdefault(k, {"plan": 0.0, "actual": 0.0, "defect": 0.0})
        g["plan"] += _f(r.get("planQty"))
        g["actual"] += _f(r.get("actualQty"))
        g["defect"] += _f(r.get("defectQty"))
    return out


def prod_drop_by_line(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    """Thuc te thang dau ky tru thang cuoi ky, theo line (B53a: "line nao giam nhieu nhat?").
    Thang dau / cuoi lay tu tham so ky chu khong tu du lieu: line khong chay thang cuoi phai tinh la giam het."""
    m_first, m_last = d_from[:7], d_to[:7]
    out: Dict[str, Dict[str, float]] = {}
    for r in _po_rows(factory, d_from, d_to):
        k = _code(r.get("line"))
        m = str(r.get("planDate") or "")[:7]
        if not k or m not in (m_first, m_last):
            continue
        g = out.setdefault(k, {"first": 0.0, "last": 0.0})
        g["first" if m == m_first else "last"] += _f(r.get("actualQty"))
    for g in out.values():
        # Ky nam gon trong 1 thang: khong co "dau ky -> cuoi ky" de so, khong duoc coi ca san luong la muc giam
        g["drop"] = 0.0 if m_first == m_last else g["first"] - g["last"]
    return out


def prod_drop_total(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    """Muc giam thuc te ca nha may thang dau -> thang cuoi (B53a: "giam bao nhieu?")."""
    t = {"first": 0.0, "last": 0.0, "drop": 0.0}
    for g in prod_drop_by_line(factory, d_from, d_to).values():
        for k in t:
            t[k] += g[k]
    return {"_total": t}


def names(factory: str, kind: str) -> Dict[str, str]:
    """Ma -> ten cua line / may, lay tu moi ban ghi trong snapshot (khong theo ky): Sun hay goi line bang ten
    ("PRESS-Line A") thay vi ma (PR01) -> cham chi nhan ma la sai gia."""
    out: Dict[str, str] = {}
    if kind == "line":
        for r in rows(factory, "/productionOrder/search"):
            k = _code(r.get("line"))
            if k:
                out.setdefault(k, _name(r.get("line")))
    elif kind == "equipment":
        for r in rows(factory, "/loss-time/machine/search-v2"):
            eq = r.get("equipmentID") or r.get("equipment") or {}
            k = _code(eq)
            if k:
                out.setdefault(k, _name(eq))
    return out


def prod_total(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    t = {"plan": 0.0, "actual": 0.0, "defect": 0.0}
    for g in prod_by_line(factory, d_from, d_to).values():
        for k in t:
            t[k] += g[k]
    return {"_total": t}


# ------------------------------------------------------------------- loi
def _defect_rows(factory: str, d_from: str, d_to: str) -> List[dict]:
    raw = rows(factory, "/process-defect/search-v2", {"from": d_from, "to": d_to})
    out = []
    for r in raw:
        d = r.get("defectDate") or r.get("workDate") or r.get("date")
        if d is None or _in_range(d, d_from, d_to):
            out.append(r)
    return out


def defect_by_symptom(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for r in _defect_rows(factory, d_from, d_to):
        sym = r.get("symptom") or r.get("defectSymptom") or {}
        k = _code(sym) or _name(sym)
        if not k:
            continue
        g = out.setdefault(k, {"count": 0.0})
        g["count"] += _f(r.get("defectQty") or r.get("qty") or 1)
    return out


def defect_by_line(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for r in _defect_rows(factory, d_from, d_to):
        k = _code(r.get("line"))
        if not k:
            continue
        g = out.setdefault(k, {"count": 0.0})
        g["count"] += _f(r.get("defectQty") or r.get("qty") or 1)
    return out


# ------------------------------------------------------------------- kho
def gr_total(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    t = {"plan": 0.0, "actual": 0.0, "rows": 0.0}
    for path in ("/gr/purchase/search", "/gr/production/search"):
        for r in rows(factory, path, {"from": d_from, "to": d_to}):
            t["plan"] += _f(r.get("planQty"))
            t["actual"] += _f(r.get("actualQty"))
            t["rows"] += 1
    return {"_total": t}


def stock_total(factory: str, month: str) -> Dict[str, Dict[str, float]]:
    """Ton cuoi ky trong kho, theo bao cao chot so thang."""
    t = {"qty": 0.0, "materials": 0.0}
    seen = set()
    for r in rows(factory, "/stock-closing-report/search", {"month": month}):
        mat = _code(r.get("material"))
        qty = _f(r.get("monthEndQty") if r.get("monthEndQty") is not None else r.get("endQty"))
        t["qty"] += qty
        if mat:
            seen.add(mat)
    t["materials"] = float(len(seen))
    return {"_total": t}


# --------------------------------------------------------------- dung may
def loss_by_machine(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for r in rows(factory, "/loss-time/machine/search-v2", {"from": d_from, "to": d_to}):
        eq = r.get("equipmentID") or r.get("equipment") or {}
        k = _code(eq)
        if not k:
            continue
        g = out.setdefault(k, {"minutes": 0.0, "count": 0.0})
        # lossTime cua MES la GIAY (oee_service.py, check_api.py deu chia 60); lossMinutes (neu co) da la phut.
        # B53a: truoc day cong giay vao khoa "minutes" -> dap an lech dung 60 lan so cot loss_minutes cua Sun.
        if r.get("lossTime") is not None:
            g["minutes"] += _f(r.get("lossTime")) / 60.0
        else:
            g["minutes"] += _f(r.get("lossMinutes"))
        g["count"] += 1
    return out


# --------------------------------------------------------------- kiem tra
def inspection_total(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    t = {"lots": 0.0, "qty": 0.0, "ng": 0.0}
    for r in rows(factory, "/inspection/search", {"from": d_from, "to": d_to}):
        t["lots"] += 1
        t["qty"] += _f(r.get("qty"))
        t["ng"] += _f(r.get("ngQty"))
    return {"_total": t}


def pm_total(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    t = {"planned": 0.0, "done": 0.0}
    for r in rows(factory, "/pm-result/search", {"from": d_from, "to": d_to}):
        t["planned"] += 1
        if str(r.get("actualPMDate") or ""):
            t["done"] += 1
    return {"_total": t}


CALCULATORS = {
    "prod_by_line": prod_by_line,
    "prod_by_model": prod_by_model,
    "prod_by_month": prod_by_month,
    "prod_drop_by_line": prod_drop_by_line,
    "prod_drop_total": prod_drop_total,
    "prod_total": prod_total,
    "defect_by_symptom": defect_by_symptom,
    "defect_by_line": defect_by_line,
    "gr_total": gr_total,
    "stock_total": stock_total,
    "loss_by_machine": loss_by_machine,
    "inspection_total": inspection_total,
    "pm_total": pm_total,
}


def compute(fn: str, factory: str, args: dict) -> Dict[str, Dict[str, float]]:
    if fn not in CALCULATORS:
        raise KeyError("chua co ham tinh dap an: %s" % fn)
    return CALCULATORS[fn](factory, **args)
