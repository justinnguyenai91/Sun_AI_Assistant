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
import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from app.ai import khung_tra_loi as ktl

from .errors import MesAuthError, la_loi_token

logger = logging.getLogger(__name__)

# So muc liet ke trong cau tra loi moi buoc; day du nam o bang (toi da tran cua thu vien)
LIET_KE_TOI_DA = 10
SEC_NHAN_SP, SEC_PO, SEC_LINE_MODEL, SEC_NHAN_VT, SEC_VAT_TU, SEC_NCC = (
    "truy_vet_nhan_sp", "truy_vet_po", "truy_vet_line_model", "truy_vet_nhan_vt", "truy_vet_vat_tu", "truy_vet_ncc")

# Do chac (cau o khung_tra_loi: tv_dc_<khoa>); hai bang vi / en giu lai de test cu doc
DO_CHAC_VI = {k: ktl.cau("tv_dc_" + k, "vi") for k in ("thang", "qua_po", "theo_vat_tu")}
DO_CHAC_EN = {k: ktl.cau("tv_dc_" + k, "en") for k in ("thang", "qua_po", "theo_vat_tu")}


class _CauLoi(Exception):
    """Loi mang cau nguoi dung: cau lay tu khung_tra_loi theo MA (tu_ma) — hoac cap (vi, en[, ko]) viet san (test).
    cau(locale) chon dung ngon ngu qua MOT ham ktl; cau ko chua co (cap viet san) lui ve en nhu cu."""

    def __init__(self, vi: str, en: str, ly_do: str = "", ko: Optional[str] = None):
        self.vi, self.en, self.ko, self.ly_do = vi, en, ko, ly_do
        super().__init__(ly_do or vi)

    @classmethod
    def tu_ma(cls, ma: str, ly_do: str = "", **tham_so: Any) -> "_CauLoi":
        return cls(ktl.cau(ma, "vi", **tham_so), ktl.cau(ma, "en", **tham_so), ly_do, ktl.cau(ma, "ko", **tham_so))

    def cau(self, locale: Any) -> str:
        if ktl.ngon_ngu(locale) == 2 and self.ko:
            return self.ko
        return ktl.chon_cap(self.vi, self.en, locale)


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
    # locale rong -> vi; kieu khac chuoi (True, 5...) khong phai locale -> la -> en, nhu cu
    loc = locale or "vi"
    return ktl.cau("tv_kho_hong", loc if isinstance(loc, str) else "?")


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
    nguon = T("tv_nguon", ngay=_dd(snap, vi), code=code)
    L: List[str] = []
    po, vt, sp = out.get("po"), out.get("nhan_vt"), out.get("nhan_sp")
    if out.get("chieu") == "nguoc":
        L.append(T("tv_nguoc_tieu_de", ma=ma, code=code))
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
        L.append(T("tv_xuoi_tieu_de", loai=loai, ma=ma, code=code))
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


# ----------------------------------------------------------------------------- chay
async def chay(plan: Dict[str, Any]) -> Dict[str, Any]:
    """plan {'filters': {'factoryCode': routing}, 'auth': {...}, 'locale', 'args': {chieu, ten, ma}} ->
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
    routing = f.get("factoryCode")
    if not isinstance(routing, str) or not routing.strip():
        raise TruyVetVeDuongCu.tu_ma("tv_thieu_nha_may", "thieu_nha_may")
    routing = routing.strip().upper()
    chieu, ten, ma = args.get("chieu"), args.get("ten"), args.get("ma")
    if (chieu, ten) not in dw_reader.TRUY_VET_CHIEU:
        raise TruyVetVeDuongCu.tu_ma("tv_tham_so", "tham_so")
    try:
        tv._kiem_ma(ma, ten)
    except tv.TruyVetError:
        # app.py da hoi lai ma hong truoc khi toi day; con lot la tham so hong -> cau co dinh, 0 SQL
        raise TruyVetTraLoi.tu_ma("tv_ma_hong", "ma_hong", n=tv.MA_DAI_TOI_DA) from None
    vi_ma = (ten, ma)

    # B62y: mot luat token moi cua — gui ma hong -> TokenHong (nhu 4 execute), khong phai "khong_token"
    token = auth_plan.token_nguoi_hoi(plan)
    if not dw_reader.enabled():
        raise TruyVetVeDuongCu.tu_ma("tv_kho_tat", "kho_tat")
    if not is_production(routing):
        raise TruyVetVeDuongCu.tu_ma("tv_routing_test", "routing_test", routing=routing)
    if not token:
        raise TruyVetVeDuongCu.tu_ma("tv_khong_token", "khong_token")
    svc = get_supply_service()
    thang = gio_vn.hom_nay().strftime("%Y-%m")
    # Kiem token TRUOC khi doc kho (nhu hoi_sau): token bi tu choi thi 0 cau SQL kho
    try:
        ok = await svc._token_ok(routing, token, thang)
    except MesAuthError as e:
        if la_loi_token(e):  # B62d: token het han/hong thi nem lai de app.py gan nhan (403 thieu quyen that giu cach cu)
            raise
        ok = None
    if not ok:
        raise TruyVetVeDuongCu.tu_ma("tv_token_tu_choi", "token_tu_choi" if ok is None else "token_chua_xac_nhan")

    st: Dict[str, Any] = {}

    async def period(code: str, _month: str):
        # Truy vet khong theo ky: chi lay ngay ban sao de ghi nguon. Luon tra mot ky (None = "kho loi" o _dw_checked)
        snap = await dw_reader.snapshot_date(code)
        st["snap"] = snap
        d = snap or gio_vn.hom_nay()
        return {"start_vn": d, "end_vn": d}

    async def read(code: str, _month: str):
        # code = ma goc cua routing (TMS -> FAC01): thu vien chi tra nha may do -> nhan nha may kia khong lot ra
        return await dw_reader.truy_vet(code, chieu, ma, ten)

    try:
        res = await svc._dw_checked(plan, routing, thang, read, period)
    except MesAuthError as e:
        if la_loi_token(e):
            raise
        res = None
    if res is None:
        raise TruyVetVeDuongCu.tu_ma("tv_kho_loi", "kho_loi")
    code, _rng, got = res
    if not isinstance(got, dict) or got.get("trang_thai") not in ("ok", "khong_tim_thay", "khong_noi_duoc"):
        raise TruyVetVeDuongCu.tu_ma("tv_ket_qua_la", "ket_qua_la")
    if got["trang_thai"] != "ok":
        logger.info("[DW] truy vet %s %s %s: %s", chieu, ten, code, got["trang_thai"])
        raise _tra_loi_loi(got, vi_ma)
    snap = st.get("snap")
    rows = phang_hoa(got, vi)
    text = cau_tra_loi(got, code, snap, vi)
    logger.info("[DW] truy vet %s %s %s (%s): %d dong", chieu, ten, code, routing, len(rows))
    return {"chat_text": text, "rows": rows, "factory": code, "snapshot": _d(snap)}

