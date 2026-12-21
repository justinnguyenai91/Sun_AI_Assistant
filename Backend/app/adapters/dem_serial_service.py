# -*- coding: utf-8 -*-
"""B66 (chu SP H73 = c, 19/10) — dem SO SERIAL len he thong cua MOT may trong MOT khung gio (cau 1860: "may airleak
test 1 tu luc 19h04 den 20h04 co bao nhieu so serial len he thong").

Nguon so lieu: /production-result/details/search (ket qua san xuat). Moi dong = MOT luot quet cua cong doan; serialQty
= 1 voi SERIAL, > 1 voi MANUAL (kho-du-lieu-MES.md: tram cuoi nhap tay so luong). Vi vay:
  * so serial = so luot quet serialQty == 1 nam trong khung [gio_tu, gio_den) theo gio VN; neu dong co NHAN serial
    rieng (serialNo ...) thi dem nhan KHAC NHAU (DISTINCT), khong dem luot quet lap;
  * dong MANUAL (serialQty > 1) tach rieng, KHONG cong vao so serial;
  * cau tra loi luon ghi nguon "theo ket qua san xuat ghi nhan, co the lech so may dem" (chu SP H73 = c).

Khong gui finalYn (airleak la cong doan GIUA chuyen; finalYn=Y chi giu tram cuoi) va khong gui reflect.
Dong khong mang ma may, chi mang cong doan -> loc bang processPks cua may (core.dim_equipment.process_id); neu cong
doan co nhieu may thi noi ro con so la cua ca cong doan. KHONG doan gio: thieu khung -> hoi lai.
So chi do ham `dem` (thuan) tinh; chat_text chi in lai so do.
"""
import logging
import math
import re
import unicodedata
import weakref
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.ai import khung_tra_loi as ktl  # BAI56: moi cau tra loi vi/en/ko nam o khung_tra_loi (ma ds_*)
from app.dw import gio_vn
from app.planner import chi_so

from .errors import MesAuthError, la_loi_token

logger = logging.getLogger(__name__)

VN = gio_vn.VN
# gio_tu < moc nay -> luot quet co the thuoc ngay san xuat HOM TRUOC (actualDate) -> from lui 1 ngay
MOC_NGAY_SX_GIO = 6
# Ten truong nhan serial MES co the tra (fixture B08d da cat bo serialNo): lay truong dau tien co gia tri
TRUONG_NHAN = ("serialNo", "serialLabelNo", "serial_no", "serialNumber")

NGUON = {lg: ktl.cau("ds_nguon", lg) for lg in ("vi", "en", "ko")}
_GIO_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class _CauCoDinh(Exception):
    """Cau tra loi co dinh, khong qua LLM: giu MA cau trong khung_tra_loi ("ds_" + ly_do) + tham so; vi/en/ko dung khi can.
    Tham so la ham f(lg) -> chuoi duoc tinh theo tung ngon ngu; `hau` = ham f(lg) -> doan noi them cuoi cau."""

    def __init__(self, ly_do: str, hau: Any = None, **tham_so: Any):
        self.ly_do, self.ma, self.tham_so, self.hau = ly_do, "ds_" + ly_do, tham_so, hau
        super().__init__(ly_do)

    def _cau(self, lg: str) -> str:
        tp = {k: (v(lg) if callable(v) else v) for k, v in self.tham_so.items()}
        return ktl.cau(self.ma, lg, **tp) + (self.hau(lg) if self.hau else "")

    @property
    def vi(self) -> str:
        return self._cau("vi")

    @property
    def en(self) -> str:
        return self._cau("en")

    @property
    def ko(self) -> str:
        return self._cau("ko")

    def text(self, locale: Any) -> str:
        return self._cau(_lang(locale))


class HoiLai(_CauCoDinh):
    """Thieu / mo ho khung gio hoac may -> hoi lai, 0 luot MES.

    1B-G1: every raise site maps to the one missing slot the turn
    record must report (time window / machine / factory), so the
    ask-back is recorded as what was actually asked."""

    # GS E668 (2) + E673: 'no_shift_running' is a time-window ask-back like
    # the other reasons here, so its missing slot is 'khung_gio' (see the
    # engine path, which records missing ['period'] for the same question).
    _KHUNG_LY_DO = ("thieu_khung", "khung_hong", "khung_dao", "khung_nhieu_ngay",
                    "khung_qua_nua_dem", "khung_tuong_lai", "hoi_ngay", "ngay_hong",
                    "no_shift_running")

    def __init__(self, ly_do: str, hau: Any = None, **tham_so: Any):
        super().__init__(ly_do, hau=hau, **tham_so)
        if ly_do in self._KHUNG_LY_DO:
            self.missing = "khung_gio"
        elif ly_do in ("nhieu_may", "multiple_stations", "tram_khong_thay"):
            self.missing = "may"
        elif ly_do == "thieu_nha_may":
            self.missing = "factory"
        else:
            self.missing = None


class _M9HoiLai(HoiLai):
    """M9 ask-back: the node is in neither the nightly KG nor the live MES
    catalogue. It renders the shared kg_not_in_catalog sentence verbatim
    (the ontology key, no new sentence key), then the pre-E797 station
    list (ds_tram_khong_thay + overflow suffix), so the catalogue answer
    never drops the E201 suggestions. The missing slot stays 'may'
    through the tram_khong_thay reason."""

    def __init__(self, cum: Any = None, nha_may: Any = None, ten: Any = None, hau: Any = None):
        super().__init__("tram_khong_thay", cum=cum, nha_may=nha_may, ten=ten, hau=hau)

    def _cau(self, lg: str) -> str:
        return ktl.cau("kg_not_in_catalog", lg) + "\n" + super()._cau(lg)


class _MesUnreachableHoiLai(HoiLai):
    """Catalogue source error: MES could not be reached, so absence was
    never established. It renders one cau_loi_mes_unreachable line, then
    the pre-E797 station list (ds_tram_khong_thay + overflow suffix),
    never 'khong co' and never the M9 sentence."""

    def __init__(self, nha_may: Any = None, cum: Any = None, ten: Any = None, hau: Any = None):
        super().__init__("tram_khong_thay", cum=cum, nha_may=nha_may, ten=ten, hau=hau)
        self._nha_may = nha_may

    def _cau(self, lg: str) -> str:
        return ktl.cau_loi_mes_unreachable(lg, self._nha_may) + "\n" + super()._cau(lg)


class KhongThay(_CauCoDinh):
    """Khong thay may / chua co du lieu / chua noi duoc cong doan."""


def _lang(locale: Any) -> str:
    return ("vi", "en", "ko")[ktl.ngon_ngu(locale)]  # C24L: ktl.ngon_ngu la cho DUY NHAT chuan hoa locale


# ----------------------------------------------------------------------------- khung gio
def _chuan_gio(s: Any) -> Optional[str]:
    m = _GIO_RE.match(str(s or "").strip())
    return "%02d:%s" % (int(m.group(1)), m.group(2)) if m else None


def _ngay(s: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(s or "").strip()[:10]) if s else None
    except ValueError:
        return None


def _hoi_ngay_khung_chua_toi(text: Any) -> Optional[HoiLai]:
    """Co khung gio nhung bo doc chung danh dau ly do khong dung duoc -> hoi lai DUNG ly do (khong "thieu khung gio";
    khong doan ngay). B74 chua_toi: gio dau HOM NAY chua toi -> hoi NGAY. B76 tuong_lai: khung o ngay chua toi
    ("ngay mai") -> hoi ngay da qua. B76 qua_nua_dem: "22:00-02:00" -> tach hai khung trong mot ngay.
    Khung da qua -> find ra hom nay nhu cu, khong vao day."""
    try:
        from app.planner import time_expressions
        ks = [x for x in time_expressions.hieu_thoi_gian(str(text or ""), gio_vn.hom_nay())
              if x.get("key") == "time_window"
              and (x.get("chua_toi") or x.get("tuong_lai") or x.get("qua_nua_dem") or x.get("dao"))]
    except Exception as e:  # noqa: BLE001
        logger.info("[DemSerial] hieu_thoi_gian loi %s", type(e).__name__)
        return None
    if not ks:
        return None
    x = ks[0]
    k = "%s–%s" % (x.get("gio_tu"), x.get("gio_den"))
    if x.get("dao"):
        return HoiLai("khung_dao")
    if x.get("qua_nua_dem"):
        return HoiLai("khung_qua_nua_dem", k=k, a=x.get("gio_tu"), b=x.get("gio_den"))
    if x.get("tuong_lai"):
        return HoiLai("khung_tuong_lai", k=k)
    return HoiLai("hoi_ngay", k=k)


def _hoi_khung() -> HoiLai:
    return HoiLai("thieu_khung")


def kiem_ngay_args(args: Any) -> None:
    """args.ngay co nhung khong doc duoc ("31/02") -> HoiLai, khong im lang doi thanh hom nay. Tach khoi doc_khung_gio
    de ham do giu hop dong cu (tra bo ba, khong nem loi cho ngay hong)."""
    a = args if isinstance(args, dict) else {}
    if a.get("ngay") and _ngay(a.get("ngay")) is None:
        x = str(a.get("ngay"))[:20]
        raise HoiLai("ngay_hong", x=x)


def doc_khung_gio(text: Any, args: Optional[dict] = None) -> Tuple[date, str, str]:
    """(ngay, gio_tu 'HH:MM', gio_den 'HH:MM') from args ONLY: args.gio_tu / gio_den
    (+ args.ngay, default today VN). The question text is never re-parsed here:
    the time_expressions.find fallback is removed (B4), so a turn whose window
    did not arrive through args or the ticket frame asks back. Thieu mot dau / khac ngay / vat nua dem
    / khong doc duoc -> HoiLai. KHONG doan gio."""
    a = args if isinstance(args, dict) else {}
    tu, den = _chuan_gio(a.get("gio_tu")), _chuan_gio(a.get("gio_den"))
    ngay = _ngay(a.get("ngay")) if a.get("ngay") else None
    if not (tu and den):
        if a.get("gio_tu") or a.get("gio_den"):
            raise _hoi_khung()                      # moi co mot dau hoac dinh dang hong
        # No find fallback (B4): the text is only consulted for the specific
        # ask-back reason (window not yet arrived / future / overnight /
        # reversed) through _hoi_ngay_khung_chua_toi, never for the window
        # itself; anything else asks back for the window.
        raise _hoi_ngay_khung_chua_toi(text) or _hoi_khung()
    if ngay is None:
        ngay = gio_vn.hom_nay()
    if den <= tu:
        raise HoiLai("khung_dao")
    return ngay, tu, den


# ----------------------------------------------------------------------------- B99: khung giai san + "dau ca"
# Chu SP chot 21:58 21/10: "tu sang" = gio bat dau ca DAU TIEN hom nay theo lich lam viec MES cua nha may
# (/work-calendar/search qua oee_service.lich_hom_nay); khong co lich -> 06:00. Moc cuoi = bay gio.
# Phan NHAN DIEN cum tu ("tu sang toi gio", "sang nay", "since this morning", "오늘 아침부터"...) KHONG o day (S1 chot
# 22:10: khong va regex) — khung hieu cau tang 1 dien args:
#   bat_dau : "dau_ca" (ky hieu: dau ca dau tien hom nay) | datetime ISO ("2026-10-21T08:00", thieu mui gio = gio VN)
#   ket_thuc: "bay_gio" | datetime ISO | bo trong (= bay gio)
# args.gio_tu / gio_den (cach cu) van uu tien khi co.
GIO_SANG_MAC_DINH = "06:00"
BAT_DAU_DAU_CA = "dau_ca"
BAT_DAU_CURRENT_SHIFT = "current_shift"
KET_THUC_BAY_GIO = "bay_gio"
KET_THUC_HET_CA = "het_ca"
_DT_RE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2})(?::[0-9]{2}(?:\.[0-9]+)?)?"
                    r"(Z|[+-][0-9]{2}:?[0-9]{2})?$")


def _doc_dt_vn(v: Any) -> Optional[datetime]:
    """Datetime ISO (str) hoac datetime -> gio VN. Thieu mui gio = gio VN (khung tang 1 noi theo gio nha may)."""
    if isinstance(v, datetime):
        return v.astimezone(VN) if v.tzinfo is not None else v.replace(tzinfo=VN)
    s = str(v or "").strip()
    if not _DT_RE.match(s):
        return None
    try:
        d = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
    except ValueError:
        return None
    return d.astimezone(VN) if d.tzinfo is not None else d.replace(tzinfo=VN)


def co_khung_giai_san(args: Any) -> bool:
    """args co bat_dau (khung tang 1) va KHONG co gio_tu / gio_den (cach cu uu tien)."""
    a = args if isinstance(args, dict) else {}
    return bool(a.get("bat_dau")) and not (a.get("gio_tu") or a.get("gio_den"))


def _hoi_nhieu_ngay() -> HoiLai:
    return HoiLai("khung_nhieu_ngay")


def _hoi_khung_hong(v: Any) -> HoiLai:
    return HoiLai("khung_hong", x=str(v)[:40])


def _rang_sang(bg: datetime, day_start: Optional[Any] = None) -> bool:
    """E904: True when `bg` is before the production-day start (hour and minute).

    An explicit `day_start` wins over the current turn's context value;
    an explicit value that cannot be read falls back to
    current_day_start() -- (6, 0) when the turn set none, the same as
    the old fixed 06:00 bound. Reuses
    planner.shift_frame._resolve_day_start (same semantics)."""
    from app.planner import shift_frame as _sf

    return (bg.hour, bg.minute) < _sf._resolve_day_start(day_start)


def _ctx_day_start_hhmm() -> Optional[str]:
    """The turn's explicitly set day-start as 'HH:MM', else None.

    Only day_start.is_set() counts: an explicit '06:00' returns '06:00',
    while the unset default (6, 0) returns None so callers keep the
    original yaml/constant fallback byte for byte.
    """
    from app.ai import day_start as _ds

    if not _ds.is_set():
        return None
    hour, minute = _ds.current_day_start()
    return "%02d:%02d" % (hour, minute)


def moc_tu_sang(lich: Any, ngay: date, bay_gio: datetime) -> Dict[str, Any]:
    """Ham thuan. lich = ket qua lich_ca.doan_tu_api (hoac None / {"_loi": ...}). Tra {gio_tu 'HH:MM', gio_den 'HH:MM',
    nguon 'lich' | 'mac_dinh' | 'loi_lich', ten_ca, chua_vao_ca, ngay, rang_sang}. Ca dau tien = ca co gio bat dau
    (gio VN) SOM NHAT trong NGAY LICH `ngay`; khong co ca nao -> 06:00. chua_vao_ca = bay gio chua qua moc dau.
    Nguon ca: khoa "dau_ca_ngay_lich" (lich_ca.dau_ca_ngay_lich — theo ngay LICH, khong cat cua so ngay SX 06:00, nen
    ca 1 bat dau 05:00 van giu); khong co khoa do (dict tu dung tay) -> "doan".
    rang_sang = now is before the production-day start (E904: contextvar, default 06:00); still the calendar day today (S1 decided), and the frame sentence states this."""
    if isinstance(lich, dict) and isinstance(lich.get("dau_ca_ngay_lich"), list):
        doan = lich.get("dau_ca_ngay_lich")
    else:
        doan = lich.get("doan") if isinstance(lich, dict) else None
    loi = isinstance(lich, dict) and bool(lich.get("_loi"))
    ung = []
    for x in doan if isinstance(doan, list) else []:
        bd = x.get("bat_dau") if isinstance(x, dict) else None
        if isinstance(bd, datetime) and bd.tzinfo is not None:
            v = bd.astimezone(VN)
            if v.date() == ngay:
                ung.append((v, str(x.get("ten_ca") or x.get("ca") or "")))
    if ung:
        v, ten = min(ung, key=lambda z: z[0])
        gio_tu, nguon = v.strftime("%H:%M"), "lich"
    # Dong cu giu nguyen hinh thuc (dot bien B99 'bo_fallback_0600' tim dung dong nay).
    # P4-GHEP: gio that lay tu cau hinh dong co ghep; hang so chi la du phong khi
    # khong doc duoc cau hinh, nen doi YAML 06:00 -> 07:00 van doi gio mac dinh.
    else:
        gio_tu, nguon, ten = GIO_SANG_MAC_DINH, ("loi_lich" if loi or lich is None else "mac_dinh"), ""
        _ctx = _ctx_day_start_hhmm()
        if _ctx is not None:
            gio_tu = _ctx
        else:
            try:
                from app.planner import thoi_gian_ghep as _tg

                gio_tu = _tg.gio_mac_dinh() or gio_tu
            except Exception:
                pass
    bg = bay_gio.astimezone(VN)
    gio_den = bg.strftime("%H:%M") if bg.date() == ngay else "23:59"
    return {"gio_tu": gio_tu, "gio_den": gio_den, "nguon": nguon, "ten_ca": ten,
            "chua_vao_ca": bg.date() == ngay and gio_den <= gio_tu,
            "ngay": ngay, "rang_sang": bg.date() == ngay and _rang_sang(bg)}


def _calendar_entries(lich: Any) -> List[Dict[str, Any]]:
    """Normalize a calendar argument to a list of day entries: a single
    doan_tu_api entry, a list of entries, or a {date: entry} mapping."""
    if isinstance(lich, dict):
        if "doan" in lich or "dau_ca_ngay_lich" in lich or "_loi" in lich:
            return [lich]
        return [lich[k] for k in sorted(lich, key=str) if isinstance(lich[k], dict)]
    if isinstance(lich, (list, tuple)):
        return [e for e in lich if isinstance(e, dict)]
    return []


def _ngay_dang_ky(entry: Any) -> Optional[date]:
    """Registered workday of a calendar entry (`ngay_sx` from doan_tu_api),
    or None when the entry carries none."""
    v = entry.get("ngay_sx") if isinstance(entry, dict) else None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return _ngay(v)


