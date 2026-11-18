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
import os
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.adapters import dw_reader
from app.dw import gio_vn  # B64-2: the one VN clock source (hom_nay / bay_gio)
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len
from app.planner.factory_registry import live_display_map, live_factories, validate_factory_mapping  # MUSE-BAI57: nguon duy nhat
from app.ai import khung_tra_loi as ktl

logger = logging.getLogger(__name__)

# Ma goc trong kho -> ten nguoi dung goi. Thu tu = thu tu tra loi khi cau khong neu nha may.
# MUSE-BAI57: doc tu factory_registry, khong khai lai; DISPLAY la anh xa theo nha may -> kiem khoa luc nap.
FACTORIES: Tuple[str, ...] = live_factories()
DISPLAY = live_display_map()
validate_factory_mapping(DISPLAY, "data_freshness.DISPLAY")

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


def _entity_in(text: str) -> Optional[str]:
    try:
        from app.planner.domain_registry import get_registry
        return get_registry().canonical_entity(str(text or "").lower())
    except Exception as e:  # ontology hong -> coi nhu khong biet, regex _DATA_WORD van chan
        logger.warning("B58: khong doc duoc ontology (%s)", type(e).__name__)
        return None


_TU_NHA_MAY_HAN_CACHE = None


def _tu_nha_may_han():
    """[tu loai tieng Han cho nha may] tu ontology.yaml khung.tu_loai_han['nha_may'], cache 1 lan.
    Dung registry neu da nap (ton trong doc cua no); khong thi doc truc tiep file yaml mac dinh
    de tranh nap toan bo registry chi cho tu nay. Missing file or missing
    key -> [] (no Korean match); a syntax error or duplicate key raises
    YamlChatLoi."""
    global _TU_NHA_MAY_HAN_CACHE
    if _TU_NHA_MAY_HAN_CACHE is not None:
        return _TU_NHA_MAY_HAN_CACHE
    raw = {}
    try:
        from app.planner import domain_registry as _dr
        _reg = getattr(_dr, "_registry_singleton", None)
        if _reg is not None:
            raw = ((getattr(_reg, "_doc", None) or {}).get("khung") or {}).get("tu_loai_han") or {}
    except Exception:
        raw = {}
    if not isinstance(raw, dict) or not raw.get("nha_may"):
        try:
            from app.yaml_chat import YamlChatLoi, nap_chat

            _p = os.path.join(os.path.dirname(__file__), "..", "config", "ontology.yaml")
            with open(_p, "r", encoding="utf-8") as _f:
                _doc = nap_chat(_f) or {}
            raw = ((_doc.get("khung") or {}).get("tu_loai_han") or {})
        except YamlChatLoi:
            raise
        except Exception:
            raw = {}
    ds = raw.get("nha_may") if isinstance(raw, dict) else None
    out = [str(x) for x in ds if str(x)] if isinstance(ds, list) else []
    _TU_NHA_MAY_HAN_CACHE = out
    return out


def _mau_nha_may():
    """[(mau, 'nha_may')] vi/en + tu Han lay tu cau hinh (khong literal trong code)."""
    mau = [(r'nha\s*may|factory|plant', 'nha_may')]
    mau += [(re.escape(w), 'nha_may') for w in _tu_nha_may_han()]
    return mau


_B58_FUTURE_KO_CACHE = None


def _b58_future_ko():
    """Korean future-marker regex fragments for B58, from the shared time
    config (config/thoi_gian_ghep.yaml, key b58_future_ko, ratchet-exempt).
    This module holds no Hangul literal for them. Missing file/key -> ""
    (no Korean future match); a YAML syntax error raises, like
    _tu_nha_may_han. Result is cached for the process."""
    global _B58_FUTURE_KO_CACHE
    if _B58_FUTURE_KO_CACHE is not None:
        return _B58_FUTURE_KO_CACHE
    out = ""
    try:
        from app.yaml_chat import YamlChatLoi, nap_chat

        _p = os.path.join(os.path.dirname(__file__), "..", "config", "thoi_gian_ghep.yaml")
        with open(_p, "r", encoding="utf-8") as _f:
            _doc = nap_chat(_f) or {}
        _raw = _doc.get("b58_future_ko")
        if isinstance(_raw, list):
            out = "".join(str(x) for x in _raw if str(x))
    except YamlChatLoi:
        raise
    except Exception as e:  # noqa: BLE001 - missing config degrades to no Korean match
        logger.warning("B58: cannot read b58_future_ko (%s)", type(e).__name__)
        out = ""
    _B58_FUTURE_KO_CACHE = out
    return out

