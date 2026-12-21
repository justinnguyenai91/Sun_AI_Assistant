"""B65-5 (tang 1) — lam sach yeu cau co cau truc ma LLM tra ve trong MOT luot bo chon.

LLM chi duoc HIEU cau (loai cau, chu the, cong cu, chi so / chieu dang noi toi, cum ky va nha may nguyen van).
Moi thu no tra ve deu la de nghi: ham nay giu lai phan kiem duoc tu cau nguoi dung + danh muc san co, con lai bo.

Luat (chu SP H39=c, H41=b, H44=b; CLAUDE.md quy tac 5 "so lieu luon tu du lieu"):
  - kind ngoai {data, about_result, gop_y, chat}, JSON hong, khong phai dict -> None: noi goi giu DUONG CU
    (khong doan mot kind thay LLM).
  - chu_the ngoai {san_xuat, he_thong, xa_giao, khong_ro} hoac sai kieu -> "khong_ro" (= hanh vi cu, khong ep
    huong nao).
  - cum_ky_nguyen_van / nha_may_nguyen_van phai la CHUOI CON cua cau (NFC, bo ky tu an, khong phan biet
    hoa/thuong; so ca ban co dau lan ban bo dau vi nguoi dung hay go khong dau con LLM tra co dau), dai >= 3 ky tu
    va dung tren ranh tu (dau / cuoi cum la Latin / so thi ky tu ke ben trong cau khong duoc la chu / so: "ang nay"
    trong "thang nay" khong tinh). Dau / cuoi la chu Han / Han Quoc thi khong xet ranh (tieng Han dinh tro tu,
    "지난달의"). Khong dat -> bo truong: LLM bia cum ky la nguon sai ky kho thay nhat. Chi mang theo nguyen van; doc ky la viec cua
    time_expressions / B65-8.
  - chi_so[] / chieu[]: moi phan tu phai la khoa metrics / dimensions cua ontology.yaml (doc qua domain_registry,
    khong danh sach cung o day). Ngoai ontology -> bo phan tu.
  - KHONG NHAN SO NAO TU LLM. Cu the:
      * args chi giu khoa duoc phep (_KHOA_ARGS); khoa khac (vd "gia_tri": 50153) bo het.
      * Ma line / model / equipment chi toan chu so (sau khi bo dau cach, dau cham, phay, gach) -> bo: do la
        mot con so LLM chen vao, khong phai ma.
      * top va phep_tinh.muc_tieu chi giu khi CHINH so do co trong cau nguoi dung ("top 5", "muc tieu 95%").
      * from / to tu LLM bo HAN: B65-8 la chu doc ky (tu cau), LLM chi mang cum_ky_nguyen_van.
      * factory chi giu khi cau neu dung nha may do (ten / ma, co / khong dau — thuc_the.nha_may_trong_cau) hoac
        trung nha may ngu canh (ctx factory_code); LLM tu dien nha may khac -> bo.
      * Truong chuoi khac (tool, chu_the...) la ten trong danh muc -> so le khong bao gio khop.
  - Kieu sai (list thay chuoi, None, bool, so) -> bo truong do, khong nem loi. Truong thua bo qua.

Ket qua (dict): kind, chu_the, args{}, va khi kiem duoc: tool, chi_so[], chieu[], cum_ky_nguyen_van,
nha_may_nguyen_van, phep_tinh{}, tham_chieu_cau_truoc. Truong bi bo thi VANG MAT (khong de None) de noi goi
chi can `"x" in kq`.

Chi dung stdlib + module san co. Ham thuan (doc ontology / tools.yaml qua bo nho dem cua module do).
"""
import bisect
import contextvars
import functools
import json
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, NamedTuple, Optional, Set, Tuple

from app.dw.mo_hinh_mien import ten_chuan
from app.planner import chi_so as _cs

logger = logging.getLogger(__name__)

KIND = ("data", "about_result", "gop_y", "chat")
# B65-5 L2a: cach_dung = hoi cach dung / thao tac ("huong dan tra hang") — khong phai cau du lieu
CHU_THE = ("san_xuat", "he_thong", "xa_giao", "cach_dung", "khong_ro")
_KHOA_ARGS = ("factory", "group_by", "line", "model", "equipment", "top", "detail", "chi_so", "list", "parent")
# Ma that (CAS01-110, STATOR, MD-2201...) ngan hon nhieu; dai hon la van ban rac
_MA_TOI_DA = 80
_CUM_TOI_DA = 200
# Cum 1 ky tu ("t") gan nhu cau nao cung chua -> khong chung minh duoc LLM doc tu cau. B65-5 L2a: 2 ky tu nhan
# ("T9", "Q4", "어제", ma "G5") — ranh tu van chan "th" trong "thang"
_CUM_TOI_THIEU = 2
# Chu Han / kana / Hangul: viet dinh tro tu, khong co ranh tu bang dau cach -> khong xet ranh o dau / cuoi do
_KHONG_CACH = re.compile("[ᄀ-ᇿ぀-ヿ㄰-㆏㐀-鿿가-힯]")
# Am tiet Hangul (eojeol tieng Han: goc + tro tu viet dinh)
_HANGUL = re.compile("[\uac00-\ud7a3]")
_TOP_TOI_DA = 100
# Ky tu an hay lot vao cau dan tu Excel / web / Zalo: bo han (ZWSP...) hoac doi thanh dau cach (NBSP...)
_AN_BO = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)
_AN_CACH = {ord(c): " " for c in "\u00a0\u202f\u2009\u2007\t\r\n"}
_KHOANG = re.compile(r"\s+")
# Ma toan so: chu so cung dau ngan cach / gach, khong co chu cai
_TOAN_SO = re.compile(r"^[\d\s.,\-_/+%]+$")
# Cum so trong cau: bat dau bang chu so, toi da 40 ky tu so / ngan cach (co tran -> khong ReDoS)
_CUM_SO = re.compile(r"\d[\d.,% ]{0,40}")
# B65-5 L2a: top / muc_tieu chi nhan so DUNG CANH tu khoa (tren cau da bo dau): "top 5", "상위 3", "muc tieu 95",
# "target: 90", hoac so dinh "%" ("95%") cho muc tieu. So o noi khac trong cau ("thang 5", "line 15") khong tinh.
_SO_TOP_RE = re.compile(r"(?<!\w)(?:top|bottom|상위|하위)\s{0,3}(\d[\d.,]{0,20})")
_SO_MUC_TIEU_RE = re.compile(
    r"(?<!\w)(?:muc\s+tieu|chi\s+tieu|ke\s+hoach|target|goal|kpi|목표)\s{0,3}(?:la|=|:|of|is)?\s{0,3}(\d[\d., ]{0,40})")
_SO_PHAN_TRAM_RE = re.compile(r"(\d[\d.,]{0,20})\s{0,2}%")


# ------------------------------------------------------------------ chuan hoa chuoi
def _chuan(s: str) -> str:
    """Dang so khop chuoi con. GS E131: chuan hoa chi o mo_hinh_mien
    (ten_chuan) — file nay khong tu chuan hoa nua."""
    return ten_chuan(s)


def _bo_dau(s: str) -> str:
    """Ban bo dau cua _chuan (d gach -> d), qua ten_chuan cua mo_hinh_mien (GS E131)."""
    return ten_chuan(s, strip_diacritics=True)


# Cum ngan hon nguong nay chi khop tren cau CON DAU: "ca" khong duoc khop "cả", "to" khong khop "tổ" (B65-5 tester).
# Cum dung 2 ky tu phai la nguyen mot tu ke ca chu Han / Nhat: "산량" khong duoc la manh giua "생산량".
_CUM_NGAN = 3
# Cau goc da chuan hoa nhung GIU chu hoa (dat o _kiem / kiem_khung): nguyen_van tra ve la DOAN THAT trong cau theo vi
# tri khop, khong phai chu cua LLM. Lech (cau khac / do dai khac) -> dung ban chuan (chu thuong).
_CAU_HOA: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("hieu_cau_cau_hoa", default=None)


class _Neo(NamedTuple):
    """BAI 40 SUA 3: nguyen_van NEO vao cau goc — doan that + MOI vi tri (dau, cuoi) cua no tren cau_chuan (cung toa do
    voi cau_bo_dau khi khop ban bo dau). Moi kiem ngu canh (nguong, cua_toi, ma toan so) doc CAU tai cac vi tri nay,
    khong xet nv tach roi cau, khong do lai nv khap cau."""
    nv: str
    vi_tri: Tuple[Tuple[int, int], ...]


def _neo(gia_tri: Any, cau_chuan: str, cau_bo_dau: str) -> Optional[_Neo]:
    """Gia tri LLM tra la chuoi con cua cau (tren ranh tu) -> _Neo; khong neo duoc -> None (truong bi bo, khong doan)."""
    if not isinstance(gia_tri, str):
        return None
    g = _chuan(gia_tri)
    if len(g) < _CUM_TOI_THIEU or len(g) > _CUM_TOI_DA:
        return None
    ms = _cac_khop_ranh_tu(g, cau_chuan)
    if not ms and len(g) >= _CUM_NGAN:
        ms = _cac_khop_ranh_tu(_bo_dau(g), cau_bo_dau)
    if not ms:
        return None
    nv = _doan_that(ms[0], cau_chuan, cau_bo_dau)
    return _Neo(nv, tuple((m.start(), m.end()) for m in ms)) if nv else None


def _la_chuoi_con(gia_tri: Any, cau_chuan: str, cau_bo_dau: str) -> Optional[str]:
    """Gia tri LLM tra la chuoi con cua cau -> doan that trong cau (theo vi tri khop); khong -> None."""
    neo = _neo(gia_tri, cau_chuan, cau_bo_dau)
    return neo.nv if neo else None


def _joined_phrase_span(gia_tri: Any, cau_chuan: str, cau_bo_dau: str) -> Optional[str]:
    """A period phrase the model joined from words of the question that another word separates (3.1, GS E195 DO).

    '오늘 오후 7시부터 지금까지' out of '오늘 TMS 오후 7시부터 지금까지 생산량': the phrase
    is not one substring, so the whole period was dropped although every word is
    the user's own. Each word must anchor on its own (word boundary, as _neo), in
    order; the tightest window over the question is returned, separating words
    included, so the kept phrase is still a real span of the question. A
    separating word carrying a digit refuses the window: it may belong to the
    period itself, and leaving it out of the phrase would change the period."""
    if not isinstance(gia_tri, str):
        return None
    g = _chuan(gia_tri)
    words = g.split()
    if len(words) < 2 or len(g) > _CUM_TOI_DA or any(len(w) < _CUM_TOI_THIEU for w in words):
        return None
    for cau, ws in ((cau_chuan, words), (cau_bo_dau, [_bo_dau(w) for w in words])):
        if cau is cau_bo_dau and len(cau_bo_dau) != len(cau_chuan):
            break  # positions on the accent-free copy do not map back to the question
        hits = [_cac_khop_ranh_tu(w, cau) for w in ws]
        if not all(hits):
            continue
        best = None
        for m0 in hits[0]:
            spans, pos = [(m0.start(), m0.end())], m0.end()
            for ms in hits[1:]:
                nxt = next((m for m in ms if m.start() >= pos), None)
                if nxt is None:
                    spans = None
                    break
                spans.append((nxt.start(), nxt.end()))
                pos = nxt.end()
            if spans is None:
                continue
            gaps = [cau[a[1]:b[0]] for a, b in zip(spans, spans[1:])]
            if any(ch.isdigit() for gap in gaps for ch in gap):
                continue
            if best is None or spans[-1][1] - spans[0][0] < best[1] - best[0]:
                best = (spans[0][0], spans[-1][1])
        if best is not None:
            hoa = _CAU_HOA.get()
            goc = hoa if isinstance(hoa, str) and len(hoa) == len(cau_chuan) and hoa.lower() == cau_chuan else cau_chuan
            return goc[best[0]:best[1]].strip() or None
    return None


def _gap_noi_khoang(gap: str, so_kia: List[str], don_vi: List[str], tu_noi: List[str]) -> Tuple[bool, bool, bool]:
    """(ok, has_connector, has_other_hour) for the text between two anchored
    words of an hour span (GS E447 L1): only a range connector, the other
    hour's digits/unit, a dash/tilde, or punctuation may sit there. A gap
    holding any other word or digit refuses the window, as
    _joined_phrase_span refuses a digit-carrying gap for other spans."""
    rest = gap
    co_noi = False
    co_so = False
    while True:
        rest = rest.lstrip(" \t")
        if not rest:
            return True, co_noi, co_so
        if rest[0] in "-\u2013\u2014~":
            co_noi = True
            rest = rest[1:]
            continue
        if rest[0] in ".,;:":
            rest = rest[1:]
            continue
        got = False
        for v in sorted(tu_noi, key=len, reverse=True):
            if v and rest.startswith(v):
                co_noi = True
                rest = rest[len(v):]
                got = True
                break
        if got:
            continue
        for d in sorted(so_kia, key=len, reverse=True):
            if d and rest.startswith(d) and (len(rest) == len(d) or not rest[len(d)].isdigit()):
                co_so = True
                rest = rest[len(d):]
                got = True
                break
        if got:
            continue
        for u in sorted(don_vi, key=len, reverse=True):
            if u and rest.startswith(u):
                rest = rest[len(u):]
                got = True
                break
        if got:
            continue
        return False, False, False


def _khop_tu_gio(w: str, cau: str) -> List["re.Match"]:
    """Occurrences of one word of an hour span in the question: a bare digit
    word matches a digit token, any other word anchors as _neo does."""
    if w.isdigit():
        return list(re.finditer(r"(?<!\d)" + re.escape(w) + r"(?!\d)", cau))
    return _cac_khop_ranh_tu(w, cau)


def _anchor_bare_hour(value: Any, q_norm: str, q_plain: str,
                      other_value: Any, phrase: Any) -> Optional[str]:
    """Anchor a bare single-digit hour (GS E628).

    A one-digit hour ("8") is too short for _neo, so it anchors only
    with range context and only when the frame's period phrase names
    no day-part: the digit must occur as a standalone token
    (word boundary as _neo does, so "8" in "18", "CA08" or "line8"
    never counts) and either sit inside the frame's own anchored
    period phrase or sit across a clean range gap from the other
    hour (only a range connector, dash/tilde, punctuation or an hour
    unit between them; any other word or digit refuses). A bare hour
    must not inherit a day-part from the phrase (ko_buoi forms A/B
    pin the ask-back: the ticket must carry the day-part on the span
    itself), so a phrase naming one refuses the anchor. A digit
    with no such context stays unanchored, so a fabricated hour or
    a line/machine code never becomes an hour. Returns the digit
    as typed, else None.
    """
    if not isinstance(value, str):
        return None
    digit = _chuan(value).strip()
    if len(digit) != 1 or not digit.isdigit():
        return None
    if not isinstance(phrase, str) or not phrase.strip():
        return None
    if _buoi_cua_cum(phrase) is not None:
        return None
    if isinstance(phrase, str) and phrase.strip():
        anchor = _neo(phrase, q_norm, q_plain)
        if anchor is not None:
            for m in _cac_khop_ranh_tu(digit, q_norm):
                if any(a <= m.start() and m.end() <= b for a, b in anchor.vi_tri):
                    return value.strip()
    if not isinstance(other_value, str):
        return None
    other_digits = re.findall(r"\d+", _chuan(other_value))
    if not other_digits:
        return None
    try:
        from . import kieu_thoi_gian as _kt
        cfg = _kt._cau_hinh_gio()
    except Exception:
        return None
    connectors = [str(x).strip().lower() for x in ((cfg.get("dau_khoang_gio") or []) + (cfg.get("dau_moc_keo_dai") or [])) if str(x).strip()]
    units = [str(x).strip().lower() for k in ("gio", "phut") for x in ((cfg.get("gio") or {}).get(k) or []) if str(x).strip()]
    if not connectors:
        return None
    for q in (q_norm, q_plain):
        for m in _cac_khop_ranh_tu(digit, q):
            for od in other_digits:
                for o in re.finditer(r"(?<!\d)" + re.escape(od) + r"(?!\d)", q):
                    lo, hi = (m.end(), o.start()) if m.end() <= o.start() else (o.end(), m.start())
                    if lo > hi:
                        continue
                    ok, has_connector, _has_digit = _gap_noi_khoang(q[lo:hi], other_digits, units, connectors)
                    if ok and has_connector:
                        return value.strip()
    return None


def _neo_gio_noi_khoang(gia_tri: Any, cau_chuan: str, cau_bo_dau: str, gia_kia: Any) -> Optional[str]:
    """Anchor an hour span through a range connector (GS E447 L1).

    The span's words must occur in the question in order; the text between
    two consecutive words may hold only a range connector (the single config
    source: thoi_gian_ghep.yaml dau_khoang_gio + dau_moc_keo_dai, read through
    the shared hour-config loader — no connector list is written here), the
    other hour's digits/unit, a dash/tilde, or punctuation; across all gaps
    at least one connector and the other hour's digits must occur. A gap
    holding any other word refuses the window. Returns the model's own span
    when it anchors this way, else None. The day-part is never copied from
    the other end here (E442): only the anchor is joined, each span still
    reads its own day-part word."""
    if not isinstance(gia_tri, str) or not isinstance(gia_kia, str):
        return None
    g = _chuan(gia_tri)
    words = g.split()
    if len(words) < 2 or len(g) > _CUM_TOI_DA:
        return None
    so_kia = re.findall(r"\d+", _chuan(gia_kia))
    if not so_kia:
        return None
    try:
        from . import kieu_thoi_gian as _kt
        cfg = _kt._cau_hinh_gio()
    except Exception:
        return None
    tu_noi = [str(x).strip().lower() for x in ((cfg.get("dau_khoang_gio") or []) + (cfg.get("dau_moc_keo_dai") or [])) if str(x).strip()]
    don_vi = [str(x).strip().lower() for k in ("gio", "phut") for x in ((cfg.get("gio") or {}).get(k) or []) if str(x).strip()]
    if not tu_noi:
        return None
    for cau, ws in ((cau_chuan, words), (cau_bo_dau, [_bo_dau(w) for w in words])):
        if cau is cau_bo_dau and len(cau_bo_dau) != len(cau_chuan):
            break
        hits = [_khop_tu_gio(w, cau) for w in ws]
        if not all(hits):
            continue
        for m0 in hits[0]:
            spans, pos = [(m0.start(), m0.end())], m0.end()
            co_noi = False
            co_so = False
            ok = True
            for ms in hits[1:]:
                nxt = next((m for m in ms if m.start() >= pos), None)
                if nxt is None:
                    ok = False
                    break
                gap_ok, gap_noi, gap_so = _gap_noi_khoang(cau[pos:nxt.start()], so_kia, don_vi, tu_noi)
                if not gap_ok:
                    ok = False
                    break
                co_noi = co_noi or gap_noi
                co_so = co_so or gap_so
                spans.append((nxt.start(), nxt.end()))
                pos = nxt.end()
            if ok and co_noi and co_so:
                return gia_tri.strip() or None
    return None


_RG_CUM_KHOANG_GIO = re.compile(
    r"(?:(sang|chieu|toi|dem)\s+)?(?<!\d)(\d{1,2})\s*(h|gio|am|pm|\uc2dc)?\s*[-\u2013\u2014~]\s*(\d{1,2})\s*(h|gio|am|pm|\uc2dc)?(?:\s*(sang|chieu|toi|dem|am|pm))?(?!\d)")
_BUOI_KHOANG = ("sang", "chieu", "toi", "dem")
# Accented day-part surface forms -> canonical accent-folded name (GS E996):
# a day-part is only read on the accented sentence (cau_chuan). The folded
# twin is a different word or an ambiguity: 'toi' (I / me) is the pronoun
# 't\u00f4i', and a bare unaccented 'toi' / 'sang' / 'chieu' / 'dem' typed
# without marks is ambiguous, so neither ever names a day-part here.
_BUOI_CO_DAU = {"s\u00e1ng": "sang", "chi\u1ec1u": "chieu",
                "t\u1ed1i": "toi", "\u0111\u00eam": "dem"}
_RG_CUM_KHOANG_GIO_DAU = re.compile(
    r"(?:(s\u00e1ng|chi\u1ec1u|t\u1ed1i|\u0111\u00eam)\s+)?(?<!\d)(\d{1,2})\s*(h|gi\u1edd|gio|am|pm|\uc2dc)?\s*[-\u2013\u2014~]\s*(\d{1,2})\s*(h|gi\u1edd|gio|am|pm|\uc2dc)?(?:\s*(s\u00e1ng|chi\u1ec1u|t\u1ed1i|\u0111\u00eam|am|pm))?(?!\d)")
# An hour unit is not accent-ambiguous: the accented hour word and its
# folded twin are the same unit, kept in the folded form E972 anchors with.
_DON_VI_CO_DAU = {"gi\u1edd": "gio"}


def _tokens_cua_gia_tri(v: Any) -> List[str]:
    """Accent-folded word tokens of an hour span value (digits removed)."""
    if not isinstance(v, str):
        return []
    g = _bo_dau(_chuan(v)).strip()
    return re.findall(r"[a-z]+|[\uac00-\ud7a3]+", re.sub(r"\d+", " ", g))


def _neo_khoang_gio(gia_tri: Any, cau_chuan: str, cau_bo_dau: str, gia_kia: Any = None) -> Optional[str]:
    """Anchor an hour start/end span against the ONE hour-range cluster of
    the question (KHOAN-E972, GS E973).

    The model copies a shared unit / day-part onto both ends of a compact
    range ('7h toi' out of '7-9h toi', 'toi 9h' out of 'toi 7h-9h', '7am'
    out of '7-9am'), so the value is not a substring and _neo drops it.
    It anchors only when the question holds exactly one range cluster
    (A-B or A~B with an hour unit h|gio|am|pm|si and a day-part word
    sang|chieu|toi|dem right before or after the cluster), the value's
    hour number equals A or B, and every remaining token of the value
    (unit, day-part) occurs in that cluster. The returned span is the
    canonical reading assembled from the cluster's own pieces
    ('<hour><unit> <day-part>'), which _parse_gio reads. Any other shape
    (hour not an end of the cluster, a token from outside the cluster,
    zero or several clusters) returns None, byte-identical to before.

    GS E996: the cluster is read on the accented sentence (cau_chuan), so
    only an accented day-part word names a day-part (the folded twin of
    the evening word is the pronoun, and an unaccented day-part word is
    ambiguous), and that day-part is kept only when this value or the
    other end of the same ticket (gia_kia) carries it; units anchor as
    before."""
    if not isinstance(gia_tri, str):
        return None
    g = _bo_dau(_chuan(gia_tri)).strip()
    if not g or ":" in g or "/" in g:
        return None
    so = re.findall(r"\d+", g)
    if len(so) != 1:
        return None
    gio = int(so[0])
    if gio > 24:
        return None
    tokens = _tokens_cua_gia_tri(gia_tri)
    clusters = []
    for m in _RG_CUM_KHOANG_GIO_DAU.finditer(cau_chuan or ""):
        dp1s, a, u1, b, u2, dp2s = m.groups()
        dp1 = _BUOI_CO_DAU.get(dp1s, dp1s) if dp1s else None
        dp2 = _BUOI_CO_DAU.get(dp2s, dp2s) if dp2s else None
        u1 = _DON_VI_CO_DAU.get(u1, u1) if u1 else None
        u2 = _DON_VI_CO_DAU.get(u2, u2) if u2 else None
        if not (u1 or u2 or dp2 in ("am", "pm")):
            continue
        if int(a) > 24 or int(b) > 24:
            continue
        clusters.append((dp1, int(a), u1, int(b), u2, dp2))
    if len(clusters) != 1:
        return None
    dp1, a, u1, b, u2, dp2 = clusters[0]
    if gio == a:
        own_u = u1
    elif gio == b:
        own_u = u2
    else:
        return None
    parts = {x for x in (u1, u2, dp1, dp2) if x}
    if any(t not in parts for t in tokens):
        return None
    unit = own_u or u1 or u2 or (dp2 if dp2 in ("am", "pm") else None)
    # GS E996 (1): the cluster's day-part is kept only when this span's own
    # value, or the other end of the same ticket, carries that day-part;
    # a day-part named elsewhere in the sentence is never copied onto a
    # span whose ticket carries none. Units still anchor as in E972.
    _buoi_cum = dp1 if dp1 in _BUOI_KHOANG else (dp2 if dp2 in _BUOI_KHOANG else None)
    buoi = _buoi_cum if (_buoi_cum is not None and (_buoi_cum in tokens or _buoi_cum in _tokens_cua_gia_tri(gia_kia))) else None
    if unit in ("am", "pm"):
        return "%d%s" % (gio, unit)
    out = "%d%s" % (gio, unit) if unit else str(gio)
    if buoi:
        out += " " + buoi
    return out


