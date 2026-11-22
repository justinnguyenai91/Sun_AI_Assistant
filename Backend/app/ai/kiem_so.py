"""B65-2 (tang 7) — kiem so trong cau tra loi, CHE DO CHI GHI LOG.

Moi so trong chat_text phai truy duoc ve nguon: o so cua bang (rows), tong Σ tung cot, chi_so.gop, ty le tung
dong, ban nhan dinh, cau hoi, ghi chu / data_notes. So khong truy duoc = "so la" -> ghi log [KiemSo] va khoa
kiem_so trong messages.response_json. Mac dinh KHONG chan, KHONG sua cau tra loi; B65-2b L2: bat co env
KIEM_SO_CHAN thi app/ai/chan_so.py chan cau LLM viet co so la (viet lai 1 lan -> cau mau).

Luat:
  - Khong chac -> khong gan co, ghi ly do vao loai_tru (ngay / gio / nam / ma line / so thu tu / so 0 / so
    khong doc duoc). Bao nham lam hong thuoc do hon la bo sot vai so.
  - Moi ham cong khai khong nem loi voi dau vao rac (None, chuoi rat dai, ky tu an, dict long sau...).
  - Trang thai nguon giu trong contextvar nhu data_notes: moi request mot ban; list sua tai cho de task con
    (asyncio.gather) ghi ve dung request.

Chi dung stdlib (+ chi_so / data_freshness cua Sun).
"""
from __future__ import annotations

import bisect
import contextvars
import logging
import math
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.planner import chi_so
from app.planner import time_expressions

logger = logging.getLogger(__name__)

_state: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("sun_kiem_so", default=None)

# Gioi han de mot cau tra loi / bang khong lo khong lam cham request (che do log khong duoc ton thoi gian)
MAX_VAN_BAN = 20000
MAX_SO_KIEM = 500
MAX_DONG = 2000
MAX_DONG_CHI_TIET = 300
MAX_O_DONG = 200
MAX_DUYET = 50000
MAX_SAU = 30
MAX_LOAI_TRU = 20
MAX_SO_LA_LOG = 10
CAU_HOI_LOG = 80

# Ky tu vo hinh xoa han (ZWSP / ZWNJ / ZWJ / WJ / BOM / soft hyphen / variation selector); khoang trang la -> " "
_AN_XOA = dict.fromkeys(map(ord, "​‌‍⁠﻿­️︎"), None)
# B65-2a: MOI khoang trang Unicode (Zs: NBSP, U+202F, U+2009, U+2007, U+3000...) -> " ". Sun / LLM in nhom nghin
# bang U+202F ("10 160"); liet ke tay tung ky tu thi lot ky tu moi -> lay theo lop Unicode.
_AN_CACH = {cp: " " for cp in range(0x80, 0x3001) if unicodedata.category(chr(cp)) == "Zs"}
# Gach noi / gach ngang / dau tru Unicode -> "-": ngay "2026\u201107..." va ma "TMS\u2011036..." (U+2011)
# moi khop luat che ngay / ma cua data_freshness. Du bien the (U+2010..U+2015, U+2212) — sua mot bien the la lot
# bien the khac (ca bien B64-5c). Gach dai giua hai so ('5\u20147') thanh '5-7': chi doi dau cua so sau, gia tri
# tuyet doi giu nguyen.
_TRU_UNICODE = {ord(c): "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"}

