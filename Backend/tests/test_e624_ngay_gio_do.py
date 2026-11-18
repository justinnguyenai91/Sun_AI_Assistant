# -*- coding: utf-8 -*-
"""E624 plan A: a named day inside trong_ngay becomes ngay={kieu: ngay_ten}.

On the base, a trong_ngay ticket carrying a named day (ngay/thang/nam
_nguyen_van) is stray for its kind, so the adapter returns
{kieu: khong_ro} and the turn asks back, even though the question names
a full 9-10h window on a specific day. After the fix the adapter builds
ngay={kieu: ngay_ten, ...} from those fields (the day overrides the day
position), hieu_cau keeps it, and the plan answers the window
2026-11-12 09:00-10:00 for the three cases below (vi/en/ko).

A named value counts only when it occurs in the question
(_la_chuoi_con, as in V2): an invented value, or no question at all,
drops silently and the frame keeps its day position / today default.
Other kinds (ky_lich, khoang) keep the V2 ask-back. A day without a
month cannot be resolved by the engine, so it asks back with ngay_la;
a missing year still follows the existing qua_khu_gan_nhat rule.

Hand-written fake tickets (full time fields, "" when empty); no fixture
copy. Korean is written with unicode escapes. No network, no LLM, no MES
call. Run: python tests/test_e624_ngay_gio_do.py (from Backend).
"""
import copy
import datetime as dt
import io
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

logging.disable(logging.CRITICAL)

from app.dw import gio_vn  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

TODAY = dt.date(2026, 11, 18)
gio_vn.hom_nay = lambda now=None: TODAY
gio_vn.bay_gio = lambda now=None: dt.datetime(2026, 11, 18, 10, 0, tzinfo=dt.timezone(dt.timedelta(hours=7)))

OK = 0
BAD = 0


def check(name, cond, detail=""):
    global OK, BAD
    if cond:
        OK += 1
    else:
        BAD += 1
        print("SAI: %s %s" % (name, detail))


_TIME_FIELDS = ("kieu", "nguyen_van", "don_vi", "vi_tri", "ngay_tuan", "so_nguyen_van",
                "ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van", "chot", "bat_dau",
                "ket_thuc", "gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van",
                "ca_nguyen_van", "tu_nguyen_van", "den_nguyen_van")


def _ticket(tg, tool="loi"):
    full = {f: "" for f in _TIME_FIELDS}
    full.update(tg)
    return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": ["oee"],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": "", "phu_dinh": False},
            "doi_tuong": [], "pham_vi": [], "chia_theo": [], "thoi_gian": full}


_USE_CAU = object()


def _chain(cau, tg, tool="loi", question=_USE_CAU):
    """(adapter frame, kiem_khung frame, reconcile plan) for one ticket."""
    q = cau if question is _USE_CAU else question
    leg = ta.to_legacy_obj(copy.deepcopy(_ticket(tg, tool)), question=q)
    adapter_tg = (leg.get("khung") or {}).get("thoi_gian") or {}
    cleaned = hc.kiem_khung(copy.deepcopy(leg), cau, {}) or {}
    kiem_tg = cleaned.get("thoi_gian") or {}
    ts._khung_luot.set(cleaned)
    try:
        t = ts.tool_by_name(tool) or {}
        plan = {"kind": "data", "tool": tool, "entity": t.get("entity"), "args": {"factory": "TMS"}}
        out = ts.reconcile_with_text(plan, cau, {})
    finally:
        ts._khung_luot.set(None)
    return adapter_tg, kiem_tg, out


