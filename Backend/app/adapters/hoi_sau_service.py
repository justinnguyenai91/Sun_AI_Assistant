# -*- coding: utf-8 -*-
"""B11b2 — cong chat cho hoi sau (app/dw/hoi_sau.phan_tich qua dw_reader.hoi_sau).

Vi sao co lop nay: phan_tich tra mot dict long nhau (hai bang nghi pham, lich / nhan luc, walk). Chat can BANG
PHANG (moi dong mot khoi hien thi, cot 'section' de response_blocks tach bang) + ghi chu nguon. Moi so lay nguyen tu
phan_tich, o day chi doi NaN / vo cung thanh None va gan nhan.

Cong vao kho (chu SP 30/09 + B10b2 + B10d): dung chung supply_service._dw_checked — token MES nguoi hoi, routing
production, DW_READ_ENABLED. Khong du dieu kien / kho loi -> HoiSauVeDuongCu: app.py tra loi nhu cau "hoi ve bang vua
xem" cu kem mot cau ghi chu (khong co API MES tuong ung de hoi sau).

Ky hoi so voi ngay ban sao kho (H7=a, chu SP 05/10):
  * d1 >= ngay ban sao -> cat d1 = ban sao - 1 (ngay ban sao chup giua ngay, chua du), ghi ro ky da cat.
  * d0 > ban sao - 1   -> tu choi, neu ngay ban sao (khong co ngay nao trong kho).
Khac B09d1 (chi thang da dong): hoi sau cho phep thang mo vi khong co API nao tra loi duoc cau nay.
"""
import logging
import math
import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from . import data_notes
from .errors import MesAuthError, la_loi_token
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

LINE_DAI_TOI_DA = 40
_NGAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class HoiSauVeDuongCu(Exception):
    """Khong doc kho duoc -> app.py tra loi theo duong about_result cu, them ghi chu (vi, en)."""

    def __init__(self, vi: str, en: str, ly_do: str = ""):
        self.vi, self.en, self.ly_do = vi, en, ly_do
        super().__init__(ly_do or vi)


class HoiSauTraLoi(Exception):
    """Cau tra loi co dinh khong qua LLM (tu choi ky sau ban sao, line khong ro): app.py in nguyen van."""

    def __init__(self, vi: str, en: str, ly_do: str = ""):
        self.vi, self.en, self.ly_do = vi, en, ly_do
        super().__init__(ly_do or vi)


# ----------------------------------------------------------------------------- nhan
LOAI_VI = {"symptom": "Lỗi sản phẩm", "part_material": "Linh kiện", "equipment": "Máy",
           "work_station": "Trạm"}
LOAI_EN = {"symptom": "Product defect", "part_material": "Part / material", "equipment": "Machine",
           "work_station": "Work station"}
# Don vi cua tu so / ty le: loi linh kien la LUONG VAT TU (met / kg / cai tuy vat tu) chia san luong, khac han "so sp
# loi" -> hai bang, khong cong / xep chung (B11b1)
DON_VI = {"symptom": ("sp lỗi / sp", "defective pcs / pcs"),
          "part_material": ("lượng vật tư (m/kg/cái) / sp", "material qty (m/kg/pcs) / pcs"),
          "equipment": ("phút dừng / phút KH", "stop min / planned min"),
          "work_station": ("phút dừng / phút KH", "stop min / planned min")}
SECTION_LOI_SP, SECTION_LINH_KIEN, SECTION_DUNG, SECTION_LICH = (
    "nghi_pham_loi", "nghi_pham_linh_kien", "nghi_pham_dung", "lich_nhan_luc")


