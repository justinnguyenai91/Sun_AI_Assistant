"""B65-2b L2 (tang 7 bat chan) — cau tra loi do LLM viet co so la thi khong de toi nguoi dung.

Chi chay khi co env KIEM_SO_CHAN bat (kiem_so.bat_chan); tat -> tra None ngay, khong dung payload (hanh vi cu,
chi ghi log). Bat:
  1. kiem chat_text tren cung nguon voi ban_ghi (kiem_so.nguon_payload). 0 so la -> giu.
  2. Cau tat dinh (khong co lan goi LLM nao tra chu trong request, kiem_so.llm_viet False) co so la -> CHI ghi
     log: so do ma viet, nghi la bo kiem thieu nguon chu khong phai so bia.
  3. Cau LLM viet: viet lai DUNG MOT lan (synthesis._groq_chat, co tran thoi gian), kiem lai. Sach -> dung cau
     viet lai. Con so la / them so moi / Groq loi / het gio / rong -> cau mau dung tu so lieu co cau truc
     cua nhan dinh theo vi/en/ko (moi dong 0 so la, khong ky hieu noi bo), khong co -> cau co dinh khong co so.
B87: nhan ky trong cau lech ky da chay (kiem_so.kiem_ky, from/to doc tu payload["decision"]) chan cung duong voi so
la: viet lai co noi ky da chay -> kiem lai ca so lan ky -> cau mau.
Khong chac -> cau mau (an toan ve so). Log chi ghi so luong + hanh dong, khong ghi van ban (khong lo token).
Luat H57 = a: so LLM dem / cong khop dem / tong theo nhan da nam trong tap cua kiem_so -> duoc giu; hieu / ty le
/ nguong LLM tu tinh khong nam trong tap -> chan.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
from typing import Any, Dict, List, Optional

from app.ai import kiem_so
# BAI 49 (G4): cac dong cau mau do MOT bo dung (khung_tra_loi.dong_nhan_dinh) — cung bo app dung khi LLM chet
# (khung_tra_loi.cau_du_phong). chan_so chi giu phan cua tang nay: dau cau, loc dong noi bo / so la, cau co dinh.
# Ten cu (_dong_mau, _ten, _sach_ten...) giu de noi goi / test cu tro dung bo do, khong phai ban thu hai.
from app.ai.khung_tra_loi import _DON_VI, _MAU, _TEN_KO, _gia_tri, _sach_ten, _ten  # noqa: F401
from app.ai.khung_tra_loi import _lang, dong_nhan_dinh
from app.ai.khung_tra_loi import dong_nhan_dinh as _dong_mau  # noqa: F401

logger = logging.getLogger(__name__)


def _doc_timeout(mac_dinh: float = 25.0) -> float:
    try:
        raw = os.getenv("KIEM_SO_CHAN_TIMEOUT")
        if raw is None:
            return mac_dinh
        s = str(raw).strip()
        if not s:
            raise ValueError("rong")
        x = float(s)
        if not math.isfinite(x) or x <= 0 or x > 120:
            raise ValueError("ngoai_mien")
        return x
    except (ValueError, TypeError, OverflowError):
        logger.warning("[KiemSo] KIEM_SO_CHAN_TIMEOUT khong hop le -> dung mac dinh")
        return mac_dinh


# Viet lai la them mot luot Groq tren duong tra loi: tran thoi gian rieng de cau mau thay ngay khi Groq cham
TIMEOUT_VIET_LAI = _doc_timeout(25.0)
MAX_TOKEN_VIET_LAI = 1500
MAX_KY_TU_DU_LIEU = 3000
MAX_SO_LA_PROMPT = 15

_DAU_MAU = {
    "vi": "Tóm tắt từ dữ liệu (hệ thống tự tính; xem bảng để biết chi tiết):",
    "en": "Summary from the data (computed by the system; see the table for details):",
    "ko": "데이터 요약 (시스템이 직접 계산함, 자세한 내용은 표를 확인하세요):",
}
_CO_DINH_BANG = {
    "vi": "Phần diễn giải tự động có số chưa khớp dữ liệu nên Sun không hiển thị; bạn xem số liệu trong bảng bên dưới.",
    "en": "The automatic write-up had figures that did not match the data, so Sun is not showing it; please see the "
          "figures in the table below.",
    "ko": "자동 설명에 데이터와 맞지 않는 숫자가 있어 표시하지 않았습니다. 아래 표의 수치를 확인해 주세요.",
}
_CO_DINH_KHONG_BANG = {
    "vi": "Phần diễn giải tự động có số chưa khớp dữ liệu nên Sun không hiển thị; bạn hỏi lại cụ thể hơn giúp Sun nhé.",
    "en": "The automatic write-up had figures that did not match the data, so Sun is not showing it; please ask again "
          "more specifically.",
    "ko": "자동 설명에 데이터와 맞지 않는 숫자가 있어 표시하지 않았습니다. 좀 더 구체적으로 다시 질문해 주세요.",
}


def _tim_nhan_dinh(obj: Any, sau: int = 0) -> Optional[dict]:
    """nguon["nhan_dinh"] la list cac muc ghi_nguon: dict nhan dinh, [nd, insights], [nd, so_note]... -> dict dau tien
    co "tong" / "trang_thai" (dang nhan_dinh.nhan_dinh tra)."""
    if sau > 4:
        return None
    if isinstance(obj, dict):
        return obj if (obj.get("tong") or obj.get("trang_thai")) else None
    if isinstance(obj, (list, tuple)):
        for x in obj:
            nd = _tim_nhan_dinh(x, sau + 1)
            if nd is not None:
                return nd
    return None


def _co_bang(payload: dict, nguon: Dict[str, Any]) -> bool:
    pr = payload.get("planner_result")
    data = pr.get("data") if isinstance(pr, dict) else None
    return bool(isinstance(data, list) and data) or any(nguon.get("rows") or [])


# Dong nao con dau hieu noi bo (ky hieu cong thuc, khoa du lieu, JSON) -> bo; khong chac -> bo
_NOI_BO = ("Σ", "÷", "{", "}", "[", "]", "`", "_", "null", "None")


def cau_mau(nguon: Dict[str, Any], cau_hoi: Any, locale: Any, co_bang: bool) -> tuple:
    """(cau, loai): loai "cau_mau" khi dung tu so lieu cua ban nhan dinh, "cau_co_dinh" khi khong co / khong dong
    nao sach. Moi dong phai 0 so la va khong co dau hieu noi bo; locale la / rong -> vi (mac dinh cua app)."""
    lang = _lang(locale)
    try:
        nd = _tim_nhan_dinh(nguon.get("nhan_dinh") or [])
        dong: List[str] = []
        for d in dong_nhan_dinh(nd, lang):
            if any(k in d for k in _NOI_BO):
                continue
            if not kiem_so.kiem(d, cau_hoi, nguon)["so_la"]:
                dong.append(d)
        if dong:
            cau = _DAU_MAU[lang] + "\n" + "\n".join(dong)
            if not kiem_so.kiem(cau, cau_hoi, nguon)["so_la"]:
                return cau, "cau_mau"
    except Exception as e:  # noqa: BLE001 — khong dung duoc cau mau -> cau co dinh (van an toan ve so)
        logger.warning("[KiemSo] cau mau loi: %s", type(e).__name__)
    return (_CO_DINH_BANG if co_bang else _CO_DINH_KHONG_BANG)[lang], "cau_co_dinh"


def _du_lieu_prompt(payload: dict, nguon: Dict[str, Any], is_vi: bool) -> str:
    phan: List[str] = []
    try:
        from app.ai import nhan_dinh as _nd
        nd = _tim_nhan_dinh(nguon.get("nhan_dinh") or [])
        if nd is not None:
            phan.append(_nd.van_ban(nd, is_vi))
    except Exception:  # noqa: BLE001
        pass
    try:
        pr = payload.get("planner_result")
        rows = pr.get("data") if isinstance(pr, dict) else None
        if not (isinstance(rows, list) and rows):
            rows = next((r for r in nguon.get("rows") or [] if r), None)
        if isinstance(rows, list) and rows:
            from app.ai import synthesis
            txt, _ghi_chu = synthesis._rows_for_prompt(rows, MAX_KY_TU_DU_LIEU, is_vi)
            phan.append(str(txt)[:MAX_KY_TU_DU_LIEU])
    except Exception:  # noqa: BLE001
        pass
    return "\n\n".join(p for p in phan if p)


def _messages(text: str, so_la: List[dict], cau_hoi: str, du_lieu: str, lang: str,
              ky_lech: Optional[List[dict]] = None, ky: Optional[list] = None) -> list:
    so = ", ".join(json.dumps(str(x.get("gia_tri")), ensure_ascii=False) for x in so_la[:MAX_SO_LA_PROMPT])
    ngon_ngu = {"vi": "tiếng Việt", "en": "English", "ko": "Korean (한국어)"}[lang]
    system = (
        "You correct a factory-data answer. Some numbers in it do not appear in the data. Rewrite the answer: "
        "remove each listed number, or replace it with the exact number from the DATA below if the DATA has it. "
        "Do NOT add any new number, percentage, difference or ratio. Keep every other sentence and number as is. "
        "Keep markdown. Reply only with the corrected answer, in %s." % ngon_ngu)
    user = ("QUESTION:\n%s\n\nANSWER TO CORRECT:\n%s\n\nNUMBERS NOT IN THE DATA: %s\n\nDATA:\n%s"
            % (cau_hoi[:500], text, so, du_lieu or "(none)"))
    if ky_lech:
        # B87: nhan ky lech -> noi ky DA CHAY (tu ke hoach), khong de LLM tu doan ky
        system += (" Some period labels or dates do not match the period that was actually queried: replace or "
                   "remove them; use only the QUERIED PERIOD below.")
        user += ("\n\nWRONG PERIOD LABELS: %s\n\nQUERIED PERIOD: %s" % (
            ", ".join(json.dumps(str(x.get("gia_tri")), ensure_ascii=False) for x in ky_lech[:MAX_SO_LA_PROMPT]),
            "; ".join("%s .. %s" % (a.isoformat(), b.isoformat()) for a, b in (ky or []))))
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


async def _viet_lai(messages: list) -> tuple:
    """(cau | None, ly_do). Dung MOT lan goi; moi loi -> None."""
    try:
        from app.ai import synthesis
        from app.usage import meter
        with meter.purpose("kiem_so"):
            kq = await asyncio.wait_for(synthesis._groq_chat(messages, MAX_TOKEN_VIET_LAI),
                                        timeout=TIMEOUT_VIET_LAI)
    except asyncio.TimeoutError:
        return None, "het_gio"
    except Exception as e:  # noqa: BLE001
        return None, "loi_%s" % type(e).__name__
    if not isinstance(kq, str) or not kq.strip():
        return None, "rong"
    return kq.strip(), ""


async def xu_ly(payload: Any, question: Any, locale: Any) -> Optional[Dict[str, Any]]:
    """Co tat -> None (khong dung payload). Bat -> sua payload["chat_text"] tai cho neu can, tra ban ghi "chan"
    (chi so luong + hanh dong) cho kiem_so.ban_ghi. Khong bao gio nem loi."""
    if not kiem_so.bat_chan():
        return None
    rec: Dict[str, Any] = {"hanh_dong": "giu", "so_la_truoc": 0}
    try:
        if not isinstance(payload, dict):
            rec["hanh_dong"] = "bo_qua"
            return rec
        text = payload.get("chat_text")
        if not isinstance(text, str) or not text.strip():
            rec["hanh_dong"] = "bo_qua"
            return rec
        q = str(question or "")
        n = kiem_so.nguon_payload(payload)
        so_la = kiem_so.kiem(text, q, n)["so_la"]
        rec["so_la_truoc"] = len(so_la)
        # B87: nhan ky lech ky da chay chan nhu so la (ban ghi chi them khoa khi co lech)
        ky = kiem_so.ky_chay(payload)
        ky_lech = kiem_so.kiem_ky(text, ky, q, n)
        if ky_lech:
            rec["ky_lech_truoc"] = len(ky_lech)
        if not so_la and not ky_lech:
            return rec
        if not kiem_so.llm_viet():
            rec["hanh_dong"] = "chi_log"
            logger.info("[KiemSo] chan: cau tat dinh co %d so la, %d nhan ky lech -> chi ghi log", len(so_la),
                        len(ky_lech))
            return rec
        lang = _lang(locale)
        moi, ly_do = await _viet_lai(_messages(text, so_la, q, _du_lieu_prompt(payload, n, lang == "vi"), lang,
                                               ky_lech, ky))
        if moi is not None:
            con = kiem_so.kiem(moi, q, n)["so_la"]
            rec["so_la_sau"] = len(con)
            # Tester B87: LUON kiem ky ban viet lai — cau goc chi co so la van co the bi viet them nhan ky lech
            con_ky = kiem_so.kiem_ky(moi, ky, q, n)
            if ky_lech or con_ky:
                rec["ky_lech_sau"] = len(con_ky)
            con = con + con_ky
            if not con:
                payload["chat_text"] = moi
                rec["hanh_dong"] = "viet_lai"
                logger.info("[KiemSo] chan: viet lai sach (%d so la, %d nhan ky lech truoc)", len(so_la),
                            len(ky_lech))
                return rec
            ly_do = "van_con_so_la"
        cau, loai = cau_mau(n, q, locale, _co_bang(payload, n))
        payload["chat_text"] = cau
        rec["hanh_dong"] = loai
        rec["ly_do"] = ly_do
        logger.info("[KiemSo] chan: %s (%s, %d so la, %d nhan ky lech truoc)", loai, ly_do, len(so_la),
                    len(ky_lech))
        return rec
    except Exception as e:  # noqa: BLE001 — loi giua chung: cau dang co so la -> thay cau co dinh cho an toan
        logger.warning("[KiemSo] chan loi: %s", type(e).__name__)
        try:
            if isinstance(payload, dict) and (rec.get("so_la_truoc") or rec.get("ky_lech_truoc")):
                payload["chat_text"] = _CO_DINH_BANG[_lang(locale)]
                rec["hanh_dong"] = "cau_co_dinh"
        except Exception:  # noqa: BLE001
            pass
        rec["ly_do"] = "loi_%s" % type(e).__name__
        return rec