def _shift_rows_by_line(entries: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Warehouse-style shift rows per line, built from calendar entries that
    were already read: `doan` segments carry absolute start/end datetimes;
    when no segment exists, `dau_ca_ngay_lich` starts are chained (each
    shift ends where the next one on the same line starts). Datetimes are
    naive Vietnam time, the shape shift_frame works in. Nothing is fetched.
    GS E711: `doan` is clipped to the 06:00 production-day window, so a
    night shift crossing it keeps a clipped end (or no segment at all);
    the real calendar end carried separately in `ket_ca_ngay_lich`
    (lich_ca.ket_ca_ngay_lich, matched by line + shift name + start)
    restores that end on the row. It only ever extends an end, never
    shortens one, and a shift with no known real end keeps the old
    chained / open-ended shape.

    A row belongs to the registered workday of its entry (H59: a shift
    belongs to the workday it was registered for, E728/E730), not to the
    calendar day its segment start happens to fall on: a night shift
    registered on day D whose second segment starts after midnight still
    builds one row dated D. An entry without a registered day keeps the
    old behaviour (the segment start's calendar day)."""
    real_ends: Dict[Any, Any] = {}
    for entry in entries:
        ket = entry.get("ket_ca_ngay_lich") if isinstance(entry, dict) else None
        for x in ket if isinstance(ket, list) else []:
            if not isinstance(x, dict):
                continue
            bd, kt = x.get("bat_dau"), x.get("ket_thuc")
            if not (isinstance(bd, datetime) and isinstance(kt, datetime)):
                continue
            bdv = (bd.astimezone(VN) if bd.tzinfo is not None else bd).replace(tzinfo=None)
            ktv = (kt.astimezone(VN) if kt.tzinfo is not None else kt).replace(tzinfo=None)
            if ktv > bdv:
                real_ends[(str(x.get("line") or ""),
                           str(x.get("ten_ca") or x.get("ca") or ""), bdv)] = ktv
    groups: Dict[Any, Dict[str, Any]] = {}
    for entry in entries:
        doan = entry.get("doan") if isinstance(entry, dict) else None
        reg = _ngay_dang_ky(entry)
        for x in doan if isinstance(doan, list) else []:
            if not isinstance(x, dict):
                continue
            bd, kt = x.get("bat_dau"), x.get("ket_thuc")
            if not (isinstance(bd, datetime) and isinstance(kt, datetime)):
                continue
            bdv = bd.astimezone(VN) if bd.tzinfo is not None else bd
            ktv = kt.astimezone(VN) if kt.tzinfo is not None else kt
            line = str(x.get("line") or "")
            name = str(x.get("ten_ca") or x.get("ca") or "")
            d = reg if reg is not None else bdv.date()
            g = groups.setdefault((line, name, d),
                                  {"line_id": line, "date": d.isoformat(), "shift": name, "starts": [], "ends": []})
            g["starts"].append(bdv.replace(tzinfo=None))
            g["ends"].append(ktv.replace(tzinfo=None))
    by_line: Dict[str, List[Dict[str, Any]]] = {}
    for g in groups.values():
        by_line.setdefault(g["line_id"], []).append(
            {"line_id": g["line_id"], "date": g["date"], "shift": g["shift"],
             "fixed_start_at": min(g["starts"]), "fixed_end_at": max(g["ends"]), "excluded": False})
    # GS E711: restore the real end on rows whose `doan` end was clipped
    # at the 06:00 production-day boundary (only ever extends).
    for rows in by_line.values():
        for r in rows:
            real_end = real_ends.get((r["line_id"], r["shift"], r["fixed_start_at"]))
            if real_end is not None and real_end > r["fixed_end_at"]:
                r["fixed_end_at"] = real_end
    starts: Dict[str, List[Any]] = {}
    for entry in entries:
        dau = entry.get("dau_ca_ngay_lich") if isinstance(entry, dict) else None
        # Same registered-day rule as the `doan` branch above: a calendar-day
        # shift start after midnight (e.g. 00:30 on D+1) still belongs to the
        # workday its entry was registered for; without one, keep the old
        # behaviour (the start's own calendar day).
        reg = _ngay_dang_ky(entry)
        for x in dau if isinstance(dau, list) else []:
            if not isinstance(x, dict) or not isinstance(x.get("bat_dau"), datetime):
                continue
            bd = x["bat_dau"]
            bdv = (bd.astimezone(VN) if bd.tzinfo is not None else bd).replace(tzinfo=None)
            starts.setdefault(str(x.get("line") or ""), []).append(
                (bdv, str(x.get("ten_ca") or x.get("ca") or ""),
                 reg if reg is not None else bdv.date()))
    # Merge: `doan` is clipped to the 06:00 production-day window, so a shift
    # starting before it (for example 05:00) survives only in dau_ca_ngay_lich.
    # Add every calendar-day shift start the doan rows of that line lack,
    # chained to the next known start on the same line.
    for line, ds in starts.items():
        ds.sort(key=lambda z: z[0])
        rows = list(by_line.get(line) or [])
        known = {r["fixed_start_at"] for r in rows}
        all_starts = sorted(known | {bdv for bdv, _, _ in ds})
        for bdv, name, d in ds:
            if bdv in known:
                continue
            # GS E711: a start with a known real end (a night shift whose
            # segments were all clipped out of `doan`) is a closed row at
            # that end, not a chained or open-ended one.
            real_end = real_ends.get((line, name, bdv))
            if real_end is not None and real_end > bdv:
                rows.append({"line_id": line, "date": d.isoformat(), "shift": name,
                             "fixed_start_at": bdv, "fixed_end_at": real_end, "excluded": False})
                known.add(bdv)
                continue
            later = [s for s in all_starts if s > bdv]
            # No later start on this line: the shift end is unknown. The start
            # is kept as an open-ended row (fixed_end_at None, no guessed shift
            # length); shift_frame ignores it, current_shift_start resolves it.
            if not later:
                rows.append({"line_id": line, "date": d.isoformat(), "shift": name,
                             "fixed_start_at": bdv, "fixed_end_at": None, "excluded": False,
                             "open_end": True})
                known.add(bdv)
                continue
            end = later[0]
            if end > bdv:
                rows.append({"line_id": line, "date": d.isoformat(), "shift": name,
                             "fixed_start_at": bdv, "fixed_end_at": end, "excluded": False})
                known.add(bdv)
        if rows:
            by_line[line] = rows
    return by_line


FACTORY_CONFIG_PATH = "/factory-configuration/search"
FACTORY_START_CODE = "ST00000001"  # "Factory Start Hour of Day" in Factory Configuration
SHIFT_1_NAME = "SHIFT 1"
SOURCE_FACTORY_CONFIG = "factory_config"
SOURCE_DEFAULT = "mac_dinh"
# E928: the per-service cache is gone; the one shared TTL memo lives in
# app.ai.day_start (get/set/clear_cached_factory_day_start). This name
# stays only as a clear handle, because older tests call
# _FACTORY_DAY_START_CACHE.clear() between cases; it clears the shared memo.
class _FactoryDayStartCacheShim:
    """Clear handle for the shared factory day-start memo."""

    def clear(self) -> None:
        from app.ai import day_start as _ds_shim

        _ds_shim.clear_cached_factory_day_starts()


_FACTORY_DAY_START_CACHE = _FactoryDayStartCacheShim()


def parse_factory_start_hour(rows: Any) -> Optional[str]:
    """Production-day start 'HH:MM' from Factory Configuration rows: the row
    with code ST00000001, field paramValue like '06:00:00'. None when the
    row is missing or its value is unreadable."""
    for row in rows or []:
        if not isinstance(row, dict) or str(row.get("code") or "").strip() != FACTORY_START_CODE:
            continue
        parts = str(row.get("paramValue") or "").strip().split(":")
        if len(parts) >= 2:
            return _chuan_gio("%s:%s" % (parts[0], parts[1]))
        return None
    return None


def default_day_start() -> str:
    """Fallback production-day start when Factory Configuration cannot be
    read: the yaml value (thoi_gian_ghep.gio_mac_dinh); the hardcoded
    constant only when the yaml cannot be read either."""
    try:
        from app.planner import thoi_gian_ghep as _tg

        return _tg.gio_mac_dinh() or GIO_SANG_MAC_DINH
    except Exception:
        return GIO_SANG_MAC_DINH


async def factory_day_start(svc: Any, routing: str, token: Any = None) -> Tuple[str, str]:
    """The ONE production-day-start resolver: (hour 'HH:MM', source).
    Source is 'factory_config' when the hour comes from the MES Factory
    Configuration of this factory (read once per factory and workday, in
    the shared TTL memo of app.ai.day_start), else 'mac_dinh' for the
    yaml/constant fallback. A service may implement factory_start_hour
    itself (OeeService does); otherwise its _fetch_all is called with the
    configuration path."""
    key = str(routing or "").strip().upper()
    from app.ai import day_start as _ds_memo

    cached = _ds_memo.get_cached_factory_day_start(svc, key)
    if cached is not None:
        return cached
    from . import auth_plan

    hour = None
    if callable(getattr(svc, "factory_start_hour", None)):
        try:
            hour = await svc.factory_start_hour(routing, token)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: a declaration error surfaces, never becomes the default hour
        except Exception:
            hour = None
    elif callable(getattr(svc, "_fetch_all", None)):
        try:
            from app.planner.factory_registry import api_code

            fac_api = api_code(routing)
            fdef = (getattr(svc, "_defaults", {}) or {}).get(key) or {}
            rows = await svc._fetch_all(routing, FACTORY_CONFIG_PATH,
                                         {"factoryCode": fac_api,
                                          "factoryPks": fdef.get("factoryPks") or "%s-6" % fac_api}, token)
            hour = parse_factory_start_hour(rows)
        except auth_plan.LOI_KHAI_BAO:
            raise
        except Exception:
            hour = None
    hour = _chuan_gio(hour) if hour else None
    out = (hour, SOURCE_FACTORY_CONFIG) if hour else (default_day_start(), SOURCE_DEFAULT)
    if hour:
        _ds_memo.set_cached_factory_day_start(svc, key, out)  # only a real value is memoized; failures may be retried
    return out


def _k1_frame(line: str, bg: datetime, day_start: Optional[Tuple[str, str]], rows: Any = None) -> Dict[str, Any]:
    """K1 frame (owner law 02/11): a line/factory with no usable calendar is
    one single SHIFT 1 for the whole production day, starting at the
    production-day start hour. At 22:00 -> [06:00, 22:00); at 02:00 ->
    [06:00 of the previous day, 02:00). The start itself is resolved by
    planner.shift_frame.k1_frame_start -- the one K1 law (GS E703): when
    `rows` (the already-read warehouse-style calendar rows) show the
    last shift of the previous day in this line's scope ending after
    the configured hour, the frame starts at that end instead, so the
    night shift's tail is not counted twice. rows=None (no calendar in
    hand) keeps the configured hour."""
    hhmm, source = day_start if day_start else (default_day_start(), SOURCE_DEFAULT)
    from app.planner import shift_frame as _sf

    start = _sf.k1_frame_start(day_start if day_start else (hhmm, source), bg.date(),
                               bg.replace(tzinfo=None), rows=rows,
                               line_id=line or None).replace(tzinfo=VN)
    return {"line": line, "gio_tu": start.strftime("%H:%M"), "gio_den": bg.strftime("%H:%M"),
            "nguon": SOURCE_FACTORY_CONFIG if source == SOURCE_FACTORY_CONFIG else SOURCE_DEFAULT,
            "ten_ca": SHIFT_1_NAME, "chua_vao_ca": False, "ngay": start.date(),
            "rang_sang": _rang_sang(bg, (hhmm, source)), "bat_dau_dt": start, "ket_thuc_dt": start + timedelta(days=1),
            "k1": True}



def current_shift_start(lich: Any, ngay: date, bay_gio: datetime,
                        day_start: Optional[Tuple[str, str]] = None) -> Dict[str, Any]:
    """Pure. Resolve the running shift PER LINE at `bay_gio` from calendar
    entries that were already read (one or two calendar days), through
    planner.shift_frame.current_shift_frame — the single source: a line
    keeps its own calendar, a line with none falls back to the
    factory-level calendar, and only a line with neither falls back to
    the K1 frame of _k1_frame. Same return shape as moc_tu_sang, plus
    bat_dau_dt / ket_thuc_dt and 'per_line' (one frame per line, each
    with its 'line'); the top-level fields describe the earliest
    per-line frame so single-window callers keep a covering window,
    while counting callers must use 'per_line'. A calendar ERROR keeps
    the legacy behaviour: default hour with source loi_lich. When the frame
    reports no running shift ('khong_co_ca', GS E668 (2)), raise
    HoiLai('chua_vao_ca') instead of the K1 frame."""
    entries = _calendar_entries(lich)
    loi = lich is None or any(bool(e.get("_loi")) for e in entries)
    bg = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
    by_line = _shift_rows_by_line(entries)
    per_line: List[Dict[str, Any]] = []
    if by_line and not loi:
        try:
            from app.planner import shift_frame as _sf
        except Exception:
            _sf = None
        if _sf is not None:
            moment = bg.replace(tzinfo=None)
            rows = [r for line_rows in by_line.values() for r in line_rows]
            frame = _sf.current_shift_frame(rows, factory=None, day=ngay, now=moment, day_start=day_start)
            if frame.get("source") == _sf.SOURCE_NO_SHIFT:
                # GS E668 (2) + 4.5 + H69: a calendar exists but no shift is
                # running now (the previous day's shift has ended and today
                # has none), so there is no running shift to count from.
                # Ask back instead of falling back to the K1 default.
                raise HoiLai("chua_vao_ca")
            for line in sorted(by_line):
                f = frame["factory"] if line == "" else frame["per_line"].get(line)
                if f is None:
                    per_line.append(_k1_frame(line, bg, day_start, rows=rows))
                    continue
                start = f["start"].replace(tzinfo=VN)
                # GS E828 (D): ket_thuc_dt is the shift's REAL end (its
                # segment end), not the counting end: the counting end is
                # the next shift's start, which overshoots the real end
                # whenever a gap follows the shift (a night shift ending
                # 07:00 with the next shift at 08:00). het_ca callers read
                # ket_thuc_dt; counting callers keep using the frame end
                # through their own paths.
                _seg_end = f.get("segment_end") if f.get("segment_end") is not None else f.get("end")
                end = _seg_end.replace(tzinfo=VN) if _seg_end is not None else None
                per_line.append({"line": line, "gio_tu": start.strftime("%H:%M"),
                                 "gio_den": bg.strftime("%H:%M"), "nguon": "lich",
                                 "ten_ca": f.get("name") or "", "chua_vao_ca": start > bg,
                                 "ngay": start.date(), "rang_sang": _rang_sang(bg, day_start),
                                 "bat_dau_dt": start, "ket_thuc_dt": end})
    if per_line:
        main = dict(min(per_line, key=lambda f: f["bat_dau_dt"]))
        main["per_line"] = per_line
        return main
    if loi:
        gio_tu, nguon = GIO_SANG_MAC_DINH, "loi_lich"
        _ctx = _ctx_day_start_hhmm()
        if _ctx is not None:
            gio_tu = _ctx
        else:
            try:
                from app.planner import thoi_gian_ghep as _tg

                gio_tu = _tg.gio_mac_dinh() or gio_tu
            except Exception:
                pass
        gio_den = bg.strftime("%H:%M") if bg.date() == ngay else "23:59"
        return {"gio_tu": gio_tu, "gio_den": gio_den, "nguon": nguon, "ten_ca": "",
                "chua_vao_ca": bg.date() == ngay and gio_den <= gio_tu, "ngay": ngay,
                "rang_sang": bg.date() == ngay and _rang_sang(bg, day_start),
                "bat_dau_dt": None, "ket_thuc_dt": None, "per_line": []}
    main = _k1_frame("", bg, day_start)
    main["per_line"] = []
    return main


def _ghi_ngay_lich(m: Dict[str, Any], locale: Any) -> str:
    """00:00-05:59: noi ro "hom nay" la ngay LICH (khong lui ve ngay SX hom truoc)."""
    if not m.get("rang_sang") or not isinstance(m.get("ngay"), date):
        return ""
    return ktl.cau("ds_ghi_ngay_lich", locale, d=m["ngay"].strftime("%d/%m/%Y"))


def mo_ta_khung_sang(m: Dict[str, Any], locale: Any = "vi") -> str:
    """Cau noi ro khung da dung, theo ngon ngu nguoi hoi (+ ghi ngay lich khi 00:00-05:59)."""
    out = _mo_ta_khung(m, locale) + _ghi_ngay_lich(m, locale)
    per_line = m.get("per_line") or []
    starts = {f.get("gio_tu") for f in per_line if isinstance(f, dict)}
    if len(per_line) > 1 and len(starts) > 1:
        detail = ", ".join("%s %s" % (f.get("line"), f.get("gio_tu")) for f in per_line)
        out += " " + ktl.cau("ds_khung_theo_line", locale, chi_tiet=detail)
    return out


def _mo_ta_khung(m: Dict[str, Any], locale: Any) -> str:
    ten = m.get("ten_ca") or ""
    if m.get("nguon") == "lich":
        return ktl.cau("ds_khung_lich", locale, tu=m["gio_tu"], den=m["gio_den"], ca=" — %s" % ten if ten else "")
    if m.get("nguon") == SOURCE_FACTORY_CONFIG:
        return ktl.cau("ds_khung_factory_config", locale, tu=m["gio_tu"], den=m["gio_den"])
    ma = "ds_khung_loi_lich" if m.get("nguon") == "loi_lich" else "ds_khung_mac_dinh"
    return ktl.cau(ma, locale, tu=m["gio_tu"], den=m["gio_den"])


def chua_vao_ca(m: Dict[str, Any]) -> KhongThay:
    ma_nguon = "ds_nguon_lich" if m.get("nguon") == "lich" else "ds_nguon_mac_dinh"
    return KhongThay("chua_vao_ca", hau=lambda lg: _ghi_ngay_lich(m, lg), den=m["gio_den"], tu=m["gio_tu"],
                     nguon=lambda lg: ktl.cau(ma_nguon, lg))


def _mo_cua_so(ngay: date, gio_tu: str, gio_den: str) -> Tuple[datetime, datetime]:
    def _dt(g: str) -> datetime:
        return datetime(ngay.year, ngay.month, ngay.day, int(g[:2]), int(g[3:5]), tzinfo=VN)
    t0, t1 = _dt(gio_tu), _dt(gio_den)
    if t1 < t0:
        # Overnight shift window (MUSE-32S): the end clock time belongs to
        # the next calendar day, e.g. 18:00 -> 02:00 of the running shift.
        t1 = t1 + timedelta(days=1)
    return t0, t1


def _mo_cua_so_nhieu_ngay(d1: date, d2: date, gio_tu: str, gio_den: str) -> Tuple[datetime, datetime]:
    """ONE window over several production days (GS E977): from gio_tu of d1
    to gio_den of the day AFTER d2, so the last production day runs to its
    day start. With gio_tu == gio_den == the day start this is
    d1 day-start -> (d2+1) day-start, one continuous window."""
    def _dt(d: date, g: str) -> datetime:
        return datetime(d.year, d.month, d.day, int(g[:2]), int(g[3:5]), tzinfo=VN)
    return _dt(d1, gio_tu), _dt(d2 + timedelta(days=1), gio_den)


# ----------------------------------------------------------------------------- giai_khung cap module (3.2 G1)
# Tach tu _giai_khung long trong chay(): duong args va duong cau chu ghep dung chung ham nay;
# kieu trong_ngay o kieu_thoi_gian dung chung logic thuan app.planner.kieu_thoi_gian.giai_khung.
# Ham nay chi them luot lich MES (svc.lich_hom_nay) va doi ngoai le sang HoiLai/KhongThay cua dich vu nay.
async def giai_khung(bd: Any, kt: Any, svc: Any, routing: str, token: Any):
    """Giai MOT khung tang 1 (bat_dau / ket_thuc) thanh (ngay, gio_tu, gio_den, khung_sang).
    bat_dau='dau_ca' -> dau ca dau tien hom nay theo lich MES (B99); bat_dau ISO -> khong goi lich.
    Loi lich -> mac dinh kem ghi ro; chua vao ca -> nem chua_vao_ca, khong quet MES.
    Luot lich chi goi sau khi da kiem ket_thuc doc duoc va cung ngay hom nay (khong ton luot MES vo ich)."""
    from app.planner import kieu_thoi_gian as _kt
    from . import auth_plan
    bay_gio = gio_vn.bay_gio()
    _het_ca = isinstance(kt, str) and kt.strip().lower() == KET_THUC_HET_CA
    if _het_ca:
        # GS E828 (C): het_ca is a symbolic end: its real moment is the
        # calendar end of the shift the start resolves to, read below
        # from the same MES calendar this resolver already loads (no
        # extra MES call). Until then, now stands in so the same-day
        # pre-checks below keep their shape.
        t_den = bay_gio.astimezone(VN)
    elif kt in (None, "") or str(kt).strip().lower() == KET_THUC_BAY_GIO:
        t_den = bay_gio.astimezone(VN)
    else:
        t_den = _doc_dt_vn(kt)
        if t_den is None:
            raise _hoi_khung_hong(kt)
    khung_sang = None
    lich = None
    if str(bd).strip().lower() in (BAT_DAU_DAU_CA, BAT_DAU_CURRENT_SHIFT):
        _current = str(bd).strip().lower() == BAT_DAU_CURRENT_SHIFT
        ngay = bay_gio.astimezone(VN).date()
        # ket_thuc ISO khac ngay hom nay -> hoi lai TRUOC luot /work-calendar/search (khong ton luot MES)
        if ngay != t_den.date():
            raise _hoi_nhieu_ngay()
        lich_truoc = None
        try:
            lich = await svc.lich_hom_nay(routing, ngay, token, bao_loi=True)
            if _current:
                # Two-day calendar window: at 02:00 the running shift
                # started yesterday, so yesterday's calendar is read in
                # the same pass (no extra scan/MES data call).
                lich_truoc = await svc.lich_hom_nay(routing, ngay - timedelta(days=1), token, bao_loi=True)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: loi khai bao noi len, khong doi thanh "lich loi -> 06:00"
        except Exception as e:  # noqa: BLE001 - lich la phan phu: loi -> 06:00 kem ghi ro
            logger.info("[DemSerial] lich ca loi %s", type(e).__name__)
            lich = {"_loi": "mes"}
            lich_truoc = {"_loi": "mes"} if _current else None
        if _current:
            entries = [lich_truoc, lich] if isinstance(lich, dict) else []
            day_start = await factory_day_start(svc, routing, token)
            try:
                khung_sang = current_shift_start(entries, ngay, bay_gio, day_start)
            except HoiLai as _e_khong_co_ca:
                # GS E668 (2) + E673: current_shift_start signals no running
                # shift with HoiLai('chua_vao_ca') for the engine caller,
                # but this caller renders through e.text(), whose ds_
                # template for that reason needs den/tu/nguon and would leak
                # placeholders. Convert to the new key, which renders the
                # ask-back question instead. Other reasons pass through.
                if _e_khong_co_ca.ly_do == "chua_vao_ca":
                    raise HoiLai("no_shift_running") from _e_khong_co_ca
                raise
            logger.info("[DemSerial] current shift: %s nguon=%s", khung_sang["gio_tu"], khung_sang["nguon"])
        else:
            khung_sang = moc_tu_sang(lich, ngay, bay_gio)
            # E201: an empty calendar with a readable factory configuration
            # starts at the configured day-start hour (K1), not at the
            # 06:00 default. Only the 'mac_dinh' case is upgraded — a failed
            # calendar read ('loi_lich') keeps its own note. The ask-back
            # flag, the asked-about day and the early-morning flag come from
            # moc_tu_sang; the ask-back flag is recomputed against the K1
            # hour (a K1 frame never asks back on its own, but at 06:30
            # with a 07:00 configured start the shift has not begun).
            if khung_sang.get("nguon") == SOURCE_DEFAULT:
                try:
                    day_start = await factory_day_start(svc, routing, token)
                except auth_plan.LOI_KHAI_BAO:
                    raise
                except Exception:  # noqa: BLE001 - config unreadable: keep the default
                    _ctx = _ctx_day_start_hhmm()
                    day_start = (_ctx or GIO_SANG_MAC_DINH, SOURCE_DEFAULT)
                if day_start[1] == SOURCE_FACTORY_CONFIG:
                    ngay_moc = khung_sang.get("ngay")
                    rang = khung_sang.get("rang_sang")
                    khung_sang = _k1_frame("", bay_gio, day_start)
                    bg_vn = bay_gio.astimezone(VN) if bay_gio.tzinfo is not None else bay_gio.replace(tzinfo=VN)
                    khung_sang["chua_vao_ca"] = bg_vn.date() == ngay and bg_vn.strftime("%H:%M") <= khung_sang["gio_tu"]
                    khung_sang["ngay"] = ngay_moc
                    khung_sang["rang_sang"] = rang
            logger.info("[DemSerial] dau ca: %s nguon=%s", khung_sang["gio_tu"], khung_sang["nguon"])
        if khung_sang["chua_vao_ca"]:
            raise chua_vao_ca(khung_sang)
        if _current and _het_ca:
            # GS E828 (C)+(D): current_shift -> het_ca ends at the running
            # shift's segment end (ket_thuc_dt of current_shift_start,
            # never its counting end). No calendar end in hand -> the
            # het_ca_la ask-back, as on the tier-2 path.
            _end_dt = khung_sang.get("ket_thuc_dt") if isinstance(khung_sang, dict) else None
            if _end_dt is None:
                raise HoiLai("het_ca_la")
            _ks_het = dict(khung_sang)
            _ks_het["gio_den"] = _end_dt.strftime("%H:%M")
            _ks_het["ngay_den"] = _end_dt.date().isoformat()
            _start_dt = khung_sang.get("bat_dau_dt")
            return _with_calendar((_start_dt.date() if _start_dt is not None else ngay,
                    khung_sang["gio_tu"], _end_dt.strftime("%H:%M"), _ks_het), entries)
        if _current:
            try:
                return _with_calendar(_kt.giai_khung(BAT_DAU_CURRENT_SHIFT, kt, bay_gio, lich=entries, ngay=ngay, da_kiem_tra=True, day_start=day_start), entries)
            except _kt.HoiLai as e:
                if e.ly_do == "khung_hong":
                    raise _hoi_khung_hong(e.tham_so.get("x", ""))
                raise HoiLai(e.ly_do, **e.tham_so)
        gio_tu = khung_sang["gio_tu"]
        if _het_ca:
            # GS E828 (C): dau_ca -> het_ca ends at the chain end of the
            # day's first shift, read from the calendar entry already in
            # hand (or the K1 frame's own end when the no-calendar law
            # applied). No end in hand -> the het_ca_la ask-back.
            _end_dt = khung_sang.get("ket_thuc_dt") if isinstance(khung_sang, dict) else None
            if _end_dt is not None:
                _ks_het = dict(khung_sang)
                _ks_het["gio_den"] = _end_dt.strftime("%H:%M")
                _ks_het["ngay_den"] = _end_dt.date().isoformat()
                return _with_calendar((ngay, gio_tu, _end_dt.strftime("%H:%M"), _ks_het), [lich])
            _het = _kt._het_ca_gio(lich, ngay, gio_tu) if isinstance(lich, dict) else None
            if _het is None:
                raise HoiLai("het_ca_la")
            _ks_het = dict(khung_sang)
            _ks_het["gio_den"] = _het[0]
            _ks_het["ngay_den"] = _het[1].isoformat()
            return _with_calendar((ngay, gio_tu, _het[0], _ks_het), [lich])
    else:
        t_tu = _doc_dt_vn(bd)
        if t_tu is None:
            raise _hoi_khung_hong(bd)
        ngay, gio_tu = t_tu.date(), t_tu.strftime("%H:%M")
        if _het_ca:
            # GS E828 (C): an ISO start with a het_ca end reads the start
            # day's calendar entry (one more lich_hom_nay read; GS E833
            # accepts this extra read) and takes the chain end of the
            # shift that starts at the start hour. No chain end in hand
            # -> the het_ca_la ask-back.
            from . import auth_plan
            try:
                _entry = await svc.lich_hom_nay(routing, ngay, token, bao_loi=True)
            except auth_plan.LOI_KHAI_BAO:  # R4 (BAI 54 v5): declaration errors surface, never swallowed
                raise
            except MesAuthError:
                raise
            except Exception:
                _entry = {"_loi": "mes"}
            _het = _kt._het_ca_gio(_entry, ngay, gio_tu) if isinstance(_entry, dict) else None
            if _het is None:
                raise HoiLai("het_ca_la")
            return _with_calendar((ngay, gio_tu, _het[0], {"gio_tu": gio_tu, "gio_den": _het[0], "nguon": "lich", "ten_ca": "", "chua_vao_ca": False, "ngay": ngay, "rang_sang": False, "ngay_den": _het[1].isoformat()}), [_entry])
    # Logic thuan dung chung o kieu_thoi_gian.giai_khung; cac kiem tren la kiem hieu luc
    # cua dich vu nay (da_kiem_tra=True de kiem do khong bi che lap, dot bien B99 van bat duoc).
    try:
        if t_den.date() != ngay:
            raise _hoi_nhieu_ngay()
        gio_den = t_den.strftime("%H:%M")
        if khung_sang:
            khung_sang["gio_den"] = gio_den
        if gio_den <= gio_tu:
            raise HoiLai("khung_dao")
        out = _kt.giai_khung(bd, kt, bay_gio, lich=lich, ngay=ngay if str(bd).strip().lower() == BAT_DAU_DAU_CA else None, da_kiem_tra=True)
        # E201: the shared resolver above re-derives dau_ca from moc_tu_sang
        # (06:00 default); when this service upgraded an empty calendar to
        # the configured K1 hour, the returned frame carries that hour.
        if khung_sang is not None and khung_sang.get("nguon") == SOURCE_FACTORY_CONFIG \
                and str(bd).strip().lower() == BAT_DAU_DAU_CA:
            ngay_out, _gio_tu, gio_den_out, khung_out = out
            khung_out = dict(khung_out or {})
            khung_out.update({"gio_tu": khung_sang["gio_tu"], "nguon": SOURCE_FACTORY_CONFIG,
                              "ten_ca": khung_sang.get("ten_ca") or "",
                              "bat_dau_dt": khung_sang.get("bat_dau_dt"),
                              "ket_thuc_dt": khung_sang.get("ket_thuc_dt")})
            return _with_calendar((ngay_out, khung_sang["gio_tu"], gio_den_out, khung_out), [lich])
        return _with_calendar(out, [lich])
    except _kt.HoiLai as e:
        if e.ly_do == "khung_hong":
            raise _hoi_khung_hong(e.tham_so.get("x", ""))
        raise HoiLai(e.ly_do, **e.tham_so)


# ----------------------------------------------------------------------------- dem (ham thuan)
# Ngay + gio bat buoc, mot regex neo ^...$ (so [0-9] ASCII, khong lap long nhau);
# khong phu thuoc fromisoformat de quyet dinh dang.
_GIO_RE2 = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]"
    r"([0-9]{2}):([0-9]{2})(:[0-9]{2})?(\.[0-9]+)?"
    r"(Z|[+-]([0-9]{2}):?([0-9]{2}))?$"
)


