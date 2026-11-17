# -*- coding: utf-8 -*-
"""B10b-2c — cong chat cho truy vet (app/dw/truy_vet.nguoc / xuoi qua dw_reader.truy_vet).

Vi sao co lop nay: nguoc / xuoi tra mot dict long nhau (tung buoc mot tap nut, co tran, do chac). Chat can CAU TRA LOI
dung bang ma (0 LLM: chuoi truy vet, so dem, do chac lay nguyen tu thu vien) + BANG PHANG (cot 'section' de
response_blocks tach bang). O day chi dem / sap / gan nhan, khong suy them canh nao.

Do chac (luat chu SP H16, xem truy_vet.py):
  * thang       -> noi chac ("nhan thuoc PO", "PO tren line").
  * qua_po      -> lo / nhan VT DA XUAT CHO PO: chi noi "co the da dung", KHONG noi "da dung".
  * theo_vat_tu -> NCC theo VAT TU: "NCC giao vat tu nay, khong biet lo nao".

Cong vao kho: dung chung supply_service._dw_checked nhu hoi_sau (token MES nguoi hoi, routing production,
DW_READ_ENABLED). Khong du dieu kien / kho loi -> TruyVetVeDuongCu (app.py tra loi theo duong cu + ghi chu).
Khong tim thay / khong noi duoc / ma hong -> TruyVetTraLoi (cau co dinh, ly_do nguyen van cua thu vien).

KHONG loc / cat ky: truy vet theo ma, khong theo ngay; ngay nhan kg_tt lech +7 gio (B10b-1a2) chi hien, khong loc.
"""
import asyncio
import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

# Total budget for one trace turn (GS E407/E415): the whole warehouse-read
# part of a turn — both factories in parallel, or the single factory — must
# finish within this many seconds. Past it the turn answers tv_kho_cham
# (P5b: unless one factory already found the serial, see below). A cold MES
# token check alone costs 15 s, so the budget equals that check, not more.
TRACE_TOTAL_TIMEOUT_S = 15.0

from app.ai import khung_tra_loi as ktl

from .errors import MesAuthError, la_loi_token
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

# So muc liet ke trong cau tra loi moi buoc; day du nam o bang (toi da tran cua thu vien)
LIET_KE_TOI_DA = 10
SEC_NHAN_SP, SEC_PO, SEC_LINE_MODEL, SEC_NHAN_VT, SEC_VAT_TU, SEC_NCC = (
    "truy_vet_nhan_sp", "truy_vet_po", "truy_vet_line_model", "truy_vet_nhan_vt", "truy_vet_vat_tu", "truy_vet_ncc")
SEC_SERIAL = "truy_vet_serial"  # KHOAN-412 (7.5): one row per scan step of the serial chain
SEC_LOT = "truy_vet_lot"  # KHOAN-76 V4 (7.6): one row per serial of the same lot

# Do chac (cau o khung_tra_loi: tv_dc_<khoa>); hai bang vi / en giu lai de test cu doc
DO_CHAC_VI = {k: ktl.cau("tv_dc_" + k, "vi") for k in ("thang", "qua_po", "theo_vat_tu")}
DO_CHAC_EN = {k: ktl.cau("tv_dc_" + k, "en") for k in ("thang", "qua_po", "theo_vat_tu")}


_CauLoi = ktl.CauLoi


class TruyVetVeDuongCu(_CauLoi):
    """Khong doc kho duoc -> app.py tra loi theo duong cu, them ghi chu (vi, en, ko)."""


class TruyVetTraLoi(_CauLoi):
    """Cau tra loi co dinh khong qua LLM (khong tim thay, khong noi duoc, ma hong): app.py in nguyen van."""


# B10b-2d: ly do ve duong cu khi CONG KHO hong (kho tat / loi ket noi / DwUnavailable / snapshot thieu / ket qua la).
# Khac cac ly do con lai (thieu nha may, tham so, token...) la loi cua cau hoi: o day khong co du lieu nao de
# hoi-dap tren bang cu, nen app.py in cau co dinh nay, KHONG goi LLM (LLM de bia chuoi truy vet).
LY_DO_KHO_HONG = frozenset({"kho_tat", "kho_loi", "ket_qua_la"})
GHI_CHU_KHO_HONG = {l: ktl.cau("tv_kho_hong", l) for l in ("vi", "en", "ko")}


def ghi_chu_kho_hong(locale: Any) -> str:
    """Cau co dinh (vi/en/ko) khi cong kho hong; locale la -> en (luat C24L, qua khung_tra_loi)."""
    return ktl.cau("tv_kho_hong", locale)  # gia tri tho: ktl.ngon_ngu chuan hoa (None/rong/so/True -> vi)


# ----------------------------------------------------------------------------- tien ich
def _d(v: Any) -> Optional[str]:
    """Ngay -> 'YYYY-MM-DD' (JSON / cot date); None giu None."""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return None if v is None else str(v)


def _dd(v: Any, vi: Any = True) -> str:
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    return ktl.cau("tv_ngay_khong_ro", vi)