_REL_DAY_OFFSET_KO_CACHE = None


def _rel_day_offset_ko():
    """Korean relative-day words -> day offsets, from thoi_gian_ghep.yaml.

    Reads key ngay_tuong_doi (nay -> 0, truoc -> -1, truoc_nua -> -2),
    keeping only the words that contain a Hangul code point, like
    _b58_future_ko above. This module holds no Korean literal for them.
    Missing file/key -> {} (no Korean relative-day match); a YAML syntax
    error raises, like _tu_nha_may_han. Result is cached for the process.
    """
    global _REL_DAY_OFFSET_KO_CACHE
    if _REL_DAY_OFFSET_KO_CACHE is not None:
        return _REL_DAY_OFFSET_KO_CACHE
    out = {}
    try:
        from app.yaml_chat import YamlChatLoi, nap_chat

        _p = os.path.join(os.path.dirname(__file__), "..", "config", "thoi_gian_ghep.yaml")
        with open(_p, "r", encoding="utf-8") as _f:
            _doc = nap_chat(_f) or {}
        _raw = _doc.get("ngay_tuong_doi") or {}
        for _key, _off in (("nay", 0), ("truoc", -1), ("truoc_nua", -2)):
            for _w in _raw.get(_key) or []:
                _w = str(_w).strip()
                if _w and any(0xAC00 <= ord(_c) <= 0xD7A3 or 0x1100 <= ord(_c) <= 0x11FF or 0x3130 <= ord(_c) <= 0x318F for _c in _w):
                    out[_w] = _off
    except YamlChatLoi:
        raise
    except Exception as e:  # noqa: BLE001 - missing config degrades to no Korean match
        logger.warning("B58: cannot read ngay_tuong_doi (%s)", type(e).__name__)
        out = {}
    _REL_DAY_OFFSET_KO_CACHE = out
    return out



def _bo_cap_so_nha_may(t):
    # B110: so nha may (nha may 1 / 1 congjang) qua ham chung thay cho _FACTORY_NUM viet cung.
    try:
        from app.planner import thuc_the
        caps = thuc_the.tim_cap_tu_loai(
            t,
            _mau_nha_may(),
            '\\d{1,2}',
            phan_cach_sau='\\s*')
    except Exception:
        return t
    if not caps:
        return t
    chars = list(t)
    for _loai, _ten, a, b, ka, kb in caps:
        for i in range(a, b):
            chars[i] = ' '
        for i in range(ka, kb):
            chars[i] = ' '
    return ''.join(chars)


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
    rest = _CODE_TOKEN.sub(" ", _bo_cap_so_nha_may(t))
    if re.search(r"\d", rest):
        return False
    return True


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
        if code in live_factories() and code not in found:
            found.append(code)
    if found:
        return [c for c in live_factories() if c in found], None
    unknown = None
    for _loai, cand, _a, _b, _ka, _kb in thuc_the.tim_cap_tu_loai(
            _fold(text),
            _mau_nha_may(),
            r'[a-z0-9][a-z0-9_\-]*',
            hop_le=lambda ten, a, b: ten not in _FAC_WORD_SKIP):
        unknown = cand.strip()
        if unknown:
            break
    return list(live_factories()), unknown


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


def _lang(locale: Any) -> str:
    from app.ai.khung_tra_loi import ngon_ngu  # C24L: mot cho chuan hoa locale (la -> en)
    return ("vi", "en", "ko")[ngon_ngu(locale)]