def _gio_vn(v: Any) -> Optional[datetime]:
    """productionTime MES (UTC, '...Z') -> gio VN. Khong mui gio coi la UTC (MES ghi UTC)."""
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not s:
        return None
    m = _GIO_RE2.match(s)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hh, mi = int(m.group(4)), int(m.group(5))
    sss = m.group(6)
    ss = int(sss[1:]) if sss else 0
    frac = m.group(7)
    if sss is None and frac is not None:
        return None
    fdig = frac[1:] if frac else ""
    if not (1 <= mo <= 12 and 1 <= d <= 31 and hh <= 23 and mi <= 59 and ss <= 59):
        return None
    try:
        # ngay that (29/02 ...) hay khong: de datetime quyet dinh
        datetime(y, mo, d)
    except ValueError:
        return None
    us = int((fdig[:6] + "000000")[:6]) if fdig else 0
    tz: Optional[timezone]
    z = m.group(8)
    if z is None:
        tz = timezone.utc
    elif z == "Z":
        tz = timezone.utc
    else:
        oh, om = int(m.group(9)), int(m.group(10))
        if oh > 23 or om > 59:
            return None
        off = timedelta(minutes=oh * 60 + om)
        if z[0] == "-":
            off = -off
        tz = timezone(off)
    try:
        dd = datetime(y, mo, d, hh, mi, ss, us, tzinfo=tz)
    except ValueError:
        return None
    try:
        return dd.astimezone(VN)
    except (OverflowError, ValueError):
        # nam 0001 / 9999 + lech mui gio tran khoi datetime: coi nhu gio khong doc duoc (vao bo_dong), khong lam sap dem
        return None


def _nhan(v: Any) -> str:
    """Nhan serial chuan hoa ('' = khong co nhan)."""
    if isinstance(v, bool) or v is None:
        return ""
    if isinstance(v, int):
        try:
            return str(v)
        except ValueError:
            return ""  # so nguyen > 4300 chu so: khong phai nhan
    if isinstance(v, float):
        if not math.isfinite(v):
            return ""
        if v.is_integer():
            return str(int(v))
        return str(v)
    if isinstance(v, str):
        t = "".join(c for c in v if unicodedata.category(c) not in ("Cc", "Cf"))
        return t.strip()
    return ""


def _so(v: Any) -> Optional[float]:
    return chi_so.so(v)


def _loc_dong(rows: Any, ngay: date, gio_tu: str, gio_den: str, line_windows: Any = None) -> Tuple[List[Tuple[Dict[str, Any], datetime, float]], int]:
    """The ONE row filter shared by dem() and liet_ke(): a row passes when its VN scan time
    (_gio_vn) falls in [gio_tu, gio_den) of `ngay` — or in its own line's window when
    line_windows names its lineCode — and its serialQty is a positive number. Returns
    (passing (row, vn_time, qty) triples in input order, bo_dong) where bo_dong counts the
    rows dropped for an unreadable time or quantity, exactly as dem() has always counted."""
    return _loc_dong_cua_so(rows, *_mo_cua_so(ngay, gio_tu, gio_den), line_windows)


def _loc_dong_cua_so(rows: Any, t0: datetime, t1: datetime, line_windows: Any = None) -> Tuple[List[Tuple[Dict[str, Any], datetime, float]], int]:
    """The same row filter over an explicit absolute window [t0, t1) (GS E977:
    one multi-day window). A row passes when its VN scan time falls in the
    window — or in its own line's window when line_windows names its
    lineCode — and its serialQty is a positive number."""
    qua, bo = [], 0
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        t = _gio_vn(r.get("productionTime"))
        if t is None:
            bo += 1
            continue
        w0, w1 = t0, t1
        if line_windows:
            win = line_windows.get(str(r.get("lineCode") or ""))
            if win is not None:
                w0, w1 = win
        if not (w0 <= t < w1):
            continue
        q = _so(r.get("serialQty"))
        if q is None or q <= 0:
            bo += 1
            continue
        qua.append((r, t, q))
    return qua, bo


def _nhan_dong(r: Dict[str, Any]) -> str:
    """The row's normalized serial label ('' = no label): first non-empty TRUONG_NHAN field."""
    for k in TRUONG_NHAN:
        t2 = _nhan(r.get(k))
        if t2:
            return t2
    return ""


def _txt(v: Any) -> str:
    return "" if v is None else str(v).strip()


# Whitelist of the detail-table columns (English technical keys). A raw MES row is never
# copied: commonCodeShift carries an email and must never reach a detail row or a log line.
CHI_TIET_KEYS = ("serial", "scan_time", "model", "po", "line", "station")
TRAN_CHI_TIET = 1000


def liet_ke(rows: Any, ngay: date, gio_tu: str, gio_den: str, line_windows: Any = None) -> List[Dict[str, Any]]:
    """List the serials dem() counts, under the SAME filter (_loc_dong): serialQty == 1 rows
    only (MANUAL rows stay out), DISTINCT by normalized label keeping the FIRST (earliest)
    scan, and every label-less scan is its own row with an empty serial — so when no row
    carries a label every scan is listed. Invariant: len(result) == dem(...)['so_serial'].
    Sorted by VN scan time ascending, ties by label. Each row holds ONLY the whitelisted
    columns: serial, scan_time (VN, HH:MM:SS), model (modelCode), po (prodOrderNo),
    line (lineCode), station (workstation, falling back to process)."""
    return _liet_ke_qua(_loc_dong(rows, ngay, gio_tu, gio_den, line_windows)[0])


def _liet_ke_cua_so(rows: Any, t0: datetime, t1: datetime, line_windows: Any = None) -> List[Dict[str, Any]]:
    """liet_ke() over an explicit absolute window [t0, t1) (GS E977): the
    detail listing of the serials _dem_cua_so() counts. Invariant:
    len(result) == _dem_cua_so(...)['so_serial']."""
    return _liet_ke_qua(_loc_dong_cua_so(rows, t0, t1, line_windows)[0])


def _liet_ke_qua(qua: Any) -> List[Dict[str, Any]]:
    """Detail listing from passing (row, vn_time, qty) triples: serialQty == 1
    rows only, DISTINCT by normalized label keeping the FIRST (earliest)
    scan; every label-less scan is its own row. Shared by liet_ke() and
    _liet_ke_cua_so() so both list the same serials they count."""
    theo_nhan: Dict[str, Tuple[datetime, Dict[str, Any]]] = {}
    khong_nhan: List[Tuple[datetime, Dict[str, Any]]] = []
    for r, t, q in qua:
        if q != 1:
            continue
        ma = _nhan_dong(r)
        if ma:
            cu = theo_nhan.get(ma)
            if cu is None or t < cu[0]:
                theo_nhan[ma] = (t, r)
        else:
            khong_nhan.append((t, r))
    chon = [(t, ma, r) for ma, (t, r) in theo_nhan.items()] + [(t, "", r) for t, r in khong_nhan]
    chon.sort(key=lambda x: (x[0], x[1]))
    return [{"serial": ma, "scan_time": t.strftime("%H:%M:%S"), "model": _txt(r.get("modelCode")),
             "po": _txt(r.get("prodOrderNo")), "line": _txt(r.get("lineCode")),
             "station": _txt(r.get("workstation")) or _txt(r.get("process"))} for t, ma, r in chon]


