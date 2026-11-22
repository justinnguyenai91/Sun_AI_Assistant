# -*- coding: utf-8 -*-
"""3.2 G1 - tang 2 TAT DINH: doi "kieu thoi gian" (khung da phan loai o tang 1) thanh moc cu the.

Hop dong (test_kieu_thoi_gian_chap_nhan.py):
  doi_moc(thoi_gian, hom_nay, bay_gio, loai_so, *, lich=None) -> dict
    {from, to (ngay ISO, gom ca hai dau), gio_tu?, gio_den? ("HH:MM"), do_chi_tiet, nguon}
    hoac HoiLai(ly_do). Ham thuan, khong I/O, khong goi MES, khong doc dong ho that.
  lich: dict {date: lich_ca.doan_tu_api(items, date)}; vang / khong co ngay do thi dau_ca
    mac dinh 06:00 (B99), rieng kieu `ca` thi HoiLai (cho 4.3).
Kien truc: chi tach chu so + don vi trong cac chuoi `*_nguyen_van`; khong doc cau goc,
khong mau theo cau, khong danh sach cum tu. Don vi theo ngon ngu va ten thang lay tu
config/thoi_gian_ghep.yaml (mien ratchet bai59, nen don vi tieng Han nam o do, khong o .py
nay). Truc ngay theo loai so lay tu ontology khung.truc_ngay_loai_so.
`giai_khung` la ham cap module dung chung voi dem_serial_service: bat_dau "dau_ca"
-> dau ca dau tien theo lich (qua moc_tu_sang, lazy-import de tranh vong lap import),
bat_dau ISO/datetime -> khong goi lich; ket_thuc "bay_gio"/trong -> bay_gio.
 `day_so_far_args` (H-2): a frame that is exactly today with no hours -> {"bat_dau": "dau_ca",
 "ket_thuc": "bay_gio"}, anything else None; dem_serial_service uses it to count from shift start to now.
"""
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.dw import gio_vn
from . import time_expressions

VN = gio_vn.VN
_GIO_MAC_DINH = "06:00"
# E909: _GIO_MAC_DINH is the DEFAULT day start only (kept: app.py imports
# it). The effective value is _day_start_hhmm() / _day_start_hm(), read
# fresh from app.ai.day_start on every call (a contextvar, never cached
# at module level), so one turn sees one Factory Configuration value
# and concurrent turns keep their own. Unset it is the 06:00 default.


def _day_start_hm() -> Tuple[int, int]:
    """Effective production-day start as (hour, minute) for this turn."""
    try:
        from app.ai.day_start import current_day_start
        hour, minute = current_day_start()
        return int(hour), int(minute)
    except Exception:  # noqa: BLE001 - unreadable config keeps the default
        return 6, 0


def _day_start_hhmm() -> str:
    """Effective production-day start as 'HH:MM' for this turn."""
    hour, minute = _day_start_hm()
    return "%02d:%02d" % (hour, minute)

# KHOAN-NGAY-TUAN (GS E472 #4): ngay_tuan enum value -> weekday() (Mon=0),
# from ontology khung.thoi_gian_kieu.ky_lich.ngay_tuan.
_NGAY_TUAN = {"thu2": 0, "thu3": 1, "thu4": 2, "thu5": 3, "thu6": 4, "thu7": 5, "chu_nhat": 6}


class HoiLai(Exception):
    """Khung khong doi duoc thanh moc -> hoi lai, khong nem ngoai le khac ra ngoai doi_moc."""

    def __init__(self, ly_do: str, khung_sang: Any = None, **tham_so: Any):
        self.ly_do = ly_do
        self.khung_sang = khung_sang
        self.tham_so = tham_so
        super().__init__(ly_do)


# ------------------------------------------------------------------ cau hinh
_TG_PATH = Path(__file__).resolve().parents[1] / "config" / "thoi_gian_ghep.yaml"
_ON_PATH = Path(__file__).resolve().parents[1] / "config" / "ontology.yaml"
_TG_CACHE: Dict[str, Any] = {"stamp": None, "doc": None}
_ON_CACHE: Dict[str, Any] = {"stamp": None, "doc": None}
_TE_PATH = Path(__file__).resolve().parents[1] / "config" / "time_expressions.yaml"
_TE_CACHE: Dict[str, Any] = {"stamp": None, "doc": None}


def _doc_yaml(path: Path, cache: Dict[str, Any]) -> Dict[str, Any]:
    try:
        st = path.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return {}
    if cache.get("stamp") == stamp and isinstance(cache.get("doc"), dict):
        return cache["doc"]
    try:
        from app.yaml_chat import nap_chat

        with path.open("r", encoding="utf-8") as f:
            doc = nap_chat(f) or {}
    except OSError:
        doc = {}
    cache["stamp"], cache["doc"] = stamp, doc if isinstance(doc, dict) else {}
    return cache["doc"]


_CFG_CACHE: Dict[str, Any] = {"stamp": None, "cfg": None}


def _cau_hinh_gio() -> Dict[str, Any]:
    doc = _doc_yaml(_TG_PATH, _TG_CACHE)
    if _CFG_CACHE.get("cfg") is not None and _CFG_CACHE.get("stamp") == _TG_CACHE.get("stamp"):
        return _CFG_CACHE["cfg"]
    hau = doc.get("hau_to_gio") or {}
    truoc = doc.get("dau_buoi_truoc_gio") or {}
    hau_buoi = doc.get("hau_to_buoi") or {}
    don_vi_gio = doc.get("don_vi_gio") or {}
    don_vi_ngay = doc.get("don_vi_ngay") or {}
    thang_ten = {}
    for k, v in (doc.get("thang_ten") or {}).items():
        try:
            thang_ten[str(k).strip().lower()] = int(v)
        except (TypeError, ValueError):
            continue
    ten_thu = {}
    for k, v in (doc.get("ten_thu") or {}).items():
        try:
            ten_thu[int(k)] = [str(x).strip().lower() for x in v if str(x).strip()]
        except (TypeError, ValueError):
            continue
    cfg = {"hau": hau, "truoc": truoc, "hau_buoi": hau_buoi, "gio": don_vi_gio, "ngay": don_vi_ngay,
           "thang_ten": thang_ten, "buoi_sang": doc.get("buoi_sang") or [],
           "tu_bay_gio": doc.get("tu_bay_gio") or [], "tu_hom_nay": doc.get("tu_hom_nay") or [],
           "dau_ky": doc.get("dau_ky") or {}, "ten_thu": ten_thu,
           "dau_truoc_nua": doc.get("dau_truoc_nua") or [], "don_vi_dem": doc.get("don_vi_dem") or {},
           "ngay_tuong_doi": doc.get("ngay_tuong_doi") or {}, "buoi_khac": doc.get("buoi_khac") or [],
           "dau_moc_keo_dai": doc.get("dau_moc_keo_dai") or [], "dau_ca_cum": doc.get("dau_ca_cum") or [],
           "dau_khoang_gio": doc.get("dau_khoang_gio") or [],
           "buoi_khong_doc": doc.get("buoi_khong_doc") or [],
           "buoi_trua_12": doc.get("buoi_trua_12") or [],
            "nam_en": [str(x).strip().lower() for x in (doc.get("don_vi_nam_en") or [])
                       if str(x).strip()],
             "dau_ql_nam": doc.get("dau_quay_lui_nam") or {},
             "tu_dem_nam": doc.get("tu_dem_nam") or {}}
    _CFG_CACHE["stamp"], _CFG_CACHE["cfg"] = _TG_CACHE.get("stamp"), cfg
    return cfg


def _truc_loai_so() -> Dict[str, Any]:
    doc = _doc_yaml(_ON_PATH, _ON_CACHE)
    khung = doc.get("khung") if isinstance(doc, dict) else None
    truc = khung.get("truc_ngay_loai_so") if isinstance(khung, dict) else None
    return truc if isinstance(truc, dict) else {}


def _ints(s: Any) -> List[int]:
    if not isinstance(s, str):
        return []
    return [int(x) for x in re.findall(r"\d+", s)]


def _bot_tu_noi_khoang(s: Any) -> str:
    """Strip range-connector words at the start/end of an hour span (SUA 2
    A): a span copied with its range marker reads as the bare hour. Words
    come from the single config source L1 already used
    (thoi_gian_ghep.yaml dau_khoang_gio + dau_moc_keo_dai); no list is
    written here. A Latin-letter word is stripped only at a word boundary
    (a space or a digit next to it), so 'today' never loses its 'to'; a
    non-Latin particle may sit attached to the hour unit. Returns the
    stripped, lower-cased string ('' when the input is not a string)."""
    if not isinstance(s, str):
        return ""
    cfg = _cau_hinh_gio()
    tu_noi = sorted(
        (str(x).strip().lower() for x in ((cfg.get("dau_khoang_gio") or []) + (cfg.get("dau_moc_keo_dai") or [])) if str(x).strip()),
        key=len, reverse=True)
    t = s.strip().lower()
    if not tu_noi or not t:
        return t
    while True:
        truoc = t
        for v in tu_noi:
            if t.startswith(v):
                rest = t[len(v):]
                if rest and (rest[0].isspace() or rest[0].isdigit() or not v.isascii()):
                    t = rest.strip()
                    break
        for v in tu_noi:
            if len(t) > len(v) and t.endswith(v):
                pre = t[: -len(v)]
                if pre and (pre[-1].isspace() or pre[-1].isdigit() or not v.isascii()):
                    t = pre.strip()
                    break
        if t == truoc:
            return t


def _parse_gio(s: Any) -> Optional[str]:
    """Hour span -> "HH:MM"; a span copied with a range-connector word at
    either end reads as the bare hour (see _bot_tu_noi_khoang). The
    as-typed string is always tried first, so a day-part word that shares
    a spelling with a connector ('8 gio toi' = evening) keeps its
    day-part reading and is never stripped as a connector."""
    got = _parse_gio_chuan(s)
    if got is not None:
        return got
    stripped = _bot_tu_noi_khoang(s)
    if stripped and stripped != (s.strip().lower() if isinstance(s, str) else ""):
        return _parse_gio_chuan(stripped)
    return None


def _parse_gio_chuan(s: Any) -> Optional[str]:
    """Inner hour parser (no connector stripping; _parse_gio wraps it).
    Chuoi gio chep ("6 gio", "18h30", "6:30", "8 AM", "9pm", gio + phut theo don vi
    trong config) -> "HH:MM"; khong doc duoc / don vi la -> None. Chi dung chu so + don vi."""
    if not isinstance(s, str):
        return None
    cfg = _cau_hinh_gio()
    t = s.strip().lower()
    if not t:
        return None
    # KHOAN-E962: a lone 't' glued to the hour digits is the range-start
    # word 'tu' compressed onto the hour ('T7-9h' = 'tu 7-9h'), so it reads
    # as the bare hour. A 't' followed by anything else ('toi', 'to') is
    # not stripped here; those go through the connector / day-part paths.
    if len(t) > 1 and t[0] == "t" and t[1].isdigit():
        t = t[1:]
    # GS E447 L2: a noon word (config buoi_trua_12) reads as 12:00 only next
    # to hour 12; next to any other hour the span is unreadable (None below).
    # The word may sit before the hour (jeong-o 12si) or after it (12 gio trua).
    noon = False
    for v in sorted((str(x).strip().lower() for x in (cfg.get("buoi_trua_12") or []) if str(x).strip()), key=len, reverse=True):
        if t.startswith(v) and len(t) > len(v) and t[len(v):].strip()[:1].isdigit():
            noon, t = True, t[len(v):].strip()
            break
        tt = t.rstrip()
        if tt.endswith(v) and len(tt) > len(v):
            # Word boundary: 'noon' must not match the tail of 'afternoon'.
            pre = tt[: -len(v)]
            if not pre or not re.search(r"\w", pre[-1]):
                noon, t = True, pre.strip()
                break
    ap = None
    # Dau buoi co VI TRI trong cau hinh: got dau dung TRUOC so truoc, roi moi got
    # hau to dung SAU so; ca hai chi dat bien ap, duong chuyen am/pm o duoi dung chung.
    truoc = cfg.get("truoc") or {"am": ["am"], "pm": ["pm"]}
    for kind, vals in (("am", truoc.get("am") or ["am"]), ("pm", truoc.get("pm") or ["pm"])):
        for v in sorted((str(x).strip().lower() for x in vals if str(x).strip()), key=len, reverse=True):
            if t.startswith(v) and len(t) > len(v):
                rest = t[len(v):].strip()
                if rest and rest[0].isdigit():
                    ap, t = kind, rest
                    break
        if ap:
            break
    if ap is None:
        hau = cfg["hau"] or {"am": ["am"], "pm": ["pm"]}
        for kind, vals in (("am", hau.get("am") or ["am"]), ("pm", hau.get("pm") or ["pm"])):
            for v in sorted((str(x).strip().lower() for x in vals if str(x).strip()), key=len, reverse=True):
                tt = t.rstrip()
                if tt.endswith(v) and len(tt) > len(v):
                    ap, t = kind, tt[: -len(v)].strip()
                    break
            if ap:
                break
    if ap is None:
        # Day-part suffix after the hour ("6h sang" = 06:00, "8 gio toi" = 20:00):
        # same am/pm meaning, words come from config hau_to_buoi (3.2-R v4, dirty
        # real-LLM strings). Only a suffix, and the rest must still parse as an hour.
        hau_buoi = cfg.get("hau_buoi") or {}
        for kind in ("am", "pm"):
            for v in sorted((str(x).strip().lower() for x in (hau_buoi.get(kind) or []) if str(x).strip()), key=len, reverse=True):
                tt = t.rstrip()
                if tt.endswith(v) and len(tt) > len(v):
                    ap, t = kind, tt[: -len(v)].strip()
                    break
            if ap:
                break
    if ":" in t:
        phan = t.split(":")
        if len(phan) != 2 or not phan[0].isdigit() or not phan[1].isdigit():
            return None
        gio, phut = int(phan[0]), int(phan[1])
    else:
        nums = _ints(t)
        if not nums or len(nums) > 2:
            return None
        gio, phut = nums[0], (nums[1] if len(nums) == 2 else 0)
    if phut > 59:
        return None
    if ap:
        if gio < 1 or gio > 12:
            return None
        if ap == "pm" and gio < 12:
            gio += 12
        elif ap == "am" and gio == 12:
            gio = 0
    elif gio > 23:
        return None
    if noon:
        if gio != 12:
            return None
        return "%02d:%02d" % (12, phut)
    con = re.sub(r"[0-9:.\s]", "", t)
    don_vi_gio = cfg.get("gio") or {}
    for don_vi in sorted(
            (str(x).strip().lower() for k in ("gio", "phut") for x in (don_vi_gio.get(k) or [])
             if str(x).strip()), key=len, reverse=True):
        con = con.replace(don_vi, "")
    # Don vi gio/phut o config gom ca dang "h"/"gio" va don vi theo ngon ngu khac; phan con
    # lai sau khi bo chu so + don vi phai rong, neu khong chuoi do khong phai gio (vd "3 ngay").
    if con.strip():
        return None
    return "%02d:%02d" % (gio, phut)

# ------------------------------------------------------------------ ngay / ky
_DT_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")


def _doc_dt_vn(v: Any) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v.astimezone(VN) if v.tzinfo is not None else v.replace(tzinfo=VN)
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not _DT_RE.match(s):
        return None
    try:
        d = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
    except ValueError:
        return None
    return d.astimezone(VN) if d.tzinfo is not None else d.replace(tzinfo=VN)


def _dich_thang(nam: int, thang: int, delta: int) -> Tuple[int, int]:
    tong = (nam * 12 + (thang - 1)) + delta
    return tong // 12, tong % 12 + 1


def _thang_range(nam: int, thang: int) -> Tuple[date, date]:
    return time_expressions._month_range(nam, thang)


def _cat_mo(frm: date, to: date, hom_nay: date, cat: bool) -> Tuple[date, date]:
    if cat and frm <= hom_nay and to > hom_nay:
        return frm, hom_nay
    return frm, to


