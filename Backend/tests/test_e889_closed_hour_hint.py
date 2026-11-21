# -*- coding: utf-8 -*-
"""E889 (GS E889(B)(2)(3) + E890(2) + E891(2) + E892): the future-hour hint
is CLOSED at the working-day start, and retyping it resolves as one frame.

Root behaviour (probed 2026-11-21, today 2026-11-21): the hint named only
'from %(hour)s yesterday'; retyping it as an intraday frame whose end span
carries its own day phrase ('06:00 this morning' and its vi/ko forms) ended
in the gio_la ask-back, because the day words in the end span break the
plain hour reading.

(a) The new hint (app._cau_ky_tuong_lai, hour 15:00 / 20:00 / 23:00, vi/en/
    ko) names 'from HOUR yesterday to 06:00 this morning'; retyping that
    exact phrase through ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung
    -> kieu_thoi_gian.doi_moc gives D 'gio' .. D+1 06:00, no ask-back.
(b) Ask-backs kept: an end hour past the working-day start, an end day two
    days after the frame day, an end span the shared reader cannot read;
    a bare same-day window reads as before; an empty / now end on a
    previous day still asks khung_nhieu_ngay.
(c) An hour before the working-day start keeps the old open hint sentence
    (exact strings, hand-written from the brief); 06:00 itself is closed.
(d) Item 3: the het_ca exception (a calendar segment starting exactly at
    the named hour) still returns data (GS E726 kept); the frame line
    states only the days, so the new khoang_het_ca line states the real
    window, and app._khung_tu_ke_hoach appends it when the plan carries
    the het_ca hours.
(f) The new _closed_end helper holds no day word of any language: every
    day phrase is read by time_expressions.find alone (GS E890).
(g) GS E892 stop-loss: a flat range ticket with hours at both ends still
    asks back in vi/en/ko (never a whole-day range); a date-only range
    reads as on the root.
Mutations: disabling _closed_end makes (a) red; accepting any end day
makes (b) red. No LLM / MES / DB. The groq_keys module is stubbed in
memory only because the snapshot lacks it (never written to disk).
Run: python3 tests/test_e889_closed_hour_hint.py (from Backend).
"""
import copy
import io
import json
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-e889", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://127.0.0.1:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-e889", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co"})
_stub = types.ModuleType("app.ai.groq_keys")
_stub.has_keys = lambda: False
_stub.chat_async = None
_stub.soonest_wait = lambda: 0.0
_stub.keys_overview = lambda: []
sys.modules.setdefault("app.ai.groq_keys", _stub)

import app.app as appmod  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 11, 21)
D = DAY - timedelta(days=1)
NOW = datetime(2026, 11, 21, 10, 0, tzinfo=VN)
UTC = timezone.utc

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def _tg(**kw):
    base = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
            "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    base.update(kw)
    return base


