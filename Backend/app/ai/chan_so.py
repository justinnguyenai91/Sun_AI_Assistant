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
import re
import unicodedata
from typing import Any, Dict, List, Optional

from app.ai import kiem_so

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


def _lang(locale: Any) -> str:
    l_ = str(locale or "vi").strip().lower()
    return "ko" if l_.startswith("ko") else ("en" if l_.startswith("en") else "vi")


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


# Cau mau dung tu SO LIEU CO CAU TRUC cua nhan dinh theo tung ngon ngu — khong tai dung nhan_dinh.van_ban (van ban
# do la loi dan cho LLM: co "Σ ÷", "chi neu so, khong ket luan", va chi co vi/en).
_TEN_KO = {"plan_attainment": "계획 달성률", "defect": "불량률", "yield": "수율", "oee": "OEE", "oa": "OA",
           "op": "OP(성능)", "oq": "OQ", "defect_ppm": "불량 ppm", "tien_do_po": "생산지시 진척률",
           "fulfillment": "충족률", "ng_iqc": "IQC 불량률", "pass_rate": "IQC 합격률", "pm_hoan_thanh": "PM 완료율",
           "pm_dung_han": "PM 적기 완료율", "phut_dung": "정지 시간", "so_lan_dung": "정지 횟수",
           "gio_dung": "정지 시간(시간)", "giay_dung": "정지 시간(초)", "scrap": "폐기품", "san_luong": "생산량",
           "so_loi": "불량 수", "nang_suat": "생산성", "cycle": "Cycle time", "tact": "Tact time",
           "chenh_ke_hoach": "계획 대비 차이", "ton_kho": "재고", "thieu_vat_tu": "부족 수량", "cham_po": "PO 지연"}
_DON_VI = {"en": {"phút": "min", "lần": "times", "giờ": "h", "giây": "s", "ngày": "days", "pcs/giờ": "pcs/h"},
           "ko": {"phút": "분", "lần": "회", "giờ": "시간", "giây": "초", "ngày": "일", "pcs/giờ": "pcs/시간"}}
_MAU = {
    "vi": {"tong": "- %s toàn bảng: %s.", "dat": "- %s theo ngưỡng: %d dòng đạt, %d dòng không đạt.",
           "xh": "- %s cao nhất: %s; thấp nhất: %s.", "ky_mo": "- Kỳ đang mở: số liệu là tiến độ tính đến hiện tại."},
    "en": {"tong": "- %s, whole table: %s.", "dat": "- %s against the threshold: %d rows meet it, %d rows do not.",
           "xh": "- %s highest: %s; lowest: %s.", "ky_mo": "- Period still running: figures are progress so far."},
    "ko": {"tong": "- %s (전체): %s.", "dat": "- %s 기준 대비: 달성 %d행, 미달 %d행.",
           "xh": "- %s 최고: %s; 최저: %s.", "ky_mo": "- 기간 진행 중: 현재까지의 진행 수치입니다."},
}
# Dong nao con dau hieu noi bo (ky hieu cong thuc, khoa du lieu, JSON) -> bo; khong chac -> bo
_NOI_BO = ("Σ", "÷", "{", "}", "[", "]", "`", "_", "null", "None")

# Ten lay tu du lieu (ten line/may/model/chi so) ghep thang vao cau mau: bo ky tu vo hinh
# (loai Cf/Cs, vd ZWSP/RLO/surrogate le), thay moi khoang trang/ky tu dieu khien bang mot
# dau cach, gop, bo dau cuoi, cat 40 ky tu roi bo khoang trang cuoi lan nua.
_RE_SACH_TEN = re.compile(r"[\s\x00-\x1f\x7f]+")


def _sach_ten(v: Any) -> str:
    if v is None:
        return ""
    if not isinstance(v, str):
        v = str(v)
    v = "".join(c for c in v if unicodedata.category(c) not in ("Cf", "Cs"))
    return _RE_SACH_TEN.sub(" ", v).strip()[:40].strip()


def _ten(t: str, lang: str) -> Optional[str]:
    from app.planner import chi_so
    m = chi_so.SO.get(t) or {}
    if lang == "ko":
        v = _TEN_KO.get(t)
    else:
        v = m.get("ten_vi" if lang == "vi" else "ten_en")
    if not (isinstance(v, str) and v.strip()):
        return None
    return _sach_ten(v) or None


def _gia_tri(v: Any, t: str, lang: str) -> Optional[str]:
    from app.ai import nhan_dinh as _nd
    from app.planner import chi_so
    x = chi_so.so(v)
    if x is None or x != x or x in (float("inf"), float("-inf")):
        return None
    s = _nd._fmt(x, lang == "vi")
    dv = (chi_so.SO.get(t) or {}).get("don_vi", "") or ""
    if dv == "%":
        return s + "%"
    dv = _DON_VI.get(lang, {}).get(dv, dv)
    return (s + " " + dv) if dv else s


def _dong_mau(nd: dict, lang: str) -> List[str]:
    from app.ai import nhan_dinh as _nd
    m = _MAU[lang]
    out: List[str] = []
    if nd.get("ky_mo"):
        out.append(m["ky_mo"])
    for t, g in (nd.get("tong") or {}).items() if isinstance(nd.get("tong"), dict) else []:
        if not (isinstance(g, dict) and g.get("gop")):
            continue
        ten, gt = _ten(str(t), lang), _gia_tri(g.get("gia_tri"), str(t), lang)
        if ten and gt:
            out.append(m["tong"] % (ten, gt))
    if not nd.get("ky_mo") and nd.get("co_nguong"):
        dem: Dict[str, List[int]] = {}
        for x in nd.get("trang_thai") or []:
            if isinstance(x, dict) and x.get("trang_thai") in (_nd.TT_DAT, _nd.TT_KHONG_DAT):
                d = dem.setdefault(str(x.get("chi_so")), [0, 0])
                d[0 if x["trang_thai"] == _nd.TT_DAT else 1] += 1
        for t, (a, b) in dem.items():
            ten = _ten(t, lang)
            if ten:
                out.append(m["dat"] % (ten, a, b))
    for x in (nd.get("xep_hang") or [])[:3]:
        if not isinstance(x, dict):
            continue
        t = str(x.get("chi_so"))
        ten = _ten(t, lang)

        def _ds(ds):
            ps = []
            for it in (ds or [])[:3]:
                if isinstance(it, (list, tuple)) and len(it) == 2:
                    gt = _gia_tri(it[1], t, lang)
                    nm = _sach_ten(it[0])
                    if gt and nm:
                        ps.append("%s (%s)" % (nm, gt))
            return ", ".join(ps)
        cao, thap = _ds(x.get("cao_nhat")), _ds(x.get("thap_nhat"))
        if ten and cao and thap:
            out.append(m["xh"] % (ten, cao, thap))
    return out


def cau_mau(nguon: Dict[str, Any], cau_hoi: Any, locale: Any, co_bang: bool) -> tuple:
    """(cau, loai): loai "cau_mau" khi dung tu so lieu cua ban nhan dinh, "cau_co_dinh" khi khong co / khong dong
    nao sach. Moi dong phai 0 so la va khong co dau hieu noi bo; locale la / rong -> vi (mac dinh cua app)."""
    lang = _lang(locale)
    try:
        nd = _tim_nhan_dinh(nguon.get("nhan_dinh") or [])
        dong: List[str] = []
        for d in (_dong_mau(nd, lang) if nd is not None else []):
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