def _span_thieu_buoi_khac(doan: Any, cand: str) -> bool:
    """True when the cluster candidate carries a non-morning day-part the
    already-anchored span does not read: the span is unparseable ('toi 7h',
    the day-part before the hour) or bare, so the time engine would drop
    the shared day-part and ask back (the _gio_khung no-re-read rule).
    A span that already carries a day-part, or a candidate whose day-part
    is a morning one (a dropped morning word keeps the bare reading),
    stays byte-identical."""
    if _buoi_cua_cum(cand) != "khac":
        return False
    try:
        from . import kieu_thoi_gian as _kt
        gio = _kt._parse_gio(doan)
    except Exception:
        return False
    if gio is None:
        return True
    return _buoi_cua_cum(doan) is None


def _doan_that(m: "re.Match", cau_chuan: str, cau_bo_dau: str) -> Optional[str]:
    if m.string is cau_bo_dau and len(cau_bo_dau) != len(cau_chuan):
        return None  # vi tri tren ban bo dau khong ung ban goc -> khong cat duoc doan that, khong chac -> bo
    hoa = _CAU_HOA.get()
    goc = hoa if isinstance(hoa, str) and len(hoa) == len(cau_chuan) and hoa.lower() == cau_chuan else cau_chuan
    return goc[m.start():m.end()].strip() or None


def _cac_khop_ranh_tu(g: str, cau: str) -> List["re.Match"]:
    """Moi match cua g trong cau tren ranh tu. Mot regex (chuoi da escape + lookaround) -> tuyen tinh.
    Cum dung 2 ky tu luon can ranh tu hai dau, ke ca chu khong cach. BAI 40 SUA 4 bo sung: cum 2 ky tu ket thuc bang
    Hangul khop DAU mot eojeol va phan duoi eojeol la chuoi tro tu (ontology.khung.tro_tu_han) cung la ranh phai:
    "어제는", "오늘은", "어제부터는"; "생산량" (duoi "량" khong la tro tu) van khong cho "생산"."""
    hai = len(g) == 2
    trai = "" if _KHONG_CACH.match(g[0]) and not hai else r"(?<!\w)"
    phai = "" if _KHONG_CACH.match(g[-1]) and not hai else r"(?!\w)"
    if trai and _la_latin_so(g[0]):
        # Symmetric left script-change boundary (GS E433): a Latin/digit code
        # glued to a preceding Hangul character still starts there (the noun
        # in front of the code is a separate word). A preceding Latin/digit
        # or underscore character still rejects, as before.
        trai = r"(?:(?<=%s)|(?<!\w))" % _HANGUL_CLASS
    if hai and _HANGUL.match(g[-1]):
        tro = _tro_tu_han(tuple(_chuoi_list(_khung_ontology().get("tro_tu_han"))))
        phai = r"(?=%s(?!\w))" % tro if tro else phai
    elif phai and _la_latin_so(g[-1]):
        # Script-change boundary (replaces the E158-B102 particle branch for
        # Latin/digit-ending values): the value ends where the next character
        # is not a word character OR is Hangul — a Korean noun or particle
        # glued to the code ("CA01" + line noun) is a separate word, so the
        # code ends at the script change. A following Latin/digit character
        # still rejects, so fabricated or longer codes stay lost (E296).
        phai = r"(?:(?=%s)|(?!\w))" % _HANGUL_CLASS
    elif phai:
        # E158-B102: a token ending where a Korean particle attaches is the
        # same boundary shape as the 2-char Hangul case above: the particle
        # belongs to the eojeol, so (?!\w) alone rejects it although the
        # token ends there.
        tro = tro_tu_han_nhom()
        phai = r"(?=%s(?!\w))" % tro if tro else phai
    return list(re.finditer(trai + re.escape(g) + phai, cau))


# Hangul script ranges, shared definition with the M4 token splitter
# (DE-KO-TACH-TOKEN-LATIN-HAN): syllables, Jamo, compatibility Jamo,
# Jamo Ext-A and Jamo Ext-B. Decided by Unicode code range (stdlib only).
_HANGUL_RANGES = ((0xAC00, 0xD7A3), (0x1100, 0x11FF), (0x3130, 0x318F),
                  (0xA960, 0xA97F), (0xD7B0, 0xD7FF))
_HANGUL_CLASS = r"[\uac00-\ud7a3\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\ud7b0-\ud7ff]"


def _la_ky_tu_hangul(ch: str) -> bool:
    """True when the first character of ch lies in a Hangul Unicode range."""
    if not ch:
        return False
    o = ord(ch[0])
    return any(lo <= o <= hi for lo, hi in _HANGUL_RANGES)


def _la_latin_so(ch: str) -> bool:
    """True for an ASCII letter or digit (the code side of a script change)."""
    return bool(ch) and ch.isascii() and ch.isalnum()


def moc_thoi_gian_them() -> Tuple[str, ...]:
    """BAI59-dong: tu moc thoi gian tieng Han (nguyen token) tang thoi gian chua giai thanh khoang ngay,
    doc tu ontology.khung.moc_thoi_gian_them (nguon tu vung Han duy nhat duoc ratchet cho phep)."""
    return tuple(_chuoi_list(_khung_ontology().get("moc_thoi_gian_them")))


def tro_tu_han_nhom() -> str:
    """BAI 45: MOT nguon tro tu Han cho moi noi (ranh tu o day, dau_hieu_ca "1조는", time_expressions "라인은"):
    nhom regex chuoi tro tu doc tu ontology.khung.tro_tu_han (bo nho dem theo noi dung danh sach)."""
    return _tro_tu_han(tuple(_chuoi_list(_khung_ontology().get("tro_tu_han"))))


def _year_suffix_markers() -> Tuple[str, ...]:
    """Korean year-suffix surface forms (GS E893/E894, E869 pattern): read
    from ontology.khung.year_suffix_markers. Missing / broken -> (): no
    suffix split, the other branches stay unchanged."""
    return tuple(s for s in _chuoi_list(_khung_ontology().get("year_suffix_markers")) if s.strip())


@functools.lru_cache(maxsize=8)
def _tro_tu_han(tu: Tuple[str, ...]) -> str:
    """tro_tu_han -> MOT nhom regex "khong co / mot chuoi tro tu" (ghep duoc: "에서는", "까지도"); rong -> ""."""
    cac = sorted({_chuan(t) for t in tu if _chuan(t)}, key=len, reverse=True)
    return "(?:%s)*" % "|".join(re.escape(t) for t in cac) if cac else ""


def _dat_cau_hoa(cau: Any) -> None:
    # GS E131: khong tu chuan hoa Unicode o file nay. Cau vao dang tach dau
    # se lech do dai voi cau_chuan va _doan_that tu lui ve ban chuan.
    t = (cau if isinstance(cau, str) else "").translate(_AN_BO).translate(_AN_CACH)
    _CAU_HOA.set(_KHOANG.sub(" ", t).strip())


def _so_trong_cau(cau_chuan: str) -> Set[float]:
    """Moi con so nguoi dung go: tung manh va moi doan manh lien nhau ("50 153" -> 50, 153, 50153)."""
    out: Set[float] = set()
    for m in _CUM_SO.finditer(cau_chuan):
        manh = [x.strip(".,") for x in m.group(0).split(" ") if x.strip(".,%")]
        manh = manh[:8]
        for i in range(len(manh)):
            for j in range(i + 1, len(manh) + 1):
                v = _cs.so("".join(manh[i:j]))
                if v is not None:
                    out.add(v)
    return out


def _so_canh(cau_bo_dau: str, *mau: "re.Pattern") -> Set[float]:
    """So nguoi dung go DUNG CANH tu khoa (nhom 1 cua tung mau) — cung cach doc manh nhu _so_trong_cau."""
    out: Set[float] = set()
    for m_re in mau:
        for m in m_re.finditer(cau_bo_dau):
            out |= _so_trong_cau(m.group(1))
    return out


def _co_so(v: Any, so_cau: Set[float]) -> Optional[float]:
    if isinstance(v, bool):
        return None
    f = _cs.so(v)
    if f is None:
        return None
    return f if any(abs(f - x) < 1e-9 for x in so_cau) else None


# ------------------------------------------------------------------ danh muc san co
def _khoa_ontology(nhom: str) -> Set[str]:
    """Khoa metrics / dimensions cua ontology.yaml qua registry dang dung (mot nguon voi parse_metrics)."""
    try:
        from .domain_registry import get_registry

        doc = getattr(get_registry(), "_doc", None) or {}
        muc = doc.get(nhom) or {}
        return {str(k) for k in muc} if isinstance(muc, dict) else set()
    except Exception:
        logger.exception("[HieuCau] khong doc duoc ontology.%s", nhom)
        return set()


def _loc_danh_sach(v: Any, cho_phep: Set[str]) -> Optional[List[str]]:
    """List chuoi -> phan tu co trong danh muc (giu thu tu, bo trung). Khong phai list -> None (bo truong)."""
    if not isinstance(v, list):
        return None
    thap = {k.lower(): k for k in cho_phep}
    out: List[str] = []
    for x in v[:20]:
        if not isinstance(x, str):
            continue
        k = thap.get(x.strip().lower())
        if k and k not in out:
            out.append(k)
    return out


def _ma(v: Any) -> Optional[str]:
    if not isinstance(v, str):
        return None
    # Bo ky tu an TRUOC khi kiem: "5<ZWSP>0153" van la mot con so LLM chen, khong phai ma
    s = v.translate(_AN_BO).translate(_AN_CACH).strip()
    # Ma that luon co chu cai; khong co chu nao ("50153", "(12)", "#5") = so LLM chen
    if not s or len(s) > _MA_TOI_DA or _TOAN_SO.match(s) or not any(c.isalpha() for c in s):
        return None
    return s.upper()


def _nha_may_duoc_phep(cau: str) -> Set[str]:
    """Ma API nha may ma cau neu (ten / ma, co / khong dau). Loi doc -> tap rong.
    E138-R1 V3: chi ten trong cau; nha may ngu canh di vao ham quyet dinh
    chung (scope_filters.resolve_turn_factory) dang `known`."""
    out: Set[str] = set()
    try:
        from .thuc_the import nha_may_trong_cau

        out |= {str(x).upper() for x in (nha_may_trong_cau(cau).get("ma") or [])}
    except Exception:  # noqa: BLE001 — registry hong: khong co bang chung tu cau -> tap rong
        logger.exception("[HieuCau] khong doc duoc nha may trong cau")
    return out


def _args(v: Any, so_cau: Set[float], chieu_ok: Set[str], cau: str = "", ctx: Optional[dict] = None, span: Any = None) -> Dict[str, Any]:
    from .factory_registry import api_code
    from .scope_filters import is_factory_code, resolve_turn_factory
    from .tool_selector import HOI_SAU_CHI_SO

    out: Dict[str, Any] = {}
    if not isinstance(v, dict):
        return out
    fac = v.get("factory")
    if isinstance(fac, str) and is_factory_code(fac):
        f = fac.strip().upper()
        # E138-R1 V3: the ONE factory rule (scope_filters.resolve_turn_factory).
        # The ticket factory counts when its span is in the question, or the
        # factory is already known this turn (named in the question / session).
        _spans = span if isinstance(span, (list, tuple)) else [span]
        _cau_chuan = _chuan(cau)
        _cau_bo_dau = _bo_dau(_cau_chuan)
        _span_ok = any(isinstance(x, str) and x.strip() and _la_chuoi_con(x, _cau_chuan, _cau_bo_dau) is not None for x in _spans)
        _fc_ctx = ctx.get("factory_code") if isinstance(ctx, dict) else None
        _known = [api_code(_fc_ctx).upper()] if isinstance(_fc_ctx, str) and _fc_ctx.strip() else []
        # The shared rule returns the factory to use (candidate, or the first
        # known one); _args keeps the ticket factory only when the rule returns
        # the ticket factory itself — a known session factory must never make
        # an unrelated ticket factory count (old rule: candidate in mentions
        # or equal to the context factory).
        if resolve_turn_factory(api_code(f).upper(), _span_ok or api_code(f).upper() in _nha_may_duoc_phep(cau), _known) == api_code(f).upper():
            out["factory"] = f
        else:
            logger.info("[HieuCau] bo factory %s: cau / ngu canh khong neu", f)
    # from / to: khong doc (B65-8 doc ky tu cau); co trong v thi roi vao nhanh "bo khoa ngoai danh muc" duoi
    gb = v.get("group_by")
    gb = [gb] if isinstance(gb, str) else gb
    gb = _loc_danh_sach(gb, chieu_ok)
    if gb:
        out["group_by"] = gb[:2]   # template chi ho tro toi da 2 chieu (nhu tool_selector._validate)
    for k in ("line", "model", "equipment"):
        m = _ma(v.get(k))
        if m:
            out[k] = m
    top = _co_so(v.get("top"), so_cau)
    if top is not None and top == int(top) and 0 < top <= _TOP_TOI_DA:
        out["top"] = int(top)
    det = v.get("detail")
    if det is True or (isinstance(det, str) and det.strip().lower() in ("true", "1", "yes")):
        out["detail"] = True
    cs = v.get("chi_so")
    if isinstance(cs, str) and cs.strip().lower() in HOI_SAU_CHI_SO:
        out["chi_so"] = cs.strip().lower()
    # E138-R3: catalogue listing parameters (danh_muc contract). list is a
    # fixed level word; parent is the parent-node phrase the model copied
    # from the question, kept as written (the service resolves it).
    lv = v.get("list")
    if isinstance(lv, str) and lv.strip().lower() in ("line", "tram", "may"):
        out["list"] = lv.strip().lower()
    cha = v.get("parent")
    if isinstance(cha, str):
        cha = cha.translate(_AN_BO).translate(_AN_CACH).strip()
        if cha and len(cha) <= 120:
            # Law 5 (E138-R3): values in the ticket must come from the data /
            # the user's own words, never from the model alone. Keep parent
            # only when it anchors in the question via the existing substring
            # helper (same rule as the factory span, E138-R1 V3), and keep the
            # span as it appears in the question, not the model's string.
            _q = cau if isinstance(cau, str) else ""
            _q_chuan = _chuan(_q)
            kept = _la_chuoi_con(cha, _q_chuan, _bo_dau(_q_chuan))
            if kept is not None:
                out["parent"] = kept
    bo = [k for k in v if k not in _KHOA_ARGS]
    if bo:
        logger.info("[HieuCau] bo khoa args ngoai danh muc: %s", ", ".join(str(k)[:40] for k in bo[:10]))
    return out


def _phep_tinh(v: Any, so_cau: Set[float]) -> Optional[dict]:
    from .tool_selector import _spec_phep_tinh

    if not isinstance(v, dict):
        return None
    spec = _spec_phep_tinh(v)
    if spec and "muc_tieu" in spec and _co_so(spec["muc_tieu"], so_cau) is None:
        # muc tieu LLM tu dat (khong co trong cau) la so bia -> bo ca spec nhu kiem_spec bo khi sai mot truong
        logger.info("[HieuCau] bo phep tinh: muc_tieu khong co trong cau")
        return None
    return spec


# ------------------------------------------------------------------ cua vao
def kiem_yeu_cau(obj: Any, cau: Any, ctx: Optional[dict] = None) -> Optional[Dict[str, Any]]:
    """JSON LLM (dict hoac chuoi JSON) + cau nguoi dung -> yeu cau da lam sach, hoac None (giu duong cu).

    ctx: ngu canh phien; chi doc factory_code (nha may ngu canh duoc phep giu trong args.factory). Bu nha may /
    ky ngu canh van la viec cua tool_selector._validate. Khong bao gio nem loi voi dau vao rac.
    """
    try:
        return _kiem(obj, cau, ctx if isinstance(ctx, dict) else {})
    except Exception:
        logger.exception("[HieuCau] loi khi lam sach -> giu duong cu")
        return None


def _kiem(obj: Any, cau: Any, ctx: dict) -> Optional[Dict[str, Any]]:
    if not isinstance(ctx, dict):
        ctx = {}
    if isinstance(obj, (str, bytes)):
        try:
            obj = json.loads(obj)
        except (ValueError, TypeError):
            return None
    if not isinstance(obj, dict):
        return None
    kind = obj.get("kind")
    if not isinstance(kind, str) or kind.strip().lower() not in KIND:
        return None
    kind = kind.strip().lower()
    ct = obj.get("chu_the")
    ct = ct.strip().lower() if isinstance(ct, str) else ""
    out: Dict[str, Any] = {"kind": kind, "chu_the": ct if ct in CHU_THE else "khong_ro"}

    cau_s = cau if isinstance(cau, str) else ""
    _dat_cau_hoa(cau_s)
    cau_chuan = _chuan(cau_s)
    cau_bo_dau = _bo_dau(cau_chuan)
    # B65-5 L2a: top / muc_tieu chi tu so dung canh tu khoa (khong phai moi so trong cau)
    so_top = _so_canh(cau_bo_dau, _SO_TOP_RE)
    so_muc_tieu = _so_canh(cau_bo_dau, _SO_MUC_TIEU_RE, _SO_PHAN_TRAM_RE)
    metric_ok, chieu_ok = _khoa_ontology("metrics"), _khoa_ontology("dimensions")

    tool = obj.get("tool")
    if isinstance(tool, str) and tool.strip():
        from .tool_selector import tool_by_name

        t = tool_by_name(tool)
        if t:
            out["tool"] = t["name"]
    out["args"] = _args(obj.get("args"), so_top, chieu_ok, cau_s, ctx, obj.get("nha_may_nguyen_van"))
    for k, ok in (("chi_so", metric_ok), ("chieu", chieu_ok)):
        ds = _loc_danh_sach(obj.get(k), ok)
        if ds is not None:
            out[k] = ds
    for k in ("cum_ky_nguyen_van", "nha_may_nguyen_van"):
        g = _la_chuoi_con(obj.get(k), cau_chuan, cau_bo_dau)
        if g:
            out[k] = g
        elif obj.get(k) not in (None, ""):
            logger.info("[HieuCau] bo %s: khong phai chuoi con cua cau", k)
    if kind != "chat":
        spec = _phep_tinh(obj.get("phep_tinh"), so_muc_tieu)
        if spec:
            out["phep_tinh"] = spec
    tc = obj.get("tham_chieu_cau_truoc")
    if isinstance(tc, bool):
        out["tham_chieu_cau_truoc"] = tc
    return out


# ------------------------------------------------------------------ B65-5 L2a: khung hieu cau
# LLM tra them object con "khung" trong CUNG luot tool_select (truong cu kind/tool/args/missing/phep_tinh giu nguyen
# cho _validate). kiem_khung gop tool/args cu voi khung roi goi hop dong cu (_kiem), sau do kiem cac truong moi theo
# khoi `khung:` cua ontology.yaml. Truong sai -> bo DUNG truong do (khong bo ca khung), tru loai_cau sai -> None.
_DOI_TUONG_TOI_DA = 5
# chua_hieu kinds come from ontology.khung.chua_hieu_loai (see _chua_hieu). 
# B65-5 schema: loai cau chi khung co -> kind dua vao hop dong cu (_kiem) de kiem tool / args / phep_tinh, roi tra
# lai loai_cau that. Ten phai co ca o day (cach kiem) LAN trong ontology.khung.loai_cau_them (danh muc).
_KIND_THAY = {"khai_bao": "chat", "lenh_nguong": "data"}
# So ca dung tron trong khoa danh muc ("ca_2", "ca_2_12h" -> 2; "12h" khong tinh) va trong nguyen_van ("ca 2", "2조";
# "12h" / "8 tiếng" khong tinh)
_SO_KHOA = re.compile(r"(?<![a-z0-9])([1-9])(?![0-9h])")
_SO_LE = re.compile(r"(?<![\d.,])([1-9])(?![\d.,]?\d|\s*(?:h|gio|giờ|tieng|tiếng|시간)(?!\w))")
# Ma nhan / lo / serial toan so: chu so, co the noi bang gach ("2410-0001"); khong dau cham / phay (do la so luong)
_MA_SO = re.compile(r"\d+(?:-\d+)*")
# Nguong "1.500" / "1,500": mot dau cham / phay + dung 3 chu so — nghin VN hay thap phan EN, khong chac (BAI 40 SUA:
# chi o lenh_nguong, khong doi chi_so.so)
_SO_MO_HO = re.compile(r"\d{1,3}[.,]\d{3}")
# Mot cum so cua nguong: "80", "95,5", "1.234.567", "1 500" (nhom nghin bang khoang trang: dung 3 chu so), kem "%"
_CUM_NGUONG = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)*(?: \d{3}(?![\d.,]))*)(?![\w.,]*\d)(?:\s?%)?")
# BAI 40 SUA 2: cung cum do nhung KHONG ghep nhom nghin bang khoang trang ("line 3 100%" la "3" va "100%", khong 3100)
_CUM_DON = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)*)(?![\w.,]*\d)(?:\s?%)?")
# BAI 40 SUA 4: MOT dinh nghia dau ngan cach ma / so, moi kiem doc tu day (khong viet cung "-" o noi dung).
# _GACH: gach noi / dau tru / gach dai. Ranh ma toan so = _GACH + "/" + ":" ("12345-6", "12345–6", "12345/6" ->
# "12345" la manh). Truoc mot nguong, _GACH sat so hoac tach bang khoang trang ("-5", "dưới – 5") -> am hay khoang?
# -> bo; "/" / ":" truoc nguong khong tinh ("OEE: 80%").
_GACH = "-−–—"
_DAU_RANH_MA = _GACH + "/:"
_RANH_MA = frozenset(_DAU_RANH_MA)
_LOP_RANH_MA = "[" + re.escape(_DAU_RANH_MA) + "]"
# Ranh co khoang trang noi sang cum so khac ("24100 - 00012"): sau cum (match tai m.end()) / truoc cum (search toi m.start())
_RANH_MA_CACH_SAU = re.compile(r"(?:\s+%s\s*|%s\s+)\d" % (_LOP_RANH_MA, _LOP_RANH_MA))
_RANH_MA_CACH_TRUOC = re.compile(r"\d(?:\s+%s\s*|%s\s+)$" % (_LOP_RANH_MA, _LOP_RANH_MA))
_GACH_TRUOC = re.compile("[" + re.escape(_GACH) + r"]\s*$")
# BAI 40 SUA 4: xet lan can mot vi tri chi trong cua so ngan (tu so sanh + tu dem, dau ngan cach, don vi), khong quet
# ca tien to / hau to cua cau -> moi kiem O(1) theo do dai cau, ca bai tuyen tinh. Cau da chuan hoa (_chuan gop khoang).
_CUA_SO = 64


def _khung_ontology() -> dict:
    """Khoi `khung:` cua ontology.yaml qua registry dang dung. Thieu / hong -> {} (moi truong moi bi bo, an toan)."""
    try:
        from .domain_registry import get_registry

        k = (getattr(get_registry(), "_doc", None) or {}).get("khung")
        return k if isinstance(k, dict) else {}
    except Exception:
        logger.exception("[HieuCau] khong doc duoc ontology.khung")
        return {}


