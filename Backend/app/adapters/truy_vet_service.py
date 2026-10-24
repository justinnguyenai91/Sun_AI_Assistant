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

from .errors import MesAuthError, la_loi_token
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

# So muc liet ke trong cau tra loi moi buoc; day du nam o bang (toi da tran cua thu vien)
LIET_KE_TOI_DA = 10
SEC_NHAN_SP, SEC_PO, SEC_LINE_MODEL, SEC_NHAN_VT, SEC_VAT_TU, SEC_NCC = (
    "truy_vet_nhan_sp", "truy_vet_po", "truy_vet_line_model", "truy_vet_nhan_vt", "truy_vet_vat_tu", "truy_vet_ncc")

DO_CHAC_VI = {"thang": "chắc chắn (nối thẳng)",
              "qua_po": "có thể đã dùng (đã xuất cho PO, không chắc lắp vào đúng sản phẩm)",
              "theo_vat_tu": "NCC giao vật tư này, không biết lô nào"}
DO_CHAC_EN = {"thang": "certain (direct link)",
              "qua_po": "may have been used (issued to the PO, not proven to be in this exact product)",
              "theo_vat_tu": "the supplier delivers this material; which lot is unknown"}


class TruyVetVeDuongCu(Exception):
    """Khong doc kho duoc -> app.py tra loi theo duong cu, them ghi chu (vi, en)."""

    def __init__(self, vi: str, en: str, ly_do: str = ""):
        self.vi, self.en, self.ly_do = vi, en, ly_do
        super().__init__(ly_do or vi)


class TruyVetTraLoi(Exception):
    """Cau tra loi co dinh khong qua LLM (khong tim thay, khong noi duoc, ma hong): app.py in nguyen van."""

    def __init__(self, vi: str, en: str, ly_do: str = ""):
        self.vi, self.en, self.ly_do = vi, en, ly_do
        super().__init__(ly_do or vi)


# B10b-2d: ly do ve duong cu khi CONG KHO hong (kho tat / loi ket noi / DwUnavailable / snapshot thieu / ket qua la).
# Khac cac ly do con lai (thieu nha may, tham so, token...) la loi cua cau hoi: o day khong co du lieu nao de
# hoi-dap tren bang cu, nen app.py in cau co dinh nay, KHONG goi LLM (LLM de bia chuoi truy vet).
LY_DO_KHO_HONG = frozenset({"kho_tat", "kho_loi", "ket_qua_la"})
GHI_CHU_KHO_HONG = {
    "vi": "Không đọc được kho dữ liệu lúc này nên chưa truy vết được. Mình không đoán chuỗi truy vết khi chưa có dữ liệu; "
          "bạn thử lại sau nhé.",
    "en": "The trace cannot be run right now because the data warehouse is unreadable. I will not guess a trace "
          "chain without data; please try again later.",
    "ko": "데이터 웨어하우스를 읽을 수 없어 지금은 추적할 수 없습니다. 데이터 없이 추적 경로를 추측하지 않습니다. "
          "잠시 후 다시 시도해 주세요.",
}


def ghi_chu_kho_hong(locale: Any) -> str:
    """Cau co dinh (vi/en/ko) khi cong kho hong; locale la -> en (nhu cac cau co dinh khac)."""
    loc = str(locale or "vi").lower()
    return GHI_CHU_KHO_HONG["vi" if loc.startswith("vi") else "ko" if loc.startswith("ko") else "en"]


# ----------------------------------------------------------------------------- tien ich
def _vi(locale: Any) -> bool:
    return not str(locale or "vi").lower().startswith(("en", "ko"))


def _d(v: Any) -> Optional[str]:
    """Ngay -> 'YYYY-MM-DD' (JSON / cot date); None giu None."""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return None if v is None else str(v)


def _dd(v: Any, vi: bool = True) -> str:
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    return "ngày không rõ" if vi else "unknown date"


def _ten(x: Dict[str, Any]) -> str:
    """'MA (ten)' cho liet ke; nut khong co ma trong danh muc -> 'id <so>' (khong bia ten)."""
    code, name = x.get("code"), x.get("name")
    s = str(code) if code is not None else "id %s" % x.get("id")
    if name and name != code:
        s += " (%s)" % name
    return s


