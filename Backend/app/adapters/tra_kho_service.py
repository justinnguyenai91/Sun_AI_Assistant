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
Chi khi qua het moi goi sinh_va_chay. Moi so trong bang la gia tri dong kho; giai_thich cua LLM co chu so thi bo.
Tu choi / hoi lai -> TraKhoTraLoi: cau co dinh, app.py in nguyen van (khong qua LLM tra loi).
"""
import logging
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from . import data_notes
from .errors import MesAuthError, ThieuNhaMay

logger = logging.getLogger(__name__)

_VN = timezone(timedelta(hours=7))
_NGAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class TraKhoTraLoi(Exception):
    """Cau tra loi co dinh (tu choi / hoi lai / kho khong co dong): app.py in nguyen van, khong qua LLM."""

    def __init__(self, vi: str, en: str, ly_do: str = ""):
        self.vi, self.en, self.ly_do = vi, en, ly_do
        super().__init__(ly_do or vi)


def _co_so(s: str) -> bool:
    return any(unicodedata.category(ch) == "Nd" for ch in s)


def _thang_kiem(f: Dict[str, Any]) -> str:
    """Thang gui kem lan kiem token (/stock-closing-report can month): ky nguoi hoi neu co, khong thi thang VN hien
    tai. Chi la tham so kiem quyen, khong loc so lieu."""
    to = f.get("to")
    if isinstance(to, str) and _NGAY_RE.match(to[:10]):
        return to[:7]
    return datetime.now(_VN).strftime("%Y-%m")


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

    from . import dw_reader, mes_token, tra_kho_guard as guard, tra_kho_llm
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
    auth = plan.get("auth") if isinstance(plan.get("auth"), dict) else {}
    token = mes_token.clean(auth.get("mes_token")) or mes_token.clean(auth.get("token"))
    if not token:
        raise _tu_choi("khong_token",
                       "Tra cứu kho cần token MES của người hỏi để xác nhận quyền xem dữ liệu.",
                       "Warehouse lookup needs the asker's MES token to confirm access.")
    try:
        ok = await get_supply_service()._token_ok(routing, token, _thang_kiem(f))
    except MesAuthError:
        ok = None
    except Exception as e:  # noqa: BLE001 — khong chung minh duoc quyen = khong doc kho
        logger.warning("[tra_kho] kiem token loi %s", type(e).__name__)
        ok = False
    if ok is not True:
        raise _tu_choi("token_tu_choi" if ok is None else "token_chua_xac_nhan",
                       "MES không xác nhận quyền xem dữ liệu của token này nên chưa đọc kho.",
                       "The MES did not confirm this token's access, so the warehouse was not read.")

    # Qua het cong moi goi LLM viet SQL
    try:
        r = await tra_kho_llm.sinh_va_chay(plan.get("raw_query"), code)
    except Exception as e:  # noqa: BLE001 — sinh_va_chay hua khong nem; neu nem thi tra cau co dinh, khong 500
        logger.warning("[tra_kho] sinh_va_chay nem %s", type(e).__name__)
        r = {"ok": False, "ly_do": "ngoai le %s" % type(e).__name__}
    if not isinstance(r, dict):
        r = {"ok": False, "ly_do": "ket qua khong phai dict"}
    if not r.get("ok"):
        if r.get("can_hoi") == "factory":
            raise ThieuNhaMay("tra_kho")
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
    logger.info("[tra_kho] %s (%s): %d dong, %s lan goi LLM, cache=%s", code, routing, len(rows),
                r.get("so_lan_goi_llm"), bool(r.get("tu_cache")))
    return rows
