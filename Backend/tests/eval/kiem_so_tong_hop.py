# -*- coding: utf-8 -*-
"""B65-2 — tong hop dong log [KiemSo] (tang 7 kiem so, che do chi ghi log) thanh bang gan nhan + 2 ty le.

Vi sao can: B65-2b (bat chan cau co so la) chi duoc quyet khi biet tang 7 bao nham bao nhieu. Eval chi ghi log;
nguoi doc can MOT bang: cau hoi, so la, doan trich, cot trong de gan nhan, roi chay lai de ra ty le.

Cach dung (tu Backend):
  docker logs sun_test_xxx > /tmp/x.log 2>&1        # (tester) lay log container tam
  python tests/eval/kiem_so_tong_hop.py /tmp/x.log [log2 ...] --csv bang.csv
  # mo bang.csv, dien cot "nhan": dung = so that su la (bia / LLM tu tinh); nham = so co nguon, tang 7 bao nham
  python tests/eval/kiem_so_tong_hop.py /tmp/x.log --nhan bang.csv

Ty le (mau so = so cau CO SO, tuc so_cau > 0):
  - ty le cau co so la = so cau co it nhat 1 so la / so cau co so;
  - ty le bao nham     = so cau bi gan co ma MOI so la deu gan "nham" / so cau co so (chi in khi da co nhan).
Cau co so la chua gan du nhan (ke ca so la bi cat khoi log vi qua 10) -> khong tinh la nham, dem rieng.

Chi stdlib. Dong hong / JSON hong / gia tri la -> bo qua va dem, khong nem loi.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple

DAU_DONG = "[KiemSo] "
COT = ("stt", "request_id", "nguon", "cau_hoi", "gia_tri", "doan", "nhan")
_KY_TU_AN = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)


def _sach(v: Any, toi_da: int = 200) -> str:
    """Chuoi mot dong de in bang: None -> rong, tab / xuong dong -> cach, bo ky tu an, cat do dai."""
    if v is None:
        return ""
    s = str(v).translate(_KY_TU_AN)
    s = "".join(" " if (c in "\t\r\n" or unicodedata.category(c) == "Cc") else c for c in s)
    return s[:toi_da]


def doc_log(dong: Iterable[Any]) -> Tuple[List[Dict[str, Any]], int]:
    """(ban ghi [KiemSo] hop le theo thu tu, so dong [KiemSo] hong). Trung request_id -> giu ban dau."""
    out: List[Dict[str, Any]] = []
    hong = 0
    da_co = set()
    dec = json.JSONDecoder()
    for ln in dong:
        if not isinstance(ln, str):
            continue
        i = ln.find(DAU_DONG)
        if i < 0:
            continue
        try:
            # raw_decode: docker logs / uvicorn co the noi them chu sau JSON
            rec, _j = dec.raw_decode(ln[i + len(DAU_DONG):].lstrip())
        except (ValueError, RecursionError):
            hong += 1
            continue
        if not isinstance(rec, dict):
            hong += 1
            continue
        rid = rec.get("request_id")
        if isinstance(rid, (str, int)) and not isinstance(rid, bool) and rid != "":
            if rid in da_co:
                continue
            da_co.add(rid)
        out.append(rec)
    return out, hong


def _so_nguyen(v: Any) -> int:
    """so_cau / so_la_tong: chi nhan int >= 0 (bool, chuoi, NaN... -> 0)."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def _so_la(rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    v = rec.get("so_la")
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def khoa(stt: int, rec: Dict[str, Any]) -> str:
    """Khoa cau de noi nhan: request_id neu co, khong thi #stt (thu tu trong log)."""
    rid = rec.get("request_id")
    return _sach(rid) if rid not in (None, "") and not isinstance(rid, bool) else "#%d" % stt