def _tk(**kw):
    base = {"loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
            "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _tg(),
            "doi_tuong": [], "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(kw)
    return base


def _resolve(tk, cum):
    fr = kiem_khung(ta.to_legacy_obj(copy.deepcopy(tk)), cum, {})
    if not isinstance(fr, dict) or not isinstance(fr.get("thoi_gian"), dict):
        return ("khong_co_khung", fr)
    r = KT.doi_moc(fr["thoi_gian"], DAY, NOW, "san_xuat")
    if isinstance(r, dict):
        return (r.get("from"), r.get("to"), r.get("gio_tu"), r.get("gio_den"))
    return ("hoi_lai", getattr(r, "ly_do", r))


def _go_trong_ngay(cum, start, end, vi_tri="truoc"):
    tk = _tk(cong_cu="dem_serial", chi_so=["so_serial"],
             thoi_gian=_tg(kieu="trong_ngay", nguyen_van=cum, vi_tri=vi_tri,
                           bat_dau="gio", ket_thuc="gio",
                           gio_bat_dau_nguyen_van=start, gio_ket_thuc_nguyen_van=end))
    return _resolve(tk, cum)


def _go_khoang(cum, tu_van, den_van):
    tk = _tk(cong_cu="dem_serial", chi_so=["so_serial"],
             thoi_gian=_tg(kieu="khoang", nguyen_van=cum,
                           tu_nguyen_van=tu_van, den_nguyen_van=den_van))
    return _resolve(tk, cum)


def _hint(locale, hour, phrase):
    plan = {"kind": "data", "tool": "san_luong",
            "khung": {"thoi_gian": {"kieu": "trong_ngay", "bat_dau": "gio",
                                    "gio_bat_dau_nguyen_van": phrase, "nguyen_van": phrase}},
            "time_result": {"hoi_lai": "tuong_lai", "gio_tu": hour,
                            "do_chi_tiet": "trong_ngay:gio",
                            "from": DAY.isoformat(), "to": DAY.isoformat(), "phrase": phrase},
            "args": {"from": DAY.isoformat(), "to": DAY.isoformat()}}
    return appmod._cau_ky_tuong_lai(locale=locale, today=DAY.isoformat(), tool_plan=plan, text=phrase)

# ---------------------------------------------------------------- (a) hint + retype
# (locale, phrase for the future-hour plan, retype builder, closed phrase in the hint)
_A = [
    ("vi", "từ %s hôm nay",
     lambda h: ("từ %s hôm qua đến 06:00 sáng nay" % h, h, "06:00 sáng nay"),
     lambda h: "từ %s hôm qua đến 06:00 sáng nay" % h),
    ("en", "from %s today",
     lambda h: ("from %s yesterday to 06:00 this morning" % h, h, "06:00 this morning"),
     lambda h: "from %s yesterday to 06:00 this morning" % h),
    ("ko", "\uc624\ub298 %s\ubd80\ud130",
     lambda h: ("\uc5b4\uc81c %s\ubd80\ud130 \uc624\ub298 06:00\uae4c\uc9c0" % h, h, "\uc624\ub298 06:00"),
     lambda h: "\uc5b4\uc81c %s\ubd80\ud130 \uc624\ub298 06:00\uae4c\uc9c0" % h),
]
for _loc, _phrase, _build, _closed in _A:
    for _h in ("15:00", "20:00", "23:00"):
        _note = _hint(_loc, _h, _phrase % _h)
        check("a %s %s hint is closed" % (_loc, _h), bool(_note) and _closed(_h) in _note, _note)
        _cum, _start, _end = _build(_h)
        _got = _go_trong_ngay(_cum, _start, _end)
        check("a %s %s retype -> D gio .. D+1 06:00" % (_loc, _h),
              _got == (D.isoformat(), DAY.isoformat(), _h, "06:00"), _got)

# ---------------------------------------------------------------- (b) ask-backs kept
_B_OVER = [
    ("vi", "từ 15:00 hôm qua đến 08:00 sáng nay", "15:00", "08:00 sáng nay"),
    ("en", "from 15:00 yesterday to 08:00 this morning", "15:00", "08:00 this morning"),
    ("ko", "\uc5b4\uc81c 15:00\ubd80\ud130 \uc624\ub298 08:00\uae4c\uc9c0", "15:00", "\uc624\ub298 08:00"),
]
for _loc, _cum, _start, _end in _B_OVER:
    _got = _go_trong_ngay(_cum, _start, _end)
    check("b %s end past day start asks back" % _loc, _got[0] == "hoi_lai", _got)
_got = _go_trong_ngay("từ 15:00 hôm qua đến 06:00 sáng mai", "15:00", "06:00 sáng mai")
check("b end day D+2 asks back", _got[0] == "hoi_lai", _got)
_got = _go_trong_ngay("từ 15h hôm qua đến 6h sáng hôm nào", "15h", "6h sáng hôm nào")
check("b end span unread by shared reader asks back", _got[0] == "hoi_lai", _got)
_got = _go_trong_ngay("từ 15h đến 22h hôm qua", "15h", "22h")
check("b bare same-day window reads as before",
      _got == (D.isoformat(), D.isoformat(), "15:00", "22:00"), _got)
for _kt in ("", "bay_gio"):
    _fr = {"kieu": "trong_ngay", "nguyen_van": "tu 15h hom qua den gio",
           "ngay": {"vi_tri": "truoc"}, "bat_dau": "gio",
           "gio_bat_dau_nguyen_van": "15h", "ket_thuc": _kt}
    _r = KT.doi_moc(_fr, DAY, NOW, "san_xuat")
    check("b end %r on previous day asks khung_nhieu_ngay" % _kt,
          isinstance(_r, KT.HoiLai) and _r.ly_do == "khung_nhieu_ngay", _r)

# ---------------------------------------------------------------- (c) hour before day start = old hint
_OLD = {
    "vi": "Khung giờ từ 05:00 hôm nay chưa tới nên chưa có dữ liệu thực tế. Bạn có thể xem *từ 05:00 hôm qua*.",
    "en": "The window from 05:00 today has not started yet, so there is no actual data. You can look at *from 05:00 yesterday* instead.",
    "ko": "\uc624\ub298 05:00\ubd80\ud130\uc758 \uc2dc\uac04\ub300\ub294 \uc544\uc9c1 \uc624\uc9c0 \uc54a\uc544 \uc2e4\uc81c \ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4. *\uc5b4\uc81c 05:00\ubd80\ud130*\uc758 \ub370\uc774\ud130\ub97c \ubcf4\uc2e4 \uc218 \uc788\uc2b5\ub2c8\ub2e4.",
}
_PHRASE = {"vi": "từ %s hôm nay", "en": "from %s today", "ko": "\uc624\ub298 %s\ubd80\ud130"}
for _loc in ("vi", "en", "ko"):
    _note = _hint(_loc, "05:00", _PHRASE[_loc] % "05:00")
    check("c %s 05:00 keeps the old hint" % _loc, _note == _OLD[_loc], _note)
    _note = _hint(_loc, "06:00", _PHRASE[_loc] % "06:00")
    check("c %s 06:00 is closed" % _loc, bool(_note) and "06:00" in _note and _note != _OLD[_loc].replace("05:00", "06:00"), _note)


# ---------------------------------------------------------------- (d) het_ca item 3
def _seg(line, code, name, start_day, start_hhmm, end_day, end_hhmm, work_day):
    a = datetime(start_day.year, start_day.month, start_day.day,
                 int(start_hhmm[:2]), int(start_hhmm[3:5]), tzinfo=VN)
    b = datetime(end_day.year, end_day.month, end_day.day,
                 int(end_hhmm[:2]), int(end_hhmm[3:5]), tzinfo=VN)
    return {"workDate": work_day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.astimezone(UTC).strftime("%H:%M:%S"),
            "endTime": b.astimezone(UTC).strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


_entry = lich_ca.doan_tu_api([
    _seg("CA01", "D001002", "SHIFT 2", D, "20:00", DAY, "00:30", D),
    _seg("CA01", "D001002", "SHIFT 2", DAY, "00:30", DAY, "08:00", D)], D)
_fr = {"kieu": "trong_ngay", "nguyen_van": "tu 20h toi het ca",
       "ngay": {"vi_tri": "truoc"}, "bat_dau": "gio",
       "gio_bat_dau_nguyen_van": "20h", "ket_thuc": "het_ca"}
_r = KT.doi_moc(_fr, DAY, NOW, "san_xuat", lich={D: _entry})
check("d het_ca segment starting exactly at the named hour returns data",
      isinstance(_r, dict) and (_r["from"], _r["to"], _r.get("gio_tu"), _r.get("gio_den"))
      == (D.isoformat(), DAY.isoformat(), "20:00", "08:00"), _r)
_line = ktl.dong_khung("serial count", "TMS", D.isoformat(), DAY.isoformat(), "vi", now=NOW, today=DAY)
check("d frame line states the days only (no real hours)",
      "20/11/2026" in _line and "21/11/2026" in _line and "20:00" not in _line and "08:00" not in _line, _line)
for _loc in ("vi", "en", "ko"):
    _kl = ktl.dong_khoang_het_ca(D.isoformat(), "20:00", DAY.isoformat(), "08:00", _loc)
    check("d %s range line states the real window" % _loc,
          "20:00 20/11/2026" in _kl and "08:00 21/11/2026" in _kl, _kl)
check("d range line empty when an end is missing",
      ktl.dong_khoang_het_ca(D.isoformat(), "", DAY.isoformat(), "08:00", "vi") == "")
_plan = {"entity": "serial_count",
         "filters": {"factoryCode": "TMS", "from": D.isoformat(), "to": DAY.isoformat()},
         "time_result": {"do_chi_tiet": "trong_ngay:dau_ca-het-ca", "gio_tu": "20:00", "gio_den": "08:00"}}
_kh = appmod._khung_tu_ke_hoach(_plan, "vi")
check("d app frame line appends the real window for a het_ca plan",
      bool(_kh) and "20:00 20/11/2026" in _kh and "08:00 21/11/2026" in _kh, _kh)
_kh2 = appmod._khung_tu_ke_hoach({"entity": "serial_count", "filters": _plan["filters"]}, "vi")
check("d app frame line unchanged without het_ca hours",
      bool(_kh2) and "20:00" not in _kh2 and "08:00" not in _kh2, _kh2)

# ---------------------------------------------------------------- (f) no day word in the helper
_src = open(os.path.join(BACKEND, "app", "planner", "kieu_thoi_gian.py"), encoding="utf-8").read()
_fn = _src[_src.index("def _closed_end"): _src.index("def _doi_trong_ngay")]
check("f helper reads the day through time_expressions.find", "time_expressions.find" in _fn)
for _w in ("sáng nay", "sáng mai", "hôm qua", "hôm nay", "this morning", "yesterday", "tomorrow"):
    check("f helper holds no day word %r" % _w, _w not in _fn)
check("f helper holds no Hangul literal", not any(ord(c) >= 0xAC00 for c in _fn))

# ---------------------------------------------------------------- (g) E892 stop-loss
_G = [
    ("vi", "từ 15h ngày 20/11 đến 6h ngày 21/11", "15h ngày 20/11", "6h ngày 21/11"),
    ("en", "from 15:00 on 20/11 to 06:00 on 21/11", "15:00 on 20/11", "06:00 on 21/11"),
    ("ko", "20\uc77c 15\uc2dc\ubd80\ud130 21\uc77c 6\uc2dc\uae4c\uc9c0", "20\uc77c 15\uc2dc", "21\uc77c 6\uc2dc"),
]
for _loc, _cum, _tu, _den in _G:
    _got = _go_khoang(_cum, _tu, _den)
    check("g %s flat range with hours at both ends asks back" % _loc, _got[0] == "hoi_lai", _got)
_got = _go_khoang("từ 3/11 đến 9/11", "3/11", "9/11")
check("g date-only range reads as on the root",
      _got[:2] == ("2026-11-03", "2026-11-09"), _got)

print("Passed: %d/%d" % (CA[0] - len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