def _factory_display_name(code: Any) -> str:
    """User-facing factory name for SENTENCES: a routing / API code (FAC01,
    DJVN1, FAC01_PROD, TMS) -> its display name (TMS / DJVN) via
    factory_registry (single source: LIVE_MAP). Unknown or test-env keys
    pass through unchanged. Only sentence text uses this; rows, logs and
    the payload 'factory' keep the raw code."""
    raw = str(code or "")
    if not raw:
        return raw
    from app.planner.factory_registry import display_name, user_facing_factories
    disp = user_facing_factories([raw])
    if disp and disp[0] != raw:
        return disp[0]
    name = display_name(raw)
    if name != raw and "(" not in name:
        return name
    return raw


def _ten(x: Dict[str, Any]) -> str:
    """'MA (ten)' cho liet ke; nut khong co ma trong danh muc -> 'id <so>' (khong bia ten)."""
    code, name = x.get("code"), x.get("name")
    s = str(code) if code is not None else "id %s" % x.get("id")
    if name and name != code:
        s += " (%s)" % name
    return s


def _liet_ke(items: List[str], vi: Any) -> str:
    """Liet ke toi da LIET_KE_TOI_DA muc khong trung (giu thu tu), con lai noi so."""
    seen: List[str] = []
    for s in items:
        if s not in seen:
            seen.append(s)
    head = ", ".join(seen[:LIET_KE_TOI_DA])
    if len(seen) > LIET_KE_TOI_DA:
        head += ktl.cau("tv_them_muc", vi, n=len(seen) - LIET_KE_TOI_DA)
    return head


def _cat(b: Optional[Dict[str, Any]], vi: Any) -> str:
    """Hau to 'da cat' cua mot buoc: khong bao gio de nguoi doc tuong so dem la day du."""
    if not b or not b.get("bi_cat"):
        return ""
    return ktl.cau("tv_cat", vi, n=b.get("tran", 0))


