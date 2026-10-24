"""B58: cau hoi do moi / pham vi du lieu tra loi TU DU LIEU (luat 5), va chan chat xa giao tu neu ngay / con so.

Vi sao: hoi "so lieu den ngay nao" thi cau roi vao nhanh chat, LLM bia "cap nhat den thang 6/2024" — so khong co
nguon nao. Gio cau loai nay khong goi LLM: ngay ban sao doc tu COMMENT schema kho, ngay dau / cuoi doc tu
core.facts_daily_output, moc dung that cua DJVN doc tu build_core.GO_LIVE_MONTH. Thang dang mo KHONG goi MES
(dieu phoi quyet 06/10): /production-result/details/search bo qua page/size, mot ngay TMS ~28 MB — chi noi Sun
hoi thang MES moi cau, so tinh den gio VN luc hoi.

Khong chac thi khong lam: cau co tu khoa so lieu (san luong, ton kho, loi...) hoac co so (ngay 15, thang 9) la
cau hoi so lieu, di luong thuong — khong ep vao do moi.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import unicodedata
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from app.adapters import dw_reader
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

# Ma goc trong kho -> ten nguoi dung goi. Thu tu = thu tu tra loi khi cau khong neu nha may.
FACTORIES: Tuple[str, ...] = ("FAC01", "DJVN1")
DISPLAY = {"FAC01": "TMS", "DJVN1": "DJVN"}

# Hang so: chi tham so $1, khong ghep chuoi (cung nguyen tac voi dw_reader).
SQL_OUTPUT_SPAN = "SELECT min(date) AS first_date, max(date) AS last_date FROM core.facts_daily_output WHERE factory = $1"

# Kho dung lai dem moi dem -> 1 gio la du moi, va khong mo ket noi kho moi lan nguoi dung hoi lai.
CACHE_S = 3600
_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}

MAX_LEN = 200


def _fold(text: str) -> str:
    """Thuong + bo dau tieng Viet (d gach -> d): mot regex khong dau bat ca cau co dau lan khong dau."""
    t = str(text or "").lower().replace("đ", "d")
    t = unicodedata.normalize("NFD", t)
    # NFC lai: NFD tach chu Han thanh jamo, regex "데이터" se khong con khop.
    return unicodedata.normalize("NFC", "".join(ch for ch in t if unicodedata.category(ch) != "Mn"))


# ------------------------------------------------------------------ nhan dien cau hoi
_SUBJ = re.compile(
    r"(so\s*lieu|du\s*lieu|\bdl\b|\bdata\b|\bdatabase\b|\bdataset\b|\bwarehouse\b|\brecords\b|kho\s*du\s*lieu|"
    r"\bban\s*sao\b|데이터|자료|수치)")
# Vi tu do moi / pham vi. "sl" KHONG o day: ontology coi "sl" = san luong (cau hoi so lieu).
_PRED_VI = re.compile(
    r"(den\s*(ngay|luc|thang|nam)\s*(nao|may)|toi\s*(ngay|luc|thang)\s*(nao|may)|den\s*(bao\s*gio|khi\s*nao|dau)|"
    r"cap\s*nhat.{0,25}?(khi\s*nao|luc\s*nao|bao\s*gio|chua|den\s*(ngay|luc|thang)\s*nao|den\s*dau|lan\s*cuoi|gan\s*nhat|moi\s*nhat)|"
    r"(khi\s*nao|bao\s*gio|luc\s*nao|lan\s*cuoi).{0,25}?cap\s*nhat|"
    r"(moi|gan|som|cu|muon)\s*nhat.{0,15}?(ngay|luc|khi|thang|bao\s*gio)\s*(nao|may)?|"
    r"(tu|bat\s*dau\s*tu|co\s*tu)\s*(ngay|thang|nam|khi|luc|bao\s*gio)\s*(nao|may)?\b|"
    r"pham\s*vi|khoang\s*thoi\s*gian|tre\s*(bao\s*lau|may\s*ngay)|cham\s*(bao\s*lau|may\s*ngay))")
_PRED_EN = re.compile(
    r"(up\s*to\s*(when|what\s*date|which\s*date)|until\s*when|as\s*of\s*when|"
    r"how\s*(recent|fresh|up[\s-]*to[\s-]*date|old|current|far\s*back)|last\s*(updated|update|refresh(ed)?)|"
    r"latest\s*(date|update|day)|earliest\s*(date|day)|(start|begin)s?\s*(from\s*)?when|from\s*when|"
    r"when\s*.{0,25}?(updated|refreshed|start|begin)|date\s*range|coverage|cover(s|ed)?\s*(which|what))")
_PRED_KO = re.compile(r"(언제\s*까지|언제\s*부터|몇\s*월\s*부터|몇\s*월\s*까지|며칠\s*까지|최신.{0,10}?(언제|날짜|일자|기준|며칠|몇)|"
                      r"(업데이트|갱신).{0,10}?(언제|마지막|됐|되었|까지)|(언제|마지막).{0,10}?(업데이트|갱신)|기간|범위)")
# Khong dau "cap nhat den dau / den ngay nao" du khong co chu the van ro la hoi do moi.
_PRED_ALONE = re.compile(r"cap\s*nhat\s*(den|toi)\s*(ngay|luc|thang)\s*nao|lan\s*cuoi\s*cap\s*nhat|cap\s*nhat\s*lan\s*cuoi")

# Tu khoa so lieu ma ontology co the bo sot (khong dau / tieng Han). "loi" khong o day: trung "tra loi".
_DATA_WORD = re.compile(
    r"(san\s*luong|ton\s*kho|nhap\s*kho|xuat\s*kho|dung\s*may|ke\s*hoach|bao\s*tri|chat\s*luong|vat\s*tu|"
    r"\boee\b|\bline\b|day\s*chuyen|\bmodel\b|production|output|defect|inventory|stock|downtime|\bplan\b|schedule|"
    r"생산|불량|재고|설비|라인|계획|정지|가동)")
# Ma nha may / line / may (FAC01, DJVN1, TMS-023-0001) va "nha may 1" khong tinh la so trong cau hoi.
_CODE_TOKEN = re.compile(r"\b[a-z][a-z0-9_]*(?:-[a-z0-9_]+)+\b|\b[a-z][a-z0-9_]*\d[a-z0-9_]*\b")
_FACTORY_NUM = re.compile(r"(nha\s*may|factory|plant|공장)\s*\d{1,2}\b|\b\d{1,2}\s*공장")


def _entity_in(text: str) -> Optional[str]:
    try:
        from app.planner.domain_registry import get_registry
        return get_registry().canonical_entity(str(text or "").lower())
    except Exception as e:  # ontology hong -> coi nhu khong biet, regex _DATA_WORD van chan
        logger.warning("B58: khong doc duoc ontology (%s)", type(e).__name__)
        return None


def is_freshness_question(text: Any) -> bool:
    """Cau hoi "so lieu den ngay nao / cap nhat khi nao / co du lieu tu thang may" (vi / en / ko)."""
    raw = str(text or "").strip()
    if not raw or len(raw) > MAX_LEN:
        return False
    t = _fold(raw)
    if not (_PRED_ALONE.search(t) or (_SUBJ.search(t) and (_PRED_VI.search(t) or _PRED_EN.search(t)
                                                              or _PRED_KO.search(t)))):
        return False
    # Cau co chu de so lieu -> cau hoi so lieu ("so lieu san luong den ngay 15", "ton kho cap nhat chua").
    if _DATA_WORD.search(t) or _entity_in(raw):
        return False
    # Con so ngoai ma = cau hoi ve mot ky cu the ("du lieu thang 9 co chua") -> lung chung, di luong thuong.
    rest = _CODE_TOKEN.sub(" ", _FACTORY_NUM.sub(" ", t))
    if re.search(r"\d", rest):
        return False
    return True


_UNKNOWN_FAC = re.compile(r"(nha\s*may|factory|plant)\s+([a-z0-9][a-z0-9_\-]{0,15})|([0-9a-z]+)\s*공장")
_FAC_WORD_SKIP = {"nao", "khac", "nay", "do", "which", "the", "of", "data", "du", "so"}


def factories_in(text: Any) -> Tuple[List[str], Optional[str]]:
    """(ma goc kho, ten nha may la). Khong neu nha may -> ca hai. Nha may la ("nha may 1") -> ca hai + bao ro,
    khong doan "nha may 1" la TMS hay DJVN."""
    from app.planner.factory_registry import api_code

    from app.planner import thuc_the

    found: List[str] = []
    # B65-7: ten nha may qua mot cua thuc_the (chi ten registry / env -> tu thuong "DATA" khong bao gio ra nha may)
    for tok in thuc_the.ten_nha_may_go(text):
        code = api_code(tok)
        if code in FACTORIES and code not in found:
            found.append(code)
    if found:
        return [c for c in FACTORIES if c in found], None
    unknown = None
    for m in _UNKNOWN_FAC.finditer(_fold(text)):
        cand = (m.group(2) or m.group(3) or "").strip()
        if cand and cand not in _FAC_WORD_SKIP:
            unknown = cand
            break
    return list(FACTORIES), unknown


# ------------------------------------------------------------------ doc kho
async def _output_span(code: str) -> Tuple[Optional[date], Optional[date]]:
    """min / max ngay san luong cua nha may trong kho. Di qua _ket_noi cua dw_reader (tran ket noi, timeout, che
    mat khau) nhung khong qua _run: ALL_SQL cua dw_reader la danh sach dong (B09d4 dang sua file do)."""
    async with dw_reader._ket_noi() as conn:
        rows = await asyncio.wait_for(conn.fetch(SQL_OUTPUT_SPAN, code), dw_reader.COMMAND_TIMEOUT_S + 1)
    r = rows[0] if rows else None
    if r is None:
        return None, None
    first, last = r["first_date"], r["last_date"]
    return (first if isinstance(first, date) else None, last if isinstance(last, date) else None)


async def _read_factory(code: str) -> Dict[str, Any]:
    """{"snap": date|None, "first": date|None, "last": date|None} hoac {"error": True}. Loi khong cache."""
    hit = _cache.get(code)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    try:
        snap = await dw_reader.snapshot_date(code)
        first, last = await _output_span(code)
    except dw_reader.DwUnavailable as e:
        logger.warning("B58: khong doc duoc kho %s (%s)", code, e)
        return {"error": True}
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # noqa: BLE001 — loi la nao cung la "chua doc duoc kho", khong de cau hoi 500
        logger.warning("B58: loi doc kho %s (%s)", code, type(e).__name__)
        return {"error": True}
    val = {"snap": snap if isinstance(snap, date) else None, "first": first, "last": last}
    _cache[code] = (time.monotonic(), val)
    return val


def _go_live(code: str) -> Optional[str]:
    """'MM/YYYY' dung MES that tu build_core.GO_LIVE_MONTH (doc luc goi -> sua moc la cau tra loi theo)."""
    try:
        from app.dw import build_core
        mark = (build_core.GO_LIVE_MONTH or {}).get(code)
    except Exception as e:
        logger.warning("B58: khong doc duoc GO_LIVE_MONTH (%s)", type(e).__name__)
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(mark or ""))
    return "%s/%s" % (m.group(2), m.group(1)) if m else None


def _open_from(snap: date, now_vn: datetime) -> str:
    """Thang dau tien con MO theo luat dong thang cua dw_reader (thang da qua VA ban sao >= ngay 1 thang sau)."""
    y, m = snap.year, snap.month
    y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    now_d = now_vn.date()
    while (y, m) < (now_d.year, now_d.month) and dw_reader.month_closed("%04d-%02d" % (y, m), now_vn, snap):
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return "%02d/%04d" % (m, y)


def _d(x: date) -> str:
    return "%02d/%02d/%04d" % (x.day, x.month, x.year)


_TXT = {
    "vi": {
        "off": "Kho dữ liệu của Sun đang tắt nên mình chưa đọc được ngày bản sao và phạm vi dữ liệu trong kho — không đoán.",
        "err": "Chưa đọc được kho dữ liệu lúc này nên mình không nêu ngày bản sao và phạm vi — không đoán.",
        "snap": "Bản sao MES trong kho chụp ngày %s.",
        "nosnap": "Chưa đọc được ngày bản sao của kho.",
        "span": "Dữ liệu sản lượng trong kho: từ %s đến %s.",
        "nospan": "Kho chưa có dòng sản lượng nào của nhà máy này.",
        "open": "Từ tháng %s (tháng còn mở) Sun hỏi thẳng MES mỗi câu — số tính đến %s giờ VN lúc hỏi.",
        "open_all": "Mọi câu hỏi số liệu Sun đang hỏi thẳng MES — số tính đến %s giờ VN lúc hỏi.",
        "golive": "DJVN dùng MES thật từ tháng %s — số trước tháng này không tính.",
        "unknown": "Mình không rõ \"nhà máy %s\" là nhà máy nào nên nêu cả TMS và DJVN:",
    },
    "en": {
        "off": "Sun's data warehouse is switched off, so I could not read the snapshot date or the data range — not guessing.",
        "err": "I could not read the data warehouse right now, so I am not stating a snapshot date or range — not guessing.",
        "snap": "The MES copy in the warehouse was taken on %s.",
        "nosnap": "Could not read the warehouse snapshot date.",
        "span": "Output data in the warehouse: from %s to %s.",
        "nospan": "The warehouse has no output rows for this factory yet.",
        "open": "From %s (the month still open) Sun queries MES directly for every question — figures as of %s Vietnam time when asked.",
        "open_all": "Sun queries MES directly for every data question — figures as of %s Vietnam time when asked.",
        "golive": "DJVN has used MES for real since %s — earlier figures are not counted.",
        "unknown": "I do not know which factory \"%s\" is, so here are both TMS and DJVN:",
    },
    "ko": {
        "off": "Sun 데이터 창고가 꺼져 있어 사본 날짜와 데이터 범위를 읽지 못했습니다 — 추측하지 않습니다.",
        "err": "지금 데이터 창고를 읽지 못해 사본 날짜와 범위를 말씀드리지 않습니다 — 추측하지 않습니다.",
        "snap": "창고의 MES 사본 생성일: %s.",
        "nosnap": "창고 사본 날짜를 읽지 못했습니다.",
        "span": "창고의 생산 실적 데이터: %s ~ %s.",
        "nospan": "창고에 이 공장의 생산 실적 데이터가 아직 없습니다.",
        "open": "%s(아직 마감되지 않은 달)부터는 Sun이 질문마다 MES에 직접 조회합니다 — 수치는 질문 시점 %s(베트남 시간) 기준입니다.",
        "open_all": "모든 수치 질문은 Sun이 MES에 직접 조회합니다 — 수치는 질문 시점 %s(베트남 시간) 기준입니다.",
        "golive": "DJVN은 %s부터 MES를 실제로 사용 — 그 이전 수치는 집계하지 않습니다.",
        "unknown": "\"%s 공장\"이 어느 공장인지 몰라 TMS와 DJVN을 모두 안내합니다:",
    },
}


def _lang(locale: Any) -> str:
    loc = str(locale or "vi").lower()
    if loc.startswith("ko"):
        return "ko"
    if loc.startswith("vi"):
        return "vi"
    return "en"


async def answer(factories: List[str], locale: Any, now_vn: datetime, unknown: Optional[str] = None) -> str:
    """Cau tra loi theo tung nha may; moi ngay deu doc tu kho / build_core, gio lay tu now_vn."""
    L = _TXT[_lang(locale)]
    # 113 chay UTC: gio co mui khac -> doi ve VN truoc khi lay HH:MM va thang dang mo (17:30 UTC 31/10 = 01/11 VN).
    if now_vn.tzinfo is not None:
        now_vn = now_vn.astimezone(dw_reader.VN_TZ)
    codes =[c for c in (factories or []) if c in FACTORIES] or list(FACTORIES)
    hhmm = "%02d:%02d" % (now_vn.hour, now_vn.minute)
    on = dw_reader.enabled()
    reads = await asyncio.gather(*[_read_factory(c) for c in codes]) if on else [None] * len(codes)
    parts: List[str] = []
    if unknown:
        parts.append(L["unknown"] % unknown)
    for code, info in zip(codes, reads):
        lines: List[str] = []
        if not on:
            lines.append(L["off"])
            lines.append(L["open_all"] % hhmm)
        elif info.get("error"):
            lines.append(L["err"])
            lines.append(L["open_all"] % hhmm)
        else:
            snap = info.get("snap")
            lines.append(L["snap"] % _d(snap) if snap else L["nosnap"])
            first, last = info.get("first"), info.get("last")
            lines.append(L["span"] % (_d(first), _d(last)) if first and last else L["nospan"])
            # Khong co ngay ban sao -> month_closed coi moi thang la mo: noi dung nhu vay.
            lines.append(L["open"] % (_open_from(snap, now_vn), hhmm) if snap else L["open_all"] % hhmm)
        gl = _go_live(code)
        if gl:
            lines.append(L["golive"] % gl)
        parts.append("**%s**\n" % DISPLAY[code] + "\n".join("- " + x for x in lines))
    return "\n\n".join(parts)


# ------------------------------------------------------------------ loc dau ra chat
_FIXED = {
    "vi": ("Mình là Sun, trợ lý dữ liệu MES. Mình chỉ nêu ngày và con số khi đọc được từ dữ liệu — bạn hỏi kèm "
           "nhà máy (TMS/DJVN), loại số liệu và mốc thời gian giúp mình nhé. Muốn biết dữ liệu cập nhật đến đâu, "
           "bạn hỏi \"số liệu đến ngày nào?\"."),
    "en": ("I am Sun, the MES data assistant. I only state dates and figures read from the data — please ask with "
           "the factory (TMS/DJVN), the kind of data and the period. To see how fresh the data is, ask "
           "\"data up to when?\"."),
    "ko": ("저는 MES 데이터 도우미 Sun입니다. 날짜와 수치는 데이터에서 읽은 것만 말씀드립니다 — 공장(TMS/DJVN), "
           "데이터 종류, 기간을 함께 물어봐 주세요. 데이터가 언제까지 반영됐는지는 \"데이터 언제까지?\"라고 물어보세요."),
}

_OUT_YEAR = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")
_OUT_DATE = re.compile(r"\d{1,2}\s*[/.\-]\s*\d{1,2}")
_OUT_PERIOD = re.compile(
    r"(\bthang\s*(\d|mot|hai|ba|bon|bay|tam|chin|muoi|gieng|chap)\b|\bquy\s*(\d|i{1,3}|iv|mot|hai|ba|bon)\b|"
    r"\bq[1-4]\b|\bquarter\b|\b(january|february|april|june|july|august|september|october|november|december)\b|"
    r"\d+\s*(st|nd|rd|th)\b|\d\s*(월|년|일|분기|개|건|줄))")
# So bang chu + don vi du lieu ("ba line", "three months"). Bo cac chu khong dau trung tu thuong: "mot"/"one"
# ("mot ngay tot lanh"), "nam" (Viet Nam ngay nay), "sau" (sau ngay cap nhat), "tram" (tram), "ngan" (ngan ngay),
# "tu" (thang tu / tu thang). Tuong tu "thang nam/sau/tu" khong o _OUT_PERIOD.
_OUT_WORDNUM = re.compile(
    r"\b(hai|ba|bon|bay|tam|chin|muoi|nghin|trieu|two|three|four|five|six|seven|eight|nine|ten|"
    r"hundred|thousand|million|dozen)\s+(line|day\s*chuyen|dong|ban\s*ghi|nha\s*may|ngay|thang|tuan|loi|san\s*pham|"
    r"lines|rows|records|days|weeks|months|years|factories|defects|units|products)\b")

# Nam dinh chu ("june2024", "FY2024", "2024Q3"): _CODE_TOKEN coi la ma va xoa ca nam -> bat rieng tren cau goc.
# Chi nhan tien to la ten thang / fy / cy / q / h, va khong dinh "-": ma may "TMS-2024-01", "LOT2024" van giu.
_MONTH_EN = (r"january|february|march|april|may|june|july|august|september|october|november|december|"
             r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec")
_OUT_YEAR_GLUED = re.compile(
    r"(?<![a-z0-9_\-])(?:(?:fy|cy|q[1-4]|h[12]|" + _MONTH_EN + r")[\-']?)?(?:19|20)\d{2}(?:q[1-4]|h[12])?(?![0-9_\-])"
    r"|\b(?:fy|cy)\s*'?\d{2}\b")

# Moc thoi gian TUONG DOI chi la loi khi gan voi do moi / pham vi du lieu ("cap nhat den hom qua", "data up to
# last year", "작년까지") — mot minh "hom nay" / "today" la xa giao ("Hom nay ban the nao?") nen KHONG chan.
# Manh: tu dung duoc voi dong tu cap nhat. Yeu ("nay", "now", "hien tai", "현재"): chi khi dung ngay sau "den/until/까지".
_REL_STRONG = (
    r"\bhom\s+(?:nay|qua|kia|truoc)\b|\bbua\s+(?:nay|qua|truoc)\b|\bngay\s+mai\b|"
    r"\b(?:tuan|thang|nam|quy)\s+(?:truoc|nay|qua|ngoai|roi|vua\s+roi|vua\s+qua)\b|\bgan\s+day\b|\bmoi\s+day\b|"
    r"\b(?:vai|may|mot\s+vai|mot\s+so)\s+(?:ngay|hom|tuan|thang|nam)\s+(?:truoc|qua)\b|"
    r"\b(?:cuoi|dau|giua)\s+(?:tuan|thang|nam|quy)\b|"
    r"\b(?:today|yesterday|tonight|recently|lately|ytd|mtd|ago)\b|"
    r"\b(?:last|this|previous|past|prior|current)\s+(?:few\s+)?(?:days?|weeks?|weekend|months?|quarters?|years?)\b|"
    r"\b(?:year|month)[\s\-]to[\s\-]date\b|"
    r"\b(?:start|end|beginning|middle)\s+of\s+(?:the|this|last)\s+(?:week|month|quarter|year)\b|"
    r"어제|그제|그저께|오늘|작년|올해|금년|전년|지난|이번\s*(?:달|주|해|분기)|최근|전월|전주|금월|금주|"
    r"며칠\s*전|몇\s*(?:일|주|달|개월|년)\s*전|월초|월말|연초|연말|" + (
        # Moc TUONG LAI: LLM hua "du lieu se cap nhat tuan sau" cung la moc bia nhu "den hom qua".
        # "sau" khong theo "khi/do": "cap nhat hang nam sau khi chot so" la quy trinh, khong phai moc.
        r"\bngay\s+kia\b|\b(?:tuan|thang|nam|quy)\s+(?:sau(?!\s+(?:khi|do))|toi|ke\s+tiep|tiep\s+theo)\b|"
        r"\bsap\s+toi\b|\bthoi\s+gian\s+toi\b|\b(?:vai|may|mot\s+vai)\s+(?:ngay|hom|tuan|thang)\s+(?:toi|nua)\b|"
        r"\b(?:tomorrow|tmr)\b|\b(?:next|coming|upcoming)\s+(?:few\s+)?(?:days?|weeks?|weekend|months?|quarters?|years?)\b|"
        r"\bin\s+(?:a\s+)?(?:few|couple\s+of|several)\s+(?:days?|weeks?|months?|hours?)\b|"
        r"\blater\s+(?:today|tonight|this\s+(?:week|month|year))\b|"
        # B58b: "sang tuan/nam" = "tuan/nam sau"; "tuan ke" (khong phai "tuan ke hoach/ke toan"); "bua sau".
        r"\bsang\s+(?:tuan|thang|nam|quy)\b|\btuan\s+ke\b(?!\s+(?:hoach|toan))|\bbua\s+sau\b(?!\s+(?:khi|do))|"
        # Ten thu + toi/sau/nay. Da gap dau nen de trung: "thu tu nay/sau" = "thu tu" (trinh tu) -> "thu tu" chi
        # nhan "toi"; "hinh chu nhat" khong phai chu nhat; "CN" (cong nhan) chi nhan "toi".
        r"\bthu\s+(?:[2-7]|hai|ba|nam|sau|bay)\s+(?:toi|sau(?!\s+(?:khi|do))|nay)\b|\bthu\s+tu\s+toi\b|"
        r"(?<!hinh\s)\bchu\s+nhat\s+(?:toi|sau(?!\s+(?:khi|do))|nay)\b|\bcn\s+toi\b|"
        r"\b(?:next|coming|this\s+coming)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
        # 다음 주/달: chi khi theo sau la tro tu / ranh — "다음 주요 데이터" (= cac du lieu chinh sau day) giu.
        r"내일|모레|내년|명년|향후|조만간|추후|곧|이번\s*주말|"
        r"다음\s*(?:주|달|월|해|분기)(?=에|부터|까지|중|초|말|쯤|경|께|\s|$|[.,!?)])"))
# Moc tuong lai MO ("mai", "som", "soon"): chi tinh khi cau co tro tu tuong lai ("se/will/예정") — "som nhat",
# "as soon as" la cach noi, khong phai hua ngay cap nhat.
# "on Monday" / "월요일에" cung la moc mo: "we met on Monday" la ke chuyen, chi chan khi co will/예정/겠.
_FUTURE_SOFT = re.compile(r"\bmai\b(?!\s+mai)|\bsom\b(?!\s+(?:nhat|hon))|(?<!as\s)\bsoon\b(?!\s+as\b)|\bshortly\b|"
                          r"\bon\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|[월화수목금토일]요일")
_FUTURE_AUX = re.compile(r"\bse\b|\bsap\b|du\s+kien|\bwill\b|'ll\b|\bgoing\s+to\b|\bshall\b|\bexpected\b|"
                         r"\bscheduled\b|예정|겠|될\s*것|할\s*것")
_REL_WEAK = (r"\bnay\b|\bhien\s+(?:tai|nay)\b|\bbay\s+gio\b|\bluc\s+nay\b|\bnow\b|\bpresent\b|현재|지금|"
             r"\b(?:" + _MONTH_EN + r")\b|\bthang\s+(?:gieng|hai|ba|tu|nam|sau|bay|tam|chin|muoi|chap)\b")
# Chu the do moi: thieu no thi cau co "hom nay"/"today" la chao hoi, khong phai noi ve du lieu.
_FRESH_SUBJ = re.compile(
    r"du\s+lieu|so\s+lieu|\bdl\b|kien\s+thuc|thong\s+tin|cap\s+nhat|dong\s+bo|\bdata\b|\bdataset|\bdatabase|"
    r"\bknowledge\b|\binformation\b|\binfo\b|\brecords\b|\bfigures\b|\bupdat\w*|\brefresh\w*|\bsync\w*|"
    r"\btrain(?:ed|ing)\b|\bcut[\s\-]?off\b|데이터|자료|정보|수치|업데이트|갱신|학습|지식|반영|동기화")
# Dong tu / tinh tu do moi: di voi tu tuong doi manh o bat ky dau trong cau ("last updated yesterday").
_FRESH_VERB = re.compile(
    r"cap\s+nhat|dong\s+bo|lam\s+moi|moi\s+nhat|gan\s+nhat|chua\s+co|da\s+co|se\s+co|khong\s+co|co\s+san|"
    r"\bupdat\w*|\brefresh\w*|\bsync\w*|\btrain(?:ed|ing)\b|\bcut[\s\-]?off\b|\blatest\b|\bmost\s+recent\b|"
    r"\b(?:un)?available\b|\bnot\s+yet\b|\bno\s+data\b|\bcovers?\b|\bcoverage\b|\bincludes?\b|\bcontains?\b|"
    r"bao\s+gom|"
    r"업데이트|갱신|반영|학습|최신|동기화|없|있습니다|있어요")
_REL_STRONG_RX = re.compile(_REL_STRONG)
# "den / until" + toi da 3 tu dem ("het", "the end of") + moc (manh hoac yeu).
_FRESH_UNTIL = re.compile(
    r"\b(?:den|toi|cho\s+den|tinh\s+den|until|till|through|thru|up\s*to|as\s+of|as\s+at|since)"
    r"(?:\s+(?:het|ngay|luc|the|end|of|cuoi|dau|khoang|around|about)){0,3}\s+(?:" + _REL_STRONG + "|" + _REL_WEAK + ")")
# Tieng Han: moc + 까지 / 기준 / 부터 ("작년까지", "어제 기준").
_FRESH_KO = re.compile(r"(?:" + _REL_STRONG + "|" + _REL_WEAK + r")\s*(?:까지|기준|부터)")
# Dau dong danh so "1. ", "2) " la danh sach, khong phai so lieu.
_LIST_NUM = re.compile(r"(?m)^\s*\d{1,2}[.)]\s+")


def _relative_freshness(t: str) -> bool:
    """Cau (da gap dau) noi do moi / pham vi du lieu bang moc tuong doi."""
    for sent in re.split(r"[.!?\n。;]+", t):
        if not _FRESH_SUBJ.search(sent):
            continue
        if _FRESH_UNTIL.search(sent) or _FRESH_KO.search(sent):
            return True
        if _FRESH_VERB.search(sent) and _REL_STRONG_RX.search(sent):
            return True
        if _FRESH_VERB.search(sent) and _FUTURE_SOFT.search(sent) and _FUTURE_AUX.search(sent):
            return True
    return False


def _has_unsourced_fact(reply: str) -> Optional[str]:
    """Ly do (de ghi log) neu cau chat co ngay / nam / ky / con so khong co nguon; None neu sach."""
    # Bo ky tu vo hinh (Cf: ZWSP, WJ, SHY...) — "hom​qua" khong duoc lach bo loc; o day thien ve chan.
    t = "".join(" " if unicodedata.category(ch) == "Cf" else ch for ch in _fold(reply))
    # Ma nha may / line / may (FAC01, DJVN1, TMS-023-0001) giu nguyen — bo ma TRUOC khi tim nam / ngay, neu khong
    # "023-00" trong ma may thanh ngay. Q3 / "3rd" xet tren cau goc (Q3 trong dang ma).
    bare = _CODE_TOKEN.sub(" ", t)
    bare = _LIST_NUM.sub(" ", bare)
    for name, rx, src in (("ky", _OUT_PERIOD, t), ("so_chu", _OUT_WORDNUM, t), ("nam", _OUT_YEAR, bare),
                          ("nam_dinh_chu", _OUT_YEAR_GLUED, t), ("ngay", _OUT_DATE, bare)):
        if rx.search(src):
            return name
    if re.search(r"\d", bare):
        return "so"
    if _relative_freshness(t):
        return "moc_tuong_doi"
    return None


def guard_chat_reply(reply: Any, locale: Any) -> Any:
    """Cau chat xa giao (LLM) co ngay / nam / con so -> thay bang cau co dinh. Luat 5: so chi tu du lieu."""
    if not isinstance(reply, str) or not reply.strip():
        return reply
    why = _has_unsourced_fact(reply)
    if not why:
        return reply
    logger.info("[B58] chat tu neu %s -> thay cau co dinh: %r", why, reply[:160])
    return _FIXED[_lang(locale)]
