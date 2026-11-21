"""B65-3 (tang 5b) — phut lam viec theo lich ca MES, de du bao cuoi ca TMS tuyen tinh theo phut lam.

Ham THUAN (khong I/O, khong goi MES): nguoi goi lay ban ghi `/work-calendar/search` (MD01010203) roi dua vao.
B65-3c (moc noi tai) se dung lai.

Luat (docs/kho-du-lieu-MES.md):
  - Gio trong API la UTC. Ngay SX chay 06:00 -> 06:00 gio VN (UTC+7, khong doi gio mua): 00-06 VN thuoc ngay SX
    hom truoc.
  - Chi lay lich process CUOI (finalYn = Y, luat 21/09). Line co 0 hoac >= 2 process cuoi -> bo line, ghi chu,
    khong doan process nao.
  - Phut lam cua mot doan = (ket thuc - bat dau) - phan gio nghi nam trong doan. Doan OVERTIME tinh la phut lam.
  - workTime API lech so tinh ra -> ghi chu, dung so tinh ra.

Du lieu that (ban ghi TMS 09/2026, tests/eval/snapshots/TMS/7a60ec684c86c95c45de.json.gz) co hai loi phai chiu:
  - Ca dem (SHIFT 2): ngay trong startDateTime / endDateTime cua doan sau 00:00 VN lui mot ngay (ket thuc truoc
    bat dau). Vi vay khi ngay-gio day du nam ngoai ngay SX, dung gio trong ngay (startTime / endTime, UTC) dat
    lai vao cua so 24 h cua ngay SX.
  - startShiftDateTime / endShiftDateTime cua SHIFT 2 chep khung cua SHIFT 1 -> khung ca lay tu chinh cac doan
    (dau doan som nhat -> cuoi doan muon nhat cung ma ca), khong doc hai truong do. So phut tong khong doi vi
    ngoai doan khong co phut lam.

Moi moc thoi gian quy ve "phut tinh tu 06:00 VN cua ngay SX" (0..1440) de so sanh khong vuong mui gio.
Chi dung stdlib. Dau vao rac khong nem loi: khong chac -> bo kem ghi chu.
"""
import math
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.ai.day_start import current_day_start
from app.dw import gio_vn

# Mui gio VN lay tu MOT nguon (B64-2), khong tu dat +7
VN = gio_vn.VN
UTC = timezone.utc
GIO_DAU_NGAY_SX = 6
PHUT_NGAY = 1440
MA_TANG_CA = "D001008"
# Lech duoi nua phut giua workTime va so tinh ra la lam tron giay (.307Z trong khung ca) -> khong ghi chu
_LECH_BO_QUA = 0.5
_KY_TU_AN = dict.fromkeys(map(ord, "​‌‍⁠﻿  "), None)


# ------------------------------------------------------------------ doc gia tri
def _chuoi(v: Any) -> str:
    return v.translate(_KY_TU_AN).strip() if isinstance(v, str) else ""


def doc_ngay(v: Any) -> Optional[date]:
    """date / 'YYYY-MM-DD' -> date; datetime -> None (khong biet nguoi goi muon ngay VN hay UTC)."""
    if isinstance(v, datetime):
        return None
    if isinstance(v, date):
        return v
    t = _chuoi(v)
    if len(t) != 10:
        return None
    try:
        return date.fromisoformat(t)
    except ValueError:
        return None


def _doc_dt(v: Any) -> Optional[datetime]:
    """Chuoi ISO co mui gio ('Z' / '+07:00') -> datetime UTC. Thieu mui gio -> None: khong doan la UTC hay VN."""
    t = _chuoi(v)
    if not t:
        return None
    if t.endswith(("Z", "z")):
        t = t[:-1] + "+00:00"
    try:
        d = datetime.fromisoformat(t)
    except ValueError:
        return None
    if d.tzinfo is None:
        return None
    return d.astimezone(UTC)


def _phut_trong_ngay(v: Any) -> Optional[float]:
    """'HH:MM[:SS[.fff]]' -> phut tu 00:00 (UTC nhu API). Sai dang / ngoai 0..24 h -> None."""
    t = _chuoi(v)
    phan = t.split(":")
    if len(phan) not in (2, 3):
        return None
    try:
        h, m = int(phan[0]), int(phan[1])
        s = float(phan[2]) if len(phan) == 3 else 0.0
    except ValueError:
        return None
    if not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60) or not math.isfinite(s):
        return None
    return h * 60 + m + s / 60


