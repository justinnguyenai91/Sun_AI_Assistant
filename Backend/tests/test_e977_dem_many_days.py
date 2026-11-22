# -*- coding: utf-8 -*-
"""KHOAN-E977-DEM-NHIEU-NGAY-V1: dem_serial over a MULTI-DAY window (GS E977).

One continuous production-day window d1 day-start -> (d2+1) day-start,
DISTINCT serials over the whole window, per-production-day split only
when the ticket asks group_by day. 0 LLM / 0 real MES / 0 DB: the MES
scan call is faked (rows carry scan times), today is pinned to
22/11/2026. Ticket frames are the shapes of PHIEU-THAT-E977.json rows
0-5 (self-written tickets, stated explicitly); row 0 vi vs row 4 en
('1' of the machine name taken as the week number) and row 3 (plan
without a period) are real-ticket defects OUTSIDE this round: they are
recorded in XONG.txt, not pinned or fixed here.

Run (from Backend): python tests/test_e977_dem_many_days.py
Last line 'Passed: <dat>/<tong>'.
"""
import asyncio
import io
import os
import sys
import types as _types
import importlib as _il

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

try:
    _il.import_module("app.ai.groq_keys")
except ImportError:
    _stub = _types.ModuleType("app.ai.groq_keys")
    _stub.GROQ_URL = "http://khong-duoc-dung:1"
    _stub.has_keys = lambda: True

    async def _stub_chat_async(payload, timeout=None):
        raise RuntimeError("e977: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("e977: real Groq must not be called")

    _stub.chat_async = _stub_chat_async
    _stub.chat_sync = _stub_chat_sync
    sys.modules["app.ai.groq_keys"] = _stub

from datetime import date as _date, datetime as _dt, timezone as _tz  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import auth_plan  # noqa: E402
from app.adapters import oee_service  # noqa: E402
from app.ai import day_start as _day_start  # noqa: E402
from app.dw import gio_vn  # noqa: E402

_TOTAL = [0]
_FAILS = []


def check(name, ok, detail=""):
    _TOTAL[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else " -> %r" % (detail,)))
    if not ok:
        _FAILS.append(name)


# Today pinned: 22/11/2026 10:00 VN (the PHIEU-THAT-E977 'today').
_FIXED = _dt(2026, 11, 22, 10, 0, tzinfo=gio_vn.VN)
_orig_bay_gio = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: _FIXED if now is None else _orig_bay_gio(now)

_MAY = {"ma": "AIRLEAK TEST 1", "ten": "Airleak Test 1", "process_id": 77, "so_may": 1}


class _Rows(list):
    """Fake _fetch_all result: a list with the .truncated flag the real
    client sets when the MES page cap is hit."""

    def __init__(self, rows, truncated=0):
        super().__init__(rows)
        self.truncated = truncated


class _Svc:
    """Fake OEE service: records every _fetch_all call (params), returns
    the same scan rows for any window; chay() filters by time itself."""

    def __init__(self, rows, truncated=0):
        self._defaults = {"FAC01": {"factoryPks": "FAC01-6"}}
        self._rows = rows
        self._truncated = truncated
        self.calls = []

    async def _fetch_all(self, factory, path, params, token=None):
        self.calls.append(dict(params))
        return _Rows(self._rows, self._truncated)


async def _giai_may(text, routing, cum=None):
    return dict(_MAY)


_orig_token = auth_plan.token_nguoi_hoi
_orig_svc = oee_service.get_oee_service
_orig_giai_may = dss.giai_may
auth_plan.token_nguoi_hoi = lambda: "tok-e977-Nguoi-Hoi"
dss.giai_may = _giai_may

_SVC = [None]