def _nut(b: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return list((b or {}).get("nut") or [])


def _dc(b: Optional[Dict[str, Any]], vi: Any) -> str:
    k = (b or {}).get("do_chac")
    return ktl.cau("tv_dc_" + k, vi) if k in ("thang", "qua_po", "theo_vat_tu") else (k or "")


# ----------------------------------------------------------------------------- bang phang
def phang_hoa(out: Dict[str, Any], vi: Any = True) -> List[Dict[str, Any]]:
    """Ket qua nguoc / xuoi -> dong phang (cot 'section'). Thuan de test; moi gia tri tu `out`."""
    rows: List[Dict[str, Any]] = []
    po_ma = {x.get("id"): x.get("code") for x in _nut(out.get("po"))}
    sp = out.get("nhan_sp")
    for x in _nut(sp):
        r: Dict[str, Any] = {"section": SEC_NHAN_SP}
        if "po_id" in x:
            r["po_code"] = po_ma.get(x.get("po_id"))
        r.update({"label_code": x.get("code"), "node_state": x.get("state")})
        if "ngay_nhan" in x:
            r["label_date"] = _d(x.get("ngay_nhan"))
        if sp.get("do_chac"):
            r["certainty"] = _dc(sp, vi)
        rows.append(r)
    po = out.get("po")
    for x in _nut(po):
        r = {"section": SEC_PO, "po_code": x.get("code") if x.get("code") is not None else "id %s" % x.get("id"),
             "po_name": x.get("name"), "node_state": x.get("state")}
        if "ngay_nhan" in x:
            r["label_date"] = _d(x.get("ngay_nhan"))
        if "so_nhan_vt" in x:
            r.update({"label_count": x.get("so_nhan_vt"), "issue_count": x.get("so_luot_xuat"),
                      "first_date": _d(x.get("ngay_dau")), "last_date": _d(x.get("ngay_cuoi"))})
        r["certainty"] = _dc(po, vi)
        rows.append(r)
    for key, nhan_vi in (("line", "Line"), ("model", "Model")):
        b = out.get(key)
        for x in _nut(b):
            rows.append({"section": SEC_LINE_MODEL, "po_code": po_ma.get(x.get("po_id")),
                         "dim_kind": nhan_vi, "dim_code": x.get("code"), "dim_name": x.get("name"),
                         "certainty": _dc(b, vi)})
    vt = out.get("nhan_vt")
    for x in _nut(vt):
        r = {"section": SEC_NHAN_VT}
        if "po_id" in x:
            r["po_code"] = po_ma.get(x.get("po_id"))
        r.update({"label_code": x.get("code"), "lot_no": x.get("lot_no"), "node_state": x.get("state")})
        if "so_luot_xuat" in x:
            r.update({"issue_count": x.get("so_luot_xuat"), "first_date": _d(x.get("ngay_dau")),
                      "last_date": _d(x.get("ngay_cuoi"))})
        if vt.get("do_chac"):
            r["certainty"] = _dc(vt, vi)
        rows.append(r)
    mat = out.get("vat_tu")
    for x in _nut(mat):
        rows.append({"section": SEC_VAT_TU, "material_code": x.get("code"), "material_name": x.get("name"),
                     "label_count": x.get("so_nhan_vt"), "certainty": _dc(mat, vi)})
    mat_ma = {x.get("id"): x.get("code") for x in _nut(mat)}
    ncc = out.get("ncc")
    for x in _nut(ncc):
        rows.append({"section": SEC_NCC, "material_code": mat_ma.get(x.get("material_id")),
                     "supplier_code": x.get("code"), "supplier_name": x.get("name"),
                     "gr_rows": x.get("so_dong_nhap"), "first_date": _d(x.get("ngay_dau")),
                     "last_date": _d(x.get("ngay_cuoi")), "certainty": _dc(ncc, vi)})
    return rows


# ----------------------------------------------------------------------------- cau tra loi
def _dong_dm(out: Dict[str, Any], vi: Any) -> List[str]:
    ra = []
    for key, nhan in (("line", "Line"), ("model", "Model")):
        b = out.get(key)
        ds = [_ten(x) for x in _nut(b)]
        if ds:
            ra.append("- %s: %s — %s%s" % (nhan, _liet_ke(ds, vi), _dc(b, vi), _cat(b, vi)))
    return ra


def cau_tra_loi(out: Dict[str, Any], code: str, snap: Optional[date], vi: Any = True) -> str:
    """Cau tra loi dung bang ma tu ket qua trang_thai 'ok'. Moi ma / so dem lay tu `out`; cau o khung_tra_loi (tv_*).
    `vi` = locale (hay co is_vi cu). Thuan de test."""
    def T(khoa: str, /, **kw: Any) -> str:
        return ktl.cau(khoa, vi, **kw)

    ma = out.get("label_no") or out.get("lot_no")
    disp = _factory_display_name(code)
    nguon = T("tv_nguon", ngay=_dd(snap, vi), code=disp)
    L: List[str] = []
    po, vt, sp = out.get("po"), out.get("nhan_vt"), out.get("nhan_sp")
    if out.get("chieu") == "nguoc":
        L.append(T("tv_nguoc_tieu_de", ma=ma, code=disp))
        L.append(T("tv_nguoc_nhan_sp", n=len(_nut(sp)), cat=_cat(sp, vi)))
        L.append(T("tv_nguoc_po", ds=_liet_ke([_ten(x) for x in _nut(po)], vi), dc=_dc(po, vi), cat=_cat(po, vi)))
        L += _dong_dm(out, vi)
        lo = list(out.get("lo") or [])
        if _nut(vt):
            L.append(T("tv_nguoc_vt", n=len(_nut(vt)), nlo=len(lo), ds=_liet_ke(lo, vi) or "-", dc=_dc(vt, vi),
                       cat=_cat(vt, vi)))
        else:
            L.append(T("tv_nguoc_vt_khong"))
        mat = out.get("vat_tu")
        if _nut(mat):
            L.append(T("tv_nguoc_vat_tu", n=len(_nut(mat)), ds=_liet_ke([_ten(x) for x in _nut(mat)], vi),
                       cat=_cat(mat, vi)))
        ncc = out.get("ncc")
        if _nut(ncc):
            L.append(T("tv_nguoc_ncc", n=len({x.get("id") for x in _nut(ncc)}),
                       ds=_liet_ke([_ten(x) for x in _nut(ncc)], vi), dc=_dc(ncc, vi), cat=_cat(ncc, vi)))
        elif _nut(mat):
            L.append(T("tv_nguoc_ncc_khong"))
    else:
        loai = T("tv_loai_lo" if out.get("lot_no") is not None else "tv_loai_nhan_vt")
        L.append(T("tv_xuoi_tieu_de", loai=loai, ma=ma, code=disp))
        L.append(T("tv_xuoi_nhan_vt", n=len(_nut(vt)), ds=_liet_ke([str(x.get("code")) for x in _nut(vt)], vi),
                   cat=_cat(vt, vi)))
        L.append(T("tv_xuoi_po", ds=_liet_ke([_ten(x) for x in _nut(po)], vi), dc=_dc(po, vi), cat=_cat(po, vi)))
        L += _dong_dm(out, vi)
        if _nut(sp):
            L.append(T("tv_xuoi_nhan_sp", n=len(_nut(sp)), ds=_liet_ke([str(x.get("code")) for x in _nut(sp)], vi),
                       dc=_dc(po, vi), cat=_cat(sp, vi)))
    for g in out.get("ghi_chu") or []:
        L.append(T("tv_ghi_chu", g=g))
    L.append(nguon)
    return "\n".join(L)


# ----------------------------------------------------------------------------- KHOAN-412 (7.5): serial chain
def flatten_serial_chain(out: Dict[str, Any], vi: Any = True) -> List[Dict[str, Any]]:
    """Serial-chain result -> flat rows (section 'truy_vet_serial'), one row per scan step.
    Pure; every value comes from `out` (app/dw/truy_vet_serial.serial_chain)."""
    header = out.get("header") or {}
    rows: List[Dict[str, Any]] = []
    for step in out.get("steps") or []:
        shift = step.get("shift") or {}
        eq = step.get("equipment") or {}
        rows.append({
            "section": SEC_SERIAL, "serial_no": out.get("serial_no"),
            "line_code": header.get("line_code"), "po_code": header.get("po_code"),
            "model_code": header.get("model_code"), "lot_no": header.get("lot_no"),
            "scan_time_vn": step["scan_time_vn"].strftime("%Y-%m-%d %H:%M") if isinstance(step.get("scan_time_vn"), datetime) else None,
            "workstation_code": step.get("workstation_code"), "process_code": step.get("process_code"),
            "equipment_code": eq.get("code"), "equipment_name": eq.get("name"),
            "shift": shift.get("shift"), "work_date": shift.get("work_date"),
            "workers": ", ".join("%s (%s)" % (w.get("worker_name"), w.get("worker_code"))
                                   for w in shift.get("workers") or []),
            "worker_status": shift.get("worker_status"),
        })
    return rows


def serial_answer_text(out: Dict[str, Any], code: str, snap: Optional[date], vi: Any = True) -> str:
    """Answer text for a serial chain (status 'ok'), built only from `out`; sentences in
    khung_tra_loi (tvs_*). `vi` is the request locale. Pure, for tests."""
    def T(key: str, /, **kw: Any) -> str:
        return ktl.cau(key, vi, **kw)

    header = out.get("header") or {}
    disp = _factory_display_name(code)
    L: List[str] = [T("tvs_title", serial=out.get("serial_no"), code=disp),
                    T("tvs_header", line=header.get("line_code") or "-", po=header.get("po_code") or "-",
                      model=header.get("model_code") or "-", lot=header.get("lot_no") or "-")]
    if not header.get("po_code"):
        L.append(T("tvs_no_po"))

    if header.get("lot_mismatch"):
        L.append(T("tvs_lot_mismatch", lot=header.get("lot_no"), seq=header.get("lot_seq") or 0,
                   n=header.get("po_count") or 0))
    for step in out.get("steps") or []:
        shift = step.get("shift") or {}
        eq = step.get("equipment")
        equipment_text = T("tvs_equipment", equipment=_ten(eq)) if eq else T("tvs_no_equipment")
        if shift.get("worker_status") == "no_calendar" or not shift.get("shift"):
            shift_text = T("tvs_no_calendar", line=step.get("line_code") or header.get("line_code") or "-")
            workers_text = ""
        else:
            wd = shift.get("work_date")
            try:
                work_date_text = date.fromisoformat(str(wd)).strftime("%d/%m/%Y")
            except ValueError:
                work_date_text = str(wd or "")
            shift_text = T("tvs_shift", shift=shift.get("shift"), date=work_date_text)
            ws = shift.get("worker_status")
            if ws == "ok" and shift.get("workers"):
                workers_text = T("tvs_workers", names=_liet_ke(
                    ["%s (%s)" % (w.get("worker_name"), w.get("worker_code")) for w in shift["workers"]], vi))
            elif ws == "code_mismatch":
                workers_text = T("tvs_workers_code_mismatch")
            else:
                workers_text = T("tvs_no_workers")
        scan_time_text = step["scan_time_vn"].strftime("%d/%m/%Y %H:%M") if isinstance(step.get("scan_time_vn"), datetime) else "-"
        L.append(T("tvs_step", time=scan_time_text, station=step.get("workstation_code") or "-",
                   process=step.get("process_code") or "-", equipment=equipment_text, shift=shift_text, workers=workers_text))
    L.append(T("tv_nguon", ngay=_dd(snap, vi), code=disp))
    return "\n".join(L)


# ----------------------------------------------------------------------------- KHOAN-76 V4 (7.6): same lot
def flatten_same_lot(out: Dict[str, Any], vi: Any = True) -> List[Dict[str, Any]]:
    """Same-lot result -> flat rows (section 'truy_vet_lot'), one row per serial.
    Pure; every value comes from `out` (dw_reader.truy_vet_same_lot)."""
    lot_rec = out.get("lot") or {}
    rows: List[Dict[str, Any]] = []
    for s in out.get("serials") or []:
        when = s.get("last_scan_time_vn")
        rows.append({
            "section": SEC_LOT, "serial_no": s.get("serial"),
            "lot_no": lot_rec.get("lot_no"), "model_code": lot_rec.get("model_code"),
            "last_workstation_code": s.get("last_workstation_code"),
            "last_scan_time_vn": when.strftime("%Y-%m-%d %H:%M") if isinstance(when, datetime) else None,
            "has_defect": s.get("has_defect"),
        })
    return rows


def _translate_note(note: Any, vi: Any) -> str:
    """One note of app/dw/truy_vet_lot (its two fixed English templates) -> the
    matching tvl_* sentence in the request locale, numbers kept verbatim. An
    unrecognised note passes through unchanged rather than being dropped."""
    s = str(note or "")
    if s.startswith("line ") and "does not support" in s:
        return ktl.cau("tvl_note_unsupported", vi, line=s[5:].split(" does not support", 1)[0])
    if s.startswith("PO ") and "model-registered defects" in s:
        parts = s.split()
        try:
            qty = s.split("qty ", 1)[1].split(")", 1)[0]
            return ktl.cau("tvl_note_model", vi, po=parts[1], n=int(parts[3]), qty=qty)
        except (IndexError, ValueError):
            return s
    return s


def same_lot_answer_text(out: Dict[str, Any], code: str, snap: Optional[date], vi: Any = True) -> str:
    """Answer text for a same-lot result (status 'ok'), built only from `out`;
    sentences in khung_tra_loi (tvl_*). Defect counts are counted here in code
    from the returned serial list (True / None / False); the shown/total line
    uses the real total from `out` (count_serials_in_lot), never the cut rows."""
    def T(key: str, /, **kw: Any) -> str:
        return ktl.cau(key, vi, **kw)

    lot_rec = out.get("lot") or {}
    serials = out.get("serials") or []
    total = out.get("total")
    if total is None:
        total = len(serials)
    n_true = sum(1 for s in serials if s.get("has_defect") is True)
    n_none = sum(1 for s in serials if s.get("has_defect") is None)
    n_false = sum(1 for s in serials if s.get("has_defect") is False)
    disp = _factory_display_name(code)
    L: List[str] = [T("tvl_title", serial=out.get("serial_no"), lot=lot_rec.get("lot_no") or "-",
                    model=lot_rec.get("model_code") or "-", factory=disp),
                    T("tvl_counts", total=total, defect=n_true, unknown=n_none, clean=n_false)]
    if len(serials) < total:
        L.append(T("tvl_shown", shown=len(serials), total=total))
    for s in serials:
        defect = s.get("has_defect")
        dkey = "tvl_defect_true" if defect is True else ("tvl_defect_unknown" if defect is None else "tvl_defect_false")
        when = s.get("last_scan_time_vn")
        when_text = when.strftime("%d/%m/%Y %H:%M") if isinstance(when, datetime) else "-"
        L.append(T("tvl_item", serial=s.get("serial") or "-", station=s.get("last_workstation_code") or "-",
                   time=when_text, defect=T(dkey)))
    for note in out.get("notes") or []:
        L.append(_translate_note(note, vi))
    L.append(T("tv_nguon", ngay=_dd(snap, vi), code=disp))
    return "\n".join(L)


def _same_lot_error_reply(out: Dict[str, Any], vi_ma: Any) -> TruyVetTraLoi:
    """not_found / no_lot / malformed of the same-lot path -> fixed sentences, no LLM.
    not_found reuses the serial-chain sentence (tvs_not_found)."""
    status = out.get("status")
    _code_kind, asked_serial = vi_ma

    def gh(loc: str) -> str:
        if status == "not_found":
            return ktl.cau("tvs_not_found", loc, serial=asked_serial, factory=_factory_display_name(out.get("factory") or ""))
        if status == "malformed":
            return ktl.cau("tvl_malformed", loc, lot=(out.get("lot") or {}).get("lot_no") or "?", serial=asked_serial)
        return ktl.cau("tvl_no_lot", loc, serial=asked_serial, factory=_factory_display_name(out.get("factory") or ""))
    return TruyVetTraLoi(gh("vi"), gh("en"), status or "loi", gh("ko"))


def _serial_error_reply(out: Dict[str, Any], vi_ma: Any) -> TruyVetTraLoi:
    """not_found / unsupported of the serial chain -> fixed sentences (tvs_*), no LLM."""
    status = out.get("status")
    _code_kind, asked_serial = vi_ma

    def gh(loc: str) -> str:
        if status == "unsupported":
            return ktl.cau("tvs_unsupported", loc, line=(out.get("header") or {}).get("line_code") or "?")
        return ktl.cau("tvs_not_found", loc, serial=asked_serial, factory=_factory_display_name(out.get("factory") or ""))
    return TruyVetTraLoi(gh("vi"), gh("en"), status or "loi", gh("ko"))


def _tra_loi_loi(out: Dict[str, Any], vi_ma: Any) -> TruyVetTraLoi:
    """khong_tim_thay / khong_noi_duoc -> cau co dinh kem ly_do NGUYEN VAN cua thu vien + goi y chieu kia (khong tu
    doi chieu: ma vua la nhan SP vua la nhan VT thi nguoi hoi chon). vi_ma = (ten, ma): ten "lot_no" hay nhan."""
    ly = str(out.get("ly_do") or "")
    tt = out.get("trang_thai")
    ten, ma_hoi = vi_ma
    ma = out.get("label_no") or out.get("lot_no")
    goi_y = "tv_goi_y_xuoi" if "dung truy xuoi" in ly else ("tv_goi_y_nguoc" if "dung truy nguoc" in ly else None)

    def gh(loc: str) -> str:
        loai = ktl.cau("tv_vi_ma_lo" if ten == "lot_no" else "tv_vi_ma_nhan", loc, ma=ma_hoi)
        c = ktl.cau("tv_khong_tim_thay" if tt == "khong_tim_thay" else "tv_khong_noi_duoc", loc, loai=loai, ly=ly)
        return c + (ktl.cau(goi_y, loc, ma=ma) if goi_y else "")
    return TruyVetTraLoi(gh("vi"), gh("en"), tt or "loi", gh("ko"))




async def _huy_sach(tasks):
    """Cancel every still-running task and wait for the cancellation to land,
    so no warehouse / token task outlives the turn that raised or timed out.
    asyncio.wait only waits — it never raises the tasks' own errors — and
    each finished task's error is retrieved here so asyncio does not warn
    about an unretrieved exception. Nothing is decided here: the caller
    inspected (and re-raises) any real error before calling this, and
    re-inspects after it on the timeout path, so a real error always wins
    over the timeout. (No gather-with-swallow here: the BAI 54 v5 R4 rule
    forbids swallowing errors that way.)"""
    for t in tasks:
        if not t.done():
            t.cancel()
    if tasks:
        await asyncio.wait(tasks)
        for t in tasks:
            if not t.cancelled():
                t.exception()


async def _tim_serial_ca_hai_nha_may(svc, plan, thang, read, period, ten, ma, token):
    """KHOAN-412-DOC-V1 (b): search one serial in BOTH production factories (LIVE_MAP
    order), each with its own token / rights check exactly as the single-factory
    path does. A factory whose token is not confirmed is not searched. The two
    factories run IN PARALLEL (P2): total time is ~max, not ~sum. Returns
    (api code, snapshot date, result, unchecked) of the ONE factory where the
    serial was found (chain: 'ok' / 'unsupported'; same lot: 'ok' / 'no_lot' /
    'malformed'); unchecked is the tuple of display names of factories that
    had NOT been checked yet when the turn ended — only non-empty on the
    timeout path where one factory already found the serial (P5b).
    Found in both -> ask back which factory (tvs_nhieu_nha_may); found in none
    and both read -> not found naming both factories (tvs_not_found_both). A
    factory that could not be read at all is never claimed as searched.
    Total budget TRACE_TOTAL_TIMEOUT_S (P5): past it, with no factory having
    found the serial, the turn answers tv_kho_cham instead of waiting."""
    from app.planner.factory_registry import LIVE_MAP, user_facing_factories

    _cung_lo = ten == "serial_no" and bool((plan.get("args") or {}).get("cung_lo"))
    _tim_thay = ("ok", "no_lot", "malformed") if _cung_lo else ("ok", "unsupported")
    _keys = list(LIVE_MAP)

    async def _mot_nha_may(routing_key):
        """One factory of the two-factory search (closure over this call's
        svc / plan / token). The MES token for THIS factory must be
        confirmed before any warehouse SQL of this factory runs (GS E415:
        never run the token check in parallel with the warehouse read, and
        never use one factory's token for the other factory). The token is
        only handed to _token_ok, the rights check for this factory.
        Returns a dict: found (code, snap, got) or None, token_loi /
        token_none, doc_duoc (the warehouse answered). A real token error
        (401/601) or a declaration error raises, like the old sequential
        loop did."""
        try:
            ok = await svc._token_ok(routing_key, token, thang)
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): declaration error propagates, never swallowed
            raise
        except MesAuthError as e:
            if la_loi_token(e):
                raise
            ok = None
        if not ok:
            return {"found": None, "token_loi": True, "token_none": ok is None, "doc_duoc": False}
        try:
            res = await svc._dw_checked(plan, routing_key, thang, read, period)
        except _ap_kb.LOI_KHAI_BAO:
            raise
        except MesAuthError as e:
            if la_loi_token(e):
                raise
            res = None
        if res is None:
            return {"found": None, "token_loi": False, "token_none": False, "doc_duoc": False}
        code, rng, got = res
        found = None
        if isinstance(got, dict) and got.get("status") in _tim_thay:
            found = (code, (rng or {}).get("start_vn"), got)
        return {"found": found, "token_loi": False, "token_none": False, "doc_duoc": True}

    tasks = [asyncio.ensure_future(_mot_nha_may(k)) for k in _keys]
    # FIRST_EXCEPTION: a real error in one branch cancels the other at once
    # instead of leaving it running; the timeout bounds the whole search.
    _done, _pending = await asyncio.wait(
        tasks, timeout=TRACE_TOTAL_TIMEOUT_S, return_when=asyncio.FIRST_EXCEPTION)
    _loi = None
    for t in tasks:
        if t.done() and not t.cancelled():
            exc = t.exception()
            if exc is not None and _loi is None:
                _loi = exc
    if _loi is not None:
        await _huy_sach(list(_pending))
        raise _loi
    if _pending:
        # Total budget spent: cancel the slow branch(es) cleanly, then P5b —
        # a factory that already found the serial still answers, with a note
        # naming the factory that was not checked yet.
        _chua_kiem = tuple(user_facing_factories(
            [LIVE_MAP[k] for k, t in zip(_keys, tasks) if t in _pending]))
        await _huy_sach(list(_pending))
        # A branch may have raised a real error just as the budget ran out;
        # that error still wins over the timeout.
        for t in tasks:
            if t.done() and not t.cancelled():
                exc = t.exception()
                if exc is not None:
                    raise exc
        _found = [t.result()["found"] for t in tasks
                  if t.done() and not t.cancelled() and t.result()["found"] is not None]
        if len(_found) == 1:
            return _found[0] + (_chua_kiem,)
        raise TruyVetVeDuongCu.tu_ma("tv_kho_cham", "kho_loi")
    # All branches finished: merge in LIVE_MAP order, exactly as before.
    found = []  # (code, snap, got), in LIVE_MAP order
    token_loi = False
    token_none = False
    doc_duoc = 0
    for t in tasks:
        r = t.result()
        if r["token_loi"]:
            token_loi = True
            if r["token_none"]:
                token_none = True
        if r["doc_duoc"]:
            doc_duoc += 1
        if r["found"] is not None:
            found.append(r["found"])
    if len(found) == 1:
        return found[0] + ((),)
    _ten_hien = ", ".join(user_facing_factories(list(LIVE_MAP.values())))
    if len(found) >= 2:
        def _gh(loc):
            return ktl.cau("tvs_nhieu_nha_may", loc, serial=ma, factories=_ten_hien)
        raise TruyVetTraLoi(_gh("vi"), _gh("en"), "nhieu_nha_may", _gh("ko"))
    if token_loi and doc_duoc == 0:
        raise TruyVetVeDuongCu.tu_ma("tv_token_tu_choi", "token_tu_choi" if token_none else "token_chua_xac_nhan")
    if doc_duoc < len(LIVE_MAP):
        raise TruyVetVeDuongCu.tu_ma("tv_kho_loi", "kho_loi")
    def _gh2(loc):
        return ktl.cau("tvs_not_found_both", loc, serial=ma, factories=_ten_hien)
    raise TruyVetTraLoi(_gh2("vi"), _gh2("en"), "not_found", _gh2("ko"))