async def answer(factories: List[str], locale: Any, now_vn: datetime, unknown: Optional[str] = None) -> str:
    """Cau tra loi theo tung nha may; moi ngay deu doc tu kho / build_core, gio lay tu now_vn."""
    lg = _lang(locale)
    cau = lambda ma, **tp: ktl.cau(ma, lg, **tp)  # noqa: E731 — cau chu nam o khung_tra_loi
    # 113 chay UTC: gio co mui khac -> doi ve VN truoc khi lay HH:MM va thang dang mo (17:30 UTC 31/10 = 01/11 VN).
    if now_vn.tzinfo is not None:
        now_vn = now_vn.astimezone(dw_reader.VN_TZ)
    codes =[c for c in (factories or []) if c in live_factories()] or list(live_factories())
    hhmm = "%02d:%02d" % (now_vn.hour, now_vn.minute)
    on = dw_reader.enabled()
    reads = await asyncio.gather(*[_read_factory(c) for c in codes]) if on else [None] * len(codes)
    parts: List[str] = []
    if unknown:
        parts.append(cau("df_unknown", x=unknown))
    for code, info in zip(codes, reads):
        lines: List[str] = []
        if not on:
            lines.append(cau("df_off"))
            lines.append(cau("df_open_all", h=hhmm))
        elif info.get("error"):
            lines.append(cau("df_err"))
            lines.append(cau("df_open_all", h=hhmm))
        else:
            snap = info.get("snap")
            lines.append(cau("df_snap", d=_d(snap)) if snap else cau("df_nosnap"))
            first, last = info.get("first"), info.get("last")
            lines.append(cau("df_span", a=_d(first), b=_d(last)) if first and last else cau("df_nospan"))
            # Khong co ngay ban sao -> month_closed coi moi thang la mo: noi dung nhu vay.
            lines.append(cau("df_open", m=_open_from(snap, now_vn), h=hhmm) if snap else cau("df_open_all", h=hhmm))
        gl = _go_live(code)
        if gl:
            lines.append(cau("df_golive", m=gl))
        parts.append("**%s**\n" % live_display_map()[code] + "\n".join("- " + x for x in lines))
    return "\n\n".join(parts)


# ------------------------------------------------------------------ loc dau ra chat
# cau co dinh: lay tu khung_tra_loi (khong giu ban sao); ten _FIXED giu cho cac test cu
_FIXED = {lg: ktl.cau("df_co_dinh", lg) for lg in ("vi", "en", "ko")}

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
_EN_MONTH_NAMES = (r"january|february|march|april|may|june|july|august|september|october|november|december|"
             r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec")
_OUT_YEAR_GLUED = re.compile(
    r"(?<![a-z0-9_\-])(?:(?:fy|cy|q[1-4]|h[12]|" + _EN_MONTH_NAMES + r")[\-']?)?(?:19|20)\d{2}(?:q[1-4]|h[12])?(?![0-9_\-])"
    r"|\b(?:fy|cy)\s*'?\d{2}\b")

# Moc thoi gian TUONG DOI chi la loi khi gan voi do moi / pham vi du lieu ("cap nhat den hom qua", "data up to
# last year", "작년까지") — mot minh "hom nay" / "today" la xa giao ("Hom nay ban the nao?") nen KHONG chan.
# Manh: tu dung duoc voi dong tu cap nhat. Yeu ("nay", "now", "hien tai", "현재"): chi khi dung ngay sau "den/until/까지".
# Moc TUONG LAI: LLM hua "du lieu se cap nhat tuan sau" cung la moc bia nhu "den hom qua".
# "sau" khong theo "khi/do": "cap nhat hang nam sau khi chot so" la quy trinh, khong phai moc.
# "ngay mai" / "tonight" sit in the strong part but are future markers too: this list only
# classifies markers for the echo exemption (B58 H-1); _REL_STRONG matches exactly as before.
_REL_FUTURE = (
    r"\bngay\s+mai\b|\btonight\b|"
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
    # Korean future markers live in the shared time config
    # (thoi_gian_ghep.yaml, key b58_future_ko). The lookahead rule for
    # them still applies (a bare following noun phrase stays allowed).
    # removesuffix: with no Korean part loaded, the base ends in "|"
    # (an empty alternative would match everything), so drop it.
    + _b58_future_ko()).removesuffix("|")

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
    r"며칠\s*전|몇\s*(?:일|주|달|개월|년)\s*전|월초|월말|연초|연말|" + _REL_FUTURE)
# Moc tuong lai MO ("mai", "som", "soon"): chi tinh khi cau co tro tu tuong lai ("se/will/예정") — "som nhat",
# "as soon as" la cach noi, khong phai hua ngay cap nhat.
# "on Monday" / "월요일에" cung la moc mo: "we met on Monday" la ke chuyen, chi chan khi co will/예정/겠.
_FUTURE_SOFT = re.compile(r"\bmai\b(?!\s+mai)|\bsom\b(?!\s+(?:nhat|hon))|(?<!as\s)\bsoon\b(?!\s+as\b)|\bshortly\b|"
                          r"\bon\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|[월화수목금토일]요일")