def _ky_lich_range(don_vi: Any, vi_tri: Any, hom_nay: date) -> Optional[Tuple[date, date]]:
    buoc = {"nay": 0, "truoc": 1, "truoc_nua": 2}.get(str(vi_tri or "").strip())
    if buoc is None:
        return None
    if don_vi == "ngay":
        d = hom_nay - timedelta(days=buoc)
        return d, d
    if don_vi == "tuan":
        dau = hom_nay - timedelta(days=hom_nay.weekday()) - timedelta(weeks=buoc)
        return dau, dau + timedelta(days=6)
    if don_vi == "thang":
        nam, thang = _dich_thang(hom_nay.year, hom_nay.month, -buoc)
        return _thang_range(nam, thang)
    if don_vi == "quy":
        thang_dau = ((hom_nay.month - 1) // 3) * 3 + 1
        nam, thang = _dich_thang(hom_nay.year, thang_dau, -3 * buoc)
        cuoi_nam, cuoi_thang = _dich_thang(nam, thang, 2)
        return _thang_range(nam, thang)[0], _thang_range(cuoi_nam, cuoi_thang)[1]
    if don_vi == "nam":
        nam = hom_nay.year - buoc
        return date(nam, 1, 1), date(nam, 12, 31)
    return None


def _future_ky_lich_range(don_vi: Any, vi_tri: Any, hom_nay: date) -> Optional[Tuple[date, date]]:
    """Range of a whole future calendar period (vi_tri sau/sau_nua).

    The target period is the current period of a reference date shifted
    forward by the same step (1 for sau, 2 for sau_nua), read with the
    existing _ky_lich_range: shifting by one period and taking "nay"
    yields the next period for every unit (day/week/month/quarter/year).
    No new calendar arithmetic is introduced. Unknown unit or position
    returns None, so the caller keeps its old ask-back.
    """
    step = {"sau": 1, "sau_nua": 2}.get(str(vi_tri or "").strip())
    if step is None:
        return None
    if don_vi == "ngay":
        ref = hom_nay + timedelta(days=step)
    elif don_vi == "tuan":
        ref = hom_nay + timedelta(weeks=step)
    elif don_vi == "thang":
        ref = time_expressions._shift_months(hom_nay, step)
    elif don_vi == "quy":
        ref = time_expressions._shift_months(hom_nay, 3 * step)
    elif don_vi == "nam":
        ref = time_expressions._shift_months(hom_nay, 12 * step)
    else:
        return None
    return _ky_lich_range(don_vi, "nay", ref)



def _thang_tu_ten(s: str) -> Optional[int]:
    cfg = _cau_hinh_gio()
    for ten in sorted(cfg["thang_ten"], key=len, reverse=True):
        if re.search(r"\b" + re.escape(ten) + r"\b", s):
            return cfg["thang_ten"][ten]
    return None


def _so_theo_don_vi(s: str, don_vis: List[str], truoc: bool) -> Optional[int]:
    r = _number_by_unit_span(s, don_vis, truoc)
    return r[0] if r is not None else None


def _number_by_unit_span(s: str, don_vis: List[str], truoc: bool):
    # Like _so_theo_don_vi, but also returns the digit span and the unit
    # word that matched, so a caller can tell whether two units read the
    # SAME digit token or two different ones.
    for dv in sorted((str(x).strip().lower() for x in don_vis if str(x).strip()), key=len, reverse=True):
        m = re.search(r"(\d+)\s*" + re.escape(dv) + r"\b", s) if not truoc else re.search(r"\b" + re.escape(dv) + r"\s*(\d+)", s)
        if m:
            return int(m.group(1)), m.start(1), m.end(1), dv
    return None


def _parse_truong(s: Any, vai_tro: Optional[str]) -> Dict[str, int]:
    # C1 (KHOAN-LUAT-0811-V4): the LLM sometimes copies a date as two bare
    # numbers (ngay_nguyen_van=23, thang_nguyen_van=9). A bare number is a
    # valid field value; the role names the field. bool is not a number here.
    if isinstance(s, bool):
        return {}
    if isinstance(s, (int, float)):
        if isinstance(s, float) and not s.is_integer():
            return {}
        n = int(s)
        if vai_tro == "ngay" and 1 <= n <= 31:
            return {"ngay": n}
        if vai_tro == "thang" and 1 <= n <= 12:
            return {"thang": n}
        if vai_tro == "nam":
            return {"nam": n}
        return {}
    if not isinstance(s, str) or not s.strip():
        return {}
    t = s.strip().lower()

    # Nested (not module-level): test_1b_named_period mutates this
    # function's own source text around the day/month slash
    # reading, so the reading must stay inside _parse_truong.
    def _parse_single_period(t: str, role: Optional[str], allow_year_join: bool = True) -> Dict[str, int]:
        # Single-period reading, shared by _parse_truong and by its
        # multi-year guard: the ISO token loop, the slash readings and
        # the month-name / unit readings below. With allow_year_join
        # False a 'YYYY/YYYY' join (two 4-digit parts) asks back
        # instead of falling through; the plain single-year path keeps
        # it True so '2024/2024' still reads as one year.
        # E158 V2 (general rule, no regex): an ISO date 'YYYY-MM-DD' / 'YYYY-MM'
        # (also 'YYYY/MM/DD' / 'YYYY/MM') is a full absolute date. Before, only
        # the year was read (the rest fell into the number path), so month/day
        # were lost and doi_moc returned an empty range, making the app ask for
        # the period again even though the LLM had given both ends (e.g. the ko
        # question '2026-10-01 ... 2026-10-05'). Split the whitespace tokens on
        # the separators and validate with date.fromisoformat; anything that does
        # not split into digit parts with a 4-digit first part falls through to
        # the old path below ('9/2026' keeps its month/year slash reading).
        for _tok in t.split():
            _tok = _tok.strip(".,;:()[]{}")
            _parts = _tok.replace("/", "-").split("-")
            if 2 <= len(_parts) <= 3 and len(_parts[0]) == 4 and all(p.isdigit() for p in _parts):
                if not allow_year_join and len(_parts) == 2 and len(_parts[1]) == 4:
                    raise HoiLai("khong_ro")
                try:
                    _d = date.fromisoformat("-".join(_parts) + ("-01" if len(_parts) == 2 else ""))
                except ValueError:
                    continue
                if len(_parts) == 2:
                    return {"nam": _d.year, "thang": _d.month}
                return {"nam": _d.year, "thang": _d.month, "ngay": _d.day}
        # Digit groups are whole numbers: '9/2026' is month/year, never day 9 + month 20 (prefix of the year).
        m = re.search(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*(\d{4}))?(?!\d)", t)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            # C1: "9/23" cannot be day/month (there is no month 23) -> read it
            # as month/day. Both parts <= 12 keep the vi default day/month
            # ("9/10" stays 9 Oct, "23/9" stays 23 Sep).
            if b > 12 and a <= 12:
                a, b = b, a
            out: Dict[str, int] = {"ngay": a, "thang": b}
            if m.group(3):
                out["nam"] = int(m.group(3))
            return out
        m = re.search(r"(?<!\d)(\d{1,2})\s*/\s*(\d{4})(?!\d)", t)
        if m:
            return {"thang": int(m.group(1)), "nam": int(m.group(2))}
        cfg = _cau_hinh_gio()
        don_vi = cfg["ngay"] or {}
        out = {}
        thang = _thang_tu_ten(t)
        if thang is not None:
            out["thang"] = thang
        # A digit token belongs to ONE unit only. The unit-before-digit form
        # ('thang 3', 'nam 2025') names its owner directly, so it is read
        # first; the digit-before-unit form ('3 thang') only claims a digit
        # no other unit already took. Before, the year loop re-read the month
        # digit in 'thang 3 nam ngoai' as year 3 (and the day digit in
        # 'ngay 5 thang 3' as month 5). A digit standing before a vi/en year
        # word is a month, day or count ('3 nam truoc'), never the year: the
        # year follows its word ('nam 2025') in those languages, while the
        # Korean unit follows its year digit, so it keeps the old reading.
        used_spans = set()
        for truoc in (True, False):
            for khoa, vai in (("thang", "thang"), ("ngay", "ngay"), ("nam", "nam")):
                if khoa in out:
                    continue
                r = _number_by_unit_span(t, don_vi.get(vai) or [], truoc)
                if r is None:
                    continue
                v, ds, de, dv = r
                if (ds, de) in used_spans:
                    continue
                if khoa == "nam" and not truoc and v < 1000 and not _la_don_vi_han(dv):
                    continue
                out[khoa] = v
                used_spans.add((ds, de))
        nums = _ints(t)
        # A 4-digit number is the year: 'tháng 9 năm 2026' must not read the 9 before 'năm' as the year.
        years = [n for n in nums if n >= 1000]
        if years:
            out["nam"] = years[0]
        if role == "ngay" and nums and "ngay" not in out:
            out["ngay"] = nums[0]
        if role == "thang" and nums and "thang" not in out and nums[0] <= 12:
            out["thang"] = nums[0]
        if role == "nam" and nums and "nam" not in out:
            out["nam"] = nums[0]
        return out
    # E814: several distinct years in ONE field name no single year.
    # Consecutive years with no month/day named are one span, carried as
    # nam + nam_cuoi for _ngay_ten_range; a month/day beside them, or
    # years with a gap, cannot be assigned to one period, so ask back
    # (HoiLai 'khong_ro') instead of silently keeping the first year.
    # A month/day beside them is read by the existing single-period
    # paths, one comma segment at a time (a comma never splits 'thang 9'
    # from its phrase): any segment yielding 'thang' or 'ngay' asks back,
    # and a 'YYYY/YYYY' join inside a segment asks back too. A month/day
    # in a field of its own is caught by _ngay_ten_range from the merged
    # gop. One year keeps the old path below ('thang 9 nam 2026' is C1).
    _years = sorted({n for n in _ints(t) if n >= 1000})
    if len(_years) >= 2:
        for _seg in t.split(","):
            _part = _parse_single_period(_seg.strip(), None, allow_year_join=False)
            if "thang" in _part or "ngay" in _part:
                raise HoiLai("khong_ro")
        if all(_years[i + 1] == _years[i] + 1 for i in range(len(_years) - 1)):
            return {"nam": _years[0], "nam_cuoi": _years[-1]}
        raise HoiLai("khong_ro")
    return _parse_single_period(t, vai_tro)


def _khoang_cach(khoang: Tuple[date, date], hom_nay: date) -> int:
    """Khoang cach (ngay) tu hom_nay toi khoang: 0 neu hom_nay nam trong khoang."""
    frm, to = khoang
    if frm <= hom_nay <= to:
        return 0
    return (frm - hom_nay).days if frm > hom_nay else (hom_nay - to).days


def _suy_nam_thieu(lam_khoang: Any, hom_nay: date, nam_thieu: str) -> Optional[Tuple[date, date]]:
    """MOT cho suy nam thieu, dung chung cho ngay+thang, thang va 29/2.
    lam_khoang(nam) -> (from, to) hoac None (nam do khong co ngay do, vd 29/2).
    qua_khu_gan_nhat: khoang moi nhat co bat dau khong vuot hom_nay (10 nam lui).
    ke_tiep: khoang dau tien chua qua het (ket thuc khong truoc hom_nay),
    tim tu nam nay di len; ky da qua het trong nam nay -> ky do nam sau (H60).
    gan_nhat_hai_phia: so khoang qua khu gan nhat voi khoang tuong lai gan nhat
    (10 nam toi); cach deu -> HoiLai nam_mo_ho. Che do lay tu ontology
    khung.truc_ngay_loai_so.<loai_so>.nam_thieu, khong re nhanh theo ten loai so."""
    if nam_thieu == "ke_tiep":
        for y in range(hom_nay.year, hom_nay.year + 11):
            rg = lam_khoang(y)
            if rg is not None and rg[1] >= hom_nay:
                return rg
        return None
    qua = None
    for y in range(hom_nay.year, hom_nay.year - 11, -1):
        rg = lam_khoang(y)
        if rg is not None and rg[0] <= hom_nay:
            qua = rg
            break
    if nam_thieu != "gan_nhat_hai_phia":
        return qua
    tuong = None
    for y in range(hom_nay.year, hom_nay.year + 11):
        rg = lam_khoang(y)
        if rg is not None and rg[0] > hom_nay:
            tuong = rg
            break
    if qua is None:
        return tuong
    if tuong is None:
        return qua
    kc_qua, kc_tuong = _khoang_cach(qua, hom_nay), _khoang_cach(tuong, hom_nay)
    if kc_tuong < kc_qua:
        return tuong
    if kc_qua < kc_tuong:
        return qua
    raise HoiLai("nam_mo_ho")


# ------------------------------------------------------------------ relative year
# KHOAN-NAM-TUONG-DOI-SUA: a ngay_ten frame may name its year relatively
# (the vi/en/ko last/this/next/before-last forms, or a digit count of
# years back). The fixed offsets come from the single layer-1 source
# (time_expressions.find over the NAM_TD macro, read via _nam_tu_nhom /
# _NAM_TUONG_DOI); no second word table lives here. Only the digit-
# counted form is read locally, because layer 1 reads it as plain 'last
# year': the digit is a count, so the offset is minus the count. A count
# written in words, or a year phrase layer 1 cannot read, is never
# guessed: HoiLai 'nam_tuong_doi_la'.

def _don_vi_nam() -> List[str]:
    """Year unit words from the shared config (vi + ko; ko lives in yaml)."""
    dv = (_cau_hinh_gio().get("ngay") or {}).get("nam") or []
    return [str(u).strip().lower() for u in dv if str(u).strip()]


def _don_vi_nam_en() -> List[str]:
    return list(_cau_hinh_gio().get("nam_en") or [])


def _chan_so_thang(u: str) -> str:
    # Negative lookbehinds keeping a month digit ("month 3 ...") from being
    # read as the count of a counted year phrase; the month words come from
    # the same config list the digit parser uses. Hangul units need none:
    # their counted form has its own branch.
    if _la_don_vi_han(u):
        return ""
    parts = []
    for w in ((_cau_hinh_gio().get("ngay") or {}).get("thang") or []):
        w = str(w).strip().lower()
        if w and not _la_don_vi_han(w):
            parts.append("(?<!" + w + " )")
    return "".join(parts)


def _la_don_vi_han(u: str) -> bool:
    return any(0xAC00 <= ord(c) <= 0xD7A3 for c in u)


def _ngon_ngu_don_vi_nam(u: str) -> str:
    if _la_don_vi_han(u):
        return "ko"
    if u in _don_vi_nam_en():
        return "en"
    return "vi"


def _dau_ql_nam() -> Dict[str, List[str]]:
    raw = _cau_hinh_gio().get("dau_ql_nam") or {}
    out: Dict[str, List[str]] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, list):
                out[str(k).strip().lower()] = [str(x).strip().lower() for x in v if str(x).strip()]
    return out


def _tu_dem_nam(lang: str) -> List[str]:
    raw = _cau_hinh_gio().get("tu_dem_nam") or {}
    v = raw.get(lang) if isinstance(raw, dict) else None
    if not isinstance(v, list):
        return []
    return [str(x).strip().lower() for x in v if str(x).strip()]


def _dau_quay_lui(u: str) -> str:
    # Past markers closing a past-year phrase for the unit's language,
    # from the shared config (dau_quay_lui_nam); no marker word lives
    # here. An empty marker list never matches.
    markers = _dau_ql_nam().get(_ngon_ngu_don_vi_nam(u)) or []
    if not markers:
        return r"(?!)"
    return "(?:" + "|".join(re.escape(x) for x in sorted(markers, key=len, reverse=True)) + ")"


def _dem_nam_bang_so(t: str) -> Optional[int]:
    """Digit count of a counted past-year phrase ('2 <unit> before',
    '2 years ago'), else None. The digit is a count, never the year."""
    for u in _don_vi_nam():
        gap = r"\s*" if _la_don_vi_han(u) else r"\s+"
        # A digit right after the month word is the month, not a count
        # ('thang 3 <year> before' = March last year, not 3 years back).
        truoc_so = _chan_so_thang(u)
        m = re.search(truoc_so + r"(?<!\d)(\d{1,3})" + gap + re.escape(u) + r"\s*"
                      + _dau_quay_lui(u) + r"(?![^\W\d_])", t)
        if m:
            return int(m.group(1))
    for u in _don_vi_nam_en():
        m = re.search(r"(?<!\d)(\d{1,3})\s+" + re.escape(u) + r"\s+"
                      + _dau_quay_lui(u) + r"(?![^\W\d_])", t)
        if m:
            return int(m.group(1))
    return None


def _dem_nam_bang_chu(t: str) -> bool:
    """True only for a counted past-year phrase whose count is a number
    word from the shared list (tu_dem_nam in the config): no digit to
    read, and layer 1 has no number-word table for years, so never
    guess. Any other word before the unit (a preposition, a
    demonstrative, 'the') is not a count: the phrase is not counted and
    falls through to the fixed layer-1 forms."""
    for u in _don_vi_nam():
        gap = r"\s*" if _la_don_vi_han(u) else r"\s+"
        nums = _tu_dem_nam(_ngon_ngu_don_vi_nam(u))
        for m in re.finditer(r"([^\W\d_]+)" + gap + re.escape(u) + r"\s*"
                             + _dau_quay_lui(u) + r"(?![^\W\d_])", t):
            if m.group(1) in nums:
                return True
    for u in _don_vi_nam_en():
        nums = _tu_dem_nam("en")
        for m in re.finditer(r"\b([^\W\d_]+)\s+" + re.escape(u) + r"\s+"
                             + _dau_quay_lui(u) + r"(?![^\W\d_])", t):
            if m.group(1) in nums:
                return True
    return False


def _nam_truoc_thuan(t: str) -> bool:
    """True when t is exactly a plain past-year phrase: optional
    non-count words, a year unit and a past marker, nothing else (the
    en shape 'the year before'). Layer 1 reads the vi shape itself, so
    this only fires for a year FIELD layer 1 left unread; a leading
    number word is a count, never a plain phrase."""
    for u in _don_vi_nam() + _don_vi_nam_en():
        lang = _ngon_ngu_don_vi_nam(u)
        markers = _dau_ql_nam().get(lang) or []
        if not markers:
            continue
        gap = r"\s*" if _la_don_vi_han(u) else r"\s+"
        if not re.fullmatch(r"(?:[^\W\d_]+" + gap + r")*" + re.escape(u) + gap
                            + _dau_quay_lui(u), t):
            continue
        nums = _tu_dem_nam(lang)
        rest = [w for w in re.findall(r"[^\W\d_]+", t)
                if w != u and w not in markers]
        if not any(w in nums for w in rest):
            return True
    return False


_RELATIVE_YEAR_PERIOD_KEYS = ("month_last_year", "month_year", "quarter_year")


def _relative_year_hit(t: str, hom_nay: date) -> Optional[Dict[str, Any]]:
    """Layer-1 hit carrying a relative year, else None: the fixed year
    keys (_NAM_TUONG_DOI, the single source next to _nam_tu_nhom) and the
    period keys layer 1 builds from them (a numbered or deictic month /
    quarter shifted by a relative year). This is the one reader of such
    hits; the year and period helpers below both go through it."""
    try:
        hit = time_expressions.find(t, hom_nay)
    except Exception:  # noqa: BLE001 - unreadable phrase -> no relative year
        return None
    if not isinstance(hit, dict) or hit.get("loai") not in (None, "moc"):
        return None
    if (hit.get("key") not in time_expressions._NAM_TUONG_DOI
            and hit.get("key") not in _RELATIVE_YEAR_PERIOD_KEYS):
        return None
    return hit


def _nam_td_tu_find(t: str, hom_nay: date) -> Optional[int]:
    """Year layer 1 reads from a relative-year phrase, else None.
    'month_year' is reached only when the phrase holds no 4-digit year
    (the caller checks that first), so its year is the relative one,
    never an absolute year."""
    hit = _relative_year_hit(t, hom_nay)
    if hit is None:
        return None
    frm = hit.get("from")
    if isinstance(frm, str) and len(frm) >= 4 and frm[:4].isdigit():
        return int(frm[:4])
    return None


def _relative_period_range(t: Any, hom_nay: date) -> Optional[Tuple[date, date]]:
    """Whole period a phrase names through a relative year, else None.

    Only when the layer-1 period hit covers the WHOLE phrase (its text
    equals the phrase): a longer phrase keeps the field path, so a day
    or a second period named beside it is never dropped. The range is
    the hit's own, read through _relative_year_hit, the single mechanism."""
    if not isinstance(t, str) or not t.strip():
        return None
    hit = _relative_year_hit(" ".join(t.strip().lower().split()), hom_nay)
    if hit is None or hit.get("key") not in _RELATIVE_YEAR_PERIOD_KEYS:
        return None
    if " ".join(str(hit.get("text") or "").strip().lower().split()) != " ".join(t.strip().lower().split()):
        return None
    try:
        return date.fromisoformat(str(hit.get("from"))), date.fromisoformat(str(hit.get("to")))
    except ValueError:
        return None


def _nam_tuong_doi(frame: Any, hom_nay: date) -> Optional[int]:
    """Absolute year a ngay_ten frame names relatively, else None.

    Reads nam_nguyen_van first, then nguyen_van (calendar-month frames
    carry the phrase only there). An absolute year (>= 1000) anywhere
    wins and no relative reading applies. Raises HoiLai
    'nam_tuong_doi_la' when a year phrase is present but unreadable
    (a count in words, or a year word layer 1 does not know).
    """
    if not isinstance(frame, dict):
        return None
    texts: List[str] = []
    for k in ("nam_nguyen_van", "nguyen_van"):
        v = frame.get(k)
        if isinstance(v, str) and v.strip():
            texts.append(" ".join(v.strip().lower().split()))
    if not texts:
        return None
    if any(n >= 1000 for t in texts for n in _ints(t)):
        return None
    for t in texts:
        if _dem_nam_bang_chu(t):
            raise HoiLai("nam_tuong_doi_la")
    for t in texts:
        n = _dem_nam_bang_so(t)
        if n is not None:
            if 1 <= n <= 200:
                return hom_nay.year - n
            raise HoiLai("nam_tuong_doi_la")
    for t in texts:
        y = _nam_td_tu_find(t, hom_nay)
        if y is not None:
            return y
    nam_txt = frame.get("nam_nguyen_van")
    if isinstance(nam_txt, str) and nam_txt.strip():
        # Layer 1 keeps a bare next-year phrase ambiguous on raw text,
        # but a year FIELD holding exactly that phrase is a year phrase.
        if time_expressions._NAM_SAU_KHONG_DAU.fullmatch(
                " ".join(nam_txt.strip().lower().split())):
            return hom_nay.year + 1
        if _nam_truoc_thuan(" ".join(nam_txt.strip().lower().split())):
            return hom_nay.year - 1
        if (any(c.isalpha() for c in nam_txt)
                and "nam" not in _parse_truong(nam_txt, "nam")):
            raise HoiLai("nam_tuong_doi_la")
        return None
    full = " ".join(str(frame.get("nguyen_van") or "").strip().lower().split())
    best: Optional[Tuple[int, str]] = None
    for u in sorted(_don_vi_nam() + _don_vi_nam_en(), key=len, reverse=True):
        i = full.rfind(u)
        if i >= 0 and (best is None or i > best[0]):
            best = (i, u)
    if best is not None:
        rest = full[best[0] + len(best[1]):].strip(" .,;:()")
        if rest and any(c.isalpha() for c in rest):
            raise HoiLai("nam_tuong_doi_la")
    return None