# ----------------------------------------------------------------------------- chay
async def chay(plan: Dict[str, Any]) -> Dict[str, Any]:
    """plan {'filters': {'factoryCode': routing}, 'locale', 'args': {chieu, ten, ma}} (token = khai bao nguoi hoi) ->
    {'chat_text', 'rows', 'factory' (ma goc), 'snapshot'}. Khong doc duoc kho -> TruyVetVeDuongCu; khong tim thay /
    khong noi duoc / ma hong -> TruyVetTraLoi."""
    from app.dw import gio_vn
    from app.dw import truy_vet as tv
    from app.planner.factory_registry import is_production

    from . import auth_plan, dw_reader, mes_token
    from .supply_service import get_supply_service

    f = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    vi = plan.get("locale") or "vi"  # locale cua nguoi hoi; ngon ngu quyet o khung_tra_loi
    chieu, ten, ma = args.get("chieu"), args.get("ten"), args.get("ma")
    # KHOAN-412-DOC-V1 (b): a serial question (chain or same lot) with NO factory
    # on this turn is searched in BOTH production factories — a factory inherited
    # from a previous turn is not an explicit factory. A label / lot trace still
    # asks back for a factory, as before.
    routing = f.get("factoryCode")
    _ca_hai = False
    if not isinstance(routing, str) or not routing.strip():
        if ten != "serial_no":
            raise TruyVetVeDuongCu.tu_ma("tv_thieu_nha_may", "thieu_nha_may")
        _ca_hai = True
        routing = None
    else:
        routing = routing.strip().upper()
    if (chieu, ten) not in dw_reader.TRUY_VET_CHIEU:
        raise TruyVetVeDuongCu.tu_ma("tv_tham_so", "tham_so")
    try:
        tv._kiem_ma(ma, ten)
    except tv.TruyVetError:
        # app.py da hoi lai ma hong truoc khi toi day; con lot la tham so hong -> cau co dinh, 0 SQL
        raise TruyVetTraLoi.tu_ma("tv_ma_hong", "ma_hong", n=tv.MA_DAI_TOI_DA) from None
    vi_ma = (ten, ma)

    # B62y: mot luat token moi cua — gui ma hong -> TokenHong (nhu 4 execute), khong phai "khong_token"
    token = auth_plan.token_nguoi_hoi()
    if not dw_reader.enabled():
        raise TruyVetVeDuongCu.tu_ma("tv_kho_tat", "kho_tat")
    if not _ca_hai and not is_production(routing):
        raise TruyVetVeDuongCu.tu_ma("tv_routing_test", "routing_test", routing=routing)
    if not token:
        raise TruyVetVeDuongCu.tu_ma("tv_khong_token", "khong_token")
    svc = get_supply_service()
    thang = gio_vn.hom_nay().strftime("%Y-%m")
    # Single factory: the token check runs inside _doc_mot_nha_may below,
    # still BEFORE any warehouse SQL and inside the total budget (P5).
    # Two factories: the check runs inside _tim_serial_ca_hai_nha_may.
    st: Dict[str, Any] = {}

    async def period(code: str, _month: str):
        # Truy vet khong theo ky: chi lay ngay ban sao de ghi nguon. Luon tra mot ky (None = "kho loi" o _dw_checked)
        snap = await dw_reader.snapshot_date(code)
        st["snap"] = snap
        d = snap or gio_vn.hom_nay()
        return {"start_vn": d, "end_vn": d}

    async def read(code: str, _month: str):
        # code = ma goc cua routing (TMS -> FAC01): thu vien chi tra nha may do -> nhan nha may kia khong lot ra
        if ten == "serial_no":  # KHOAN-412 (7.5): serial -> production chain (own DW path)
            if args.get("cung_lo"):  # KHOAN-76 V4 (7.6): same lot instead of the chain
                return await dw_reader.truy_vet_same_lot(code, ma)
            return await dw_reader.truy_vet_serial(code, ma)
        return await dw_reader.truy_vet(code, chieu, ma, ten)

    _snap_ca_hai = None
    _chua_kiem: Tuple[str, ...] = ()
    if _ca_hai:
        # Total budget lives inside _tim_serial_ca_hai_nha_may (P5/P5b):
        # wrapping it here would throw away a factory that already found
        # the serial when the budget runs out.
        code, _snap_ca_hai, got, _chua_kiem = await _tim_serial_ca_hai_nha_may(
            svc, plan, thang, read, period, ten, ma, token)
    else:
        async def _doc_mot_nha_may():
            # Check the token BEFORE reading the warehouse (as before): a
            # refused token means 0 warehouse SQL.
            try:
                _ok = await svc._token_ok(routing, token, thang)
            except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): declaration error propagates
                raise
            except MesAuthError as e:
                if la_loi_token(e):  # B62d: expired/broken token re-raised for app.py (403 keeps the old way)
                    raise
                _ok = None
            if not _ok:
                raise TruyVetVeDuongCu.tu_ma("tv_token_tu_choi", "token_tu_choi" if _ok is None else "token_chua_xac_nhan")
            try:
                return await svc._dw_checked(plan, routing, thang, read, period)
            except _ap_kb.LOI_KHAI_BAO:
                raise
            except MesAuthError as e:
                if la_loi_token(e):
                    raise
                return None
        try:
            # P5: the whole warehouse-read part of a one-factory turn —
            # token check included — must finish within the total budget.
            res = await asyncio.wait_for(_doc_mot_nha_may(), TRACE_TOTAL_TIMEOUT_S)
        except (asyncio.TimeoutError, TimeoutError):
            # wait_for cancelled the slow read; the token is never logged
            # or put in the error message.
            raise TruyVetVeDuongCu.tu_ma("tv_kho_cham", "kho_loi") from None
        if res is None:
            raise TruyVetVeDuongCu.tu_ma("tv_kho_loi", "kho_loi")
        code, _rng, got = res
    _cung_lo = ten == "serial_no" and bool(args.get("cung_lo"))  # KHOAN-76 V4 (7.6)
    if ten == "serial_no":  # KHOAN-412 (7.5): the serial chain payload names its state 'status'
        _tt_ok = ("ok", "not_found", "no_lot", "malformed") if _cung_lo else ("ok", "not_found", "unsupported")
        _status = got.get("status") if isinstance(got, dict) else None
    else:
        _tt_ok = ("ok", "khong_tim_thay", "khong_noi_duoc")
        _status = got.get("trang_thai") if isinstance(got, dict) else None
    if not isinstance(got, dict) or _status not in _tt_ok:
        raise TruyVetVeDuongCu.tu_ma("tv_ket_qua_la", "ket_qua_la")
    if _status != "ok":
        logger.info("[DW] truy vet %s %s %s: %s", chieu, ten, code, _status)
        if ten == "serial_no":
            _e = _same_lot_error_reply(got, vi_ma) if _cung_lo else _serial_error_reply(got, vi_ma)
            if _chua_kiem:
                # P5b: the found factory's answer still names the factory
                # that was not checked yet, even when its status is not ok.
                _note = ", ".join(_chua_kiem)
                raise TruyVetTraLoi(
                    _e.vi + "\n" + ktl.cau("tvs_nha_may_chua_kiem", "vi", factories=_note),
                    _e.en + "\n" + ktl.cau("tvs_nha_may_chua_kiem", "en", factories=_note),
                    _e.ly_do,
                    _e.ko + "\n" + ktl.cau("tvs_nha_may_chua_kiem", "ko", factories=_note))
            raise _e
        raise _tra_loi_loi(got, vi_ma)
    snap = _snap_ca_hai if _ca_hai else st.get("snap")
    if ten == "serial_no":
        if _cung_lo:  # KHOAN-76 V4 (7.6): same-lot answer instead of the chain
            rows = flatten_same_lot(got, vi)
            text = same_lot_answer_text(got, code, snap, vi)
        else:
            rows = flatten_serial_chain(got, vi)
            text = serial_answer_text(got, code, snap, vi)
    else:
        rows = phang_hoa(got, vi)
        text = cau_tra_loi(got, code, snap, vi)
    if _chua_kiem:
        # P5b: the result covers only the factory that was checked in time.
        text += "\n" + ktl.cau("tvs_nha_may_chua_kiem", vi, factories=", ".join(_chua_kiem))
    logger.info("[DW] truy vet %s %s %s (%s): %d dong", chieu, ten, code, routing, len(rows))
    return {"chat_text": text, "rows": rows, "factory": code, "snapshot": _d(snap)}