_FUTURE_AUX = re.compile(r"\bse\b|\bsap\b|du\s+kien|\bwill\b|'ll\b|\bgoing\s+to\b|\bshall\b|\bexpected\b|"
                         r"\bscheduled\b|예정|겠|될\s*것|할\s*것")
_REL_WEAK = (r"\bnay\b|\bhien\s+(?:tai|nay)\b|\bbay\s+gio\b|\bluc\s+nay\b|\bnow\b|\bpresent\b|현재|지금|"
             r"\b(?:" + _EN_MONTH_NAMES + r")\b|\bthang\s+(?:gieng|hai|ba|tu|nam|sau|bay|tam|chin|muoi|chap)\b")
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
_REL_FUTURE_RX = re.compile(_REL_FUTURE)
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


def _only_echoes_question_markers(reply: str, question: Any) -> bool:
    """True when every relative time marker in the reply is a phrase already present in
    the question (compared after accent folding) and none of them is a future marker.
    A soft future marker with a future auxiliary is never exempt (owner rule H-1 = a)."""
    if not isinstance(question, str) or not question.strip():
        return False
    t = "".join(" " if unicodedata.category(ch) == "Cf" else ch for ch in _fold(reply))
    q = "".join(" " if unicodedata.category(ch) == "Cf" else ch for ch in _fold(question))
    if not q.strip():
        return False
    if _FUTURE_SOFT.search(t) and _FUTURE_AUX.search(t):
        return False
    markers = [m.group(0) for m in _REL_STRONG_RX.finditer(t)]
    if not markers:
        return False
    for m in markers:
        if _REL_FUTURE_RX.search(m) or m.strip() not in q:
            return False
    return True


_NUMERIC_REASONS = ("ky", "so_chu", "nam", "nam_dinh_chu", "ngay", "so")


def _echoes_in(question: str, text: str) -> bool:
    """text occurs in the question with no digit glued on either side, so "thang 1"
    is not an echo of "thang 11" and "3 dot" is not an echo of "13 dot"."""
    return re.search(r"(?<!\d)" + re.escape(text) + r"(?!\d)", question) is not None


def _widen_digits(src: str, start: int, end: int) -> str:
    """The match widened over digits glued to it ("1" inside "11" -> "11")."""
    while start > 0 and src[start - 1].isdigit():
        start -= 1
    while end < len(src) and src[end].isdigit():
        end += 1
    return src[start:end]


# ------------------------------------------------------------------ date-value echo (KHOAN-B58-0610)
# A date/month in the reply echoes the question when it denotes the same
# calendar day/month, whatever its surface form ("6/10", "06/10", "6/10/2026",
# "ngay 6 thang 10", "2026-10-06", "October 6", "10wol 6il"). A missing year is
# resolved to the most recent past occurrence, the convention the planner
# already uses for a year-less date (nam_thieu = "qua_khu_gan_nhat"). A date
# value is (day, month, year) with day None for a bare month. A reply day only
# echoes a question day; a reply month echoes a question month or the month of
# a question day. Bare years and bare numbers keep the verbatim rule.
_DateValue = Tuple[Optional[int], int, Optional[int]]

_MONTH_EN = {name: i + 1 for i, name in enumerate(
    ("january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"))}
_MONTH_EN_ABBR = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7,
                  "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
_DATE_ISO = re.compile(r"(?<!\d)((?:19|20)\d{2})[-/](\d{1,2})[-/](\d{1,2})(?!\d)")
_DATE_DMY = re.compile(r"(?<!\d)(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*/\s*((?:19|20)\d{2})(?!\d)")
_DATE_DM = re.compile(r"(?<!\d)(\d{1,2})\s*[/.\-]\s*(\d{1,2})(?!\d)")
# Word-form dates and bare periods above are read through the shared time
# centre (time_expressions.hieu_thoi_gian) in _values_from_time_expressions
# below; only the digit-only forms keep a local pattern here.


_Y4_RX = re.compile(r"(?:19|20)\d{2}")
_DAY_KEYS = ("day_text", "day_full", "day_month")
_MONTH_KEYS = ("month", "month_year")