def _gop_ngay_thang(frame: Any, hom_nay: Optional[date] = None) -> Dict[str, int]:
    """Day/month/year digits a ngay_ten frame names, from its own fields.

    With hom_nay given, a relative year named by the frame overrides the
    digit parse: the digit in front of the year word is the month or the
    count, never the year itself.
    """
    gop: Dict[str, int] = {}
    for truong, vai in (("ngay_nguyen_van", "ngay"), ("thang_nguyen_van", "thang"), ("nam_nguyen_van", "nam")):
        for k, v in _parse_truong(frame.get(truong), vai).items():
            gop.setdefault(k, v)
    for k, v in _parse_truong(frame.get("nguyen_van"), None).items():
        gop.setdefault(k, v)
    if hom_nay is not None and isinstance(frame, dict):
        nam_td = _nam_tuong_doi(frame, hom_nay)
        if nam_td is not None:
            gop["nam"] = nam_td
    return gop


def _ngay_cuoi_thang(frame: Any, rg: Tuple[date, date]) -> Optional[date]:
    """Closing day of the month a ngay_ten frame names, or None.

    Only a month with no specific day qualifies: a named day keeps its own
    date and a year-only frame has no month to close. The year comes from
    the already-resolved range, so the missing-year rule is not re-applied.
    """
    gop = _gop_ngay_thang(frame)
    if gop.get("thang") is None or gop.get("ngay") is not None:
        return None
    nam, thang = rg[0].year, rg[0].month
    try:
        return time_expressions._month_range(nam, thang)[1]  # shared hub (B64-8)
    except ValueError:
        return None


def _ngay_ten_range(frame: Any, hom_nay: date, cat: bool, nam_thieu: str = "qua_khu_gan_nhat") -> Optional[Tuple[date, date]]:
    if not isinstance(frame, dict):
        return None
    gop = _gop_ngay_thang(frame, hom_nay)
    ngay, thang, nam = gop.get("ngay"), gop.get("thang"), gop.get("nam")
    # E900: a verbatim naming exactly one quarter (shared _TOK_QUY)
    # reads as that quarter, never as the month the slash spelling
    # suggests ('quy 4/2025' parses as month 4) nor as the whole
    # year (a split {token, nam} frame has no month/day for the
    # field path). A relative-year hit wins first (it already
    # carries its year); otherwise the year beside the token gives
    # the quarter through the shared _quarter_range. A token naming
    # no real quarter ('quy 5') names no period at all: fail closed,
    # never the whole year.
    _nv = frame.get("nguyen_van")
    if isinstance(_nv, str):
        _ms = list(time_expressions._TOK_QUY.finditer(_nv))
        if len(_ms) == 1:
            _q = time_expressions._so_ky(_ms[0], "quy")
            if not (isinstance(_q, int) and 1 <= _q <= 4):
                return None
            _pr = _relative_period_range(_nv, hom_nay)
            if _pr is not None:
                return _cat_mo(_pr[0], _pr[1], hom_nay, cat)
            if nam is not None:
                _a, _b = time_expressions._quarter_range(nam, _q)
                return _cat_mo(_a, _b, hom_nay, cat)
    # E814: a consecutive-year span (nam_cuoi from _parse_truong) is the
    # whole span 01/01 first year .. 31/12 last year, cut to today by the
    # existing open-period law; a month/day beside it has no year to
    # attach to, so ask back instead of guessing.
    if gop.get("nam_cuoi") is not None:
        if thang is not None or ngay is not None:
            raise HoiLai("khong_ro")
        return _cat_mo(date(nam, 1, 1), date(gop["nam_cuoi"], 12, 31), hom_nay, cat)
    if ngay is None:
        # GS E508: the whole phrase is one period shifted by a relative
        # year ('thang nay nam truoc', 'quy 4 nam truoc'): layer 1 has
        # already resolved it through _relative_year_hit. A numbered month
        # inside the period keeps it; one outside contradicts the hit
        # and the field path below decides instead.
        pr = _relative_period_range(frame.get("nguyen_van"), hom_nay)
        if pr is not None and (thang is None or pr[0].month <= thang <= pr[1].month):
            return _cat_mo(pr[0], pr[1], hom_nay, cat)
    if nam is not None and thang is not None and ngay is not None:
        try:
            d = date(nam, thang, ngay)
        except ValueError:
            return None
        return d, d
    if nam is not None and thang is not None:
        frm, to = _thang_range(nam, thang)
        return _cat_mo(frm, to, hom_nay, cat)
    if thang is not None and ngay is not None:
        def _lam_ngay(y: int) -> Optional[Tuple[date, date]]:
            try:
                d = date(y, thang, ngay)
            except ValueError:
                return None
            return d, d

        return _suy_nam_thieu(_lam_ngay, hom_nay, nam_thieu)
    if nam is not None and thang is None and ngay is None:
        frm, to = date(nam, 1, 1), date(nam, 12, 31)
        return _cat_mo(frm, to, hom_nay, cat)
    if thang is not None and nam is None and ngay is None:
        rg = _suy_nam_thieu(lambda y: _thang_range(y, thang), hom_nay, nam_thieu)
        if rg is None:
            return None
        return _cat_mo(rg[0], rg[1], hom_nay, cat)
    return None