def _moc(name, cau, tg, want):
    adapter_tg, kiem_tg, out = _chain(cau, tg)
    check(name + ": adapter", adapter_tg == want, str(adapter_tg))
    check(name + ": kiem keeps", kiem_tg == want, str(kiem_tg))
    tr = out.get("time_result") or {}
    check(name + ": plan moc 2026-11-12 09:00-10:00",
          tr.get("from") == "2026-11-12" and tr.get("to") == "2026-11-12"
          and tr.get("gio_tu") == "09:00" and tr.get("gio_den") == "10:00"
          and tr.get("hoi_lai") is None, str(tr))
    args = out.get("args") or {}
    check(name + ": plan args",
          args.get("from") == "2026-11-12" and args.get("to") == "2026-11-12"
          and (args.get("time_window") or {}).get("start") == "2026-11-12T09:00+07:00"
          and (args.get("time_window") or {}).get("end") == "2026-11-12T10:00+07:00", str(args))


# ---------------------------------------------------------------- the three named-day windows
_moc("vi 9-10h 12/11", "t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 12/11",
     {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 12/11",
      "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9h",
      "gio_ket_thuc_nguyen_van": "10h", "ngay_nguyen_van": "12/11"},
     {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 12/11",
      "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9h",
      "gio_ket_thuc_nguyen_van": "10h",
      "ngay": {"kieu": "ngay_ten", "nguyen_van": "12/11", "ngay_nguyen_van": "12/11"}})
_moc("en 9-10am 12 Nov", "from 9am to 10am on 12 Nov",
     {"kieu": "trong_ngay", "nguyen_van": "from 9am to 10am on 12 Nov",
      "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9am",
      "gio_ket_thuc_nguyen_van": "10am", "ngay_nguyen_van": "12 Nov"},
     {"kieu": "trong_ngay", "nguyen_van": "from 9am to 10am on 12 Nov",
      "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9am",
      "gio_ket_thuc_nguyen_van": "10am",
      "ngay": {"kieu": "ngay_ten", "nguyen_van": "12 Nov", "ngay_nguyen_van": "12 Nov"}})
_moc("ko 9-10h 12 Nov", "11\uc6d4 12\uc77c \uc624\uc804 9\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
     {"kieu": "trong_ngay", "nguyen_van": "11\uc6d4 12\uc77c \uc624\uc804 9\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
      "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "\uc624\uc804 9\uc2dc",
      "gio_ket_thuc_nguyen_van": "10\uc2dc", "ngay_nguyen_van": "12\uc77c",
      "thang_nguyen_van": "11\uc6d4"},
     {"kieu": "trong_ngay", "nguyen_van": "11\uc6d4 12\uc77c \uc624\uc804 9\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
      "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "\uc624\uc804 9\uc2dc",
      "gio_ket_thuc_nguyen_van": "10\uc2dc",
      "ngay": {"kieu": "ngay_ten", "nguyen_van": "12\uc77c", "ngay_nguyen_van": "12\uc77c",
               "thang_nguyen_van": "11\uc6d4"}})

# ---------------------------------------------------------------- no named day: today, as on the base
_adapter, _kiem, _out = _chain("t\u1eeb 7h t\u1edbi gi\u1edd",
                               {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 7h t\u1edbi gi\u1edd",
                                "bat_dau": "gio", "ket_thuc": "bay_gio",
                                "gio_bat_dau_nguyen_van": "7h"})
_want = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 7h t\u1edbi gi\u1edd", "bat_dau": "gio",
         "ket_thuc": "bay_gio", "gio_bat_dau_nguyen_van": "7h", "ngay": {"vi_tri": "nay"}}
check("nodate: adapter", _adapter == _want, str(_adapter))
check("nodate: kiem", _kiem == _want, str(_kiem))
check("nodate: plan today 07:00-10:00",
      (_out.get("time_result") or {}).get("from") == "2026-11-18"
      and (_out.get("time_result") or {}).get("to") == "2026-11-18"
      and (_out.get("time_result") or {}).get("gio_tu") == "07:00"
      and (_out.get("time_result") or {}).get("gio_den") == "10:00"
      and (_out.get("time_result") or {}).get("hoi_lai") is None, str(_out.get("time_result")))