def _digit_runs(txt: str) -> List[Tuple[int, int, int]]:
    """(start, end, value) of each digit run in txt, in order."""
    runs: List[Tuple[int, int, int]] = []
    i = 0
    while i < len(txt):
        if txt[i].isdigit():
            j = i
            while j < len(txt) and txt[j].isdigit():
                j += 1
            runs.append((i, j, int(txt[i:j])))
            i = j
        else:
            i += 1
    return runs


def _day_next_to(text: str, start: int, end: int) -> Optional[Tuple[int, int, int]]:
    """Day number written right before a span ("6 thang 10") or right after
    it ("thang 10 ngay 6", "october 6"): a plain digit run, 1..31."""
    i = start
    while i > 0 and text[i - 1] == " ":
        i -= 1
    j = i
    while j > 0 and text[j - 1].isdigit():
        j -= 1
    if j < i and (j == 0 or text[j - 1] == " "):
        v = int(text[j:i])
        if 1 <= v <= 31:
            return (v, j, i)
    i = end
    while i < len(text) and text[i] == " ":
        i += 1
    if text[i:i + 4] == "ngay":
        i += 4
        while i < len(text) and text[i] == " ":
            i += 1
    j = i
    while j < len(text) and text[j].isdigit():
        j += 1
    if j > i:
        v = int(text[i:j])
        if 1 <= v <= 31:
            return (v, i, j)
    return None


def _values_from_time_expressions(text: str, _add: Any) -> None:
    """Word-form day/period values via the shared time centre.

    Digit-only forms are already covered by the local patterns in
    _date_values; this only adds what those cannot read: a full day or a
    bare period written with words ("ngay 6 thang 10", "thang 10",
    "october 2026", "10-wol"). A value keeps the old convention: the
    year stays empty when the matched text names no year, so the caller
    still resolves it to the most recent past occurrence. A period the
    centre cannot pin down ("thang 9 den ngay nao") still names its unit,
    recovered from the digits or the name inside the matched text.
    """
    from app.planner import time_expressions as _te

    try:
        elems = _te.hieu_thoi_gian(text)
    except Exception as e:  # noqa: BLE001 - centre unreadable: keep the digit-only values
        logger.warning("B58: time_expressions unreadable (%s)", type(e).__name__)
        return
    for x in elems:
        key = x.get("key")
        loai = x.get("loai")
        s, e = x.get("span") or (0, 0)
        txt = x.get("text") or ""
        if key in _MONTH_KEYS and loai == "hoi_lai":
            runs = _digit_runs(txt)
            y4 = None
            mon = None
            for (_a, _b, v) in runs:
                if 1900 <= v <= 2099:
                    y4 = v
                elif mon is None and 1 <= v <= 12:
                    mon = v
            if mon is None:
                mon = _MONTH_EN.get(txt.strip(), _MONTH_EN_ABBR.get(txt.strip()))
            if mon is not None:
                _add((None, mon, y4), s, e)
            continue
        if loai != "moc" or not x.get("from") or not x.get("to"):
            continue
        has_y4 = _Y4_RX.search(txt) is not None
        f = date.fromisoformat(x["from"])
        t = date.fromisoformat(x["to"])
        y = f.year if has_y4 else None
        if key in _DAY_KEYS:
            _add((f.day, f.month, y), s, e)
        elif key in _MONTH_KEYS:
            d = _day_next_to(text, s, e)
            if d is not None:
                _add((d[0], f.month, y), d[1], d[2])
            _add((None, f.month, y), s, e)
        elif key == "date_range":
            runs = _digit_runs(txt)
            used = -1
            for dt, want in ((f, f.day), (t, t.day)):
                for (_a, _b, v) in runs:
                    if v == want and _a > used:
                        _add((dt.day, dt.month, y), s + _a, s + _b)
                        used = _b
                        break
        elif key == "month_span":
            cands: List[Tuple[int, int, int]] = []
            for (_a, _b, v) in _digit_runs(txt):
                if 1 <= v <= 12:
                    cands.append((v, s + _a, s + _b))
            pos = 0
            for w in txt.split(" "):
                if not w:
                    continue
                at = txt.find(w, pos)
                if at < 0:
                    break
                pos = at + len(w)
                mon = _MONTH_EN.get(w, _MONTH_EN_ABBR.get(w))
                if mon is not None:
                    cands.append((mon, s + at, s + at + len(w)))
            cands.sort(key=lambda c: c[1])
            used = -1
            for dt, want in ((f, f.month), (t, t.month)):
                for (v, cs, ce) in cands:
                    if v == want and cs > used:
                        _add((None, dt.month, y), cs, ce)
                        used = ce
                        break