def moc_ngay_sx(ngay_sx: Any) -> Optional[datetime]:
    """Day-start VN time of the production day, as UTC (E902: the hour
    and minute come from the turn's day_start context, (6, 0) by default)."""
    d = doc_ngay(ngay_sx)
    if d is None:
        return None
    hour, minute = current_day_start()
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=VN).astimezone(UTC)


def ngay_sx_cua(now: Any) -> Optional[date]:
    """Production day holding `now` (before the day start in VN time it
    belongs to the previous day). now without tzinfo -> None. E902: the
    day start comes from the turn's day_start context, (6, 0) by default."""
    if not isinstance(now, datetime) or now.tzinfo is None:
        return None
    t = now.astimezone(VN)
    hour, minute = current_day_start()
    return t.date() - timedelta(days=1) if (t.hour, t.minute) < (hour, minute) else t.date()


def ky_con_chay_sx(to: Any, now: Any = None) -> bool:
    """Ky ket thuc `to` con chay theo NGAY SAN XUAT (day start -> day start, E902: from the turn's
    day_start context): to >= ngay SX chua `now`.
    Vi sao khong dung gio_vn.ky_con_chay (ngay LICH): 00:00-05:59 ngay D, ngay SX D-1 con chay toi 06:00 nhung
    D-1 < D -> bi coi la dong -> cham "dat/khong dat" + xu huong cho ngay chua xong. Dat o day (khong o gio_vn) de
    dung CHUNG ngay_sx_cua, mot bo luat 06:00; gio_vn giu stdlib thuan. Vat nam van dung (02:00 01/01, ky 31/12)."""
    if to is None or to == "":
        return False
    return gio_vn.ky_con_chay(to, ngay_sx_cua(gio_vn.bay_gio(now)))


# ------------------------------------------------------------------ dat moc vao cua so ngay SX
def _vi_tri(dt_raw: Any, gio_raw: Any, moc: datetime, duoi: float, chat: bool,
            lo: float = 0.0, hi: float = PHUT_NGAY) -> Tuple[Optional[float], bool]:
    """(minutes from `moc`, whether the date had to be repaired) of one point
    inside the placement window [`lo`, `hi`] (minutes from `moc`).

    The full datetime wins when it lands in the window and past `duoi`
    (chat = strictly past). Otherwise the time of day is placed into the
    window, preferring the position inside the old production-day window,
    then one day later, then one day earlier. No position -> None.
    """
    def hop_le(x: float) -> bool:
        return lo <= x <= hi and (x > duoi if chat else x >= duoi)

    dt = _doc_dt(dt_raw)
    if dt is not None:
        x = (dt - moc).total_seconds() / 60
        if hop_le(x):
            return x, False
    gio = _phut_trong_ngay(gio_raw)
    if gio is None and dt is not None:
        gio = dt.hour * 60 + dt.minute + dt.second / 60
    if gio is None:
        return None, False
    goc = (gio - (moc.hour * 60 + moc.minute)) % PHUT_NGAY
    for x in (goc, goc + PHUT_NGAY, goc - PHUT_NGAY):
        if hop_le(x):
            return x, dt is not None
    return None, False


def _chong(a1: float, b1: float, a2: float, b2: float) -> float:
    return max(0.0, min(b1, b2) - max(a1, a2))


def _chong_nghi(d: Dict[str, Any], a: float, b: float) -> float:
    """Phut nghi cua doan `d` nam trong [a, b]. Tach rieng de test dot bien (bo buoc tru nghi -> test phai HONG)."""
    n = d.get("nghi")
    if not n:
        return 0.0
    lo, hi = max(n[0], d["tu"]), min(n[1], d["den"])
    if hi <= lo:
        return 0.0
    return _chong(lo, hi, a, b)


def _phut_lam_trong(d: Dict[str, Any], a: float, b: float) -> float:
    return _chong(d["tu"], d["den"], a, b) - _chong_nghi(d, a, b)


def _hh_mm_vn(moc: datetime, phut: float) -> str:
    return (moc + timedelta(minutes=phut)).astimezone(VN).strftime("%H:%M")


# ------------------------------------------------------------------ doc ban ghi API
def _cac_doan_tho(items: Any) -> List[dict]:
    """Ban ghi API (list tom tat co workCalendarSummaryItem, list doan phang, hoac body {'data': [...]})
    -> list doan dict. Kieu la -> []."""
    if isinstance(items, dict):
        items = items.get("data")
    if not isinstance(items, list):
        return []
    out: List[dict] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        con = it.get("workCalendarSummaryItem")
        if isinstance(con, list):
            out.extend(s for s in con if isinstance(s, dict))
        elif "process" in it or "startDateTime" in it:
            out.append(it)
    return out