def _liet_ke(items: List[str], vi: bool) -> str:
    """Liet ke toi da LIET_KE_TOI_DA muc khong trung (giu thu tu), con lai noi so."""
    seen: List[str] = []
    for s in items:
        if s not in seen:
            seen.append(s)
    head = ", ".join(seen[:LIET_KE_TOI_DA])
    if len(seen) > LIET_KE_TOI_DA:
        head += (" … và %d mục khác (xem bảng)" if vi else " … and %d more (see table)") % (len(seen) - LIET_KE_TOI_DA)
    return head


def _cat(b: Optional[Dict[str, Any]], vi: bool) -> str:
    """Hau to 'da cat' cua mot buoc: khong bao gio de nguoi doc tuong so dem la day du."""
    if not b or not b.get("bi_cat"):
        return ""
    return (" — **đã cắt**: chỉ lấy %d mục đầu, kho có nhiều hơn" if vi else
            " — **truncated**: only the first %d items, the warehouse has more") % b.get("tran", 0)


def _nut(b: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return list((b or {}).get("nut") or [])


def _dc(b: Optional[Dict[str, Any]], vi: bool) -> str:
    k = (b or {}).get("do_chac")
    return (DO_CHAC_VI if vi else DO_CHAC_EN).get(k, k or "")


# ----------------------------------------------------------------------------- bang phang
def phang_hoa(out: Dict[str, Any], vi: bool = True) -> List[Dict[str, Any]]:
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
    for key, nhan_vi, nhan_en in (("line", "Line", "Line"), ("model", "Model", "Model")):
        b = out.get(key)
        for x in _nut(b):
            rows.append({"section": SEC_LINE_MODEL, "po_code": po_ma.get(x.get("po_id")),
                         "dim_kind": nhan_vi if vi else nhan_en, "dim_code": x.get("code"), "dim_name": x.get("name"),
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
def _dong_dm(out: Dict[str, Any], vi: bool) -> List[str]:
    ra = []
    for key, nhan in (("line", "Line"), ("model", "Model")):
        b = out.get(key)
        ds = [_ten(x) for x in _nut(b)]
        if ds:
            ra.append("- %s: %s — %s%s" % (nhan, _liet_ke(ds, vi), _dc(b, vi), _cat(b, vi)))
    return ra


def cau_tra_loi(out: Dict[str, Any], code: str, snap: Optional[date], vi: bool = True) -> str:
    """Cau tra loi dung bang ma tu ket qua trang_thai 'ok'. Moi ma / so dem lay tu `out`. Thuan de test."""
    ma = out.get("label_no") or out.get("lot_no")
    nguon = ("_Nguồn: kho bản sao %s (%s), có thể lệch MES nếu dữ liệu được sửa sau ngày đó._"
             % (_dd(snap, True), code) if vi else "_Source: warehouse copy of %s (%s); may differ from the MES if data was edited after that "
                        "date._" % (_dd(snap, False), code))
    L: List[str] = []
    po, vt, sp = out.get("po"), out.get("nhan_vt"), out.get("nhan_sp")
    if out.get("chieu") == "nguoc":
        L.append(("**Truy vết ngược nhãn sản phẩm `%s` (%s):**" if vi else
                  "**Backward trace of product label `%s` (%s):**") % (ma, code))
        L.append(("- Nhãn SP: %d nút%s" if vi else "- Product label: %d node(s)%s") % (len(_nut(sp)), _cat(sp, vi)))
        L.append(("- PO: %s — %s%s" if vi else "- PO: %s — %s%s")
                 % (_liet_ke([_ten(x) for x in _nut(po)], vi), _dc(po, vi), _cat(po, vi)))
        L += _dong_dm(out, vi)
        lo = list(out.get("lo") or [])
        if _nut(vt):
            L.append(("- Nhãn vật tư / lô đã xuất cho PO: %d nhãn, %d lô (%s) — **%s**%s" if vi else
                      "- Material labels / lots issued to the PO: %d label(s), %d lot(s) (%s) — **%s**%s")
                     % (len(_nut(vt)), len(lo), _liet_ke(lo, vi) or "-", _dc(vt, vi), _cat(vt, vi)))
        else:
            L.append("- Nhãn vật tư / lô: không có trong kho" if vi else "- Material labels / lots: none in warehouse")
        mat = out.get("vat_tu")
        if _nut(mat):
            L.append(("- Vật tư: %d mã (%s)%s" if vi else "- Materials: %d code(s) (%s)%s")
                     % (len(_nut(mat)), _liet_ke([_ten(x) for x in _nut(mat)], vi), _cat(mat, vi)))
        ncc = out.get("ncc")
        if _nut(ncc):
            L.append(("- NCC: %d (%s) — %s%s" if vi else "- Suppliers: %d (%s) — %s%s")
                     % (len({x.get("id") for x in _nut(ncc)}), _liet_ke([_ten(x) for x in _nut(ncc)], vi),
                        _dc(ncc, vi), _cat(ncc, vi)))
        elif _nut(mat):
            L.append("- NCC: kho không có nhập mua cho các vật tư này" if vi else
                     "- Suppliers: no purchase receipts for these materials in the warehouse")
    else:
        loai = ("lô" if vi else "lot") if out.get("lot_no") is not None else ("nhãn vật tư" if vi else "material label")
        L.append(("**Truy vết xuôi %s `%s` (%s):**" if vi else "**Forward trace of %s `%s` (%s):**") % (loai, ma, code))
        L.append(("- Nhãn vật tư khớp: %d (%s)%s" if vi else "- Matching material labels: %d (%s)%s")
                 % (len(_nut(vt)), _liet_ke([str(x.get("code")) for x in _nut(vt)], vi), _cat(vt, vi)))
        L.append(("- PO đã nhận xuất: %s — **%s**%s" if vi else "- POs it was issued to: %s — **%s**%s")
                 % (_liet_ke([_ten(x) for x in _nut(po)], vi), _dc(po, vi), _cat(po, vi)))
        L += _dong_dm(out, vi)
        if _nut(sp):
            L.append(("- Nhãn SP của các PO đó: %d nhãn (%s) — mọi nhãn SP của PO, **%s**%s" if vi else
                      "- Product labels of those POs: %d label(s) (%s) — every product label of the PO, **%s**%s")
                     % (len(_nut(sp)), _liet_ke([str(x.get("code")) for x in _nut(sp)], vi), _dc(po, vi),
                        _cat(sp, vi)))
    for g in out.get("ghi_chu") or []:
        L.append(("_Ghi chú: %s_" if vi else "_Note: %s_") % g)
    L.append(nguon)
    return "\n".join(L)


def _tra_loi_loi(out: Dict[str, Any], vi_ma: str) -> TruyVetTraLoi:
    """khong_tim_thay / khong_noi_duoc -> cau co dinh kem ly_do NGUYEN VAN cua thu vien + goi y chieu kia (khong tu
    doi chieu: ma vua la nhan SP vua la nhan VT thi nguoi hoi chon)."""
    ly = str(out.get("ly_do") or "")
    tt = out.get("trang_thai")
    vi = ("Không truy vết được %s: %s." if tt == "khong_tim_thay" else "Không nối được chuỗi truy vết cho %s: %s.") \
        % (vi_ma, ly)
    en = ("Could not trace %s (warehouse reason): %s." if tt == "khong_tim_thay" else
          "Could not link the trace chain for %s (warehouse reason): %s.") % (vi_ma, ly)
    ma = out.get("label_no") or out.get("lot_no")
    if "dung truy xuoi" in ly:
        vi += " Bạn có thể hỏi: *nhãn VT %s dùng vào đâu*." % ma
        en += " You can ask: *where was material label %s used*." % ma
    elif "dung truy nguoc" in ly:
        vi += " Bạn có thể hỏi: *truy vết nhãn SP %s*." % ma
        en += " You can ask: *trace product label %s*." % ma
    return TruyVetTraLoi(vi, en, tt or "loi")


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
    vi = _vi(plan.get("locale"))
    routing = f.get("factoryCode")
    if not isinstance(routing, str) or not routing.strip():
        raise TruyVetVeDuongCu("Chưa rõ nhà máy nên chưa truy vết trên kho.",
                               "The factory is unknown, so the trace was not run.", "thieu_nha_may")
    routing = routing.strip().upper()
    chieu, ten, ma = args.get("chieu"), args.get("ten"), args.get("ma")
    if (chieu, ten) not in dw_reader.TRUY_VET_CHIEU:
        raise TruyVetVeDuongCu("Câu truy vết thiếu chiều / loại mã hợp lệ nên chưa đọc kho.",
                               "The trace request lacks a valid direction / code type.", "tham_so")
    try:
        tv._kiem_ma(ma, ten)
    except tv.TruyVetError:
        # app.py da hoi lai ma hong truoc khi toi day; con lot la tham so hong -> cau co dinh, 0 SQL
        raise TruyVetTraLoi("Mã cần truy vết không hợp lệ (rỗng, quá %d ký tự hoặc có ký tự điều khiển). Bạn gõ lại "
                            "đúng mã nhãn / lô nhé." % tv.MA_DAI_TOI_DA,
                            "The code to trace is invalid (empty, over %d characters or containing control "
                            "characters). Please retype the label / lot code." % tv.MA_DAI_TOI_DA, "ma_hong") from None
    vi_ma = ("lô '%s'" if ten == "lot_no" else "nhãn '%s'") % ma

    # B62y: mot luat token moi cua — gui ma hong -> TokenHong (nhu 4 execute), khong phai "khong_token"
    token = auth_plan.token_nguoi_hoi()
    if not dw_reader.enabled():
        raise TruyVetVeDuongCu("Truy vết nhãn / lô cần kho dữ liệu, kho đang tắt.",
                               "Label / lot tracing needs the data warehouse, which is turned off.", "kho_tat")
    if not is_production(routing):
        raise TruyVetVeDuongCu("Truy vết chỉ chạy trên kho bản sao MES production (TMS / DJVN), không chạy cho %s."
                               % routing, "Tracing only runs on the MES production copy (TMS / DJVN), not %s."
                               % routing, "routing_test")
    if not token:
        raise TruyVetVeDuongCu("Truy vết cần token MES của người hỏi để xác nhận quyền xem dữ liệu.",
                               "Tracing needs the asker's MES token to confirm access.", "khong_token")
    svc = get_supply_service()
    thang = gio_vn.hom_nay().strftime("%Y-%m")
    # Kiem token TRUOC khi doc kho (nhu hoi_sau): token bi tu choi thi 0 cau SQL kho
    try:
        ok = await svc._token_ok(routing, token, thang)
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except MesAuthError as e:
        if la_loi_token(e):  # B62d: token het han/hong thi nem lai de app.py gan nhan (403 thieu quyen that giu cach cu)
            raise
        ok = None
    if not ok:
        raise TruyVetVeDuongCu("MES không xác nhận quyền xem dữ liệu của token này nên chưa đọc kho để truy vết.",
                               "The MES did not confirm this token's access, so the warehouse was not read.",
                               "token_tu_choi" if ok is None else "token_chua_xac_nhan")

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
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except MesAuthError as e:
        if la_loi_token(e):
            raise
        res = None
    if res is None:
        raise TruyVetVeDuongCu("Không đọc được kho dữ liệu lúc này nên chưa truy vết được.",
                               "The data warehouse could not be read right now, so no trace.", "kho_loi")
    code, _rng, got = res
    if not isinstance(got, dict) or got.get("trang_thai") not in ("ok", "khong_tim_thay", "khong_noi_duoc"):
        raise TruyVetVeDuongCu("Kết quả truy vết từ kho không đọc được.", "The warehouse trace result was unreadable.",
                               "ket_qua_la")
    if got["trang_thai"] != "ok":
        logger.info("[DW] truy vet %s %s %s: %s", chieu, ten, code, got["trang_thai"])
        raise _tra_loi_loi(got, vi_ma)
    snap = st.get("snap")
    rows = phang_hoa(got, vi)
    text = cau_tra_loi(got, code, snap, vi)
    logger.info("[DW] truy vet %s %s %s (%s): %d dong", chieu, ten, code, routing, len(rows))
    return {"chat_text": text, "rows": rows, "factory": code, "snapshot": _d(snap)}

