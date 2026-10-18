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
    """Dinh danh mot ban ghi MES de bo trung.

    Nguyen tac theo LOP khoa, khong theo tung cau eval:
    - uu tien khoa that long nhau (vd pk/factoryPk dang dict voi factoryCode+id,
      hoac processDefect boc trong co factoryPk that);
    - chuoi khoa co phan null/None/rong (vd 'FAC01-null') bi coi la rac,
      khong duoc dung lam khoa; 'NA'/'N/A' chi bi loai khi CA gia tri la
      'NA'/'N/A' (vd 'NA-001', 'LINE_NA' la khoa that);
    - to hop chi duoc dung khi du phan biet (co serial / thoi diem / id);
      to hop yeu (vd chi co prodOrderNo+lineCode+planDate) khong duy nhat
      nen khong dung — roi xuong so nguyen JSON;
    - khong co khoa that nao -> so nguyen JSON: dong giong het thi gop,
      dong khac nhau thi rieng (khong gop).
    """
    if not isinstance(r, dict):
        try:
            return "json:" + json.dumps(r, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            return "obj:" + str(id(r))
    # 1) khoa long nhau dang dict: lay cap factoryCode + id that
    for k in ("factoryPk", "pk", "id", "processDefect"):
        v = r.get(k)
        if isinstance(v, dict):
            fid = v.get("id")
            if _junk_token(fid):
                continue
            fcode = v.get("factoryCode")
            if _junk_token(fcode):
                continue
            key = str(fcode).strip() + "-" + str(fid).strip()
            if _key_part_ok(key):
                return k + ":" + key
    # 2) khoa chuoi phang: phai sach (khong chua phan null/rong)
    for k in ("factoryPk", "pk", "id", "serialNo"):
        v = r.get(k)
        if isinstance(v, str) and _key_part_ok(v.strip()):
            return k + ":" + v.strip()
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return k + ":" + str(v)
    # 3) ban ghi loi boc trong processDefect: khong chi lay factoryPk ngoai
    # ma ghep to hop dinh danh co that ben trong (ngay/gio, tram, trieu chung,
    # so luong, serial...) de cac dong loi khac nhau khong bi gop.
    pd = r.get("processDefect")
    if isinstance(pd, dict):
        parts = []
        for fk in ("factoryPk", "defectDate", "workDate", "date",
                   "defectTime", "workTime", "serialNo", "serialQty",
                   "defectQty", "qty", "defectSymptomCode",
                   "symptomCode", "workStationCode", "processCode",
                   "lineCode", "equipmentCode", "id"):
            fv = pd.get(fk)
            if isinstance(fv, dict):
                fv = fv.get("code", fv.get("id", fv.get("factoryPk")))
            if fv is None:
                continue
            s = str(fv).strip()
            if s and not _junk_token(s):
                parts.append(fk + "=" + s)
        ws = pd.get("workStation")
        if isinstance(ws, dict):
            p = ws.get("process") or {}
            ln = (p.get("line") or {}) if isinstance(p, dict) else {}
            for label, code in (("ws", ws.get("code")), ("proc", p.get("code") if isinstance(p, dict) else None),
                                ("line", ln.get("code") if isinstance(ln, dict) else None)):
                if code is not None and str(code).strip() and not _junk_token(code):
                    parts.append(label + "=" + str(code).strip())
        sym = pd.get("defectSymptomDetail", pd.get("symptom", pd.get("defectSymptom")))
        if isinstance(sym, dict):
            for label, code in (("sym", sym.get("code")), ("symid", sym.get("id"))):
                if code is not None and str(code).strip() and not _junk_token(code):
                    parts.append(label + "=" + str(code).strip())
        if parts:
            return "processDefect:" + "|".join(parts)
    # 4) to hop khoa long nhau o ban ghi phang (ton kho / san xuat...):
    # ghep nhieu truong dinh danh co that, bo qua phan null/rong.
    # CHI dung to hop du phan biet (co serial / thoi diem / id). To hop yeu
    # nhu (prodOrderNo, lineCode, planDate) khong duy nhat: nhieu dong that
    # khac nhau (khac productionTime/serialQty/serialNo=None) lai trung to hop
    # nen KHONG dung — roi xuong so nguyen JSON o muc 5.
    for combo in (("factoryCode", "materialCode", "stockDate", "month"),
                  ("factoryCode", "materialCode", "id"),
                  ("factoryCode", "id"),
                  ("lineCode", "serialNo", "productionTime"),
                  ("prodOrderNo", "serialNo")):
        vals = []
        ok = True
        for fk in combo:
            fv = r.get(fk)
            if isinstance(fv, dict):
                fv = fv.get("code", fv.get("id", fv.get("factoryPk")))
            # Theo LOP: kiem rac tren TUNG truong truoc khi noi (None, rong,
            # chi khoang trang, 'null'/'none'/'nil'/'nan'/'undefined'/'NA'/
            # 'N/A'/'-', khong phan biet hoa thuong). To hop co bat ky truong
            # rac nao -> khong dung to hop do (roi xuong so nguyen JSON).
            if fv is None or _junk_token(fv):
                ok = False
                break
            vals.append(str(fv).strip())
        if ok and vals:
            key = "-".join(vals)
            if _key_part_ok(key):
                return "combo:" + "+".join(combo) + ":" + key
    # 5) khong co khoa that nao -> so nguyen JSON: dong giong het thi gop
    # (hai lan ghi chong nhau), dong khac nhau thi rieng, khong gop.
    try:
        return "json:" + json.dumps(r, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:
        return "obj:" + str(id(r))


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


def _junk_token(s: str) -> bool:
    """Mot gia tri TRUONG don le co phai rac (khong duoc ghep vao khoa)?

    Rac = None/rong/chi khoang trang, hoac (khong phan biet hoa thuong,
    bo khoang trang dau cuoi) mot trong: 'null', 'none', 'nil', 'nan',
    'undefined', 'na', 'n/a', '-'.
    Rieng dau '-' DON ('NA-001', 'LINE_NA', 'LINE_') KHONG phai rac o muc
    nay — chi khi CA truong la mot trong cac token tren moi la rac.
    """
    if s is None:
        return True
    t = str(s).strip()
    if not t:
        return True
    return t.lower() in ("null", "none", "nil", "nan", "undefined",
                         "na", "n/a", "-")


def _key_part_ok(s: str) -> bool:
    """Chuoi khoa KHONG duoc chua phan null/None/rong (vd 'FAC01-null').

    Chi loai 'NA'/'N/A' khi CA gia tri la NA/N/A (vd 'NA-001',
    'LINE_NA', 'LINE_' la khoa that, giu lai).
    """
    if not s:
        return False
    low = s.strip().lower()
    if not low:
        return False
    if low in ("null", "none", "nil", "nan", "undefined", "n/a", "na", "-"):
        return False
    for sep in ("-", ":", "|", "/", "_", ",", " "):
        if sep in s:
            for p in s.split(sep):
                t = p.strip()
                if not t:
                    continue  # duoi phan cach thua (vd 'LINE_') khong phai rac
                if t.lower() in ("null", "none", "nil", "nan", "undefined",
                                 "-"):
                    return False
    return True


def _num_ok(v: Any) -> float | None:
    """So doc duoc (khong bool, huu han) -> float; rac/None/bool/NaN/inf -> None.

    Chuoi duoc strip truoc khi float (\"12.5\" -> 12.5; \"nan\"/\"inf\" -> None
    nho math.isfinite; \"abc\"/\"\"/list/dict -> None). Khong doan o khong chac.
    """
    import math as _m
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v.strip() if isinstance(v, str) else v)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if _m.isfinite(f) else None


def _loss_sec_ok(v: Any) -> float | None:
    """lossTime (GIAY) hop le -> float giay trong [0, 86400]; 0 va 86400 hop le."""
    f = _num_ok(v)
    if f is None or f < 0 or f > 86400:
        return None
    return f


def _loss_min_ok(v: Any) -> float | None:
    """lossMinutes (PHUT) hop le -> float phut trong [0, 1440]."""
    f = _num_ok(v)
    if f is None or f < 0 or f > 1440:
        return None
    return f


def _loss_minutes(r: dict) -> float:
    """lossTime cua MES la GIAY -> doi ra phut; lossMinutes (neu co) da la phut.

    Giu nguyen ket qua cho dau vao hop le (test_b53a_hoithoai: 3600+1800s =
    90 phut, 600s = 10 phut, lossMinutes 5 giu 5). Dau vao rac -> 0.0
    (loss_by_machine tu loai ca dong bang _loss_row_minutes).
    """
    if r.get("lossTime") is not None:
        sec = _loss_sec_ok(r.get("lossTime"))
        if sec is not None:
            return sec / 60.0
        # lossTime rac -> khong doan sang lossMinutes (de loss_by_machine loai)
        if "lossMinutes" in r and r.get("lossMinutes") is not None:
            m = _loss_min_ok(r.get("lossMinutes"))
            return m if m is not None else 0.0
        return 0.0
    m = _loss_min_ok(r.get("lossMinutes"))
    return m if m is not None else 0.0


def _loss_row_minutes(r: dict) -> float | None:
    """Phut dung may hop le cua mot dong, None = dong loi he thong -> loai.

    Co khoa lossTime khac None -> chi tinh khi so huu han trong [0, 86400]
    (GIAY, /60); khong co lossTime (None/vang) -> duong lossMinutes hien co
    nhung phai huu han trong [0, 1440] (PHUT); ca hai vang -> None.
    """
    if r.get("lossTime") is not None:
        sec = _loss_sec_ok(r.get("lossTime"))
        return sec / 60.0 if sec is not None else None
    if r.get("lossMinutes") is not None:
        return _loss_min_ok(r.get("lossMinutes"))
    return None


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
def _pd(r: dict) -> dict:
    """Ban ghi loi that: process-defect/search-v2 boc trong `processDefect` (ngay, so luong, tram -> line, trieu
    chung o defectSymptomDetail); ban ghi phang cu (khong boc) dung chinh no."""
    x = r.get("processDefect")
    return x if isinstance(x, dict) else r


def _defect_qty(x: dict) -> float:
    """defectQty la so -> dung so do (ke ca 0); null / rac -> 1 dong = 1 loi (MES de null khi loi theo serial)."""
    q = x.get("defectQty", x.get("qty"))
    if isinstance(q, bool) or not isinstance(q, (int, float)):
        return 1.0
    return float(q)


def _defect_line(x: dict) -> str:
    ws = x.get("workStation") or {}
    ln = ((ws.get("process") or {}).get("line") or {}) if isinstance(ws, dict) else {}
    return _code(ln) or _code(x.get("line"))


def _defect_rows(factory: str, d_from: str, d_to: str) -> List[dict]:
    raw = rows(factory, "/process-defect/search-v2", {"from": d_from, "to": d_to})
    out = []
    for r in raw:
        x = _pd(r)
        d = x.get("defectDate") or x.get("workDate") or x.get("date")
        if d is None or _in_range(d, d_from, d_to):
            out.append(x)
    return out


def defect_by_symptom(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for x in _defect_rows(factory, d_from, d_to):
        sym = x.get("defectSymptomDetail") or x.get("symptom") or x.get("defectSymptom") or {}
        k = _code(sym) or _name(sym)
        if not k:
            continue
        g = out.setdefault(k, {"count": 0.0})
        g["count"] += _defect_qty(x)
    return out


def defect_by_line(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    """So loi theo line cua tram ghi loi (B53e1: dap an H11.2 "line nao bi loi nhieu nhat?")."""
    out: Dict[str, Dict[str, float]] = {}
    for x in _defect_rows(factory, d_from, d_to):
        k = _defect_line(x)
        if not k:
            continue
        g = out.setdefault(k, {"count": 0.0})
        g["count"] += _defect_qty(x)
    return out


# ------------------------------------------------------------------- OEE
def _recs(factory: str, path_ends: str, d_from: str, d_to: str):
    for rec in _index(factory):
        if not str(rec.get("path", "")).endswith(path_ends):
            continue
        p = {k: str(v) for k, v in (rec.get("params") or [])}
        if p.get("from") == d_from and p.get("to") == d_to:
            yield rec


def _items(factory: str, path_ends: str, d_from: str, d_to: str, key) -> List[dict]:
    """Nhu rows() nhung khoa bo trung do nguoi goi chon: luot quet / lich khong co pk, 400 ky tu json dau giong nhau."""
    out, seen = [], set()
    for rec in _recs(factory, path_ends, d_from, d_to):
        for r in _content(rec):
            k = key(r)
            if k in seen:
                continue
            seen.add(k)
            out.append(r)
    return out


def _so_duong(v: Any):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def oee_by_line(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    """B53e1 (dap an H12.2 "line nao OEE thap nhat?"): OEE = OA x OP x OQ theo line, viet lai tu tai lieu API.
    OA = (lich - dung line) / lich; lich line = moi (line, ngay, ca) lay process co tong workTime (phut) lon nhat.
    OP = sum(serialQty x tact cua lenh / 60) / phut van hanh (luot quet theo actualDate, finalYn=Y, khong huy).
    OQ = (san luong quet - loi) / san luong quet. Line co luot quet khong co tact -> OP / OEE de None (khong doan)."""
    proc_line: Dict[str, str] = {}
    seg: Dict[tuple, float] = {}
    for it in _items(factory, "/work-calendar/search", d_from, d_to,
                     lambda r: json.dumps([s.get("factoryPk") for s in r.get("workCalendarSummaryItem") or []])):
        for s in it.get("workCalendarSummaryItem") or []:
            p = s.get("process") or {}
            pc, ln = p.get("code"), _code(p.get("line"))
            if pc and ln:
                proc_line[pc] = ln
            if pc and _in_range(s.get("workDate"), d_from, d_to):
                sh = (_name(s.get("shift")) or "?").split("(")[0].strip().upper()
                k = (pc, str(s.get("workDate"))[:10], sh)
                seg[k] = seg.get(k, 0.0) + _f(s.get("workTime"))
    per: Dict[tuple, float] = {}
    for (pc, d, sh), m in seg.items():
        ln = proc_line.get(pc)
        if ln:
            per[(ln, d, sh)] = max(per.get((ln, d, sh), 0.0), m)
    work: Dict[str, float] = {}
    for (ln, _d, _sh), m in per.items():
        work[ln] = work.get(ln, 0.0) + m
    loss: Dict[str, float] = {}
    for it in _items(factory, "/production/search-v2", d_from, d_to, _row_id):
        minutes = None
        try:
            if it.get("lossTime") is not None:
                sec = float(it.get("lossTime"))
                # luat chu SP 20/09: doan dung am / > 24 gio la loi he thong -> loai
                if not 0 <= sec <= 86400:
                    continue
                minutes = sec / 60.0
            elif it.get("lossMinutes") is not None:
                minutes = float(it.get("lossMinutes"))
                if not 0 <= minutes <= 1440:
                    continue
            else:
                continue
        except (TypeError, ValueError):
            continue
        p = (it.get("workStation") or {}).get("process") or {}
        ln = _code(p.get("line")) or proc_line.get(p.get("code"))
        if ln:
            loss[ln] = loss.get(ln, 0.0) + minutes
    tact: Dict[str, float] = {}
    for r in rows(factory, "/productionOrder/search", {"from": d_from, "to": d_to}):
        t = _so_duong(r.get("tactTime"))
        if r.get("prodOrderNo") and t:
            tact[str(r["prodOrderNo"])] = t
    act: Dict[str, float] = {}
    ideal: Dict[str, float] = {}
    no_tact: Dict[str, float] = {}
    for r in _items(factory, "/production-result/details/search", d_from, d_to,
                    lambda r: (r.get("serialNo"), r.get("productionTime"), r.get("prodOrderNo"), r.get("lineCode"),
                               r.get("boxLabel"))):
        if str(r.get("finalYn") or "Y").upper() != "Y" or r.get("cancelReason") or r.get("cancelDetail"):
            continue
        if not _in_range(r.get("actualDate"), d_from, d_to):
            continue
        try:
            q = float(r.get("serialQty"))
        except (TypeError, ValueError):
            continue
        ln = r.get("lineCode") or "?"
        t = tact.get(str(r.get("prodOrderNo") or "")) or _so_duong(r.get("tactTime"))
        act[ln] = act.get(ln, 0.0) + q
        if t:
            ideal[ln] = ideal.get(ln, 0.0) + q * t / 60.0
        else:
            no_tact[ln] = no_tact.get(ln, 0.0) + q
    dq = {k: v["count"] for k, v in defect_by_line(factory, d_from, d_to).items()}
    out: Dict[str, Dict[str, float]] = {}
    for ln in set(work) | set(act):
        w, a = work.get(ln, 0.0), act.get(ln, 0.0)
        oper = w - loss.get(ln, 0.0)
        oa = oper / w * 100 if w else None
        op = ideal.get(ln, 0.0) / oper * 100 if oper > 0 and not no_tact.get(ln) else None
        oq = (a - dq.get(ln, 0.0)) / a * 100 if a else None
        oee = oa * op * oq / 10000 if None not in (oa, op, oq) else None
        out[ln] = {"oa": oa, "op": op, "oq": oq, "oee": oee, "work": w, "actual": a}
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
    """Ton cuoi ky trong kho, theo bao cao chot so thang (cot closingQty)."""
    agg: Dict[str, Dict[str, float]] = {}
    for r in rows(factory, "/stock-closing-report/search", {"month": month}):
        mat = _code(r.get("material"))
        if not mat:
            continue
        acc = agg.setdefault(mat, {"closing": 0.0, "current": 0.0})
        if "closingQty" in r:
            f = _num_ok(r.get("closingQty"))
            acc["closing"] += f if f is not None else 0.0
        else:  # ban ghi kieu cu: giu duong cu monthEndQty roi endQty
            acc["closing"] += _f(r.get("monthEndQty") if r.get("monthEndQty") is not None else r.get("endQty"))
        c = _num_ok(r.get("currentQty"))
        acc["current"] += c if c is not None else 0.0
    qty = sum(v["closing"] for v in agg.values())
    # Ky chua chot (nhu Sun): gop theo vat tu; MOI vat tu closing ~ 0
    # va co it nhat mot vat tu current != 0 -> qty = tong currentQty.
    if agg and all(abs(v["closing"]) < 1e-9 for v in agg.values()) \
            and any(v["current"] != 0 for v in agg.values()):
        qty = sum(v["current"] for v in agg.values())
    return {"_total": {"qty": float(qty), "materials": float(len(agg))}}


# --------------------------------------------------------------- dung may
def loss_by_machine(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for r in rows(factory, "/loss-time/machine/search-v2", {"from": d_from, "to": d_to}):
        eq = r.get("equipmentID") or r.get("equipment") or {}
        k = _code(eq)
        if not k:
            continue
        mins = _loss_row_minutes(r)
        if mins is None:
            continue  # doan dung loi he thong: khong cong phut, khong +1 count
        g = out.setdefault(k, {"minutes": 0.0, "count": 0.0})
        # lossTime cua MES la GIAY -> doi ra phut; lossMinutes (neu co) da la phut.
        g["minutes"] += mins
        g["count"] += 1
    return out


def _inspection_has_ticket(r: dict) -> bool:
    """Dong DA co phieu kiem: co pk that va approvalStatus.code that.

    Du lieu: state luon null -> KHONG dung. Dong co phieu co pk va
    approvalStatus.code (SAVED/APPROVED...); dong chua co phieu co
    approvalStatus chi chua version, khong co pk, qty 0.
    """
    ap = r.get("approvalStatus")
    code = ap.get("code") if isinstance(ap, dict) else None
    if code is None or not str(code).strip():
        return False
    pk = r.get("pk")
    if pk is None:
        return False
    if isinstance(pk, bool):
        return False
    if isinstance(pk, str):
        return bool(pk.strip())
    if isinstance(pk, dict):
        fid = pk.get("id")
        if fid is None or isinstance(fid, bool):
            return False
        return bool(str(fid).strip())
    return True


# --------------------------------------------------------------- kiem tra
def inspection_total(factory: str, d_from: str, d_to: str) -> Dict[str, Dict[str, float]]:
    t = {"lots": 0.0, "qty": 0.0, "ng": 0.0}
    for r in rows(factory, "/inspection/search", {"from": d_from, "to": d_to}):
        if not _inspection_has_ticket(r):
            continue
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
    "oee_by_line": oee_by_line,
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