# ---------------------------------------------------------------- a day without a month: frame kept, engine asks back
_adapter, _kiem, _out = _chain("t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 12",
                               {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 12",
                                "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9h",
                                "gio_ket_thuc_nguyen_van": "10h", "ngay_nguyen_van": "ng\u00e0y 12"})
_want = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 12",
         "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9h",
         "gio_ket_thuc_nguyen_van": "10h",
         "ngay": {"kieu": "ngay_ten", "nguyen_van": "ng\u00e0y 12", "ngay_nguyen_van": "ng\u00e0y 12"}}
check("day-no-month: adapter", _adapter == _want, str(_adapter))
check("day-no-month: kiem", _kiem == _want, str(_kiem))
check("day-no-month: plan asks back ngay_la",
      (_out.get("time_result") or {}).get("hoi_lai") == "ngay_la"
      and (_out.get("args") or {}).get("from") is None
      and (_out.get("args") or {}).get("to") is None, str(_out))

# ---------------------------------------------------------------- a later day: missing-year rule, as on the base
_adapter, _kiem, _out = _chain("t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 20/11",
                               {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 20/11",
                                "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9h",
                                "gio_ket_thuc_nguyen_van": "10h", "ngay_nguyen_van": "20/11"})
_want = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 9h \u0111\u1ebfn 10h ng\u00e0y 20/11",
         "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9h",
         "gio_ket_thuc_nguyen_van": "10h",
         "ngay": {"kieu": "ngay_ten", "nguyen_van": "20/11", "ngay_nguyen_van": "20/11"}}
check("future day: adapter", _adapter == _want, str(_adapter))
check("future day: kiem", _kiem == _want, str(_kiem))
check("future day: plan 2025-11-20 09:00-10:00 (qua_khu_gan_nhat)",
      (_out.get("time_result") or {}).get("from") == "2025-11-20"
      and (_out.get("time_result") or {}).get("to") == "2025-11-20"
      and (_out.get("time_result") or {}).get("gio_tu") == "09:00"
      and (_out.get("time_result") or {}).get("gio_den") == "10:00"
      and (_out.get("time_result") or {}).get("hoi_lai") is None, str(_out.get("time_result")))

# ---------------------------------------------------------------- other kinds keep the V2 ask-back
def _ask_back(name, cau, tg, phrase):
    adapter_tg, kiem_tg, out = _chain(cau, tg)
    check(name + ": adapter khong_ro", adapter_tg == {"kieu": "khong_ro", "nguyen_van": phrase}, str(adapter_tg))
    check(name + ": kiem keeps khong_ro", kiem_tg == {"kieu": "khong_ro", "nguyen_van": phrase}, str(kiem_tg))
    check(name + ": plan asks back",
          (out.get("time_result") or {}).get("hoi_lai") == "khong_ro"
          and (out.get("time_result") or {}).get("nguyen_van") == phrase, str(out.get("time_result")))
    args = out.get("args") or {}
    check(name + ": plan has no from/to", args.get("from") is None and args.get("to") is None, str(args))