def _chuoi_list(v: Any) -> List[str]:
    return [str(x) for x in v] if isinstance(v, list) else []


def _ma_toan_so(neo: _Neo, loai: str, cfg: Any, cau_chuan: str) -> bool:
    """Ma nhan / lo / serial toan so: chi khi loai nam trong cfg.loai, >= cfg.so_toi_thieu chu so va TAI MOI vi tri neo
    nv la TRON mot cum so trong cau (khong la manh cua "1.234.567" / "50153" / "24100 - 00012"). Thieu cfg -> False
    (luat cu: bo moi ma toan so)."""
    nv = neo.nv
    if not isinstance(cfg, dict) or loai not in _chuoi_list(cfg.get("loai")):
        return False
    toi_thieu = cfg.get("so_toi_thieu")
    if isinstance(toi_thieu, bool) or not isinstance(toi_thieu, int) or toi_thieu < 1:
        return False
    if not _MA_SO.fullmatch(nv) or sum(c.isdigit() for c in nv) < toi_thieu:
        return False
    tron = {m.span(): m for m in re.finditer(r"(?<![\w.,])" + re.escape(nv) + r"(?!\w|[.,]\d)", cau_chuan)}
    # moi vi tri neo deu phai la tron mot cum (vi tri nao khong qua regex tron -> manh)
    if not neo.vi_tri or any(vt not in tron for vt in neo.vi_tri):
        return False
    for m in (tron[vt] for vt in neo.vi_tri):
        # Ranh ma sat cum ("24100-00012", "12345-A", "12345–6", "12345/6") hoac cach khoang toi cum so khac
        # ("24100 - 00012") -> manh. BAI 40 SUA 4: mot tap _RANH_MA; truoc cum chi xet cua so _CUA_SO (khong cat tien to)
        if cau_chuan[m.start() - 1:m.start()] not in _RANH_MA and cau_chuan[m.end():m.end() + 1] not in _RANH_MA:
            if not _RANH_MA_CACH_SAU.match(cau_chuan, m.end()) and not _RANH_MA_CACH_TRUOC.search(
                    cau_chuan, max(0, m.start() - _CUA_SO), m.start()):
                continue
        return False
    return not _la_ngay(nv)


def _la_ngay(nv: str) -> bool:
    """nv tron la mot moc ngay ("2024-10-21") -> khong phai ma lo. Dung bo doc thoi gian chung, khong regex rieng."""
    try:
        from app.dw.gio_vn import hom_nay
        from app.planner.time_expressions import hieu_thoi_gian
        if any(x.get("loai") == "moc" and tuple((x.get("span") or (0, 0))[:2]) == (0, len(nv))
               for x in hieu_thoi_gian(nv, hom_nay())):
            return True
    except Exception:  # noqa: BLE001 — khong doc duoc thi khong chan
        pass
    # BAI 40 SUA 2: bo doc thoi gian chung chua doc "21-10-2024" (dd-mm-yyyy) — ngay that (thang <= 12) thi khong la lo
    try:
        datetime.strptime(nv, "%d-%m-%Y")
        return True
    except ValueError:
        return False


def _co_tu_toi(nv: str, toi: List[str], cau_co_dau: bool = False) -> bool:
    """nguyen_van "cua toi" chua mot tu xung ho ngoi thu nhat (ontology.khung.tham_chieu_toi), nguyen tu.
    BAI 40 SUA: cau CO dau thi so CO dau ("của anh Minh" khong la "mình", "line to nhất" khong la "tớ"). Cau khong dau
    ("line cua toi") moi so ban bo dau cua tu xung ho, va bo qua ban bo dau chi 2 ky tu ("tớ" -> "to" la tieng Anh)."""
    c = _chuan(nv)
    for t in toi:
        t = _chuan(t)
        if not t:
            continue
        if _khop_ranh_tu2(t, c):
            return True
        b = _bo_dau(t)
        if not cau_co_dau and b != t and len(b) > 2 and _khop_ranh_tu2(b, c):
            return True
    return False


def _ten_hay_moc(neo: _Neo, toi: List[str], cau_bo_dau: str) -> bool:
    """BAI 40 SUA 2: cau khong dau, tu xung ho chi khop ban bo dau ma TRONG CAU dung sau danh xung / tu moc
    (ontology.khung.tham_chieu_toi_khong_truoc): "anh minh" la ten, "ca toi" la "ca tới" -> khong la "cua toi".
    BAI 40 SUA 3: xet tu dung truoc TAI vi tri cua tu xung ho trong doan neo (khong do khap cau: "line cua toi tuan toi"
    van la "cua toi"). True khi co vi tri neo ma MOI tu xung ho trong doan deu la ten / moc."""
    truoc = {_chuan(str(w)) for w in _chuoi_list(_khung_ontology().get("tham_chieu_toi_khong_truoc")) if str(w).strip()}
    if not truoc:
        return False
    bs = [b for b in (_bo_dau(_chuan(t)) for t in toi) if len(b) > 2]
    for dau, cuoi in neo.vi_tri:
        cac = [dau + m.start() for b in bs
               for m in re.finditer(r"(?<!\w)" + re.escape(b) + r"(?!\w)", cau_bo_dau[dau:cuoi])]
        if cac and all(_tu_truoc(cau_bo_dau, i) in truoc for i in cac):
            return True
    return False


def _tu_truoc(cau: str, i: int) -> str:
    """Tu dung ngay truoc vi tri i trong cau, cach i it nhat mot khoang trang ("" neu khong co). BAI 40 SUA 4: lui tu i
    qua khoang trang roi qua chu cua tu — chi doc dung tu do, khong quet ca tien to cau[:i]."""
    j = i
    while j > 0 and cau[j - 1].isspace():
        j -= 1
    k = j
    while k > 0 and (cau[k - 1].isalnum() or cau[k - 1] == "_"):
        k -= 1
    return cau[k:j] if j < i else ""


def _khop_ranh_tu2(t: str, c: str) -> bool:
    # Ranh tu ca hai dau KE CA chu Han: "제" khong duoc khop trong "제품"
    return re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", c) is not None


def _doi_tuong(v: Any, loai_ok: Set[str], cau_chuan: str, cau_bo_dau: str, toan_so: Any = None,
               toi: Optional[List[str]] = None) -> List[dict]:
    out: List[dict] = []
    for x in v[:20] if isinstance(v, list) else []:
        if not isinstance(x, dict):
            continue
        loai = x.get("loai")
        loai = loai.strip().lower() if isinstance(loai, str) else ""
        neo = _neo(x.get("nguyen_van"), cau_chuan, cau_bo_dau)
        nv = neo.nv if neo else None
        # Toan so ("50153") = con so LLM chen, khong phai ten / ma doi tuong (luat "khong nhan so nao tu LLM").
        # B65-5 schema: tru ma nhan / lo / serial toan so la tron mot cum so nguoi dung go (_ma_toan_so)
        if neo and loai in loai_ok and _ma_toan_so(neo, loai, toan_so, cau_chuan):
            pass
        elif not nv or loai not in loai_ok or _TOAN_SO.match(nv) or not any(c.isalpha() for c in nv):
            continue
        if loai == "cua_toi" and not _co_tu_toi(nv, toi or [], cau_chuan != cau_bo_dau):
            continue
        if loai == "cua_toi" and cau_chuan == cau_bo_dau and _ten_hay_moc(neo, toi or [], cau_bo_dau):
            continue
        if all(d["nguyen_van"].lower() != nv.lower() for d in out):
            out.append({"nguyen_van": nv, "loai": loai})
        if len(out) >= _DOI_TUONG_TOI_DA:
            break
    return out


def _phrase_scope_value(gia_tri: str, phrases: Any, allowed: Any) -> Optional[str]:
    """A scope value the LLM wrote as a phrase instead of a catalogue code: it resolves to the code of the
    ONE phrase it equals (after _chuan / _bo_dau normalisation, the same accent handling _la_chuoi_con uses),
    looking only at the phrases of this key. A phrase of another key, or a phrase shared by two codes of this
    key, resolves to nothing — the caller drops the value instead of guessing."""
    if not isinstance(gia_tri, str) or not isinstance(phrases, dict):
        return None
    g_chuan = _chuan(gia_tri)
    if not g_chuan:
        return None
    g_bo_dau = _bo_dau(gia_tri)
    found = {}
    for ma, cums in phrases.items():
        if str(ma) not in {str(x) for x in (allowed or {})}:
            continue
        for cum in _chuoi_list(cums):
            if _chuan(cum) == g_chuan or _bo_dau(cum) == g_bo_dau:
                found.setdefault(str(ma), cum)
                break
    if len(found) == 1:
        return next(iter(found))
    return None


def _warn_scope_value_dropped(khoa: str) -> None:
    """(B): a scope value that is neither a catalogue code nor a phrase of its own key is dropped. Record it on
    the planner warning channel the answer already renders (data_notes, as planner.py / scope_filters.py do;
    app.py renders those notes and puts only truncated pages in the data_warnings field), and log the key only —
    never the question or the value. No request state makes mark_note a no-op; a failure here never breaks the
    validation."""
    logger.info("[HieuCau] scope %s dropped: value is not a catalogue code nor a phrase of the key", khoa)
    try:
        from app.adapters import data_notes
        data_notes.ghi_cau("scope_value_dropped")
    except Exception:
        logger.exception("[HieuCau] could not record the dropped-scope note for %s", khoa)


def _is_multi_value(muc: Any) -> bool:
    """A scope key declared multi-value in ontology (multi_value: true) may hold a set of values."""
    return isinstance(muc, dict) and bool(muc.get("multi_value"))


def _match_phrase_values(muc: Any, cau_chuan: str, cau_bo_dau: str) -> Dict[str, str]:
    """Phrase matches of one scope key on the question: {value: span}, ontology order."""
    found: Dict[str, str] = {}
    if not isinstance(muc, dict) or not isinstance(muc.get("phrases"), dict):
        return found
    allowed = {str(x) for x in (muc.get("gia_tri") or {})}
    for g, cums in muc["phrases"].items():
        if str(g) not in allowed:
            continue
        for cum in _chuoi_list(cums):
            nv = _la_chuoi_con(cum, cau_chuan, cau_bo_dau)
            if nv:
                found.setdefault(str(g), nv)
                break
    return found


def _normalize_value_set(gia_tri: Any, muc: Any) -> Optional[Any]:
    """A multi-value entry as one value or a set: a single valid value stays a string."""
    if not isinstance(muc, dict):
        return None
    allowed = [str(x) for x in (muc.get("gia_tri") or {})]
    vals = []
    for x in (gia_tri if isinstance(gia_tri, (list, tuple)) else [gia_tri]):
        if isinstance(x, str) and x.strip().lower() in set(allowed):
            vals.append(x.strip().lower())
    ordered = [x for x in allowed if x in set(vals)]
    if not ordered:
        return None
    return ordered[0] if len(ordered) == 1 else ordered


def _pham_vi(v: Any, danh_muc: dict, tool: Optional[str], khung_truoc: Any, cau_chuan: str,
             cau_bo_dau: str, ca_cfg: Any = None, follow_up: bool = False) -> Dict[str, dict]:
    """Moi khoa: co trong ontology, cong cu dang chon nam trong cong_cu cua khoa, gia_tri co trong danh muc, va
    nguyen_van la chuoi con cua cau. Khong co nguyen_van -> chi giu khi khung_truoc co DUNG khoa + gia tri do."""
    out: Dict[str, dict] = {}
    if not isinstance(danh_muc, dict):
        return out
    truoc = khung_truoc.get("pham_vi") if isinstance(khung_truoc, dict) else None
    truoc = truoc if isinstance(truoc, dict) else {}
    # 1B-G6b: a missing pham_vi is an empty one, so the follow-up block
    # below still runs (the old early return skipped inheritance entirely).
    for khoa, gt in list(v.items())[:10] if isinstance(v, dict) else []:
        muc = danh_muc.get(khoa) if isinstance(khoa, str) else None
        if not isinstance(muc, dict) or not isinstance(gt, dict):
            continue
        if tool not in _chuoi_list(muc.get("cong_cu")):
            continue
        g = gt.get("gia_tri")
        if isinstance(g, list) and _is_multi_value(muc):
            # Multi-value key, the model stated a set: keep every catalogue value it names.
            vals = []
            for item in g:
                if isinstance(item, str) and item.strip().lower() in {str(x) for x in (muc.get("gia_tri") or {})}:
                    vals.append(item.strip().lower())
                elif isinstance(item, str):
                    resolved = _phrase_scope_value(item, muc.get("phrases"), {str(x) for x in (muc.get("gia_tri") or {})})
                    if resolved is not None:
                        vals.append(resolved)
            g = _normalize_value_set(vals, muc)
            if g is None:
                _warn_scope_value_dropped(khoa)
                continue
            nv_raw = gt.get("nguyen_van")
            nvs = [_la_chuoi_con(x, cau_chuan, cau_bo_dau) for x in _chuoi_list(nv_raw)] if isinstance(nv_raw, list) else ([_la_chuoi_con(nv_raw, cau_chuan, cau_bo_dau)] if nv_raw is not None else [])
            nvs = [x for x in nvs if x]
            if nvs:
                out[khoa] = {"gia_tri": g, "nguyen_van": nvs[0] if isinstance(g, str) else nvs}
            elif isinstance(truoc.get(khoa), dict) and truoc[khoa].get("gia_tri") == g:
                out[khoa] = {"gia_tri": g}
            continue
        if khoa == "ca":
            # PR-S2 (E39): the shift key is derived from the verbatim phrase by code (ontology ca_dau_hieu),
            # not taken from the model ("ca 2" -> ca_2, "ca đêm" -> ca_dem). No derivable key -> no shift.
            nv_ca = _la_chuoi_con(gt.get("nguyen_van"), cau_chuan, cau_bo_dau)
            g = _ca_from_phrase(nv_ca, cau_chuan, ca_cfg, muc.get("gia_tri")) if nv_ca else None
        if not isinstance(g, str) or g.strip().lower() not in {str(x) for x in (muc.get("gia_tri") or {})}:
            # KHOAN-PHAMVI-PHRASE-V1 (A): the value is a phrase, not a code ("mua hàng" for mua). Resolve it
            # against this key's own phrases only; anything else is dropped with a warning (B), never guessed.
            # The shift key keeps its own branch (C) and is never resolved or warned here.
            if khoa == "ca" or not isinstance(g, str):
                continue
            g = _phrase_scope_value(g, muc.get("phrases"), {str(x) for x in (muc.get("gia_tri") or {})})
            if g is None:
                _warn_scope_value_dropped(khoa)
                continue
        g = g.strip().lower()
        nv = _la_chuoi_con(gt.get("nguyen_van"), cau_chuan, cau_bo_dau)
        if nv and not _so_khop(g, nv, muc.get("gia_tri")):
            continue
        if nv and khoa == "ca" and not _ca_khop(g, nv, ca_cfg):
            continue
        # BAI 40 SUA 2 (chuyen vao _ca_from_phrase, PR-S2 E39): kiem tren CA CAU —
        # "ca 2 12h hôm qua" + nv "ca 2" khong duoc thanh ca_2 (8h): khoa ca o day da do
        # _ca_from_phrase suy ra (ca_2_12h khi cau noi 12h), nen khong con nhanh kiem rieng.
        if nv:
            out[khoa] = {"gia_tri": g, "nguyen_van": nv}
        elif isinstance(truoc.get(khoa), dict) and truoc[khoa].get("gia_tri") == g:
            out[khoa] = {"gia_tri": g}
    # 1B-G6b (S2): the LLM sometimes drops a scope key the question states (optional field). For a key of this
    # tool that the frame does not state at all, ontology pham_vi.<key>.phrases {value: [phrases]} is matched on
    # word boundaries; exactly one matching value is taken, more than one (or none) leaves the key unset.
    hien_llm = v if isinstance(v, dict) else {}
    for khoa, muc in danh_muc.items():
        if not isinstance(khoa, str) or khoa in out or khoa in hien_llm or not isinstance(muc, dict):
            continue
        if tool not in _chuoi_list(muc.get("cong_cu")) or not isinstance(muc.get("phrases"), dict):
            continue
        found = _match_phrase_values(muc, cau_chuan, cau_bo_dau)
        if len(found) == 1:
            g, nv = next(iter(found.items()))
            out[khoa] = {"gia_tri": g, "nguyen_van": nv}
    # V3 (GS E286): no second brain. A multi-value key the model did not state
    # is left unset when the question matches more than one value, exactly like
    # a single-value key; a single model value is never expanded from the
    # question. Only a set the model itself stated (handled above) may hold
    # more than one value.
    # 1B-G6b follow-up inheritance: when the current frame has no such key at
    # all, take the previous frame's key/value if this tool is in its cong_cu.
    # A key the current frame states (even with a different value) always wins.
    if follow_up:
        hien = v if isinstance(v, dict) else {}
        for khoa, muc_truoc in truoc.items():
            if not isinstance(khoa, str) or khoa in out or khoa in hien:
                continue
            muc = danh_muc.get(khoa)
            if not isinstance(muc, dict) or not isinstance(muc_truoc, dict):
                continue
            if tool not in _chuoi_list(muc.get("cong_cu")):
                continue
            g_truoc = muc_truoc.get("gia_tri")
            if isinstance(g_truoc, list) and _is_multi_value(muc):
                g_tap = _normalize_value_set(g_truoc, muc)
                if g_tap is not None:
                    out[khoa] = {"gia_tri": g_tap}
                continue
            if not isinstance(g_truoc, str):
                continue
            g_truoc = g_truoc.strip().lower()
            if g_truoc not in {str(x) for x in (muc.get("gia_tri") or {})}:
                continue
            out[khoa] = {"gia_tri": g_truoc}
    return out


def _so_khop(g: str, nv: str, gia_tri: Any) -> bool:
    """Danh muc danh so (pham_vi.ca: ca_1, ca_2_12h...): so trong khoa phai DUNG la so le trong nguyen_van — LLM khong
    duoc doi "ca 2" thanh ca_3, khong duoc gan "ca đêm" (khong so) cho ca_2. Danh muc khong khoa nao co so -> khong xet."""
    if not any(_SO_KHOA.search(str(x)) for x in (gia_tri or {})):
        return True
    return set(_SO_KHOA.findall(g)) == set(_SO_LE.findall(_chuan(nv)))


def _co_cum(p: Any, c: str) -> bool:
    """Cum p (ontology) co trong c (_chuan): Latin so nguyen tu; co chu Han / Hangul / ky hieu thi so chuoi con
    ("2조", "가장 높은 3개", "<80")."""
    p = _chuan(str(p)) if p is not None else ""
    if not p:
        return False
    if all(ch.isascii() for ch in p) and any(ch.isalnum() for ch in p):
        return _khop_ranh_tu2(p, c)
    return p in c


def _ca_khop(g: str, nv: str, cfg: Any) -> bool:
    """BAI 40 SUA: khoa ca dung voi cach noi trong nguyen_van (ontology.khung.ca_dau_hieu). Khoa "rieng" (tang_ca /
    ca_ngay / ca_dem) can cum cua chinh no; khoa danh so can chu ca, khong co cum rieng nao, va *_12h <=> noi 12 gio.
    Thieu cfg -> bo (khong chung minh duoc)."""
    if not isinstance(cfg, dict):
        return False
    c = _chuan(nv)
    rieng = cfg.get("rieng") if isinstance(cfg.get("rieng"), dict) else {}
    if g in rieng:
        return any(_co_cum(p, c) for p in _chuoi_list(rieng.get(g)))
    if not any(_co_cum(p, c) for p in _chuoi_list(cfg.get("tu_ca"))):
        return False
    if any(_co_cum(p, c) for k in rieng for p in _chuoi_list(rieng.get(k))):
        return False
    noi_12h = any(_co_cum(p, c) for p in _chuoi_list(cfg.get("tu_12h")))
    return g.endswith("_12h") == noi_12h


_SHIFT_NUMBER = re.compile(r"(?<!\d)(\d{1,2})(?!\d)")


def _ca_from_phrase(nv: Any, cau: str, cfg: Any, values: Any) -> Optional[str]:
    """PR-S2 (E39): shift key from the verbatim phrase, the code side of the old prompt line
    "'ca 2' -> ca_2; 'ca đêm' -> ca_dem". A named-shift phrase (ca_dau_hieu.rieng) gives its own key;
    otherwise a shift word plus exactly one number N gives ca_N, or ca_N_12h when the phrase or the
    question says 12 hours (not as a clock time, see _cau_noi_12h). The key must exist in the ontology
    value list. Two named shifts, no shift word, no number or several numbers -> None (no guess)."""
    if not isinstance(cfg, dict) or not isinstance(values, dict):
        return None
    c = _chuan(str(nv or ""))
    if not c:
        return None
    rieng = cfg.get("rieng") if isinstance(cfg.get("rieng"), dict) else {}
    named = [k for k in rieng if any(_co_cum(p, c) for p in _chuoi_list(rieng.get(k)))]
    if len(named) > 1:
        return None
    if named:
        return named[0] if named[0] in values else None
    if not any(_co_cum(p, c) for p in _chuoi_list(cfg.get("tu_ca"))):
        return None
    tu_12h = [_chuan(str(p)) for p in _chuoi_list(cfg.get("tu_12h"))]
    bare = c
    for p in tu_12h:
        if p:
            bare = bare.replace(p, " ")
    nums = sorted(set(_SHIFT_NUMBER.findall(bare)))
    if len(nums) != 1:
        return None
    twelve = _cau_noi_12h(c, cfg) or _cau_noi_12h(cau, cfg)
    key = "ca_%d%s" % (int(nums[0]), "_12h" if twelve else "")
    return key if key in values else None


def _ca_so_8h(g: str, cfg: Any) -> bool:
    rieng = cfg.get("rieng") if isinstance(cfg, dict) and isinstance(cfg.get("rieng"), dict) else {}
    return g not in rieng and not g.endswith("_12h")


def _vi_tri_cum(p: Any, c: str) -> List[int]:
    """Vi tri bat dau moi lan cum p xuat hien trong c (cung luat _co_cum)."""
    p = _chuan(str(p)) if p is not None else ""
    if not p:
        return []
    if all(ch.isascii() for ch in p) and any(ch.isalnum() for ch in p):
        return [m.start() for m in re.finditer(r"(?<!\w)" + re.escape(p) + r"(?!\w)", c)]
    return [m.start() for m in re.finditer(re.escape(p), c)]


def _cau_noi_12h(cau: str, cfg: Any) -> bool:
    """Cau co cum 12 gio (tu_12h) khong phai moc gio: "ca 1 đến 12h" / "8h-12h" la gio, khong la ca 12 tieng
    (ontology.khung.ca_dau_hieu.moc_gio_truoc)."""
    if not isinstance(cfg, dict):
        return False
    moc = [_chuan(str(w)) for w in _chuoi_list(cfg.get("moc_gio_truoc")) if str(w).strip()]
    for p in _chuoi_list(cfg.get("tu_12h")):
        for i in _vi_tri_cum(p, cau):
            truoc = cau[:i]
            tu = truoc.rstrip().rsplit(" ", 1)[-1]
            if not any(tu == w or (not w[:1].isalnum() and truoc.endswith(w)) for w in moc):
                return True
    return False