# Nhom nghin bang dau cach ("10 160", "1 234 567,5"): chi gop khi nhom dau 1-3 chu so va MOI nhom sau dung 3 chu
# so — "line 2 10 cai" / "2026 100" khong bi gop. Nhanh nay thu truoc nhanh so thuong.
_SO = re.compile(r"(?<![\w])[-+]?(?:\d{1,3}(?: \d{3})+(?!\d)(?:[.,]\d+)?|\d[\d.,]*)%?")
# Che truoc khi tach so — thu tu quan trong (URL truoc ngay, ngay truoc nam). Moi muc: (ly do, regex).
# Ngay / gio phai chat: "1.234" khong duoc bi coi la ngay 1/23.
_CHE = [
    ("url", re.compile(r"https?://\S+")),
    ("emoji_so", re.compile(r"\d⃣")),
    ("ngay", re.compile(r"(?<!\d)\d{4}-\d{1,2}-\d{1,2}(?:[ t]\d{1,2}:\d{2}(?::\d{2})?)?(?!\d)")),
    ("ngay", re.compile(r"(?<!\d)\d{1,2}-\d{1,2}-\d{4}(?!\d)")),
    ("ngay", re.compile(r"(?<!\d)\d{1,2}\.\d{1,2}\.\d{4}(?!\d)")),
    ("ngay", re.compile(r"(?<![\d.,])\d{1,2}\s*/\s*(?:\d{4}|\d{1,2}(?:\s*/\s*(?:\d{4}|\d{2}))?)(?![\d.,]?\d)")),
    ("gio", re.compile(r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)")),
    ("gio", re.compile(r"(?<![\w.,])\d{1,2}h(?:\d{2})?\b")),
    # B65-2b: gio VN viet bang chu "13 giờ 15 phút" (eval 9869 cau 50 chep gio bat dau thuc te 13:15:11). Chi gio
    # 0-23 + phut 0-59 lien nhau; co the la thoi luong "2 giờ 30 phút" -> khong chac la so bia, khong gan co
    ("gio", re.compile(r"(?<![\w.,])(?:[01]?\d|2[0-3])[ \t]*gio[ \t]*[0-5]?\d(?![\d.,]?\d)(?:[ \t]*phut\b)?")),
    # So thu tu / ten line-may danh so: "ca 2", "top 5", "hang 1", "line 3", "#1", "1st".
    # Moc ky (thang 9, quy 3, tuan 41, 9월...) KHONG viet o day: lay tu time_expressions.hieu_thoi_gian (_che)
    ("ky_thu_tu", re.compile(
        r"\b(?:ca|ngay|shift|day|top|hang|thu|lan|buoc|muc|"
        r"line|may|nha\s*may|day\s*chuyen|xuong|factory|plant|machine|step|rank|no\.?)\s*#?\d{1,3}(?![\d.,]?\d)")),
    ("ky_thu_tu", re.compile(r"#\d{1,4}\b|\b\d{1,3}(?:st|nd|rd|th)\b|\d{1,3}\s*(?:위|번째|차|일)")),
    # [ \t]* thay \s*: hai \s* lien nhau tren dong toan khoang trang (sau khi che ma) = O(n^2)
    ("so_thu_tu_dong", re.compile(r"(?m)^[ \t]*(?:[-*][ \t]*)?\**\d{1,2}[.)]\**[ \t]+")),
]
_HE_SO = [(re.compile(r"\s*(?:nghin|ngan|k)\b"), 1e3), (re.compile(r"\s*(?:trieu|tr)\b"), 1e6),
          (re.compile(r"\s*ty\b(?!\s*le)"), 1e9)]
_TRIEU_HOA = re.compile(r"\s*M\b")
_PHAN_TRAM_SAU = re.compile(r"\s*(?:%|phan\s*tram|percent)")
_NHOM_NGHIN = {".": re.compile(r"^\d{1,3}(?:\.\d{3})+$"), ",": re.compile(r"^\d{1,3}(?:,\d{3})+$")}


# ------------------------------------------------------------------ nguon (contextvar)
def begin() -> None:
    """Goi o dau moi cau hoi (canh data_notes.begin)."""
    _state.set({"rows": [], "nhan_dinh": [], "van_ban": [], "llm_viet": False})


def danh_dau_llm() -> None:
    """B65-2b L2: LLM vua tra chu cho request nay -> cau tra loi co the do LLM viet (chi cau nay moi bi chan)."""
    try:
        st = _state.get()
        if st is not None:
            st["llm_viet"] = True
    except Exception:  # noqa: BLE001
        pass


def llm_viet() -> bool:
    st = _state.get()
    return bool(st and st.get("llm_viet"))


_BAT = ("1", "true", "yes", "on")


def bat_chan() -> bool:
    """Co KIEM_SO_CHAN: chi "1/true/yes/on" (hoa thuong, khoang trang) moi bat; rong / rac / khong dat = tat
    (mac dinh an toan la hanh vi cu: chi ghi log)."""
    return str(os.getenv("KIEM_SO_CHAN") or "").strip().lower() in _BAT


def ghi_nguon(rows: Any = None, nhan_dinh: Any = None, van_ban: Any = None) -> None:
    """Them nguon so cho cau tra loi dang dung. Chua begin() / loi -> bo qua am tham (khong lam vo cau tra loi)."""
    try:
        st = _state.get()
        if st is None:
            return
        if isinstance(rows, (list, tuple)) and rows:
            st["rows"].append(list(rows[:MAX_DONG]))
        if nhan_dinh is not None:
            st["nhan_dinh"].append(nhan_dinh)
        if isinstance(van_ban, (list, tuple)):
            st["van_ban"].extend(str(x) for x in van_ban if x is not None)
        elif van_ban is not None:
            st["van_ban"].append(str(van_ban))
    except Exception as e:  # noqa: BLE001 — tang log khong duoc lam hong duong chinh
        logger.warning("[KiemSo] ghi_nguon loi: %s", type(e).__name__)


def nguon_hien_tai() -> Dict[str, Any]:
    st = _state.get() or {}
    return {"rows": list(st.get("rows") or []), "nhan_dinh": list(st.get("nhan_dinh") or []),
            "van_ban": list(st.get("van_ban") or [])}


# ------------------------------------------------------------------ doc so
def _gap_ky_tu(c: str) -> str:
    """Thuong + bo dau MOT ky tu, giu do dai (vi tri so khop giua ban gap va ban goc de cat doan trich)."""
    if c == "đ" or c == "Đ":
        return "d"
    lo = c.lower()
    if len(lo) != 1:
        return c
    g = "".join(ch for ch in unicodedata.normalize("NFD", lo) if unicodedata.category(ch) != "Mn")
    return g if len(g) == 1 else lo


def _lam_sach(text: Any) -> str:
    t = unicodedata.normalize("NFC", text if isinstance(text, str) else str(text))
    # surrogate le (input "\ud800") lam encode / regex sau do vo -> thay "?"
    t = t.encode("utf-8", "replace").decode("utf-8")
    return t.translate(_AN_XOA).translate(_AN_CACH).translate(_TRU_UNICODE)


def _doc(tok: str) -> List[Tuple[float, int]]:
    """Moi cach doc hop le cua mot token so (khong dau, khong %): [(gia tri, so chu so le)].

    Mo ho "1.234" / "1,234" (nghin hay thap phan) -> ca hai cach; khop mot cach la du. Khong doc duoc -> []."""
    s = tok.strip().lstrip("+-")
    if not s:
        return []
    if s.isdigit():
        return [(float(s), 0)]
    cham, phay = s.count("."), s.count(",")
    if cham and phay:
        v = chi_so.so(s)
        if v is None:
            return []
        return [(abs(v), len(s) - max(s.rfind("."), s.rfind(",")) - 1)]
    sep = "." if cham else ","
    if (cham or phay) == 1:
        a, b = s.split(sep)
        if not a.isdigit() or not b.isdigit():
            return []
        out = [(float(a + "." + b), len(b))]
        if len(b) == 3 and re.match(r"^[1-9]\d{0,2}$", a):
            out.append((float(a + b), 0))
        return out
    if _NHOM_NGHIN[sep].match(s):
        return [(float(s.replace(sep, "")), 0)]
    return []


_CHU = re.compile(r"[a-z]+")


def _so_ngay(out: List[str], a: int, b: int) -> bool:
    """out[a:b] la 1-2 chu so 1..31 dung rieng (khong dinh so / "1,234" hai ben)."""
    if not (0 <= a < b <= len(out)) or b - a > 2 or not all(c.isdigit() for c in out[a:b]):
        return False
    if a > 0 and (out[a - 1].isdigit() or (out[a - 1] in ".," and a > 1 and out[a - 2].isdigit())):
        return False
    if b < len(out) and (out[b].isdigit() or (out[b] in ".," and b + 1 < len(out) and out[b + 1].isdigit())):
        return False
    return 1 <= int("".join(out[a:b])) <= 31


def _che_ngay_ten_thang(gap: str, out: List[str], xoa) -> None:
    """B65-2 vong sua: so NGAY dung sat ten thang tieng Anh ("Oct 14, 2026", "14 Oct 2026", "September 9").

    Vi sao o day: hieu_thoi_gian chi hieu phan thang ("14 Oct 2026" -> span "Oct 2026", khong gom 14) hoac khong
    hieu ca cum ("Oct 14, 2026" -> []), nen so ngay bi gan co nham va lam lech ti le bao nham (B65-2b). Doi
    find() de hieu ngay se doi dinh tuyen — ngoai pham vi. Ten thang lay tu bang _MONTH_NAMES cua trung tam thoi
    gian (khong viet regex thoi gian rieng, luat B64-0). Bo "may": "5 may" = "5 máy" viet khong dau; "May 5" da
    duoc che o ky_thu_tu. Duyet tren gap (ten thang co the da bi che boi moc_ky), chu so doc tren out."""
    from app.planner.time_expressions import _MONTH_NAMES
    n = len(out)
    for m in _CHU.finditer(gap):
        w = m.group(0)
        if w == "may" or w not in _MONTH_NAMES:
            continue
        # ben phai: "Oct. 14", "Oct 14, 2026", "September 9th"
        i = m.end()
        if i < n and gap[i] == ".":
            i += 1
        k = i
        while k < n and k - i < 2 and gap[k] in " ,":
            k += 1
        if k > i:
            j = k
            while j < n and j - k < 3 and out[j].isdigit():
                j += 1
            if _so_ngay(out, k, j):
                xoa(k, j, "ngay")
        # ben trai: "14 Oct 2026", "14 October"
        k = m.start()
        i = k
        while i > 0 and k - i < 2 and gap[i - 1] == " ":
            i -= 1
        if i < k:
            j = i
            while j > 0 and i - j < 3 and out[j - 1].isdigit():
                j -= 1
            if _so_ngay(out, j, i):
                xoa(j, i, "ngay")


def _che(gap: str, goc: Optional[str] = None) -> Tuple[str, List[Tuple[int, int, str]]]:
    """Thay cac doan ngay / gio / moc ky / ma / thu tu bang khoang trang (giu do dai).

    goc = ban co dau cung do dai voi gap (de hieu_thoi_gian doc dung). Tra (van ban da che, cac doan che)."""
    doan: List[Tuple[int, int, str]] = []
    out = list(gap)

    def _xoa(a: int, b: int, ly_do: str) -> None:
        if any(ch.isdigit() for ch in out[a:b]):
            doan.append((a, b, ly_do))
        for i in range(a, b):
            out[i] = " "

    for ly_do, rx in _CHE[:6]:
        for m in rx.finditer("".join(out)):
            _xoa(m.start(), m.end(), ly_do)
    # Moc ky ("tháng 7 và 8", "quý 3 năm 2025", "T9", "9월"): trung tam thoi gian B64-0 — mot cho dinh nghia.
    # Doc tren ban co dau, cac doan da che o tren de trong; span tinh tren chuoi dua vao -> cung vi tri voi gap.
    if goc is not None and len(goc) == len(gap):
        from app.planner.time_expressions import hieu_thoi_gian
        dua = "".join(" " if out[i] == " " and gap[i] != " " else goc[i] for i in range(len(gap)))
        for cum in hieu_thoi_gian(dua):
            a, b = (cum.get("span") or (0, 0))[:2]
            if 0 <= a < b <= len(out):
                _xoa(a, b, "moc_ky")
        _che_ngay_ten_thang(gap, out, _xoa)
    # Ma line / may / PO (FC01, TMS-023-0001, L1): dung luat cua data_freshness — mot cho dinh nghia "ma"
    from app.services.data_freshness import _CODE_TOKEN
    for m in _CODE_TOKEN.finditer("".join(out)):
        _xoa(m.start(), m.end(), "ma")
    for ly_do, rx in _CHE[6:]:
        for m in rx.finditer("".join(out)):
            _xoa(m.start(), m.end(), ly_do)
    return "".join(out), doan


def _token_so(text: Any) -> Tuple[List[Tuple[int, str, List[Tuple[float, int]], bool, Optional[float],
                                               Optional[List[List[Tuple[float, int]]]]]],
                                    List[Tuple[int, int, str]], str]:
    """([(vi tri, token, cac cach doc, la %, he so, cach doc tung nhom)], cac doan da che, van ban goc da lam sach).

    Nguon cung qua day: ngay / ma trong nguon ("2026-10-14", "FC01") khong dong gop 14 / 1 vao tap so hop le.
    Token nhom nghin bang dau cach ("10 160"): cach doc chinh la so gop (10160); "cach doc tung nhom" giu [10], [160]
    vi "3 160 cai" co the la hai so rieng — kiem() chi gan co khi CA hai cach deu khong khop (khong chac -> khong co).
    Token khong co dau cach -> None."""
    goc = _lam_sach(text)[:MAX_VAN_BAN]
    gap = "".join(_gap_ky_tu(c) for c in goc)
    da_che, doan = _che(gap, goc)
    out = []
    for m in _SO.finditer(da_che):
        tok = m.group(0)
        pct = tok.endswith("%")
        tok = (tok[:-1] if pct else tok).rstrip(".,")
        het = m.start() + len(tok)
        if not pct:
            pct = bool(_PHAN_TRAM_SAU.match(gap, het))
        he_so = None
        for rx, f in _HE_SO:
            if rx.match(gap, het):
                he_so = f
                break
        # "M" hoa = trieu; "m" thuong la met -> xet tren ban goc (ban gap da thuong hoa)
        if he_so is None and _TRIEU_HOA.match(goc, het):
            he_so = 1e6
        # "9"*400 -> float inf: sai so inf khop moi thu -> bo, de token roi vao "khong_doc_duoc"
        phan = None
        if " " in tok:
            phan = [[(v, d) for v, d in _doc(x) if math.isfinite(v)] for x in tok.split(" ")]
        out.append((m.start(), tok, [(v, d) for v, d in _doc(tok.replace(" ", "")) if math.isfinite(v)], pct, he_so,
                    phan))
    return out, doan, goc


# ------------------------------------------------------------------ tap so hop le
def _them(tap: List[float], v: Any) -> None:
    f = chi_so.so(v) if not isinstance(v, float) else v
    if f is None or not math.isfinite(f):
        return
    tap.append(abs(f))
    if abs(f) <= 1:
        tap.append(abs(f) * 100)


def _them_van_ban(tap: List[float], s: Any) -> None:
    for _p, _t, docs, _pct, he_so, phan in _token_so(s)[0]:
        for v, _d in docs:
            _them(tap, v)
            if he_so:
                _them(tap, v * he_so)
        # "3 160" trong nguon: chua chac la nhom nghin -> ca tung nhom cung la so co nguon (nhu truoc B65-2a)
        for ds in phan or []:
            for v, _d in ds:
                _them(tap, v)


def _duyet(tap: List[float], obj: Any, dem: List[int], sau: int = 0) -> None:
    """Moi so (va so trong chuoi) cua cau truc long nhau; gioi han do sau / so phan tu."""
    dem[0] += 1
    if sau > MAX_SAU or dem[0] > MAX_DUYET:
        return
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        # khong float(obj) tran: int 10**400 nem OverflowError -> chi_so.so tra None
        _them(tap, obj)
    elif isinstance(obj, str):
        if obj.strip():
            _them_van_ban(tap, obj[:2000])
    elif isinstance(obj, dict):
        for v in list(obj.values())[:MAX_O_DONG * 5]:
            _duyet(tap, v, dem, sau + 1)
    elif isinstance(obj, (list, tuple, set)):
        for v in list(obj)[:MAX_DUYET]:
            _duyet(tap, v, dem, sau + 1)
    else:
        f = chi_so.so(obj)
        if f is not None:
            _them(tap, f)


_CHI_SO_GOP = ("plan_attainment", "defect", "yield", "oa", "op", "oq", "oee")


def _them_gop(tap: List[float], g: Any) -> None:
    if not isinstance(g, dict):
        return
    for k in ("gia_tri", "tu", "mau", "so_dong"):
        if g.get(k) is not None:
            _them(tap, g.get(k))
    for tp in (g.get("thanh_phan") or {}).values():
        _them_gop(tap, tp)


# B65-2b: dem / tong theo nhan. LLM hay dem "25 máy quá hạn" (so dong co Tinh trang = "Quá hạn chưa làm") hoac cong
# "CA01: 11 566,8 phút" (Σ loss_minutes cua cac dong CA01) — so co that trong bang nhung khong o nao ghi san (eval 9869
# cau 15/19/50/97). Chu SP H57 phuong an a: khop dem / tong theo nhan -> giu. KHONG them hieu / ty le giua hai o hay hai
# nhan: to hop cap lam tap so day dac, so bia nao cung khop. Dem / tong theo nhan la SO LUONG -> de trong tap rieng
# (tap_nhan), chi so voi token khong phai %: "44 %" tung khop nham Σ loi cua RA01 = 44 (A19 eval 9869).
# Tran de tap khong phinh va ban_ghi khong cham:
MAX_NHAN_COT = 30      # cot chuoi co toi da 30 gia tri khac nhau moi la cot nhan (ma vat tu / ten may -> khong)
MAX_COT_NHAN = 6       # so cot nhan dung
MAX_COT_SO_NHAN = 20   # so cot so duoc cong theo nhan
MAX_TONG_NHAN = 3000   # so gia tri dem / tong theo nhan toi da them vao tap moi bang
# Cot ty le / trung binh: cong theo nhan vo nghia (Σ% cac dong) va chi lam day tap
_COT_KHONG_CONG = re.compile(r"pct|percent|%|ty[ _]?le|rate|ratio|avg|average|trung[ _]?binh|mean")


def _cot_khong_cong(k: Any) -> bool:
    return bool(_COT_KHONG_CONG.search("".join(_gap_ky_tu(c) for c in str(k))))


def _them_theo_nhan(tap_nhan: List[float], tong_ds: Optional[List[float]], so_dong: List[Dict[str, float]],
                    nhan_dong: List[Dict[str, str]], nhan: Dict[str, set], n_dong: int) -> None:
    """Dem so dong moi nhan + tong tung cot so theo nhan (xem chu thich MAX_NHAN_COT)."""
    cot_nhan = [k for k, vs in nhan.items() if 2 <= len(vs) <= MAX_NHAN_COT and len(vs) < n_dong][:MAX_COT_NHAN]
    if not cot_nhan:
        return
    cot_so: List[str] = []
    for d in so_dong:
        for c in d:
            if c not in cot_so and len(cot_so) < MAX_COT_SO_NHAN and not _cot_khong_cong(c):
                cot_so.append(c)
    them = 0
    for k in cot_nhan:
        dem_n: Dict[str, int] = {}
        tong_n: Dict[Tuple[str, str], float] = {}
        for sd, nh in zip(so_dong, nhan_dong):
            v = nh.get(k)
            if v is None:
                continue
            dem_n[v] = dem_n.get(v, 0) + 1
            for c in cot_so:
                f = sd.get(c)
                if f is not None:
                    tong_n[(v, c)] = tong_n.get((v, c), 0.0) + f
        for x in list(dem_n.values()) + list(tong_n.values()):
            if them >= MAX_TONG_NHAN:
                return
            if math.isfinite(x):
                tap_nhan.append(abs(float(x)))
            them += 1
        if tong_ds is not None:
            tong_ds.extend(abs(x) for x in tong_n.values())


def _tap_tu_rows(tap: List[float], rows: Any, dem: List[int], tong_ds: Optional[List[float]] = None,
                 tap_nhan: Optional[List[float]] = None) -> None:
    ds = [r for r in list(rows or [])[:MAX_DONG] if isinstance(r, dict)]
    if not ds:
        _duyet(tap, rows, dem)
        return
    _them(tap, float(len(ds)))
    tong: Dict[str, float] = {}
    nhan: Dict[str, set] = {}
    so_dong: List[Dict[str, float]] = []
    nhan_dong: List[Dict[str, str]] = []
    # B65-2 vong sua: ban_ghi chay dong bo trong request — bang 2000 dong mat ~1,6 s (moi chuoi o qua _token_so +
    # hieu_thoi_gian, moi dong 7 lan chi_so.gop). Phan dat chi lam cho MAX_DONG_CHI_TIET dong dau va moi chuoi
    # mot lan; o so, tong cot, so nhan, ty le ca bang van tinh tren toan bang (re). Chi la log: payload khong doi.
    da_doc: set = set()
    for i, r in enumerate(ds):
        chi_tiet = i < MAX_DONG_CHI_TIET
        sd: Dict[str, float] = {}
        nh: Dict[str, str] = {}
        so_dong.append(sd)
        nhan_dong.append(nh)
        for k, v in list(r.items())[:MAX_O_DONG]:
            f = None if isinstance(v, (bool, dict, list)) else chi_so.so(v)
            if f is not None and not math.isfinite(f):
                f = None
            if f is not None:
                tong[k] = tong.get(k, 0.0) + f
                sd[k] = f
                _them(tap, f)
                if isinstance(v, str) and chi_tiet and v not in da_doc:  # chuoi mo ho "1.234" -> ca cach doc kia
                    da_doc.add(v)
                    _them_van_ban(tap, v)
            elif isinstance(v, str):
                nhan.setdefault(k, set()).add(v)
                nh[k] = v
                if chi_tiet and v not in da_doc:
                    da_doc.add(v)
                    _them_van_ban(tap, v)
            elif isinstance(v, (dict, list)) and chi_tiet:
                _duyet(tap, v, dem)
        # Ty le tung dong (ty_le_dat / loi / yield / OA / OP / OQ / OEE) tinh bang chinh chi_so
        if chi_tiet:
            for cs in _CHI_SO_GOP:
                _them_gop(tap, chi_so.gop([r], cs))
    for v in tong.values():
        _them(tap, v)
    if tong_ds is not None:
        tong_ds.extend(abs(v) for k, v in tong.items() if not _cot_khong_cong(k))
    for vs in nhan.values():
        _them(tap, float(len(vs)))
    _them_theo_nhan(tap if tap_nhan is None else tap_nhan, tong_ds, so_dong, nhan_dong, nhan, len(ds))
    for cs in _CHI_SO_GOP:
        _them_gop(tap, chi_so.gop(ds, cs))


def _tap_va_tong(nguon: Any, cau_hoi: Any = None) -> Tuple[List[float], List[float], List[float]]:
    """(tap so hop le, dem / tong theo nhan, cac tong cot + tong theo nhan) — da sap xep.

    Tap thu hai chi cho so luong (khong %); tap thu ba cho so lam tron "≈ 1 020 000"."""
    tap: List[float] = []
    tap_nhan: List[float] = []
    tong_ds: List[float] = []
    dem = [0]
    n = nguon if isinstance(nguon, dict) else {}
    for rows in n.get("rows") or []:
        _tap_tu_rows(tap, rows, dem, tong_ds, tap_nhan)
    for nd in n.get("nhan_dinh") or []:
        _duyet(tap, nd, dem)
    for s in list(n.get("van_ban") or []) + ([cau_hoi] if cau_hoi else []):
        if s is not None:
            _them_van_ban(tap, s)
    return (sorted(x for x in tap if math.isfinite(x)), sorted(tap_nhan),
            sorted(x for x in tong_ds if math.isfinite(x)))


def tap_hop_le(nguon: Any, cau_hoi: Any = None) -> List[float]:
    """Danh sach (da sap xep) tri tuyet doi moi so co nguon (gom ca dem / tong theo nhan)."""
    tap, tap_nhan, _tong = _tap_va_tong(nguon, cau_hoi)
    return sorted(tap + tap_nhan)


# B65-2b: "≈ / khoảng / gần + so tron" — LLM lam tron mot tong ("khoảng 1 020 000" cho Σ 1 019 894). Chi nhan khi
# so lam tron nam trong nua don vi cua chu so khac 0 cuoi cung VA so goc la mot TONG cot / tong theo nhan cua bang
# (khong so voi moi o: so tron nghin co nua don vi ±500 se trung o nao do).
# Chi cum xap xi DUNG NGAY TRUOC so, xet tren ban CO DAU: "chung"/"tam" khong dau trung "chúng"/"tâm" (vd "tâm điểm
# 1 000") -> chi nhan "chừng"/"tầm" co dau; ban khong dau chi nhan khoang/gan/xap xi (khong mo ho).
_XAP_XI = re.compile(r"(?:≈|~|∼|(?<!\w)(?:khoảng|khoang|gần|gan|xấp\s*xỉ|xap\s*xi|chừng|tầm|약|about|around|approx\.?"
                     r"|approximately|roughly)(?!\w))[ \t\u00a0*:]*$")
# Han Quoc dat "정도" SAU so ("1 000 정도")
_XAP_XI_SAU = re.compile(r"[\d.,\s\u00a0\u202f]*?\d[ \t\u00a0]*정도")


def _tron_khop_tong(tong_ds: List[float], v: float) -> bool:
    """So tron "≈ v" khop mot tong cua bang.

    Sai so = min(nua don vi chu so cuoi, 5 % v): "≈ 1 000 000" khong duoc nuot moi tong 500 000..1 500 000.
    So tron phai co >= 2 chu so co nghia (>= 1 khi v <= 10 000): "≈ 2 000 000" qua tho, khop gan nhu moi tong."""
    if not tong_ds or v < 100 or v != int(v):
        return False
    n, z = int(v), 0
    while n % 10 == 0 and z < 9:
        n //= 10
        z += 1
    if z < 1 or (len(str(n)) < 2 and v > 10000):
        return False
    return _co_trong(tong_ds, v, min(0.5 * 10 ** z, 0.05 * v))


def _co_trong(tap: List[float], v: float, sai: float) -> bool:
    i = bisect.bisect_left(tap, v - sai)
    return i < len(tap) and tap[i] <= v + sai


# ------------------------------------------------------------------ kiem
def kiem(text: Any, cau_hoi: Any = None, nguon: Any = None) -> Dict[str, Any]:
    """{so_cau: so luong so da xet trong cau tra loi, so_la: [{gia_tri, doan}], loai_tru: [{gia_tri, ly_do}]}.

    Khong bao gio nem loi: loi ben trong -> so_la rong + loai_tru ghi ly do."""
    out: Dict[str, Any] = {"so_cau": 0, "so_la": [], "loai_tru": []}
    try:
        if text is None or (isinstance(text, str) and not text.strip()):
            out["loai_tru"].append({"gia_tri": None, "ly_do": "van_ban_rong"})
            return out
        if len(str(text)) > MAX_VAN_BAN:
            out["loai_tru"].append({"gia_tri": None, "ly_do": "cat_%d_ky_tu" % MAX_VAN_BAN})
        tap, tap_nhan, tong_ds = _tap_va_tong(nguon, cau_hoi)
        toks, doan_che, goc = _token_so(text)
        for _p, tok, docs, pct, he_so, phan in toks[:MAX_SO_KIEM]:
            if not docs:
                out["loai_tru"].append({"gia_tri": tok[:20], "ly_do": "khong_doc_duoc"})
                continue
            if all(v == 0 for v, _d in docs):
                out["loai_tru"].append({"gia_tri": tok[:20], "ly_do": "so_0"})
                continue
            # "2025" tran (khong kem chu thoi gian) hieu_thoi_gian khong bat -> khong chac la nam hay so luong:
            # khong gan co. Kiem bang so, khong them regex thoi gian (B64-0: moi cum thoi gian o time_expressions)
            if not pct and not he_so and tok.isdigit() and len(tok) == 4 and 1900 <= int(tok) <= 2099:
                out["loai_tru"].append({"gia_tri": tok, "ly_do": "so_nam"})
                continue
            out["so_cau"] += 1
            khop = False
            for v, d in docs:
                sai = 0.5 * 10 ** (-d) + (0.05 if pct else 0.0) + 1e-9 * max(1.0, v)
                if _co_trong(tap, v, sai) or (he_so and _co_trong(tap, v * he_so, sai * he_so)):
                    khop = True
                    break
                if not pct and (_co_trong(tap_nhan, v, sai) or (he_so and _co_trong(tap_nhan, v * he_so,
                                                                                    sai * he_so))):
                    khop = True
                    break
            # "3 160 cai" khi nguon co 3 va 160 rieng: doc gop khong khop nhung moi nhom deu co nguon -> khong chac
            # la so bia, khong gan co. Gia: bo sot so bia dung trung ghep tu cac nhom co that (hiem, chap nhan).
            if not khop and phan and all(ds for ds in phan):
                khop = all(any(_co_trong(tap, v, 0.5 * 10 ** (-d) + 1e-9 * max(1.0, v)) for v, d in ds)
                           for ds in phan)
            if not khop and not pct and not he_so and tong_ds:
                truoc = unicodedata.normalize("NFC", goc[max(0, _p - 20):_p].lower())
                if _XAP_XI.search(truoc) or _XAP_XI_SAU.match(goc, _p):
                    khop = any(d == 0 and _tron_khop_tong(tong_ds, v) for v, d in docs)
            if not khop:
                tu = max(0, _p - 12)
                out["so_la"].append({"gia_tri": tok[:20] + ("%" if pct else ""),
                                     "doan": goc[tu:tu + 30].replace("\n", " ")})
        if len(toks) > MAX_SO_KIEM:
            out["loai_tru"].append({"gia_tri": None, "ly_do": "qua_%d_so" % MAX_SO_KIEM})
        for a, b, ly_do in doan_che:
            if len(out["loai_tru"]) >= MAX_LOAI_TRU:
                break
            out["loai_tru"].append({"gia_tri": goc[a:b].strip()[:20], "ly_do": ly_do})
    except Exception as e:  # noqa: BLE001 — khong chac -> khong gan co
        logger.warning("[KiemSo] kiem loi: %s", type(e).__name__)
        out = {"so_cau": 0, "so_la": [], "loai_tru": [{"gia_tri": None, "ly_do": "loi_%s" % type(e).__name__}]}
    out["loai_tru"] = out["loai_tru"][:MAX_LOAI_TRU]
    return out


# ------------------------------------------------------------------ B87: nhan ky
# #1874: lan chay tuan 19..25/10 nhung LLM viet "(kỳ 25/10/2026, chưa kết thúc)" — kiem() che moi ngay nen khong ai
# so nhan ky voi from/to da chay. Cum thoi gian trong CAU TRA LOI doc bang hieu_thoi_gian (trung tam B64-0, khong
# regex thoi gian rieng); ky da chay doc tu payload (decision / plan), KHONG tu cau hoi.
#   - nhan ky (cum dung sau "kỳ / giai đoạn / period / 기간"): trung mot ky da chay (hoac ky do cat toi hom nay), hoac
#     ky con NAM TRONG ky da chay ma da bat dau (khong sau hom nay) va khong noi "chưa kết thúc" khi ky con da qua.
#   - ngay / ky nhac thuong ("tính đến 21/10", "kết thúc vào 25/10"): phai nam TRONG mot ky da chay, hoac la hom nay
#     (moc "tính đến"), ngay SX ke tiep (06:00 hom sau), hay ngay / ky co trong nguon (o bang, ghi chu, cau hoi).
#   - noi "kỳ chưa kết thúc / still open / 진행 중" ma moi ky da chay deu da qua -> lech.
# Khong co ky da chay (chat, hoi lai) -> khong kiem. Khong chac -> khong gan co.
_KY_NHAN_TRUOC = re.compile(r"(?:(?<![a-z])ky|giai\s*doan|khoang\s*thoi\s*gian|(?<![a-z])period|기간)[\s*:(]*"
                            r"(?:(?:tu|from)\s+)?[\s*]*$")
_KY_NHAN_SAU = re.compile(r"[\s*)]*기간")
_KY_NOI = {"-", "~", "->", "→", "to", "den", "toi", "until", "부터"}
_KY_MO_CAU = re.compile(r"chua\s*ket\s*thuc|still\s*(?:open|running|in\s*progress)|not\s*(?:yet\s*)?"
                        r"(?:over|finished|closed)|진행\s*중|끝나지\s*않")
# "chưa kết thúc" chi tinh la noi KY khi trong 40 ky tu truoc co "kỳ / period / 기간" hoac mot cum moc (hieu_thoi_gian)
# ("PO chưa kết thúc" khong tinh). Ten don vi thoi gian (tuan / thang...) KHONG viet o day — luat B64-0.
_KY_TU = re.compile(r"(?<![a-z])(?:ky|period)(?![a-z])|기간")
# Mot so 1-2 chu so dung rieng ngay sau cum moc (khong phai "25/10", "25.10", "25:00")
_SO_NGAY_SAU = re.compile(r"[ \t]{1,2}\d{1,2}(?![\d/.\-:,]?\d)")
_ISO_NGAY = re.compile(r"^(\d{4}-\d{2}-\d{2})")
MAX_KY_CHAY = 20


def _ngay(v: Any):
    from datetime import date as _date
    try:
        m = _ISO_NGAY.match(str(v or ""))
        return _date.fromisoformat(m.group(1)) if m else None
    except (TypeError, ValueError):
        return None


def ky_chay(payload: Any) -> List[Tuple[Any, Any]]:
    """Cac ky (from, to) DA CHAY: moi dict co ca from va to (hoac time_range) trong payload["decision"], sau <= 4.
    from > to / khong phai ngay -> bo."""
    out: List[Tuple[Any, Any]] = []

    def _duyet_ky(o: Any, sau: int) -> None:
        if sau > 4 or len(out) >= MAX_KY_CHAY:
            return
        if isinstance(o, dict):
            a, b = _ngay(o.get("from")), _ngay(o.get("to"))
            if a and b and a <= b and (a, b) not in out:
                out.append((a, b))
            for v in list(o.values())[:MAX_O_DONG]:
                if isinstance(v, (dict, list)):
                    _duyet_ky(v, sau + 1)
        elif isinstance(o, list):
            for v in o[:MAX_O_DONG]:
                _duyet_ky(v, sau + 1)

    try:
        p = payload if isinstance(payload, dict) else {}
        _duyet_ky(p.get("decision"), 0)
    except Exception as e:  # noqa: BLE001
        logger.warning("[KiemSo] ky_chay loi: %s", type(e).__name__)
    return out


def _doc_moc(text: str, moc) -> Dict[Tuple[int, int], Tuple[Any, Any]]:
    from app.planner.time_expressions import hieu_thoi_gian
    out: Dict[Tuple[int, int], Tuple[Any, Any]] = {}
    for x in hieu_thoi_gian(text, moc):
        a, b = _ngay(x.get("from")), _ngay(x.get("to"))
        # Split parts (nhom roi) still carry their own valid from/to, so the
        # second year/quarter of a list in the answer is checked too; a
        # hoi_lai without from/to stays unread (same validity gate as before).
        la_roi = x.get("loai") == "hoi_lai" and x.get("nhom") == "roi"
        if (x.get("loai") != "moc" and not la_roi) or x.get("key") == "now" or not (a and b) or a > b:
            continue
        s, e = (x.get("span") or (0, 0))[:2]
        out[(s, e)] = (a, b)
    return out


def _cum_ky(text: str, today, moc_ky=None) -> List[Dict[str, Any]]:
    """Cum moc trong text, gop "A – B" / "A to B" / "A부터 B까지" thanh mot khoang.

    moc_ky (ngay cuoi ky da chay, khac hom nay): ngay khong nam ("25/10", "10월 25일", "October 25") doc theo hom nay
    roi lech NAM so voi ky (ky sau hom nay -> nam truoc; ky nam truoc -> nam nay; tester B87 v1, v2). Doc them mot lan voi moc moc_ky; cum nao hai lan doc CHI lech nam -> lay ban
    moc_ky. Cum tuong doi ("hôm qua", "tuần này") lech ngay chu khong chi lech nam -> giu ban hom nay."""
    doc = _doc_moc(text, today)
    if moc_ky and moc_ky != today:
        for k, (a2, b2) in _doc_moc(text, moc_ky).items():
            a, b = doc.get(k, (None, None))
            if a and (a, b) != (a2, b2) and _chi_lech_nam(a, a2) and _chi_lech_nam(b, b2):
                doc[k] = (a2, b2)
    ds = [{"a": a, "b": b, "s": s, "e": e} for (s, e), (a, b) in sorted(doc.items())]
    out: List[Dict[str, Any]] = []
    for x in ds:
        if out:
            noi = "".join(_gap_ky_tu(c) for c in text[out[-1]["e"]:x["s"]]).replace("*", "").strip()
            if noi in _KY_NOI and out[-1]["a"] <= x["b"]:
                out[-1] = {"a": out[-1]["a"], "b": x["b"], "s": out[-1]["s"], "e": x["e"]}
                continue
        out.append(dict(x))
    return out


def _chi_lech_nam(x, y) -> bool:
    return x.month == y.month and x.day == y.day


def _ky_nguon(nguon: Any, cau_hoi: Any, today) -> Tuple[set, List[Tuple[Any, Any]]]:
    """(ngay co trong o bang, khoang co trong ghi chu) — duoc nhac du nam ngoai ky da chay.
    Tester B87: KHONG doc ky tu cau hoi (cau hoi "tháng 9" khong duoc lam giay phep cho nhan thang 9 khi plan da chay
    thang 10) — ky chi lay tu plan. cau_hoi giu trong chu ky de noi goi khong doi."""
    ngay: set = set()
    khoang: List[Tuple[Any, Any]] = []
    n = nguon if isinstance(nguon, dict) else {}
    for rows in n.get("rows") or []:
        for r in (rows if isinstance(rows, list) else [])[:MAX_DONG_CHI_TIET]:
            for v in (list(r.values())[:MAX_O_DONG] if isinstance(r, dict) else []):
                d = _ngay(v) if isinstance(v, str) else None
                if d:
                    ngay.add(d)
    for s in list(n.get("van_ban") or [])[:50]:
        try:
            khoang.extend((x["a"], x["b"]) for x in _cum_ky(_lam_sach(s)[:2000], today))
        except Exception:  # noqa: BLE001
            pass
    return ngay, khoang


def _nhan_ky_mo(a, b, ds, cuoi_mo) -> bool:
    """A label (a, b) names a calendar period still open (H67): some ran period starts
    at a and ends at an open-period end (calendar today or the production day in progress),
    with that end inside the label. Any other case keeps the old behaviour."""
    return any(ra == a and rb in cuoi_mo and a <= rb <= b for ra, rb in ds)


def kiem_ky(text: Any, ky: Any, cau_hoi: Any = None, nguon: Any = None, today=None) -> List[Dict[str, Any]]:
    """[{gia_tri, loai, doan}] cac nhan / moc ky lech voi ky da chay (loai: nhan_ky | ngoai_ky | ky_mo_sai).
    ky rong -> []. Khong bao gio nem loi (loi -> [])."""
    try:
        from datetime import timedelta
        ds = [(a, b) for a, b in (ky or []) if a and b and a <= b][:MAX_KY_CHAY]
        if not ds or not isinstance(text, str) or not text.strip():
            return []
        from datetime import datetime as _datetime
        _co_gio = today is None or isinstance(today, _datetime)
        _gio = today if isinstance(today, _datetime) else None
        if today is None:
            from app.planner.time_expressions import today_vn
            today = today_vn()
        elif isinstance(today, _datetime):
            today = time_expressions.gio_vn.bay_gio(today).date()
        # Open-period ends (H67): calendar today, plus the production day in progress
        # (before the day start it is still the previous calendar day). A bare date
        # carries no time of day, so no production day is inferred from it.
        cuoi_mo = {today}
        if _co_gio:
            try:
                from app.ai.lich_ca import ngay_sx_cua
                _ngay_sx = ngay_sx_cua(time_expressions.gio_vn.bay_gio(_gio))
                if _ngay_sx is not None:
                    cuoi_mo.add(_ngay_sx)
            except Exception:  # noqa: BLE001 — not sure -> calendar today only
                pass
        goc = _lam_sach(text)[:MAX_VAN_BAN]
        gap = "".join(_gap_ky_tu(c) for c in goc)
        ngay_nguon, khoang_nguon = _ky_nguon(nguon, cau_hoi, today)
        dung = set(ds) | {(a, today) for a, b in ds if a <= today <= b}
        out: List[Dict[str, Any]] = []

        def _them_lech(x: Dict[str, Any], loai: str) -> None:
            tu = max(0, x["s"] - 12)
            out.append({"gia_tri": goc[x["s"]:x["e"]].strip()[:40], "loai": loai,
                        "doan": goc[tu:x["e"] + 18].replace("\n", " ")})

        cum = _cum_ky(goc, today, max(b for _a, b in ds))
        for x in cum:
            a, b = x["a"], x["b"]
            if a < b and _SO_NGAY_SAU.match(gap, x["e"]):
                # "October 25": bo doc chi hieu "October" (ca thang), con so ngay ngay sau chua doc -> khong chac
                # cum noi ngay nao -> khong gan co
                continue
            if _KY_NHAN_TRUOC.search(gap[max(0, x["s"] - 30):x["s"]]) or _KY_NHAN_SAU.match(gap, x["e"]):
                # Quyet S1 21/10: nhan ky CON nam trong ky da chay hop le (tuan 01/10-07/10 trong ky thang 10; #1874
                # "kỳ 25/10/2026, chưa kết thúc" khi chay 19-25/10). Lech khi ra ngoai, hoac ky con da qua ma ngay sau
                # nhan noi "chưa kết thúc".
                if (a, b) in dung or (a, b) in khoang_nguon:
                    continue
                trong = any(ra <= a and b <= rb for ra, rb in ds + khoang_nguon)
                if not trong:
                    _them_lech(x, "nhan_ky")
                elif b < today and _KY_MO_CAU.search(gap[x["e"]:x["e"] + 25]):
                    _them_lech(x, "ky_mo_sai")
                continue
            # Plain mention only: an explicit "Ky / period" label above stays strict (B87).
            if _nhan_ky_mo(a, b, ds, cuoi_mo) or any(ra <= a and b <= rb for ra, rb in ds + khoang_nguon):
                continue
            if a == b and (a == today or a in ngay_nguon or any(a == rb + timedelta(days=1) for _ra, rb in ds)):
                continue
            _them_lech(x, "ngoai_ky")
        m = next((m for m in _KY_MO_CAU.finditer(gap) if _KY_TU.search(gap[max(0, m.start() - 40):m.start()])
                  or any(m.start() - 40 <= x["e"] <= m.start() for x in cum)), None)
        if m and all(b < today for _a, b in ds):
            out.append({"gia_tri": goc[m.start():m.end()][:40], "loai": "ky_mo_sai",
                        "doan": goc[max(0, m.start() - 12):m.end() + 18].replace("\n", " ")})
        return out[:MAX_SO_LA_LOG]
    except Exception as e:  # noqa: BLE001 — khong chac -> khong gan co
        logger.warning("[KiemSo] kiem_ky loi: %s", type(e).__name__)
        return []


# ------------------------------------------------------------------ ghi log
def nguon_payload(payload: Any) -> Dict[str, Any]:
    """Nguon da ghi + planner_result.data + data_notes — chung cho ban_ghi (log) va chan_so (chan) de hai noi
    kiem tren cung mot tap so."""
    p = payload if isinstance(payload, dict) else {}
    n = nguon_hien_tai()
    pr = p.get("planner_result")
    data = pr.get("data") if isinstance(pr, dict) else None
    if isinstance(data, list) and data:
        n["rows"].append(data[:MAX_DONG])
    try:
        from app.adapters import data_notes
        for note in data_notes.snapshot().get("notes") or []:
            n["van_ban"].extend(str(x) for x in (note if isinstance(note, (list, tuple)) else [note]))
    except Exception:  # noqa: BLE001
        pass
    return n


def ban_ghi(payload: Any, cau_hoi: Any, request_id: Any = None, answer_kind: Any = None,
            che_bi_mat: Any = None, chan: Any = None) -> Optional[Dict[str, Any]]:
    """Kiem chat_text cua payload tren nguon da ghi + planner_result.data + data_notes, ghi MOT dong log [KiemSo].

    che_bi_mat: ham che token (mes_token.scrub_secrets + bi mat cua request) — che cau hoi va doan trich TRUOC khi
    cat, de khong con nua token nao lot ra log / response_json. Tra ban ghi cho response_json (None neu loi)."""
    try:
        p = payload if isinstance(payload, dict) else {}
        n = nguon_payload(p)
        q = str(cau_hoi or "")
        text = p.get("chat_text")
        if che_bi_mat is not None:
            q = che_bi_mat(q)
            text = che_bi_mat(text) if isinstance(text, str) else text
        kq = kiem(text, q, n)
        intent = p.get("intent") if isinstance(p.get("intent"), dict) else {}
        rec = {"request_id": request_id, "answer_kind": answer_kind,
               "nguon": (str(intent.get("source"))[:40] if intent.get("source") is not None else None),
               "cau_hoi": _lam_sach(q)[:CAU_HOI_LOG], "so_cau": kq["so_cau"],
               "so_la_tong": len(kq["so_la"]), "so_la": kq["so_la"][:MAX_SO_LA_LOG],
               "loai_tru": kq["loai_tru"], "ky_thuat": kiem_ky_thuat(text, n)}
        lech = kiem_ky(text, ky_chay(p), q, n)
        if lech:  # B87: chi co khi lech -> log / response_json cu giu nguyen
            rec["ky_lech"] = lech
        if chan is not None:  # B65-2b L2: chi co khi bat co -> log / response_json cu giu nguyen khi tat
            rec["chan"] = chan
        import json as _json
        # The returned record keeps the raw question: history stores it in
        # response_json for internal review. The log line must not carry it:
        # the logged copy replaces cau_hoi with the shared safe form (length
        # plus short hash), so log lines still correlate by request_id / hash
        # but no character of the user question reaches the container log.
        log_rec = dict(rec)
        log_rec["cau_hoi"] = time_expressions.safe_log_text(q)
        logger.info("[KiemSo] " + _json.dumps(log_rec, ensure_ascii=False, default=str))
        return rec
    except Exception as e:  # noqa: BLE001
        logger.warning("[KiemSo] ghi log loi: %s", type(e).__name__)
        return None


# ------------------------------------------------------------------ B65-4d: chu ky thuat lot ra cau tra loi
# H1859: Sun goi y cau SQL va goi cot "defect_count" / "op_pct". Prompt da cam (tang 6); day CHI GHI LOG de do tan
# suat (khong chan, khong sua cau tra loi). Ten cot ky thuat = khoa co "_" / camelCase, lay tu khoa rows nguon +
# bang nhan giao dien (columns.NHAN) — chu thuong ("Line", "model", "MO01", "OEE %") khong bi co.
# SELECT / FROM viet HOA moi tinh: "select a line from the list" la cau tieng Anh thuong.
_KT_SQL_RE = re.compile(r"(?i:```\s*sql)|\bSELECT\b[\s\S]{1,400}?\bFROM\b")
_KT_TEN_RE = re.compile(r"_|[a-z][A-Z]")
_KT_TOI_DA = 20000


def kiem_ky_thuat(text: Any, nguon: Any = None) -> Dict[str, Any]:
    """{"sql": bool, "cot": [ten cot ky thuat co trong cau]}. Loi / dau vao rac -> {"sql": False, "cot": []}."""
    try:
        t = text if isinstance(text, str) else ""
        t = t[:_KT_TOI_DA]
        if not t.strip():
            return {"sql": False, "cot": []}
        khoa = set()
        try:
            from app import columns
            khoa |= set(columns.NHAN)
        except Exception:  # noqa: BLE001
            pass
        rows = (nguon or {}).get("rows") if isinstance(nguon, dict) else None
        for bang in rows if isinstance(rows, list) else []:
            for r in (bang if isinstance(bang, list) else [])[:MAX_DONG]:
                if isinstance(r, dict):
                    khoa |= {str(k) for k in r}
        khoa = sorted((k for k in khoa if k and len(k) <= 60 and _KT_TEN_RE.search(k)), key=len, reverse=True)
        cot: List[str] = []
        if khoa:
            mau = re.compile(r"(?<![A-Za-z0-9_])(%s)(?![A-Za-z0-9_])" % "|".join(re.escape(k) for k in khoa))
            for m in mau.finditer(t):
                if m.group(1) not in cot:
                    cot.append(m.group(1))
                if len(cot) >= 10:
                    break
        return {"sql": bool(_KT_SQL_RE.search(t)), "cot": cot}
    except Exception:  # noqa: BLE001 — tang log khong duoc lam hong duong chinh
        return {"sql": False, "cot": []}
