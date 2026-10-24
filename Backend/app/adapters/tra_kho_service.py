# -*- coding: utf-8 -*-
"""B10s2b1 — cong chat cho tra_kho (LLM viet SQL tren kho sun_core qua tra_kho_llm.sinh_va_chay).

Chi chay khi TRA_KHO_CHAT bat (tool_selector loc cong cu khi tat). Thu tu kiem CO DINH, moi buoc that bai thi dung,
KHONG goi LLM viet SQL, KHONG doc kho:
  1. nha may: thieu / la -> ThieuNhaMay (app.py hoi lai), khong bao gio lui ve FAC01. Routing key (TMS / DJVN ...) doi
     sang ma goc kho (FAC01 / DJVN1) bang factory_registry.api_code — cung ham duong _dw_checked dung.
  2. is_production(routing): kho la ban sao MES PRODUCTION; routing test / cloud -> tu choi (sai nguon so).
  3. dw_reader.enabled().
  4. token MES nguoi hoi + supply_service._token_ok: MES phai xac nhan token xem duoc du lieu cua DUNG nha may (luat
     "Backend doc kho", docs/kho-du-lieu-MES.md). Khong token / bi tu choi / loi -> tu choi.
  (B10s2b2a) thieu / hong ky -> hoi lai (kiem ngay sau nha may); 5. moi thang trong ky phai DONG (dw_reader.month_closed)
     -> chua dong / lich kho khong doc duoc -> TraKhoVeDuongCu (app.py tra loi theo duong cu, kho khong doc).
     Lop sau: sinh_va_chay(han_thang) tu choi SQL co literal ky vuot thang dong cuoi; (B64-3) sinh_va_chay(tu_ngay,
     den_ngay) tu choi SQL co moc ky lech ky ke hoach -> hoi lai ky (ghi ro ky da hieu).
Chi khi qua het moi goi sinh_va_chay. Moi so trong bang la gia tri dong kho; giai_thich cua LLM co chu so thi bo.
Tu choi / hoi lai -> TraKhoTraLoi: cau co dinh, app.py in nguyen van (khong qua LLM tra loi).
"""
import logging
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.dw import gio_vn

from . import data_notes
from .errors import MesAuthError, ThieuNhaMay, la_loi_token
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

_VN = gio_vn.VN  # giu ten: test cu dung tks._VN
_NGAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Ky ke hoach: chi chu so ASCII (\d khop ca ٢ / ２), duoi gio tuy chon
_KY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9:.+\-Z]*)?")


class TraKhoTraLoi(Exception):
    """Cau tra loi co dinh (tu choi / hoi lai / kho khong co dong): app.py in nguyen van, khong qua LLM."""

    def __init__(self, vi: str, en: str, ly_do: str = ""):
        self.vi, self.en, self.ly_do = vi, en, ly_do
        super().__init__(ly_do or vi)


class TraKhoVeDuongCu(Exception):
    """B10s2b2a: ky hoi chua dong trong kho (hoac khong chung minh duoc da dong) -> app.py tra loi theo duong cu
    nhu HoiSauVeDuongCu, kem mot cau ghi chu (vi, en). Luat "ky mo di MES API, khong ghep kho voi API"."""

    def __init__(self, vi: str, en: str, ly_do: str = ""):
        self.vi, self.en, self.ly_do = vi, en, ly_do
        super().__init__(ly_do or vi)


def _bay_gio() -> datetime:
    """Gio VN hien tai — tach ham de test co dinh ngay (luat dong ky phu thuoc hom nay)."""
    # Goi qua module: test gia gio_vn.bay_gio thi ham nay cung theo
    return gio_vn.bay_gio()


def _ngay(v: Any) -> Optional[date]:
    """'YYYY-MM-DD' (cho phep duoi gio 'T..' / ' ..') -> date; sai dang / ngay khong co that / duoi la (ZWSP,
    surrogate, chu so khong ASCII) -> None: ky khong doc chac thi hoi lai, khong cat bo phan la roi doan."""
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not _KY_RE.fullmatch(s):
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def _ky(f: Dict[str, Any]) -> Optional[Tuple[date, date]]:
    """Ky [from, to] cua ke hoach; thieu / hong / dao nguoc -> None (hoi lai, khong tu lay thang hien tai)."""
    d0, d1 = _ngay(f.get("from")), _ngay(f.get("to"))
    if d0 is None or d1 is None or d0 > d1:
        return None
    return d0, d1