def dau_ca_ngay_lich(items: Any, ngay: Any) -> Dict[str, Any]:
    """B99 — GIO BAT DAU tung ca cua workDate = `ngay` theo NGAY LICH (KHONG cat theo cua so ngay SX 06:00 -> 06:00:
    ca 1 bat dau 05:00 VN van giu). Chu SP 21/10: "tu sang" = dau ca dau tien hom nay theo lich MES.

    Cung bo loc voi doan_tu_api: bo DELETED, chi process cuoi (finalYn = Y), bo line co >= 2 process cuoi.
    E201: a segment with no line code is NOT dropped — it is the factory-level calendar (line ''), opening the
    factory shift for lines without their own calendar.
    Loi du lieu that (snapshot TMS 09/2026): doan SAU 00:00 cua ca dem co ngay trong startDateTime lui mot ngay
    (workDate 09-09, SHIFT 2: 11:00Z->15:30Z, 15:30Z->"09-08T19:30Z", "09-08T19:30Z"->"09-08T23:00Z") -> doc thang
    startDateTime cua MOI doan se ra 02:30 VN 09-09 = "ca som nhat" SAI. Vi vay chi lay doan MO DAU ca: doan ma gio
    bat dau (trong ngay, UTC) KHONG trung gio ket thuc cua doan khac cung (line, process, ma ca) — doan noi tiep bi bo.
    Ca khong co / co >= 2 doan mo dau -> bo ca do kem ghi chu, khong doan.

    Tra {"ngay": date|None, "ca": [{line, process, ca, ten_ca, bat_dau (datetime UTC)}], "ghi_chu": [...]}."""
    ghi_chu: List[str] = []
    d = doc_ngay(ngay)
    kq: Dict[str, Any] = {"ngay": d, "ca": [], "ghi_chu": ghi_chu}
    if d is None:
        ghi_chu.append("ngày không đọc được (%r)" % (ngay,))
        return kq
    ngay_txt = d.isoformat()
    nhom: Dict[Tuple[str, str, str], List[Tuple[Optional[datetime], Optional[int], Optional[int], str]]] = {}
    proc_cuoi: Dict[str, set] = {}
    for s in _cac_doan_tho(items):
        if _chuoi(s.get("workDate")) != ngay_txt or _chuoi(s.get("state")).upper() == "DELETED":
            continue
        p = s.get("process") if isinstance(s.get("process"), dict) else {}
        line = _chuoi((p.get("line") or {}).get("code") if isinstance(p.get("line"), dict) else None)
        # E201: a segment with no line code is a FACTORY-level segment (line
        # ''): it opens the factory shift for lines without their own
        # calendar. Only the doan minutes path still drops it (no line to
        # count minutes for); the shift-start list keeps it.
        if _chuoi(p.get("finalYn")).upper() != "Y":
            continue
        pc = _chuoi(p.get("code"))
        proc_cuoi.setdefault(line, set()).add(pc)
        ca = s.get("shift") if isinstance(s.get("shift"), dict) else {}
        ma_ca = _chuoi(ca.get("code"))
        ten_ca = _chuoi(ca.get("name")) or ma_ca or "?"
        bd = _doc_dt(s.get("startDateTime"))
        kt = _doc_dt(s.get("endDateTime"))
        g_bd = _phut_trong_ngay(s.get("startTime"))
        g_kt = _phut_trong_ngay(s.get("endTime"))
        if g_bd is None and bd is not None:
            g_bd = bd.hour * 60 + bd.minute + bd.second / 60
        if g_kt is None and kt is not None:
            g_kt = kt.hour * 60 + kt.minute + kt.second / 60
        nhom.setdefault((line, pc, ma_ca), []).append(
            (bd, None if g_bd is None else int(round(g_bd)) % PHUT_NGAY,
             None if g_kt is None else int(round(g_kt)) % PHUT_NGAY, ten_ca))
    bo_line = {ln for ln, ps in proc_cuoi.items() if len(ps) >= 2}
    for ln in sorted(bo_line):
        ghi_chu.append("line %s có %d process cuối — bỏ, không đoán" % (ln, len(proc_cuoi[ln])))
    for (line, pc, ma_ca), ds in sorted(nhom.items()):
        if line in bo_line:
            continue
        ket = {x[2] for x in ds if x[2] is not None}
        mo = {(x[0], x[3]) for x in ds if x[0] is not None and x[1] is not None and x[1] not in ket}
        if len(mo) != 1:
            ghi_chu.append("line %s ca %s: %d đoạn mở đầu ca — bỏ ca, không đoán" % (line, ds[0][3], len(mo)))
            continue
        bd, ten = mo.pop()
        kq["ca"].append({"line": line, "process": pc, "ca": ma_ca, "ten_ca": ten, "bat_dau": bd})
    if not kq["ca"]:
        ghi_chu.append("không có ca của process cuối trong ngày lịch %s" % ngay_txt)
    return kq