def _run(frame, rows, args=None, locale="vi", truncated=0, text="may airleak test 1"):
    """One chay() run with a fake MES; returns (result, svc)."""
    _SVC[0] = _Svc(rows, truncated)
    oee_service.get_oee_service = lambda: _SVC[0]
    plan = {"filters": {"factoryCode": "FAC01"}, "args": dict(args or {}),
            "text": text, "locale": locale,
            "khung": {"thoi_gian": dict(frame),
                      "doi_tuong": [{"nguyen_van": "airleak test 1", "loai": "may"}]}}
    return asyncio.run(dss.chay(plan)), _SVC[0]


def _row(serial, y, mo, d, hh, mi, qty=1):
    """One fake MES scan row; the VN scan time is stored as UTC 'Z' like MES."""
    vn = _dt(y, mo, d, hh, mi, tzinfo=gio_vn.VN)
    utc = vn.astimezone(_tz.utc)
    return {"productionTime": utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "serialQty": qty,
            "serialNo": serial, "process": "P1", "lineCode": "L1",
            "modelCode": "M1", "prodOrderNo": "PO1", "workstation": "WS1"}


# Frames: the thoi_gian shapes of PHIEU-THAT-E977.json rows 0-5.
F_TUAN_TRUOC_VI = {"kieu": "ky_lich", "nguyen_van": "1 tuan truoc", "don_vi": "tuan", "vi_tri": "truoc"}
F_LAST_WEEK_EN = {"kieu": "ky_lich", "nguyen_van": "last week", "don_vi": "tuan", "vi_tri": "truoc"}
F_3NGAY = {"kieu": "gan_day", "nguyen_van": "3 ngay gan day", "don_vi": "ngay", "so_nguyen_van": "3 ngay"}
F_THANG10_VI = {"kieu": "ngay_ten", "nguyen_van": "thang 10", "thang_nguyen_van": "thang 10"}
F_THANG10_KO = {"kieu": "ngay_ten", "nguyen_van": "10\uc6d4", "thang_nguyen_van": "10\uc6d4"}
F_TUAN_GIO = {"kieu": "ky_lich", "nguyen_van": "tuan truoc", "don_vi": "tuan", "vi_tri": "truoc",
              "gio_bat_dau_nguyen_van": "19h04", "gio_ket_thuc_nguyen_van": "20h04"}
F_NGAY_19_10 = {"kieu": "ngay_ten", "nguyen_van": "19/10/2026", "ngay": 19, "thang": 10, "nam": 2026}
F_NGAY_18_10 = {"kieu": "ngay_ten", "nguyen_van": "18/10/2026", "ngay": 18, "thang": 10, "nam": 2026}

# Fake scans (VN times). X is scanned on two days; Z/V sit on the 05:xx
# production-day boundary; U sits exactly on the window end; O* are Oct.
ROWS = [
    _row("X", 2026, 11, 16, 8, 0), _row("X", 2026, 11, 18, 9, 0),
    _row("Y", 2026, 11, 17, 8, 0),
    _row("Z", 2026, 11, 22, 5, 30), _row("W", 2026, 11, 16, 5, 30),
    _row("V", 2026, 11, 23, 5, 59), _row("U", 2026, 11, 23, 6, 0),
    _row("E1", 2026, 11, 10, 8, 0), _row("E2", 2026, 11, 15, 5, 30),
    _row("O1", 2026, 10, 5, 8, 0), _row("O2", 2026, 10, 31, 5, 30),
    _row("O3", 2026, 11, 1, 5, 30), _row("O4", 2026, 11, 1, 6, 0),
    _row("A", 2026, 10, 7, 8, 0), _row("B", 2026, 10, 8, 8, 0),
    _row("C", 2026, 10, 20, 8, 0), _row("A", 2026, 10, 21, 8, 0),
    _row("S1", 2026, 10, 19, 8, 0), _row("S2", 2026, 10, 19, 5, 30),
    _row("S3", 2026, 10, 20, 5, 30),
    _row("H1", 2026, 10, 19, 19, 30), _row("H2", 2026, 10, 19, 20, 4),
    _row("H3", 2026, 10, 19, 20, 5),
]