def thang_dong_cuoi(now_vn: datetime, snap: Optional[date]) -> Optional[str]:
    """Thang lich da dong muon nhat 'YYYY-MM' theo dung luat dw_reader.month_closed; khong co -> None.
    Thang M dong <=> ngay 1 thang M+1 <= min(hom nay, ngay ban sao) -> M = thang truoc thang cua min do."""
    from . import dw_reader

    if snap is None or not isinstance(snap, date) or not isinstance(now_vn, datetime):
        return None
    now_d = (now_vn.astimezone(_VN) if now_vn.tzinfo else now_vn).date()
    x = min(now_d, snap)
    y, m = (x.year - 1, 12) if x.month == 1 else (x.year, x.month - 1)
    han = "%04d-%02d" % (y, m)
    # Kiem lai bang chinh ham luat: lech luat (vd ai sua month_closed) thi khong tin phep tinh tay o tren
    return han if dw_reader.month_closed(han, now_vn, snap) else None


def _dd(d: date) -> str:
    return "%02d/%02d/%04d" % (d.day, d.month, d.year)


def _co_so(s: str) -> bool:
    return any(unicodedata.category(ch) == "Nd" for ch in s)


def _thang_kiem(f: Dict[str, Any]) -> str:
    """Thang gui kem lan kiem token (/stock-closing-report can month): ky nguoi hoi neu co, khong thi thang VN hien
    tai. Chi la tham so kiem quyen, khong loc so lieu."""
    to = f.get("to")
    if isinstance(to, str) and _NGAY_RE.match(to[:10]):
        return to[:7]
    return _bay_gio().strftime("%Y-%m")


def phang_hoa(cot: Any, dong: Any, gioi_han: int) -> List[Dict[str, Any]]:
    """cot + dong (list list) -> dong dict. Ten cot trung (SELECT a, a) them hau to _2, _3: dict gop mat cot.
    Sai hinh dang (cot khong phai list chuoi, dong lech so cot) -> ValueError: khong chac thi khong hien."""
    from .tra_kho import _gia_tri

    if not isinstance(cot, list) or not cot or not all(isinstance(c, str) for c in cot):
        raise ValueError("cot sai dang")
    if not isinstance(dong, list):
        raise ValueError("dong sai dang")
    ten: List[str] = []
    for c in cot:
        t, k = c, 2
        while t in ten:
            t, k = "%s_%d" % (c, k), k + 1
        ten.append(t)
    out: List[Dict[str, Any]] = []
    for d in dong[:gioi_han]:
        if not isinstance(d, (list, tuple)) or len(d) != len(ten):
            raise ValueError("dong lech so cot")
        out.append({t: _gia_tri(v) for t, v in zip(ten, d)})
    return out


def _tu_choi(ly_do: str, msg_vi: str, msg_en: str) -> TraKhoTraLoi:
    logger.info("[tra_kho] tu choi: %s", ly_do)
    return TraKhoTraLoi(msg_vi, msg_en, ly_do)