def ket_ca_ngay_lich(items: Any, ngay: Any) -> Dict[str, Any]:
    """GS E711 — GIO KET THUC THAT tung ca cua workDate = `ngay` theo NGAY LICH, ke ca ca vuot moc
    06:00 cua ngay SX (ca dem 20:00 -> 08:00 hom sau). Khoa rieng nhu dau_ca_ngay_lich: "doan" / "phut"
    cua ngay SX giu nguyen, chi duong dem serial doc khoa nay.

    Cung tap ca voi dau_ca_ngay_lich (ca nao bi bo o do thi khong co ket thuc o day). Ngay ket thuc suy
    tu GIO TRONG NGAY (VN) cua endDateTime dat tren ngay lich: gio ket thuc <= gio bat dau that cua ca
    -> ngay hom sau, lon hon -> cung ngay; lay moc muon nhat trong cac doan cua ca. Cach nay khong dung
    ngay trong endDateTime vi ban ghi that cua ca dem lui ngay do o doan sau 00:00 (xem dau_ca_ngay_lich).
    Thieu endDateTime -> ket_thuc None (duong dem serial giu open_end nhu GS E694).

    Tra {"ngay": date|None, "ca": [{line, process, ca, ten_ca, bat_dau, ket_thuc (datetime UTC|None)}],
    "ghi_chu": [...]}."""
    dau = dau_ca_ngay_lich(items, ngay)
    kq: Dict[str, Any] = {"ngay": dau["ngay"], "ca": [], "ghi_chu": list(dau["ghi_chu"])}
    d = dau["ngay"]
    if d is None:
        return kq
    mo_dau = {(x["line"], x["process"], x["ca"]): x["bat_dau"] for x in dau["ca"]}
    cuoi: Dict[Tuple[str, str, str], datetime] = {}
    for s in _cac_doan_tho(items):
        if _chuoi(s.get("workDate")) != d.isoformat() or _chuoi(s.get("state")).upper() == "DELETED":
            continue
        p = s.get("process") if isinstance(s.get("process"), dict) else {}
        line = _chuoi((p.get("line") or {}).get("code") if isinstance(p.get("line"), dict) else None)
        ca = s.get("shift") if isinstance(s.get("shift"), dict) else {}
        khoa = (line, _chuoi(p.get("code")), _chuoi(ca.get("code")))
        if khoa not in mo_dau:
            continue
        kt = _doc_dt(s.get("endDateTime"))
        if kt is None:
            continue
        moc = kt.astimezone(VN).replace(year=d.year, month=d.month, day=d.day)
        if moc <= mo_dau[khoa].astimezone(VN):
            moc += timedelta(days=1)
        if khoa not in cuoi or moc > cuoi[khoa]:
            cuoi[khoa] = moc
    for x in dau["ca"]:
        khoa = (x["line"], x["process"], x["ca"])
        ket = cuoi.get(khoa)
        kq["ca"].append({"line": x["line"], "process": x["process"], "ca": x["ca"],
                          "ten_ca": x["ten_ca"], "bat_dau": x["bat_dau"],
                          "ket_thuc": ket.astimezone(UTC) if ket is not None else None})
    return kq