def _sap_xep(v: Any, danh_muc: Any, cau_chuan: str, cau_bo_dau: str) -> Dict[str, str]:
    """Sort direction (tang = low -> high / bottom, giam = high -> low / top): keep the LLM-written direction
    as-is (GS E567). It is accepted when it belongs to the category, even when nguyen_van is empty: the
    direction alone decides the order and the span is only the top-N count. When nguyen_van is present but
    is not a substring of the question, only the span is dropped, never the direction; code never
    re-derives or flips the direction from question keywords."""
    if not isinstance(v, dict):
        return {}
    c = v.get("chieu")
    c = c.strip().lower() if isinstance(c, str) else ""
    if c not in _chuoi_list(danh_muc):
        return {}
    nv = _la_chuoi_con(v.get("nguyen_van"), cau_chuan, cau_bo_dau)
    out: Dict[str, str] = {"chieu": c}
    if nv:
        out["nguyen_van"] = nv
    sl = _la_chuoi_con(v.get("so_luong_nguyen_van"), cau_chuan, cau_bo_dau)
    if sl:
        out["so_luong_nguyen_van"] = sl
    return out


def _lenh_nguong(v: Any, danh_muc: Any, cau_chuan: str, cau_bo_dau: str) -> Dict[str, Any]:
    """Co ke lai / ra lenh cua cau lenh_nguong. Nguong: moi phan tu la nguyen_van chuoi con CO chu so; gia tri doc tu
    DOAN THAT trong cau (khong doc so LLM dien, ke ca truong gia_tri LLM gui kem)."""
    if not isinstance(v, dict) or not isinstance(danh_muc, dict):
        return {}
    cd = v.get("che_do")
    cd = cd.strip().lower() if isinstance(cd, str) else ""
    nv = _la_chuoi_con(v.get("nguyen_van"), cau_chuan, cau_bo_dau)
    if cd not in _chuoi_list(danh_muc.get("che_do")) or not nv:
        return {}
    out: Dict[str, Any] = {"che_do": cd, "nguyen_van": nv}
    nguong: List[dict] = []
    for x in v.get("nguong")[:10] if isinstance(v.get("nguong"), list) else []:
        neo = _neo(x.get("nguyen_van") if isinstance(x, dict) else None, cau_chuan, cau_bo_dau)
        n = neo.nv if neo else None
        # BAI 40 SUA 3: doc so TAI moi vi tri neo tren ca cau; cac vi tri phai cho cung mot so.
        # BAI 40 SUA 4: "cung" tinh ca don vi — "dưới 80" khop "dưới 80" va "dưới 80%" la hai nguong khac -> bo
        doc = {_mot_cum_nguong(cau_chuan, danh_muc.get("so_sanh"), danh_muc, vt) for vt in neo.vi_tri} if neo else {""}
        t = doc.pop() if len(doc) == 1 else ""
        t = t[:-1] if t.endswith("%") else t  # dau % chi de doi chieu cac vi tri; gia tri la so
        # "1.500" / "1,500": nghin VN (1500) hay thap phan EN (1,5)? khong chac -> bo, khong doan (chi_so.so doc kieu EN)
        so = _cs.so(t) if t and not _SO_MO_HO.fullmatch(t) else None
        if so is not None and all(d["nguyen_van"] != n for d in nguong):
            nguong.append({"nguyen_van": n, "gia_tri": so})
    if nguong:
        out["nguong"] = nguong[:_DOI_TUONG_TOI_DA]
    return out


def _mot_cum_nguong(n: str, so_sanh: Any, cfg: Any = None, vi_tri: Optional[Tuple[int, int]] = None) -> str:
    """Mot nguong = DUNG MOT cum so cua CA CAU n (cau chuan) nam trong doan neo vi_tri (dau, cuoi) cua nguyen_van.
    BAI 40 SUA: chi giu cum ngay sau tu so sanh (vi/en: "dưới 80%", cho phep tu dem "dưới mức 80%") hoac ngay truoc tu
    so sanh tieng Han ("80% 미만"); khong dung mot -> "" (bo). "80 90" la hai cum, khong ghep thanh 8090.
    BAI 40 SUA 2: nhom nghin bang khoang trang ("1 500") chi khi cum dung ngay sau / truoc tu so sanh; so kem don vi
    nhan ("2k", "2 nghìn", "1천") hay dau am ("-5") -> "" (bo, khong ra so sai).
    BAI 40 SUA 3: cum so tach tren CA CAU roi moi doi chieu voi doan neo — nv cat cut mot cum ("dưới 2" cua
    "dưới 2 nghìn", "dưới 80" cua "dưới 80.000", "500 미만" cua "1 500 미만") -> ""; tu so sanh xet tai vi tri cum
    trong cau ke ca khi nv chi co mot cum ("line 2" cua "line 2 dưới 80%" -> "").
    BAI 40 SUA 4: MOT luat tu so sanh — xet tai vi tri tung cum tren CAU (tu so sanh trong hay ngoai nv nhu nhau):
    nv co >= 1 cum canh tu so sanh -> nguong la cac cum do, phai dung mot ("80% hoặc trên 95%" cua "dưới 80% hoặc trên
    95%" la hai -> bo); nv khong cum canh nao ma cau co -> bo; ca cau khong cum canh nao -> nv phai dung mot cum
    ("80 90" -> bo). Cum canh tu so sanh ma SAT mot cum so khac (chi cach khoang trang: "dưới 80 90", "80 90 미만") la
    mo ho (80 hay 8090 / 80 hay 90?) -> bo, du nv chua mot hay hai cum (S1 chot "80 90" van bo). Cum, canh tu so
    sanh tach MOT lan moi cau (_cum_cau), moi vi tri neo dung chung. Tra so kem "%" neu cum co dau % (de doi chieu
    cac vi tri)."""
    cfg = cfg if isinstance(cfg, dict) else {}
    cc = _cum_cau(n, _tu_chuan(tuple(_chuoi_list(so_sanh))), _tu_chuan(tuple(_chuoi_list(cfg.get("tu_dem")))))
    dau, cuoi = vi_tri if vi_tri else (0, len(n))
    # cum giao doan neo: cac cum khong chong nhau, sap theo vi tri -> hai lan bisect
    tu, den = bisect.bisect_right(cc.cuoi, dau), bisect.bisect_left(cc.dau, cuoi)
    chon = list(range(tu, den))
    if any(cc.dau[i] < dau or cc.cuoi[i] > cuoi for i in chon):
        return ""  # nv cat cut mot cum so cua cau
    canh = [i for i in chon if cc.canh[i]]
    if canh or cc.co_canh:
        chon = canh
    if len(chon) == 1 and cc.mo_ho[chon[0]]:
        return ""
    cum = [cc.cum[i] for i in chon]
    if len(cum) == 1 and not _so_tron(cum[0], n, cfg):
        return ""
    return _so_cum(cum[0]) if len(cum) == 1 else ""


@functools.lru_cache(maxsize=64)
def _tu_chuan(tu: Tuple[str, ...]) -> Tuple[str, ...]:
    """Danh sach tu ontology (so_sanh / tu_dem / don_vi_nhan) da _chuan, bo rong — chuan hoa MOT lan, khong moi vi tri."""
    return tuple(c for c in (_chuan(p) for p in tu if p.strip()) if c)


def _so_cum(m: "re.Match") -> str:
    return m.group(1) + ("%" if m.group(0).endswith("%") else "")


class _CumCau(NamedTuple):
    cum: List["re.Match"]        # moi cum so cua cau, theo vi tri
    dau: List[int]               # m.start(1) tung cum (bisect)
    cuoi: List[int]              # m.end(1) tung cum (bisect)
    canh: List[bool]             # cum dung canh tu so sanh
    co_canh: bool
    mo_ho: List[bool]            # cum canh tu so sanh nhung sat mot cum so khac (chi cach khoang trang)


@functools.lru_cache(maxsize=32)
def _cum_cau(n: str, ss: Tuple[str, ...], dem: Tuple[str, ...]) -> _CumCau:
    """Tach cum so + danh dau canh tu so sanh MOT lan tren cau n (BAI 40 SUA 4). Nhom nghin bang khoang trang ("1 500")
    chi ghep khi cum dung canh tu so sanh; con lai tach rieng ("line 3 100%" la "3" va "100%")."""
    ss_truoc = tuple(p for p in ss if not _hau_to(p))
    ss_sau = tuple(p for p in ss if _hau_to(p))
    cum = list(_CUM_NGUONG.finditer(n))
    if any(" " in m.group(1) and not _canh_so_sanh(m, n, ss_truoc, ss_sau, dem) for m in cum):
        # chi tach nhom nghin KHONG dung canh tu so sanh; "dưới 1 500" o cho khac trong cau van la mot so
        gop = [m for m in cum if " " in m.group(1) and _canh_so_sanh(m, n, ss_truoc, ss_sau, dem)]
        cum = list(_CUM_DON.finditer(n))
        gi = 0
        giu = []
        for m in cum:  # cum va gop deu theo vi tri -> mot luot
            while gi < len(gop) and gop[gi].end() <= m.start():
                gi += 1
            if not (gi < len(gop) and gop[gi].start() <= m.start() < gop[gi].end()):
                giu.append(m)
        cum = sorted(gop + giu, key=lambda m: m.start())
    canh = [_canh_so_sanh(m, n, ss_truoc, ss_sau, dem) for m in cum]
    sat = [i > 0 and n[cum[i - 1].end():m.start()].isspace() for i, m in enumerate(cum)]  # sat cum truoc
    mo_ho = [c and (sat[i] or (i + 1 < len(cum) and sat[i + 1])) for i, c in enumerate(canh)]
    return _CumCau(cum, [m.start(1) for m in cum], [m.end(1) for m in cum], canh, any(canh), mo_ho)


def _canh_so_sanh(m: "re.Match", n: str, ss_truoc: Tuple[str, ...], ss_sau: Tuple[str, ...],
                  dem: Tuple[str, ...]) -> bool:
    """Cum so m (tren cau n) dung ngay sau tu so sanh vi/en (ss_truoc, bo tu dem) hoac ngay truoc tu so sanh tieng Han
    (ss_sau). Phia truoc: lui qua DUNG chuoi tu dem tren chinh cau (BAI 45 NEN; truoc day cua so _CUA_SO ky tu cat mat
    tu so sanh khi chuoi tu dem dai hon cua so: "line 2 dưới" + 16 tu dem + " 80%" ra [2.0]), khong cat chuoi con.
    Phia sau van doc cua so _CUA_SO (tu so sanh tieng Han dung sat sau so)."""
    j = _lui_tu_dem(n, m.start(), dem)
    if any(n.endswith(p, 0, j) and _ranh_truoc_vt(n, j - len(p), p) for p in ss_truoc):
        return True
    return n[m.end():m.end() + _CUA_SO].lstrip().startswith(ss_sau)


def _hau_to(p: str) -> bool:
    # Tu so sanh tieng Han dung SAU so ("80% 미만"); vi / en / ky hieu dung truoc
    return bool(_HANGUL.search(p))


def _lui_tu_dem(n: str, j: int, dem: Tuple[str, ...]) -> int:
    """Vi tri j sau khi lui qua khoang trang + chuoi tu dem dung truoc n[j] (doc tai cho, khong cat chuoi con). Moi
    buoc lui MOT tu dem va dung o tu / cum dau tien khong phai tu dem, nen tren ca cau moi doan tu dem chi bi lui MOT
    lan (doan giua hai cum so) -> tong tuyen tinh theo do dai cau, khong phu thuoc cua so co dinh."""
    while True:
        while j > 0 and n[j - 1].isspace():
            j -= 1
        w = next((d for d in dem if n.endswith(d, 0, j) and _ranh_truoc_vt(n, j - len(d), d)), None)
        if not w:
            return j
        j -= len(w)


def _so_tron(m: Any, n: str, cfg: dict) -> bool:
    """Cum so khong kem don vi nhan ngay sau ("2k", "1.5k", "2 nghìn", "1천" — ontology lenh_nguong.don_vi_nhan) va
    khong mang dau am ("-5")."""
    if _GACH_TRUOC.search(n, max(0, m.start() - _CUA_SO), m.start()):
        return False  # "-5" / "dưới – 5" (gach sat so hoac tach bang khoang trang) — am hay khoang? -> bo
    sau = n[m.end():m.end() + _CUA_SO]
    if "%" not in m.group(0) and sau[:1].isalpha():
        return False
    han, latin = _don_vi_nhan(tuple(_chuoi_list(cfg.get("don_vi_nhan"))))
    sau = sau.lstrip()
    return not (sau.startswith(han) or (latin is not None and latin.match(sau)))


@functools.lru_cache(maxsize=16)
def _don_vi_nhan(tu: Tuple[str, ...]) -> Tuple[Tuple[str, ...], Optional["re.Pattern"]]:
    """don_vi_nhan -> (tu tieng Han: so chuoi con, MOT regex cac tu con lai: nguyen tu) — dung MOT lan moi cau hinh."""
    cac = _tu_chuan(tu)
    latin = [d for d in cac if not _hau_to(d)]
    rx = re.compile("(?:%s)(?!\\w)" % "|".join(re.escape(d) for d in sorted(latin, key=len, reverse=True))) if latin else None
    return tuple(d for d in cac if _hau_to(d)), rx


def _ranh_truoc_vt(n: str, i: int, p: str) -> bool:
    # p dat tai n[i:]: khong la duoi cua tu khac ("tren" trong "kiemtren"); i <= 0 = dau cau
    return i <= 0 or not (n[i - 1].isalnum() and p[:1].isalnum())