def dem(rows: Any, ngay: date, gio_tu: str, gio_den: str, line_windows: Any = None) -> Dict[str, Any]:
    """Dem trong [gio_tu, gio_den) gio VN cua `ngay`. Tra {so_serial, so_luot, co_nhan, trung, khong_nhan, manual_dong,
    manual_qty, bo_dong (khong doc duoc gio / so luong)}. serialQty == 1 -> luot SERIAL; > 1 -> MANUAL (tach rieng).
    line_windows: optional {line_code: (start_dt, end_dt)} — a row carrying a
    lineCode listed there is counted in ITS line's window instead of the
    shared one (per-line running shifts, MUSE-32S round 2)."""
    return _tong_hop(*_loc_dong(rows, ngay, gio_tu, gio_den, line_windows))


def _dem_cua_so(rows: Any, t0: datetime, t1: datetime, line_windows: Any = None) -> Dict[str, Any]:
    """dem() over an explicit absolute window [t0, t1) (GS E977): DISTINCT
    serial labels over the WHOLE window, so a serial scanned on several
    days counts once. Same result shape as dem()."""
    return _tong_hop(*_loc_dong_cua_so(rows, t0, t1, line_windows))


def _tong_hop(qua: Any, bo: int) -> Dict[str, Any]:
    """Aggregate the passing (row, vn_time, qty) triples: serialQty == 1 ->
    a SERIAL scan (DISTINCT by normalized label); > 1 -> MANUAL, kept
    apart. Shared by dem() and _dem_cua_so() so both count the same way."""
    nhan, khong_nhan, so_luot, md, mq = set(), 0, 0, 0, 0.0
    for r, _t, q in qua:
        if q == 1:
            so_luot += 1
            ma = _nhan_dong(r)
            if ma:
                nhan.add(ma)
            else:
                khong_nhan += 1
        else:
            md += 1
            mq += q
    co_nhan = bool(nhan)
    return {"so_serial": len(nhan) + khong_nhan if co_nhan else so_luot, "so_luot": so_luot, "co_nhan": co_nhan,
            "trung": (so_luot - khong_nhan - len(nhan)) if co_nhan else 0, "khong_nhan": khong_nhan if co_nhan else 0,
            "manual_dong": md, "manual_qty": int(mq) if mq == int(mq) else mq, "bo_dong": bo}


# Records without a lineCode form their own group with an empty line key
# (E846); the user-visible label for that group lives in khung_tra_loi
# ('ds_line_unknown'), never as a literal here (BAI56).


def _dem_theo_line(rows: Any, ngay: date, gio_tu: str, gio_den: str, line_windows: Any = None) -> List[Dict[str, Any]]:
    """Count the passing scans per line, from the records themselves: group the
    rows _loc_dong passes by their own lineCode, then dem() each group, so every
    per-line count (distinct serials, scans, MANUAL rows) comes from that line's
    records only. Records without a lineCode form their own group with an empty
    line key. Groups sort by line code, the unknown group last. Empty input
    yields no groups (the caller then keeps the single total row)."""
    qua, _bo = _loc_dong(rows, ngay, gio_tu, gio_den, line_windows)
    theo_line: Dict[str, List[Dict[str, Any]]] = {}
    for r, _t, _q in qua:
        theo_line.setdefault(_txt(r.get("lineCode")), []).append(r)
    out = []
    for line in sorted(theo_line, key=lambda c: (c == "", c)):
        d = dem(theo_line[line], ngay, gio_tu, gio_den, line_windows)
        out.append({"line": line, "so_serial": d["so_serial"], "so_luot": d["so_luot"],
                    "manual_dong": d["manual_dong"], "manual_qty": d["manual_qty"]})
    return out


def _process_keys_of_row(row: Any) -> List[str]:
    """Process identities carried by one scan row: the row's `process`
    value as a string, or a dict's code/name. Only the row's own value is
    read here; no process is guessed from another field."""
    _p = row.get("process") if isinstance(row, dict) else None
    if isinstance(_p, dict):
        return [str(_p.get(k) or "").strip() for k in ("code", "name")
                if str(_p.get(k) or "").strip()]
    return [str(_p).strip()] if str(_p or "").strip() else []


def _workstation_keys_of_row(row: Any) -> List[str]:
    """Station identities carried by one scan row: the row's `workstation`
    value as a string, or a dict's code/name — the same two spellings a
    scan row's `process` value can carry. Only the row's own value is
    read here; no station is guessed from another field."""
    _w = row.get("workstation") if isinstance(row, dict) else None
    if isinstance(_w, dict):
        return [str(_w.get(k) or "").strip() for k in ("code", "name")
                if str(_w.get(k) or "").strip()]
    return [str(_w).strip()] if str(_w or "").strip() else []


def _dem_theo_tram_line(rows: Any, tram_ds: Any, ngay: date, gio_tu: str, gio_den: str,
                       line_windows: Any = None) -> Tuple[List[Dict[str, Any]], int, int]:
    """Count the passing scans per station of one line, from the rows of
    that line only (the caller keeps only this line's lineCode rows).

    A row belongs to a station by its `workstation` value first: the
    row's workstation (station code or name, the same exact-string
    matching as for process keys) names exactly one station of the line.
    Only a row with NO workstation falls back to its process: it belongs
    to a station when its process is one of that station's process keys
    (KG process ancestors, code or name) and to no other station of the
    line. A row whose workstation names no station, or more than one, is
    never re-read through its process and never split by guessing. Each
    station's count is dem() on its own rows, so a serial through two
    stations is counted in both station rows while the line total (dem()
    on all rows) counts it once. Returns (per-station counts, overlap,
    unattributed): overlap is the number of DISTINCT serial labels seen
    in 2+ station row sets; unattributed is the number of DISTINCT serial
    labels that appear only in rows that could not be placed in a station
    — no workstation and a process belonging to no station, or to more
    than one station, of the line, or a workstation naming no station or
    more than one — those serials are in the line total but in no station
    row. Every station of tram_ds is listed, even one with no passing row
    (count 0). With no stations at all every label is unattributed."""
    _khoa: Dict[str, set] = {}
    _tram_ws: Dict[str, set] = {}
    for _i, _t in enumerate(tram_ds or []):
        for _k in (isinstance(_t, dict) and _t.get("process_keys")) or []:
            _khoa.setdefault(str(_k), set()).add(_i)
        for _k in (str(_t.get("ma") or "").strip(), str(_t.get("ten") or "").strip()) if isinstance(_t, dict) else ():
            if _k:
                _tram_ws.setdefault(_k, set()).add(_i)
    _theo_tram: List[List[Dict[str, Any]]] = [[] for _ in (tram_ds or [])]
    _khong_phan: List[Dict[str, Any]] = []
    for _r in rows or []:
        if not isinstance(_r, dict):
            continue
        _ws = _workstation_keys_of_row(_r)
        if _ws:
            _idxs_ws: set = set()
            for _k in _ws:
                _idxs_ws |= _tram_ws.get(_k, set())
            if len(_idxs_ws) == 1:
                _theo_tram[next(iter(_idxs_ws))].append(_r)
            else:
                _khong_phan.append(_r)
            continue
        _idxs: set = set()
        for _k in _process_keys_of_row(_r):
            _idxs |= _khoa.get(_k, set())
        if len(_idxs) == 1:
            _theo_tram[next(iter(_idxs))].append(_r)
        else:
            _khong_phan.append(_r)
    _chi_tiet: List[Dict[str, Any]] = []
    _nhan_theo_tram: List[set] = []
    for _i, _t in enumerate(tram_ds or []):
        _d = dem(_theo_tram[_i], ngay, gio_tu, gio_den, line_windows)
        _chi_tiet.append({"ma": _t.get("ma") or "", "ten": _t.get("ten") or _t.get("ma") or "",
                          "so_serial": _d["so_serial"], "so_luot": _d["so_luot"]})
        _qua, _bo = _loc_dong(_theo_tram[_i], ngay, gio_tu, gio_den, line_windows)
        _nhan_theo_tram.append({_nhan_dong(_r) for _r, _t2, _q in _qua if _q == 1 and _nhan_dong(_r)})
    _so_tram_theo_nhan: Dict[str, int] = {}
    for _nhan_set in _nhan_theo_tram:
        for _nhan in _nhan_set:
            _so_tram_theo_nhan[_nhan] = _so_tram_theo_nhan.get(_nhan, 0) + 1
    _overlap = sum(1 for _c in _so_tram_theo_nhan.values() if _c >= 2)
    _qua_k, _bo_k = _loc_dong(_khong_phan, ngay, gio_tu, gio_den, line_windows)
    _nhan_k = {_nhan_dong(_r) for _r, _t2, _q in _qua_k if _q == 1 and _nhan_dong(_r)}
    _moi_nhan_tram = set().union(*_nhan_theo_tram) if _nhan_theo_tram else set()
    return _chi_tiet, _overlap, len(_nhan_k - _moi_nhan_tram)


def _with_calendar(out: Any, entries: Any) -> Any:
    """Attach the calendar entries already read in this turn to a giai_khung result, so chay() can split by shift without another MES read. `out` is (ngay, gio_tu, gio_den, khung); a missing/empty khung passes through unchanged."""
    if not isinstance(out, tuple) or len(out) != 4 or not isinstance(out[3], dict):
        return out
    kept = [e for e in (entries or []) if isinstance(e, dict)]
    if not kept:
        return out
    khung = dict(out[3])
    khung["calendar_entries"] = kept
    return (out[0], out[1], out[2], khung)


def _shift_windows(entries: Any, ngay: date, gio_tu: str, gio_den: str) -> List[Dict[str, Any]]:
    """Shift windows overlapping the counting window, from calendar entries already read.

    Built from _shift_rows_by_line (the same warehouse-style rows shift_frame consumes): one window per (line, shift name, start) with the row's real end; an open-ended row is chained to the next start on its line, and a last open-ended row is closed at the counting end. Windows are clipped to [gio_tu, gio_den) of `ngay` (naive VN) for assignment, but the displayed hours stay the shift's own start/end. Returns [] when no entry yields a window overlapping the count. No hour is computed here: every bound comes from the calendar rows."""
    t0, t1 = _mo_cua_so(ngay, gio_tu, gio_den)
    t0n, t1n = t0.replace(tzinfo=None), t1.replace(tzinfo=None)
    by_line = _shift_rows_by_line(_calendar_entries(entries))
    out: List[Dict[str, Any]] = []
    for line in sorted(by_line):
        rows = sorted(by_line[line],
                      key=lambda r: (r.get("fixed_start_at") or t0n, str(r.get("shift") or "")))
        for i, r in enumerate(rows):
            start = r.get("fixed_start_at")
            end = r.get("fixed_end_at")
            if not isinstance(start, datetime):
                continue
            if not isinstance(end, datetime):
                later = [s.get("fixed_start_at") for s in rows[i + 1:]
                         if isinstance(s.get("fixed_start_at"), datetime)]
                end = min(later) if later else t1n
            if end <= start or end <= t0n or start >= t1n:
                continue
            out.append({"line": line, "shift": str(r.get("shift") or ""), "start": start, "end": end,
                        "gio_tu": start.strftime("%H:%M"), "gio_den": end.strftime("%H:%M")})
    out.sort(key=lambda w: (w["start"], w["end"], w["line"], w["shift"]))
    return out


def _dem_theo_ca(rows: Any, ngay: date, gio_tu: str, gio_den: str, entries: Any,
                 line_windows: Any = None, theo_line: bool = False) -> Optional[List[Dict[str, Any]]]:
    """Count the passing scans per shift, from the calendar already read.

    Mirrors _dem_theo_line: the rows _loc_dong passes are grouped by the shift window each scan falls in (windows from _shift_windows), then dem() each group, so every per-shift count comes from that group's records only. With theo_line the group key is (line, shift); otherwise shifts with the same name and hours merge across lines. A scan inside the counting window but outside every shift window forms one 'outside shift' group (ngoai_ca True, counting-window hours); it is never dropped, so the group counts always add up to the total. Returns None when no shift window overlaps the counting window at all (no usable calendar), [] when no scan passes the filter."""
    windows = _shift_windows(entries, ngay, gio_tu, gio_den)
    if not windows:
        return None
    qua, _bo = _loc_dong(rows, ngay, gio_tu, gio_den, line_windows)
    if not qua:
        return []
    by_line_windows: Dict[str, List[Dict[str, Any]]] = {}
    for w in windows:
        by_line_windows.setdefault(w["line"], []).append(w)
    groups: Dict[Any, List[Dict[str, Any]]] = {}
    for r, t, _q in qua:
        tn = t.replace(tzinfo=None)
        line = _txt(r.get("lineCode"))
        if line in by_line_windows:
            cands = by_line_windows[line]
        elif line == "":
            cands = windows
        else:
            cands = []
        pick = None
        for w in cands:
            if w["start"] <= tn < w["end"]:
                pick = w
                break
        if pick is None:
            key = (line, None) if theo_line else ("", None)
        elif theo_line:
            key = (line, pick["shift"], pick["start"], pick["end"])
        else:
            key = ("", pick["shift"], pick["start"], pick["end"])
        groups.setdefault(key, []).append(r)
    out: List[Dict[str, Any]] = []
    seen = set()
    for w in windows:
        key = (w["line"], w["shift"], w["start"], w["end"]) if theo_line else ("", w["shift"], w["start"], w["end"])
        if key not in groups or key in seen:
            continue
        seen.add(key)
        d = dem(groups[key], ngay, gio_tu, gio_den, line_windows)
        out.append({"line": key[0], "shift": key[1], "gio_tu": w["gio_tu"], "gio_den": w["gio_den"],
                    "so_serial": d["so_serial"], "so_luot": d["so_luot"],
                    "manual_dong": d["manual_dong"], "manual_qty": d["manual_qty"]})
    for key in sorted([k for k in groups if k[1] is None], key=lambda k: k[0]):
        d = dem(groups[key], ngay, gio_tu, gio_den, line_windows)
        out.append({"line": key[0], "shift": "", "gio_tu": gio_tu, "gio_den": gio_den, "ngoai_ca": True,
                    "so_serial": d["so_serial"], "so_luot": d["so_luot"],
                    "manual_dong": d["manual_dong"], "manual_qty": d["manual_qty"]})
    return out


    return out


def _dem_theo_line_cua_so(rows: Any, t0: datetime, t1: datetime, line_windows: Any = None) -> List[Dict[str, Any]]:
    """_dem_theo_line() over an explicit absolute window [t0, t1) (GS E977):
    per-line counts over the whole multi-day window, DISTINCT within each
    line, same row shape as _dem_theo_line()."""
    qua, _bo = _loc_dong_cua_so(rows, t0, t1, line_windows)
    theo_line: Dict[str, List[Dict[str, Any]]] = {}
    for r, _t, _q in qua:
        theo_line.setdefault(_txt(r.get("lineCode")), []).append(r)
    out = []
    for line in sorted(theo_line, key=lambda c: (c == "", c)):
        d = _dem_cua_so(theo_line[line], t0, t1, line_windows)
        out.append({"line": line, "so_serial": d["so_serial"], "so_luot": d["so_luot"],
                    "manual_dong": d["manual_dong"], "manual_qty": d["manual_qty"]})
    return out


def _dem_theo_ngay_sx(rows: Any, t0: datetime, t1: datetime, d1: date, d2: date) -> List[Dict[str, Any]]:
    """One row per PRODUCTION day in [d1, d2] (GS E977): the passing scans
    are grouped by lich_ca.ngay_sx_cua (a 00:00-05:59 scan belongs to the
    previous production day), then counted per day with _dem_cua_so over
    that day's own day-start window, DISTINCT within the day — so a serial
    scanned on two days counts in BOTH day rows but once in the window
    total. Every day in [d1, d2] yields a row, even with zero scans. The
    day window hours come from t0 (the window's own day start), never a
    hardcoded hour."""
    from app.ai import lich_ca as _lc
    qua, _bo = _loc_dong_cua_so(rows, t0, t1)
    theo_ngay: Dict[date, List[Dict[str, Any]]] = {}
    for r, t, _q in qua:
        _d = _lc.ngay_sx_cua(t)
        if _d is None or not (d1 <= _d <= d2):
            continue
        theo_ngay.setdefault(_d, []).append(r)
    _hh, _mm = t0.hour, t0.minute
    out = []
    _d = d1
    while _d <= d2:
        _w0 = datetime(_d.year, _d.month, _d.day, _hh, _mm, tzinfo=VN)
        _w1 = _w0 + timedelta(days=1)
        _dd = _dem_cua_so(theo_ngay.get(_d, []), _w0, _w1)
        out.append({"ngay": _d, "so_serial": _dd["so_serial"], "so_luot": _dd["so_luot"],
                    "manual_dong": _dd["manual_dong"], "manual_qty": _dd["manual_qty"]})
        _d += timedelta(days=1)
    return out


# GS E993B: the time dimensions dem_serial can split by, and the ones
# whose bucket key comes from a production-day window (see below).
# The set is the time-dimension branch of
# app.planner.entity_aggregation._dim_value (date/month/year/quarter/week):
# 'date' stays with the per-production-day split above (byte as base), the
# other four are bucketed here.
_KY_THOI_GIAN = ("month", "quarter", "year", "week")
_BIET_GROUP_BY = ("line", "shift", "ngay", "date", "day", "ngay_sx") + _KY_THOI_GIAN


def _danh_sach_group_by(args: Any, plan: Any) -> List[str]:
    """group_by as asked by the ticket (plan/args, never the question
    text), as a list of stripped names; [] when the ticket asks for none."""
    _gb = args.get("group_by") if isinstance(args, dict) else None
    if _gb is None:
        _gb = plan.get("group_by") if isinstance(plan, dict) else None
    if isinstance(_gb, str):
        _gb = [_gb]
    if isinstance(_gb, list):
        return [str(g).strip() for g in _gb if str(g).strip()]
    return []