def doan_tu_api(items: Any, ngay_sx: Any) -> Dict[str, Any]:
    """Doan lam viec cua process cuoi moi line trong ngay SX `ngay_sx`.

    Tra ve {"ngay_sx": date|None, "moc": datetime UTC (06:00 VN)|None, "doan": [...], "ghi_chu": [...]}.
    Moi doan: line, process, ca (ma ca), ten_ca, tang_ca, tu, den (phut tu moc), nghi (tu, den)|None,
    phut (phut lam tinh ra), work_time_api, bat_dau, ket_thuc (datetime UTC).
    """
    ghi_chu: List[str] = []
    d = doc_ngay(ngay_sx)
    moc = moc_ngay_sx(d) if d else None
    kq: Dict[str, Any] = {"ngay_sx": d, "moc": moc, "doan": [], "ghi_chu": ghi_chu}
    if moc is None:
        ghi_chu.append("ngày SX không đọc được (%r) — không dựng lịch" % (ngay_sx,))
        return kq
    tho = _cac_doan_tho(items)
    # B99: kem dau ca theo NGAY LICH (khoa rieng, khong dung toi "doan" / "ghi_chu" cua ngay SX) de mot luot
    # /work-calendar/search (oee_service.lich_hom_nay) du cho dem serial "tu dau ca"; noi goi khac khong doc khoa nay.
    kq["dau_ca_ngay_lich"] = dau_ca_ngay_lich(tho, d)["ca"]
    # GS E711: kem GIO KET THUC THAT theo ngay lich (khoa rieng nhu dau ca) de duong dem serial thay ca
    # vuot moc 06:00 cua ngay SX; "doan" / "phut" cua ngay SX khong doi.
    kq["ket_ca_ngay_lich"] = ket_ca_ngay_lich(tho, d)["ca"]
    if not tho:
        ghi_chu.append("không có bản ghi lịch ca")
        return kq
    ngay_txt = d.isoformat()
    theo_line: Dict[str, List[dict]] = {}
    cuoi_doan_ca: Dict[Tuple[str, str, str], float] = {}
    proc_cuoi: Dict[str, set] = {}
    co_line = set()
    sua_ngay = bo_vuot = thieu_line = 0
    for s in tho:
        if _chuoi(s.get("workDate")) != ngay_txt:
            continue
        if _chuoi(s.get("state")).upper() == "DELETED":
            continue
        _bd_raw, _kt_raw = _doc_dt(s.get("startDateTime")), _doc_dt(s.get("endDateTime"))
        if _bd_raw is not None and _kt_raw is not None and _bd_raw == _kt_raw:
            # Degenerate segment (start == end, DJVN 'SHIFT 1 -' 02/11): dropped;
            # the line falls back to the K1 rule instead of a fake 24h shift.
            bo_vuot += 1
            continue
        p = s.get("process") if isinstance(s.get("process"), dict) else {}
        line = _chuoi((p.get("line") or {}).get("code") if isinstance(p.get("line"), dict) else None)
        if not line:
            thieu_line += 1
            continue
        co_line.add(line)
        if _chuoi(p.get("finalYn")).upper() != "Y":
            continue
        pc = _chuoi(p.get("code"))
        proc_cuoi.setdefault(line, set()).add(pc)
        ma_ca_som = _chuoi((s.get("shift") or {}).get("code")) if isinstance(s.get("shift"), dict) else ""
        # GS E736: a segment belongs to its registered workDate, so it is
        # placed in the workday window [00:00 D, day-start D+1), minutes
        # from the day-start anchor (E902: the lower bound is minus the
        # day-start minutes from midnight, -360 at the (6, 0) default),
        # keeping its real start/end times: a night segment ending after
        # the day start of D+1 and a shift starting in [00:00, day start)
        # on D are both kept. A segment is at most one day long
        # (den <= tu + 1440); broken rows (den <= tu, overlaps) are
        # still dropped below as before.
        _lo = -float(current_day_start()[0] * 60 + current_day_start()[1])
        tu, sua1 = _vi_tri(s.get("startDateTime"), s.get("startTime"), moc, _lo, False,
                           lo=_lo, hi=float(PHUT_NGAY))
        if tu is not None and tu < 0:
            # The real API back-dates the after-midnight segments of a night
            # shift by one day (see the module header), which lands their
            # start in the same [-360, 0) zone as a genuine early start.
            # A segment that continues the previous segment of the SAME
            # shift (its clock start equals that segment's placed end, in
            # the old window) is the continuation, not an early start, so
            # it takes the continuation position. A genuine early start has
            # no such predecessor and keeps its real (negative) position.
            prev_den = cuoi_doan_ca.get((line, pc, ma_ca_som))
            if prev_den is not None:
                gio_bd = _phut_trong_ngay(s.get("startTime"))
                dt_bd = _doc_dt(s.get("startDateTime"))
                if gio_bd is None and dt_bd is not None:
                    gio_bd = dt_bd.hour * 60 + dt_bd.minute + dt_bd.second / 60
                if gio_bd is not None:
                    goc_bd = (gio_bd - (moc.hour * 60 + moc.minute)) % PHUT_NGAY
                    if abs(goc_bd - prev_den) < 1e-9:
                        tu, sua1 = goc_bd, True
        if tu is None or tu >= PHUT_NGAY or tu < _lo:
            bo_vuot += 1
            continue
        den, sua2 = _vi_tri(s.get("endDateTime"), s.get("endTime"), moc, tu, True,
                            lo=tu, hi=tu + PHUT_NGAY)
        if den is None or den <= tu or den > tu + PHUT_NGAY:
            bo_vuot += 1
            continue
        nghi = None
        n_tu, sua3 = _vi_tri(s.get("startRestDateTime"), s.get("startRestTime"), moc, tu, False,
                             lo=tu, hi=tu + PHUT_NGAY)
        if n_tu is not None:
            n_den, sua4 = _vi_tri(s.get("endRestDateTime"), s.get("endRestTime"), moc, n_tu, False,
                                  lo=n_tu, hi=tu + PHUT_NGAY)
            if n_den is not None and n_den > n_tu:
                nghi = (n_tu, n_den)
            sua3 = sua3 or sua4
        sua_ngay += int(sua1 or sua2 or sua3)
        ca = s.get("shift") if isinstance(s.get("shift"), dict) else {}
        ma_ca = _chuoi(ca.get("code"))
        ten_ca = _chuoi(ca.get("name")) or ma_ca or "?"
        dn = {"line": line, "process": pc, "ca": ma_ca, "ten_ca": ten_ca,
              "tang_ca": ma_ca == MA_TANG_CA or "OVERTIME" in ten_ca.upper()
              or _chuoi(s.get("overTimeType")).upper() == "Y",
              "tu": tu, "den": den, "nghi": nghi,
              "work_time_api": s.get("workTime"),
              "bat_dau": moc + timedelta(minutes=tu), "ket_thuc": moc + timedelta(minutes=den)}
        dn["phut"] = _phut_lam_trong(dn, tu, den)
        theo_line.setdefault(line, []).append(dn)
        cuoi_doan_ca[(line, pc, ma_ca)] = den
    if thieu_line:
        ghi_chu.append("%d đoạn lịch thiếu mã line — bỏ" % thieu_line)
    if sua_ngay:
        ghi_chu.append("%d đoạn có ngày trong startDateTime/endDateTime lệch ngày SX (ca qua 00:00) — dùng giờ "
                       "trong ngày" % sua_ngay)
    if bo_vuot:
        ghi_chu.append("%d đoạn lịch không đặt được trong ngày SX %s (00:00→%s ngày hôm sau) — bỏ"
                       % (bo_vuot, ngay_txt, _hh_mm_vn(moc, float(PHUT_NGAY))))
    for line in sorted(co_line - set(proc_cuoi)):
        ghi_chu.append("line %s: lịch ngày %s không có process cuối (finalYn=Y) — bỏ" % (line, ngay_txt))
    for line in sorted(proc_cuoi):
        if len(proc_cuoi[line]) >= 2:
            ghi_chu.append("line %s có %d process cuối (%s) — bỏ, không đoán"
                           % (line, len(proc_cuoi[line]), ", ".join(sorted(proc_cuoi[line]))))
            theo_line.pop(line, None)
    for line in sorted(theo_line):
        ds = sorted(theo_line[line], key=lambda x: (x["tu"], x["den"]))
        # Trang API chong nhau co the tra lai cung mot doan -> khu trung theo khoa that, khong cong hai lan
        gon: List[dict] = []
        thay = set()
        for x in ds:
            k = (x["process"], x["ca"], round(x["tu"], 3), round(x["den"], 3))
            if k in thay:
                continue
            thay.add(k)
            gon.append(x)
        if len(gon) < len(ds):
            ghi_chu.append("line %s: %d đoạn lịch trùng — đếm một lần" % (line, len(ds) - len(gon)))
        chong = any(gon[i + 1]["tu"] < gon[i]["den"] for i in range(len(gon) - 1))
        if chong:
            ghi_chu.append("line %s: các đoạn lịch chồng giờ nhau — bỏ line, không đoán" % line)
            continue
        for x in gon:
            api = x["work_time_api"]
            try:
                api_f = float(api) if api is not None and not isinstance(api, bool) else None
            except (TypeError, ValueError):
                api_f = None
            if api_f is None or not math.isfinite(api_f) or abs(api_f - x["phut"]) > _LECH_BO_QUA:
                ghi_chu.append("line %s %s %s→%s: workTime API = %s, tính ra %g phút — dùng %g"
                               % (line, x["ten_ca"], _hh_mm_vn(moc, x["tu"]), _hh_mm_vn(moc, x["den"]),
                                  api, round(x["phut"], 1), round(x["phut"], 1)))
            kq["doan"].append(x)
    if not kq["doan"] and "không có bản ghi lịch ca" not in ghi_chu:
        ghi_chu.append("không có đoạn lịch của process cuối trong ngày SX %s" % ngay_txt)
    return kq