def _hien_thi(v: Any, danh_muc: dict, cot_ok: Set[str], khung_truoc: Any = None,
              follow_up: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not isinstance(danh_muc, dict):
        return out
    # 1B-G6b: a missing hien_thi is an empty one, so the follow-up block
    # below still runs (the old early return skipped inheritance entirely).
    if not isinstance(v, dict):
        v = {}
    for k in ("ten_ma", "bieu_do"):
        x = v.get(k)
        if isinstance(x, str) and x.strip().lower() in _chuoi_list(danh_muc.get(k)):
            out[k] = x.strip().lower()
    cot = _loc_danh_sach(v.get("cot"), cot_ok)
    if cot:
        out["cot"] = cot
    # B65-5 schema: cot can AN (cung danh muc voi cot); vua hien vua an = LLM tu mau thuan -> bo phan tu do o an_cot
    an = [x for x in _loc_danh_sach(v.get("an_cot"), cot_ok) or [] if x not in (cot or [])]
    if an:
        out["an_cot"] = an
    # 1B-G6b follow-up inheritance: ten_ma is inherited when the current
    # frame does not state it (unlike pham_vi it is not tool-scoped).
    if follow_up and "ten_ma" not in out:
        truoc_ht = khung_truoc.get("hien_thi") if isinstance(khung_truoc, dict) else None
        if isinstance(truoc_ht, dict):
            tm = truoc_ht.get("ten_ma")
            if isinstance(tm, str) and tm.strip().lower() in _chuoi_list(danh_muc.get("ten_ma")):
                out["ten_ma"] = tm.strip().lower()
    return out


def _chua_hieu(v: Any, cau_chuan: str, cau_bo_dau: str) -> List[dict]:
    out: List[dict] = []
    for x in v[:20] if isinstance(v, list) else []:
        if not isinstance(x, dict):
            continue
        loai = x.get("loai")
        loai = loai.strip().lower() if isinstance(loai, str) else ""
        nv = _la_chuoi_con(x.get("nguyen_van"), cau_chuan, cau_bo_dau)
        loai_ok = _chuoi_list(_khung_ontology().get("chua_hieu_loai"))
        if nv and loai in loai_ok:
            out.append({"nguyen_van": nv, "loai": loai})
        if len(out) >= _DOI_TUONG_TOI_DA:
            break
    return out


# 3.2-G2: kiem thoi_gian (thiet ke §4). Tap kieu + truong liet ke lay tu ontology.khung.thoi_gian_kieu,
# khong ghi cung o day. 3.2-G2v2: MOT cong kiem truong duy nhat o dau vong lap: truong phai thuoc tap truong
# rieng cua kieu do trong ontology (truong liet ke + khung con + nguyen_van_cho_phep), khong thi bo ca
# thoi_gian (§4.1). Cong nay sua ca hai lo: *_nguyen_van la cua kieu khac va ngay=ngay_ten gan vao kieu
# khong co truong ngay. Tra khung da lam sach (moi *_nguyen_van -> doan that trong cau) hoac None.
# cum: cum_ky_nguyen_van da kiem (chi khung goc); khung con truyen None -> khong so cum.
DEM_THOI_GIAN: Dict[str, int] = {'giu': 0, 'bo': 0, 'khong_khop_cum': 0, 'khoa_la': 0, 'foreign_dropped': 0}
_KHUNG_CON_KIEU = ('ky_lich', 'ngay_ten')
_TG_CON = {'khoang': ('tu', 'den'), 'tu_moc_den_nay': ('moc',)}


def _known_time_fields(bang: dict) -> Set[str]:
    """Every key any time kind in ontology.khung.thoi_gian_kieu defines (listed fields, sub-frames, verbatim fields)."""
    known: Set[str] = {'kieu'}
    for sub in _TG_CON.values():
        known.update(sub)
    for dac in bang.values():
        if not isinstance(dac, dict):
            continue
        known.update(k for k in dac if k not in ('nguyen_van_cho_phep', 'khung_con', 'examples'))
        nv = dac.get('nguyen_van_cho_phep')
        known.update(x for x in (nv if isinstance(nv, list) else ['nguyen_van']) if isinstance(x, str))
    return known


def _is_echo_key(khoa: Any, gia: Any, known: Set[str], echoes: Set[str]) -> bool:
    """A key no time kind defines whose string value only repeats the time phrase (e.g. "text": "Sang gio")."""
    if khoa in known or not isinstance(gia, str):
        return False
    if _chuan(gia) not in echoes:
        return False
    logger.info("[HieuCau] thoi_gian: bo khoa la %r (lap lai cum thoi gian)", khoa)
    DEM_THOI_GIAN['khoa_la'] += 1
    return True


def _is_verbatim_copy_field(khoa: Any) -> bool:
    """Foreign-field class (1) (GS E502): a verbatim-copy field, i.e. its name
    ends in _nguyen_van. No kind reads such a span as a period value, so
    dropping the field cannot widen the period beyond what the asker said."""
    return isinstance(khoa, str) and khoa.endswith('_nguyen_van')


def _is_time_value_field(khoa: Any, known: Set[str]) -> bool:
    """Foreign-field class (2) (GS E502): a field another time kind defines
    in ontology.khung.thoi_gian_kieu (ngay / tu / den / moc / don_vi / ...),
    so it carries a time value; dropping it would widen the period."""
    return isinstance(khoa, str) and khoa in known

def _endpoint_token_text(text: str, _te: Any) -> Optional[str]:
    """The period-token part of a composed endpoint text: what remains
    once its year part (digit year via the shared year table, or the
    quarter token itself for a relative year) is taken away."""
    _m = _te._DUOI_NAM_KY.search(text)
    if _m is not None:
        _pre = text[:_m.start()].strip()
        if _pre:
            return _pre
        _suf = text[_m.end():].strip()
        return _suf.lstrip(''.join(_year_suffix_markers())).strip() or None
    _qs = list(_te._TOK_QUY.finditer(text))
    if len(_qs) != 1:
        return None
    return text[_qs[0].start():_qs[0].end()].strip() or None


def _split_relative_quarter_endpoint(value: Any, cau_chuan: str, cau_bo_dau: str,
                                     other_text: Any = None) -> Optional[Tuple[str, str, None, int, bool]]:
    """KHOAN-E940 (GS E940 (ii) B1): relative-year counterpart of the
    E863 composed-endpoint split, for a quarter endpoint whose year is
    relative (this year / last year and their vi/ko equivalents).
    Returns (token_segment, year_segment, None, quarter, True) or None.

    The year is never computed here and no new pattern or word is added:
    the shared time engine must read the endpoint value, on its own (the
    ticket field only, never the question), as exactly one quarter_year
    anchor. The token comes from the shared quarter token table; the
    year segment is the rest of the value. Anchoring mirrors E863
    (a)/(c): token and year phrase are each a segment of the question
    and the token (and the sibling token) occurs exactly once. Anything
    else fails closed: the caller keeps the old rejection. A relative
    cluster is kept whole by the readers downstream, so the E863
    split-quarter bound gate does not apply to it (flagged by the fifth
    element)."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        from . import time_expressions as _te
    except Exception:  # noqa: BLE001 - shared engine unavailable: fail closed
        return None
    try:
        _els = _te.hieu_thoi_gian(value)
    except Exception:  # noqa: BLE001 - engine cannot read it: fail closed
        return None
    if not isinstance(_els, list) or len(_els) != 1 or not isinstance(_els[0], dict):
        return None
    _el = _els[0]
    if _el.get('key') != 'quarter_year' or _el.get('loai') != 'moc':
        return None
    _frm = _el.get('from')
    if not isinstance(_frm, str) or not isinstance(_el.get('to'), str):
        return None
    try:
        _qs = list(_te._TOK_QUY.finditer(value))
        _n_thang = len(list(_te._TOK_THANG.finditer(value)))
    except Exception:  # noqa: BLE001 - fail closed
        return None
    if len(_qs) != 1 or _n_thang:
        return None
    _qm = _qs[0]
    try:
        _quarter = _te._so_ky(_qm, 'quy')
        _engine_quarter = (int(_frm[5:7]) - 1) // 3 + 1
    except Exception:  # noqa: BLE001 - unreadable quarter: fail closed
        return None
    if not isinstance(_quarter, int) or _engine_quarter != _quarter:
        return None
    _token = value[_qm.start():_qm.end()].strip()
    _year_text = ' '.join((value[:_qm.start()] + ' ' + value[_qm.end():]).split()).strip(' ,')
    if not _token or not _year_text:
        return None
    _token_seg = _la_chuoi_con(_token, cau_chuan, cau_bo_dau)
    _year_seg = _la_chuoi_con(_year_text, cau_chuan, cau_bo_dau)
    if _token_seg is None or _year_seg is None:
        return None
    _bo_dau_flag = False
    _hits = _cac_khop_ranh_tu(_chuan(_token), cau_chuan)
    if not _hits:
        _hits = _cac_khop_ranh_tu(_bo_dau(_chuan(_token)), cau_bo_dau)
        _bo_dau_flag = True
    if not _hits or len(_hits) != 1:
        return None
    if isinstance(other_text, str) and other_text.strip():
        try:
            _other_token = _endpoint_token_text(other_text.strip(), _te)
        except Exception:  # noqa: BLE001 - sibling unreadable: fail closed
            return None
        if _other_token is None:
            return None
        _other_q = _bo_dau(_chuan(_other_token)) if _bo_dau_flag else _chuan(_other_token)
        _other_hits = _cac_khop_ranh_tu(_other_q, cau_bo_dau if _bo_dau_flag else cau_chuan)
        if not _other_hits or len(_other_hits) != 1:
            return None
    return (_token_seg, _year_seg, None, _quarter, True)


def _split_composed_endpoint(value: Any, cau_chuan: str, cau_bo_dau: str,
                             other_text: Any = None) -> Optional[Tuple[str, str, Optional[str], Optional[int]]]:
    """KHOAN-E863 (GS E863 C1): split a composed khoang endpoint value
    (period token + year, e.g. 'thang 2 nam 2025') into its two parts,
    each already anchored in the question. Returns
    (token_segment, year_segment, role_field, quarter_number) or None;
    quarter_number is the quarter (1-4) for a quarter token, else None.

    Only shared readers are used: the year table _DUOI_NAM_KY and the
    period token tables _TOK_QUY / _TOK_THANG from time_expressions, plus
    _parse_truong for the role field. The split is accepted only when
    (a) token and year are each a substring of the question,
    (b) the question carries exactly one year phrase, with the same year
    digits, lying after the range's last period token, and
    (c) each endpoint token occurs exactly once in the question.
    Anything else fails closed: the caller keeps the old rejection.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        from . import kieu_thoi_gian as _kt
        from . import time_expressions as _te
    except Exception:  # noqa: BLE001 - shared readers unavailable: fail closed
        return None
    _m = _te._DUOI_NAM_KY.search(value)
    if _m is None:
        # KHOAN-E940 B1: no digit year - a relative-year quarter endpoint
        # may still split through the shared engine; gates (a)/(b)/(c)
        # below stay exactly as they are for the digit-year path.
        return _split_relative_quarter_endpoint(value, cau_chuan, cau_bo_dau,
                                                other_text)
    _sufs = _year_suffix_markers()
    _year_digits = _m.group('y')
    _prefix = value[:_m.start()].strip()
    _suffix = value[_m.end():].strip()
    if _prefix and _suffix and _suffix not in _sufs:
        return None
    _year_text = value[_m.start():_m.end()].strip().lstrip(',/').strip()
    _lead = next((m for m in _sufs if _suffix.startswith(m)), None)
    if _prefix:
        _token = _prefix
        if _suffix in _sufs:
            _year_text += _suffix
    elif _lead is not None:
        _year_text += _lead
        _token = _suffix[len(_lead):].strip()
    else:
        _token = _suffix
    if not _token or not _year_text:
        return None
    # The token must be one period token: exactly one shared token match,
    # or a day/month slash date (3/2). Anything else (two months, a bare
    # word, a week) is not a period token and never splits.
    try:
        _n_quy = len(list(_te._TOK_QUY.finditer(_token)))
        _n_thang = len(list(_te._TOK_THANG.finditer(_token)))
    except Exception:  # noqa: BLE001 - fail closed
        return None
    _parts = _token.split('/')
    _slash = len(_parts) == 2 and all(p.isdigit() and 1 <= len(p) <= 2 for p in _parts) \
        and 1 <= int(_parts[0]) <= 31 and 1 <= int(_parts[1]) <= 12
    if _n_quy + _n_thang != 1 and not _slash:
        return None
    # (a) each part is a substring of the question (real segments).
    _token_seg = _la_chuoi_con(_token, cau_chuan, cau_bo_dau)
    _year_seg = _la_chuoi_con(_year_text, cau_chuan, cau_bo_dau)
    if _token_seg is None or _year_seg is None:
        return None
    # Positions in one coordinate system (accented first, then accent-free,
    # the same preference _la_chuoi_con uses).
    _bo_dau = False
    _hits = _cac_khop_ranh_tu(_chuan(_token), cau_chuan)
    if not _hits:
        _hits = _cac_khop_ranh_tu(_bo_dau(_chuan(_token)), cau_bo_dau)
        _bo_dau = True
    # (c) the token occurs exactly once; the sibling token too, so the
    # range's last token is unambiguous.
    if not _hits or len(_hits) != 1:
        return None
    _last_end = _hits[0].end()
    if isinstance(other_text, str) and other_text.strip():
        _om = _te._DUOI_NAM_KY.search(other_text)
        if _om is None:
            _other_token = other_text.strip()
        else:
            _other_pre = other_text[:_om.start()].strip()
            _other_suf = other_text[_om.end():].strip()
            _other_token = _other_pre if _other_pre else _other_suf.lstrip(''.join(_sufs)).strip()
        _other_q = _bo_dau(_chuan(_other_token)) if _bo_dau else _chuan(_other_token)
        _other_hits = _cac_khop_ranh_tu(_other_q, cau_bo_dau if _bo_dau else cau_chuan)
        if not _other_hits or len(_other_hits) != 1:
            return None
        _last_end = max(_last_end, _other_hits[0].end())
    # (b) exactly one year phrase in the question, same digits, after the
    # range's last period token.
    _years = list(_te._DUOI_NAM_KY.finditer(cau_bo_dau if _bo_dau else cau_chuan))
    if len(_years) != 1:
        return None
    _ym = _years[0]
    if _ym.group('y') != _year_digits or _ym.start('y') <= _last_end:
        return None
    # Role field for the rebuilt subframe: the shared reader tells whether
    # the token carries a day (slash date, day word, or a leftover number
    # after the month), a bare month, or a quarter (no role field).
    _role = None
    try:
        _parsed = _kt._parse_truong(_token, None)
    except Exception:  # noqa: BLE001 - no role field then
        _parsed = {}
    if isinstance(_parsed, dict) and 'ngay' in _parsed:
        _role = 'ngay_nguyen_van'
    elif _te._TOK_THANG.search(_token) is not None:
        _mt = _te._TOK_THANG.search(_token)
        try:
            _nums = _kt._ints(_token)
        except Exception:  # noqa: BLE001
            _nums = []
        _month_num = _mt.group('n') or _mt.group('nk')
        if _month_num is not None:
            _left = [x for x in _nums if x != int(_month_num)]
        else:
            _left = list(_nums)
        _role = 'ngay_nguyen_van' if _left else 'thang_nguyen_van'
    _quarter = None
    if _n_quy == 1 and _n_thang == 0 and not _slash:
        try:
            _qm = next(_te._TOK_QUY.finditer(_token))
            _quarter = _te._so_ky(_qm, 'quy')
        except Exception:  # noqa: BLE001 - fail closed
            return None
        if not isinstance(_quarter, int):
            return None
    return (_token_seg, _year_seg, _role, _quarter)


def _e868_endpoint_gop(ep: Any) -> Optional[Dict[str, int]]:
    """Digit groups a ngay_ten endpoint names, from its own sub-frame
    fields through the shared reader (kieu_thoi_gian._gop_ngay_thang),
    else None. Any reader failure fails closed: the caller leaves the
    frame untouched instead of guessing a year."""
    if not isinstance(ep, dict) or ep.get('kieu') != 'ngay_ten':
        return None
    try:
        from . import kieu_thoi_gian as _kt
    except Exception:  # noqa: BLE001 - shared reader unavailable: fail closed
        return None
    try:
        _gop = _kt._gop_ngay_thang(ep)
    except Exception:  # noqa: BLE001 - unreadable endpoint: fail closed
        return None
    return _gop if isinstance(_gop, dict) else None


def _e868_endpoint_named(ep: Any, gop: Dict[str, int]) -> bool:
    """True when a ngay_ten endpoint names an absolute period that needs
    a year to resolve: a month, a day, a whole year, or a quarter (the
    quarter token comes from the shared time_expressions table, no new
    table here)."""
    if 'thang' in gop or 'ngay' in gop or 'nam' in gop:
        return True
    try:
        from . import time_expressions as _te
        _nv = ep.get('nguyen_van') if isinstance(ep, dict) else None
        return isinstance(_nv, str) and bool(list(_te._TOK_QUY.finditer(_nv)))
    except Exception:  # noqa: BLE001 - fail closed
        return False


def _e868_endpoint_relative_year(ep: Any) -> bool:
    """True when an endpoint names its year relatively (last / next /
    counted years back), read through the existing date-free readers in
    kieu_thoi_gian plus the shared next-year pattern in
    time_expressions. Such an endpoint already carries a year phrase,
    so it neither donates nor receives an absolute year."""
    try:
        from . import kieu_thoi_gian as _kt
        from . import time_expressions as _te
    except Exception:  # noqa: BLE001 - readers unavailable: no relative year
        return False
    for _k in ('nguyen_van', 'thang_nguyen_van', 'ngay_nguyen_van', 'nam_nguyen_van'):
        _v = ep.get(_k) if isinstance(ep, dict) else None
        if not isinstance(_v, str) or not _v.strip():
            continue
        _t = ' '.join(_v.strip().lower().split())
        try:
            if _kt._dem_nam_bang_so(_t) is not None:
                return True
            if _kt._dem_nam_bang_chu(_t):
                return True
            if _kt._nam_truoc_thuan(_t):
                return True
            if _te._NAM_SAU_KHONG_DAU.fullmatch(_t):
                return True
        except Exception:  # noqa: BLE001 - one unreadable text: try the next
            continue
    return False


def _e868_year_text(ep: Any, year: int, cau_chuan: str, cau_bo_dau: str) -> Optional[str]:
    """The donor endpoint's own year phrase, as a segment of the
    question: its nam_nguyen_van field first, then the year match of
    the shared time_expressions year suffix on its verbatim fields,
    then the bare year digits. None when no such segment anchors."""
    try:
        from . import kieu_thoi_gian as _kt
        from . import time_expressions as _te
    except Exception:  # noqa: BLE001 - readers unavailable: no segment
        return None
    _nv_field = ep.get('nam_nguyen_van') if isinstance(ep, dict) else None
    if isinstance(_nv_field, (str, int, float)) and not isinstance(_nv_field, bool):
        _txt = str(_nv_field).strip()
        try:
            _ok = _kt._parse_truong(_nv_field, 'nam').get('nam') == year
        except Exception:  # noqa: BLE001 - unreadable field: try the next source
            _ok = False
        if _ok:
            _seg = _la_chuoi_con(_txt, cau_chuan, cau_bo_dau)
            if _seg is not None:
                return _seg
    for _k in ('nguyen_van', 'thang_nguyen_van', 'ngay_nguyen_van'):
        _v = ep.get(_k) if isinstance(ep, dict) else None
        if not isinstance(_v, str) or not _v.strip():
            continue
        try:
            _m = _te._DUOI_NAM_KY.search(_v)
        except Exception:  # noqa: BLE001 - no match on this field
            continue
        if _m is None:
            continue
        try:
            _y = _m.group('y')
        except Exception:  # noqa: BLE001 - no year group: try the next field
            continue
        if _y != str(year):
            continue
        _seg = _la_chuoi_con(_m.group(0).strip(), cau_chuan, cau_bo_dau)
        if _seg is not None:
            return _seg
    return _la_chuoi_con(str(year), cau_chuan, cau_bo_dau)


def _e868_build_flat_borrower(out: Dict[str, Any], borrower: int, year_text: str,
                              cau_chuan: str, cau_bo_dau: str, dm: Any = None) -> bool:
    """Install a validated ngay_ten sub-frame for a flat khoang endpoint
    borrowing a shared year (the same shape the composed-endpoint branch
    builds, validated the same way). The flat verbatim stays the
    sub-frame's own nguyen_van; its month / day role fields come from
    the shared digit reader. Returns True in every case: a failed build
    simply leaves the flat endpoint untouched (no answer, never a guess)."""
    _side = ('tu', 'den')[borrower]
    _flat = out.get(_side + '_nguyen_van')
    if not isinstance(_flat, str) or not _flat.strip() or not isinstance(dm, dict):
        return True
    try:
        from . import kieu_thoi_gian as _kt
        _gop = _kt._parse_truong(_flat, None)
    except Exception:  # noqa: BLE001 - unreadable flat endpoint: leave it
        return True
    if 'thang' not in _gop and 'ngay' not in _gop:
        # E900: a quarter-only flat endpoint borrows the shared year
        # as {token, nam}: the range reader now reads that shape as
        # the quarter, never the whole year. Exactly one shared
        # quarter token, else the endpoint stays flat (ask back).
        try:
            from . import time_expressions as _te
            _ms = list(_te._TOK_QUY.finditer(_flat))
        except Exception:  # noqa: BLE001 - no shared token table: leave it
            return True
        if len(_ms) != 1:
            return True
        # A token naming no real quarter ('quy 5') borrows nothing.
        _q = _te._so_ky(_ms[0], "quy")
        if not (isinstance(_q, int) and 1 <= _q <= 4):
            return True
        _sub = {'kieu': 'ngay_ten', 'nguyen_van': _flat, 'nam_nguyen_van': year_text}
    else:
        _sub = {'kieu': 'ngay_ten', 'nguyen_van': _flat, 'nam_nguyen_van': year_text}
        if 'thang' in _gop:
            _sub['thang_nguyen_van'] = _flat
        if 'ngay' in _gop:
            _sub['ngay_nguyen_van'] = _flat
    try:
        _con = _kiem_thoi_gian(_sub, cau_chuan, cau_bo_dau, dm, None, ly_do=None,
                               khung_goc=False)
    except Exception:  # noqa: BLE001 - validation failed: leave the flat endpoint
        return True
    if _con is None:
        return True
    out[_side] = _con
    del out[_side + '_nguyen_van']
    return True


def _e868_share_khoang_year(out: Dict[str, Any], cau_chuan: str, cau_bo_dau: str,
                            ly_do: Any = None, dm: Any = None) -> bool:
    """KHOAN-E868 (GS E868): one shared year across a khoang span.

    Both endpoints must be named ngay_ten sub-frames. Exactly one
    endpoint carrying an absolute year lends it to the other (the year
    lands in the borrower's nam_nguyen_van, as a segment of the
    question); two year-carrying endpoints keep their own years. No
    endpoint carrying any year phrase at all (absolute or relative)
    leaves the frame untouched (V2, GS E876): the production
    missing-year inference defaults to the current year for a
    consecutive range, and E868 only changes behaviour when the span
    carries at least one year phrase. Anything unrecognized
    (relative endpoints, ky_lich endpoints, a multi-year endpoint,
    an unanchored year segment) leaves the frame untouched and
    returns True."""
    _eps = []
    _real = [isinstance(out.get(_s), dict) for _s in ('tu', 'den')]
    for _side, _is_real in zip(('tu', 'den'), _real):
        if _is_real:
            _eps.append(out[_side])
        elif isinstance(out.get(_side + '_nguyen_van'), str):
            # A flat endpoint the span parser could not rebuild: read
            # its year from the verbatim itself (synthetic sub-frame,
            # never written back). The sharing path below may still
            # install a validated built sub-frame for it.
            _eps.append({'kieu': 'ngay_ten', 'nguyen_van': out[_side + '_nguyen_van']})
        else:
            return True
    _tu, _den = _eps
    _gops = [_e868_endpoint_gop(_tu), _e868_endpoint_gop(_den)]
    if _gops[0] is None or _gops[1] is None:
        return True
    if any('nam_cuoi' in _g for _g in _gops):
        return True
    if not all(_e868_endpoint_named(_ep, _g) for _ep, _g in ((_tu, _gops[0]), (_den, _gops[1]))):
        return True
    _years = [_g.get('nam') for _g in _gops]
    _has = [(_y is not None) or _e868_endpoint_relative_year(_ep)
            for _y, _ep in zip(_years, (_tu, _den))]
    if _has[0] and _has[1]:
        return True
    if not _has[0] and not _has[1]:
        # KHOAN-E868-V2 (GS E876, replaces the V1 ask-back): a khoang with
        # no year phrase at all keeps the production behaviour - the
        # missing-year inference defaults to the current year for a
        # consecutive day/month range. E868 only changes behaviour when
        # the span carries at least one year phrase (a/b). Disjoint
        # months without a year still ask back, but that is the E856
        # listed-periods path, not a khoang span, so it is untouched.
        return True
    _donor = 0 if _has[0] else 1
    _borrower = 1 - _donor
    if _years[_donor] is None:
        return True
    _text = _e868_year_text((_tu, _den)[_donor], _years[_donor], cau_chuan, cau_bo_dau)
    if _text is None:
        return True
    if not _real[_borrower]:
        _e868_build_flat_borrower(out, _borrower, _text, cau_chuan, cau_bo_dau, dm)
    else:
        (_tu, _den)[_borrower]['nam_nguyen_van'] = _text
    if not _real[_donor]:
        # The flat donor's own year segment anchors its sub-frame too:
        # without it doi_moc cannot read the start at all (khoang_la).
        # Only fires on the sharing path (exactly one year in the span),
        # so the E863 refusals (two years, wrong year, token twice) are
        # untouched: those return before this point.
        _donor_text = _e868_year_text((_tu, _den)[_donor], _years[_donor], cau_chuan, cau_bo_dau)
        if _donor_text is not None:
            _e868_build_flat_borrower(out, _donor, _donor_text, cau_chuan, cau_bo_dau, dm)
    return True


def _kiem_thoi_gian(tg: Any, cau_chuan: str, cau_bo_dau: str, dm: dict, cum: Any = None,
                     kieu_ok: Any = None, echo_ok: bool = False,
                     trang_thai: bool = False, ly_do: Any = None,
                     khoang_endpoint: bool = False, other_text: Any = None,
                     khoang_side: Any = None, khung_goc: bool = True) -> Optional[Dict[str, Any]]:
    if not isinstance(tg, dict):
        DEM_THOI_GIAN['bo'] += 1
        return None
    if {'from', 'to', 'tu_ngay', 'den_ngay'} & set(tg):
        DEM_THOI_GIAN['bo'] += 1
        return None
    bang = dm.get('thoi_gian_kieu') if isinstance(dm, dict) else None
    if not isinstance(bang, dict) or not bang:
        DEM_THOI_GIAN['bo'] += 1
        return None
    kieu = tg.get('kieu')
    if not isinstance(kieu, str) or kieu not in bang or (kieu_ok is not None and kieu not in kieu_ok):
        DEM_THOI_GIAN['bo'] += 1
        return None
    dac = bang.get(kieu) if isinstance(bang.get(kieu), dict) else {}
    # nguyen_van_cho_phep va khung_con la sieu du lieu, khong phai truong liet ke bat buoc.
    dac_liet = {k: v for k, v in dac.items() if k not in ('nguyen_van_cho_phep', 'khung_con', 'examples')}
    nv_cho = dac.get('nguyen_van_cho_phep')
    nv_cho = set(nv_cho) if isinstance(nv_cho, list) else {'nguyen_van'}
    truong_cho = set(dac_liet) | set(_TG_CON.get(kieu, ())) | nv_cho
    known = _known_time_fields(bang)
    # Echo keys are tolerated on the root frame (and its plain ngay) only; sub-frames stay strict.
    echoes = {e for e in (_chuan(x) for x in (tg.get('nguyen_van'), cum) if isinstance(x, str)) if e} if echo_ok else set()
    out: Dict[str, Any] = {'kieu': kieu}
    _split_year = None
    # KHOAN-E863: the raw endpoint texts of a khoang frame, for the
    # composed-endpoint split (the sibling endpoint is the other token).
    _khoang_dau: Dict[str, str] = {}
    if kieu == 'khoang':
        for _side in ('tu', 'den'):
            _v = tg.get(_side)
            if isinstance(_v, dict) and isinstance(_v.get('nguyen_van'), str):
                _khoang_dau[_side] = _v['nguyen_van']
            elif isinstance(tg.get(_side + '_nguyen_van'), str):
                _khoang_dau[_side] = tg[_side + '_nguyen_van']
    for khoa, gia in tg.items():
        if khoa == 'kieu':
            continue
        if _is_echo_key(khoa, gia, known, echoes):
            continue
        if khoa not in truong_cho:
            # GS E502: classify the foreign field from ontology only (no new
            # word/field table here). Class (1) verbatim copies are dropped
            # and the rest of the frame is kept as-is, with no new meaning
            # read from the raw sentence (E312). Class (2) time-value fields
            # and any other foreign field reject the whole frame; the reason
            # is reported through ly_do so _khong_ro_giu_lai can tell a
            # class-(1)-only rejection from any other rejection.
            if _is_verbatim_copy_field(khoa):
                # KHOAN-E721 (GS E721, supersedes KHOAN-E631-B at this
                # point): a foreign verbatim field is only a signal here.
                # The drop / keep / ask-back decision lives in one place,
                # _e721_decide_frame (reached through _check_time_frame):
                # the field is dropped and the frame kept when the
                # remaining fields still carry the same period detail,
                # because no kind reads such a span as a period value.
                if ly_do is not None:
                    ly_do.append('foreign_verbatim')
                DEM_THOI_GIAN['bo'] += 1
                return None
            if ly_do is not None:
                ly_do.append('foreign_time_value' if _is_time_value_field(khoa, known) else 'foreign_other')
            DEM_THOI_GIAN['bo'] += 1
            return None
        if khoa in _TG_CON.get(kieu, ()):
            # Khung con cho phep lay tu ontology (truong khung_con cua kieu cha); vang thi giu tap cu.
            _kc = dac.get('khung_con') if isinstance(dac, dict) else None
            _kc = tuple(x for x in _kc if isinstance(x, str)) if isinstance(_kc, list) and _kc else _KHUNG_CON_KIEU
            # KHOAN-E863: a khoang endpoint subframe may carry a composed
            # verbatim (token + year); the sibling endpoint is its other token.
            _ep = kieu == 'khoang' and khoa in ('tu', 'den')
            _kia = _khoang_dau.get('den' if khoa == 'tu' else 'tu') if _ep else None
            con = _kiem_thoi_gian(gia, cau_chuan, cau_bo_dau, dm, None, _kc, ly_do=ly_do,
                                  khoang_endpoint=_ep, other_text=_kia,
                                  khoang_side=khoa if _ep else None,
                                  khung_goc=False) if isinstance(gia, dict) else None
            if con is None:
                DEM_THOI_GIAN['bo'] += 1
                return None
            out[khoa] = con
            continue
        if khoa == 'ngay':
            if not isinstance(gia, dict):
                DEM_THOI_GIAN['bo'] += 1
                return None
            if 'kieu' in gia:
                con = _kiem_thoi_gian(gia, cau_chuan, cau_bo_dau, dm, None, ('ngay_ten',), ly_do=ly_do,
                                      khung_goc=False)
                if con is None:
                    DEM_THOI_GIAN['bo'] += 1
                    return None
                out[khoa] = con
                continue
            dac_ngay = dac.get('ngay')
            if isinstance(dac_ngay, dict):
                gia = {sk: sv for sk, sv in gia.items()
                       if sk in dac_ngay or not _is_echo_key(sk, sv, known, echoes)}
                # KHOAN-E721 (GS E721, supersedes KHOAN-E631-B at this
                # point): a foreign verbatim field inside the plain day
                # dict is the same signal as the top-level one above;
                # _e721_decide_frame decides drop / keep / ask-back.
                if any(sk not in dac_ngay and _is_verbatim_copy_field(sk)
                       for sk, sv in gia.items()):
                    if ly_do is not None:
                        ly_do.append('foreign_verbatim')
                    DEM_THOI_GIAN['bo'] += 1
                    return None
                gia = {sk: sv for sk, sv in gia.items() if sk in dac_ngay or not _is_verbatim_copy_field(sk)}
            if not isinstance(dac_ngay, dict) or set(gia) != set(dac_ngay):
                DEM_THOI_GIAN['bo'] += 1
                return None
            sub: Dict[str, Any] = {}
            for sk, sv in gia.items():
                cho = dac_ngay.get(sk)
                if not isinstance(cho, list) or not isinstance(sv, str) or sv.strip().lower() not in [str(x) for x in cho]:
                    DEM_THOI_GIAN['bo'] += 1
                    return None
                sub[sk] = sv.strip().lower()
            out[khoa] = sub
            continue
        if khoa.endswith('nguyen_van'):
            # C1 (KHOAN-LUAT-0811-V4): a bare-number field value (the LLM
            # sometimes copies a date as ngay_nguyen_van=23, thang_nguyen_van=9).
            # Keep it only when its digits occur in the question as a digit
            # token, so the value is turn-local, never inherited. bool and
            # non-integral floats are not numbers here.
            if isinstance(gia, bool) or (isinstance(gia, float) and not gia.is_integer()):
                DEM_THOI_GIAN['bo'] += 1
                return None
            if isinstance(gia, (int, float)):
                _so = str(int(gia))
                if not re.search(r"(?<!\d)" + _so + r"(?!\d)", cau_chuan or ""):
                    DEM_THOI_GIAN['bo'] += 1
                    return None
                out[khoa] = int(gia)
                continue
            # C1 (KHOAN-NHOM-0811 nhom 1): the same bare number may arrive as a
            # digit string ("9"). _la_chuoi_con rejects a lone digit that follows
            # "/" as a code fragment ("23/9" -> thang "9" dropped, whole frame
            # lost), so a named-date field holding only digits takes the same
            # digit-token rule as the int form; other strings keep the
            # substring rule.
            if khoa in ('ngay_nguyen_van', 'thang_nguyen_van', 'nam_nguyen_van') \
                    and isinstance(gia, str) and gia.strip().isdigit():
                if not re.search(r"(?<!\d)" + gia.strip() + r"(?!\d)", cau_chuan or ""):
                    DEM_THOI_GIAN['bo'] += 1
                    return None
                out[khoa] = gia.strip()
                continue
            doan = _la_chuoi_con(gia, cau_chuan, cau_bo_dau)
            if doan is None and khoa == 'nguyen_van' and khung_goc:
                # KHOAN-E873 (GS E873): only the ROOT frame's whole period
                # phrase may be joined across a separating word; a sub-frame
                # (moc, tu/den, ngay) keeps the one-substring rule, so a
                # paraphrased moc cannot join across a word the asker used
                # ('start of month' across 'the' / 'last' must not read as
                # 'start of the / last month'). Day / count spans stay one
                # substring.
                doan = _joined_phrase_span(gia, cau_chuan, cau_bo_dau)
            if doan is None and khoa in ('gio_bat_dau_nguyen_van', 'gio_ket_thuc_nguyen_van'):
                # GS E447 L1: an hour span may anchor through a range
                # connector plus the other hour (the day-part word at the end
                # of the range covers both ends); the span itself still reads
                # its own day-part word, never the other end's (E442).
                kia = 'gio_ket_thuc_nguyen_van' if khoa == 'gio_bat_dau_nguyen_van' else 'gio_bat_dau_nguyen_van'
                doan = _neo_gio_noi_khoang(gia, cau_chuan, cau_bo_dau, tg.get(kia))
                if doan is None:
                    # GS E628: a bare single-digit hour anchors only with
                    # range context (inside the anchored period phrase or
                    # across a clean gap to the other hour).
                    doan = _anchor_bare_hour(gia, cau_chuan, cau_bo_dau, tg.get(kia), tg.get('nguyen_van'))
                if doan is None and isinstance(gia, str):
                    # SUA 2 A: the span itself may carry its range marker;
                    # strip it (same config source as _parse_gio) and
                    # anchor the bare hour instead.
                    try:
                        from . import kieu_thoi_gian as _kt_a
                        _got = _kt_a._bot_tu_noi_khoang(gia)
                    except Exception:
                        _got = ""
                    if _got and _got != _chuan(gia):
                        doan = _la_chuoi_con(_got, cau_chuan, cau_bo_dau)
                        if doan is None:
                            doan = _neo_gio_noi_khoang(_got, cau_chuan, cau_bo_dau, tg.get(kia))
            if khoa in ('gio_bat_dau_nguyen_van', 'gio_ket_thuc_nguyen_van'):
                # KHOAN-E972 (GS E973): an hour span whose unit / day-part
                # the model copied onto both ends of the question's one
                # compact hour range anchors against that range cluster;
                # it fills a span nothing else anchored, or replaces a
                # span that cannot read the cluster's shared non-morning
                # day-part. Every other span stays byte-identical.
                _kia_key = 'gio_ket_thuc_nguyen_van' if khoa == 'gio_bat_dau_nguyen_van' else 'gio_bat_dau_nguyen_van'
                _cand = _neo_khoang_gio(gia, cau_chuan, cau_bo_dau, tg.get(_kia_key))
                if _cand is not None and (doan is None or _span_thieu_buoi_khac(doan, _cand)):
                    doan = _cand
            if doan is None and kieu == 'ngay_ten' and khoang_endpoint \
                    and khoa in ('nguyen_van', 'thang_nguyen_van', 'ngay_nguyen_van', 'nam_nguyen_van'):
                # KHOAN-E863 C1: a composed endpoint (token + year) is kept
                # as its token, with the year carried to nam_nguyen_van. A
                # split quarter reads as the whole year (E856 V2), so it is
                # kept only when the khoang uses its true bound (Q1 as tu,
                # Q4 as den) - any other split quarter asks back.
                _split = _split_composed_endpoint(gia, cau_chuan, cau_bo_dau, other_text)
                if _split is not None and (len(_split) > 4 or _split[3] is None
                                           or (khoang_side == 'tu' and _split[3] == 1)
                                           or (khoang_side == 'den' and _split[3] == 4)):
                    out[khoa] = _split[0]
                    _split_year = _split[1]
                    continue
            if doan is not None and kieu == 'ngay_ten' and khoang_endpoint \
                    and khoa == 'nguyen_van' and 'nam_nguyen_van' not in tg:
                # KHOAN-E863 C1: a contiguous endpoint keeps its whole text
                # (it reads as the period), but a bare ngay_ten needs its
                # year field alongside the verbatim, so the year split off
                # the composed text still lands in nam_nguyen_van.
                _split = _split_composed_endpoint(gia, cau_chuan, cau_bo_dau, other_text)
                if _split is not None:
                    _split_year = _split[1]
            if kieu == 'khoang' and khoa in ('tu_nguyen_van', 'den_nguyen_van'):
                # KHOAN-E863 C1: a flat endpoint the span parser could not
                # read (quarter, Korean) is rebuilt as a ngay_ten subframe
                # from its split parts, validated the same way. A
                # contiguous quarter keeps its whole text (it reads as the
                # quarter); a split quarter reads as the whole year, so it
                # is kept only when the khoang uses its true bound (Q1 as
                # tu, Q4 as den) - any other split quarter asks back.
                _side = 'tu' if khoa == 'tu_nguyen_van' else 'den'
                if _side not in tg:
                    _split = _split_composed_endpoint(gia, cau_chuan, cau_bo_dau,
                                                      _khoang_dau.get('den' if _side == 'tu' else 'tu'))
                    if _split is not None:
                        _sub = None
                        if doan is not None and _split[3] is not None:
                            _sub = {'kieu': 'ngay_ten', 'nguyen_van': doan,
                                    'nam_nguyen_van': _split[1]}
                        elif doan is None and (len(_split) > 4 or _split[3] is None
                                              or (_side == 'tu' and _split[3] == 1)
                                              or (_side == 'den' and _split[3] == 4)):
                            _sub = {'kieu': 'ngay_ten', 'nguyen_van': _split[0]}
                            if _split[2] is not None:
                                _sub[_split[2]] = _split[0]
                            _sub['nam_nguyen_van'] = _split[1]
                        if _sub is not None:
                            _con = _kiem_thoi_gian(_sub, cau_chuan, cau_bo_dau, dm, None,
                                                   ly_do=ly_do, khung_goc=False)
                            if _con is not None:
                                out[_side] = _con
                                continue
            if doan is None:
                DEM_THOI_GIAN['bo'] += 1
                return None
            out[khoa] = doan
            continue
        cho = dac.get(khoa)
        if not isinstance(cho, list) or not isinstance(gia, str) or gia.strip().lower() not in [str(x) for x in cho]:
            DEM_THOI_GIAN['bo'] += 1
            return None
        out[khoa] = gia.strip().lower()
    # KHOAN-E863 C1: the year split off a composed endpoint lands in
    # nam_nguyen_van (only on ngay_ten, which owns that field).
    if _split_year is not None and kieu == 'ngay_ten' and 'nam_nguyen_van' not in out:
        out['nam_nguyen_van'] = _split_year
    # KHOAN-NGAY-TUAN (GS E472 #4): ngay_tuan only belongs to don_vi tuan;
    # on any other unit the field is dropped (logged), never guessed, and
    # the frame itself stays.
    if "ngay_tuan" in out and out.get("don_vi") != "tuan":
        logger.info("[HieuCau] bo ngay_tuan: don_vi %s khong phai tuan", out.get("don_vi"))
        del out["ngay_tuan"]
    # TON-CUOI-THANG: chot is the first OPTIONAL listed field — it is only
    # present when the question says the end of a month, so a frame without
    # it must not be dropped. ngay_tuan is optional the same way: it only
    # exists on tuan frames, so a frame without it must not be dropped.
    # Every other listed field stays required.
    if any(k not in out for k in dac_liet if k not in ("chot", "ngay_tuan")):
        DEM_THOI_GIAN['bo'] += 1
        return None
    if kieu != 'khong_co' and 'nguyen_van' not in out:
        # GS E105 (narrows E82): a verbatim-less trong_ngay frame is kept
        # only with a basis — the turn is a current-state question (owner
        # Q2), which the caller certifies from the ticket's own fields
        # (trang_thai: the frame carries no figure metric). The frame
        # must still declare today by position (ngay vi_tri=nay) with
        # both marks present, anchoring its period in its own fields.
        # A figure question with no period phrase has no basis: the
        # frame drops and the period ask-back runs (hard rule 6).
        _today_frame = (trang_thai and kieu == 'trong_ngay'
                        and (out.get('ngay') or {}).get('vi_tri') == 'nay'
                        and bool(out.get('bat_dau')) and bool(out.get('ket_thuc')))
        if not _today_frame:
            DEM_THOI_GIAN['bo'] += 1
            return None
    if kieu == 'ngay_ten' and not any(k in out for k in ('ngay_nguyen_van', 'thang_nguyen_van', 'nam_nguyen_van')):
        DEM_THOI_GIAN['bo'] += 1
        return None
    if kieu == 'ca' and 'ca_nguyen_van' not in out:
        DEM_THOI_GIAN['bo'] += 1
        return None
    if kieu == 'gan_day' and 'so_nguyen_van' not in out:
        DEM_THOI_GIAN['bo'] += 1
        return None
    if kieu == 'trong_ngay':
        if out.get('bat_dau') == 'gio' and 'gio_bat_dau_nguyen_van' not in out:
            DEM_THOI_GIAN['bo'] += 1
            return None
        if out.get('ket_thuc') == 'gio' and 'gio_ket_thuc_nguyen_van' not in out:
            DEM_THOI_GIAN['bo'] += 1
            return None
    if cum is not None and 'nguyen_van' in out:
        c, n = _chuan(cum), _chuan(out['nguyen_van'])
        if c and n and c not in n and n not in c:
            DEM_THOI_GIAN['khong_khop_cum'] += 1
            DEM_THOI_GIAN['bo'] += 1
            logger.info('[HieuCau] bo thoi_gian: nguyen_van khong khop cum_ky')
            return None
    if kieu == 'khoang' and not _e868_share_khoang_year(out, cau_chuan, cau_bo_dau, ly_do, dm):
        DEM_THOI_GIAN['bo'] += 1
        return None
    DEM_THOI_GIAN['giu'] += 1
    return out


_ENUM_KEYS = ("kieu", "bat_dau", "ket_thuc", "don_vi", "vi_tri", "ngay_tuan")


def _fold_enum(value: Any) -> Any:
    """Fold one enum value to its ontology key: strip accents, lower case. Only enum values are folded, never user text."""
    if not isinstance(value, str):
        return value
    return _bo_dau(value.strip().lower())


def _fold_frame_enums(frame: Any) -> Any:
    """Recursively fold enum values in a time frame; *_nguyen_van values are left untouched."""
    if isinstance(frame, dict):
        out: Dict[str, Any] = {}
        for key, val in frame.items():
            if key in _ENUM_KEYS:
                out[key] = _fold_enum(val)
            elif isinstance(val, dict):
                out[key] = _fold_frame_enums(val)
            else:
                out[key] = val
        return out
    return frame


def _has_stray_digits(frame: Any) -> bool:
    """True when a digit appears outside a *_nguyen_van value (design 3.2-R section 1, rule 5).
    Enum keys are ontology codes, never user text: their digits (ngay_tuan thu2..thu7) are part
    of the code, so they are exempt like the verbatim spans."""
    if isinstance(frame, dict):
        for key, val in frame.items():
            if key.endswith("nguyen_van") or key in _ENUM_KEYS:
                continue
            if isinstance(val, str) and any(c.isdigit() for c in val):
                return True
            if isinstance(val, dict) and _has_stray_digits(val):
                return True
            if not isinstance(val, (str, dict)) and val is not None:
                return True
        return False
    return True


def _check_time_frame(frame: Any, cau_chuan: str, cau_bo_dau: str, dm: dict, cum: Any = None,
                      trang_thai: bool = False, ly_do: Any = None) -> Optional[Dict[str, Any]]:
    """The one model time-frame check (frame tier and tier-1 time call): enum folding, the strict
    ontology check (echo keys dropped on the root frame), then no digit outside *_nguyen_van.
    None = reject the whole frame. trang_thai certifies a current-state
    turn (no figure metric on the frame) for the E105 verbatim waiver.
    ly_do, when a list is passed, collects the rejection reasons _kiem_thoi_gian
    reports (GS E502), plus a final 'rejected' marker on any rejection here."""
    if not isinstance(frame, dict):
        return None
    folded = _fold_frame_enums(frame)
    cleaned = _kiem_thoi_gian(folded, cau_chuan, cau_bo_dau, dm, cum, echo_ok=True,
                              trang_thai=trang_thai, ly_do=ly_do)
    if cleaned is None or _has_stray_digits(cleaned):
        if ly_do is not None:
            ly_do.append('rejected')
        # KHOAN-E721: the single drop / keep / ask-back decision for a
        # rejected frame. No inherited period is known on this tier, so
        # co_ky_ke_thua is False here; _kiem_khung re-decides with the
        # real value through _khong_ro_giu_lai when this returns None.
        _verdict, _frame = _e721_decide_frame(
            folded, ly_do, cum, False, cau_chuan, cau_bo_dau,
            dm.get('thoi_gian_kieu') if isinstance(dm, dict) else None,
            dm, trang_thai=trang_thai)
        if _verdict in ('giu', 'khong_ro'):
            return _frame
        return None
    return cleaned


def _cum_ca_co_so(texts) -> Any:
    """Numbered shift phrase in a sentence, or None. Found by sliding word
    windows (shortest first) over the shared shift detector: a window holding
    exactly one number in 1..4 that dau_hieu_ca.loai_ca itself calls a
    specific shift. No shift pattern is written here; the detector is the
    only oracle (round 3, class 9)."""
    try:
        from . import dau_hieu_ca as _dc
        from . import kieu_thoi_gian as _kt
    except Exception:
        return None
    for t in texts:
        words = [w for w in str(t).split() if w]
        for width in (1, 2, 3):
            for i in range(0, len(words) - width + 1):
                win = words[i:i + width]
                nums = [n for w in win for n in _kt._ints(w.strip(',.'))]
                if len(nums) != 1 or not 1 <= nums[0] <= 4:
                    continue
                phrase = ' '.join(win)
                if _dc.loai_ca(phrase) == _dc.CA_CU_THE:
                    return phrase
    return None


def _buoi_cua_cum(text: Any) -> Optional[str]:
    """'sang' / 'khac' / None: day-part a text names. Word lists come from
    config/thoi_gian_ghep.yaml through the shared loader: buoi_sang /
    buoi_khac via day_part_kind, am/pm markers via hau_to_gio /
    dau_buoi_truoc_gio / hau_to_buoi. No word list is written here."""
    try:
        from . import kieu_thoi_gian as _kt
    except Exception:
        return None
    try:
        part = _kt.day_part_kind(text)
    except Exception:
        part = None
    if part:
        return part
    try:
        cfg = _kt._cau_hinh_gio()
        t = _kt._van_ban(text)
    except Exception:
        return None
    if not t:
        return None
    am: List[str] = []
    pm: List[str] = []
    for key in ("hau", "truoc", "hau_buoi"):
        grp = cfg.get(key) or {}
        if isinstance(grp, dict):
            am += [str(x) for x in (grp.get("am") or []) if str(x).strip()]
            pm += [str(x) for x in (grp.get("pm") or []) if str(x).strip()]
    try:
        if _kt._tim_tu(t, am):
            return "sang"
        if _kt._tim_tu(t, pm):
            return "khac"
    except Exception:
        return None
    return None


def _hai_buoi_khac_nhau(raw: Any) -> bool:
    """GS E986 (ii) / E987 (a): True when a trong_ngay TICKET frame's own
    nguyen_van names two or more DIFFERENT day-parts (morning vs afternoon
    and the like): the day-part hours are not defined, so the turn must ask
    back instead of silently answering one merged period. Day-part words
    come from ontology khung.buoi_trong_ngay only (no literal here), keyed
    by canonical part; text and words are accent-folded so an unaccented
    ticket phrase matches the accented table. Only the ticket fields are
    read, never the user sentence. Two distinctions ride the ticket fields
    alone: a frame carrying clock-hour spans (gio start/end kind or a
    gio_*_nguyen_van span) is an explicit hour range, not two bare
    day-parts; and only trong_ngay is guarded -- a khoang frame is ONE
    range whose tu/den endpoints may name day-parts (GS E991), and a ca
    frame names shifts, not day-parts. Never raises."""
    try:
        if not isinstance(raw, dict) or raw.get("kieu") != "trong_ngay":
            return False
        if raw.get("bat_dau") == "gio" or raw.get("ket_thuc") == "gio":
            return False
        for key in ("gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van"):
            v = raw.get(key)
            if isinstance(v, str) and v.strip():
                return False
        nv = raw.get("nguyen_van")
        if not isinstance(nv, str) or not nv.strip():
            return False
        cfg = _khung_ontology().get("buoi_trong_ngay")
        if not isinstance(cfg, dict) or not cfg:
            return False
        from . import kieu_thoi_gian as _kt
        t = _bo_dau(_chuan(nv))
        found = set()
        for part, words in cfg.items():
            folded = [_bo_dau(_chuan(str(w))) for w in _chuoi_list(words)]
            if folded and _kt._tim_tu(t, folded):
                found.add(str(part))
        return len(found) >= 2
    except Exception:
        return False


def _trong_ngay_lech_buoi(cleaned: Dict[str, Any], cau_chuan: str, cau_bo_dau: str) -> bool:
    """True when a trong_ngay frame reads a bare hour range below 12 while
    its anchored span -- or the word touching that span in the sentence --
    names a non-morning day-part: the frame would silently read 07:00-09:00
    for an afternoon/evening range, so the turn must ask back. A morning
    day-part matches hours below 12; an hour that already carries its
    day-part (19:00) or is 12 or later is not bare. Only the anchored span
    and its immediate neighbours are read, never the whole sentence (E312)."""
    try:
        from . import kieu_thoi_gian as _kt
    except Exception:
        return False
    if cleaned.get('bat_dau') != 'gio' or cleaned.get('ket_thuc') != 'gio':
        return False
    for key in ('gio_bat_dau_nguyen_van', 'gio_ket_thuc_nguyen_van'):
        gio = _kt._parse_gio(cleaned.get(key))
        if gio is None:
            return False
        if int(gio[:2]) >= 12:
            return False
        if _buoi_cua_cum(cleaned.get(key)) is not None:
            return False
    span = cleaned.get('nguyen_van')
    if not isinstance(span, str) or not span.strip():
        return False
    if _buoi_cua_cum(span) == 'khac':
        return True
    if _buoi_cua_cum(span) == 'sang':
        return False
    try:
        neo = _neo(span, cau_chuan, cau_bo_dau)
    except Exception:
        neo = None
    if neo is None:
        return False
    g = _chuan(span)
    for start, end in neo.vi_tri:
        for cau in (cau_chuan, cau_bo_dau):
            if cau[start:end] != g and _bo_dau(cau[start:end]) != _bo_dau(g):
                continue
            truoc = cau[:start].split()
            sau = cau[end:].split()
            ke = ([truoc[-1]] if truoc else []) + ([sau[0]] if sau else [])
            for w in ke:
                if _buoi_cua_cum(w) == 'khac':
                    return True
    return False


def _chuan_hoa_khung_that(cleaned: Dict[str, Any], cau_chuan: str, cau_bo_dau: str) -> Dict[str, Any]:
    """3.2-R v4 round 2: reconcile a cleaned tier-1 frame with the ORIGINAL
    sentence (this checker is the only tier that ever sees it). Three shapes
    a real LLM produces that the frame alone cannot settle:
    - an empty frame (khong_ro / khong_co) stays empty (ask back); the
      sentence is never re-read for a deterministic frame (E158).
    - a calendar-day frame whose position disagrees with the relative-day
      word in the sentence -> the word in the sentence decides.
    - a calendar-day frame although the sentence names a day-part -> an
      intraday frame for the morning part, an ask-back for any other part;
      and a relative position with no day anchor anywhere -> invented
      frame, downgraded to khong_ro. Never raises."""
    try:
        from . import kieu_thoi_gian as _kt
        texts = [t for t in (cau_chuan, cau_bo_dau) if t]
        kieu = cleaned.get('kieu')
        # The fallback covers an EMPTY verdict: khong_co, or khong_ro with
        # no phrase kept (the bare {"kieu": "khong_ro"} shape the real model
        # returns). A khong_ro that still carries its phrase is the model's
        # explicit cannot-classify verdict on that phrase and stays an
        # ask-back (3.2-R-c contract, test_32r_c e2e no-window case).
        if kieu == 'khong_co' or (kieu == 'khong_ro' and 'nguyen_van' not in cleaned):
            return cleaned
        if kieu == 'trong_ngay':
            # Vong SUA 1: a bare hour range below 12 whose anchored span
            # (or its touching word) names a non-morning day-part would
            # silently read as a morning range; ask back instead. The
            # hours themselves are never re-read (+12 is round SUA 2).
            return {'kieu': 'khong_ro'} if _trong_ngay_lech_buoi(cleaned, cau_chuan, cau_bo_dau) else cleaned
        if kieu != 'ky_lich' or cleaned.get('don_vi') != 'ngay':
            return cleaned
        rel = None
        for t in texts:
            rel = _kt.relative_day_position(t)
            if rel:
                break
        if rel is None:
            rel = _kt.relative_day_position(cleaned.get('nguyen_van'))
        part = None
        for t in texts:
            part = _kt.day_part_kind(t)
            if part:
                break
        # Class 9 (round 3): the sentence carries shift or clock evidence
        # the calendar-day frame dropped, so the frame is poorer than the
        # sentence and must not answer the whole day silently. Shift signs
        # come from the shared detector (dau_hieu_ca, the B70a / 3.2-R-c
        # source): a numbered shift resolves onto the shift path, anything
        # else shift-like asks back. A certain clock range resolves to that
        # range; a lone clock time asks back.
        shift_kind = None
        try:
            from . import dau_hieu_ca as _dc
            for t in texts:
                shift_kind = _dc.loai_ca(t)
                if shift_kind:
                    break
        except Exception:
            shift_kind = None
        if shift_kind is not None:
            phrase = _cum_ca_co_so(texts) if shift_kind == _dc.CA_CU_THE else None
            if phrase:
                vt = rel or cleaned.get('vi_tri') or 'nay'
                return {'kieu': 'ca', 'nguyen_van': phrase, 'ca_nguyen_van': phrase,
                        'ngay': {'vi_tri': vt}}
            return {'kieu': 'khong_ro'}
        for t in texts:
            rng = _kt.hour_range_in_text(t)
            if rng is not None:
                return rng
        if _kt.has_clock_hour(texts):
            return {'kieu': 'khong_ro'}
        try:
            from . import dau_hieu_ca as _dc2
            if any(_dc2.co_khung_gio(t) for t in texts):
                return {'kieu': 'khong_ro'}
        except Exception:
            pass
        if part == 'sang':
            vt = rel or cleaned.get('vi_tri') or 'nay'
            return {'kieu': 'trong_ngay', 'nguyen_van': cleaned.get('nguyen_van'),
                    'ngay': {'vi_tri': vt}, 'bat_dau': 'dau_ca',
                    'ket_thuc': 'bay_gio' if vt == 'nay' else 'het_ca'}
        if part == 'khac':
            return {'kieu': 'khong_ro'}
        if rel is not None:
            out = dict(cleaned)
            out['vi_tri'] = rel
            return out
        if cleaned.get('vi_tri') in ('nay', 'truoc', 'truoc_nua') and not _kt.has_day_anchor(cleaned):
            return {'kieu': 'khong_ro'}
        return cleaned
    except Exception:
        return cleaned


def kiem_khung_thoi_gian(obj: Any, cau: Any) -> Dict[str, Any]:
    """3.2-R tier-1 output check (contract C1): a model time frame -> a cleaned frame, always a dict. Accepts a bare frame or a {"thoi_gian": frame} wrapper. Any bad input, unknown kind or enum value, non-substring *_nguyen_van, stray digit outside *_nguyen_van, or invented field -> {"kieu": "khong_ro"}. Never raises."""
    try:
        if isinstance(obj, (str, bytes)):
            try:
                obj = json.loads(obj)
            except (ValueError, TypeError):
                return {"kieu": "khong_ro"}
        if not isinstance(obj, dict):
            return {"kieu": "khong_ro"}
        frame = obj.get("thoi_gian") if isinstance(obj.get("thoi_gian"), dict) else obj
        if not isinstance(frame, dict):
            return {"kieu": "khong_ro"}
        _dat_cau_hoa(cau)
        cau_chuan = _chuan(cau if isinstance(cau, str) else "")
        cau_bo_dau = _bo_dau(cau_chuan)
        # Any rejected model frame (stray digit, non-verbatim *_nguyen_van such
        # as a paraphrased 'start of month' or a translated phrase, unknown
        # value, empty khong_ro/khong_co) is dropped as a whole and replaced by
        # the deterministic fallback read from the original sentence only;
        # nothing of the rejected frame is kept. No certain phrase -> ask back.
        rejected = {"kieu": "khong_co" if frame.get("kieu") == "khong_co" else "khong_ro"}
        dm = _khung_ontology()
        bang = dm.get("thoi_gian_kieu") if isinstance(dm, dict) else None
        if not isinstance(bang, dict) or not bang:
            return {"kieu": "khong_ro"}
        cleaned = _check_time_frame(frame, cau_chuan, cau_bo_dau, {"thoi_gian_kieu": bang})
        if cleaned is None:
            return _chuan_hoa_khung_that(rejected, cau_chuan, cau_bo_dau)
        return _chuan_hoa_khung_that(cleaned, cau_chuan, cau_bo_dau)
    except Exception:
        logger.exception("[HieuCau] loi khi kiem khung thoi_gian -> khong_ro")
        return {"kieu": "khong_ro"}


def kiem_khung(obj: Any, cau: Any, ctx: Optional[dict] = None, khung_truoc: Optional[dict] = None
               ) -> Optional[Dict[str, Any]]:
    """JSON tool_select CO object con "khung" -> khung da lam sach (dang ket qua kiem_yeu_cau + doi_tuong, pham_vi,
    hien_thi, chua_hieu, sap_xep, lenh_nguong), hoac None (khong co khung / loai_cau sai / JSON hong). Khong bao gio
    nem loi. loai_cau doc tu cap tren (dang moi, PR-SCHEMA) hoac tu khung.loai_cau (dang cu); loai_cau moi con nhan
    khai_bao / lenh_nguong / gop_y, hoi_lai khong co khung nen tra None. kiem_yeu_cau van tu choi.

    khung_truoc: khung da kiem cua cau truoc (pham_vi khong nguyen van chi giu khi khung_truoc co dung no)."""
    try:
        # SCHEMA-TONG-0611: tickets are converted to the legacy shape ONCE,
        # at the caller (tool_selector.goi_tool_select); this checker only
        # validates the legacy shape (M3G-DIEU-PHOI-2, REVIEW-GS-1 item 8).
        return _kiem_khung(obj, cau, ctx if isinstance(ctx, dict) else {}, khung_truoc)
    except Exception:
        logger.exception("[HieuCau] loi khi kiem khung -> bo khung")
        return None


# ------------------------------------------------------------------ MUSE-51-G2: factories in the frame
# Design 5.1 section 3.4: nha_may_nguyen_van may be a string or a list of strings; each element must be
# a substring of the sentence (the same rule _kiem applies) and is then resolved deterministically: a
# headquarters name of B (hq ten_vi / ten_en / ten_ko, read through node_filters.headquarters) yields the B
# headquarters code; any other element goes through thuc_the.nha_may_trong_cau and
# factory_registry.api_code. An element that resolves to no code is dropped from nha_may and reported
# in chua_hieu as a doi_tuong item. No headquarters name is ever written in code.
def _nha_may_khung(raw: Any, cau_chuan: str, cau_bo_dau: str) -> Optional[Tuple[List[str], List[dict], List[str]]]:
    """Resolve nha_may_nguyen_van -> (api codes, chua_hieu items, verbatim elements), or None.

    None when the field is absent or holds no string element at all. Codes keep first-appearance
    order with duplicates dropped; verbatim elements are the actual sentence substrings.
    """
    if isinstance(raw, str):
        elements = [raw]
    elif isinstance(raw, list):
        elements = [x for x in raw if isinstance(x, str)]
    else:
        return None
    if not elements:
        return None
    from app.planner import node_filters as _nf_hq

    code_hq, names_hq = _nf_hq.headquarters()
    codes: List[str] = []
    chua: List[dict] = []
    verbatim: List[str] = []
    for el in elements:
        nv = _la_chuoi_con(el, cau_chuan, cau_bo_dau)
        if nv is None:
            continue
        verbatim.append(nv)
        if code_hq and _nf_hq.is_headquarters_name(nv, names_hq):
            found = [code_hq]
        else:
            found = []
            try:
                from .factory_registry import api_code
                from .thuc_the import nha_may_trong_cau

                for ma in nha_may_trong_cau(nv).get("ma") or []:
                    c = api_code(str(ma))
                    if c:
                        found.append(c)
            except Exception:
                logger.exception("[HieuCau] could not resolve factory element %r", nv)
                found = []
        if found:
            for c in found:
                if c not in codes:
                    codes.append(c)
        else:
            chua.append({"nguyen_van": nv, "loai": "doi_tuong"})
    return codes, chua, verbatim


def _scope_follow_up(out: Dict[str, Any], ctx: Any) -> bool:
    """1B-G6b-r (GS-QUYET E30): a turn continues the previous scope without the LLM's
    tham_chieu_cau_truoc flag when (a) its tool reads the same entity as the latest data
    turn (ctx last_entity) and (c) its frame names no metric and no object of its own.
    (b), a key the question states itself, is decided per key in _pham_vi / _hien_thi,
    where a stated key always wins over the inherited one. Structural fields only."""
    if not isinstance(ctx, dict) or not ctx.get("last_entity"):
        return False
    tool = out.get("tool")
    if not isinstance(tool, str) or not tool:
        return False
    if out.get("chi_so") or out.get("doi_tuong"):
        return False
    try:
        from .tool_selector import tools
        entity = next((t.get("entity") for t in tools() if t.get("name") == tool), None)
    except Exception:  # noqa: BLE001 - no tool catalogue -> not a follow-up
        return False
    return bool(entity) and entity == ctx.get("last_entity")


def _fold_word(value: Any) -> str:
    """GS E131: fold via the domain model normalizer (ten_chuan with
    diacritics stripped), not a pipeline built in this file."""
    return ten_chuan(str(value or ""), strip_diacritics=True)


def _object_type_phrases(loai: str) -> List[tuple]:
    """GS E118: the surface names of a frame object type, from config only:
    ontology khung.doi_tuong_loai maps the frame kind to a domain-model
    type, whose names (vi / en / ko) live in mo_hinh_mien ten_loai. The
    frame kind itself and the domain type name are phrases too. Returned
    as folded token tuples, longest first."""
    phrases = set()
    kind = _fold_word(loai)
    if kind:
        phrases.add(tuple(kind.split()))
    try:
        from app.dw.mo_hinh_mien import nap_b
        model = nap_b() or {}
    except Exception:  # noqa: BLE001 - no domain model -> kind word only
        model = {}
    mapping = _khung_ontology().get("doi_tuong_loai")
    target = mapping.get(loai) if isinstance(mapping, dict) else None
    types = [target] if isinstance(target, str) and target else []
    kg = model.get("kg") if isinstance(model, dict) else None
    kg_names = kg.get("ten_loai_kg") if isinstance(kg, dict) else None
    if types and isinstance(kg_names, dict) and kg_names.get(types[0]):
        types.append(kg_names[types[0]])
    ten_loai = model.get("ten_loai") if isinstance(model, dict) else None
    for type_name in types:
        folded = _fold_word(str(type_name).replace("_", " "))
        if folded:
            phrases.add(tuple(folded.split()))
        names = ten_loai.get(type_name) if isinstance(ten_loai, dict) else None
        if isinstance(names, dict):
            for words in names.values():
                for word in _chuoi_list(words):
                    folded_word = _fold_word(word)
                    if folded_word:
                        phrases.add(tuple(folded_word.split()))
    return sorted(phrases, key=len, reverse=True)


def _reference_words() -> set:
    """GS E118: determiner / count words per language, read from ontology
    khung.object_reference_words (config, never hardcoded in code)."""
    cfg = _khung_ontology().get("object_reference_words")
    out = set()
    if isinstance(cfg, dict):
        for words in cfg.values():
            for word in _chuoi_list(words):
                folded = _fold_word(word)
                if folded:
                    out.add(folded)
    return out


def _is_generic_object(item: Any) -> bool:
    """GS E118: a frame object phrase that names NO specific object: every
    token belongs to a type name for the item's own loai (from config) or
    is a determiner / count word (from config, or a bare number). Any
    other token is a proper name, so the phrase keeps the old path (the
    resolver can suggest a near name or the turn asks back)."""
    if not isinstance(item, dict):
        return False
    loai = str(item.get("loai") or "").strip().lower()
    tokens = tuple(_fold_word(item.get("nguyen_van")).split())
    if not loai or not tokens:
        return False
    phrases = _object_type_phrases(loai)
    refs = _reference_words()
    idx = 0
    saw_type = False
    while idx < len(tokens):
        hit = next((p for p in phrases if tokens[idx:idx + len(p)] == p), None)
        if hit:
            saw_type = True
            idx += len(hit)
        elif tokens[idx] in refs or tokens[idx].isdigit():
            idx += 1
        else:
            return False
    return saw_type


def _fill_objects_from_data_topic(out: Dict[str, Any], ctx: Any) -> None:
    """GS E117 + E118: a follow-up turn inherits the object phrases of the
    session's latest DATA topic (ctx data_topic, kept separately by
    context_manager so chat / catalogue / feedback turns never overwrite
    it) into each of its EMPTY object slots. A slot is empty when the
    frame names no object at all (E117), or when a phrase is generic for
    its type — only a type name plus determiner / count words, naming no
    specific object (E118) — and the topic holds an object OF THE SAME
    TYPE. The fill happens only when the turn's tool reads the topic's
    entity: a topic switch (the model picked another tool) carries no old
    object over. A phrase carrying a proper name is kept unchanged. The
    phrases are the topic turn's own validated frame items, copied
    unchanged; the planner resolves them exactly as if the model had
    named them."""
    if not isinstance(ctx, dict):
        return
    topic = ctx.get("data_topic")
    if not isinstance(topic, dict):
        return
    items = topic.get("doi_tuong")
    if not isinstance(items, list) or not items:
        return
    tool = out.get("tool")
    if not isinstance(tool, str) or not tool:
        return
    try:
        from .tool_selector import tool_by_name
        t = tool_by_name(tool)
    except Exception:  # noqa: BLE001 - no tool catalogue -> no fill
        return
    entity = t.get("entity") if isinstance(t, dict) else None
    if not entity or entity != topic.get("last_entity"):
        return
    clean = [{"nguyen_van": str(i["nguyen_van"]), "loai": str(i["loai"])}
             for i in items
             if isinstance(i, dict) and str(i.get("nguyen_van") or "").strip()
             and str(i.get("loai") or "").strip()]
    if not clean:
        return
    current = out.get("doi_tuong")
    if not isinstance(current, list) or not current:
        out["doi_tuong"] = clean[:_DOI_TUONG_TOI_DA]
        return
    filled: List[dict] = []
    changed = False
    for item in current:
        loai = str(item.get("loai") or "").strip().lower() if isinstance(item, dict) else ""
        same_type = [c for c in clean if c["loai"].strip().lower() == loai] if loai else []
        if same_type and _is_generic_object(item):
            for candidate in same_type:
                if candidate not in filled:
                    filled.append(candidate)
            changed = True
        else:
            filled.append(item)
    if changed:
        out["doi_tuong"] = filled[:_DOI_TUONG_TOI_DA]


def _object_only_clarify(obj: Any, frame: Any) -> bool:
    """GS E123: a clarify ticket that is the data shape in disguise: it
    follows up the previous turn, names a valid tool (kept exactly as the
    model chose it) and reports the object as its ONLY missing item. Such
    a ticket is equivalent to the same ticket filed as data with an empty
    object slot, which the data-topic fill completes; any other clarify
    keeps the ask-back. The missing list read here is the legacy one
    ticket_adapter built from the ticket's missing list, so an extra
    missing factory / topic shows up here and blocks the equivalence."""
    if not isinstance(frame, dict) or frame.get("tham_chieu_cau_truoc") is not True:
        return False
    missing = obj.get("missing") if isinstance(obj, dict) else None
    if not isinstance(missing, list) or [str(m).strip() for m in missing] != ["doi_tuong"]:
        return False
    tool = obj.get("tool")
    if not isinstance(tool, str) or not tool.strip():
        return False
    try:
        from .tool_selector import tool_by_name

        return tool_by_name(tool) is not None
    except Exception:  # noqa: BLE001 - no tool catalogue -> no equivalence
        return False



def _drop_generic_object_args(obj: Dict[str, Any], generic: List[Any]) -> None:
    """Drop every obj arg whose value is one of the generic phrases: the
    adapter derived those args from the phrases themselves, so keeping
    one would let a later step run with the phrase as a code, or treat
    the object as identified. Args holding any other value stay."""
    args = obj.get("args")
    if not isinstance(args, dict):
        return
    phrases = {_fold_word(item.get("nguyen_van")) for item in generic if isinstance(item, dict)}
    for key in [k for k, v in args.items() if isinstance(v, str) and _fold_word(v) in phrases]:
        del args[key]


def _ask_back_for_generic_object(obj: Any, frame: Dict[str, Any]) -> bool:
    """GS E136: a data ticket whose object slot still holds only a generic
    phrase after the data-topic fill (E117/E118) names no object at all:
    the phrase is just a type name plus determiner / count words from
    config (_is_generic_object), and the topic held no same-type object
    to fill it with. The ticket is rewritten in place as an ask-back
    missing the object (loai_cau hoi_lai, missing [doi_tuong]) — the
    shape _kiem_khung already returns no frame for, so the existing
    clarify path decides the plan and the shared answer source builds
    the question. A phrase with a proper name is not generic and keeps
    the old path; a filled phrase is no longer generic either. Only the
    new ticket shape (top-level loai_cau) is rewritten; the legacy frame
    shape keeps its contract. The ticket's own args lose every value the
    adapter derived from a generic phrase (an equipment / line / model
    arg holding the phrase itself), so no downstream step can run with
    the phrase as a code; the frame keeps the phrase, which is what the
    ask-back names. Returns True when the ticket was rewritten."""
    if not isinstance(obj, dict) or not isinstance(frame, dict):
        return False
    if str(obj.get("loai_cau") or "").strip().lower() != "du_lieu":
        return False
    items = frame.get("doi_tuong")
    if not isinstance(items, list):
        return False
    generic = [item for item in items if _is_generic_object(item)]
    if not generic:
        return False
    obj["loai_cau"] = "hoi_lai"
    obj["missing"] = ["doi_tuong"]
    _drop_generic_object_args(obj, generic)
    return True


def _keep_ask_back_for_generic_object(obj: Any, frame: Any) -> bool:
    """GS E136 (V2): an ask-back ticket that reports the object missing
    (missing holds doi_tuong) but still carries a generic object phrase
    (_is_generic_object) must keep its ask-back: the phrase names no
    object, so it must not count as having one at any later step. The
    adapter has already turned the phrase into an object arg (an
    equipment / line / model arg holding the phrase itself), and the
    validator counts the frame phrase itself as a named object: either
    one makes the validator treat the object as identified, drop the
    missing entry and upgrade the plan to data (the same ticket with an
    empty object slot keeps the ask-back). So the generic items are
    removed from the ticket's frame — from here on the ticket is exactly
    the empty-object ticket — the derived args are dropped (the V1 rule,
    shared through _drop_generic_object_args), and the missing entry is
    kept exactly as the ticket carries it (V3): translating it to the
    chosen tool's requires_one keys would make the validator's clarify
    branch treat the slot as already decidable and upgrade the plan to
    data, while a ticket that was empty from the start keeps doi_tuong
    and stays an ask-back. Only the paths that cannot fill
    the slot call this: a same-type data topic filling the slot through
    the object-only-clarify path in _kiem_khung (E117/E118) never sees
    it. A phrase with a proper name is not generic and keeps the old
    path. Returns True when a generic phrase was found."""
    if not isinstance(obj, dict) or not isinstance(frame, dict):
        return False
    if str(obj.get("loai_cau") or "").strip().lower() != "hoi_lai":
        return False
    missing = obj.get("missing")
    if not isinstance(missing, list) or "doi_tuong" not in [str(m).strip() for m in missing]:
        return False
    items = frame.get("doi_tuong")
    if not isinstance(items, list):
        return False
    generic = [item for item in items if _is_generic_object(item)]
    if not generic:
        return False
    _drop_generic_object_args(obj, generic)
    kept = [item for item in items if item not in generic]
    if kept:
        frame["doi_tuong"] = kept
    else:
        del frame["doi_tuong"]
    return True


def _span_is_own_words(span: Any, cau_chuan: str, cau_bo_dau: str) -> bool:
    """True when every word of an hour span is the question's own word:
    each word anchors (word boundary, as _neo does; a bare digit matches
    a digit token, as _khop_tu_gio does), in order. The words need not
    form one substring: en3 '2 in the afternoon' is joined by 'and',
    which is not a range connector, so the range as a whole never
    anchors — yet all its words are real. A span carrying a word that
    appears nowhere ('zq 14h') is fabricated and fails. No new word
    list, no regex of its own: only the shared word matcher. The check
    returns a boolean only, so both normalised copies are tried without
    mapping positions back."""
    if not isinstance(span, str):
        return False
    words = _chuan(span).split()
    if not words:
        return False
    for cau, ws in ((cau_chuan, words), (cau_bo_dau, [_bo_dau(w) for w in words])):
        pos = 0
        ok = True
        for w in ws:
            hits = _khop_tu_gio(w, cau)
            nxt = next((m for m in hits if m.start() >= pos), None)
            if nxt is None:
                ok = False
                break
            pos = nxt.end()
        if ok:
            return True
    return False



def _is_hour_range(frame: Any) -> bool:
    """True when the frame states an hour range: kind trong_ngay with
    both ends hour spans (bat_dau and ket_thuc are 'gio'). Read from
    the frame's kind/fields only (state, E312): no sentence read, no
    regex. A one-ended hour span (the other end is a shift start or
    'now') is not an hour range, and neither is any other kind. A day
    anchor ('ngay') does not disqualify it: the adapter normalises a
    top-level vi_tri into a 'ngay' sub-frame, so the kept SUA 3 frames
    carry one too."""
    if not isinstance(frame, dict):
        return False
    if frame.get("kieu") != "trong_ngay":
        return False
    return frame.get("bat_dau") == "gio" and frame.get("ket_thuc") == "gio"


def _e721_truong_cho(kieu: Any, bang: Any) -> Set[str]:
    """Allowed fields of one time kind: listed fields + sub-frames + allowed verbatim fields (the same set _kiem_thoi_gian uses)."""
    if not isinstance(bang, dict) or not isinstance(kieu, str):
        return set()
    dac = bang.get(kieu) if isinstance(bang.get(kieu), dict) else {}
    dac_liet = {k for k in dac if k not in ('nguyen_van_cho_phep', 'khung_con', 'examples')}
    nv_cho = dac.get('nguyen_van_cho_phep')
    nv_cho = set(nv_cho) if isinstance(nv_cho, list) else {'nguyen_van'}
    return set(dac_liet) | set(_TG_CON.get(kieu, ())) | nv_cho


def _e721_strip_verbatim(frame: Any, bang: Any) -> Tuple[Any, bool]:
    """Copy of frame without foreign *_nguyen_van fields (top level, the plain day dict, and kind sub-frames). Returns (stripped, dropped_any)."""
    if not isinstance(frame, dict):
        return frame, False
    kieu = frame.get('kieu')
    cho = _e721_truong_cho(kieu, bang)
    out: Dict[str, Any] = {}
    dropped = False
    for khoa, gia in frame.items():
        if khoa != 'kieu' and khoa not in cho and _is_verbatim_copy_field(khoa):
            dropped = True
            continue
        if khoa == 'ngay' and isinstance(gia, dict) and 'kieu' not in gia:
            dac = bang.get(kieu) if isinstance(bang, dict) and isinstance(bang.get(kieu), dict) else {}
            dac_ngay = dac.get('ngay') if isinstance(dac, dict) else None
            if isinstance(dac_ngay, dict):
                sub = {sk: sv for sk, sv in gia.items()
                       if sk in dac_ngay or not _is_verbatim_copy_field(sk)}
                if len(sub) != len(gia):
                    dropped = True
                out[khoa] = sub
                continue
        if isinstance(gia, dict) and 'kieu' in gia:
            sub2, d2 = _e721_strip_verbatim(gia, bang)
            dropped = dropped or d2
            out[khoa] = sub2
            continue
        out[khoa] = gia
    return out, dropped


def _e721_anchored_phrase(frame: Any, cum: Any, cau_chuan: str, cau_bo_dau: str) -> Optional[str]:
    """The period phrase the sentence itself contains: the checked cum phrase first, else the frame's own nguyen_van. None when neither anchors."""
    if isinstance(cum, str) and cum.strip():
        doan = _la_chuoi_con(cum, cau_chuan, cau_bo_dau)
        if doan is not None:
            return doan
    nv = frame.get('nguyen_van') if isinstance(frame, dict) else None
    if isinstance(nv, str) and nv.strip():
        doan = _la_chuoi_con(nv, cau_chuan, cau_bo_dau)
        if doan is None:
            doan = _joined_phrase_span(nv, cau_chuan, cau_bo_dau)
        if doan is not None:
            return doan
    return None


def _e721_has_ngay_ten_subframe(frame: Any) -> bool:
    """True when any sub-frame (not the frame itself) is a named date."""
    if not isinstance(frame, dict):
        return False
    for gia in frame.values():
        if isinstance(gia, dict):
            if gia.get('kieu') == 'ngay_ten':
                return True
            if _e721_has_ngay_ten_subframe(gia):
                return True
    return False



def _e721_decide_frame(frame: Any, ly_do: Any = None, cum: Any = None,
                       co_ky_ke_thua: bool = False, cau_chuan: str = '', cau_bo_dau: str = '',
                       bang: Any = None, dm: Any = None, trang_thai: bool = False) -> Tuple[str, Optional[Dict[str, Any]]]:
    """KHOAN-E721 (GS E721): the ONE drop / keep / ask-back decision for a rejected time frame. It supersedes SUA-V3 (drop-field keep-frame) and KHOAN-E631-B (reject the whole frame) at this point. No sentence is read here except through the shared span checks (_la_chuoi_con / _span_is_own_words); the decision reads the frame's own fields and the rejection reasons only.

    Law (GS E721, as stated in the ticket): never silently widen a period beyond what the asker said.
    - 'giu': a foreign verbatim field (*_nguyen_van from another kind) is dropped and the remaining frame kept, but only when the remaining fields still validate at the same detail (no kind reads such a span as a period value, so dropping it cannot widen the period).
    - 'khong_ro': the frame cannot be kept at its stated detail and dropping the bad field would widen it (a lost day -> the whole month, a lost hour -> the whole day), or a named date cannot be resolved at all: ask back, carrying the anchored period phrase when one exists.
    - 'bo': the frame drops and the deterministic text period may answer (an invented non-time field, a fabricated phrase with nothing anchored, any other rejected frame).
    """
    if not isinstance(frame, dict) or not isinstance(bang, dict):
        return ('bo', None)
    kieu = frame.get('kieu')
    if not isinstance(kieu, str) or kieu not in bang or kieu == 'khong_co':
        return ('bo', None)
    _ly = [x for x in (ly_do or []) if x != 'rejected']
    # (1) KHOAN-E631-A (GS E541 Q1): a rejection for an invented non-time field is not the frame's own failure: drop.
    if 'foreign_other' in _ly:
        return ('bo', None)
    # (2) Drop foreign verbatim fields and keep the frame when the rest still validates at the same detail.
    if _ly and all(x == 'foreign_verbatim' for x in _ly):
        _stripped, _dropped = _e721_strip_verbatim(frame, bang)
        if _dropped:
            _dm = dm if isinstance(dm, dict) and dm.get('thoi_gian_kieu') else {'thoi_gian_kieu': bang}
            _retry = _kiem_thoi_gian(_stripped, cau_chuan, cau_bo_dau, _dm, cum, echo_ok=True,
                                      trang_thai=trang_thai, ly_do=None)
            if _retry is not None and not _has_stray_digits(_retry):
                return ('giu', _retry)

    # (2b) Tier-1 design 3.2 rule 5, untouched by E721: invented absolute dates
    # (from / to / tu_ngay / den_ngay from the LLM) drop the frame. _kiem
    # rejects such a frame before any field check, so without this rule a
    # named-date frame would fall through to (3) and ask back for a date its
    # own fields already resolve. The E610 ask-back in (5) still applies
    # when a previous period could be inherited, so this only fires without one.
    if {'from', 'to', 'tu_ngay', 'den_ngay'} & set(frame) and not co_ky_ke_thua:
        return ('bo', None)

    # (3) A named date that cannot be resolved asks back in every case, with or without an inherited period.
    if kieu == 'ngay_ten':
        _doan = _e721_anchored_phrase(frame, cum, cau_chuan, cau_bo_dau)
        if _doan is not None:
            return ('khong_ro', {'kieu': 'khong_ro', 'nguyen_van': _doan})
        return ('khong_ro', {'kieu': 'khong_ro'})
    # (4) A named-date sub-frame carried as a time-value field: dropping it would widen to the enclosing period.
    if _e721_has_ngay_ten_subframe(frame) and 'foreign_time_value' in _ly:
        _doan = _e721_anchored_phrase(frame, cum, cau_chuan, cau_bo_dau)
        if _doan is not None:
            return ('khong_ro', {'kieu': 'khong_ro', 'nguyen_van': _doan})
        return ('khong_ro', {'kieu': 'khong_ro'})
    # (5) KHOAN-E312-KHONG-RO-CUM-KY (GS E610): a rejected calendar / named-date frame carrying invented absolute dates asks back with its already-checked period phrase, but only when a previous period could be inherited.
    if (kieu in ('ky_lich', 'ngay_ten')
            and {'from', 'to', 'tu_ngay', 'den_ngay'} & set(frame)
            and co_ky_ke_thua):
        if isinstance(cum, str) and cum.strip():
            _doan = _la_chuoi_con(cum, cau_chuan, cau_bo_dau)
            if _doan is not None:
                return ('khong_ro', {'kieu': 'khong_ro', 'nguyen_van': _doan})
        return ('bo', None)
    # (5b) KHOAN-E312-KHONG-RO-CUM-KY-V3 (GS E610): the same ask-back for the real rejected 'now' frame.
    if (kieu == 'trong_ngay'
            and not frame.get('bat_dau')
            and frame.get('ket_thuc') == 'bay_gio'
            and not ({'from', 'to', 'tu_ngay', 'den_ngay'} & set(frame))
            and co_ky_ke_thua):
        if isinstance(cum, str) and cum.strip():
            _doan = _la_chuoi_con(cum, cau_chuan, cau_bo_dau)
            if _doan is not None:
                return ('khong_ro', {'kieu': 'khong_ro', 'nguyen_van': _doan})
        return ('bo', None)

    # (6) E721: a lost hour would widen to the whole day, so an intraday frame with a bad hour span asks back when its period phrase anchors; a fabricated phrase with nothing anchored still drops.
    if kieu == 'trong_ngay' and (frame.get('bat_dau') == 'gio' or frame.get('ket_thuc') == 'gio'):
        _bad_hour = any(isinstance(frame.get(_k), str) and frame.get(_k).strip()
                        and not _span_is_own_words(frame.get(_k), cau_chuan, cau_bo_dau)
                        for _k in ('gio_bat_dau_nguyen_van', 'gio_ket_thuc_nguyen_van'))
        if _bad_hour:
            _doan = _e721_anchored_phrase(frame, cum, cau_chuan, cau_bo_dau)
            if _doan is not None:
                return ('khong_ro', {'kieu': 'khong_ro', 'nguyen_van': _doan})
            return ('bo', None)
    # (7) KHOAN-K6-C1 (GS E541 Q1): only a stated hour range keeps its ask-back; any other rejected frame drops.
    if not _is_hour_range(frame):
        return ('bo', None)
    if {'from', 'to', 'tu_ngay', 'den_ngay'} & set(frame):
        return ('bo', None)
    if not _span_is_own_words(frame.get('gio_bat_dau_nguyen_van'), cau_chuan, cau_bo_dau):
        return ('bo', None)
    if not _span_is_own_words(frame.get('gio_ket_thuc_nguyen_van'), cau_chuan, cau_bo_dau):
        return ('bo', None)
    nv = frame.get('nguyen_van')
    if isinstance(nv, str) and nv.strip():
        _doan = _la_chuoi_con(nv, cau_chuan, cau_bo_dau)
        if _doan is None:
            _doan = _joined_phrase_span(nv, cau_chuan, cau_bo_dau)
        if _doan is not None:
            return ('khong_ro', {'kieu': 'khong_ro', 'nguyen_van': _doan})
    if kieu == 'khong_ro':
        return ('khong_ro', {'kieu': 'khong_ro'})
    return ('bo', None)



def _khong_ro_giu_lai(frame: Any, cau_chuan: str, cau_bo_dau: str, bang: Any,
                      ly_do: Any = None, cum: Any = None,
                      co_ky_ke_thua: bool = False) -> Optional[Dict[str, Any]]:
    '''Ask-back verdict kept for a rejected time frame.

    KHOAN-E721: this is only a thin wrapper now; the whole drop / keep /
    ask-back decision lives in _e721_decide_frame (one place). A
    'khong_ro' verdict passes through, every other verdict drops the frame.
    '''
    _verdict, _frame = _e721_decide_frame(
        frame, ly_do, cum, co_ky_ke_thua, cau_chuan, cau_bo_dau, bang,
        {'thoi_gian_kieu': bang} if isinstance(bang, dict) else {}, trang_thai=False)
    if _verdict == 'khong_ro':
        return _frame
    return None


# KHOAN-E679 (GS E679/E677): the ticket path delivers the same bare
# frame with no vi_tri at all — the adapter only emits fields the kind
# owns, and ngay_ten owns no vi_tri — so the verbatim itself is the
# only today pointer left: a missing/empty vi_tri normalizes only when
# the frame's own nguyen_van, accents stripped, is exactly one entry of
# the shared relative-day table (thoi_gian_ghep.yaml ngay_tuong_doi.nay,
# read through the existing kieu_thoi_gian loader, no second yaml read).
# The match is whole-phrase equality on both folded sides, never a
# substring, so words outside that table never normalize.
def _normalize_bare_named_day_today(tg: Any) -> Any:
    if not isinstance(tg, dict) or tg.get("kieu") != "ngay_ten":
        return tg
    _vi_tri = _fold_enum(tg.get("vi_tri"))
    if _vi_tri not in ("nay", None, ""):
        return tg
    if _vi_tri in (None, ""):
        _nv = tg.get("nguyen_van")
        if not isinstance(_nv, str) or not _nv.strip():
            return tg
        from . import kieu_thoi_gian as _kt

        _nay = (_kt._cau_hinh_gio().get("ngay_tuong_doi") or {}).get("nay") or []
        _folded = {_bo_dau(str(_w).strip().lower()) for _w in _nay if str(_w).strip()}
        if _bo_dau(_nv.strip().lower()) not in _folded:
            return tg
    for key, value in tg.items():
        if key in ("kieu", "nguyen_van", "vi_tri"):
            continue
        if value is None or value == "" or value == {} or value == []:
            continue
        return tg
    nguyen_van = tg.get("nguyen_van")
    if not isinstance(nguyen_van, str) or not nguyen_van.strip():
        return tg
    return {"kieu": "ky_lich", "nguyen_van": nguyen_van, "don_vi": "ngay", "vi_tri": "nay"}


def _kiem_khung(obj: Any, cau: Any, ctx: dict, khung_truoc: Any) -> Optional[Dict[str, Any]]:
    if isinstance(obj, (str, bytes)):
        try:
            obj = json.loads(obj)
        except (ValueError, TypeError):
            return None
    if not isinstance(obj, dict) or not isinstance(obj.get("khung"), dict):
        return None
    k = obj["khung"]
    dm = _khung_ontology()
    # PR-SCHEMA: the new shape carries one top-level loai_cau; the old shape
    # carries loai_cau / chu_the inside khung. Both resolve to the same triple
    # (kind for _kiem, frame kind, chu_the). A new-shape hoi_lai has no old
    # frame kind, so it carries no frame.
    clarify_as_data = False
    if "loai_cau" in obj:
        from .sentence_kind import resolve_sentence_kind

        entry = resolve_sentence_kind(obj.get("loai_cau"))
        if entry is None:
            return None
        plan_kind, frame_kind, chu_the = entry
        if frame_kind is None:
            if not _object_only_clarify(obj, k):
                _keep_ask_back_for_generic_object(obj, k)
                return None
            plan_kind, frame_kind, chu_the = resolve_sentence_kind("du_lieu")
            clarify_as_data = True
        gop_kind = frame_kind if frame_kind in KIND else plan_kind
    else:
        lc = k.get("loai_cau")
        lc = lc.strip().lower() if isinstance(lc, str) else None
        them = lc if lc in _KIND_THAY and lc in _chuoi_list(dm.get("loai_cau_them")) else None
        gop_kind = _KIND_THAY[them] if them else k.get("loai_cau")
        frame_kind = them if them else lc
        chu_the = k.get("chu_the")
    gop = {"kind": gop_kind, "chu_the": chu_the, "tool": obj.get("tool"),
           "args": obj.get("args"),
           "chieu": k.get("chieu"), "cum_ky_nguyen_van": k.get("cum_ky_nguyen_van"),
           "nha_may_nguyen_van": k.get("nha_may_nguyen_van"), "phep_tinh": obj.get("phep_tinh"),
           "tham_chieu_cau_truoc": k.get("tham_chieu_cau_truoc")}
    out = _kiem(gop, cau, ctx)
    if out is None:
        return None
    # E312 live path: the ticket's negation flag rides the legacy object's
    # phep_tinh, but _spec_phep_tinh rebuilds the spec from known keys only,
    # so a bare negation (no calculation kind) would lose the flag here.
    # Re-attach it verbatim when the raw object states it.
    _pt_tho = obj.get("phep_tinh") if isinstance(obj, dict) else None
    if isinstance(_pt_tho, dict) and _pt_tho.get("phu_dinh") is True:
        _pt_giu = dict(out.get("phep_tinh")) if isinstance(out.get("phep_tinh"), dict) else {}
        _pt_giu["phu_dinh"] = True
        out["phep_tinh"] = _pt_giu
    # E138-R5C V2: the ticket's stated intent rides the validated frame to
    # the plan (D1 exempts khung.y_dinh == "kiem_tra_ke_hoach"). The ticket
    # contract already constrains the value; the frame only carries it, so
    # any non-empty label is kept verbatim, like cum_ky_nguyen_van.
    _yd = k.get("y_dinh")
    if isinstance(_yd, str) and _yd.strip():
        out["y_dinh"] = _yd.strip()
    # E624: dims_mode rides the validated frame so reconcile_with_text
    # can merge follow-up dimensions on the real path. Only the enum
    # values read_dims_mode returns are carried; anything else leaves
    # the key absent, exactly like the base behaviour.
    from .follow_up_dims import read_dims_mode

    _dims_mode = read_dims_mode(k)
    if _dims_mode:
        out["dims_mode"] = _dims_mode
    # GS E940 C2 V3: a hai_ky pair on the raw frame rides the validated
    # frame so the real path reaches the two-run gate. Only a list of
    # exactly two elements is carried, and only when every element
    # passes the same single-frame time check as a lone frame (same
    # substring / invented-field rules) and does not come back
    # "khong_ro"; any failure leaves the key absent, byte as base.
    _hk_raw = k.get("hai_ky")
    _hk_dup_mark = False
    if isinstance(_hk_raw, list) and len(_hk_raw) == 2:
        _hk_clean = []
        _hk_ok = True
        for _hk_el in _hk_raw:
            if not isinstance(_hk_el, dict):
                _hk_ok = False
                break
            _hk_one = kiem_khung_thoi_gian(_hk_el, cau)
            if not isinstance(_hk_one, dict) or _hk_one.get("kieu") in (None, "khong_ro", "khong_co"):
                _hk_ok = False
                break
            _hk_clean.append(_hk_one)
        if _hk_ok and len(_hk_clean) == 2:
            # GS E984: two periods that resolve to the very same window
            # are not a comparison: carrying the pair would run the same
            # period twice and answer one number silently. Resolution is
            # the shared doi_moc on each cleaned element (resolved fields
            # only: kind/from/to/hours and the other scalar marks of the
            # resolution; never the raw sentence, never a verbatim field).
            # A duplicate pair is simply not carried: the frame's own
            # thoi_gian already asks back (khong_ro), so the existing
            # time ask-back path answers, with no new path added. An
            # element that does not resolve to a full range is not a
            # proven duplicate and keeps the base behaviour.
            _hk_dup = False
            try:
                from app.dw import gio_vn as _gv_hk
                from .kieu_thoi_gian import doi_moc as _doi_moc_hk
                _now_hk = _gv_hk.bay_gio()
                _keys_hk = []
                for _el_hk in _hk_clean:
                    _raw_hk = _doi_moc_hk(_el_hk, _now_hk.date(), _now_hk, "kho")
                    if not (isinstance(_raw_hk, dict) and _raw_hk.get("from") and _raw_hk.get("to")):
                        _keys_hk = []
                        break
                    _keys_hk.append(tuple(sorted(
                        (str(_k_hk), str(_v_hk)) for _k_hk, _v_hk in _raw_hk.items()
                        if _k_hk not in ("nguon", "phrase", "nguyen_van", "hoi_lai")
                        and isinstance(_v_hk, (str, int, float, bool)))))
                _hk_dup = len(_keys_hk) == 2 and _keys_hk[0] == _keys_hk[1]
            except Exception:
                _hk_dup = False
            if not _hk_dup:
                out["hai_ky"] = _hk_clean
            else:
                # GS E994: a proven duplicate pair gets its own ask-back
                # reason (hai_ky_trung). The mark is applied after the
                # thoi_gian check below, which rebuilds out["thoi_gian"].
                _hk_dup_mark = True
    out["kind"] = frame_kind
    _dat_cau_hoa(cau)
    cau_chuan = _chuan(cau if isinstance(cau, str) else "")
    cau_bo_dau = _bo_dau(cau_chuan)
    metric_ok, chieu_ok = _khoa_ontology("metrics"), _khoa_ontology("dimensions")
    cs = _loc_danh_sach(k.get("chi_so"), metric_ok | set(_chuoi_list(dm.get("chi_so_them"))))
    if cs is not None:
        out["chi_so"] = cs
    # E312 live path: loss_count is a real downtime metric (chi_ra_top reads
    # it) but ontology metrics has no loss_count entry yet (CAN-S2; the
    # ontology file belongs to M3), so the generic metric filter drops it for
    # every tool. Keep it only for the downtime tool, where the frame's
    # entity is loss_time; other tools still drop it as before.
    if out.get("tool") == "dung_may" and isinstance(k.get("chi_so"), list) and any(
            isinstance(_m, str) and _m.strip().lower() == "loss_count" for _m in k["chi_so"]):
        _cs_giu = list(out.get("chi_so")) if isinstance(out.get("chi_so"), list) else []
        if "loss_count" not in _cs_giu:
            _cs_giu.append("loss_count")
        out["chi_so"] = _cs_giu
    loai_dt = dm.get("doi_tuong_loai")
    out["doi_tuong"] = _doi_tuong(k.get("doi_tuong"), set(loai_dt) if isinstance(loai_dt, dict) else set(),
                                  cau_chuan, cau_bo_dau, dm.get("doi_tuong_toan_so"), _chuoi_list(dm.get("tham_chieu_toi")))
    follow_up = out.get("tham_chieu_cau_truoc") is True or _scope_follow_up(out, ctx)
    objects_before = list(out.get("doi_tuong") or []) if clarify_as_data else None
    if follow_up:
        generic_before = [item for item in (out.get("doi_tuong") or []) if _is_generic_object(item)]
        _fill_objects_from_data_topic(out, ctx)
        if generic_before:
            # KHOAN-E138-KHE19: a generic slot the topic just filled keeps
            # no arg the adapter derived from the generic phrase itself —
            # that arg would name the phrase ("that machine") as the
            # equipment code while the frame already names the topic's
            # specific object. Unfilled generic items keep the old path
            # (_ask_back_for_generic_object drops their args itself).
            still_generic = {_fold_word(item.get("nguyen_van"))
                             for item in (out.get("doi_tuong") or []) if _is_generic_object(item)}
            filled_generic = [item for item in generic_before
                              if _fold_word(item.get("nguyen_van")) not in still_generic]
            if filled_generic:
                _drop_generic_object_args(obj, filled_generic)
    if clarify_as_data and (not out.get("doi_tuong") or out.get("doi_tuong") == objects_before):
        _keep_ask_back_for_generic_object(obj, k)
        return None
    if _ask_back_for_generic_object(obj, out):
        return None
    out["pham_vi"] = _pham_vi(k.get("pham_vi"), dm.get("pham_vi"), out.get("tool"), khung_truoc, cau_chuan, cau_bo_dau,
                              dm.get("ca_dau_hieu"), follow_up=follow_up)
    out["hien_thi"] = _hien_thi(k.get("hien_thi"), dm.get("hien_thi"), chieu_ok | metric_ok,
                                  khung_truoc=khung_truoc, follow_up=follow_up)
    out["chua_hieu"] = _chua_hieu(k.get("chua_hieu"), cau_chuan, cau_bo_dau)
    # a phrase now resolved as a scope value is no longer "not understood"
    pv_nv = set()
    for _x in out["pham_vi"].values():
        _nv = _x.get("nguyen_van") if isinstance(_x, dict) else None
        if isinstance(_nv, list):
            pv_nv.update(str(_s).lower() for _s in _nv)
        elif _nv:
            pv_nv.add(str(_nv).lower())
    out["chua_hieu"] = [x for x in out["chua_hieu"] if str(x.get("nguyen_van")).lower() not in pv_nv]
    out["sap_xep"] = _sap_xep(k.get("sap_xep"), dm.get("sap_xep"), cau_chuan, cau_bo_dau)
    # co ke lai / ra lenh chi co nghia voi cau lenh_nguong
    out["lenh_nguong"] = (_lenh_nguong(k.get("lenh_nguong"), dm.get("lenh_nguong"), cau_chuan, cau_bo_dau)
                          if out["kind"] == "lenh_nguong" else {})
    if k.get("thoi_gian") is not None:
        # KHOAN-K6-C3 (GS E551(1)): normalize a bare named-day frame
        # pointing at today before the check rejects it. KHOAN-E679
        # (GS E679/E677): the normalized frame is the one checked and
        # kept; the raw frame must not be re-read below.
        thoi_gian = _normalize_bare_named_day_today(k.get("thoi_gian"))
        _ly_do: list = []
        tg = _check_time_frame(thoi_gian, cau_chuan, cau_bo_dau, dm, out.get("cum_ky_nguyen_van"),
                               trang_thai=not cs and not k.get("tham_chieu_cau_truoc"), ly_do=_ly_do)
        if tg is not None:
            out["thoi_gian"] = tg
        else:
            # SUA 3 (C): a rejected frame must not vanish silently (see
            # _khong_ro_giu_lai): keep its ask-back verdict so the
            # whole-day text period cannot replace the stated hours.
            # KHOAN-E312-KHONG-RO-CUM-KY (GS E610): pass the already
            # checked period phrase and whether a previous period could
            # be inherited (a continuation turn, or a previous checked
            # frame carrying a period); _khong_ro_giu_lai decides.
            _co_ky_ke_thua = bool(follow_up) or (
                isinstance(khung_truoc, dict)
                and isinstance(khung_truoc.get("thoi_gian"), dict)
                and bool(khung_truoc["thoi_gian"].get("kieu")))
            _giu = _khong_ro_giu_lai(thoi_gian, cau_chuan, cau_bo_dau, dm.get("thoi_gian_kieu"), _ly_do,
                                     cum=out.get("cum_ky_nguyen_van"), co_ky_ke_thua=_co_ky_ke_thua)
            if _giu is not None:
                out["thoi_gian"] = _giu
        # GS E986 (ii): a trong_ngay frame whose TICKET nguyen_van names two
        # different day-parts is not one period: replace it with the same
        # khong_ro ask-back shape the other time guards produce (phrase
        # kept), so the existing period ask-back path answers and no MES
        # run happens. The raw ticket frame decides (_hai_buoi_khac_nhau),
        # never the sentence; one day-part keeps the frame byte as base.
        if isinstance(out.get("thoi_gian"), dict) and out["thoi_gian"].get("kieu") == "trong_ngay" \
                and _hai_buoi_khac_nhau(thoi_gian):
            out["thoi_gian"] = {"kieu": "khong_ro",
                                "nguyen_van": out["thoi_gian"].get("nguyen_van")}
    # GS E994: mark a proven duplicate hai_ky pair (E984) on the final
    # checked frame, after the thoi_gian check above has rebuilt it. The
    # reason hai_ky_trung (ontology thoi_gian_hoi_lai ->
    # hoi_ky_hai_ky_trung) rides the frame's own fields: the selector
    # forwards a frame carrying a time error verbatim as the time_result,
    # so hoi_lai/loi carry the reason while kieu and nguyen_van (the
    # ticket phrase) stay byte as base. Only a frame that already asks
    # back (khong_ro) is marked; any other shape keeps the base behaviour.
    if _hk_dup_mark and isinstance(out.get("thoi_gian"), dict) \
            and out["thoi_gian"].get("kieu") == "khong_ro":
        _tg_dup = dict(out["thoi_gian"])
        _tg_dup["hoi_lai"] = "hai_ky_trung"
        _tg_dup["loi"] = "hai_ky_trung"
        out["thoi_gian"] = _tg_dup
    for f in ("doi_tuong", "pham_vi", "hien_thi", "chua_hieu", "sap_xep", "lenh_nguong"):
        if not out[f]:
            del out[f]   # cung quy uoc kiem_yeu_cau: truong bi bo thi VANG MAT
    # MUSE-51-G2 (design 5.1 section 3.4): resolved factory codes of the frame. This only ADDS
    # out["nha_may"] (and chua_hieu items for unresolved elements); _kiem above and args.factory
    # keep the old contract byte for byte.
    nm = _nha_may_khung(k.get("nha_may_nguyen_van"), cau_chuan, cau_bo_dau)
    if nm is not None:
        codes, chua, verbatim = nm
        if codes:
            out["nha_may"] = codes
        if isinstance(k.get("nha_may_nguyen_van"), list) and verbatim:
            out["nha_may_nguyen_van"] = verbatim
        if chua:
            co = out.get("chua_hieu") if isinstance(out.get("chua_hieu"), list) else []
            for item in chua:
                if item not in co and len(co) < _DOI_TUONG_TOI_DA:
                    co.append(item)
            if co:
                out["chua_hieu"] = co
    return out