def _dem_theo_ky_sx(rows: Any, t0: datetime, t1: datetime, d1: date, d2: date, dim: str) -> List[Dict[str, Any]]:
    """One row per time bucket of `dim` over the production days [d1, d2]
    (GS E993B): the passing scans are grouped by lich_ca.ngay_sx_cua (a
    00:00-05:59 scan belongs to the previous production day, as in
    _dem_theo_ngay_sx), then the bucket key and its cut come from
    entity_aggregation._dim_value on that production day — month
    '2026-09', quarter '2026-Q3', year 2026, week '2026-W36' — never a
    hard-coded list of buckets here. Each bucket is counted with
    _dem_cua_so over its own production-day window (first day's day
    start to the day after its last day, hours from t0, never a
    hard-coded hour), DISTINCT within the bucket — so a serial scanned
    in two buckets counts in BOTH bucket rows but once in the window
    total. Every bucket touched by a production day in [d1, d2] yields
    a row, even with zero scans. The row also carries the bucket key
    under the dimension's own name (e.g. 'month'), the period column
    phep_tinh.cot_ky already reads, so a two-bucket table can be
    compared across periods by the existing path."""
    from app.ai import lich_ca as _lc
    from app.planner import entity_aggregation as _ea
    qua, _bo = _loc_dong_cua_so(rows, t0, t1)
    theo: Dict[Any, List[Dict[str, Any]]] = {}
    for r, t, _q in qua:
        _d = _lc.ngay_sx_cua(t)
        if _d is None or not (d1 <= _d <= d2):
            continue
        _khoa = _ea._dim_value({"date": _d.isoformat()}, dim, {})[0]
        if _khoa is None:
            continue
        theo.setdefault(_khoa, []).append(r)
    _hh, _mm = t0.hour, t0.minute
    _tat_ca: Dict[Any, List[date]] = {}
    _d = d1
    while _d <= d2:
        _khoa = _ea._dim_value({"date": _d.isoformat()}, dim, {})[0]
        if _khoa is not None:
            _tat_ca.setdefault(_khoa, []).append(_d)
        _d += timedelta(days=1)
    out = []
    for _khoa in sorted(_tat_ca, key=lambda k: min(_tat_ca[k])):
        _ngays = _tat_ca[_khoa]
        _w0 = datetime(_ngays[0].year, _ngays[0].month, _ngays[0].day, _hh, _mm, tzinfo=VN)
        _w1 = datetime(_ngays[-1].year, _ngays[-1].month, _ngays[-1].day, _hh, _mm, tzinfo=VN) + timedelta(days=1)
        _dd = _dem_cua_so(theo.get(_khoa, []), _w0, _w1)
        out.append({dim: _khoa, "bucket": _khoa, "ngay": _ngays[0], "ngay_den": _ngays[-1],
                    "so_serial": _dd["so_serial"], "so_luot": _dd["so_luot"],
                    "manual_dong": _dd["manual_dong"], "manual_qty": _dd["manual_qty"]})
    return out


# ----------------------------------------------------------------------------- cau tra loi
def soan_tra_loi(kq: Dict[str, Any], locale: Any = "vi") -> str:
    """Soan cau tra loi tu ket qua `dem` + thong tin may / khung. Chi in lai so da co trong kq. Moi cau o khung_tra_loi."""
    L = _lang(locale)
    n, d = kq["so_serial"], kq["ngay"]
    ngay_s = "%02d/%02d/%04d" % (d.day, d.month, d.year)
    _tram = kq.get("tram") if isinstance(kq.get("tram"), dict) else None
    _line = kq.get("line") if isinstance(kq.get("line"), dict) else None
    # GS E977: a multi-day count states its production-day range in the
    # first sentence (d1-d2) instead of a single day; the exact window
    # (day start to day start) is added below with the existing sentence.
    _d2 = _ngay(kq.get("ngay_den")) if kq.get("ngay_den") else None
    if _d2 is not None and _d2 != d:
        ngay_s = "%s-%02d/%02d/%04d" % (ngay_s, _d2.day, _d2.month, _d2.year)
    cat = bool(kq.get("bi_cat"))
    if _line:
        # E937B-V2: the line total sentence comes from the shared
        # ds_tl_line template (CAN-S2: S2 adds it at merge, GS E946);
        # a line is never called a station, a class or a process here.
        dong = [ktl.cau("ds_tl_line", L, ap=ktl.cau("ds_ap_it" if cat else "ds_ap_co", L), n=n,
                        line_name=_line.get("ten") or kq["may_ma"], line_code=_line.get("ma") or "",
                        station_count=len(_line.get("tram_ds") or []),
                        machine_count=len(_line.get("may_ds") or []), tu=kq["gio_tu"], den=kq["gio_den"], ngay=ngay_s)]
    elif _tram:
        # E937 V2: the station total sentence comes from the shared
        # ds_tl_station template (ontology.yaml khung.cau_chung); no
        # user-facing word is built in code. E937B: a machine-class
        # group is not a station, so it uses the class template
        # instead (ds_tl_class, CAN-S2: S2 adds it at merge, GS E946).
        # E937B-V2: a process group likewise uses its own template
        # (ds_tl_process, CAN-S2), never the class or station one.
        if _tram.get("nhom") and _tram.get("loai_nhom") == "process":
            dong = [ktl.cau("ds_tl_process", L, ap=ktl.cau("ds_ap_it" if cat else "ds_ap_co", L), n=n,
                            process_name=_tram.get("ten") or kq["may_ma"], process_code=_tram.get("ma") or "",
                            machine_count=len(_tram.get("may_ds") or []), tu=kq["gio_tu"], den=kq["gio_den"], ngay=ngay_s)]
        elif _tram.get("nhom"):
            dong = [ktl.cau("ds_tl_class", L, ap=ktl.cau("ds_ap_it" if cat else "ds_ap_co", L), n=n,
                            class_name=_tram.get("ten") or kq["may_ma"], class_code=_tram.get("ma") or "",
                            machine_count=len(_tram.get("may_ds") or []), tu=kq["gio_tu"], den=kq["gio_den"], ngay=ngay_s)]
        else:
            dong = [ktl.cau("ds_tl_station", L, ap=ktl.cau("ds_ap_it" if cat else "ds_ap_co", L), n=n,
                            station_name=_tram.get("ten") or kq["may_ma"], station_code=_tram.get("ma") or "",
                            machine_count=len(_tram.get("may_ds") or []), tu=kq["gio_tu"], den=kq["gio_den"], ngay=ngay_s)]
    else:
        may = "%s (%s)" % (kq.get("may_ten") or kq["may_ma"], kq["may_ma"]) if kq.get("may_ten") else kq["may_ma"]
        if _d2 is not None and _d2 != d:
            # GS E994: a multi-day count states its production-day range
            # (first day short, last day full; both full across years)
            # and the per-day window in the result's own hours, never a
            # hard-coded day start. The exact window line below
            # (dong_khoang_het_ca) stays byte as base.
            if _d2.year == d.year:
                _rg = "%02d/%02d-%02d/%02d/%04d" % (d.day, d.month, _d2.day, _d2.month, _d2.year)
            else:
                _rg = "%02d/%02d/%04d-%02d/%02d/%04d" % (d.day, d.month, d.year, _d2.day, _d2.month, _d2.year)
            dong = [ktl.cau("ds_tl_dau_nhieu_ngay", L, ap=ktl.cau("ds_ap_it" if cat else "ds_ap_co", L), n=n, may=may, tu=kq["gio_tu"],
                            den=kq["gio_den"], ngay=_rg)]
        else:
            dong = [ktl.cau("ds_tl_dau", L, ap=ktl.cau("ds_ap_it" if cat else "ds_ap_co", L), n=n, may=may, tu=kq["gio_tu"],
                            den=kq["gio_den"], ngay=ngay_s)]
    if _d2 is not None and _d2 != d:
        # The window runs to the day start AFTER the last production day.
        _khoang = ktl.dong_khoang_het_ca(d, kq["gio_tu"], _d2 + timedelta(days=1), kq["gio_den"], locale)
        if _khoang:
            dong.append(_khoang)
    if _line:
        # E937B-V2: one detail row per station of the line (station +
        # its own DISTINCT count), never one row per machine. The line
        # total above is the DISTINCT union, not the sum of these rows.
        for _t in _line.get("tram_ds") or []:
            dong.append(ktl.cau("ds_line_tram_row", L, station_name=_t.get("ten") or _t.get("ma") or "",
                                 station_code=_t.get("ma") or "", so=_t.get("so_serial", 0)))
        # When some DISTINCT serials passed through 2+ stations of the
        # line, the row sum exceeds the total; say so once. Serials in
        # the total but in no station row (their process belongs to no
        # station, or to more than one) are noted once, never guessed.
        # E937B-V4: only when the line HAS stations. With no station at
        # all every serial is unattributed by construction, so the note
        # would only restate the total; a station-less line answers
        # with the DISTINCT total and 0 station rows.
        if (_line.get("overlap") or 0) > 0:
            dong.append(ktl.cau("ds_line_overlap", L, m=_line["overlap"]))
        if (_line.get("khong_phan_tram") or 0) > 0 and _line.get("tram_ds"):
            dong.append(ktl.cau("ds_line_unattributed", L, m=_line["khong_phan_tram"]))
    elif _tram:
        # E937: one detail row per machine of the station (code + its own
        # DISTINCT count). The station total above is the DISTINCT union,
        # not the sum of these rows.
        for _m in _tram.get("may_ds") or []:
            dong.append(ktl.cau("ds_line_row", L, line=_m.get("ma") or "", so=_m.get("so_serial", 0)))
        # E937 V2: when some DISTINCT serials passed through 2+ machines
        # of the station, the row sum exceeds the total; say so once.
        # E937B: a class group uses its own overlap note (ds_class_overlap,
        # CAN-S2), never the station one. E937B-V2: a process group uses
        # its own overlap note (ds_process_overlap, CAN-S2) likewise.
        if (_tram.get("overlap") or 0) > 0:
            dong.append(ktl.cau("ds_process_overlap" if _tram.get("loai_nhom") == "process"
                                else ("ds_class_overlap" if _tram.get("nhom") else "ds_station_overlap"),
                                L, m=_tram["overlap"]))
    if kq.get("rong"):
        dong.append(ktl.cau("ds_tl_rong", L))
    if kq["co_nhan"]:
        cach = ktl.cau("ds_dem_nhan", L, t=ktl.cau("ds_dem_nhan_trung", L, n=kq["trung"]) if kq["trung"] else "")
    else:
        cach = ktl.cau("ds_dem_luot", L)
    dong.append(ktl.cau("ds_cach_dem", L, b=cach))
    if kq.get("khong_nhan"):
        dong.append(ktl.cau("ds_khong_nhan", L, n=kq["khong_nhan"]))
    if kq["manual_dong"]:
        dong.append(ktl.cau("ds_manual", L, d=kq["manual_dong"], q=kq["manual_qty"]))
    if cat:
        dong.append(ktl.cau("ds_cat", L))
    if kq.get("bi_cat_chi_tiet"):
        dong.append(ktl.cau("tk_bi_cat", L, n=TRAN_CHI_TIET))
    if kq.get("so_may", 1) > 1 and not _tram and not _line:
        # E937: not for a station — its machines ARE split per machine below,
        # so the "MES does not split by machine" sentence does not apply.
        # E937B-V2: not for a line either — its stations ARE split below.
        dong.append(ktl.cau("ds_nhieu_may_cd", L, n=kq["so_may"]))
    if kq.get("chua_het_khung"):
        dong.append(ktl.cau("ds_chua_het", L))
    if kq.get("bo_dong"):
        dong.append(ktl.cau("ds_bo_dong", L, n=kq["bo_dong"]))
    dong.append(ktl.cau("ds_lay_luc", L, t=kq["lay_luc"]))
    dong.append(NGUON[L])
    return "\n".join(dong)


# ----------------------------------------------------------------------------- may -> cong doan
SQL_CONG_DOAN = (
    "SELECT DISTINCT ON (e.equipment_code) e.equipment_code, e.equipment_name, e.process_id, "
    "(SELECT count(DISTINCT d.equipment_code) FROM core.dim_equipment d "
    " WHERE d.factory = $1 AND d.process_id = e.process_id AND d.state = 'RUNNING') AS so_may "
    "FROM core.dim_equipment e WHERE e.factory = $1 AND e.equipment_code = $2 "
    "ORDER BY e.equipment_code, e.state IS DISTINCT FROM 'RUNNING', e.equipment_id DESC NULLS LAST"
)


async def _cong_doan(fac_api: str, ma_may: str) -> Optional[Dict[str, Any]]:
    """process_id + so may cung cong doan cua mot may (SQL tham so hoa, doc kho nhu thuc_the.nap_danh_muc_may)."""
    import asyncio

    from . import dw_reader

    async with dw_reader._ket_noi() as conn:
        rec = await asyncio.wait_for(conn.fetchrow(SQL_CONG_DOAN, fac_api, ma_may), dw_reader.COMMAND_TIMEOUT_S + 1)
    return dict(rec) if rec else None


def _process_pk(fac_api: str, process_id: Any) -> str:
    """Khoa PK cua MES co dang '<nha may>-<id>' (nhu factoryPks 'FAC01-6')."""
    return "%s-%s" % (fac_api, process_id)


def _choice_line(option: Dict[str, Any]) -> str:
    """One machine choice: code, station name when the catalogue has one, then the equipment name (3.1e)."""
    station = str(option.get("station") or "").strip()
    name = str(option.get("ten") or "").strip()
    if station and name and station.lower() != name.lower():
        return "• **%s** — %s (%s)" % (option["ma"], station, name)
    return "• **%s** — %s" % (option["ma"], name or station)


_TRAM_TOI_DA = 10
_TRAM_MA_TOI_DA = 3