async def chay(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """execution_plan (adapter tra_kho) -> dong phang tu kho. Thieu / la nha may -> ThieuNhaMay; moi tu choi khac ->
    TraKhoTraLoi."""
    from app.planner.factory_registry import api_code, is_production
    from app.planner.tool_selector import tra_kho_chat_bat

    from . import auth_plan, dw_reader, mes_token, tra_kho_guard as guard, tra_kho_llm
    from .supply_service import get_supply_service

    if not tra_kho_chat_bat():
        # Co tat ma ke hoach van toi day (template con trong templates.yaml) -> chan, khong goi LLM / kho
        raise _tu_choi("co_tat", "Tra cứu kho tự do đang tắt.", "Free-form warehouse lookup is turned off.")
    f = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    # 1. nha may
    routing = f.get("factoryCode")
    if not isinstance(routing, str) or not routing.strip():
        raise ThieuNhaMay("tra_kho")
    routing = routing.strip().upper()
    code = api_code(routing)
    if code not in guard.NHA_MAY:
        # Ma la (ky tu vo hinh, chuoi bia) -> khong biet doc kho nao: hoi lai, khong doan
        logger.info("[tra_kho] ma nha may la %r -> hoi lai", routing[:40])
        raise ThieuNhaMay("tra_kho")
    # 1b. ky (B10s2b2a): thieu / hong -> hoi lai, khong doan thang hien tai (kiem thuan, chua cham MES / kho)
    ky = _ky(f)
    if ky is None:
        raise _tu_choi("thieu_ky",
                       "Bạn muốn tra kho cho kỳ nào? Ghi rõ tháng hoặc khoảng ngày đã đóng sổ, ví dụ *tháng 8/2026*.",
                       "Which period should I look up in the warehouse? Name a closed month or date range, e.g. "
                       "*August 2026*.")
    # 2. production
    if not is_production(routing):
        raise _tu_choi("routing_test",
                       "Tra cứu kho chỉ chạy trên bản sao MES production (TMS / DJVN), không chạy cho %s." % routing,
                       "Warehouse lookup only runs on the MES production copy (TMS / DJVN), not %s." % routing)
    # 3. kho bat
    if not dw_reader.enabled():
        raise _tu_choi("kho_tat", "Tra cứu kho cần kho dữ liệu, kho đang tắt.",
                       "Warehouse lookup needs the data warehouse, which is turned off.")
    # 4. quyen theo token nguoi hoi
    # B62y: mot luat token moi cua — gui ma hong -> TokenHong (nhu 4 execute), khong phai "khong_token"
    token = auth_plan.token_nguoi_hoi()
    if not token:
        raise _tu_choi("khong_token",
                       "Tra cứu kho cần token MES của người hỏi để xác nhận quyền xem dữ liệu.",
                       "Warehouse lookup needs the asker's MES token to confirm access.")
    try:
        ok = await get_supply_service()._token_ok(routing, token, _thang_kiem(f))
    except auth_plan.LOI_KHAI_BAO:
        raise  # BAI 54 v5: chua khai / tron / token hong khong phai "khong chung minh duoc quyen"
    except MesAuthError as e:
        if la_loi_token(e):  # B62d: token het han/hong thi nem lai de app.py gan nhan (403 thieu quyen that giu cach cu)
            raise
        ok = None
    except Exception as e:  # noqa: BLE001 — khong chung minh duoc quyen = khong doc kho
        logger.warning("[tra_kho] kiem token loi %s", type(e).__name__)
        ok = False
    if ok is not True:
        raise _tu_choi("token_tu_choi" if ok is None else "token_chua_xac_nhan",
                       "MES không xác nhận quyền xem dữ liệu của token này nên chưa đọc kho.",
                       "The MES did not confirm this token's access, so the warehouse was not read.")

    # 5. ky da dong (B10s2b2a): MOI thang trong ky phai dong theo luat dw_reader.month_closed (cung luat
    # calendar_range_closed, doc ngay ban sao MOT lan de vua kiem ky vua lay thang dong cuoi cho lop kiem SQL).
    # Lich kho khong doc duoc / trong -> khong chung minh duoc da dong -> duong cu, khong doc kho.
    d0, d1 = ky
    try:
        snap = await dw_reader.snapshot_date(code)
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # noqa: BLE001 — kho loi khi doc lich = khong chac
        logger.info("[tra_kho] khong doc duoc ngay ban sao %s: %s", code, type(e).__name__)
        snap = None
    if isinstance(snap, datetime):
        snap = snap.date()  # datetime >= date nem TypeError trong month_closed
    if not isinstance(snap, date):
        snap = None
    now = _bay_gio()
    han = thang_dong_cuoi(now, snap)
    if han is None or not all(dw_reader.month_closed(m, now, snap) for m in dw_reader.months_between(d0, d1)):
        logger.info("[tra_kho] %s ky %s..%s chua dong (thang dong cuoi %s) -> duong cu", code, d0, d1, han)
        if han is None:
            raise TraKhoVeDuongCu(
                "Chưa xác định được kỳ đã đóng sổ trong kho %s nên không tra kho cho kỳ %s–%s." % (code, _dd(d0),
                                                                                                  _dd(d1)),
                "The closed periods of the %s warehouse are unknown, so the warehouse was not used for %s–%s."
                % (code, _dd(d0), _dd(d1)), "ky_khong_ro")
        hy, hm = han.split("-")
        # B10s2b2b: ky vat moc (dau ky da dong, cuoi ky mo) -> goi y tach ky; khong tu tach (ghep so kho + API cam)
        tach_vi = tach_en = ""
        if "%04d-%02d" % (d0.year, d0.month) <= han:
            tach_vi = (" Muốn số phần đã đóng sổ từ kho thì bạn hỏi tách: tới hết tháng %s/%s, và phần sau hỏi riêng."
                       % (hm, hy))
            tach_en = (" For the closed part from the warehouse, ask separately: up to the end of %s/%s, then the "
                       "rest on its own." % (hm, hy))
        raise TraKhoVeDuongCu(
            "Kỳ %s–%s chưa đóng sổ trong kho %s (kho mới có số tới hết tháng %s/%s) nên không tra kho; số kỳ đang "
            "chạy lấy trực tiếp từ MES — bạn hỏi theo chỉ số cụ thể (sản lượng, lỗi, dừng máy, tồn kho...).%s"
            % (_dd(d0), _dd(d1), code, hm, hy, tach_vi),
            "The period %s–%s is not closed in the %s warehouse (closed through %s/%s), so the warehouse was not "
            "used; open-period figures come straight from the MES — ask for a specific metric (output, defects, "
            "downtime, stock...).%s" % (_dd(d0), _dd(d1), code, hm, hy, tach_en), "ky_mo")

    # Qua het cong moi goi LLM viet SQL; han_thang = lop kiem sau: literal ky trong SQL khong duoc vuot thang dong
    try:
        r = await tra_kho_llm.sinh_va_chay(plan.get("raw_query"), code, han_thang=han, tu_ngay=d0, den_ngay=d1)
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # noqa: BLE001 — sinh_va_chay hua khong nem; neu nem thi tra cau co dinh, khong 500
        logger.warning("[tra_kho] sinh_va_chay nem %s", type(e).__name__)
        r = {"ok": False, "ly_do": "ngoai le %s" % type(e).__name__}
    if not isinstance(r, dict):
        r = {"ok": False, "ly_do": "ket qua khong phai dict"}
    if not r.get("ok"):
        if r.get("can_hoi") == "factory":
            raise ThieuNhaMay("tra_kho")
        if r.get("vuot_ky"):
            # LLM viet SQL doc ky chua dong (du ke hoach noi ky da dong): cau SQL khong chay, ve duong cu
            logger.info("[tra_kho] %s: SQL vuot thang dong %s -> duong cu", code, han)
            hy, hm = han.split("-")
            raise TraKhoVeDuongCu(
                "Câu hỏi chạm tới kỳ chưa đóng sổ trong kho %s (kho mới có số tới hết tháng %s/%s) nên không tra "
                "kho; số kỳ đang chạy lấy trực tiếp từ MES." % (code, hm, hy),
                "The question reaches a period not yet closed in the %s warehouse (closed through %s/%s), so the "
                "warehouse was not used; open-period figures come straight from the MES." % (code, hm, hy),
                "sql_vuot_ky")
        if r.get("ky_lech"):
            # B64-3: SQL LLM viet lech ky ke hoach (sau 1 lan sua) -> khong chay; noi ro ky da hieu de nguoi hoi sua
            raise _tu_choi("ky_lech",
                           "Mình hiểu kỳ bạn hỏi là từ %s đến %s nhưng chưa viết được truy vấn kho khớp đúng kỳ này "
                           "nên chưa trả số. Bạn ghi rõ lại kỳ (từ ngày … đến ngày …, hoặc tháng …) giúp mình."
                           % (_dd(d0), _dd(d1)),
                           "I understood the period as %s to %s but could not write a warehouse query matching "
                           "exactly that period, so no figures are shown. Please restate the period (from … to …, "
                           "or a month)." % (_dd(d0), _dd(d1)))
        h = r.get("hoi_lai")
        if isinstance(h, str) and h.strip():
            # sinh_va_chay da loc chu so; loc lai o day vi cau nay in nguyen van cho nguoi dung
            h = h.strip()[:tra_kho_llm.MAX_GIAI_THICH]
            if _co_so(h):
                h = tra_kho_llm.HOI_LAI_CHUNG
            raise _tu_choi("hoi_lai", h, h)
        logger.info("[tra_kho] %s: khong ra so (%s)", code, str(r.get("ly_do") or "")[:300])
        raise _tu_choi("khong_ra_so",
                       "Chưa tra được kho cho câu này (không viết được truy vấn hợp lệ hoặc kho không đọc được). "
                       "Bạn thử hỏi rõ hơn: số liệu gì, kỳ nào.",
                       "Could not look this up in the warehouse (no valid query, or the warehouse could not be "
                       "read). Please ask more precisely: which figure, which period.")
    try:
        rows = phang_hoa(r.get("cot"), r.get("dong"), guard.GIOI_HAN_DONG)
    except ValueError as e:
        raise _tu_choi("dong_sai_dang: %s" % e,
                       "Kết quả kho có dạng không đọc được nên không hiển thị (không đoán số).",
                       "The warehouse result had an unreadable shape, so nothing is shown (no guessing).")
    if not rows:
        # 0 dong != so 0: noi ro, khong de tang tra loi viet "0"
        raise _tu_choi("0_dong",
                       "Kho %s (%s) không có dòng nào khớp câu hỏi. Bản sao kho có thể lệch MES nếu dữ liệu được "
                       "sửa sau ngày chụp." % (code, routing),
                       "The %s warehouse (%s) has no rows matching the question. The warehouse copy may differ "
                       "from the MES if data was edited later." % (code, routing))
    data_notes.mark_note(
        "Nguồn: kho bản sao MES %s (%s); truy vấn do Sun viết từ câu hỏi, mọi số lấy nguyên từ kho. Có thể lệch MES "
        "nếu dữ liệu được sửa sau ngày chụp." % (code, routing),
        "Source: MES warehouse copy %s (%s); the query was written by Sun from the question and every figure comes "
        "straight from the warehouse. May differ from the MES if data was edited later." % (code, routing))
    so_dong = r.get("so_dong") if isinstance(r.get("so_dong"), int) else len(rows)
    if r.get("co_the_bi_cat") or so_dong > len(rows) or (isinstance(r.get("dong"), list)
                                                          and len(r["dong"]) > len(rows)):
        data_notes.mark_note("Kết quả có thể bị cắt ở %d dòng đầu." % guard.GIOI_HAN_DONG,
                             "The result may be truncated to the first %d rows." % guard.GIOI_HAN_DONG)
    gt = r.get("giai_thich")
    if isinstance(gt, str) and gt.strip() and not _co_so(gt):
        gt = gt.strip()[:tra_kho_llm.MAX_GIAI_THICH]
        data_notes.mark_note("Cách tính: " + gt, "Method: " + gt)
    if r.get("theo_thang"):
        # Bang ton theo thang: ky le van tra so ca thang (dung so kho), noi ro thay vi giau
        data_notes.mark_note(
            "Số tồn kho theo tháng (cả tháng), không tách theo ngày: kỳ %s–%s không trọn tháng." % (_dd(d0), _dd(d1)),
            "Stock figures are per whole month, not per day: the period %s–%s is not whole months."
            % (_dd(d0), _dd(d1)))
    logger.info("[tra_kho] %s (%s): %d dong, %s lan goi LLM, cache=%s", code, routing, len(rows),
                r.get("so_lan_goi_llm"), bool(r.get("tu_cache")))
    return rows