def _f(v: Any) -> Optional[float]:
    """So huu han hoac None: NaN / vo cung khong duoc hien (JSON khong chua NaN, sap xep / doc sai)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _dd(d: Any) -> str:
    return d.strftime("%d/%m/%Y") if isinstance(d, date) else str(d or "")


def _ddmm(d: Any) -> str:
    return d.strftime("%d/%m") if isinstance(d, date) else ""


def ma_hop_le(v: Any) -> bool:
    """Ma line / model di vao SQL qua $n: chan rong, qua dai, ky tu dieu khien (Cc) va surrogate le (Cs)."""
    return (isinstance(v, str) and 1 <= len(v.strip()) <= LINE_DAI_TOI_DA
            and not any(unicodedata.category(c) in ("Cc", "Cs") for c in v))


def _ngay(v: Any) -> Optional[date]:
    s = str(v or "").strip()[:10]
    if not _NGAY_RE.match(s):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _vi(plan: Dict[str, Any]) -> bool:
    return not str(plan.get("locale") or "vi").lower().startswith(("en", "ko"))


# ----------------------------------------------------------------------------- ky (H7=a)
def cat_ky(d0: date, d1: date, snap: Optional[date]) -> Dict[str, Any]:
    """{'tu_choi': 'khong_ro_ban_sao' | 'sau_ban_sao'} hoac {'d1': ngay cuoi da cat, 'cat': bool}. Thuan de test."""
    if snap is None:
        return {"tu_choi": "khong_ro_ban_sao"}
    han = snap - timedelta(days=1)
    if d0 > han:
        return {"tu_choi": "sau_ban_sao", "han": han}
    return {"d1": min(d1, han), "cat": d1 > han, "han": han}


# ----------------------------------------------------------------------------- phang hoa
def _dong_nghi_pham(ds: List[dict], section: str, chi_so: str, line: str, model: Optional[str],
                    vi: bool) -> List[Dict[str, Any]]:
    out = []
    for i, x in enumerate(ds or []):
        loai = str(x.get("loai") or "")
        walk = (x.get("bang_chung") or {}).get("walk") or []
        toi = [w.get("toi_tu_nut_dau") for w in walk]
        r: Dict[str, Any] = {"section": section, "lineCode": line}
        if model and chi_so == "loi":
            r["modelCode"] = model
        r.update({
            "rank": i + 1,
            "suspect_type": (LOAI_VI if vi else LOAI_EN).get(loai, loai),
            # Ma NULL = dong fact khong ghi ma (khong phai ma rong that) -> noi ro thay vi o trong
            "code": x.get("ma") if x.get("ma") is not None else ("(không ghi mã)" if vi else "(no code)"),
            "score": _f(x.get("chenh_lech")),
            "period_rate": _f(x.get("ty_le_ky")),
            "baseline_rate": _f(x.get("ty_le_nen")),
            "ratio": _f(x.get("he_so")),
            "period_qty": _f(x.get("so_ky")),
            "baseline_qty": _f(x.get("so_nen")),
            "unit": DON_VI.get(loai, ("", ""))[0 if vi else 1],
            "enough_sample": bool(x.get("du_mau")),
            # Khong co nut graph -> None (khong biet), khong phai False (khong noi)
            "reached_from_line": (any(t is True for t in toi) if toi else None),
            "evidence_edges": sum(len(w.get("canh") or []) for w in walk),
        })
        out.append(r)
    return out


def _dong_lich(lich: Dict[str, Any], ky: List[date], nen: List[date], line: str, vi: bool) -> List[Dict[str, Any]]:
    out = []
    for nhan, k, (a, b) in (("Kỳ xét" if vi else "Period", "ky", ky), ("Nền 28 ngày" if vi else "28-day baseline",
                                                                       "nen", nen)):
        t = lich.get(k) or {}
        out.append({
            "section": SECTION_LICH, "lineCode": line,
            "window": "%s %s–%s" % (nhan, _ddmm(a), _ddmm(b)),
            "days": t.get("so_ngay"),
            "days_with_calendar": t.get("ngay_co_lich"),
            "days_without_calendar": len(t.get("ngay_khong_lich") or []),
            "plan_minutes_avg": _f(t.get("phut_tb_ngay_co_lich")),
            "overtime_minutes_avg": _f(t.get("tang_ca_tb_ngay")),
            "shifts": ", ".join(str(c) for c in (t.get("cac_ca") or [])),
            "staffed_days": t.get("ngay_co_nguoi_truc"),
            "headcount_avg": _f(t.get("nguoi_truc_tb_ngay_co_truc")),
            "staffing_coverage": _f(t.get("do_phu_nguoi_truc")),
            "output_qty": _f(t.get("san_luong")),
        })
    return out


def phang_hoa(out: Dict[str, Any], vi: bool = True) -> List[Dict[str, Any]]:
    """Ket qua phan_tich -> danh sach dong phang (cot 'section' tach bang). Thuan de test."""
    chi_so = out.get("chi_so")
    line = str(out.get("line_code") or "")
    model = out.get("model_code")
    rows: List[Dict[str, Any]] = []
    if chi_so == "loi":
        rows += _dong_nghi_pham(out.get("nghi_pham"), SECTION_LOI_SP, chi_so, line, model, vi)
        rows += _dong_nghi_pham(out.get("nghi_pham_linh_kien"), SECTION_LINH_KIEN, chi_so, line, model, vi)
    else:
        rows += _dong_nghi_pham(out.get("nghi_pham"), SECTION_DUNG, chi_so, line, model, vi)
    rows += _dong_lich(out.get("lich_nhan_luc") or {}, list(out.get("ky") or [None, None]),
                       list(out.get("nen") or [None, None]), line, vi)
    return rows


# ----------------------------------------------------------------------------- chay
async def chay(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """execution_plan (adapter hoi_sau) -> dong phang. Khong doc duoc kho -> HoiSauVeDuongCu; ky sau ban sao /
    line khong ro -> HoiSauTraLoi."""
    from app.planner.factory_registry import is_production

    from . import auth_plan, dw_reader, mes_token
    from .supply_service import get_supply_service

    f = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    vi = _vi(plan)
    routing = f.get("factoryCode")
    # Thieu nha may -> KHONG lui ve FAC01 / EXTERNAL_API_BASE_URL (so test tra cho cau hoi production)
    if not isinstance(routing, str) or not routing.strip():
        raise HoiSauVeDuongCu("Chưa rõ nhà máy nên chưa phân tích nguyên nhân trên kho.",
                              "The factory is unknown, so the root-cause analysis was not run.", "thieu_nha_may")
    routing = routing.strip().upper()
    chi_so = str(f.get("chiSo") or "").strip().lower()
    if chi_so not in ("loi", "dung"):
        # LLM chon hoi_sau ma khong dien chi_so -> doc lai tu cau goc bang cung luat cua tool_selector
        from app.planner.tool_selector import hoi_sau_plan

        p = hoi_sau_plan(str(plan.get("raw_query") or ""), {})
        chi_so = ((p or {}).get("args") or {}).get("chi_so") or ""
    line = f.get("lineCode")
    line = line.strip().upper() if isinstance(line, str) else line
    model = f.get("modelCode")
    model = model.strip() if isinstance(model, str) and model.strip() else None
    d0, d1 = _ngay(f.get("from")), _ngay(f.get("to"))
    if chi_so not in ("loi", "dung") or not ma_hop_le(line) or (model is not None and not ma_hop_le(model)) \
            or d0 is None or d1 is None or d0 > d1:
        # app.py da hoi lai thieu line / ky truoc khi toi day; con lot la tham so hong -> duong cu, khong 500
        raise HoiSauVeDuongCu("Câu hỏi nguyên nhân thiếu chỉ số, line hoặc kỳ hợp lệ nên chưa phân tích trên kho.",
                              "The root-cause question lacks a valid metric, line or period.", "tham_so")
    from app.dw.hoi_sau import KY_TOI_DA_NGAY

    so_ngay = (d1 - d0).days + 1
    if so_ngay > KY_TOI_DA_NGAY:
        # Chan truoc kiem token / SQL: de lot xuong hs.kiem thi loi bi doi thanh DwUnavailable -> ghi chu "kho loi"
        # (sai ly do, nguoi hoi tuong kho hong)
        raise HoiSauTraLoi(
            "Kỳ hỏi %s–%s dài %d ngày, quá dài để phân tích nguyên nhân (tối đa %d ngày). Bạn hỏi kỳ ngắn hơn nhé."
            % (_dd(d0), _dd(d1), so_ngay, KY_TOI_DA_NGAY),
            "The period %s–%s is %d days, too long for root-cause analysis (maximum %d days). Please ask for a "
            "shorter period." % (_dd(d0), _dd(d1), so_ngay, KY_TOI_DA_NGAY), "ky_qua_dai")

    # Ly do cu the cho ghi chu (cung dieu kien _dw_checked; _dw_checked van la cong quyet dinh)
    # B62y: mot luat token moi cua — gui ma hong -> TokenHong (nhu 4 execute), khong phai "khong_token"
    token = auth_plan.token_nguoi_hoi()
    if not dw_reader.enabled():
        raise HoiSauVeDuongCu("Phân tích nguyên nhân cần kho dữ liệu, kho đang tắt.",
                              "Root-cause analysis needs the data warehouse, which is turned off.", "kho_tat")
    if not is_production(routing):
        raise HoiSauVeDuongCu("Phân tích nguyên nhân chỉ chạy trên kho bản sao MES production (TMS / DJVN), "
                              "không chạy cho %s." % routing,
                              "Root-cause analysis only runs on the MES production copy (TMS / DJVN), not %s."
                              % routing, "routing_test")
    if not token:
        raise HoiSauVeDuongCu("Phân tích nguyên nhân cần token MES của người hỏi để xác nhận quyền xem dữ liệu.",
                              "Root-cause analysis needs the asker's MES token to confirm access.", "khong_token")
    svc = get_supply_service()
    thang = d1.strftime("%Y-%m")
    # Kiem token TRUOC khi doc kho (khong song song nhu _dw_checked): token bi tu choi thi 0 cau SQL kho. Lan kiem
    # dat duoc cache 10 phut nen lan kiem trong _dw_checked ngay sau khong goi MES lan hai.
    try:
        ok = await svc._token_ok(routing, token, thang)
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except MesAuthError as e:
        if la_loi_token(e):  # B62d: token het han/hong thi nem lai de app.py gan nhan (403 thieu quyen that giu cach cu)
            raise
        ok = None
    if not ok:
        raise HoiSauVeDuongCu("MES không xác nhận quyền xem dữ liệu của token này nên chưa đọc kho để phân tích "
                              "nguyên nhân.", "The MES did not confirm this token's access, so the warehouse was "
                              "not read.", "token_tu_choi" if ok is None else "token_chua_xac_nhan")

    st: Dict[str, Any] = {}

    async def period(code: str, _month: str):
        snap = await dw_reader.snapshot_date(code)
        st["snap"] = snap
        st.update(cat_ky(d0, d1, snap))
        # Luon tra mot ky (khong None): None bi _dw_checked gop chung voi "kho loi" -> mat ly do tu choi
        return {"start_vn": d0, "end_vn": st.get("d1") or d0, "snapshot": _ddmm(snap)}

    async def read(code: str, _month: str):
        if st.get("tu_choi"):
            return {"tu_choi": st["tu_choi"]}  # khong chay SQL hoi sau
        try:
            return await dw_reader.hoi_sau(code, chi_so, line, model, d0, st["d1"])
        except dw_reader.DwLineKhongRo as e:
            # Bat o day: _read_dw nuot moi DwUnavailable thanh "ve API" -> mat danh sach id
            return {"line_khong_ro": list(e.ids)}

    try:
        res = await svc._dw_checked(plan, routing, thang, read, period)
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except MesAuthError as e:
        if la_loi_token(e):
            raise
        res = None
    if res is None:
        raise HoiSauVeDuongCu("Không đọc được kho dữ liệu lúc này nên chưa phân tích được nguyên nhân.",
                              "The data warehouse could not be read right now, so no root-cause analysis.",
                              "kho_loi")
    code, _rng, got = res
    snap = st.get("snap")
    if not isinstance(got, dict) or got.get("tu_choi") == "khong_ro_ban_sao":
        raise HoiSauVeDuongCu("Không xác định được ngày bản sao kho %s nên chưa cắt được kỳ hỏi." % code,
                              "The warehouse copy date of %s is unknown, so the period cannot be checked." % code,
                              "khong_ro_ban_sao")
    if got.get("tu_choi") == "sau_ban_sao":
        han = st.get("han")
        raise HoiSauTraLoi(
            "Kỳ hỏi %s–%s nằm sau ngày bản sao kho %s (%s, chụp ngày %s): kho chỉ có số tới hết %s. "
            "Bạn hỏi kỳ kết thúc trước hoặc bằng %s nhé." % (_dd(d0), _dd(d1), code, routing, _dd(snap), _dd(han),
                                                              _dd(han)),
            "The period %s–%s is after the warehouse copy date of %s (%s, taken %s): data only runs through %s. "
            "Please ask for a period ending on or before %s." % (_dd(d0), _dd(d1), code, routing, _dd(snap),
                                                                _dd(han), _dd(han)), "sau_ban_sao")
    if "line_khong_ro" in got:
        ids = got["line_khong_ro"]
        if not ids:
            raise HoiSauTraLoi(
                "Không tìm thấy line %s (đang dùng) trong đồ thị kho %s — kiểm tra lại mã line." % (line, code),
                "Line %s (active) was not found in the %s warehouse graph — please check the line code."
                % (line, code), "line_0_nut")
        raise HoiSauTraLoi(
            "Line %s ứng với %d nút line đang dùng trong kho %s: %s — chưa chọn được nút nào, không đoán. "
            "Báo quản trị Sun kiểm tra mã trùng." % (line, len(ids), code, ", ".join(str(i) for i in ids)),
            "Line %s matches %d active line nodes in the %s warehouse: %s — not guessing. Please ask the Sun "
            "administrator to check the duplicate code." % (line, len(ids), code, ", ".join(str(i) for i in ids)),
            "line_nhieu_nut")

    d1_that = st.get("d1") or d1
    rows = phang_hoa(got, vi)
    data_notes.mark_note(
        "Nguồn: kho bản sao %s (%s), có thể lệch MES nếu dữ liệu được sửa sau ngày đó. Kỳ xét %s–%s so với nền "
        "28 ngày liền trước." % (_ddmm(snap), code, _dd(d0), _dd(d1_that)),
        "Source: warehouse copy of %s (%s); may differ from the MES if data was edited after that date. Period "
        "%s–%s vs the preceding 28-day baseline." % (_ddmm(snap), code, _dd(d0), _dd(d1_that)))
    if st.get("cat"):
        data_notes.mark_note(
            "Kỳ hỏi tới %s vượt ngày bản sao kho %s → chỉ tính tới %s (ngày bản sao − 1)."
            % (_dd(d1), _dd(snap), _dd(d1_that)),
            "The period runs to %s, past the warehouse copy date %s → computed only through %s (copy date − 1)."
            % (_dd(d1), _dd(snap), _dd(d1_that)))
    if chi_so == "loi":
        data_notes.mark_note(
            "Lỗi sản phẩm (số sp lỗi) và linh kiện (lượng vật tư m/kg/cái) khác đơn vị → hai bảng xếp hạng riêng, "
            "không cộng chung.",
            "Product defects (defective pcs) and parts (material qty m/kg/pcs) use different units → two separate "
            "rankings, never added together.")
    trong = [(SECTION_LOI_SP, "lỗi sản phẩm", "product defect")] if chi_so == "loi" else \
        [(SECTION_DUNG, "dừng máy", "downtime")]
    if chi_so == "loi":
        trong.append((SECTION_LINH_KIEN, "linh kiện", "part"))
    for sec, ten_vi, ten_en in trong:
        if not any(r.get("section") == sec for r in rows):
            # Bang rong noi ro, khong in "0" (0 dong != 0 su kien da kiem)
            data_notes.mark_note("Không có nghi phạm %s nào trong kỳ (kho không có dòng %s cho line %s)."
                                 % (ten_vi, ten_vi, line),
                                 "No %s suspects in the period (no %s rows in the warehouse for line %s)."
                                 % (ten_en, ten_en, line))
    for g in (got.get("ghi_chu") or [])[1:]:
        # ghi_chu[0] la ghi chu ky thuat ve khoa line (luon co); cac muc sau (loc model, walk bi cat, model khong
        # co nut song) thay doi cach doc bang -> hien
        data_notes.mark_note(str(g), str(g))
    logger.info("[DW] hoi sau %s %s (%s) line %s model %s %s..%s: %d dong (ban sao %s)", chi_so, code, routing,
                line, model, d0, d1_that, len(rows), _ddmm(snap) or "?")
    return rows