def _date_values(text: str) -> List[Tuple[_DateValue, int, int]]:
    """Date/month values in folded text, each with its span. Day forms first so
    a month-only form inside a full date does not add a second value."""
    out: List[Tuple[_DateValue, int, int]] = []
    covered: List[Tuple[int, int]] = []

    def _add(value: _DateValue, start: int, end: int) -> None:
        if value[0] is not None:
            clock = re.match(r"[tT ]\d{1,2}:\d{2}(?::\d{2})?(?!\d)", text[end:])
            if clock:
                end += clock.end()
        if value[1] is None or not 1 <= value[1] <= 12:
            return
        if value[0] is not None and not 1 <= value[0] <= 31:
            return
        if any(start < ce and cs < end for cs, ce in covered):
            return
        covered.append((start, end))
        out.append((value, start, end))

    def _num(group: Any) -> Optional[int]:
        return int(group) if group is not None else None

    for m in _DATE_ISO.finditer(text):
        _add((_num(m.group(3)), _num(m.group(2)), _num(m.group(1))), m.start(), m.end())
    for m in _DATE_DMY.finditer(text):
        _add((_num(m.group(1)), _num(m.group(2)), _num(m.group(3))), m.start(), m.end())
    for m in _DATE_DM.finditer(text):
        _add((_num(m.group(1)), _num(m.group(2)), None), m.start(), m.end())
    _values_from_time_expressions(text, _add)
    return out


_REL_DAY_OFFSET = {"hom qua": -1, "bua qua": -1, "yesterday": -1,
                   "hom nay": 0, "bua nay": 0, "today": 0,
                   "hom kia": -2, "bua truoc": -2, **_rel_day_offset_ko()}


def _today_vn() -> date:
    """Today in Vietnam time, the reference for a year-less date and for a
    relative marker in the question. From gio_vn, the one VN clock, so a
    faked clock in tests reaches this function too."""
    return gio_vn.hom_nay()


def _relative_day_values(text: str, today: date) -> List[Tuple[_DateValue, int, int]]:
    """Day values for relative markers the code already extracts
    (_REL_STRONG_RX): 'hom qua' / 'yesterday' / 'eoje' is today - 1, and so on."""
    out: List[Tuple[_DateValue, int, int]] = []
    for m in _REL_STRONG_RX.finditer(text):
        offset = _REL_DAY_OFFSET.get(m.group(0).strip())
        if offset is None:
            continue
        day = today + timedelta(days=offset)
        out.append(((day.day, day.month, day.year), m.start(), m.end()))
    return out


def _resolved_year(day: int, month: int, today: date) -> Optional[int]:
    """Year of the most recent past occurrence of day/month (planner convention)."""
    try:
        candidate = date(today.year, month, day)
    except ValueError:
        return None
    return candidate.year if candidate <= today else candidate.year - 1


def _same_day(a: _DateValue, b: _DateValue, today: date) -> bool:
    if a[0] != b[0] or a[1] != b[1]:
        return False
    if a[2] is not None and b[2] is not None:
        return a[2] == b[2]
    if a[2] is None and b[2] is None:
        return True
    known = a[2] if a[2] is not None else b[2]
    return _resolved_year(a[0], a[1], today) == known


def _date_echoes(reply_value: _DateValue, question_values: List[Tuple[_DateValue, int, int]],
                 today: date) -> bool:
    """True when the reply value only repeats a date/month the question states."""
    if reply_value[0] is None:
        return any(qv[1] == reply_value[1]
                   and (reply_value[2] is None or qv[2] is None or reply_value[2] == qv[2])
                   for qv, _, _ in question_values)
    return any(qv[0] is not None and _same_day(reply_value, qv, today)
               for qv, _, _ in question_values)


def _value_at(values: List[Tuple[_DateValue, int, int]], start: int, end: int) -> Optional[_DateValue]:
    for value, vs, ve in values:
        if vs < end and start < ve:
            return value
    return None