def _ngay_cua(frame_ngay: Any, hom_nay: date, cat: bool, nam_thieu: str = "qua_khu_gan_nhat") -> Optional[date]:
    if not isinstance(frame_ngay, dict):
        return None
    if frame_ngay.get("kieu") == "ngay_ten" or any(k in frame_ngay for k in ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van")):
        rg = _ngay_ten_range(frame_ngay, hom_nay, cat, nam_thieu)
        return rg[0] if rg and rg[0] == rg[1] else None
    vi_tri = str(frame_ngay.get("vi_tri") or "").strip()
    if vi_tri == "nay":
        return hom_nay
    if vi_tri == "truoc":
        return hom_nay - timedelta(days=1)
    if vi_tri == "truoc_nua":
        return hom_nay - timedelta(days=2)
    return None



# ------------------------------------------------------------------ 3.2-R v4: deterministic normalization of real-LLM frames
# The real LLM oscillates between branches for the same phrase (absolute dates
# squeezed into ky_lich, period starts marked vi_tri=truoc, counted spans read as
# ky_lich, morning phrases read as a plain calendar day or as an hour start).
# doi_moc normalizes those branches here, using only the frame's own *_nguyen_van
# strings plus the shared parsers above (_parse_truong, _thang_tu_ten, _ints) and
# the word lists in config/thoi_gian_ghep.yaml. Anything not matched keeps the
# old path; anything ambiguous still ends in HoiLai, never a guessed mark.

def _van_ban(s: Any) -> str:
    if not isinstance(s, str):
        return ""
    return " ".join(s.strip().lower().split())


def _bot_cum(t: str, cums: Any) -> str:
    """Remove every occurrence of each configured phrase (longest first)."""
    for v in sorted((str(x).strip().lower() for x in (cums or []) if str(x).strip()), key=len, reverse=True):
        t = t.replace(v, " ")
    return " ".join(t.split())


def _la_cum_buoi_sang(s: Any) -> bool:
    """True when the phrase is ONLY a morning day-part plus today/now words
    (config buoi_sang + tu_hom_nay + tu_bay_gio): 'sang nay', 'this morning',
    'sang gio', or the Korean word for morning alone. Such a start means
    shift start (CHO-Q2), not an hour."""
    t = _van_ban(s)
    if not t:
        return False
    cfg = _cau_hinh_gio()
    sang = cfg.get("buoi_sang") or []
    if not any(str(x).strip().lower() in t for x in sang if str(x).strip()):
        return False
    con = _bot_cum(t, sang)
    con = _bot_cum(con, cfg.get("tu_hom_nay"))
    con = _bot_cum(con, cfg.get("tu_bay_gio"))
    return con == ""


def _don_vi_dau_ky(s: Any) -> Optional[str]:
    """Unit whose period-start phrase ('dau thang', 'start of the quarter',
    or its Korean equivalent) appears in the phrase, else None. A period
    start is the CURRENT
    period (vi_tri nay), whatever vi_tri the LLM wrote."""
    t = _van_ban(s)
    if not t:
        return None
    dau_ky = _cau_hinh_gio().get("dau_ky") or {}
    for don_vi in ("tuan", "thang", "quy", "nam"):
        for v in (dau_ky.get(don_vi) or []):
            if str(v).strip().lower() in t:
                return don_vi
    return None


def _thu_cua_cum(s: Any) -> Optional[int]:
    """Weekday (Mon=0) named by the phrase ('Monday', 'thu hai', or the Korean
    weekday name), else None."""
    t = _van_ban(s)
    if not t:
        return None
    for wd, names in (_cau_hinh_gio().get("ten_thu") or {}).items():
        for v in names:
            if any(ord(ch) >= 0xAC00 for ch in v):
                if v in t:
                    return wd
            elif re.search(r"(?<![a-z])" + re.escape(v) + r"(?![a-z])", t):
                return wd
    return None


def _phan_tuyet_doi(frame: Any) -> Dict[str, int]:
    """Absolute date parts named inside a ky_lich phrase, read with the shared
    field parser: 'thang 9 nam 2025' -> {thang, nam}; '1/10' -> {ngay, thang};
    'November' -> {thang}. Empty when the phrase names no absolute part."""
    if not isinstance(frame, dict):
        return {}
    parts = _parse_truong(frame.get("nguyen_van"), None)
    if "thang" in parts or "ngay" in parts or int(parts.get("nam") or 0) >= 1000:
        return parts
    return {}


def _co_dau_truoc_nua(s: Any) -> bool:
    t = _van_ban(s)
    return bool(t) and any(str(v).strip().lower() in t for v in (_cau_hinh_gio().get("dau_truoc_nua") or []) if str(v).strip())


def _cac_khop(t: str, words: Any) -> List[Tuple[str, int, int]]:
    """Every occurrence of each configured word in text t, as (word, start, end).
    Pure-ASCII words match on letter boundaries; other words match as plain
    substrings (their letters already separate them from neighbours)."""
    out: List[Tuple[str, int, int]] = []
    for v in (words or []):
        w = str(v).strip().lower()
        if not w:
            continue
        if w.isascii():
            for m in re.finditer(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t):
                out.append((w, m.start(), m.end()))
        else:
            i = t.find(w)
            while i >= 0:
                out.append((w, i, i + len(w)))
                i = t.find(w, i + 1)
    return out


def _tim_tu(t: str, words: Any) -> Optional[Tuple[str, int, int]]:
    """Best occurrence of a configured word in t: longest word wins, then earliest."""
    hits = _cac_khop(t, words)
    if not hits:
        return None
    return max(hits, key=lambda h: (len(h[0]), -h[1]))


def relative_day_position(text: Any) -> Optional[str]:
    """Position (nay / truoc / truoc_nua) named by a relative-day word in the
    text, from the shared ngay_tuong_doi table, else None. The word in the
    text decides; an LLM-written vi_tri that disagrees is not trusted."""
    t = _van_ban(text)
    if not t:
        return None
    bang = _cau_hinh_gio().get("ngay_tuong_doi") or {}
    hits: List[Tuple[int, int, str]] = []
    for vi_tri in ("nay", "truoc", "truoc_nua"):
        for w, s, _e in _cac_khop(t, bang.get(vi_tri) or []):
            hits.append((len(w), -s, vi_tri))
    if not hits:
        return None
    return max(hits)[2]


def day_part_kind(text: Any) -> Optional[str]:
    """'sang' when the text names the morning day-part, 'khac' for another
    day-part (afternoon / evening), else None. Word lists live in the shared
    config (buoi_sang / buoi_khac)."""
    t = _van_ban(text)
    if not t:
        return None
    cfg = _cau_hinh_gio()
    if _tim_tu(t, cfg.get("buoi_sang") or []):
        return "sang"
    if _tim_tu(t, cfg.get("buoi_khac") or []):
        return "khac"
    return None


def has_day_anchor(frame: Any) -> bool:
    """True when a calendar-day frame's own phrase carries real day evidence:
    a weekday name, an absolute date part, a period-start phrase, a counted
    span, or a morning-only phrase. A frame with none of these but a relative
    position was invented by the model, not read from the text."""
    if not isinstance(frame, dict):
        return False
    return (_thu_cua_cum(frame.get("nguyen_van")) is not None
            or bool(_phan_tuyet_doi(frame))
            or _don_vi_dau_ky(frame.get("nguyen_van")) is not None
            or _la_khoang_dem(frame)
            or _la_cum_buoi_sang(frame.get("nguyen_van")))


def _span_quanh(t: str, core: Tuple[int, int], before_words: Any, after_words: Any,
                gap: int = 12) -> Tuple[int, int]:
    """Widen a (start, end) span to a neighbouring marker word on either side
    when one sits within `gap` characters, keeping the text between them."""
    s, e = core
    for _w, bs, be in _cac_khop(t, before_words):
        if be <= s and s - be <= gap:
            s = min(s, bs)
    for _w, bs, be in _cac_khop(t, after_words):
        if bs >= e and bs - e <= gap:
            e = max(e, be)
    return s, e


def _khung_trong_ngay_tu(nguyen_van: str, rel: Optional[str], bat_dau: str = "dau_ca") -> Dict[str, Any]:
    vt = rel or "nay"
    return {"kieu": "trong_ngay", "nguyen_van": nguyen_van, "ngay": {"vi_tri": vt},
            "bat_dau": bat_dau, "ket_thuc": "bay_gio" if vt == "nay" else "het_ca"}


def _gio_tai(t: str, pos: int) -> Optional[Tuple[str, int, bool]]:
    """Read one clock hour whose number starts at pos: the number, an optional
    hour unit and minutes (config don_vi_gio), an optional am/pm suffix or
    day-part suffix (config). Returns (HH:MM, end, marked) where marked says
    the hour carried a unit / colon / suffix (a bare number is unmarked), or
    None when the shared hour parser cannot read it with certainty, including
    an hour standing next to a day-part word it cannot read."""
    got = _gio_tai_chi_tiet(t, pos)
    return None if got == _BUOI_KHONG_DOC else got


# Marker from _gio_tai_chi_tiet: the hour stands next to a day-part word the
# parser cannot read (config buoi_khong_doc), so it must not be read without it.
_BUOI_KHONG_DOC = "buoi_khong_doc"


def _ke_buoi_khong_doc(t: str, start: int, end: int) -> bool:
    """True when a day-part word the parser cannot read (config
    buoi_khong_doc: '10h dem', '12h trua', Korean evening / night words
    before the hour) sits right after end or right before start."""
    words = _cau_hinh_gio().get("buoi_khong_doc") or []
    for _w, s, e in _cac_khop(t, words):
        if s >= end and not t[end:s].strip():
            return True
        if e <= start and not t[e:start].strip():
            return True
    return False


def _ke_buoi_trua(t: str, start: int, end: int) -> bool:
    """True when a noon word (config buoi_trua_12, GS E447 L2) sits right
    after end or right before start. _parse_gio reads it only at hour 12,
    so next to any other hour the hour must not be read without it."""
    words = _cau_hinh_gio().get("buoi_trua_12") or []
    for _w, s, e in _cac_khop(t, words):
        if s >= end and not t[end:s].strip():
            return True
        if e <= start and not t[e:start].strip():
            return True
    return False


def _ket_thuc_gio_co_ban(t: str, pos: int) -> Optional[int]:
    """End index of the bare hour at pos: digits, an optional colon
    minutes part, an hour unit and optional minutes plus a minute unit
    (config don_vi_gio). Stops before any day-part suffix, so callers can
    tell a word next to the hour apart from one the span already carries."""
    m = re.match(r"\d{1,2}(?::\d{2})?", t[pos:])
    if not m:
        return None
    core = m.group(0)
    end = pos + len(core)
    if ":" in core:
        return end
    cfg = _cau_hinh_gio()
    gio_cfg = cfg.get("gio") or {}
    units = sorted((str(x).strip().lower() for x in (gio_cfg.get("gio") or []) if str(x).strip()),
                   key=len, reverse=True)
    seg = t[end:end + 6]
    body = seg.lstrip()
    for u in units:
        if body.startswith(u):
            end += (len(seg) - len(body)) + len(u)
            break
    else:
        return end
    seg = t[end:end + 6]
    body = seg.lstrip()
    m2 = re.match(r"\d{1,2}", body)
    if m2:
        end += (len(seg) - len(body)) + len(m2.group(0))
        seg = t[end:end + 5]
        body = seg.lstrip()
        for u in (str(x).strip().lower() for x in (gio_cfg.get("phut") or []) if str(x).strip()):
            if body.startswith(u):
                end += (len(seg) - len(body)) + len(u)
                break
    return end


def _ke_buoi_doc_duoc(t: str, pos: int, span: Any, gio_span: Any) -> bool:
    """True when a day-part word the hour parser CAN read (config
    dau_buoi_truoc_gio / hau_to_gio / hau_to_buoi: exactly the words
    _parse_gio reads) sits right before pos or right after the bare hour,
    but the span does not carry it, AND reading the hour with that word
    would change its value (gio_span). The span is the model's own record
    of the day part, so a dropped word that changes the hour means the hour
    must not be read as a bare hour: the caller asks back instead of
    guessing AM/PM. A dropped morning word that leaves the value unchanged
    ('7h sang' is still 07:00, a Korean morning prefix before 9 is still
    09:00) keeps the bare reading, as does a word already in the span.
    A day-part word that is also a range-separator head (config
    dau_khoang_gio, matched the same way _cac_khop matches) counts only
    when it cannot be the separator: when the text after it is a now-word,
    a second hour, or nothing with no separator before the hour, it is
    read as the separator and skipped."""
    cfg = _cau_hinh_gio()
    words: List[str] = []
    for grp in (cfg.get("truoc") or {}, cfg.get("hau") or {}, cfg.get("hau_buoi") or {}):
        for vals in grp.values():
            words.extend(str(x).strip().lower() for x in (vals or []) if str(x).strip())
    if not words:
        return False
    span_words = {w for w, _s, _e in _cac_khop(_van_ban(span), words)}
    end = _ket_thuc_gio_co_ban(t, pos)
    if end is None:
        return False
    core = t[pos:end]
    for w, s, e in _cac_khop(t, words):
        if w in span_words:
            continue
        before = e <= pos and not t[e:pos].strip()
        after = s >= end and not t[end:s].strip()
        if not before and not after:
            continue
        # KHOAN-E962 (f): the evening word ('toi' / 't\u1ed1i') standing
        # right after the hour belongs to the whole hour range, read at
        # range level by _doi_toi_khung; it must not flag the bare hour
        # here. Before an hour it reads through _parse_gio like 'toi'
        # (the connector strip knows only 'toi', so it is normalized
        # to 'toi' in the candidate below).
        if w in ("toi", "t\u1ed1i") and after:
            continue
        seps = cfg.get("dau_khoang_gio") or []
        if any(hw == w and hs == 0 and he == len(w) for hw, hs, he in _cac_khop(w, seps)):
            rest = t[e:].strip()
            now_words = [str(x).strip().lower() for x in ((cfg.get("tu_bay_gio") or []) + (cfg.get("tu_hom_nay") or [])) if str(x).strip()]
            if not rest:
                if not _cac_khop(t[:pos], seps):
                    continue
            elif rest[0].isdigit():
                continue
            elif any(rest == nw or rest.startswith(nw + " ") or (w + " " + rest) == nw or (w + " " + rest).startswith(nw + " ") for nw in now_words):
                continue
        w_gio = "toi" if w == "t\u1ed1i" else w
        cand = (w_gio + " " + core) if before else (core + " " + w_gio)
        val = _parse_gio(cand)
        if val is None or val != gio_span:
            return True
    return False


def _gio_tai_chi_tiet(t: str, pos: int) -> Any:
    """_gio_tai, but an hour next to an unreadable day-part word returns
    _BUOI_KHONG_DOC instead of None, so callers can tell 'ask back' apart
    from 'no hour here'."""
    cfg = _cau_hinh_gio()
    m = re.match(r"\d{1,2}(?::\d{2})?", t[pos:])
    if not m:
        return None
    core = m.group(0)
    end = pos + len(core)
    marked = ":" in core
    if not marked:
        gio_cfg = cfg.get("gio") or {}
        units = sorted((str(x).strip().lower() for x in (gio_cfg.get("gio") or []) if str(x).strip()),
                       key=len, reverse=True)
        seg = t[end:end + 6]
        body = seg.lstrip()
        for u in units:
            if body.startswith(u):
                end += (len(seg) - len(body)) + len(u)
                marked = True
                break
        if marked:
            seg = t[end:end + 6]
            body = seg.lstrip()
            m2 = re.match(r"\d{1,2}", body)
            if m2:
                end += (len(seg) - len(body)) + len(m2.group(0))
                seg = t[end:end + 5]
                body = seg.lstrip()
                for u in (str(x).strip().lower() for x in (gio_cfg.get("phut") or []) if str(x).strip()):
                    if body.startswith(u):
                        end += (len(seg) - len(body)) + len(u)
                        break
    seg = t[end:end + 8]
    body = seg.lstrip()
    suffixes = [str(x).strip().lower() for grp in ((cfg.get("hau") or {}), (cfg.get("hau_buoi") or {}))
                for vals in grp.values() for x in (vals or []) if str(x).strip()]
    for v in sorted(suffixes, key=len, reverse=True):
        if body.startswith(v):
            end += (len(seg) - len(body)) + len(v)
            marked = True
            break
    if _ke_buoi_khong_doc(t, pos, end):
        return _BUOI_KHONG_DOC
    raw = t[pos:end]
    for w in sorted((str(x).strip().lower() for x in (cfg.get("dau_moc_keo_dai") or []) if str(x).strip()),
                    key=len, reverse=True):
        while raw.rstrip().endswith(w):
            raw = raw.rstrip()[: -len(w)]
    gio = _parse_gio(raw.strip())
    if gio is None:
        return None
    if _ke_buoi_trua(t, pos, end) and int(gio[:2]) != 12:
        return _BUOI_KHONG_DOC
    return gio, end, marked


def _gio_khung(span: Any, cum: Any) -> Optional[str]:
    """Hour of an intraday frame's start/end span (_parse_gio), or None when
    the span's hour stands in the frame's own phrase (nguyen_van) next to a
    day-part word the span dropped: an unreadable word ('10h' inside '10h
    dem', '7' plus the Korean hour particle after the Korean night word) or a readable word whose
    reading would change the hour ('7h' inside '7h tối', '7' plus the Korean hour particle after the Korean evening word,
    '7' before 'in the evening'). The caller then asks back instead of
    reading the hour without its word. The word is never re-read to infer
    AM/PM here: a readable word in the span itself keeps the span's
    reading, a dropped morning word that leaves the value unchanged keeps
    the bare-hour reading, and a day-part word that is also a
    range-separator head in separator position keeps the bare-hour reading."""
    gio = _parse_gio(span)
    s, t = _van_ban(span), _van_ban(cum)
    if gio is None or not s or not t:
        return gio
    m = re.search(r"\d", s)
    if not m:
        return gio
    i = t.find(s)
    while i >= 0:
        pos = i + m.start()
        if pos == 0 or not t[pos - 1].isdigit():
            if _gio_tai_chi_tiet(t, pos) == _BUOI_KHONG_DOC:
                return None
            if _ke_buoi_doc_duoc(t, pos, span, gio):
                return None
        i = t.find(s, i + 1)
    return gio


def _span_pm(span: Any) -> bool:
    """True when the span's own text carries a readable PM day-part: the
    shared parser reads its first hour as raw + 12 with raw < 12 ('8h toi'
    -> 20:00, '9 pm' -> 21:00, a Korean PM prefix + 9 -> 21:00). The day
    part is read from the ticket's own hour field only, never from the
    question text (the _gio_khung no-re-read rule stays)."""
    hour = _parse_gio(span)
    if hour is None:
        return False
    nums = _ints(span)
    return bool(nums) and nums[0] < 12 and int(hour[:2]) == nums[0] + 12


def _span_bare_hour(span: Any) -> Optional[str]:
    """The span's bare-hour reading ('HH:MM') when the span itself carries
    no day-part word at all: the shared parser reads its first hour at its
    face value (raw < 12, minutes kept). A span carrying any readable
    day-part word (the same config words _parse_gio reads, before or after
    the hour) is not bare, and an unreadable span is not bare either."""
    hour = _parse_gio(span)
    if hour is None:
        return None
    nums = _ints(span)
    if not nums or nums[0] >= 12 or int(hour[:2]) != nums[0]:
        return None
    cfg = _cau_hinh_gio()
    words: List[str] = []
    for grp in (cfg.get("truoc") or {}, cfg.get("hau") or {}, cfg.get("hau_buoi") or {}):
        for vals in grp.values():
            words.extend(str(x).strip().lower() for x in (vals or []) if str(x).strip())
    if words and _cac_khop(_van_ban(span), words):
        return None
    return hour


def _span_pm_suffix(span: Any) -> bool:
    """True when the span's PM day-part is a suffix (the word sits after
    the hour core: '7h toi', '6 pm'), as opposed to a prefix before the
    hour (the Korean PM words). Detection reuses the shared parser's own
    word groups (config hau / hau_buoi, PM side only)."""
    if not _span_pm(span):
        return False
    t = _van_ban(span)
    m = re.search(r"\d", t)
    if not m:
        return False
    end = _ket_thuc_gio_co_ban(t, m.start())
    if end is None:
        return False
    cfg = _cau_hinh_gio()
    words: List[str] = []
    for grp in (cfg.get("hau") or {}, cfg.get("hau_buoi") or {}):
        words.extend(str(x).strip().lower() for x in (grp.get("pm") or []) if str(x).strip())
    return bool(words and _cac_khop(t[end:], words))


def _moc_gio_gia_tri(text: Any) -> Optional[Tuple[int, Optional[int]]]:
    """First hour mark in a span/phrase text: (hour, minutes or None)."""
    if not isinstance(text, str):
        return None
    m = re.search(r"(\d{1,2})(?:[.:](\d{2})|h(\d{2}))?", text)
    if not m:
        return None
    try:
        gio = int(m.group(1))
    except (TypeError, ValueError):
        return None
    phut = m.group(2) or m.group(3)
    try:
        return gio, (int(phut) if phut is not None else None)
    except (TypeError, ValueError):
        return None


def _them_moc_gio(nguyen_van: Any, span_tu: Any, span_den: Any) -> bool:
    """True when the frame phrase holds a third hour mark the two hour spans
    do not declare (KHOAN-E962 (e)): '7h~9h~11h' must ask back, never
    swallow the third mark. Only hour tokens carrying a unit (h / gio /
    gi\u1edd / the Korean hour particle), a colon, or minutes count, so bare date digits ('ngay 20')
    never trigger it. A token is covered when one span names the same hour
    (and the same minutes, when the token carries minutes). Reads only the
    ticket's own phrase and hour spans, never the raw question."""
    t = _van_ban(nguyen_van)
    if not t:
        return False
    t = t.translate(str.maketrans("\uff10\uff11\uff12\uff13\uff14\uff15\uff16\uff17\uff18\uff19\uff48", "0123456789h"))
    spans = []
    for sp in (span_tu, span_den):
        s = _van_ban(sp)
        if s:
            spans.append(_moc_gio_gia_tri(s.translate(
                str.maketrans("\uff10\uff11\uff12\uff13\uff14\uff15\uff16\uff17\uff18\uff19\uff48", "0123456789h"))))
    spans = [s for s in spans if s is not None]
    if not spans:
        return False
    for tok in re.findall(r"\d{1,2}(?:[.:]\d{2}|h\d{2}|\s*(?:h|gio|gi\u1edd|\uc2dc))", t):
        val = _moc_gio_gia_tri(tok)
        if val is None:
            continue
        gio, phut = val
        covered = False
        for sgio, sphut in spans:
            if sgio == gio and (phut is None or sphut == phut):
                covered = True
                break
        if not covered:
            return True
    return False


_TOI_TOI = ("t\u1ed1i", "toi")
_TOI_DAI_TU_TRUOC = ("c\u1ee7a", "cua", "cho")
_TOI_DAI_TU_SAU = ("mu\u1ed1n", "muon")


def _doi_toi_khung(gio_tu: str, gio_den: str, tg: Any) -> Tuple[str, str]:
    """Q1 evening read at range level (KHOAN-E962 (f)): the word 'toi' /
    't\u1ed1i' standing right before the start hour or right after the end hour
    of the frame's own phrase is the evening word, so both ends read PM
    (+12h when below 12). A pronoun phrase ('c\u1ee7a toi', 'cho toi', 'toi
    mu\u1ed1n') never shifts. Only this Vietnamese word shifts here: other
    day-part words stay with the span-level sharing (E442), so a Korean
    range-head PM prefix still asks back. Reads only the ticket's own
    phrase and hour spans, never the raw question."""
    if not isinstance(tg, dict):
        return gio_tu, gio_den
    phrase = _van_ban(tg.get("nguyen_van"))
    span_tu = _van_ban(tg.get("gio_bat_dau_nguyen_van"))
    span_den = _van_ban(tg.get("gio_ket_thuc_nguyen_van"))
    if not phrase or not span_tu or not span_den:
        return gio_tu, gio_den
    shift = False
    i = phrase.find(span_tu)
    if i >= 0:
        truoc = phrase[:i].split()
        if truoc and truoc[-1] in _TOI_TOI:
            if len(truoc) < 2 or truoc[-2] not in _TOI_DAI_TU_TRUOC:
                shift = True
        if not shift and span_tu.split() and span_tu.split()[0] in _TOI_TOI:
            shift = True
    if not shift:
        j = phrase.find(span_den)
        if j >= 0:
            sau = phrase[j + len(span_den):].split()
            if sau and sau[0] in _TOI_TOI:
                if len(sau) < 2 or sau[1] not in _TOI_DAI_TU_SAU:
                    shift = True
    if not shift:
        return gio_tu, gio_den

    def _pm(h: Any) -> Any:
        try:
            hh, mm = int(str(h)[:2]), int(str(h)[3:5])
        except (TypeError, ValueError):
            return h
        return "%02d:%02d" % (hh + 12, mm) if hh < 12 else h
    return _pm(gio_tu), _pm(gio_den)


def _share_day_part(start_hour: str, end_hour: str, start_span: Any, end_span: Any, phrase: Any) -> Tuple[str, str]:
    """Shared day-part at range level (owner Q16, kho-du-lieu-MES.md): an
    intraday hour range whose one end carries an afternoon / evening
    day-part ('chieu nay', 'this evening', a Korean PM word) reads a bare
    hour (< 12) at the other end in the same day-part (+12h): '7 to 8h toi'
    is 19:00-20:00, not 07:00-20:00. The day-part comes from the other
    end's own ticket field (gio_*_nguyen_van), never re-read from the raw
    question. The shift applies only when the shifted pair still starts
    at or before its end on the same day; otherwise the pair is returned
    unchanged, so the bare end keeps its old reading (or its ask-back).
    Both ends bare, or both carrying a day-part, are unchanged.
    Start-end donor, one guard (E442, no code spreading): a PM word that
    PREFIXES the start hour (the Korean range-head shape) or that the
    frame's own phrase does not attach to the start hour verbatim is a
    copied day-part, not a stated one: the bare end is not shifted and
    the old ask-back stands. A suffix day-part the phrase itself places
    on the start hour ('7h toi den 9h') is stated, so the end shares it."""
    if _span_pm(end_span) and _span_bare_hour(start_span) == start_hour:
        cand = "%02d:%s" % (int(start_hour[:2]) + 12, start_hour[3:])
        if cand <= end_hour:
            return cand, end_hour
    elif _span_pm(start_span) and _span_bare_hour(end_span) == end_hour:
        s, t = _van_ban(start_span), _van_ban(phrase)
        if _span_pm_suffix(start_span) and s and s in t:
            cand = "%02d:%s" % (int(end_hour[:2]) + 12, end_hour[3:])
            if start_hour <= cand:
                return start_hour, cand
    return start_hour, end_hour


def _tien_to_buoi(t: str, pos: int) -> int:
    """Start of a day-part prefix word (config dau_buoi_truoc_gio) sitting
    directly before pos, else pos itself."""
    truoc = _cau_hinh_gio().get("truoc") or {}
    head = t[:pos].rstrip()
    for vals in truoc.values():
        for v in (str(x).strip().lower() for x in (vals or []) if str(x).strip()):
            if head.endswith(v) and (len(head) == len(v) or head[-len(v) - 1] == " "):
                return len(head) - len(v)
    return pos


def has_clock_hour(texts: List[str]) -> bool:
    """True when any text carries a marked clock hour (a number the shared
    parser reads as an hour because it carries a unit, a colon, or an am/pm
    or day-part suffix). A bare number is not clock evidence."""
    num_re = r"(?<![\d/])\d{1,2}(?::\d{2})?(?![\d/])"
    for text in texts:
        t = _van_ban(text)
        if not t:
            continue
        for m in re.finditer(num_re, t):
            got = _gio_tai_chi_tiet(t, m.start())
            # An hour next to an unreadable day-part word is still a clock
            # hour (the word marks it); it just cannot be read, so ask back.
            if got == _BUOI_KHONG_DOC or (got is not None and got[2]):
                return True
    return False


def hour_range_in_text(text: Any) -> Optional[Dict[str, Any]]:
    """Intraday frame for a certain clock range in the text (round 3, class
    5b): two hours joined by a range separator (config dau_khoang_gio, or a
    dash when both hours are marked). Hours are read with the shared parser
    (_gio_tai / _parse_gio); a bare hour counts only next to a word
    separator. A reversed pair, a date part next to a slash, or anything
    unreadable returns None, so the caller asks back instead of guessing."""
    t = _van_ban(text)
    if not t:
        return None
    cfg = _cau_hinh_gio()
    seps = _cac_khop(t, cfg.get("dau_khoang_gio") or [])
    starts = [str(x).strip().lower() for x in (cfg.get("dau_moc_keo_dai") or []) if str(x).strip()]
    ends = [str(x).strip().lower() for x in (cfg.get("dau_khoang_gio") or []) if str(x).strip()]
    num_re = r"(?<![\d/])\d{1,2}(?::\d{2})?(?![\d/])"
    hours = []
    for m in re.finditer(num_re, t):
        got = _gio_tai_chi_tiet(t, m.start())
        if got == _BUOI_KHONG_DOC:
            # Never pair the hours around an unreadable one: ask back.
            return None
        if got is not None:
            hours.append((m.start(), got))
    for (p1, g1), (p2, g2) in zip(hours, hours[1:]):
        between = t[g1[1]:p2]
        word_sep = any(g1[1] <= s and e <= p2 for _w, s, e in seps)
        dash_sep = any(ch in "-\u2013~" for ch in between)
        # Korean form: the start marker hangs on the first hour and the end
        # marker on the second one, with nothing but that marker between.
        ko_form = (g1[2] and between.strip() in starts
                   and any(t[g2[1]:].lstrip().startswith(w) for w in ends))
        if not (word_sep or ko_form or (dash_sep and g1[2] and g2[2])):
            continue
        if not g1[0] < g2[0]:
            return None
        ls = _tien_to_buoi(t, p1)
        ps, pe = ls, g2[1]
        # A relative-day word attached to the range phrase (only range-start
        # markers or spaces between it and the hours) is part of the phrase:
        # keep it in nguyen_van, so a day the user NAMED stays visible to the
        # future guard in _doi_trong_ngay. A range with no day word attached
        # keeps the bare hour span (its frame day then comes from context).
        bang = cfg.get("ngay_tuong_doi") or {}
        for vi_tri in ("nay", "truoc", "truoc_nua"):
            for _w, s, e in _cac_khop(t, bang.get(vi_tri) or []):
                if e <= ps and not _bot_cum(t[e:ps], starts).strip(" ,"):
                    ps = s
                elif s >= pe and not t[pe:s].strip(" ,"):
                    pe = e
        return {"kieu": "trong_ngay", "nguyen_van": t[ps:pe],
                "ngay": {"vi_tri": relative_day_position(t) or "nay"},
                "bat_dau": "gio", "gio_bat_dau_nguyen_van": t[ls:g1[1]],
                "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": t[p2:g2[1]]}
    return None



def _whole_phrase_week_ask_back(frame: Any, hom_nay: date) -> bool:
    """True when the frame's whole phrase is one week entry layer 1 marks
    ask-back (a deictic or numbered week combined with a relative year).
    The entry must cover the whole phrase: a week named beside another
    period keeps the normal paths."""
    nv = frame.get("nguyen_van") if isinstance(frame, dict) else None
    if not isinstance(nv, str) or not nv.strip():
        return False
    try:
        hs = time_expressions.hieu_thoi_gian(nv, hom_nay)
    except Exception:  # noqa: BLE001 - unreadable phrase -> keep the normal paths
        return False
    if not isinstance(hs, list) or len(hs) != 1:
        return False
    x = hs[0]
    return (isinstance(x, dict) and x.get("loai") == "hoi_lai"
            and x.get("key") in ("this_week", "week")
            and " ".join(str(x.get("text") or "").strip().lower().split())
            == " ".join(nv.strip().lower().split()))


# PR-S2 (E40, H60): keys of time_expressions that name one calendar month ("thang 9", "9월", "thang 9 nam 2025").
_NAMED_MONTH_KEYS = ("month", "month_year", "month_last_year", "quarter_year")


def _names_calendar_month(frame: Any) -> bool:
    """True when the deterministic reader classifies the frame's own verbatim phrase as one named month.
    "Thang 9" holds a count and a unit word, but it names September, never "the last 9 months"; the
    user's words decide, whatever counted kind the model put on them."""
    nv = frame.get("nguyen_van") if isinstance(frame, dict) else None
    if not isinstance(nv, str) or not nv.strip():
        return False
    try:
        hit = time_expressions.find(nv)
    except Exception:  # noqa: BLE001 - unreadable phrase -> keep the model's kind
        return False
    return isinstance(hit, dict) and hit.get("key") in _NAMED_MONTH_KEYS


def _la_khoang_dem(frame: Any) -> bool:
    """True for a counted past span squeezed into ky_lich: the phrase holds a
    count plus the unit word of its own don_vi ('last 2 weeks', 'last 1 month').
    Those are gan_day, not the single previous calendar period."""
    if not isinstance(frame, dict) or str(frame.get("vi_tri") or "").strip() != "truoc":
        return False
    don_vi = str(frame.get("don_vi") or "").strip()
    t = _van_ban(frame.get("nguyen_van"))
    if not t or not _ints(t):
        return False
    words = ((_cau_hinh_gio().get("don_vi_dem") or {}).get(don_vi)) or []
    return any(re.search(r"(?<![a-z])" + re.escape(str(v).strip().lower()) + r"(?![a-z])", t)
               if str(v).isascii() else (str(v).strip().lower() in t)
               for v in words if str(v).strip())


def _khung_ngay_ten(frame: Any) -> Dict[str, Any]:
    """Build the ngay_ten frame for a phrase that names an absolute date/month.
    A 4-digit year is split into its own nam_nguyen_van first: parsed as one
    string, 'thang 9 nam 2025' would read the 9 before 'nam' as the year."""
    nv = frame.get("nguyen_van") if isinstance(frame, dict) else None
    if not isinstance(nv, str):
        return {"nguyen_van": nv}
    y4 = [n for n in _ints(nv) if n >= 1000]
    if not y4:
        return {"nguyen_van": nv}
    # E814: keep EVERY distinct year in nam_nguyen_van, so a span such as
    # 'nam 2024, 2025' reaches _parse_truong whole instead of losing all
    # but the first year here; one year keeps the old single-year shape.
    # E872: a cut year takes its own unit with it. Cutting only the digits
    # left a bare year unit behind, and _parse_truong then read that unit
    # before the month digit as year 9, blocking the month (used_spans)
    # so only the year survived. The units come from the shared
    # don_vi_ngay.nam list plus the English year words, never a new
    # table; one number takes at most its adjacent unit on either side.
    # The narrower cut is chosen over guarding _parse_truong, which every
    # caller shares and which must keep reading a legit unit-before-digit
    # year. V2: the cut uses plain string ops only, no regex at all:
    # str.find with a digit boundary finds the year, then startswith /
    # endswith on the lowered text (after stripping spaces) checks the
    # shared unit right after / before it. V1 built the same cut with
    # one re.sub from the unit list, which was a new time regex even
    # though the grep counter (literal time word on the re line) read 0.
    _dv = sorted(
        {str(_u).strip().lower() for _u in
         ((_cau_hinh_gio().get("ngay") or {}).get("nam") or []) + _don_vi_nam_en()
         if str(_u).strip()},
        key=len, reverse=True)

    def _cat_so_nam(text: str, y: int) -> str:
        s = str(y)
        low = text.lower()
        j = 0
        while True:
            j = low.find(s, j)
            if j < 0:
                return text
            if (j == 0 or not low[j - 1].isdigit()) and (
                    j + len(s) >= len(low) or not low[j + len(s)].isdigit()):
                break
            j += 1
        start = j
        end = j + len(s)
        k = end
        while k < len(text) and text[k].isspace():
            k += 1
        for u in _dv:
            if low.startswith(u, k):
                end = k + len(u)
                break
        k = start
        while k > 0 and text[k - 1].isspace():
            k -= 1
        for u in _dv:
            if low[:k].endswith(u):
                start = k - len(u)
                break
        return text[:start] + " " + text[end:]

    distinct = sorted(set(y4))
    if len(distinct) >= 2:
        text = nv
        for _y in distinct:
            text = _cat_so_nam(text, _y)
        return {"nguyen_van": text,
                "nam_nguyen_van": ", ".join(str(_y) for _y in distinct)}
    text = _cat_so_nam(nv, y4[0])
    return {"nguyen_van": text, "nam_nguyen_van": str(y4[0])}


def _pham_vi_ky_lich(frame: Dict[str, Any], hom_nay: date, cat: bool, nam_thieu: str) -> Optional[Tuple[date, date]]:
    """Range of a ky_lich (sub)frame after v4 normalization, in check order:
    weekday name -> that weekday's most recent date; absolute parts -> the named
    date/month (ngay_ten path); period-start phrase -> current period; a
    before-last marker -> vi_tri truoc_nua; otherwise the plain calendar range."""
    don_vi = frame.get("don_vi")
    vi_tri = str(frame.get("vi_tri") or "").strip()
    pr = _relative_period_range(frame.get("nguyen_van"), hom_nay)
    if pr is not None:
        # GS E508: the whole phrase is one period shifted by a relative
        # year; the frame's own don_vi/vi_tri (read from the deictic word
        # alone) must not pull it back to the current period.
        return _cat_mo(pr[0], pr[1], hom_nay, cat)
    if don_vi == "ngay":
        wd = _thu_cua_cum(frame.get("nguyen_van"))
        if wd is not None:
            d = hom_nay - timedelta(days=(hom_nay.weekday() - wd) % 7)
            return d, d
        rel = relative_day_position(frame.get("nguyen_van"))
        if rel is not None:
            vi_tri = rel
    if _phan_tuyet_doi(frame):
        return _ngay_ten_range(_khung_ngay_ten(frame), hom_nay, cat, nam_thieu)
    dv_dau = _don_vi_dau_ky(frame.get("nguyen_van"))
    if dv_dau is not None and dv_dau == don_vi:
        rg = _ky_lich_range(don_vi, "nay", hom_nay)
        return _cat_mo(rg[0], rg[1], hom_nay, cat) if rg else None
    if vi_tri == "truoc" and _co_dau_truoc_nua(frame.get("nguyen_van")):
        vi_tri = "truoc_nua"
    rg = _ky_lich_range(don_vi, vi_tri, hom_nay)
    return _cat_mo(rg[0], rg[1], hom_nay, cat) if rg else None


# ------------------------------------------------------------------ giai_khung dung chung
def giai_khung(bat_dau: Any, ket_thuc: Any, bay_gio: datetime, lich: Any = None, ngay: Any = None, da_kiem_tra: bool = False, day_start: Any = None):
    """Giai MOT khung thanh (ngay, gio_tu, gio_den, khung_sang). Ham cap module dung chung
    voi dem_serial_service (ban goc long trong chay()).
    bat_dau: "dau_ca" | datetime ISO | datetime; ket_thuc: "bay_gio" | trong | ISO | datetime.
    lich: ket qua lich_ca.doan_tu_api cho ngay do (hoac None / {"_loi": ...}); chi dung khi
    bat_dau = "dau_ca". ngay: ngay muc tieu (trong_ngay); vang -> ngay cua bay_gio.
    Loi -> HoiLai(khung_hong | khung_nhieu_ngay | khung_dao | chua_vao_ca)."""
    bg = bay_gio.astimezone(VN) if isinstance(bay_gio, datetime) and bay_gio.tzinfo is not None else bay_gio
    if not isinstance(bg, datetime):
        raise HoiLai("khung_hong", x=str(bay_gio)[:40])
    if ket_thuc in (None, "") or str(ket_thuc).strip().lower() == "bay_gio":
        t_den = bg
    else:
        t_den = _doc_dt_vn(ket_thuc)
        if t_den is None:
            raise HoiLai("khung_hong", x=str(ket_thuc)[:40])
    khung_sang = None
    if str(bat_dau or "").strip().lower() == "dau_ca":
        ngay_out = ngay if isinstance(ngay, date) else bg.date()
        if not da_kiem_tra and ngay_out != t_den.date():
            raise HoiLai("khung_nhieu_ngay")
        try:
            from app.adapters.dem_serial_service import moc_tu_sang as _moc
        except Exception:
            _moc = None
        if _moc is not None:
            khung_sang = _moc(lich, ngay_out, bg)
        else:
            gio_den0 = bg.strftime("%H:%M") if bg.date() == ngay_out else "23:59"
            khung_sang = {"gio_tu": _day_start_hhmm(), "gio_den": gio_den0, "nguon": "mac_dinh", "ten_ca": "",
                          "chua_vao_ca": bg.date() == ngay_out and gio_den0 <= _day_start_hhmm(),
                          "ngay": ngay_out, "rang_sang": bg.date() == ngay_out and bg.hour < 6}
        if not da_kiem_tra and khung_sang.get("chua_vao_ca"):
            raise HoiLai("chua_vao_ca", khung_sang=khung_sang)
        gio_tu = khung_sang["gio_tu"]
    elif str(bat_dau or "").strip().lower() == "current_shift":
        ngay_out = ngay if isinstance(ngay, date) else bg.date()
        try:
            from app.adapters.dem_serial_service import current_shift_start as _moc_current
        except Exception:
            _moc_current = None
        if _moc_current is not None:
            try:
                khung_sang = _moc_current(lich, ngay_out, bg, day_start)
            except Exception as _e_khong_co_ca:
                # GS E668 (2) + E673: the calendar says no shift is running
                # (the previous day's shift has ended and today has none).
                # Only that signal converts to the time ask-back, with the
                # same reason the dau_ca branch raises above; any other
                # error keeps the old behaviour (it reaches doi_moc, which
                # answers khong_ro). There is no running shift, so the
                # frame carries no start hour (gio_tu).
                if getattr(_e_khong_co_ca, "ly_do", None) == "chua_vao_ca":
                    raise HoiLai("chua_vao_ca", khung_sang={
                        "ngay": ngay_out,
                        "gio_den": bg.strftime("%H:%M") if bg.date() == ngay_out else "23:59",
                        "nguon": "lich", "ten_ca": "", "chua_vao_ca": True,
                        "rang_sang": bg.date() == ngay_out and bg.hour < 6,
                        "bat_dau_dt": None, "ket_thuc_dt": None}) from _e_khong_co_ca
                raise
        else:
            gio_den0 = bg.strftime("%H:%M") if bg.date() == ngay_out else "23:59"
            khung_sang = {"gio_tu": _day_start_hhmm(), "gio_den": gio_den0, "nguon": "mac_dinh", "ten_ca": "",
                          "chua_vao_ca": bg.date() == ngay_out and gio_den0 <= _day_start_hhmm(),
                          "ngay": ngay_out, "rang_sang": bg.date() == ngay_out and bg.hour < 6,
                          "bat_dau_dt": None, "ket_thuc_dt": None}
        if not da_kiem_tra and khung_sang.get("chua_vao_ca"):
            raise HoiLai("chua_vao_ca", khung_sang=khung_sang)
        start_dt = khung_sang.get("bat_dau_dt")
        if start_dt is None:
            start_dt = datetime(ngay_out.year, ngay_out.month, ngay_out.day,
                                int(khung_sang["gio_tu"][:2]), int(khung_sang["gio_tu"][3:5]), tzinfo=VN)
        _t_den = t_den if t_den.tzinfo is not None else t_den.replace(tzinfo=VN)
        if _t_den <= start_dt:
            raise HoiLai("khung_dao")
        if (_t_den.date() - start_dt.date()).days > 1:
            raise HoiLai("khung_nhieu_ngay")
        ngay_out = start_dt.date()
        gio_tu = khung_sang["gio_tu"]
    else:
        t_tu = _doc_dt_vn(bat_dau)
        if t_tu is None:
            raise HoiLai("khung_hong", x=str(bat_dau)[:40])
        ngay_out, gio_tu = t_tu.date(), t_tu.strftime("%H:%M")
    _la_current = str(bat_dau or "").strip().lower() == "current_shift"
    if not _la_current and not da_kiem_tra and t_den.date() != ngay_out:
        raise HoiLai("khung_nhieu_ngay")
    gio_den = t_den.strftime("%H:%M")
    if khung_sang is not None:
        khung_sang = dict(khung_sang)
        khung_sang["gio_den"] = gio_den
    if not _la_current and gio_den <= gio_tu:
        raise HoiLai("khung_dao")
    return ngay_out, gio_tu, gio_den, khung_sang


_giai_khung = giai_khung



# ------------------------------------------------------------------ doi_moc: phan chung
def _ket_qua(frm: date, to: date, do_chi_tiet: str, nguon: str, gio_tu: Any = None, gio_den: Any = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"from": frm.isoformat(), "to": to.isoformat(), "do_chi_tiet": do_chi_tiet, "nguon": nguon}
    if gio_tu:
        out["gio_tu"] = gio_tu
    if gio_den:
        out["gio_den"] = gio_den
    return out


def _loai_info(loai_so: Any) -> Dict[str, Any]:
    truc = _truc_loai_so()
    if not isinstance(loai_so, str) or loai_so not in truc or not isinstance(truc[loai_so], dict):
        raise HoiLai("loai_so_la")
    return truc[loai_so]


def _lich_ngay(lich: Any, ngay: date) -> Any:
    if isinstance(lich, dict) and ngay in lich:
        return lich[ngay]
    return {"doan": [], "dau_ca_ngay_lich": []}


def _chuoi_ca(doan: Any, moc: Any, line: Any, ca: Any, ten_ca: Any,
              bat_dau: datetime) -> Optional[Tuple[datetime, datetime]]:
    # GS E744: the linked chain of ONE shift inside ONE calendar entry (the
    # entry is already keyed by its registered workDate). Segments of the
    # same shift (same line + shift code/name) link when the next segment
    # starts exactly where the chain currently ends, or at the end of a rest
    # period recorded on a segment of the chain when the chain ends at that
    # rest's start. Returns (start, end) in VN time of the segment starting
    # at bat_dau extended through its chain, or None when no segment of
    # that shift starts there. Real times only: no fixed hour is inferred.
    if not isinstance(doan, list):
        return None
    moc_v = moc.astimezone(VN) if isinstance(moc, datetime) and moc.tzinfo is not None else None
    segs = []
    for x in doan:
        if not isinstance(x, dict):
            continue
        bd, kt = x.get("bat_dau"), x.get("ket_thuc")
        if not (isinstance(bd, datetime) and bd.tzinfo is not None
                and isinstance(kt, datetime) and kt.tzinfo is not None):
            continue
        nghi = x.get("nghi")
        rest = None
        if moc_v is not None and isinstance(nghi, (list, tuple)) and len(nghi) == 2 \
                and all(isinstance(v, (int, float)) for v in nghi):
            rest = (moc_v + timedelta(minutes=float(nghi[0])),
                    moc_v + timedelta(minutes=float(nghi[1])))
        segs.append({"bd": bd.astimezone(VN), "kt": kt.astimezone(VN),
                     "line": x.get("line"), "ca": x.get("ca"),
                     "ten_ca": x.get("ten_ca"), "rest": rest})
    start = None
    for s in segs:
        if s["line"] == line and s["ca"] == ca and s["ten_ca"] == ten_ca and s["bd"] == bat_dau:
            start = s
            break
    if start is None:
        return None
    used = {id(start)}
    chain = [start]
    end = start["kt"]
    while True:
        nxt = None
        for s in segs:
            if id(s) in used or s["line"] != line or s["ca"] != ca or s["ten_ca"] != ten_ca:
                continue
            linked = s["bd"] == end or any(
                c["rest"] is not None and c["rest"][0] == end and c["rest"][1] == s["bd"]
                for c in chain)
            if linked and (nxt is None or s["bd"] < nxt["bd"]):
                nxt = s
        if nxt is None:
            return bat_dau, end
        used.add(id(nxt))
        chain.append(nxt)
        if nxt["kt"] > end:
            end = nxt["kt"]


def _het_ca_gio(lich_entry: Any, ngay: date, gio_tu: str) -> Optional[Tuple[str, date]]:
    doan = lich_entry.get("doan") if isinstance(lich_entry, dict) else None
    if not isinstance(doan, list):
        return None
    for x in doan:
        if not isinstance(x, dict):
            continue
        bd = x.get("bat_dau")
        kt = x.get("ket_thuc")
        if isinstance(bd, datetime) and bd.tzinfo is not None and bd.astimezone(VN).date() == ngay and bd.astimezone(VN).strftime("%H:%M") == gio_tu:
            if isinstance(kt, datetime) and kt.tzinfo is not None:
                # GS E744: the shift end is the end of the LAST segment of
                # the chain of this shift in this workDate entry (the real
                # end, possibly on the next calendar day), not the end of
                # the single segment that starts at gio_tu.
                chain = _chuoi_ca(doan, lich_entry.get("moc"), x.get("line"),
                                  x.get("ca"), x.get("ten_ca"), bd.astimezone(VN))
                kv = chain[1] if chain is not None else kt.astimezone(VN)
                return kv.strftime("%H:%M"), kv.date()
    return None

def _closed_end(span: Any, cum: Any, frame_day: date, today: date) -> Optional[Tuple[str, date]]:
    """GS E889: the closed end of a working day named by the end span's own
    day phrase, else None. The shared reader (time_expressions.find over
    the end span, relative to today) must name ONE day (from == to); the
    hour is then read through _gio_khung on the span with the reader's own
    'text' removed, exactly as the caller reads any other end hour. Only
    the day AFTER the frame day is accepted, and only when the hour is at
    or before the working-day start: the frame then names one working day
    (H59), the same D+1 shape the het_ca branches accept. The day start
    is the effective value _day_start_hhmm() (Factory Configuration via
    current_day_start(); unset it is the 06:00 default). No hit, a range, a
    day on or before the frame day, a day further out, an hour past the
    day start, or an hour that still does not read returns None, and the
    caller keeps the old ask-back. No day word is listed here: every day
    phrase is read by the shared reader alone (GS E890)."""
    raw = _van_ban(span)
    if not raw:
        return None
    try:
        hit = time_expressions.find(span, today)
    except Exception:  # noqa: BLE001 - an unreadable span keeps the old ask-back
        return None
    if not isinstance(hit, dict) or not hit.get("from") or hit.get("from") != hit.get("to"):
        return None
    try:
        end_day = date.fromisoformat(str(hit["from"])[:10])
    except ValueError:
        return None
    if end_day != frame_day + timedelta(days=1):
        return None
    text = _van_ban(hit.get("text"))
    if not text or text not in raw:
        return None
    stripped = " ".join(raw.replace(text, " ").split())
    if not stripped or stripped == raw:
        return None
    hour = _gio_khung(stripped, cum)
    if hour is None or hour > _day_start_hhmm():
        return None
    return hour, end_day



def _doi_trong_ngay(tg: Dict[str, Any], hom_nay: date, bay_gio: datetime, lich: Any, cat: bool, nam_thieu: str = "qua_khu_gan_nhat") -> Dict[str, Any]:
    # 3.2-R v4: a period-start phrase ('tu dau tuan/thang/nam toi gio') misread as
    # an intraday frame is a tu_moc_den_nay from the start of the CURRENT period.
    if str(tg.get("ket_thuc") or "").strip() in ("", "bay_gio"):
        dv_dau = _don_vi_dau_ky(tg.get("nguyen_van"))
        if dv_dau is not None:
            rg = _ky_lich_range(dv_dau, "nay", hom_nay)
            if rg is not None:
                frm, _to = _cat_mo(rg[0], rg[1], hom_nay, cat)
                return _ket_qua(frm, hom_nay, "tu_moc_den_nay", "khung")
    # 3.2-R v4: an hour start whose string is only a morning day-part ('sang',
    # 'sang som', or the Korean morning word) carries no hour: shift start.
    # A string that parses as an hour ('6h sang' -> 06:00) keeps the gio path.
    if str(tg.get("bat_dau") or "").strip() == "gio" and _parse_gio(tg.get("gio_bat_dau_nguyen_van")) is None \
            and _la_cum_buoi_sang(tg.get("gio_bat_dau_nguyen_van")):
        tg = {k: v for k, v in tg.items() if k != "gio_bat_dau_nguyen_van"}
        tg["bat_dau"] = "dau_ca"
    ngay = _ngay_cua(tg.get("ngay"), hom_nay, cat, nam_thieu)
    if ngay is None:
        raise HoiLai("ngay_la")
    bd = str(tg.get("bat_dau") or "").strip()
    kt = str(tg.get("ket_thuc") or "").strip()
    bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
    gio_bay_gio = bg.strftime("%H:%M")
    if bd in ("dau_ca", "current_shift"):
        entry = _lich_ngay(lich, ngay) if isinstance(lich, dict) else {"doan": [], "dau_ca_ngay_lich": []}
        if kt == "het_ca":
            if bd == "current_shift" and ngay == hom_nay:
                moc = None
                try:
                    from app.adapters.dem_serial_service import current_shift_start as _moc_current

                    _entries = [_lich_ngay(lich, ngay - timedelta(days=1)), entry,
                                _lich_ngay(lich, ngay + timedelta(days=1))] if isinstance(lich, dict) else [entry]
                    moc = _moc_current(_entries, ngay, bg)
                except Exception:
                    moc = None
                if moc is None or moc.get("nguon") != "lich" or moc.get("bat_dau_dt") is None or moc.get("ket_thuc_dt") is None:
                    raise HoiLai("het_ca_la")
                if moc["ket_thuc_dt"] <= moc["bat_dau_dt"]:
                    raise HoiLai("khung_dao")
                return _ket_qua(moc["bat_dau_dt"].date(), moc["ket_thuc_dt"].date(),
                                "trong_ngay:current_shift-het-ca", moc["nguon"],
                                moc["bat_dau_dt"].strftime("%H:%M"), moc["ket_thuc_dt"].strftime("%H:%M"))
            moc = None
            try:
                from app.adapters.dem_serial_service import moc_tu_sang as _moc

                moc = _moc(entry, ngay, bg)
            except Exception:
                moc = None
            if moc is None:
                raise HoiLai("het_ca_la")
            het = _het_ca_gio(entry, ngay, moc["gio_tu"])
            # GS E747 (H59): a shift belongs to its registered workDate, so
            # the real end of its segment chain in this entry may fall on
            # the next calendar day; only that D+1 end is accepted besides
            # the same-day end. Any other end date (or none) keeps the old
            # ask-back. _het_ca_gio only returns chain ends of this entry,
            # so the shift-only provenance is structural.
            if het is None or het[1] not in (ngay, ngay + timedelta(days=1)):
                raise HoiLai("het_ca_la")
            # Order is compared as (day, hour): 08:00 on D+1 is after
            # 20:00 on D, never a reversed frame.
            if (het[1], het[0]) <= (ngay, moc["gio_tu"]):
                raise HoiLai("khung_dao")
            return _ket_qua(ngay, het[1], "trong_ngay:dau_ca-het_ca", moc["nguon"], moc["gio_tu"], het[0])
        if kt == "gio":
            gio_den = _gio_khung(tg.get("gio_ket_thuc_nguyen_van"), tg.get("nguyen_van"))
            if gio_den is None:
                raise HoiLai("gio_la")
            ket_dt = datetime(ngay.year, ngay.month, ngay.day, int(gio_den[:2]), int(gio_den[3:5]), tzinfo=VN)
        elif kt in ("", "bay_gio"):
            ket_dt = "bay_gio"
        else:
            raise HoiLai("ket_thuc_la")
        if bd == "current_shift":
            _entries = [_lich_ngay(lich, ngay - timedelta(days=1)), entry] if isinstance(lich, dict) else [entry]
            d, gio_tu, gio_den, khung = giai_khung("current_shift", ket_dt, bg, lich=_entries, ngay=ngay)
            _to = ket_dt.date() if isinstance(ket_dt, datetime) else bg.date()
            _out = _ket_qua(d, max(d, _to), "trong_ngay:current_shift", (khung or {}).get("nguon") or "mac_dinh", gio_tu, gio_den)
            # MUSE-32S round 2: per-line running-shift frames ride along so
            # callers can count each line from its own shift start.
            _lf = [{"line": f.get("line"), "gio_tu": f.get("gio_tu"), "gio_den": gio_den}
                   for f in ((khung or {}).get("per_line") or []) if isinstance(f, dict) and f.get("line")]
            if _lf:
                _out["line_frames"] = _lf
            return _out
        d, gio_tu, gio_den, khung = giai_khung("dau_ca", ket_dt, bg, lich=entry, ngay=ngay)
        return _ket_qua(d, d, "trong_ngay:dau_ca", (khung or {}).get("nguon") or "mac_dinh", gio_tu, gio_den)
    if bd == "dau_ngay_lam_viec":
        gio_tu = _day_start_hhmm()
        if kt in ("", "bay_gio"):
            if ngay != hom_nay:
                raise HoiLai("khung_nhieu_ngay")
            gio_den = gio_bay_gio
            if gio_den <= gio_tu:
                raise HoiLai("chua_vao_ca")
        elif kt == "gio":
            gio_den = _gio_khung(tg.get("gio_ket_thuc_nguyen_van"), tg.get("nguyen_van"))
            if gio_den is None or gio_den <= gio_tu:
                raise HoiLai("khung_dao" if gio_den else "gio_la")
        else:
            raise HoiLai("ket_thuc_la")
        return _ket_qua(ngay, ngay, "trong_ngay:dau_ngay_lam_viec", "mac_dinh", gio_tu, gio_den)
    if bd == "gio":
        gio_tu = _gio_khung(tg.get("gio_bat_dau_nguyen_van"), tg.get("nguyen_van"))
        if gio_tu is None:
            raise HoiLai("gio_la")
        ngay_den = ngay
        if kt in ("", "bay_gio"):
            if ngay != hom_nay:
                raise HoiLai("khung_nhieu_ngay")
            gio_den = gio_bay_gio
        elif kt == "gio":
            gio_den = _gio_khung(tg.get("gio_ket_thuc_nguyen_van"), tg.get("nguyen_van"))
            closed = None
            if gio_den is None:
                # GS E889: an end span carrying its own next-day phrase (the
                # closed working-day hint retyped) does not read as a plain
                # hour; _closed_end may still resolve it to the day after
                # the frame day at or before the working-day start. No
                # resolution keeps the old ask-back below.
                closed = _closed_end(tg.get("gio_ket_thuc_nguyen_van"), tg.get("nguyen_van"), ngay, hom_nay)
                if closed is not None:
                    gio_den, ngay_den = closed
            if gio_den is None:
                raise HoiLai("gio_la")
            if closed is None:
                # KHOAN-E962 (e): a chain of three or more hour marks asks
                # back instead of swallowing the third mark.
                if _them_moc_gio(tg.get("nguyen_van"),
                                 tg.get("gio_bat_dau_nguyen_van"),
                                 tg.get("gio_ket_thuc_nguyen_van")):
                    raise HoiLai("nhieu_moc_gio")
                # Owner Q16 shared day-part at range level: one end's own field
                # carries the day-part, the bare other end takes it (+12h) when
                # the shifted range still starts at or before its end. A closed
                # end is already fully read, so it never takes a shared part.
                gio_tu, gio_den = _share_day_part(gio_tu, gio_den,
                                                  tg.get("gio_bat_dau_nguyen_van"),
                                                  tg.get("gio_ket_thuc_nguyen_van"),
                                                  tg.get("nguyen_van"))
                # KHOAN-E962 (f): Q1 evening word 'toi' / 't\u1ed1i' standing
                # right before the start hour or right after the end hour
                # of the frame phrase reads both ends as PM.
                gio_tu, gio_den = _doi_toi_khung(gio_tu, gio_den, tg)
        elif kt == "het_ca":
            entry = _lich_ngay(lich, ngay) if isinstance(lich, dict) else None
            het = _het_ca_gio(entry, ngay, gio_tu) if entry is not None else None
            # GS E747 (H59): same rule as the dau_ca branch — the chain
            # end in the entry of day D may land on D+1 for a night shift;
            # any other end date (or none) keeps the old ask-back.
            if het is None or het[1] not in (ngay, ngay + timedelta(days=1)):
                raise HoiLai("het_ca_la")
            gio_den = het[0]
            ngay_den = het[1]
        else:
            raise HoiLai("ket_thuc_la")
        if (ngay_den, gio_den) <= (ngay, gio_tu):
            # End is "now" and the clock hour the user named is still ahead
            # today. Before the working day starts (same mark as the
            # dau_ngay_lam_viec branch) the shift has not started yet; once
            # the day is running, the named hour is simply in the future
            # (3.1a: "7h toi" asked at 16:40). khung_dao is only for two marks
            # the user named themselves in the wrong order.
            if kt in ("", "bay_gio") and ngay == hom_nay:
                raise HoiLai("chua_vao_ca" if gio_bay_gio <= _day_start_hhmm() else "tuong_lai")
            raise HoiLai("khung_dao")
        if ngay == hom_nay and gio_tu >= gio_bay_gio:
            # A window whose BOTH ends the user named (kt == "gio") and
            # whose phrase names no day stands on the day in context: it
            # is a complete period, not a future one. The future guard
            # still covers windows ending now, and named windows on a
            # day the user explicitly called today.
            if kt != "gio" or relative_day_position(tg.get("nguyen_van")) == "nay":
                raise HoiLai("tuong_lai")
        return _ket_qua(ngay, ngay_den, "trong_ngay:gio", "khung", gio_tu, gio_den)
    raise HoiLai("bat_dau_la")



def _ca_dem_cum() -> List[str]:
    """Night-shift phrases from ontology khung.ca_dau_hieu.rieng.ca_dem
    (GS E825 q3 / E836): the only words that name an un-numbered night
    shift. No word is added here; an empty config means no phrase matches."""
    doc = _doc_yaml(_ON_PATH, _ON_CACHE)
    khung = doc.get("khung") if isinstance(doc, dict) else None
    dau = khung.get("ca_dau_hieu") if isinstance(khung, dict) else None
    rieng = dau.get("rieng") if isinstance(dau, dict) else None
    vals = rieng.get("ca_dem") if isinstance(rieng, dict) else None
    return [str(x).strip().lower() for x in (vals or []) if str(x).strip()]


def _la_ca_dem(s: Any) -> bool:
    """True when the verbatim shift phrase names the night shift: exactly
    one ontology ca_dem phrase, matched like hieu_cau._co_cum (a Latin
    phrase on word boundaries, a Hangul phrase as a substring)."""
    t = _van_ban(s)
    if not t:
        return False
    for v in _ca_dem_cum():
        if any(ord(ch) >= 0xAC00 for ch in v):
            if v in t:
                return True
        elif re.search(r"(?<![a-z])" + re.escape(v) + r"(?![a-z])", t):
            return True
    return False


def _doi_ca(tg: Dict[str, Any], ngay: date, lich_entry: Any, bay_gio: datetime) -> Dict[str, Any]:
    so = _ints(tg.get("ca_nguyen_van"))
    if not so:
        # GS E825 q3 (E836): an un-numbered night-shift name resolves
        # against the calendar like a numbered shift (see _doi_ca_dem).
        # Any other un-numbered name keeps the old ask-back.
        if not _la_ca_dem(tg.get("ca_nguyen_van")):
            raise HoiLai("ca_la")
        return _doi_ca_dem(ngay, lich_entry, bay_gio)
    so_ca = so[0]
    doan = lich_entry.get("doan") if isinstance(lich_entry, dict) else None
    if not isinstance(doan, list):
        raise HoiLai("ca_la")
    bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
    ung = []
    for x in doan:
        if not isinstance(x, dict):
            continue
        bd, kt = x.get("bat_dau"), x.get("ket_thuc")
        if not (isinstance(bd, datetime) and bd.tzinfo is not None and isinstance(kt, datetime) and kt.tzinfo is not None):
            continue
        bdv, ktv = bd.astimezone(VN), kt.astimezone(VN)
        # GS E744: candidates are the segments of this entry, which is
        # already keyed by its registered workDate, so there is NO extra
        # calendar-day filter on the segment start: the after-midnight
        # segment of a night shift starts on the next calendar day yet
        # belongs to this workDate and must stay a candidate.
        ung_vien = set(_ints(x.get("ten_ca")))
        ma = str(x.get("ca") or "")
        so_cuoi = re.search(r"(\d+)\s*$", ma)
        if so_cuoi:
            ung_vien.add(int(so_cuoi.group(1)) % 1000)
        if so_ca in ung_vien:
            ung.append((bdv, ktv, x))
    if not ung:
        raise HoiLai("ca_la")
    # Selection unchanged: the earliest-starting candidate names the shift
    # instance (with several lines under one shift name, that line's chain
    # is used; chains never merge across lines). GS E744: the end is the
    # end of that instance's linked chain, not the first segment's end.
    bat_dt, _ket0, _seg0 = min(ung, key=lambda z: z[0])
    chain = _chuoi_ca([z[2] for z in ung],
                      lich_entry.get("moc") if isinstance(lich_entry, dict) else None,
                      _seg0.get("line"), _seg0.get("ca"), _seg0.get("ten_ca"), bat_dt)
    ket_dt = chain[1] if chain is not None else _ket0
    if bg < bat_dt:
        raise HoiLai("chua_vao_ca")
    ket_hieu = min(ket_dt, bg)
    return _ket_qua(bat_dt.date(), ket_hieu.date(), "ca", "lich", bat_dt.strftime("%H:%M"), ket_hieu.strftime("%H:%M"))


def _doi_ca_dem(ngay: date, lich_entry: Any, bay_gio: datetime) -> Dict[str, Any]:
    """One un-numbered night shift from one calendar day (GS E825 q3).

    A night shift is a shift CHAIN that crosses midnight: segments of
    the same line + shift code/name linked by _chuoi_ca (a 20:00-08:00
    shift stored as two segments split at 00:30 is one shift, never two).
    Exactly one such chain -> its frame, like a numbered shift (cut at
    now when it is still running, ask-back when it has not started).
    More than one, or none, -> HoiLai ca_la."""
    doan = lich_entry.get("doan") if isinstance(lich_entry, dict) else None
    if not isinstance(doan, list):
        raise HoiLai("ca_la")
    bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
    # Earliest segment of each (line, shift code, shift name) group starts
    # that shift's chain (same rule as the numbered path: the earliest
    # candidate names the shift instance).
    nhom: Dict[Any, Any] = {}
    for x in doan:
        if not isinstance(x, dict):
            continue
        bd, kt = x.get("bat_dau"), x.get("ket_thuc")
        if not (isinstance(bd, datetime) and bd.tzinfo is not None
                and isinstance(kt, datetime) and kt.tzinfo is not None):
            continue
        key = (x.get("line"), x.get("ca"), x.get("ten_ca"))
        bdv = bd.astimezone(VN)
        if key not in nhom or bdv < nhom[key][0]:
            nhom[key] = (bdv, x)
    dem = []
    for (line, ca, ten_ca), (bat_dt, seg0) in sorted(nhom.items(), key=lambda kv: kv[1][0]):
        chain = _chuoi_ca(doan, lich_entry.get("moc") if isinstance(lich_entry, dict) else None,
                          line, ca, ten_ca, bat_dt)
        if chain is not None:
            ket_dt = chain[1]
        else:
            ket_dt = seg0.get("ket_thuc").astimezone(VN)
        if ket_dt.date() > bat_dt.date():
            dem.append((bat_dt, ket_dt))
    if len(dem) != 1:
        raise HoiLai("ca_la")
    bat_dt, ket_dt = dem[0]
    if bg < bat_dt:
        raise HoiLai("chua_vao_ca")
    ket_hieu = min(ket_dt, bg)
    return _ket_qua(bat_dt.date(), ket_hieu.date(), "ca", "lich", bat_dt.strftime("%H:%M"), ket_hieu.strftime("%H:%M"))


def _doi_gan_day(tg: Dict[str, Any], hom_nay: date, bay_gio: datetime) -> Dict[str, Any]:
    so = _ints(tg.get("so_nguyen_van"))
    don_vi = tg.get("don_vi")
    if not so or so[0] < 1:
        # GS E473: a bare thang/tuan with no count is the previous full
        # calendar period, not an ask-back. Reuse the existing ky_lich path.
        if don_vi in ("thang", "tuan"):
            rg = _ky_lich_range(don_vi, "truoc", hom_nay)
            if rg is not None:
                return _ket_qua(rg[0], rg[1], "gan_day:%s" % don_vi, "khung")
        raise HoiLai("so_la")
    n = so[0]
    # KHOAN-E628 (GS E541 Q2): the E483 +1 day applies
    # to EVERY counted span reaching this function (so >= 1): a direct
    # gan_day frame IS the counted 'N units past / last N' scope (the
    # ontology examples for gan_day are all counted past spans), and a
    # ky_lich counted span arrives here through the _la_khoang_dem
    # bridge. No vi_tri gate: the count itself proves the scope. Frames
    # without a count never reach here (bare thang/tuan take the E473
    # previous-period path above; ngay counts today per E472 #2; gio is
    # a rolling hour window).
    bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
    if don_vi == "gio":
        # Tru khoang thoi gian tren moc bay_gio do caller truyen, khong phai lay gio/mui gio hien tai (khong now()).
        start = bg - timedelta(hours=n)
        return _ket_qua(start.date(), bg.date(), "gan_day:gio", "khung", start.strftime("%H:%M"), bg.strftime("%H:%M"))
    if don_vi == "ngay":
        # GS E472 #2: "N ngay qua / last N days" counts today: today-(n-1)..today.
        return _ket_qua(hom_nay - timedelta(days=n - 1), hom_nay, "gan_day:ngay", "khung")
    if don_vi == "tuan":
        # GS E483: back N calendar weeks + 1 day, same as last_n_range.
        start = hom_nay - timedelta(days=7 * n - 1)
        return _ket_qua(start, hom_nay, "gan_day:tuan", "khung")
    if don_vi == "thang":
        # GS E483: back N calendar months + 1 day; _shift_months clamps a
        # short month (31/3 back 1 month -> 28/2, +1 day -> 1/3).
        start = time_expressions._shift_months(hom_nay, -n) + timedelta(days=1)
        return _ket_qua(start, hom_nay, "gan_day:thang", "khung")
    if don_vi == "nam":
        # GS E483, same path as thang: back N calendar years + 1 day.
        start = time_expressions._shift_months(hom_nay, -12 * n) + timedelta(days=1)
        return _ket_qua(start, hom_nay, "gan_day:nam", "khung")
    raise HoiLai("don_vi_la")


def _truong_dau_khoang(frame: Dict[str, Any], side: str) -> Optional[str]:
    """Verbatim of one khoang endpoint as the ticket carries it: the flat
    <side>_nguyen_van field, a plain string in <side>, or the nguyen_van
    of a nested sub-frame. None when the ticket carries no verbatim for
    that side, so the endpoint stays unresolved."""
    v = frame.get(side + "_nguyen_van")
    if isinstance(v, str) and v.strip():
        return v
    sub = frame.get(side)
    if isinstance(sub, str) and sub.strip():
        return sub
    if isinstance(sub, dict):
        nv = sub.get("nguyen_van")
        if isinstance(nv, str) and nv.strip():
            return nv
    return None


def _la_moc_bay_gio(text: Optional[str]) -> bool:
    """True when an endpoint verbatim is only a now/today word (GS E681):
    after the range connectors are stripped (config dau_khoang_gio +
    dau_moc_keo_dai, via _bot_tu_noi_khoang), the remainder must be
    exactly one entry of the existing config lists tu_bay_gio /
    tu_hom_nay. The ticket field is compared against config; the raw
    sentence is never read and no word or pattern is added."""
    t = _bot_tu_noi_khoang(text)
    if not t:
        return False
    cfg = _cau_hinh_gio()
    words = {str(x).strip().lower() for x in ((cfg.get("tu_bay_gio") or []) + (cfg.get("tu_hom_nay") or [])) if str(x).strip()}
    return t in words


def _dau_cuoi_ky() -> List[str]:
    """Period-end markers for a month endpoint: the ontology chot enum
    (khung.thoi_gian_kieu.ngay_ten.chot, GS E452) plus the surface forms
    listed under khung.period_end_markers in the ontology for the
    other languages ('end' in 'at the end of August 2024', the Korean
    end particle in the 2024 August-end example)."""
    doc = _doc_yaml(_ON_PATH, _ON_CACHE)
    khung = doc.get("khung") if isinstance(doc, dict) else None
    kieu = khung.get("thoi_gian_kieu") if isinstance(khung, dict) else None
    ngay_ten = kieu.get("ngay_ten") if isinstance(kieu, dict) else None
    chot = ngay_ten.get("chot") if isinstance(ngay_ten, dict) else None
    out = [str(x).strip().lower() for x in (chot or []) if str(x).strip()]
    markers = khung.get("period_end_markers") if isinstance(khung, dict) else None
    for extra in (markers if isinstance(markers, list) else []):
        extra = str(extra).strip().lower()
        if extra and extra not in out:
            out.append(extra)
    if "end" not in out:
        out.append("end")
    return out


def _la_cuoi_thang_nay(text: Optional[str], hom_nay: date) -> bool:
    """True when an endpoint verbatim names the end of the CURRENT month
    (GS E681): either the deterministic engine reads the verbatim as
    exactly the current month (its closing day is the month end), or the
    verbatim is composed only of a period-end marker (see _dau_cuoi_ky),
    a month-unit word (config don_vi_ngay) and today / buffer words
    (config tu_hom_nay; ontology khung.lenh_nguong.tu_dem). A period
    START phrase (config dau_ky) is never an end. Anything else stays
    unresolved, so a strange endpoint still asks back."""
    t = _bot_tu_noi_khoang(text)
    if not t:
        return False
    rg = _thang_range(hom_nay.year, hom_nay.month)
    read = time_expressions.find(t, hom_nay)
    if isinstance(read, dict) and read.get("from") == rg[0].isoformat() and read.get("to") == rg[1].isoformat():
        return True
    if _don_vi_dau_ky(t) is not None:
        return False
    cfg = _cau_hinh_gio()
    tg_doc = _doc_yaml(_TG_PATH, _TG_CACHE)
    dem = tg_doc.get("don_vi_dem") if isinstance(tg_doc, dict) else None
    units = {str(x).strip().lower() for x in ((((cfg.get("ngay") or {}).get("thang")) or []) + (((dem or {}).get("thang")) or [])) if str(x).strip()}
    if not units:
        return False
    doc = _doc_yaml(_ON_PATH, _ON_CACHE)
    khung = doc.get("khung") if isinstance(doc, dict) else None
    nguong = khung.get("lenh_nguong") if isinstance(khung, dict) else None
    dem = nguong.get("tu_dem") if isinstance(nguong, dict) else None
    soft = {str(x).strip().lower() for x in ((cfg.get("tu_hom_nay") or []) + (dem or [])) if str(x).strip()}
    markers = set(_dau_cuoi_ky())
    for u in units:
        for m in markers:
            if t == u + m or t == m + u:
                return True
    words = t.split()
    if not any(w in units for w in words) or not any(w in markers for w in words):
        return False
    return all(w in units or w in markers or w in soft for w in words)


def _ten_ky_tokens() -> Dict[str, Any]:
    """Named-period token tables from ontology khung.ten_ky (GS E903/E904).

    Read like _truc_loai_so: the ontology document cached by _doc_yaml.
    Missing / broken -> {} (no table, no named-period reading).
    """
    doc = _doc_yaml(_ON_PATH, _ON_CACHE)
    khung = doc.get("khung") if isinstance(doc, dict) else None
    toks = (khung or {}).get("ten_ky") if isinstance(khung, dict) else None
    return toks if isinstance(toks, dict) else {}


def _ten_ky_list(toks: Dict[str, Any], key: str) -> List[str]:
    """One token list from khung.ten_ky, lowercased like _cac_khop."""
    return [str(x).strip().lower() for x in (toks.get(key) or []) if str(x).strip()]


def _khop_khong_chong(t: str, words: Any) -> List[Tuple[str, int, int]]:
    """Occurrences of words in t with no two overlapping: longest first at
    each start, so a bare half-year word inside a named half (bare inside
    the first half) never counts twice."""
    hits = sorted(_cac_khop(t, words), key=lambda h: (h[1], -len(h[0])))
    kept: List[Tuple[str, int, int]] = []
    last_end = -1
    for w, s, e in hits:
        if s < last_end:
            continue
        kept.append((w, s, e))
        last_end = e
    return kept


def _nam_ro_rang(frame: Any) -> Optional[int]:
    """The single explicit 4-digit year named by the frame, or None when
    it names none or two different ones ('first 3 months of 2025' names
    2025 even without the word 'year')."""
    if not isinstance(frame, dict):
        return None
    years = sorted({n for n in _ints(_van_ban(frame.get("nguyen_van")))
                    + _ints(_van_ban(frame.get("nam_nguyen_van"))) if n >= 1000})
    return years[0] if len(years) == 1 else None


def _nam_cua_ky(frame: Any, hom_nay: date) -> Optional[int]:
    """Year of a named-period frame: one explicit 4-digit year wins; else
    the vi_tri shift (nay 0, truoc 1, truoc_nua 2). Two different explicit
    years, or a future position with no explicit year, -> None."""
    if not isinstance(frame, dict):
        return None
    nam = _nam_ro_rang(frame)
    if nam is not None:
        return nam
    vi_tri = str(frame.get("vi_tri") or "").strip()
    if vi_tri in ("", "nay"):
        return hom_nay.year
    if vi_tri == "truoc":
        return hom_nay.year - 1
    if vi_tri == "truoc_nua":
        return hom_nay.year - 2
    return None


def _so_thang_dau_cuoi(t: str, units: Any) -> set:
    """Distinct counts N standing directly before a month-unit word in t
    ('6 thang' -> {6}; 'thang 6' -> empty). Plain string ops only: the
    run of digits right before the unit, spaces allowed, must not be part
    of a longer digit run."""
    found = set()
    for u in (units or []):
        w = str(u).strip().lower()
        if not w:
            continue
        start = 0
        while True:
            i = t.find(w, start)
            if i < 0:
                break
            j = i
            while j > 0 and t[j - 1] == " ":
                j -= 1
            k = j
            while k > 0 and t[k - 1].isdigit():
                k -= 1
            if k < j:
                found.add(int(t[k:j]))
            start = i + len(w)
    return found


def _doc_tuan_cua_thang() -> List[Dict[str, Any]]:
    """Week-of-month entries from time_expressions.yaml (top-level key
    tuan_cua_thang, NOT a DET entry). Each entry carries the week number
    (1..5, or "last") plus its kind (so / dau / cuoi) and per-language
    regexes; the code never holds a surface pattern of its own."""
    doc = _doc_yaml(_TE_PATH, _TE_CACHE)
    muc = doc.get("tuan_cua_thang") or []
    return [m for m in muc if isinstance(m, dict)]


def _so_tuan_cua_thang(span: str) -> Optional[Tuple[Any, str]]:
    """(week, kind) named by a lowered, space-normalized span, else None.
    First matching entry wins; entries are ordered 1..5 then last."""
    for muc in _doc_tuan_cua_thang():
        pats = muc.get("patterns") or {}
        for lang_pats in pats.values():
            for pat in lang_pats or []:
                try:
                    if re.search(str(pat), span):
                        return muc.get("tuan"), str(muc.get("loai") or "so")
                except re.error:
                    continue
    return None


def _khoang_tuan_cua_thang(nam: int, thang: int, so_tuan: Any) -> Optional[Tuple[date, date]]:
    """Calendar Mon-Sun weeks of one month, clipped to the month: week 1
    holds day 1, the last week holds the last day. A numbered week past
    the month's last week, or an unparsable number, is None."""
    dau_thang, cuoi_thang = _thang_range(nam, thang)
    tuan: List[Tuple[date, date]] = []
    bat = dau_thang - timedelta(days=dau_thang.weekday())
    while bat <= cuoi_thang:
        tuan.append((max(bat, dau_thang), min(bat + timedelta(days=6), cuoi_thang)))
        bat += timedelta(days=7)
    if so_tuan == "last":
        return tuan[-1] if tuan else None
    try:
        n = int(so_tuan)
    except (TypeError, ValueError):
        return None
    if 1 <= n <= len(tuan):
        return tuan[n - 1]
    return None


def _thang_ro_rang(span: str, thang: int) -> bool:
    """True when month `thang` (read by _phan_tuyet_doi) is named as a
    calendar month in the span. A month-unit word directly before the
    number ("thang 9") names one; a count directly before the unit
    ("trong 6 thang", within 6 months) does not. When the span carries
    no month-unit word at all the month came from a month name or the
    Korean number+month form, both read correctly by _parse_truong."""
    hits = _cac_khop(span, _ten_ky_list(_ten_ky_tokens(), "months_unit"))
    if not hits:
        return True
    num = str(thang)
    for _w, _s, e in hits:
        if re.match(r"\s*0?" + re.escape(num) + r"(?!\d)", span[e:]):
            return True
    for _w, s, _e in hits:
        if re.search(r"0?" + re.escape(num) + r"\s*$", span[:s]):
            return False
    return True


def _tuan_cua_thang(frame: Any, hom_nay: date, cat: bool) -> Any:
    """Week N / first / last of month M (GS E987). Only a ky_lich week
    frame or a ngay_ten frame; only the frame's own nguyen_van span is
    read, never the whole question. Returns a _ket_qua range, a HoiLai
    (khong_ro when the week does not exist in that month, tuong_lai
    when the whole week is after today), or None when the span names no
    week of a month and the old paths keep the frame. The month comes
    from the span itself, else from thang_nguyen_van; a first/last week
    with no month named reads the current month when the frame says so
    (vi_tri nay) or the span names the month unit. A numbered week with
    no month asks back instead of guessing one. The year follows
    _nam_cua_ky; an undecidable year keeps the old path."""
    if not isinstance(frame, dict):
        return None
    kieu = str(frame.get("kieu") or "").strip()
    if kieu not in ("ky_lich", "ngay_ten"):
        return None
    if kieu == "ky_lich" and str(frame.get("don_vi") or "").strip() != "tuan":
        return None
    span = _van_ban(frame.get("nguyen_van"))
    if not span:
        return None
    tim = _so_tuan_cua_thang(span)
    if tim is None:
        return None
    so_tuan, loai = tim
    parts = _phan_tuyet_doi(frame)
    thang = parts.get("thang")
    thang_khong_ro = False
    if thang is not None and not _thang_ro_rang(span, thang):
        thang = None
        thang_khong_ro = True
    if thang is None:
        fld = frame.get("thang_nguyen_van")
        if isinstance(fld, str) and fld.strip():
            thang = _parse_truong(fld, None).get("thang")
    if thang is None:
        # A month was named but only as a duration ("trong 6 thang"):
        # the week cannot be placed in a month, and it must not fall
        # through to the whole-month path below in doi_moc.
        if thang_khong_ro:
            return HoiLai("khong_ro")
        if loai in ("dau", "cuoi") and (
                str(frame.get("vi_tri") or "").strip() == "nay"
                or _cac_khop(span, _ten_ky_list(_ten_ky_tokens(), "months_unit"))):
            thang = hom_nay.month
        else:
            return None
    if not isinstance(thang, int) or not 1 <= thang <= 12:
        return None
    nam = _nam_cua_ky(frame, hom_nay)
    if nam is None:
        return None
    try:
        rg = _khoang_tuan_cua_thang(nam, thang, so_tuan)
    except (TypeError, ValueError, OverflowError):
        return None
    if rg is None:
        return HoiLai("khong_ro")
    frm, to = rg
    if frm > hom_nay:
        return HoiLai("tuong_lai", **{"from": frm.isoformat(), "to": to.isoformat()})
    frm, to = _cat_mo(frm, to, hom_nay, cat)
    do_chi_tiet = "ky_lich" if kieu == "ky_lich" else "ngay_ten"
    return _ket_qua(frm, to, do_chi_tiet, "khung")



def _ky_ten_doi_moc(frame: Any, hom_nay: date, cat: bool) -> Any:
    """Named-period reading for one ky_lich / ngay_ten frame (GS E903,
    GS E904): a named half-year, 'N months at the start/end of the year',
    a position inside a month, and the fiscal year. Returns a _ket_qua
    range, a HoiLai, or None when no named-period token is present and the
    old paths keep the frame. Token tables live in ontology khung.ten_ky;
    only the frame's own nguyen_van value is read (E834), never the whole
    question. Range (khoang / tu_moc) frames never reach here: doi_moc
    calls this only for kieu ky_lich / ngay_ten."""
    if not isinstance(frame, dict):
        return None
    t = _van_ban(frame.get("nguyen_van"))
    if not t:
        return None
    toks = _ten_ky_tokens()
    kieu = str(frame.get("kieu") or "").strip()
    do_chi_tiet = "ky_lich" if kieu == "ky_lich" else "ngay_ten"
    # (D) The fiscal year is undefined in the repo: ask back, never the
    # calendar year.
    if _cac_khop(t, _ten_ky_list(toks, "fiscal_year")):
        return HoiLai("khong_ro")
    # (E987) Week N / first / last of a month. Runs before the half-year
    # and counted-month sections: a digit standing before the month unit
    # ("tuan 2 thang 10") would otherwise end section (B) with None, and
    # a named month would otherwise swallow the week below in doi_moc.
    _wom = _tuan_cua_thang(frame, hom_nay, cat)
    if _wom is not None:
        return _wom
    # (A) One named half of a year. Two direction tokens, a bare half with
    # no direction, or a half token on a frame that is not a year frame
    # (a named month/day, a non-year unit) asks back instead of the whole
    # year. A resolved range wholly after today asks back as future, with
    # the half span attached.
    first = _ten_ky_list(toks, "half_year_first")
    second = _ten_ky_list(toks, "half_year_second")
    bare = _ten_ky_list(toks, "half_year_bare")
    hits = _khop_khong_chong(t, first + second + bare)
    if hits:
        dirs = [h for h in hits if h[0] in first or h[0] in second]
        parts = _phan_tuyet_doi(frame)
        is_year_frame = ((kieu == "ky_lich" and str(frame.get("don_vi") or "").strip() == "nam")
                         or kieu == "ngay_ten")
        if (len(dirs) != 1 or not is_year_frame
                or "thang" in parts or "ngay" in parts):
            return HoiLai("khong_ro")
        nam = _nam_cua_ky(frame, hom_nay)
        if nam is None:
            if str(frame.get("vi_tri") or "").strip() in ("sau", "sau_nua"):
                return None  # future position, no explicit year: old future path
            return HoiLai("khong_ro")
        if dirs[0][0] in first:
            frm, to = date(nam, 1, 1), date(nam, 6, 30)
        else:
            frm, to = date(nam, 7, 1), date(nam, 12, 31)
        if frm > hom_nay:
            return HoiLai("tuong_lai", **{"from": frm.isoformat(), "to": to.isoformat()})
        frm, to = _cat_mo(frm, to, hom_nay, cat)
        return _ket_qua(frm, to, do_chi_tiet, "khung")
    # (B) 'N months at the start/end of the year': the count stands
    # directly before the month unit ('6 thang' counts, 'thang 6' names
    # June and keeps its old reading). A bare counted span without a year
    # word ('last 6 months') is not this form and keeps the old path.
    counts = _so_thang_dau_cuoi(t, _ten_ky_list(toks, "months_unit"))
    if counts:
        first_side = _cac_khop(t, _ten_ky_list(toks, "months_first"))
        last_side = _cac_khop(t, _ten_ky_list(toks, "months_last"))
        has_year = (bool(_cac_khop(t, _ten_ky_list(toks, "months_year")))
                    or _nam_ro_rang(frame) is not None)
        if len(counts) != 1 or (first_side and last_side):
            return HoiLai("khong_ro")
        if not first_side and not last_side:
            return None
        if not has_year:
            return None
        n = next(iter(counts))
        parts = _phan_tuyet_doi(frame)
        if "ngay" in parts or n < 1 or n > 12:
            return HoiLai("khong_ro")
        nam = _nam_cua_ky(frame, hom_nay)
        if nam is None:
            if str(frame.get("vi_tri") or "").strip() in ("sau", "sau_nua"):
                return None  # future position, no explicit year: old future path
            return HoiLai("khong_ro")
        if first_side:
            frm, to = date(nam, 1, 1), _thang_range(nam, n)[1]
        else:
            frm, to = date(nam, 13 - n, 1), date(nam, 12, 31)
        if frm > hom_nay:
            return HoiLai("tuong_lai", **{"from": frm.isoformat(), "to": to.isoformat()})
        frm, to = _cat_mo(frm, to, hom_nay, cat)
        return _ket_qua(frm, to, do_chi_tiet, "khung")
    # (C) A position inside a month has no business boundary: ask back
    # with the new reason ranh_trong_thang (nearest existing question,
    # hoi_ky_khong_ro, via ontology khung.thoi_gian_hoi_lai). Only a
    # single-month ky_lich frame; ranges (khoang / tu_moc_den_nay) never
    # reach here, and a closing-marker frame belongs to the TON law. A
    # part token bound to the year ('dau nam', start of the year) is not
    # a month part: 'thang 6 dau nam' still names June.
    part_hits = _cac_khop(t, _ten_ky_list(toks, "month_part"))
    year_words = set(_ten_ky_list(toks, "months_year"))
    month_part = False
    for _, _, e in part_hits:
        rest = t[e:].lstrip(" ")
        nxt = rest.split(" ", 1)[0].strip(",.;") if rest else ""
        if nxt not in year_words:
            month_part = True
            break
    if (kieu == "ky_lich" and str(frame.get("don_vi") or "").strip() == "thang"
            and str(frame.get("vi_tri") or "").strip() not in ("sau", "sau_nua")
            and str(frame.get("chot") or "").strip().lower() != "cuoi"
            and month_part):
        return HoiLai("ranh_trong_thang")
    return None


def _range_cua_khung(frame: Any, hom_nay: date, cat: bool, nam_thieu: str = "qua_khu_gan_nhat") -> Optional[Tuple[date, date]]:
    if not isinstance(frame, dict):
        return None
    if frame.get("kieu") == "ky_lich":
        return _pham_vi_ky_lich(frame, hom_nay, cat, nam_thieu)
    if frame.get("kieu") == "ngay_ten":
        return _ngay_ten_range(frame, hom_nay, cat, nam_thieu)
    return None



def doi_moc(thoi_gian: Any, hom_nay: Any, bay_gio: Any, loai_so: Any, *, lich: Any = None) -> Any:
    """Xem docstring dau file. Rac vao -> HoiLai, khong nem ngoai le, khong sua dau vao."""
    try:
        if not isinstance(thoi_gian, dict):
            return HoiLai("khung_la")
        if isinstance(hom_nay, datetime):
            hom_nay = hom_nay.date()
        if not isinstance(hom_nay, date) or not isinstance(bay_gio, datetime):
            return HoiLai("khung_la")
        bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
        info = _loai_info(loai_so)
        cat = bool(info.get("cat_ky_mo"))
        # MOT cho doc nam_thieu: truyen xuong moi duong suy nam (ngay_ten, khoang,
        # tu_moc_den_nay, ngay cua trong_ngay/ca); gia tri la -> che do cu.
        nam_thieu = info.get("nam_thieu") if isinstance(info.get("nam_thieu"), str) else "qua_khu_gan_nhat"
        if nam_thieu not in ("qua_khu_gan_nhat", "gan_nhat_hai_phia", "ke_tiep"):
            nam_thieu = "qua_khu_gan_nhat"
        truc = info.get("truc")
        kieu = thoi_gian.get("kieu")
        if kieu in ("ky_lich", "ngay_ten"):
            _named = _ky_ten_doi_moc(thoi_gian, hom_nay, cat)
            if _named is not None:
                return _named
        if kieu in ("ky_lich", "ngay_ten") and _whole_phrase_week_ask_back(thoi_gian, hom_nay):
            # GS E508: a week named with a relative year ('tuan nay nam
            # ngoai', 'tuan 3 nam ngoai') has no law yet: ask back with
            # 'khong_ro', never the current week.
            return HoiLai("khong_ro")
        if kieu in ("ky_lich", "gan_day") and _names_calendar_month(thoi_gian):
            # PR-S2 (E40, H60): a named month is an absolute period; a missing year takes the nam_thieu rule
            rg = _ngay_ten_range(_khung_ngay_ten(thoi_gian), hom_nay, cat, nam_thieu)
            if rg is None:
                return HoiLai("ngay_ten_la")
            return _ket_qua(rg[0], rg[1], "ngay_ten", "khung")
        if kieu == "ky_lich":
            # 3.2-R v4 normalization of oscillating real-LLM branches, before the
            # plain calendar path: a morning-only phrase is an intraday shift
            # start (CHO-Q2); a counted past span is gan_day; a phrase naming an
            # absolute date/month is ngay_ten.
            if (thoi_gian.get("don_vi") == "ngay" and str(thoi_gian.get("vi_tri") or "").strip() == "nay"
                    and _la_cum_buoi_sang(thoi_gian.get("nguyen_van"))):
                return _doi_trong_ngay({"kieu": "trong_ngay", "nguyen_van": thoi_gian.get("nguyen_van"),
                                        "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                                       hom_nay, bg, lich, cat, nam_thieu)
            # KHOAN-NGAY-TUAN (GS E472 #4): a tuan frame carrying ngay_tuan
            # names ONE day of the target calendar week. Runs BEFORE
            # _la_khoang_dem: the digit inside "thu 7" is a weekday, never
            # a count. A weekday still ahead of today has no actual data:
            # the existing future mechanism (HoiLai "tuong_lai", answered
            # upstream by app._cau_ky_tuong_lai) instead of guessing or
            # falling back to last week. Today being that weekday resolves
            # to today itself. Other don_vi / vi_tri values ignore the
            # field here (hieu_cau drops it for don_vi != tuan).
            if thoi_gian.get("don_vi") == "tuan":
                _wd = _NGAY_TUAN.get(str(thoi_gian.get("ngay_tuan") or "").strip().lower())
                _vt = str(thoi_gian.get("vi_tri") or "").strip()
                if _wd is not None and _vt in ("truoc", "nay", "sau", "sau_nua"):
                    _dich = {"truoc": -1, "nay": 0, "sau": 1, "sau_nua": 2}[_vt]
                    _ngay = (hom_nay - timedelta(days=hom_nay.weekday())
                             + timedelta(weeks=_dich, days=_wd))
                    if _ngay > hom_nay:
                        return HoiLai("tuong_lai")
                    return _ket_qua(_ngay, _ngay, "ky_lich", "khung")
            if _la_khoang_dem(thoi_gian):
                # KHOAN-E628 (GS E541 Q2): a ky_lich counted span is the same
                # counted scope as a direct gan_day frame; _doi_gan_day
                # applies the E483 +1 day from the count alone, so no
                # vi_tri needs to be carried through this bridge.
                return _doi_gan_day({"kieu": "gan_day", "nguyen_van": thoi_gian.get("nguyen_van"),
                                     "don_vi": thoi_gian.get("don_vi"), "so_nguyen_van": thoi_gian.get("nguyen_van")},
                                    hom_nay, bg)
            if _phan_tuyet_doi(thoi_gian):
                rg = _ngay_ten_range(_khung_ngay_ten(thoi_gian), hom_nay, cat, nam_thieu)
                if rg is None:
                    return HoiLai("ngay_ten_la")
                return _ket_qua(rg[0], rg[1], "ngay_ten", "khung")
            # KHOAN-NGAY-TUAN (GS E472 #5): a ky_lich period wholly after
            # today (vi_tri sau/sau_nua) is a future period: no data is
            # guessed, the existing HoiLai "tuong_lai" mechanism answers.
            # KHOAN-K6-C7A (GS E552): the ask-back now carries the whole
            # period span in tham_so, so the caller can name it (e.g.
            # next year -> 2027-01-01..2027-12-31). Other HoiLai
            # "tuong_lai" paths (an hour still ahead today, a weekday
            # still ahead in its week) keep their old tham_so.
            if str(thoi_gian.get("vi_tri") or "").strip() in ("sau", "sau_nua"):
                _rg = _future_ky_lich_range(thoi_gian.get("don_vi"), thoi_gian.get("vi_tri"), hom_nay)
                if _rg is not None:
                    return HoiLai("tuong_lai", **{"from": _rg[0].isoformat(), "to": _rg[1].isoformat()})
                return HoiLai("tuong_lai")
            rg = _pham_vi_ky_lich(thoi_gian, hom_nay, cat, nam_thieu)
            if rg is None:
                return HoiLai("ky_lich_la")
            frm, to = rg
            # E909 (B): truc is the ontology day axis (ontology.yaml
            # truc_ngay_loai_so: san_xuat "06:00", kho/mua_hang/ke_hoach/
            # bao_tri "lich"), so the == "06:00" test identifies the
            # production axis and stays literal; only the returned hour
            # follows the effective day start.

            gio_tu = _day_start_hhmm() if (truc == "06:00" and thoi_gian.get("don_vi") == "ngay"
                                       and str(thoi_gian.get("vi_tri") or "").strip() in ("nay", "truoc", "truoc_nua")) else None
            return _ket_qua(frm, to, "ky_lich", "khung", gio_tu)
        if kieu == "ngay_ten":
            rg = _ngay_ten_range(thoi_gian, hom_nay, cat, nam_thieu)
            if rg is None and str(thoi_gian.get("vi_tri") or "").strip() == "nay" and all(
                    thoi_gian.get(k) in (None, "", {}, [])
                    for k in thoi_gian if k not in ("kieu", "nguyen_van", "vi_tri")):
                # KHOAN-K6-C2 companion (GS E541 Q2): a bare named-day frame
                # that only points at today (vi_tri "nay", no date part and
                # no other field) resolves to today itself, mirroring the
                # kiem_khung rewrite in _normalize_bare_named_day_today for
                # callers that reach doi_moc directly. A frame naming any
                # date part or carrying another field keeps the ask-back.
                rg = (hom_nay, hom_nay)
            if rg is None:
                return HoiLai("ngay_ten_la")
            # TON-CUOI-THANG (GS E452 c): a named month marked cuoi asks
            # for the stock at the closing day, for kho figures only. A month
            # still open keeps its current range (cut to today); any other
            # figure kind, a value outside the enum, or a frame naming a
            # specific day ignores the marker and keeps the whole month.
            if (str(thoi_gian.get("chot") or "").strip().lower() == "cuoi"
                    and loai_so == "kho"):
                cuoi = _ngay_cuoi_thang(thoi_gian, rg)
                if cuoi is not None and not (rg[0] <= hom_nay <= rg[1]):
                    return _ket_qua(cuoi, cuoi, "ngay_ten", "khung")
            return _ket_qua(rg[0], rg[1], "ngay_ten", "khung")
        if kieu == "trong_ngay":
            return _doi_trong_ngay(thoi_gian, hom_nay, bg, lich, cat, nam_thieu)
        if kieu == "ca":
            ngay = _ngay_cua(thoi_gian.get("ngay"), hom_nay, cat, nam_thieu)
            if ngay is None:
                return HoiLai("ngay_la")
            if not isinstance(lich, dict) or ngay not in lich:
                return HoiLai("ca_chua_co_lich")
            return _doi_ca(thoi_gian, ngay, lich[ngay], bg)
        if kieu == "gan_day":
            return _doi_gan_day(thoi_gian, hom_nay, bg)
        if kieu == "latest_day_with_data":
            # KHOAN-GAN-NHAT (GS E249): "ngay gan nhat co du lieu" = cua so tim lui toi da 90 ngay;
            # ngay cu the chi biet SAU khi co du lieu (planner loc ve ngay lon nhat co ban ghi),
            # o day chi tra cua so + danh dau do_chi_tiet de luong sau biet phai loc.
            # KHOAN-GAN-NHAT-V2 (LOI 1): frame LLM thang duong find (moc_bat) nen chi guard o
            # find thi chua du: neu chinh cum LLM trich (nguyen_van) la don vi ky + "gan nhat"
            # ("thang gan nhat", "latest month") thi hoi lai nhu goc thay vi tra cua so 90 ngay.
            # Tai dung bo doc xac dinh (find) thay vi danh sach don vi thu hai; nguyen_van rong
            # hoac vang thi khong phan biet duoc, giu hanh vi V1 (ghi ro trong XONG.txt).
            _quoted = thoi_gian.get("nguyen_van") if isinstance(thoi_gian, dict) else None
            if isinstance(_quoted, str) and _quoted.strip():
                _read = time_expressions.find(_quoted, hom_nay)
                if _read is None:
                    raise HoiLai("kieu_la")
                if _read.get("key") != "latest_day_with_data":
                    # KHOAN-GAN-NHAT-V3 (LOI 3): find() da dat latest_day CUOI nen _read khac
                    # latest nghia la cau that su co mot ky khac; chi _read None (vd "thang gan
                    # nhat") moi hoi lai.
                    # KHOAN-GAN-NHAT-V4 (GS E266): ky ghi ro + "gan nhat" -> NGAY gan nhat co du
                    # lieu TRONG KY DO, khong lay ca ky. Ket qua mang ca hai: cua so = ky ghi ro
                    # (cat toi hom nay nhu moi ky mo cua so thuc, _cat_mo), kieu =
                    # latest_day_with_data de luong sau loc ve ngay lon nhat co ban ghi;
                    # latest_within giu key cua ky de app.py noi ro ky nao khi trong ky rong.
                    # Khung gio (time_window) giu nhu V3: khong phai ky lich, khong ap luat nay.
                    if _read.get("key") == "time_window":
                        return _ket_qua(date.fromisoformat(str(_read["from"])[:10]),
                                        date.fromisoformat(str(_read["to"])[:10]),
                                        str(_read.get("key") or "ky_lich"), "khung",
                                        _read.get("gio_tu"), _read.get("gio_den"))
                    _frm, _to = _cat_mo(date.fromisoformat(str(_read["from"])[:10]),
                                        date.fromisoformat(str(_read["to"])[:10]),
                                        hom_nay, cat)
                    _out = _ket_qua(_frm, _to, "latest_day_with_data", "khung",
                                    _read.get("gio_tu"), _read.get("gio_den"))
                    _out["latest_within"] = str(_read.get("key") or "ky_lich")
                    return _out
            return _ket_qua(*time_expressions.latest_data_lookback_window(hom_nay), "latest_day_with_data", "khung")
        if kieu == "tu_moc_den_nay":
            rg = _range_cua_khung(thoi_gian.get("moc"), hom_nay, cat, nam_thieu)
            if rg is None:
                return HoiLai("moc_la")
            if rg[0] > hom_nay:
                return HoiLai("khung_dao")
            return _ket_qua(rg[0], hom_nay, "tu_moc_den_nay", "khung")
        if kieu == "khoang":
            rg_tu = _range_cua_khung(thoi_gian.get("tu"), hom_nay, cat, nam_thieu)
            rg_den = _range_cua_khung(thoi_gian.get("den"), hom_nay, cat, nam_thieu)
            # GS E681 (GS E680(2)): an endpoint the sub-frame grammar cannot
            # read can still be settled by the ticket's own verbatim field:
            # a start that is only a now/today word (config tu_bay_gio /
            # tu_hom_nay) is NOW, and an end naming the end of the current
            # month closes at this month's last day. Each side falls back
            # on its own; a side with no such reading stays unresolved.
            gio_tu = None
            mo_mo = False
            if rg_tu is None and _la_moc_bay_gio(_truong_dau_khoang(thoi_gian, "tu")):
                rg_tu = (hom_nay, hom_nay)
                gio_tu = bg.strftime("%H:%M")
                mo_mo = True
            if rg_den is None and _la_cuoi_thang_nay(_truong_dau_khoang(thoi_gian, "den"), hom_nay):
                rg_den = _thang_range(hom_nay.year, hom_nay.month)
                mo_mo = True
            if rg_tu is None or rg_den is None:
                return HoiLai("khoang_la")
            if rg_tu[0] > rg_den[1]:
                return HoiLai("khung_dao")
            frm, to = rg_tu[0], rg_den[1]
            if mo_mo:
                # Open-period law by figure kind (ontology cat_ky_mo, read
                # from the loai_so argument): plan / demand figures keep
                # the whole period (now .. month end); actual figures are
                # cut back to today. Ranges resolved from both sub-frames
                # keep their existing behaviour untouched.
                frm, to = _cat_mo(frm, to, hom_nay, cat)
            return _ket_qua(frm, to, "khoang", "khung", gio_tu)
        return HoiLai("kieu_la")
    except HoiLai as e:
        return e
    except Exception:
        return HoiLai("khong_ro")


def day_so_far_args(thoi_gian: Any, hom_nay: Any) -> Optional[Dict[str, str]]:
    """A frame that is exactly today with no hours -> {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}.

    Pure function: no I/O, never reads the real clock. The actual shift start is
    computed later by giai_khung "dau_ca" -> moc_tu_sang (shift calendar, else 06:00).
    Past day / multi-day range / explicit hours / unsure -> None (unchanged behaviour).
    """
    try:
        if not isinstance(thoi_gian, dict):
            return None
        if isinstance(hom_nay, datetime):
            hom_nay = hom_nay.date()
        if not isinstance(hom_nay, date):
            return None
        kieu = thoi_gian.get("kieu")
        if kieu == "trong_ngay":
            if _ngay_cua(thoi_gian.get("ngay"), hom_nay, False) != hom_nay:
                return None
            if str(thoi_gian.get("bat_dau") or "").strip() not in ("dau_ca", "dau_ngay_lam_viec"):
                return None
            if str(thoi_gian.get("ket_thuc") or "").strip() not in ("", "bay_gio"):
                return None
        elif kieu == "ky_lich":
            rg = _pham_vi_ky_lich(thoi_gian, hom_nay, False, "qua_khu_gan_nhat")
            if rg is None or rg[0] != hom_nay or rg[1] != hom_nay:
                return None
        elif kieu == "ngay_ten":
            rg = _ngay_ten_range(thoi_gian, hom_nay, False, "qua_khu_gan_nhat")
            if rg is None or rg[0] != hom_nay or rg[1] != hom_nay:
                return None
        else:
            return None
        if _parse_gio(thoi_gian.get("gio_bat_dau_nguyen_van")) is not None:
            return None
        if _parse_gio(thoi_gian.get("gio_ket_thuc_nguyen_van")) is not None:
            return None
        return {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}
    except Exception:
        return None

def current_shift_args(thoi_gian: Any, hom_nay: Any) -> Optional[Dict[str, str]]:
    """A trong_ngay frame that is exactly today with no hours and bat_dau
    'current_shift' -> {"bat_dau": "current_shift", "ket_thuc": "bay_gio"}.

    Pure function: no I/O, never reads the real clock. The actual shift start
    is computed later by giai_khung 'current_shift' -> the running shift
    (shift calendar, else 06:00). Unlike day_so_far_args this is NOT the
    first shift of the day: a night shift that started yesterday is still
    the current shift. Other starts / past day / explicit hours / unsure
    -> None (the caller falls through to its old path).
    """
    try:
        if not isinstance(thoi_gian, dict):
            return None
        if isinstance(hom_nay, datetime):
            hom_nay = hom_nay.date()
        if not isinstance(hom_nay, date):
            return None
        if thoi_gian.get("kieu") != "trong_ngay":
            return None
        if _ngay_cua(thoi_gian.get("ngay"), hom_nay, False) != hom_nay:
            return None
        if str(thoi_gian.get("bat_dau") or "").strip() != "current_shift":
            return None
        if str(thoi_gian.get("ket_thuc") or "").strip() not in ("", "bay_gio"):
            return None
        if _parse_gio(thoi_gian.get("gio_bat_dau_nguyen_van")) is not None:
            return None
        if _parse_gio(thoi_gian.get("gio_ket_thuc_nguyen_van")) is not None:
            return None
        return {"bat_dau": "current_shift", "ket_thuc": "bay_gio"}
    except Exception:
        return None


def _date_from_arg(v: Any) -> Optional[date]:
    """Date from a resolved arg (date / datetime / "YYYY-MM-DD" / "DD/MM/YYYY"), else None."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        pass
    try:
        return datetime.strptime(s[:10], "%d/%m/%Y").date()
    except ValueError:
        return None


def day_so_far_from_args(args: Any, hom_nay: Any) -> Optional[Dict[str, str]]:
    """E159-B1 (H-2 on RESOLVED args): from = to = today, no hours
    -> {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}.

    Pure function: no I/O, never reads the real clock. Used when the ticket's
    khung.thoi_gian names no day (e.g. a rerun turn: frame missing / khong_co,
    text is a retry phrase) but the resolved from/to are still present. Past
    day / multi-day / any hours (gio_tu/gio_den, bat_dau/ket_thuc, time_window,
    mismatching ngay) -> None (old path unchanged).
    """
    try:
        if not isinstance(args, dict):
            return None
        if isinstance(hom_nay, datetime):
            hom_nay = hom_nay.date()
        if not isinstance(hom_nay, date):
            return None
        if args.get("gio_tu") or args.get("gio_den"):
            return None
        if args.get("bat_dau") or args.get("ket_thuc"):
            return None
        if isinstance(args.get("time_window"), dict):
            return None
        if args.get("ngay") and _date_from_arg(args.get("ngay")) != hom_nay:
            return None
        tu = _date_from_arg(args.get("from"))
        den = _date_from_arg(args.get("to"))
        if tu is None or den is None or tu != hom_nay or den != hom_nay:
            return None
        return {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}
    except Exception:
        return None