# ------------------------------------------------------------------ phut lam den hien tai / den cuoi ca
def _doan_phut_ke_hoach(ds: List[dict]) -> List[dict]:
    """Segments visible to the planned-minutes paths (phut_lam / nhip_ngay).

    GS E736 temporary exception, awaiting the owner decision (cho chu SP
    E736): doan_tu_api now keeps segments outside the old production-day
    window, but the planned minutes of day D are an unresolved pair of
    numbers, so these two paths keep the OLD rule exactly — a segment with
    tu < 0 or den > 1440 is dropped whole, never clipped (clipping a kept
    00:30 -> 08:00 segment to 06:00 would change its minutes). This cut
    lives only here, not in lich_hom_nay / doan_tu_api, so the dem_serial
    path keeps the full segments. Both callers are planned-minutes paths
    (OEE forecast / pace); every caller was checked by grep (app.py
    phut_lam + nhip_ngay wrappers, moc_noi_tai via nhip_ngay).
    """
    out: List[dict] = []
    for x in ds:
        tu, den = x.get("tu"), x.get("den")
        if isinstance(tu, (int, float)) and isinstance(den, (int, float)) \
                and (tu < 0 or den > PHUT_NGAY):
            continue
        out.append(x)
    return out


def phut_lam(doan: Any, now: Any) -> Dict[str, Any]:
    """Phut lam da qua va tong phut lam den cuoi ca dang chay, cong qua cac line (phut-line).

    `doan`: ket qua doan_tu_api (hoac list doan cua no). `now`: datetime CO mui gio.
    Tra ve {"da_qua", "tong", "ca_hien_tai" (ten ca dang chay, None = ngoai ca), "ket_thuc_ca" (datetime UTC),
    "so_line", "so_line_trong_ca", "ghi_chu"}.
    Moi line: dang trong khung mot ca (dau doan som nhat -> cuoi doan muon nhat cung ma ca, ke ca luc nghi) thi
    tong tinh den cuoi khung do; ngoai ca thi tong = da qua (line khong lam them truoc cuoi ca).
    """
    ghi_chu: List[str] = []
    kq: Dict[str, Any] = {"da_qua": 0.0, "tong": 0.0, "ca_hien_tai": None, "ket_thuc_ca": None,
                          "so_line": 0, "so_line_trong_ca": 0, "ghi_chu": ghi_chu}
    if isinstance(doan, dict):
        ghi_chu.extend(g for g in (doan.get("ghi_chu") or []) if isinstance(g, str))
        ds = doan.get("doan")
    else:
        ds = doan
    ds = [x for x in (ds if isinstance(ds, list) else []) if isinstance(x, dict) and "tu" in x and "bat_dau" in x]
    ds = _doan_phut_ke_hoach(ds)  # GS E736: planned minutes keep the old window (see helper)
    if not isinstance(now, datetime) or now.tzinfo is None:
        ghi_chu.append("thời điểm hiện tại thiếu múi giờ — không tính phút làm")
        return kq
    if not ds:
        # E201: a factory-level calendar (dau_ca_ngay_lich entries with no
        # line) opens the factory shift, but minutes are counted per line
        # only, so the count stays 0 — the note just says which it is.
        dau = doan.get("dau_ca_ngay_lich") if isinstance(doan, dict) else None
        if isinstance(dau, list) and any(isinstance(x, dict) and not x.get("line") for x in dau):
            ghi_chu.append("chỉ có lịch ca cấp nhà máy, không có lịch theo line — không tính phút làm")
        else:
            ghi_chu.append("không có lịch ca")
        return kq
    mocs = {x["bat_dau"] - timedelta(minutes=x["tu"]) for x in ds}
    if len(mocs) != 1:
        ghi_chu.append("lịch trộn nhiều ngày SX — không tính")
        return kq
    moc = mocs.pop()
    x_now = (now.astimezone(UTC) - moc).total_seconds() / 60
    if not (0 <= x_now <= PHUT_NGAY):
        ghi_chu.append("thời điểm hiện tại không thuộc ngày SX của lịch — không tính")
        return kq
    theo_line: Dict[str, List[dict]] = {}
    for x in ds:
        theo_line.setdefault(x.get("line"), []).append(x)
    kq["so_line"] = len(theo_line)
    ca_chay: Dict[str, float] = {}
    cuoi_line: List[float] = []
    da_qua = tong = 0.0
    for line, cac in theo_line.items():
        khung: Dict[str, Tuple[float, float, str]] = {}
        for x in cac:
            a, b, ten = khung.get(x["ca"], (x["tu"], x["den"], x["ten_ca"]))
            khung[x["ca"]] = (min(a, x["tu"]), max(b, x["den"]), ten)
        dang = [(b, ten) for a, b, ten in khung.values() if a <= x_now < b]
        dq = sum(_phut_lam_trong(x, 0.0, x_now) for x in cac)
        if dang:
            cuoi, ten = max(dang)
            tg = sum(_phut_lam_trong(x, 0.0, cuoi) for x in cac)
            ca_chay[ten] = max(ca_chay.get(ten, cuoi), cuoi)
            cuoi_line.append(cuoi)
            kq["so_line_trong_ca"] += 1
        else:
            tg = dq
        da_qua += dq
        tong += tg
    kq["da_qua"], kq["tong"] = round(da_qua, 1), round(tong, 1)
    if not ca_chay:
        ghi_chu.append("thời điểm hiện tại ngoài ca của mọi line")
        return kq
    kq["ca_hien_tai"] = " / ".join(sorted(ca_chay))
    cuoi = max(ca_chay.values())
    kq["ket_thuc_ca"] = moc + timedelta(minutes=cuoi)
    if len(set(cuoi_line)) > 1:
        ghi_chu.append("các line kết thúc ca ở giờ khác nhau (%s) — mỗi line tính đến cuối ca của nó"
                       % ", ".join(sorted({_hh_mm_vn(moc, v) for v in cuoi_line})))
    if kq["so_line_trong_ca"] < kq["so_line"]:
        ghi_chu.append("%d/%d line đang trong ca" % (kq["so_line_trong_ca"], kq["so_line"]))
    return kq