try:
    # The window rule rests on the day start (06:00 by default); pin the
    # assumption so a stray context value fails loudly instead of silently.
    check("0 day-start is 06:00", _day_start.current_day_start() == (6, 0),
          _day_start.current_day_start())

    # (a) khung_tu_phieu: multi-day frames return ONE window, no ask-back.
    check("a khung tuan truoc vi",
          dss.khung_tu_phieu({"thoi_gian": F_TUAN_TRUOC_VI}) == (_date(2026, 11, 16), _date(2026, 11, 22), "06:00", "06:00"),
          dss.khung_tu_phieu({"thoi_gian": F_TUAN_TRUOC_VI}))
    check("a khung last week en",
          dss.khung_tu_phieu({"thoi_gian": F_LAST_WEEK_EN}) == (_date(2026, 11, 9), _date(2026, 11, 15), "06:00", "06:00"),
          dss.khung_tu_phieu({"thoi_gian": F_LAST_WEEK_EN}))
    check("a khung 3 ngay gan day",
          dss.khung_tu_phieu({"thoi_gian": F_3NGAY}) == (_date(2026, 11, 20), _date(2026, 11, 22), "06:00", "06:00"),
          dss.khung_tu_phieu({"thoi_gian": F_3NGAY}))
    check("a khung thang 10 vi",
          dss.khung_tu_phieu({"thoi_gian": F_THANG10_VI}) == (_date(2026, 10, 1), _date(2026, 10, 31), "06:00", "06:00"),
          dss.khung_tu_phieu({"thoi_gian": F_THANG10_VI}))
    check("a khung thang 10 ko",
          dss.khung_tu_phieu({"thoi_gian": F_THANG10_KO}) == (_date(2026, 10, 1), _date(2026, 10, 31), "06:00", "06:00"),
          dss.khung_tu_phieu({"thoi_gian": F_THANG10_KO}))

    # (a)+(b)+(c) chay 'tuan truoc' vi: X twice -> once, 4 distinct, 5 scans.
    _kq, _svc = _run(F_TUAN_TRUOC_VI, ROWS)
    _rows = _kq.get("rows") or []
    check("a tuan truoc chay khong hoi lai", "so_serial" in (_rows[0] if _rows else {}), _kq)
    check("b tuan truoc so_serial", (_rows[0].get("so_serial") if _rows else None) == 4, _rows)
    check("b tuan truoc so_luot", (_rows[0].get("so_luot") if _rows else None) == 5, _rows)
    check("a tuan truoc 1 goi MES", len(_svc.calls) == 1, _svc.calls)
    check("a tuan truoc tham so MES",
          (_svc.calls[0].get("from"), _svc.calls[0].get("to")) == ("2026-11-15", "2026-11-23"), _svc.calls)
    check("a tuan truoc ngay", (_rows[0].get("ngay"), _kq.get("ngay_den")) == ("2026-11-16", "2026-11-22"), _kq)
    _txt = _kq.get("chat_text") or ""
    check("a tuan truoc cau tra loi ghi khoang ngay (GS E994: cau dau nhieu ngay moi)", "16/11-22/11/2026" in _txt, _txt)
    check("a tuan truoc cau tra loi ghi cua so", "06:00 16/11/2026" in _txt and "06:00 23/11/2026" in _txt, _txt)

    # (a) 'last week' en: W (prod day 15/11) + E1 + E2 = 3; X (16/11) is out.
    _kq_en, _svc_en = _run(F_LAST_WEEK_EN, ROWS, locale="en",
                           text="how many serials did air leak test 1 have last week")
    _rows_en = _kq_en.get("rows") or []
    check("a last week en so_serial", (_rows_en[0].get("so_serial") if _rows_en else None) == 3, _rows_en)
    check("a last week en tham so MES",
          (_svc_en.calls[0].get("from"), _svc_en.calls[0].get("to")) == ("2026-11-08", "2026-11-16"), _svc_en.calls)
    check("a last week en cau tra loi ghi khoang ngay (GS E994: cau dau nhieu ngay moi)", "09/11-15/11/2026" in (_kq_en.get("chat_text") or ""), _kq_en.get("chat_text"))

    # (a) '3 ngay gan day': Z (prod 21/11) + V (prod 22/11) = 2.
    _kq_3, _svc_3 = _run(F_3NGAY, ROWS)
    _rows_3 = _kq_3.get("rows") or []
    check("a 3 ngay so_serial", (_rows_3[0].get("so_serial") if _rows_3 else None) == 2, _rows_3)
    check("a 3 ngay tham so MES",
          (_svc_3.calls[0].get("from"), _svc_3.calls[0].get("to")) == ("2026-11-19", "2026-11-23"), _svc_3.calls)

    # (a) 'thang 10' vi + ko: O1, O2 (prod 30/10), O3 (prod 31/10), A, B,
    # C, S1, S2, S3, H1, H2, H3 = 12 distinct (A twice -> 13 scans).
    _kq_10, _svc_10 = _run(F_THANG10_VI, ROWS)
    _rows_10 = _kq_10.get("rows") or []
    check("a thang 10 so_serial", (_rows_10[0].get("so_serial") if _rows_10 else None) == 12, _rows_10)
    check("a thang 10 so_luot", (_rows_10[0].get("so_luot") if _rows_10 else None) == 13, _rows_10)
    check("a thang 10 1 goi MES", len(_svc_10.calls) == 1, _svc_10.calls)
    check("a thang 10 tham so MES",
          (_svc_10.calls[0].get("from"), _svc_10.calls[0].get("to")) == ("2026-09-30", "2026-11-01"), _svc_10.calls)
    _kq_10ko, _svc_10ko = _run(F_THANG10_KO, ROWS, locale="ko",
                               text="10\uc6d4 \uc5d0\uc5b4\ub9ac\ud06c \ud14c\uc2a4\ud2b8 1\uc758 \uc2dc\ub9ac\uc5bc\uc740 \uba87 \uac1c\uc785\ub2c8\uae4c")
    _rows_10ko = _kq_10ko.get("rows") or []
    check("a thang 10 ko so_serial", (_rows_10ko[0].get("so_serial") if _rows_10ko else None) == 12, _rows_10ko)

    # (c)+(d) group_by ngay on 'tuan truoc' vi: one row per production day.
    # 05:30 23/11 counts on 22/11 (V); 05:30 16/11 is prod day 15/11, out;
    # 06:00 23/11 (U) is the window end, out (total so_luot stays 5).
    _kq_ng, _svc_ng = _run(F_TUAN_TRUOC_VI, ROWS, args={"group_by": ["ngay"]})
    _rows_ng = _kq_ng.get("rows") or []
    _map_ng = {r.get("ngay"): r.get("so_serial") for r in _rows_ng}
    check("d group_by ngay 7 dong", len(_rows_ng) == 7, _rows_ng)
    check("d group_by ngay tung ngay",
          _map_ng == {"2026-11-16": 1, "2026-11-17": 1, "2026-11-18": 1, "2026-11-19": 0,
                      "2026-11-20": 0, "2026-11-21": 1, "2026-11-22": 1}, _map_ng)
    check("d tong theo ngay", sum(_map_ng.values()) == 5, _map_ng)
    check("d cau tra loi co dong theo ngay", "16/11/2026" in (_kq_ng.get("chat_text") or ""), _kq_ng.get("chat_text"))
    # X alone, scanned on day 1 and day 3, counts in BOTH day rows.
    _kq_x, _svc_x = _run(F_TUAN_TRUOC_VI,
                        [_row("X", 2026, 11, 16, 8, 0), _row("X", 2026, 11, 18, 9, 0)],
                        args={"group_by": ["ngay"]})
    _map_x = {r.get("ngay"): r.get("so_serial") for r in (_kq_x.get("rows") or [])}
    check("d X o ca 2 ngay", (_map_x.get("2026-11-16"), _map_x.get("2026-11-18")) == (1, 1), _map_x)

    # (e) Two multi-day periods: two separate chay() runs (the E967 shape),
    # each ONE window, two separate numbers; the difference is a subtraction
    # of the two shown numbers. (The /analyze hai_ky gate in app.py still
    # requires one-day elements and the row-3 ticket has no period at all:
    # both are outside this round's owned files, see XONG.txt CAN-S2.)
    _n10 = (_rows_10[0].get("so_serial") if _rows_10 else None)
    _n_tuan = (_rows[0].get("so_serial") if _rows else None)
    check("e hai ky hai so rieng", (_n10, _n_tuan) == (12, 4), (_n10, _n_tuan))
    check("e hai ky chenh lech la phep tru", _n10 - _n_tuan == 8, (_n10, _n_tuan))
    check("e hai ky moi luot 1 goi MES", (len(_svc_10.calls), len(_svc.calls)) == (1, 1),
          (len(_svc_10.calls), len(_svc.calls)))
    check("e hai ky cua so khac nhau",
          (_svc_10.calls[0].get("from"), _svc.calls[0].get("from")) == ("2026-09-30", "2026-11-15"),
          (_svc_10.calls, _svc.calls))

    # (f) Single day and single day + hours are byte as base.
    check("f khung ngay da qua khong gio",
          dss.khung_tu_phieu({"thoi_gian": F_NGAY_18_10}) == (_date(2026, 10, 18), "00:00", "23:59"),
          dss.khung_tu_phieu({"thoi_gian": F_NGAY_18_10}))
    try:
        dss.khung_tu_phieu({"thoi_gian": F_TUAN_GIO})
        _ly_do_gio = None
    except dss.HoiLai as _ex_gio:
        _ly_do_gio = _ex_gio.ly_do
    check("f nhieu ngay + khung gio van hoi lai", _ly_do_gio == "khung_nhieu_ngay", _ly_do_gio)
    _kq_1, _svc_1 = _run(F_NGAY_19_10, ROWS)
    _rows_1 = _kq_1.get("rows") or []
    check("f 1 ngay so_serial", (_rows_1[0].get("so_serial") if _rows_1 else None) == 5, _rows_1)
    check("f 1 ngay tham so MES",
          (_svc_1.calls[0].get("from"), _svc_1.calls[0].get("to")) == ("2026-10-18", "2026-10-19"), _svc_1.calls)
    _kq_h, _svc_h = _run({}, ROWS, args={"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-10-19"})
    _rows_h = _kq_h.get("rows") or []
    check("f 1 ngay + khung gio so_serial", (_rows_h[0].get("so_serial") if _rows_h else None) == 1, _rows_h)
    check("f 1 ngay + khung gio tham so MES",
          (_svc_h.calls[0].get("from"), _svc_h.calls[0].get("to")) == ("2026-10-18", "2026-10-19"), _svc_h.calls)

    # (g) B72: a truncated (page-capped) month must SAY the data is cut,
    # never count short in silence; uncut runs say nothing about a cut.
    _kq_cut, _svc_cut = _run(F_TUAN_TRUOC_VI, ROWS, truncated=3)
    check("g cat trang ghi ro trong cau tra loi", "b\u1ecb c\u1eaft trang" in (_kq_cut.get("chat_text") or ""),
          _kq_cut.get("chat_text"))
    check("g cat trang van dem so tra ve", ((_kq_cut.get("rows") or [{}])[0].get("so_serial")) == 4, _kq_cut.get("rows"))
    check("g khong cat khong ghi cat trang", "b\u1ecb c\u1eaft trang" not in _txt, _txt)
finally:
    auth_plan.token_nguoi_hoi = _orig_token
    oee_service.get_oee_service = _orig_svc
    dss.giai_may = _orig_giai_may
    gio_vn.bay_gio = _orig_bay_gio

for _f in _FAILS:
    print("FAIL: " + _f)
print("Passed: %d/%d" % (_TOTAL[0] - len(_FAILS), _TOTAL[0]))
sys.exit(1 if _FAILS else 0)