def bang(recs: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Moi so la mot dong; cot nhan de trong."""
    out = []
    for stt, rec in enumerate(recs, 1):
        for x in _so_la(rec):
            out.append({"stt": str(stt), "request_id": khoa(stt, rec), "nguon": _sach(rec.get("nguon"), 40),
                        "cau_hoi": _sach(rec.get("cau_hoi"), 80), "gia_tri": _sach(x.get("gia_tri"), 24),
                        "doan": _sach(x.get("doan"), 60), "nhan": ""})
    return out


def _chuan_nhan(v: Any) -> Optional[str]:
    """'đúng' / 'dung' / 'Đúng ' -> 'dung'; 'nhầm' / 'nham' -> 'nham'; con lai -> None (chua gan)."""
    s = unicodedata.normalize("NFD", _sach(v).strip().lower().replace("đ", "d"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s if s in ("dung", "nham") else None


def doc_nhan(dong_csv: Iterable[Dict[str, Any]]) -> Tuple[Dict[Tuple[str, str], List[str]], int]:
    """{(request_id, gia_tri): [nhan theo thu tu]}, so dong co nhan la (khong phai dung / nham)."""
    nhan: Dict[Tuple[str, str], List[str]] = {}
    la = 0
    for r in dong_csv:
        if not isinstance(r, dict):
            continue
        raw = r.get("nhan")
        n = _chuan_nhan(raw)
        if n is None:
            if _sach(raw).strip():
                la += 1
            continue
        k = (_sach(r.get("request_id")), _sach(r.get("gia_tri"), 24))
        nhan.setdefault(k, []).append(n)
    return nhan, la


def ty_le(recs: List[Dict[str, Any]], nhan: Optional[Dict[Tuple[str, str], List[str]]] = None) -> Dict[str, Any]:
    """Dem cau co so / co so la / bao nham / chua du nhan va 2 ty le (None khi mau 0 hoac chua co nhan)."""
    co_so = co_la = nham = chua_du = 0
    nhan = nhan or {}
    for stt, rec in enumerate(recs, 1):
        if _so_nguyen(rec.get("so_cau")) <= 0:
            continue
        co_so += 1
        ds = _so_la(rec)
        tong = max(_so_nguyen(rec.get("so_la_tong")), len(ds))
        if tong <= 0:
            continue
        co_la += 1
        if not nhan:
            continue
        k = khoa(stt, rec)
        # Cung gia tri lap lai trong mot cau -> nhan lay theo thu tu xuat hien
        dung_lan: Dict[str, int] = {}
        cac = []
        for x in ds:
            g = _sach(x.get("gia_tri"), 24)
            i = dung_lan.get(g, 0)
            dung_lan[g] = i + 1
            lst = nhan.get((k, g)) or []
            cac.append(lst[i] if i < len(lst) else (lst[-1] if lst else None))
        if tong > len(ds) or any(c is None for c in cac):
            chua_du += 1
        elif all(c == "nham" for c in cac):
            nham += 1
    return {"cau": len(recs), "co_so": co_so, "co_so_la": co_la, "bao_nham": nham, "chua_du_nhan": chua_du,
            "ty_le_so_la": (co_la / co_so) if co_so else None,
            "ty_le_bao_nham": (nham / co_so) if (co_so and nhan) else None}


def _pct(v: Optional[float]) -> str:
    return "—" if v is None else "%.1f%%" % (v * 100)


def in_bang(dong: List[Dict[str, str]], f: Any) -> None:
    f.write("\t".join(COT) + "\n")
    for r in dong:
        f.write("\t".join(r[c] for c in COT) + "\n")


def ghi_csv(dong: List[Dict[str, str]], duong_dan: str) -> None:
    # utf-8-sig: Excel mo dung tieng Viet
    with open(duong_dan, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(COT))
        w.writeheader()
        w.writerows(dong)


def _doc_file(duong_dan: str) -> List[str]:
    with open(duong_dan, "r", encoding="utf-8", errors="replace") as f:
        return f.read().splitlines()


def main(argv: Optional[List[str]] = None, out: Any = None) -> int:
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description="Tong hop log [KiemSo] (B65-2)")
    ap.add_argument("log", nargs="+", help="file log co dong [KiemSo] {json}")
    ap.add_argument("--csv", help="ghi bang gan nhan ra file CSV (utf-8-sig)")
    ap.add_argument("--nhan", help="CSV da dien cot nhan (dung / nham) -> in ty le bao nham")
    a = ap.parse_args(argv)
    dong: List[str] = []
    for p in a.log:
        try:
            dong.extend(_doc_file(p))
        except OSError as e:
            out.write("KHONG DOC DUOC %s: %s\n" % (p, type(e).__name__))
            return 2
    recs, hong = doc_log(dong)
    b = bang(recs)
    nhan = None
    la = 0
    if a.nhan:
        try:
            with open(a.nhan, "r", encoding="utf-8-sig", newline="") as f:
                nhan, la = doc_nhan(csv.DictReader(f))
        except (OSError, csv.Error, UnicodeDecodeError) as e:
            out.write("KHONG DOC DUOC file nhan %s: %s\n" % (a.nhan, type(e).__name__))
            return 2
    if a.csv:
        ghi_csv(b, a.csv)
        out.write("Da ghi %d dong vao %s\n" % (len(b), a.csv))
    else:
        in_bang(b, out)
    t = ty_le(recs, nhan)
    out.write("\n[KiemSo] %d cau (%d dong hong bo qua), %d cau co so, %d cau co so la\n"
              % (t["cau"], hong, t["co_so"], t["co_so_la"]))
    out.write("Ty le cau co so la = %d / %d = %s\n" % (t["co_so_la"], t["co_so"], _pct(t["ty_le_so_la"])))
    if nhan is None:
        out.write("Ty le bao nham: chua co nhan (--nhan bang.csv)\n")
    else:
        out.write("Ty le bao nham = %d / %d = %s (chua du nhan: %d cau; nhan la bo qua: %d dong)\n"
                  % (t["bao_nham"], t["co_so"], _pct(t["ty_le_bao_nham"]), t["chua_du_nhan"], la))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "buffer"):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.exit(main())