_ask_back("ky_lich + named day", "l\u1ed7i ng\u00e0y 21 th\u00e1ng 10 th\u00e1ng tr\u01b0\u1edbc",
          {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"},
          "th\u00e1ng tr\u01b0\u1edbc")
_ask_back("khoang + named day", "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb tu\u1ea7n tr\u01b0\u1edbc \u0111\u1ebfn tu\u1ea7n n\u00e0y ng\u00e0y 21",
          {"kieu": "khoang", "nguyen_van": "t\u1eeb tu\u1ea7n tr\u01b0\u1edbc \u0111\u1ebfn tu\u1ea7n n\u00e0y",
           "tu_nguyen_van": "tu\u1ea7n tr\u01b0\u1edbc", "den_nguyen_van": "tu\u1ea7n n\u00e0y",
           "ngay_nguyen_van": "21"},
          "t\u1eeb tu\u1ea7n tr\u01b0\u1edbc \u0111\u1ebfn tu\u1ea7n n\u00e0y")

# ---------------------------------------------------------------- an invented day drops silently, frame stays today
def _fab_today(name, cau, tg, want):
    adapter_tg, kiem_tg, out = _chain(cau, tg)
    check(name + ": adapter keeps trong_ngay", adapter_tg == want, str(adapter_tg))
    check(name + ": kiem keeps trong_ngay", kiem_tg == want, str(kiem_tg))
    check(name + ": plan today 09:00-10:00, no ask-back",
          (out.get("time_result") or {}).get("hoi_lai") is None
          and (out.get("time_result") or {}).get("from") == "2026-11-18"
          and (out.get("time_result") or {}).get("to") == "2026-11-18"
          and (out.get("time_result") or {}).get("gio_tu") == "09:00"
          and (out.get("time_result") or {}).get("gio_den") == "10:00", str(out))


_fab_today("fab vi", "t\u1eeb 9h \u0111\u1ebfn 10h",
           {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 9h \u0111\u1ebfn 10h", "vi_tri": "nay",
            "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9h",
            "gio_ket_thuc_nguyen_van": "10h", "ngay_nguyen_van": "12/11"},
           {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 9h \u0111\u1ebfn 10h",
            "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9h",
            "gio_ket_thuc_nguyen_van": "10h", "ngay": {"vi_tri": "nay"}})
_fab_today("fab en", "from 9am to 10am",
           {"kieu": "trong_ngay", "nguyen_van": "from 9am to 10am", "vi_tri": "nay",
            "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9am",
            "gio_ket_thuc_nguyen_van": "10am", "ngay_nguyen_van": "12 Nov"},
           {"kieu": "trong_ngay", "nguyen_van": "from 9am to 10am",
            "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "9am",
            "gio_ket_thuc_nguyen_van": "10am", "ngay": {"vi_tri": "nay"}})
_fab_today("fab ko", "\uc624\uc804 9\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
           {"kieu": "trong_ngay", "nguyen_van": "\uc624\uc804 9\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
            "vi_tri": "nay", "bat_dau": "gio", "ket_thuc": "gio",
            "gio_bat_dau_nguyen_van": "\uc624\uc804 9\uc2dc", "gio_ket_thuc_nguyen_van": "10\uc2dc",
            "ngay_nguyen_van": "12\uc77c", "thang_nguyen_van": "11\uc6d4"},
           {"kieu": "trong_ngay", "nguyen_van": "\uc624\uc804 9\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0",
            "bat_dau": "gio", "ket_thuc": "gio",
            "gio_bat_dau_nguyen_van": "\uc624\uc804 9\uc2dc", "gio_ket_thuc_nguyen_van": "10\uc2dc",
            "ngay": {"vi_tri": "nay"}})

# ---------------------------------------------------------------- no question: the named day drops like the base
_adapter, _kiem, _out = _chain("s\u1ea3n l\u01b0\u1ee3ng t\u1eeb \u0111\u1ea7u ca t\u1edbi nay",
                               {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ca t\u1edbi nay",
                                "vi_tri": "nay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio",
                                "ngay_nguyen_van": "12/11"}, "san_luong", question=None)
_want = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ca t\u1edbi nay", "bat_dau": "dau_ca",
         "ket_thuc": "bay_gio", "ngay": {"vi_tri": "nay"}}
check("no question: adapter drops named like base", _adapter == _want, str(_adapter))
check("no question: kiem", _kiem == _want, str(_kiem))
check("no question: plan today",
      (_out.get("args") or {}).get("from") == "2026-11-18"
      and (_out.get("args") or {}).get("to") == "2026-11-18", str(_out.get("args")))

print("DAT \u2014 0 loi / %d ca" % OK if BAD == 0 else "HONG \u2014 %d loi / %d ca" % (BAD, OK + BAD))
sys.exit(1 if BAD else 0)