def _only_echoes_question_numbers(reply: str, question: Any, today: Any = None) -> bool:
    """True when every date / period / year / bare-number occurrence in the reply
    is a verbatim echo of the CURRENT question (after accent folding, Cf stripped),
    checked occurrence by occurrence on the same regexes _has_unsourced_fact uses.
    A bare digit counts only with the word right before it or right after it
    ("thang 11" echoes, "11 dot" does not unless the question has "11 dot").
    A soft future marker with a future auxiliary is never exempt (owner rule H-1 = a).
    History is never consulted: only the current question can echo a number."""
    if not isinstance(question, str) or not question.strip():
        return False
    t = "".join(" " if unicodedata.category(ch) == "Cf" else ch for ch in _fold(reply))
    q = "".join(" " if unicodedata.category(ch) == "Cf" else ch for ch in _fold(question))
    if not q.strip():
        return False
    if _FUTURE_SOFT.search(t) and _FUTURE_AUX.search(t):
        return False
    stripped = _CODE_TOKEN.sub(" ", t)
    stripped = _LIST_NUM.sub(" ", stripped)
    today = today or _today_vn()
    q_values = _date_values(q) + _relative_day_values(q, today)
    reply_values = _date_values(t)
    stripped_values = _date_values(stripped)
    found_any = False
    for rx, src in (( _OUT_PERIOD, t), (_OUT_WORDNUM, t), (_OUT_YEAR, stripped),
                    (_OUT_YEAR_GLUED, t), (_OUT_DATE, stripped)):
        for m in rx.finditer(src):
            found_any = True
            matched = _widen_digits(src, m.start(), m.end()).strip()
            if not matched or _REL_FUTURE_RX.search(matched):
                return False
            if _echoes_in(q, matched):
                continue
            value = _value_at(reply_values if src is t else stripped_values, m.start(), m.end())
            if value is None or not _date_echoes(value, q_values, today):
                return False
    covered = []
    for rx, src in ((_OUT_YEAR, stripped), (_OUT_DATE, stripped)):
        for m in rx.finditer(src):
            covered.append((m.start(), m.end()))
    for rx, src in ((_OUT_PERIOD, t), (_OUT_WORDNUM, t), (_OUT_YEAR_GLUED, t)):
        for m in rx.finditer(src):
            start = 0
            while True:
                idx = stripped.find(m.group(0), start)
                if idx < 0:
                    break
                covered.append((idx, idx + len(m.group(0))))
                start = idx + 1
    tokens = [(m.group(0), m.start(), m.end()) for m in re.finditer(r"[^\W\d_]+", stripped)]
    for dm in re.finditer(r"\d+", stripped):
        if any(dm.start() >= cs and dm.end() <= ce for cs, ce in covered):
            continue
        found_any = True
        value = _value_at(stripped_values, dm.start(), dm.end())
        if value is not None and _date_echoes(value, q_values, today):
            continue
        digit = dm.group(0)
        prev_word = None
        next_word = None
        for word, ws, we in tokens:
            if we <= dm.start():
                prev_word = word
            if ws >= dm.end() and next_word is None:
                next_word = word
        candidates = []
        if prev_word:
            candidates.append(prev_word + " " + digit)
            candidates.append(prev_word + digit)
        if next_word:
            candidates.append(digit + " " + next_word)
            candidates.append(digit + next_word)
        if not candidates:
            candidates.append(digit)
        if not any(_echoes_in(q, c) for c in candidates):
            return False
    if not found_any:
        return False
    if _relative_freshness(t) and _REL_STRONG_RX.search(t) and not _only_echoes_question_markers(reply, question):
        return False
    return True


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


def guard_chat_reply(reply: Any, locale: Any, question: Any = None, today: Any = None) -> Any:
    """Cau chat xa giao (LLM) co ngay / nam / con so -> thay bang cau co dinh. Luat 5: so chi tu du lieu.
    The LLM reply is kept when its only finding is relative markers that echo the question (H-1)."""
    if not isinstance(reply, str) or not reply.strip():
        return reply
    why = _has_unsourced_fact(reply)
    if not why:
        return reply
    if why == "moc_tuong_doi" and _only_echoes_question_markers(reply, question):
        return reply
    if why in _NUMERIC_REASONS:
        echoes = (_only_echoes_question_numbers(reply, question, today)
                  if today is not None else _only_echoes_question_numbers(reply, question))
        if echoes:
            return reply
    logger.info("[B58] chat tu neu %s -> thay cau co dinh: %r", why, reply[:160])
    return ktl.cau("df_co_dinh", locale)