def _station_groups(dm: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Station groups of the loaded catalogue: (named, unnamed).

    A group is {"label", "codes", "first"}: label is the station name
    (workstation_name) for a named group, or the equipment name (its code
    when the name is empty too) for a machine without a workstation;
    codes are the group's equipment codes in code order and first is the
    group's first choice in that order. Rows are read through
    thuc_the._lua_chon, which dedupes by equipment code and sorts by
    code, so a duplicated code is counted once."""
    from app.planner import thuc_the

    opts = thuc_the._lua_chon(dm, list(range(len(dm))))
    named: Dict[str, Dict[str, Any]] = {}
    unnamed: Dict[str, Dict[str, Any]] = {}
    for opt in opts:
        station = str(opt.get("station") or "").strip()
        if station:
            grp = named.setdefault(_label_key(station), {"label": station, "codes": [], "first": opt})
        else:
            label = str(opt.get("ten") or "").strip() or str(opt.get("ma") or "")
            grp = unnamed.setdefault(_label_key(label), {"label": label, "codes": [], "first": opt})
        grp["codes"].append(str(opt.get("ma") or ""))
    return list(named.values()), list(unnamed.values())


def _group_lines(groups: List[Dict[str, Any]]) -> Tuple[str, int]:
    """(lines, rest) for station groups in the given order: one line per
    group, "station - N: first 3 codes by code", at most 10 lines; rest
    is how many groups did not fit. The count is a bare number, so the
    same lines render identically in vi/en/ko."""
    lines = ["• %s — %d: %s" % (g["label"], len(g["codes"]), ", ".join(g["codes"][:_TRAM_MA_TOI_DA]))
             for g in groups[:_TRAM_TOI_DA]]
    return "\n".join(lines), max(0, len(groups) - _TRAM_TOI_DA)


def _station_lines(dm: Any) -> Tuple[str, int]:
    """One line per station from the loaded catalogue (workstation_name):
    stations sorted by name (case-insensitive), machines without a
    workstation grouped by equipment name and last (see _station_groups
    and _group_lines)."""
    named, unnamed = _station_groups(dm)
    groups = sorted(named, key=lambda g: _label_key(g["label"]))
    groups += sorted(unnamed, key=lambda g: _label_key(g["label"]))
    return _group_lines(groups)


_TYPE_NAME_KINDS = ("tram", "may", "cong_doan", "line")


def _label_key(label: Any) -> str:
    """Grouping / sort key of a station label, through the domain model's
    single comparison function (mo_hinh_mien.ten_chuan, diacritics kept)."""
    from app.dw.mo_hinh_mien import ten_chuan

    return ten_chuan(str(label or ""))


def _fold_words(text: Any) -> List[str]:
    """Words of a name or phrase in comparison form (casefold, no
    diacritics), through the domain model's single comparison function
    (mo_hinh_mien.ten_chuan with strip_diacritics, as _dm_parent_name)."""
    from app.dw.mo_hinh_mien import ten_chuan

    return [w for w in (ten_chuan(word, strip_diacritics=True) for word in str(text or "").split()) if w]


def _strip_type_names(phrase: str) -> str:
    """The phrase without its type names (E201 (A)).

    Reuses ticket_adapter._dm_parent_name — the E138-R3-V5 rule for a
    catalogue parent phrase — once per object kind whose type names the
    ontology declares (station / machine / process / line, in every
    language of mo_hinh_mien ten_loai), repeated until nothing more
    comes off: a leading or trailing type phrase is dropped and the rest
    keeps its original spelling. A phrase made only of type names
    becomes "". No type word is listed here and no pattern is built."""
    from app.planner.ticket_adapter import _dm_parent_name

    try:
        from app.planner.domain_registry import get_registry

        doc = getattr(get_registry(), "_doc", None) or {}
    except Exception:  # noqa: BLE001 - no registry -> kind words only
        doc = {}
    out = phrase
    for _ in range(4):
        changed = False
        for loai in _TYPE_NAME_KINDS:
            rest = _dm_parent_name(out, loai, doc)
            if rest is None:
                return ""
            if rest != out:
                out, changed = rest, True
        if not changed:
            break
    return out


_STATION_RARE_MAX = 4
_STATION_CODE_MIN_LEN = 4


def _station_stem(word: str) -> str:
    """One stem for a comparison word: drop a trailing 'ing' (pressing
    and press, cleaning and clean, welding and weld are the same word
    for matching), so the frequency of a stem counts every spelling."""
    return word[:-3] if len(word) > 4 and word.endswith("ing") else word


def _station_words(text: Any) -> List[str]:
    """Stemmed comparison words of a name or phrase, in order."""
    return [_station_stem(w) for w in _fold_words(text)]


def _station_is_selector(word: str) -> bool:
    """A number or a single letter: it never names a station on its
    own, it only selects inside a group already matched by a rare word."""
    return word.isdigit() or (len(word) == 1 and word.isalpha())


def _station_split_parts(words: List[str], vocab: set) -> set:
    """Extra words from compound tokens: a token that splits into two
    words of the catalogue vocabulary (airleak -> air, leak) also counts
    as those two words, so a spaced and a joined spelling match alike."""
    out = set(words)
    for word in words:
        for cut in range(1, len(word)):
            head, tail = word[:cut], word[cut:]
            if head in vocab and tail in vocab:
                out.add(head)
                out.add(tail)
    return out


def _station_expanded(words: List[str], vocab: set) -> set:
    """Comparison-word set of a name or phrase: the words themselves,
    the joined form of each adjacent pair (air + leak -> airleak), and
    the split parts of compound tokens. Only vocabulary words ever
    split or join, so no substring of a longer word can match alone."""
    out = _station_split_parts(words, vocab)
    for head, tail in zip(words, words[1:]):
        out.add(head + tail)
    return out


def _station_catalogue(dm: Any) -> Dict[str, Any]:
    """The named station groups of the loaded catalogue with the word
    weights of GS E666 (2), all from this catalogue itself: for every
    word, in how many station labels it occurs (df); a word on at most
    _STATION_RARE_MAX labels is rare (distinctive), a word on more is
    common (shared: test, M/C, machine, press). No word is listed here."""
    from collections import Counter

    named, _unnamed = _station_groups(dm)
    raw = {g["label"]: _station_words(g["label"]) for g in named}
    vocab = set()
    for words in raw.values():
        vocab.update(words)
    expanded = {label: _station_expanded(words, vocab) for label, words in raw.items()}
    core = {label: _station_split_parts(words, vocab) for label, words in raw.items()}
    df: Counter = Counter()
    for words in expanded.values():
        for word in words:
            df[word] += 1
    common = {word for word, count in df.items() if count > _STATION_RARE_MAX}
    return {"named": named, "raw": raw, "vocab": vocab, "expanded": expanded,
            "core": core, "df": df, "common": common}



def _station_candidates(dm: Any, phrase: str) -> Tuple[List[Dict[str, Any]], str, Dict[str, Any], List[str], List[str]]:
    """(groups, source, catalogue, selectors, phrase words) for a phrase.

    source 'rare': the groups whose label holds EVERY rare word of the
    phrase (a word the catalogue never uses is skipped, a common word
    alone never matches); source 'series': with no rare word, the groups
    whose label is exactly the phrase words plus one number or letter
    (Core pressing B -> the Core pressing A/C/D/E series, Balance 9 ->
    BALANCE 1..4); source 'code': with no rare word, the one group whose
    label holds a code-like number (>= 4 digits, on exactly one label);
    otherwise no group. A phrase of only a number or a type word has no
    content word and matches nothing."""
    cat = _station_catalogue(dm)
    words = _station_words(phrase)
    selectors = [w for w in words if _station_is_selector(w)]
    content = [w for w in words if not _station_is_selector(w)]
    rare = []
    for word in dict.fromkeys(content):
        if 0 < cat["df"].get(word, 0) <= _STATION_RARE_MAX:
            rare.append(word)
    if rare:
        groups = [g for g in cat["named"]
                  if all(w in cat["expanded"][g["label"]] for w in rare)]
        return groups, "rare", cat, selectors, words
    for selector in selectors:
        if selector.isdigit() and len(selector) >= _STATION_CODE_MIN_LEN:
            hit = [g for g in cat["named"] if selector in cat["raw"][g["label"]]]
            if len(hit) == 1:
                return hit, "code", cat, selectors, words
    if content and selectors:
        groups = [g for g in cat["named"]
                  if {w for w in cat["raw"][g["label"]] if not _station_is_selector(w)} == set(content)]
        return groups, "series", cat, selectors, words
    return [], "none", cat, selectors, words


def _station_word_matches(dm: Any, phrase: str) -> List[Dict[str, Any]]:
    """Candidate station groups for a phrase: the groups holding every
    rare word of the phrase, or, with no rare word, the exact series or
    code group of GS E666 (2). A phrase with no rare word and no series
    or code match (a typo, a bare type word, only common words) matches
    nothing. The caller narrows this group with the phrase's number or
    letter; this function never does."""
    groups, _source, _cat, _selectors, _words = _station_candidates(dm, phrase)
    return groups


def _station_suggestions(dm: Any, phrase: str) -> Tuple[str, int]:
    """The not-found station list ordered by name similarity (E201 (C)):
    difflib ratio between the comparison forms of the phrase and of each
    station name, most similar first, ties by name; machines without a
    station stay last, as in _station_lines. Still at most 10 lines plus
    the caller's more-stations suffix."""
    import difflib

    named, unnamed = _station_groups(dm)
    folded = " ".join(_fold_words(phrase))

    def _key(g: Dict[str, Any]) -> Tuple[float, str]:
        ratio = difflib.SequenceMatcher(None, folded, " ".join(_fold_words(g["label"]))).ratio()
        return (-ratio, _label_key(g["label"]))

    return _group_lines(sorted(named, key=_key) + sorted(unnamed, key=_key))


def _station_partial_code(groups: List[Dict[str, Any]], cat: Dict[str, Any],
                          selectors: List[str]) -> bool:
    """A code-like number (>= 4 digits) that only partly overlaps a number
    on a group label -- it is a strict prefix of one, or has one as a
    strict prefix -- is a partial code, not a selector that merely fails
    to pick: '1010' for '10106' matches no station (E201: a partial word
    never matches). A short selector (1-3 digits) is a series index, not
    a code, so it never triggers this rule."""
    for sel in selectors:
        if not sel.isdigit() or len(sel) < _STATION_CODE_MIN_LEN:
            continue
        for group in groups:
            for tok in cat["raw"][group["label"]]:
                if tok.isdigit() and tok != sel and (tok.startswith(sel) or sel.startswith(tok)):
                    return True
    return False


def _station_decision(dm: Any, phrase: str) -> Tuple[str, Any]:
    """(kind, payload) for a named phrase against the catalogue stations.

    "one" -> the matched station's first choice (the caller then runs
    the existing single-machine flow); "many" -> (lines, rest) of the
    matched stations only, to ask between; "none" -> (lines, rest) of
    the suggestion list. The phrase is matched with its type names
    stripped (E201 (A)); the suggestions score against the stripped
    phrase, or against the phrase itself when it was only a type name.

    A number or a single letter only selects inside the candidate
    group: it picks the one label holding it, lists the labels holding
    it when several do, and when no label of the group holds it the
    whole group is listed (many) -- unless the group is a single
    station the phrase already names in full (every non-common word
    of the label is a word of the phrase), which is then the one
    station. A series or code group is narrowed the same way. A
    code-like number that only partly overlaps a number of the group
    ('1010' for '10106') matches nothing instead: a partial code is
    a mistyped number, not a failed pick."""
    stripped = _strip_type_names(phrase)
    groups, source, cat, selectors, words = _station_candidates(dm, stripped)
    if not groups:
        return "none", _station_suggestions(dm, stripped or phrase)
    if selectors:
        picked = [g for g in groups if any(s in cat["raw"][g["label"]] for s in selectors)]
        if len(picked) == 1:
            return "one", picked[0]["first"]
        if len(picked) > 1:
            return "many", _group_lines(sorted(picked, key=lambda g: _label_key(g["label"])))
        if _station_partial_code(groups, cat, selectors):
            return "none", _station_suggestions(dm, stripped or phrase)
        if source == "rare" and len(groups) == 1:
            rest = {w for w in cat["core"][groups[0]["label"]]
                    if w not in cat["common"] and not _station_is_selector(w)}
            if rest <= _station_split_parts(words, cat["vocab"]):
                return "one", groups[0]["first"]
        return "many", _group_lines(sorted(groups, key=lambda g: _label_key(g["label"])))
    if source == "rare" and len(groups) == 1:
        rest = {w for w in cat["core"][groups[0]["label"]]
                if w not in cat["common"] and not _station_is_selector(w)}
        if rest <= _station_split_parts(words, cat["vocab"]):
            return "one", groups[0]["first"]
    return "many", _group_lines(sorted(groups, key=lambda g: _label_key(g["label"])))


def _machine_phrases(plan_or_ticket: Any) -> List[str]:
    """Non-blank object phrases naming a machine cluster, from the ticket frame.

    A plan / ticket dict reads khung.doi_tuong the way chay() does (each
    item's nguyen_van); a bare phrase list, a single phrase string, or the
    doi_tuong argument of giai_may reads as phrases directly. Anything else
    (no frame, no cluster) yields no phrases. Pure: no question text, no
    KG, no MES, no catalogue read."""
    _raw: Any = None
    if isinstance(plan_or_ticket, dict):
        _khung = plan_or_ticket.get("khung") if isinstance(plan_or_ticket.get("khung"), dict) else {}
        if "doi_tuong" in _khung:
            _raw = _khung.get("doi_tuong")
        elif "doi_tuong" in plan_or_ticket:
            _raw = plan_or_ticket.get("doi_tuong")
    elif isinstance(plan_or_ticket, (list, tuple, str)):
        _raw = plan_or_ticket
    if _raw is None:
        return []
    if isinstance(_raw, (list, tuple)):
        _out: List[str] = []
        for _item in _raw:
            if isinstance(_item, dict):
                _out.append(str(_item.get("nguyen_van") or "").strip())
            else:
                _out.append(str(_item or "").strip())
        return [p for p in _out if p]
    return [str(_raw).strip()] if str(_raw or "").strip() else []


def needs_machine_question(plan_or_ticket: Any) -> bool:
    """True when this turn will ask back for a missing machine (hoi_may).

    The same condition giai_may raises on: the ticket names no machine
    cluster at all. Decided from the ticket / plan alone, before any KG or
    MES lookup can tell whether a named cluster resolves, so a named cluster
    that resolves to nothing still returns False here and keeps the original
    after-grid ask-back."""
    return not _machine_phrases(plan_or_ticket)


def _stations_of_line(index: Any, line_node: Any) -> List[Dict[str, Any]]:
    """Stations of a line node, each with its machines and its process
    keys: [(station, [machines])] from the KG parent edges (the KG tree
    is line -> process -> workstation -> machine, so a station's process
    ancestors identify its scans), sorted by station code. A station's
    process keys are its process ancestors' codes and names, the two
    spellings a scan row's `process` value can carry. [] when the line
    has no station descendant at all."""
    from app.planner import kg_station_resolver as _kg
    _stations = _kg.stations_of(index, [line_node])
    if not _stations:
        return []
    _process_by_code: Dict[str, Any] = {}
    for _n in (index or {}).get("nodes") or []:
        if isinstance(_n, dict) and str(_n.get("node_type") or "") == _kg.PROCESS:
            _process_by_code.setdefault(str(_n.get("code") or ""), _n)
    out: List[Dict[str, Any]] = []
    for _st, _machines in _kg.stations_with_machines(index, _stations):
        _keys: set = set()
        for _pc in _kg.process_codes(index, [_st]):
            _keys.add(str(_pc))
            _nd = _process_by_code.get(str(_pc))
            if _nd is not None:
                _nm = str(_nd.get("name") or "").strip()
                if _nm:
                    _keys.add(_nm)
        out.append({"ma": str(_st.get("code") or ""),
                    "ten": str(_st.get("name") or "") or str(_st.get("code") or ""),
                    "may_ds": [{"ma": str(_m.get("code") or ""),
                               "ten": str(_m.get("name") or "") or str(_m.get("code") or "")}
                              for _m in _machines],
                    "process_keys": sorted(_keys)})
    return out


async def giai_may(text: Any, fac: str, doi_tuong: Any = None) -> Dict[str, Any]:
    """Cau -> {ma, ten, process_id, so_may}. Mo ho / nhieu may -> HoiLai liet ke; khong thay -> KhongThay (goi y nha
    may khac CHI khi token co quyen o do, luat chu SP 16/10); khong co process_id -> KhongThay (khong doan).
    BAI 54 v5: khong con tham so token — nha_may_co_quyen doc khai bao (khong token nguoi hoi -> [], 0 luot MES).
    E138-R3 (C-2/C6): when doi_tuong phrases (the LLM frame's object phrases)
    are given, name matching reads ONLY those phrases — the KG resolver and
    the catalogue matcher never see the whole question, so another word of
    the question cannot change the machine. E312: with no phrases the
    question text is never scanned for a machine (no whole-question
    KG/catalogue match); the turn asks back for the machine instead
    (HoiLai hoi_may, the requires_one 'may' ask-back). A whole-factory /
    group_by-line ticket is decided upstream (_validate, H64) and is
    unchanged here: it reaches this point with no phrases and no machine
    word, so it asks back exactly as before."""
    _phrases = [str(x or "").strip() for x in doi_tuong if str(x or "").strip()] if isinstance(doi_tuong, (list, tuple)) else ([str(doi_tuong).strip()] if str(doi_tuong or "").strip() else [])
    if needs_machine_question(_phrases):
        raise HoiLai("hoi_may")
    _match_texts = _phrases
    _match_text = " ".join(str(x or "") for x in _match_texts)
    from app.planner import thuc_the

    from . import auth_plan
    from app.planner.factory_registry import api_code

    fac_api = api_code(fac)
    # KHOAN-KG-TRAM-V1: a machine name is resolved by the shared KG resolver
    # first (the station -> machines mapping comes from the KG, not from a
    # hand-written table). Only when the KG is unavailable (warehouse off)
    # does the dim_equipment catalogue path below run.
    kq = None
    try:
        from app.planner import kg_station_resolver as _kg

        from . import dw_reader as _dw

        _idx = await _dw.kg_index(fac)
        for _mt in _match_texts:
            _res = _kg.resolve(_idx, _mt)
            if _res["status"] == "single":
                _eq = _kg.equipment_codes(_idx, _res["nodes"])
                if _eq:
                    _node = _res["nodes"][0]
                    _la_tram = str(_node.get("node_type") or "") == _kg.STATION
                    _la_line = str(_node.get("node_type") or "") == _kg.LINE
                    # E937: a station node counts ALL its machines, not just
                    # the first one. E937B: so does any other single node
                    # whose KG equipment codes hold 2+ machines (a machine
                    # class / equipment_class node); a single machine keeps
                    # the old _eq[0] path below. Machines are deduped by
                    # code (a duplicated KG edge must not count twice).
                    # E937B-V2: a line node with 2+ machines is NOT a
                    # station group: it counts DISTINCT serials over the
                    # whole line from ONE line-wide MES fetch, with detail
                    # per station (never per machine). It therefore carries
                    # its own "line" choice with the line's stations, and
                    # never falls through to the station-group path below.
                    # E937B-V3: a line with no station descendant keeps
                    # the line path too (tram_ds []: total only, 0 station
                    # rows); a line with <2 machines keeps the
                    # single-machine path below. _may_ds is built here,
                    # before the line branch, because both branches need it.
                    _ten_may = {str(n.get("code") or ""): str(n.get("name") or "")
                                for n in _kg.equipment_of(_idx, _res["nodes"])}
                    _may_ds, _da_co = [], set()
                    for _ma in _eq:
                        if _ma in _da_co:
                            continue
                        _da_co.add(_ma)
                        _may_ds.append({"ma": _ma, "ten": _ten_may.get(_ma) or _ma})
                    if _la_line and len(_may_ds) >= 2:
                        # E937B-V3: a line with 2+ machines always takes the
                        # line path — ONE line-wide fetch, DISTINCT total,
                        # detail per station. A line with NO station
                        # descendant keeps that path too (tram_ds []: total
                        # only, 0 station rows); it never falls back to the
                        # per-process group path below, which would fetch
                        # once per process.
                        _tram_ds = _stations_of_line(_idx, _node)
                        _ma_line = str(_node.get("code") or _mt).strip() or _eq[0]
                        _ten_line = str(_node.get("name") or _ma_line).strip()
                        _chon = {"ma": _ma_line, "ten": _ten_line, "line": True,
                                 "line_ma": _ma_line, "line_ten": _ten_line,
                                 "may_ds": _may_ds, "tram_ds": _tram_ds}
                        kq = {"chon": _chon,
                              "khong_thay": False, "mo_ho": [], "nhieu": [], "goi_y_nha_may": []}
                        break
                    if _may_ds and (_la_tram or len(_may_ds) >= 2):
                        _ma_nhom = str(_node.get("code") or _mt).strip() or _eq[0]
                        _ten_nhom = str(_node.get("name") or _ma_nhom).strip()
                        # The "tram" flag is the E937 multi-machine counting
                        # path (chay() + soan_tra_loi() branch on it); a class
                        # group is not a station, so it also carries "nhom"
                        # so the answer can use the class sentence
                        # (ds_tl_class / ds_class_overlap, CAN-S2) instead
                        # of the station one.
                        _chon = {"ma": _ma_nhom, "ten": _ten_nhom, "tram": True,
                                 "tram_ma": _ma_nhom, "tram_ten": _ten_nhom,
                                 "may_ds": _may_ds}
                        if not _la_tram:
                            _chon["nhom"] = True
                            # E937B-V2: a process node counts like a station
                            # group (one detail row per machine), but the
                            # answer must not call it a class: it carries
                            # its own group kind for the sentence choice.
                            _chon["loai_nhom"] = ("process" if str(_node.get("node_type") or "") == _kg.PROCESS
                                                 else "class")
                        kq = {"chon": _chon,
                              "khong_thay": False, "mo_ho": [], "nhieu": [], "goi_y_nha_may": []}
                        break
                    kq = {"chon": {"ma": _eq[0], "ten": _node.get("name") or _eq[0]},
                          "khong_thay": False, "mo_ho": [], "nhieu": [], "goi_y_nha_may": []}
                    break
    except Exception as e:  # noqa: BLE001 — KG offline: fall back to the catalogue
        if isinstance(e, auth_plan.LOI_KHAI_BAO):
            raise
        logger.info("[DemSerial] KG resolver unavailable, catalogue fallback: %s", type(e).__name__)
    if kq is None:
        dm = await thuc_the.nap_danh_muc_may(fac)
        if not dm:
            raise KhongThay("dm_rong")
        kq = thuc_the.tim_may(_match_text, fac, dm)
    if kq["chon"] is None and kq["khong_thay"]:
        try:
            quyen = await thuc_the.nha_may_co_quyen(fac_api)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: chua khai / tron / token hong khong phai "khong chung minh duoc quyen"
        except Exception as e:  # noqa: BLE001 — khong chung minh duoc quyen = khong goi y
            logger.info("[DemSerial] kiem quyen loi %s", type(e).__name__)
            quyen = []
        kq = thuc_the.tim_may(_match_text, fac, dm, nha_may_co_quyen=quyen)
    if kq["chon"] is None:
        ds = kq["mo_ho"] or kq["nhieu"]
        if ds:
            ten = "\n".join(_choice_line(x) for x in ds[:10])
            # KHOAN-CHON-MAY-V1 (A): the ask-back also carries the candidate
            # machines as structured data (code, name, station when known),
            # so the next turn's selector window can list them. The text
            # above stays the user-facing list; this attribute is never a
            # template parameter (it must not reach khung_tra_loi).
            _err = HoiLai("nhieu_may", ten=ten)
            _err.candidates = [{"ma": str(x.get("ma") or "").strip(),
                                "ten": str(x.get("ten") or "").strip(),
                                "tram": str(x.get("station") or "").strip()}
                               for x in ds[:10] if isinstance(x, dict) and str(x.get("ma") or "").strip()]
            raise _err
        if not kq.get("khong_thay"):
            if _phrases:
                # GS E188 / V2 + E201: the user named an object phrase, but
                # neither the KG resolver nor the machine matcher resolved
                # it — resolve it against the catalogue stations instead:
                # exactly one word-matching station runs the existing
                # single-machine flow with that station's first machine,
                # several ask between those stations only, and none lists
                # the stations ordered by similarity to the phrase. No
                # machine is guessed and no MES call is made on the
                # ask-back paths. dm is always loaded here: the KG path
                # only returns a result with a chosen machine, so reaching
                # this branch means the catalogue path ran (or raised
                # dm_rong first).
                _kind, _payload = _station_decision(dm, _match_text.strip())
                if _kind == "one":
                    kq = {"chon": _payload, "khong_thay": False, "mo_ho": [], "nhieu": [], "goi_y_nha_may": []}
                elif _kind == "many":
                    ten, con_lai = _payload
                    _hau = (lambda lg: "\n" + ktl.cau("ds_tram_con_lai", lg, n=con_lai)) if con_lai else None
                    raise HoiLai("multiple_stations", ten=ten, hau=_hau)
                else:
                    # M9 law (GS E796): neither the KG nor the machine
                    # catalogue resolved the phrase, so try the live MES
                    # catalogue once through the shared fallback — a
                    # station first, then a machine — with the ticket's
                    # own phrase only, never the question text.
                    from . import dw_reader as _dw_fb

                    _fb = await _dw_fb.catalog_fallback(fac_api, _match_text.strip(),
                                                          ("work_station", "equipment_id"))
                    if _fb.get("found") and _fb.get("node_type") == "equipment_id":
                        kq = {"chon": {"ma": _fb["code"], "ten": _fb.get("name") or _fb["code"]},
                              "khong_thay": False, "mo_ho": [], "nhieu": [], "goi_y_nha_may": []}
                    elif _fb.get("found"):
                        _kind2, _payload2 = _station_decision(dm, (_fb.get("name") or _match_text).strip())
                        if _kind2 == "one":
                            kq = {"chon": _payload2, "khong_thay": False, "mo_ho": [], "nhieu": [],
                                  "goi_y_nha_may": []}
                        elif _kind2 == "many":
                            _ten2, _con2 = _payload2
                            _hau2 = (lambda lg: "\n" + ktl.cau("ds_tram_con_lai", lg, n=_con2)) if _con2 else None
                            raise HoiLai("multiple_stations", ten=_ten2, hau=_hau2)
                        else:
                            # The station is in the live catalogue but no
                            # machine of it is known: ask which machine.
                            raise HoiLai("hoi_may")
                    elif _fb.get("available"):
                        # V2 rule 1: the M9 sentence verbatim, then the old
                        # E201 suggestion list (_payload of the "none"
                        # decision), never instead of it.
                        _ten, _con_lai = _payload
                        _hau = (lambda lg: "\n" + ktl.cau("ds_tram_con_lai", lg, n=_con_lai)) if _con_lai else None
                        raise _M9HoiLai(cum=_match_text.strip(),
                                        nha_may=thuc_the.ten_hien_thi(fac), ten=_ten, hau=_hau)
                    else:
                        # V2 rule 1: one source-error line, then the old
                        # E201 suggestion list, never instead of it.
                        _ten, _con_lai = _payload
                        _hau = (lambda lg: "\n" + ktl.cau("ds_tram_con_lai", lg, n=_con_lai)) if _con_lai else None
                        raise _MesUnreachableHoiLai(thuc_the.ten_hien_thi(fac),
                                                    cum=_match_text.strip(), ten=_ten, hau=_hau)
            else:
                raise HoiLai("hoi_may")
        if kq["chon"] is None:
            goi_y = ", ".join(kq["goi_y_nha_may"])
            raise KhongThay("khong_thay_may",
                            goi_y=(lambda lg: ktl.cau("ds_goi_y_nha_may", lg, ds=goi_y)) if goi_y else "")
    if isinstance(kq.get("chon"), dict) and kq["chon"].get("line"):
        # E937B-V2: a line has no single process either; chay() makes
        # one line-wide fetch and splits by station, so there is nothing
        # to resolve here. The line's stations (with their process keys)
        # travel with the choice.
        _chon = kq["chon"]
        return {"ma": _chon["ma"], "ten": _chon["ten"], "process_id": None,
                "so_may": len(_chon["may_ds"]), "line": True,
                "line_ma": _chon["line_ma"], "line_ten": _chon["line_ten"],
                "may_ds": _chon["may_ds"], "tram_ds": _chon["tram_ds"]}
    if isinstance(kq.get("chon"), dict) and kq["chon"].get("tram"):
        # E937: a station has no single process; chay() reads the process
        # of each machine below, so there is nothing to resolve here.
        _chon = kq["chon"]
        _tra = {"ma": _chon["ma"], "ten": _chon["ten"], "process_id": None,
                "so_may": len(_chon["may_ds"]), "tram": True,
                "tram_ma": _chon["tram_ma"], "tram_ten": _chon["tram_ten"],
                "may_ds": _chon["may_ds"]}
        if _chon.get("nhom"):
            # E937B: a machine-class group, not a station.
            _tra["nhom"] = True
            if _chon.get("loai_nhom"):
                _tra["loai_nhom"] = _chon["loai_nhom"]
        return _tra
    ma, ten = kq["chon"]["ma"], kq["chon"]["ten"]
    try:
        cd = await _cong_doan(fac_api, ma)
    except Exception as e:  # noqa: BLE001
        logger.warning("[DemSerial] doc cong doan loi %s", type(e).__name__)
        cd = None
    if not cd or cd.get("process_id") in (None, ""):
        raise KhongThay("khong_process", ma=ma)
    return {"ma": ma, "ten": ten, "process_id": cd["process_id"], "so_may": int(cd.get("so_may") or 1)}


# ----------------------------------------------------------------------------- chay
# ----------------------------------------------------------------------------- B4: ticket frame branch
# The ticket frame (plan.khung.thoi_gian) is the last window source before the
# args-only fallback in chay(): it goes through the shared tier-2 resolver
# doi_moc, with the dem_serial figure kind (entity serial_count -> san_xuat in
# ontology khung.thoi_gian_loai_so). No new field and no new frame kind: a
# frame that resolves to several days, a reversed window or no hours at all
# asks back with the reasons this service already has.
_KHUNG_PHIEU_LY_DO = {"khung_nhieu_ngay": "khung_nhieu_ngay", "khung_dao": "khung_dao",
                      "khung_hong": "khung_hong", "tuong_lai": "khung_tuong_lai",
                      "qua_nua_dem": "khung_qua_nua_dem"}


def _phieu_co_gio_ro(tg: Dict[str, Any]) -> bool:
    """True when the frame itself names an explicit hour (an hour start/end
    marker or a raw hour string), as opposed to a bare day. The resolver may
    synthesise a start hour for a bare calendar day; that is not an hour the
    asker named."""
    if str(tg.get("bat_dau") or "").strip() == "gio" or str(tg.get("ket_thuc") or "").strip() == "gio":
        return True
    return bool(str(tg.get("gio_bat_dau_nguyen_van") or "").strip()
                or str(tg.get("gio_ket_thuc_nguyen_van") or "").strip())


def _ticket_frame_hours(moc: Any, tg: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """Hours for a ticket-frame ask-back, each side read independently.

    Prefer the resolver HoiLai's own parameters when it names an hour
    (gio_tu / gio_den); otherwise read the frame's verbatim hour spans
    through the service hour normaliser. A side that cannot be read stays
    None, and the caller then raises without parameters, as before.
    """
    params = getattr(moc, "tham_so", None)
    if not isinstance(params, dict):
        params = {}
    start = _chuan_gio(params.get("gio_tu")) or _chuan_gio(tg.get("gio_bat_dau_nguyen_van"))
    end = _chuan_gio(params.get("gio_den")) or _chuan_gio(tg.get("gio_ket_thuc_nguyen_van"))
    return start, end


def khung_tu_phieu(khung: Any) -> Optional[Tuple[Any, ...]]:
    """One day -> (ngay, gio_tu 'HH:MM', gio_den 'HH:MM') as before, or None
    when the frame carries no time at all (missing / khong_co / khong_ro).
    Several days with no explicit hour (GS E977) -> (d1, d2, day_start,
    day_start): ONE window from the production-day start of d1 to the
    same hour of d2+1; the day start comes from the turn's day_start
    context (default_day_start fallback), never a hardcoded hour here.
    Several days WITH an explicit hour keep the old ask-back: an intraday
    hour window is only meaningful for one day. A frame that is present
    but cannot serve the count raises HoiLai: reversed -> khung_dao, no
    hours -> thieu_khung; a resolver ask-back keeps its matching reason.
    One exception (owner law H-2, last line: a past day with no hours keeps
    the old behaviour, this decision is not widened): a single PAST day with
    no explicit hour counts the whole day 00:00-23:59. Today is not covered
    here (the H-2 day-so-far branch runs first in chay); a future day keeps
    its ask-back reason above."""
    tg = khung.get("thoi_gian") if isinstance(khung, dict) else None
    if not isinstance(tg, dict):
        return None
    if str(tg.get("kieu") or "").strip() in ("", "khong_co", "khong_ro"):
        return None
    from app.planner import kieu_thoi_gian as _kt

    hom_nay = gio_vn.hom_nay()
    moc = _kt.doi_moc(tg, hom_nay, gio_vn.bay_gio(), "san_xuat")
    if not isinstance(moc, dict):
        reason = _KHUNG_PHIEU_LY_DO.get(str(getattr(moc, "ly_do", "") or ""), "thieu_khung")
        if reason in ("khung_tuong_lai", "khung_qua_nua_dem"):
            start, end = _ticket_frame_hours(moc, tg)
            if start and end:
                window = "%s–%s" % (start, end)
                if reason == "khung_qua_nua_dem":
                    raise HoiLai(reason, k=window, a=start, b=end)
                raise HoiLai(reason, k=window)
        raise HoiLai(reason)
    d1, d2 = _ngay(moc.get("from")), _ngay(moc.get("to"))
    if d1 is None or d2 is None:
        raise _hoi_khung()
    if d1 != d2:
        if _phieu_co_gio_ro(tg):
            raise HoiLai("khung_nhieu_ngay")
        if d1 > hom_nay:
            raise _hoi_khung()
        _ds = _ctx_day_start_hhmm() or default_day_start()
        return d1, d2, _ds, _ds
    tu, den = _chuan_gio(moc.get("gio_tu")), _chuan_gio(moc.get("gio_den"))
    if not (tu and den):
        if d1 < hom_nay and not _phieu_co_gio_ro(tg):
            return d1, "00:00", "23:59"
        raise _hoi_khung()
    if den <= tu:
        raise HoiLai("khung_dao")
    return d1, tu, den


async def chay(plan: Dict[str, Any]) -> Dict[str, Any]:
    """plan {'filters': {'factoryCode': routing}, 'args': {...}, 'text', 'locale'} (token = khai bao nguoi hoi) ->
    {'chat_text', 'rows'}. HoiLai / KhongThay -> app.py in nguyen van. MES loi -> chat_text bao loi, KHONG co so."""
    from app.planner.factory_registry import api_code

    from . import auth_plan, mes_token
    from .oee_service import SCAN_PATH, get_oee_service

    f = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    locale, text = plan.get("locale"), plan.get("text") or ""
    routing = str(f.get("factoryCode") or "").strip().upper()
    if not routing:
        raise HoiLai("thieu_nha_may")
    # Khung gio TRUOC may / MES: thieu khung thi khong ton luot kho nao
    kiem_ngay_args(args)
    # GS E993B (2): a group_by the service cannot split by is never
    # silently ignored into one merged number: ask back, naming the
    # dimension, before any token / calendar / MES call is spent.
    _la_group_by = _danh_sach_group_by(args, plan)
    _khong_biet = [g for g in _la_group_by if g.lower() not in _BIET_GROUP_BY]
    if _khong_biet:
        # The dimension is named to the user by its ontology label
        # (labels.dimension, per locale); the raw key only when unlabelled.
        from app.planner import unsupported_reason as _ur
        _k = _khong_biet[0]
        raise HoiLai("chua_chia_theo",
                     chieu=lambda lg: _ur.label("dimension", _k, ktl.ngon_ngu(lg)) or _k)
    # BAI 41 SUA: nhu 4 execute — co gui token ma hong -> TokenHong, khong xuong token dich vu.
    # Gop voi B99 (S1 21/10): dat TRUOC luot lich ca vi lich_hom_nay da dung token.
    token = auth_plan.token_nguoi_hoi()  # B62y: mot luat token moi cua (hong -> TokenHong)
    svc = get_oee_service()
    khung_sang: Optional[Dict[str, Any]] = None

    # KHOAN-M1-39 V3 (F): the window comes only from args / the ticket frame
    # (khung_tu_args, then the H-2 frame below). The raw sentence is never
    # re-parsed here for hours (E158): a ticket without hours asks back
    # through the old path instead of guessing from the question text.
    # args gio_tu/gio_den (cach cu) van uu tien.
    _khung_args = None
    try:
        from app.planner import thoi_gian_ghep as _tg

        _khung_args = _tg.khung_tu_args(args)
    except Exception:
        _khung_args = None
    # H-2: LLM frame (khung.thoi_gian) that is exactly today with no hours
    # -> count from the first shift start to now (day_so_far_args), or from
    # the CURRENT shift start when the ticket says current_shift
    # (current_shift_args: a night shift that started yesterday is still
    # the current shift, so it is NOT a day-so-far frame). The rules live
    # in the shared time module; this only calls them. Past days /
    # explicit hours -> None, old path unchanged.
    if _khung_args is None and not (args.get("gio_tu") or args.get("gio_den")):
        try:
            from app.planner import kieu_thoi_gian as _kt_h2

            _khung_llm = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
            _dsf = _kt_h2.day_so_far_args(_khung_llm.get("thoi_gian"), gio_vn.hom_nay())
            if _dsf is None:
                _dsf = _kt_h2.current_shift_args(_khung_llm.get("thoi_gian"), gio_vn.hom_nay())
            if _dsf is None:
                # E159-B1: the ticket frame names no day (e.g. a rerun turn) but the
                # resolved from/to remain -> count from shift start per args.
                _dsf = _kt_h2.day_so_far_from_args(args, gio_vn.hom_nay())
        except Exception:
            _dsf = None
        if _dsf is not None:
            _khung_args = _dsf
    # B4 frame branch: no resolved window and no plain gio_tu/gio_den args ->
    # the ticket frame itself (plan.khung.thoi_gian) through doi_moc. A frame
    # that cannot serve the count raises HoiLai here; no frame at all falls
    # through to the args-only doc_khung_gio, which asks back.
    _khung_phieu: Optional[Tuple[Any, ...]] = None
    if _khung_args is None and not (args.get("gio_tu") or args.get("gio_den")):
        _khung_phieu = khung_tu_phieu(plan.get("khung"))
    _khung_ds = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    _cum_ds = [str(_it.get("nguyen_van") or "").strip() for _it in (_khung_ds.get("doi_tuong") or []) if isinstance(_it, dict)]
    may = None
    if _khung_args is not None:
        # The shift calendar read in giai_khung is a MES call: resolve the machine first so a
        # question without a machine asks back with 0 MES calls (B66-noi 2k).
        may = await giai_may(text, routing, [c for c in _cum_ds if c] or None)
    # GS E977: a 4-tuple frame window is ONE multi-day window (d1 day-start
    # -> (d2+1) day-start); a 3-tuple stays the single-day path, byte as base.
    _nhieu_ngay = False
    _d2: Optional[date] = None
    if _khung_args is not None:
        ngay, gio_tu, gio_den, khung_sang = await giai_khung(_khung_args["bat_dau"], _khung_args["ket_thuc"], svc, routing, token)
    elif _khung_phieu is not None:
        if len(_khung_phieu) == 4:
            ngay, _d2, gio_tu, gio_den = _khung_phieu
            _nhieu_ngay = True
        else:
            ngay, gio_tu, gio_den = _khung_phieu
    else:
        ngay, gio_tu, gio_den = doc_khung_gio(text, args)
    if _nhieu_ngay:
        t0, t1 = _mo_cua_so_nhieu_ngay(ngay, _d2, gio_tu, gio_den)
    else:
        t0, t1 = _mo_cua_so(ngay, gio_tu, gio_den)
    # E900: a het_ca end resolved by giai_khung carries its real end date
    # (khung_sang["ngay_den"], from the calendar chain/segment end); the
    # _mo_cua_so end date is only the fallback when the resolver left none.
    _is_shift_end_ds = isinstance(_khung_args, dict) and str(_khung_args.get("ket_thuc") or "").strip().lower() == "het_ca"
    _end_date_ds = None
    if _nhieu_ngay:
        _end_date_ds = _d2.isoformat()
    if _is_shift_end_ds:
        _raw_end_date_ds = khung_sang.get("ngay_den") if isinstance(khung_sang, dict) else None
        _end_date_ds = str(_raw_end_date_ds)[:10] if _raw_end_date_ds else t1.date().isoformat()
    bay_gio = gio_vn.bay_gio()
    if t0 >= bay_gio:
        raise KhongThay("tuong_lai", tu=gio_tu, den=gio_den, ngay_vi=ngay.strftime("%d/%m/%Y"), ngay_iso=ngay.isoformat())
    if may is None:
        may = await giai_may(text, routing, [c for c in _cum_ds if c] or None)
    fac_api = api_code(routing)
    fdef = (getattr(svc, "_defaults", {}) or {}).get(routing) or {}
    # Always ask MES from the previous day: its from/to filter is not the scan's own time
    # (DJVN 02/11: 1108 scans at 06:xx today came back only with from = yesterday); rows are cut by time below.
    d_from = ngay - timedelta(days=1)
    _tram = may if isinstance(may, dict) and may.get("tram") else None
    _line = may if isinstance(may, dict) and may.get("line") else None
    _nhom_tram: List[Dict[str, Any]] = []
    _bi_cat_line = False
    if _line:
        # E937B-V2: ONE line-wide MES detail fetch for the whole line —
        # no processPks (the same unfiltered call production_intraday
        # and oee _load make for a line), then keep only this line's own
        # rows by their lineCode. No _cong_doan call and no per-process
        # fetch, however many machines the line has. The per-station
        # split below works on these rows only.
        _params_line = {"factoryCode": fac_api, "factoryPks": fdef.get("factoryPks") or "%s-6" % fac_api,
                        "from": d_from.isoformat(), "to": max(ngay, t1.date()).isoformat(), "displayType": "actual"}
        try:
            _items_line = await svc._fetch_all(routing, SCAN_PATH, _params_line, token)
        except auth_plan.LOI_KHAI_BAO:
            raise
        except MesAuthError as e:
            if la_loi_token(e):
                raise
            return {"chat_text": ktl.cau("ds_khong_quyen", locale), "rows": []}
        except Exception as e:  # noqa: BLE001 — 5xx / mang: khong co so
            logger.warning("[DemSerial] MES loi %s", type(e).__name__)
            return {"chat_text": ktl.cau("ds_loi_mes", locale), "rows": []}
        _bi_cat_line = bool(getattr(_items_line, "truncated", 0))
        _ma_line = str(may.get("line_ma") or may.get("ma") or "").strip()
        items = [r for r in _items_line if isinstance(r, dict) and _txt(r.get("lineCode")) == _ma_line]
    elif _tram:
        # E937: scan rows carry no equipment code, only a process, and no
        # verified multi-process filter exists for the details endpoint,
        # so one fetch is made per DISTINCT process of the station's
        # machines (machines sharing a process are fetched once together).
        # The fetch count is the number of distinct processes.
        _may_theo_cd: Dict[Any, List[Dict[str, Any]]] = {}
        for _m in _tram["may_ds"]:
            try:
                _cd = await _cong_doan(fac_api, _m["ma"])
            except Exception:  # noqa: BLE001 — unreadable process: skip machine
                logger.warning("[DemSerial] doc cong doan loi %s", _m["ma"])
                _cd = None
            if not _cd or _cd.get("process_id") in (None, ""):
                logger.warning("[DemSerial] may %s khong co process, bo qua", _m["ma"])
                continue
            _may_theo_cd.setdefault(_cd["process_id"], []).append(_m)
        if not _may_theo_cd:
            raise KhongThay("khong_process", ma=_tram["may_ds"][0]["ma"])
        for _pid, _may_nhom in _may_theo_cd.items():
            _params = {"factoryCode": fac_api, "factoryPks": fdef.get("factoryPks") or "%s-6" % fac_api,
                       "from": d_from.isoformat(), "to": max(ngay, t1.date()).isoformat(), "displayType": "actual",
                       "processPks": _process_pk(fac_api, _pid)}
            try:
                _items_nhom = await svc._fetch_all(routing, SCAN_PATH, _params, token)
            except auth_plan.LOI_KHAI_BAO:
                raise
            except MesAuthError as e:
                if la_loi_token(e):
                    raise
                return {"chat_text": ktl.cau("ds_khong_quyen", locale), "rows": []}
            except Exception as e:  # noqa: BLE001 — 5xx / mang: khong co so
                logger.warning("[DemSerial] MES loi %s", type(e).__name__)
                return {"chat_text": ktl.cau("ds_loi_mes", locale), "rows": []}
            _qs = {str(r.get("process")) for r in _items_nhom if isinstance(r, dict) and r.get("process")}
            if len(_qs) > 1:
                logger.warning("[DemSerial] processPks khong loc: %d cong doan", len(_qs))
                return {"chat_text": ktl.cau("ds_loi_mes", locale), "rows": []}
            _nhom_tram.append({"process_id": _pid, "may": _may_nhom, "items": _items_nhom})
        items = [r for _g in _nhom_tram for r in _g["items"]]
    else:
        params = {"factoryCode": fac_api, "factoryPks": fdef.get("factoryPks") or "%s-6" % fac_api,
                  "from": d_from.isoformat(), "to": max(ngay, t1.date()).isoformat(), "displayType": "actual",
                  "processPks": _process_pk(fac_api, may["process_id"])}
        try:
            items = await svc._fetch_all(routing, SCAN_PATH, params, token)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: chua khai / tron / token hong khong phai "MES loi / khong co so" (dung TRUOC MesAuthError)
        except MesAuthError as e:
            if la_loi_token(e):  # B62d: token het han/hong -> nem lai (app.py gan nhan); 403 giu cach cu
                raise
            return {"chat_text": ktl.cau("ds_khong_quyen", locale), "rows": []}
        except Exception as e:  # noqa: BLE001 — 5xx / mang: khong co so
            logger.warning("[DemSerial] MES loi %s", type(e).__name__)
            return {"chat_text": ktl.cau("ds_loi_mes", locale), "rows": []}
        # MES khong loc duoc theo processPks (tra nhieu cong doan) -> khong the dem cho MOT may: khong dua so
        qs = {str(r.get("process")) for r in items if isinstance(r, dict) and r.get("process")}
        if len(qs) > 1:
            logger.warning("[DemSerial] processPks khong loc: %d cong doan", len(qs))
            return {"chat_text": ktl.cau("ds_loi_mes", locale), "rows": []}
    line_windows = None
    if khung_sang and khung_sang.get("per_line"):
        line_windows = {}
        for f in khung_sang["per_line"]:
            if isinstance(f, dict) and f.get("line") and isinstance(f.get("bat_dau_dt"), datetime):
                f_end = f.get("ket_thuc_dt") if isinstance(f.get("ket_thuc_dt"), datetime) else t1
                line_windows[str(f["line"])] = (f["bat_dau_dt"], min(f_end, t1))
        line_windows = line_windows or None
    # GS E977: one multi-day window counts DISTINCT over the whole window
    # (one _fetch_all already fetched it); the single-day path is unchanged.
    if _nhieu_ngay:
        kq = _dem_cua_so(items, t0, t1, line_windows)
    else:
        kq = dem(items, ngay, gio_tu, gio_den, line_windows)
    kq.update(may_ma=may["ma"], may_ten=may["ten"], so_may=may["so_may"], ngay=ngay, gio_tu=gio_tu, gio_den=gio_den,
              bi_cat=bool(getattr(items, "truncated", 0)), rong=not items, chua_het_khung=t1 > bay_gio,
              lay_luc=bay_gio.strftime("%H:%M"))
    if _nhom_tram:
        # E937: the station total above is dem() on the joined rows (the
        # DISTINCT union); each machine's own count comes from dem() on
        # its process group's rows only. Machines sharing one process
        # share that group's count (their rows cannot be told apart).
        kq["bi_cat"] = any(bool(getattr(_g["items"], "truncated", 0)) for _g in _nhom_tram)
        _dem_theo_cd = {str(_g["process_id"]): dem(_g["items"], ngay, gio_tu, gio_den, line_windows)
                        for _g in _nhom_tram}
        _cd_theo_may = {_m["ma"]: str(_g["process_id"]) for _g in _nhom_tram for _m in _g["may"]}
        _chi_tiet_may = []
        for _m in _tram["may_ds"]:
            _d = _dem_theo_cd[_cd_theo_may[_m["ma"]]]
            _chi_tiet_may.append({"ma": _m["ma"], "ten": _m.get("ten") or _m["ma"],
                                  "so_serial": _d["so_serial"], "so_luot": _d["so_luot"]})
        # E937 V2: overlap = DISTINCT serial labels seen in 2+ process
        # groups of the station (serialQty == 1, labelled scans only, same
        # window as dem()). Machines sharing one process share a group,
        # so a serial through two of those cannot be told apart here.
        _nhan_theo_cd: Dict[str, set] = {}
        for _g in _nhom_tram:
            _qua, _bo = _loc_dong(_g["items"], ngay, gio_tu, gio_den, line_windows)
            _nhan_theo_cd[str(_g["process_id"])] = {_nhan_dong(_r) for _r, _t, _q in _qua
                                                     if _q == 1 and _nhan_dong(_r)}
        _so_nhom_theo_nhan: Dict[str, int] = {}
        for _nhan_set in _nhan_theo_cd.values():
            for _nhan in _nhan_set:
                _so_nhom_theo_nhan[_nhan] = _so_nhom_theo_nhan.get(_nhan, 0) + 1
        _overlap = sum(1 for _c in _so_nhom_theo_nhan.values() if _c >= 2)
        kq["tram"] = {"ma": _tram["tram_ma"], "ten": _tram["tram_ten"], "may_ds": _chi_tiet_may,
                      "fetch_calls": len(_nhom_tram), "overlap": _overlap,
                      **({"nhom": True} if _tram.get("nhom") else {}),
                      **({"loai_nhom": _tram["loai_nhom"]} if _tram.get("loai_nhom") else {})}
    if _line:
        # E937B-V2: the line total above is dem() on this line's rows
        # (the DISTINCT union); each station's own count comes from
        # dem() on the rows whose process belongs to that station only
        # (_dem_theo_tram_line). A serial through two stations of the
        # line is counted once in the total and once in each station row.
        _chi_tiet_tram, _overlap_line, _khong_phan = _dem_theo_tram_line(
            items, _line.get("tram_ds") or [], ngay, gio_tu, gio_den, line_windows)
        kq["bi_cat"] = _bi_cat_line
        kq["line"] = {"ma": _line.get("line_ma") or _line.get("ma") or "",
                      "ten": _line.get("line_ten") or _line.get("ten") or "",
                      "tram_ds": _chi_tiet_tram,
                      "may_ds": _line.get("may_ds") or [],
                      "fetch_calls": 1, "overlap": _overlap_line,
                      "khong_phan_tram": _khong_phan}
    if _nhieu_ngay:
        kq["ngay_den"] = _d2
    # E846: split by line ONLY when the ticket's group_by field asks for it
    # (plan/args, never the question text). group_by reaches chay() in args
    # (ticket_adapter chia_theo -> args, _validate/_align keep the known
    # dimension 'line', app.py passes args through untouched).
    _nhom_line = False
    _theo_line: List[Dict[str, Any]] = []
    _gb = args.get("group_by")
    if _gb is None:
        _gb = plan.get("group_by")
    if isinstance(_gb, str):
        _gb = [_gb]
    if isinstance(_gb, list) and any(str(g).strip() == "line" for g in _gb):
        _nhom_line = True
        if _nhieu_ngay:
            _theo_line = _dem_theo_line_cua_so(items, t0, t1, line_windows)
        else:
            _theo_line = _dem_theo_line(items, ngay, gio_tu, gio_den, line_windows)
    # E935: split by shift ONLY when the ticket's group_by field asks for it
    # (same rule as E846 for line). The split reuses dem() on the same items
    # already fetched, with the shift windows from the calendar entries
    # giai_khung already read in this turn (khung_sang["calendar_entries"]);
    # no extra MES call is made here. No usable calendar -> _theo_ca is
    # None and the answer keeps one total row plus the no-calendar note.
    _nhom_ca = False
    _theo_ca: Optional[List[Dict[str, Any]]] = None
    _khong_lich_ca = False
    if isinstance(_gb, list) and any(str(g).strip() == "shift" for g in _gb):
        _nhom_ca = True
        _entries = khung_sang.get("calendar_entries") if isinstance(khung_sang, dict) else None
        if _entries is None and khung_sang is None:
            # V2 (1): the ticket-frame path (khung_tu_phieu) and the plain
            # args-hours path never ran giai_khung, so no calendar was read
            # in this turn at all. Read it once, exactly like giai_khung
            # reads it, for the counted day only: lich_hom_nay(ngay) is the
            # calendar of one production day (06:00 -> 06:00), and its entry
            # already carries the shifts starting on that day, including the
            # night shift crossing midnight (doan segments + real end in
            # ket_ca_ngay_lich). A second read for the previous day would
            # only add the 00:00-06:00 tail of its night shift, so it is not
            # made (the ticket path stays at +1 calendar call); scans in
            # that tail fall in the outside-shift group, never dropped.
            # A turn that already ran giai_khung never re-reads here, even
            # when that read returned no usable calendar.
            try:
                _lich_phieu = await svc.lich_hom_nay(routing, ngay, token, bao_loi=True)
            except auth_plan.LOI_KHAI_BAO:
                raise
            except Exception:
                _lich_phieu = {"_loi": "mes"}
            _entries = [_lich_phieu] if isinstance(_lich_phieu, dict) else None
        _theo_ca = _dem_theo_ca(items, ngay, gio_tu, gio_den, _entries, line_windows,
                                theo_line=_nhom_line)
        _khong_lich_ca = _theo_ca is None
    # GS E977: split by production day ONLY when the ticket's group_by
    # field asks for it (same rule as line above). One row per production
    # day in [ngay, d2]; a serial scanned on two days counts in both rows.
    _nhom_ngay = False
    _theo_ngay: List[Dict[str, Any]] = []
    if isinstance(_gb, list) and any(str(g).strip().lower() in ("ngay", "date", "day", "ngay_sx") for g in _gb):
        _nhom_ngay = True
        _theo_ngay = _dem_theo_ngay_sx(items, t0, t1, ngay, _d2 if _d2 is not None else ngay)
    # GS E993B (1): split by production-time bucket ONLY when the
    # ticket's group_by field asks for a time dimension (same rule as
    # E846/E977: plan/args, never the question text). 'date' stays with
    # the per-day split above (byte as base).
    _nhom_ky = False
    _theo_ky: List[Dict[str, Any]] = []
    _ky_dim: Optional[str] = None
    for _g in _danh_sach_group_by(args, plan):
        if _g.lower() in _KY_THOI_GIAN:
            _ky_dim = _g.lower()
            break
    if _ky_dim is not None:
        _nhom_ky = True
        _theo_ky = _dem_theo_ky_sx(items, t0, t1, ngay, _d2 if _d2 is not None else ngay, _ky_dim)
    chi_tiet = None
    bi_cat_chi_tiet = False
    if args.get("detail") is True:
        # Detail listing reuses the SAME items already fetched for the count (no extra MES
        # call, same asker token). The listing is built before the answer text so
        # soan_tra_loi can add the existing tk_bi_cat sentence when it is cut;
        # otherwise chat_text stays the count summary unchanged. The detail
        # rows are capped at TRAN_CHI_TIET, first by scan time, flagged when cut.
        if _nhieu_ngay:
            chi_tiet = _liet_ke_cua_so(items, t0, t1, line_windows)
        else:
            chi_tiet = liet_ke(items, ngay, gio_tu, gio_den, line_windows)
        bi_cat_chi_tiet = len(chi_tiet) > TRAN_CHI_TIET
        kq["bi_cat_chi_tiet"] = bi_cat_chi_tiet
    chat = soan_tra_loi(kq, locale)
    if _nhom_line and _theo_line:
        # Total sentence above stays; one line per line, counts from that line.
        # Every per-line row goes through khung_tra_loi in the turn locale
        # (BAI56); the rows below keep the raw line code ("" when unknown).
        _lg = _lang(locale)
        chat += "\n" + "\n".join(
            ktl.cau("ds_line_row", _lg,
                    line=ktl.cau("ds_line_unknown", _lg) if not d["line"] else d["line"],
                    so=d["so_serial"]) for d in _theo_line)
    if _nhom_ca and _theo_ca:
        # Total sentence above stays; one line per shift, counts from that
        # shift. The label is the calendar's own shift name plus its hours
        # (data, not a new sentence); with line+shift the line code leads.
        # The outside-shift group uses the plain label
        # ds_outside_shift_label (V2 (2)).
        _lg = _lang(locale)
        _dong_ca = []
        for d in _theo_ca:
            if d.get("ngoai_ca"):
                # V2 (2): the outside-shift row is a plain label, not the
                # pt_71 forecast sentence ('outside shift hours - no
                # forecast'), which is about forecasting, not counting.
                _nhan_ca = ktl.cau("ds_outside_shift_label", _lg)
            elif _nhom_line:
                _nhan_ca = "%s %s %s-%s" % (
                    ktl.cau("ds_line_unknown", _lg) if not d["line"] else d["line"],
                    d["shift"], d["gio_tu"], d["gio_den"])
            else:
                _nhan_ca = "%s %s-%s" % (d["shift"], d["gio_tu"], d["gio_den"])
            _dong_ca.append(ktl.cau("ds_line_row", _lg, line=_nhan_ca, so=d["so_serial"]))
        chat += "\n" + "\n".join(_dong_ca)
        # V2 (3): each shift row counts DISTINCT serials in that shift, so
        # one serial passing in two shifts is counted in two rows while the
        # total above counts it once. When the rows add up to more than the
        # total, say so in one note sentence; otherwise add nothing.
        if sum(d["so_serial"] for d in _theo_ca) != kq["so_serial"]:
            chat += "\n" + ktl.cau("ds_shift_rows_overlap", _lang(locale))
    if _nhom_ca and _khong_lich_ca:
        # No usable calendar for this day/line: one total row above, plus
        # the plain statement that the shift split was not possible
        # (V2 (2): not the ds_ca_chua_co_lich ask-back, which asks the user
        # to name a shift and a day).
        chat += "\n" + ktl.cau("ds_shift_split_no_calendar", _lang(locale))
    if _nhom_ngay and _theo_ngay:
        # Total sentence above stays; one line per production day, counts
        # from that day (same existing row sentence as the per-line split).
        _lg = _lang(locale)
        chat += "\n" + "\n".join(
            ktl.cau("ds_line_row", _lg,
                    line=d["ngay"].strftime("%d/%m/%Y"), so=d["so_serial"]) for d in _theo_ngay)
    if _nhom_ky and _theo_ky:
        # Total sentence above stays; one line per time bucket, counts
        # from that bucket (same existing row sentence as the per-line
        # and per-day splits). The label is the bucket key itself, as
        # cut by entity_aggregation._dim_value ('2026-09', '2026-Q3').
        _lg = _lang(locale)
        chat += "\n" + "\n".join(
            ktl.cau("ds_line_row", _lg,
                    line=str(d["bucket"]), so=d["so_serial"]) for d in _theo_ky)
    if khung_sang:
        chat = mo_ta_khung_sang(khung_sang, locale) + "\n" + chat
    if args.get("detail") is True:
        return {"chat_text": chat, "rows": chi_tiet[:TRAN_CHI_TIET], "bi_cat_chi_tiet": bi_cat_chi_tiet,
                "ngay": ngay.isoformat(), **({"ngay_den": _end_date_ds} if _end_date_ds else {})}
    if _nhom_ca and _theo_ca:
        return {"chat_text": chat, **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                "rows": [{"may": may["ma"], "ngay": ngay.isoformat(), "gio_tu": d["gio_tu"], "gio_den": d["gio_den"],
                          **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                          "line": d["line"], "shift": d["shift"], "ngoai_ca": bool(d.get("ngoai_ca")),
                          "so_serial": d["so_serial"], "so_luot": d["so_luot"],
                          "manual_dong": d["manual_dong"], "manual_qty": d["manual_qty"]} for d in _theo_ca]}
    if _nhom_line and _theo_line:
        return {"chat_text": chat, **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                "rows": [{"may": may["ma"], "ngay": ngay.isoformat(), "gio_tu": gio_tu, "gio_den": gio_den,
                          **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                          "line": d["line"], "so_serial": d["so_serial"], "so_luot": d["so_luot"],
                          "manual_dong": d["manual_dong"], "manual_qty": d["manual_qty"]} for d in _theo_line]}
    if _nhom_ngay and _theo_ngay:
        return {"chat_text": chat, **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                "rows": [{"may": may["ma"], "ngay": d["ngay"].isoformat(), "gio_tu": gio_tu, "gio_den": gio_den,
                          **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                          "so_serial": d["so_serial"], "so_luot": d["so_luot"],
                          "manual_dong": d["manual_dong"], "manual_qty": d["manual_qty"]} for d in _theo_ngay]}
    if _nhom_ky and _theo_ky:
        return {"chat_text": chat, **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                "rows": [{"may": may["ma"], "ngay": d["ngay"].isoformat(), "gio_tu": gio_tu, "gio_den": gio_den,
                          **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                          _ky_dim: d["bucket"], "bucket": d["bucket"],
                          "so_serial": d["so_serial"], "so_luot": d["so_luot"],
                          "manual_dong": d["manual_dong"], "manual_qty": d["manual_qty"]} for d in _theo_ky]}
    return {"chat_text": chat, **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
            "rows": [{"may": may["ma"], "ngay": ngay.isoformat(), "gio_tu": gio_tu, "gio_den": gio_den,
                      **({"ngay_den": _end_date_ds} if _end_date_ds else {}),
                      "so_serial": kq["so_serial"], "so_luot": kq["so_luot"], "manual_dong": kq["manual_dong"],
                      "manual_qty": kq["manual_qty"]}]}