# ------------------------------------------------------------------ B65-3c: nhip ngay (phut lam ca ngay SX)
# OT tinh vao tong phut ngay (de xuat planner B65-3c, cho chu SP xac nhan) — doi o day neu chu SP chon khac.
NHIP_GOM_TANG_CA = True


def nhip_ngay(doan: Any, now: Any, gom_tang_ca: Any = None) -> Dict[str, Dict[str, Any]]:
    """{line: {"da_qua", "tong_ngay", "trong_ca", "tang_ca"}} — phut lam da qua den `now` va tong phut lam ca ngay SX
    (moi doan cua line), de so % phut ngay da qua voi % ke hoach da lam (moc nhip, B65-3c).

    Khac phut_lam: tong lay ca ngay chu khong den cuoi ca dang chay (ke hoach MES la cho ca ngay SX).
    trong_ca = `now` nam trong khung mot ca cua line (ke ca luc nghi). tang_ca = tong co gom doan OVERTIME.
    Dau vao rac / now thieu mui gio / now ngoai ngay SX cua lich / lich tron nhieu ngay -> {} (khong doan).
    """
    gom = NHIP_GOM_TANG_CA if gom_tang_ca is None else bool(gom_tang_ca)
    ds = doan.get("doan") if isinstance(doan, dict) else doan
    ds = [x for x in (ds if isinstance(ds, list) else [])
          if isinstance(x, dict) and isinstance(x.get("line"), str) and x["line"]
          and isinstance(x.get("tu"), (int, float)) and isinstance(x.get("den"), (int, float))
          and math.isfinite(x["tu"]) and math.isfinite(x["den"])
          and isinstance(x.get("bat_dau"), datetime)]
    ds = _doan_phut_ke_hoach(ds)  # GS E736: planned minutes keep the old window (see helper)
    if not isinstance(now, datetime) or now.tzinfo is None or not ds:
        return {}
    mocs = {x["bat_dau"] - timedelta(minutes=x["tu"]) for x in ds}
    if len(mocs) != 1:
        return {}
    moc = mocs.pop()
    x_now = (now.astimezone(UTC) - moc).total_seconds() / 60
    if not (0 <= x_now <= PHUT_NGAY):
        return {}
    theo_line: Dict[str, List[dict]] = {}
    for x in ds:
        if x.get("tang_ca") and not gom:
            continue
        theo_line.setdefault(x["line"], []).append(x)
    out: Dict[str, Dict[str, Any]] = {}
    for line, cac in theo_line.items():
        khung: Dict[Any, Tuple[float, float]] = {}
        for x in cac:
            a, b = khung.get(x.get("ca"), (x["tu"], x["den"]))
            khung[x.get("ca")] = (min(a, x["tu"]), max(b, x["den"]))
        out[line] = {"da_qua": round(sum(_phut_lam_trong(x, 0.0, x_now) for x in cac), 1),
                     "tong_ngay": round(sum(_phut_lam_trong(x, 0.0, float(PHUT_NGAY)) for x in cac), 1),
                     "trong_ca": any(a <= x_now < b for a, b in khung.values()),
                     "tang_ca": any(bool(x.get("tang_ca")) for x in cac)}
    return out
