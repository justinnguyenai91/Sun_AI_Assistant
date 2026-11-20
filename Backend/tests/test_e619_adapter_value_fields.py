# -*- coding: utf-8 -*-
"""E619 adapter value fields: a stray verbatim value asks back (GS E619(2)).

A ticket time frame whose kind neither owns nor structurally consumes a
non-empty verbatim value field (a day, month, year, endpoint or hour that
belongs to another kind) must not silently drop that value and answer for
the frame's own period: _legacy_thoi_gian returns {"kieu": "khong_ro"}
carrying the ticket phrase, kiem_khung keeps it, and tool_selector asks
back (time_result hoi_lai khong_ro, no from/to).

V2 (GS E621): the ask-back only applies when the question is given and
the stray value occurs in it (hieu_cau._la_chuoi_con). A value the model
invented (absent from the question) is dropped silently like the base
and the frame answers for its own period; with no question the base drop
applies too. _chain passes the question by default, like tool_selector;
pass question=None for the no-question path.

Value fields: ngay/thang/nam/tu/den/gio_bat_dau/gio_ket_thuc _nguyen_van.
Structurally consumed, so not stray: tu_moc_den_nay reads ngay/thang/nam
into its moc sub-frame; khoang reads tu/den as its endpoints. Silently
dropped as before (GS E502 class 1): vi_tri, don_vi, ket_thuc, bat_dau,
chot, ngay_tuan, so_nguyen_van, ca_nguyen_van.

Hand-written fake tickets (full time fields, "" when empty); no fixture
copy. Korean is written with unicode escapes. No network, no LLM, no MES
call. Run: python tests/test_e619_adapter_value_fields.py (from Backend).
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
    """(adapter frame, kiem_khung frame, reconcile plan) for one ticket.

    question defaults to the question itself, like tool_selector passing
    user_input; pass question=None for the no-question path.
    """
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


def _ask_back(name, cau, tg, phrase, tool="loi"):
    adapter_tg, kiem_tg, out = _chain(cau, tg, tool)
    check(name + ": adapter khong_ro", adapter_tg == {"kieu": "khong_ro", "nguyen_van": phrase}, str(adapter_tg))
    check(name + ": kiem keeps khong_ro", kiem_tg == {"kieu": "khong_ro", "nguyen_van": phrase}, str(kiem_tg))
    check(name + ": plan asks back", (out.get("time_result") or {}).get("hoi_lai") == "khong_ro"
          and (out.get("time_result") or {}).get("nguyen_van") == phrase, str(out.get("time_result")))
    args = out.get("args") or {}
    check(name + ": plan has no from/to", args.get("from") is None and args.get("to") is None, str(args))

# ---------------------------------------------------------------- stray value -> ask back
_ask_back("vi ky_lich thang truoc + ngay/thang", "l\u1ed7i ng\u00e0y 21 th\u00e1ng 10 th\u00e1ng tr\u01b0\u1edbc",
          {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}, "th\u00e1ng tr\u01b0\u1edbc")
_ask_back("en last month + day 21", "defects on day 21 last month",
          {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "21"}, "last month")
_ask_back("ko last month + day", "\uc9c0\ub09c\ub2ec 21\uc77c \ubd88\ub7c9 \uac74\uc218",
          {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "21\uc77c"}, "\uc9c0\ub09c\ub2ec")
_ask_back("trong_ngay + named day", "s\u1ea3n l\u01b0\u1ee3ng ng\u00e0y 21",
          {"kieu": "trong_ngay", "nguyen_van": "ng\u00e0y 21", "ngay_nguyen_van": "ng\u00e0y 21"},
          "ng\u00e0y 21", "san_luong")
_ask_back("ky_lich + year value", "l\u1ed7i n\u0103m 2025 th\u00e1ng tr\u01b0\u1edbc",
          {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
           "vi_tri": "truoc", "nam_nguyen_van": "2025"}, "th\u00e1ng tr\u01b0\u1edbc")
_ask_back("ca + month value", "s\u1ea3n l\u01b0\u1ee3ng ca 2 h\u00f4m qua th\u00e1ng 10",
          {"kieu": "ca", "nguyen_van": "ca 2 h\u00f4m qua", "ca_nguyen_van": "ca 2",
           "vi_tri": "truoc", "thang_nguyen_van": "10"}, "ca 2 h\u00f4m qua", "san_luong")
_ask_back("ngay_ten + endpoint value", "l\u1ed7i ng\u00e0y 3 th\u00e1ng 4 tu\u1ea7n tr\u01b0\u1edbc",
          {"kieu": "ngay_ten", "nguyen_van": "ng\u00e0y 3 th\u00e1ng 4", "ngay_nguyen_van": "ng\u00e0y 3",
           "thang_nguyen_van": "th\u00e1ng 4", "tu_nguyen_van": "tu\u1ea7n tr\u01b0\u1edbc"},
          "ng\u00e0y 3 th\u00e1ng 4")
_ask_back("gan_day + day value", "l\u1ed7i ng\u00e0y 3, 3 ng\u00e0y v\u1eeba qua",
          {"kieu": "gan_day", "nguyen_van": "3 ng\u00e0y v\u1eeba qua", "so_nguyen_van": "3 ng\u00e0y",
           "don_vi": "ngay", "ngay_nguyen_van": "ng\u00e0y 3"}, "3 ng\u00e0y v\u1eeba qua")
_ask_back("khoang + hour value", "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb tu\u1ea7n tr\u01b0\u1edbc \u0111\u1ebfn tu\u1ea7n n\u00e0y 8 gi\u1edd",
          {"kieu": "khoang", "nguyen_van": "t\u1eeb tu\u1ea7n tr\u01b0\u1edbc \u0111\u1ebfn tu\u1ea7n n\u00e0y",
           "tu_nguyen_van": "tu\u1ea7n tr\u01b0\u1edbc", "den_nguyen_van": "tu\u1ea7n n\u00e0y",
           "gio_bat_dau_nguyen_van": "8 gi\u1edd"}, "t\u1eeb tu\u1ea7n tr\u01b0\u1edbc \u0111\u1ebfn tu\u1ea7n n\u00e0y", "san_luong")
_ask_back("tu_moc_den_nay + endpoint value", "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb th\u00e1ng tr\u01b0\u1edbc t\u1edbi nay",
          {"kieu": "tu_moc_den_nay", "nguyen_van": "t\u1eeb th\u00e1ng tr\u01b0\u1edbc t\u1edbi nay",
           "tu_nguyen_van": "th\u00e1ng tr\u01b0\u1edbc"}, "t\u1eeb th\u00e1ng tr\u01b0\u1edbc t\u1edbi nay", "san_luong")
# GS E818: one-digit stray values anchor as their own digit token.
_ask_back("vi ky_lich + ngay/thang 1 chu so", "l\u1ed7i ng\u00e0y 8/3 th\u00e1ng tr\u01b0\u1edbc",
          {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "8", "thang_nguyen_van": "3"}, "th\u00e1ng tr\u01b0\u1edbc")
_ask_back("en last month + day 8", "defects on March 8 last month",
          {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "8"}, "last month")
_ask_back("ko last month + day 8", "\uc9c0\ub09c\ub2ec 3\uc6d4 8\uc77c \ubd88\ub7c9",
          {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "8"}, "\uc9c0\ub09c\ub2ec")
_ask_back("ko last month + day 8-il", "\uc9c0\ub09c\ub2ec 3\uc6d4 8\uc77c \ubd88\ub7c9",
          {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "8\uc77c"}, "\uc9c0\ub09c\ub2ec")
# One-digit value with no own digit token in the question: invented, dropped.
_adapter, _kiem, _out = _chain("l\u1ed7i th\u00e1ng tr\u01b0\u1edbc",
                               {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
                                "vi_tri": "truoc", "ngay_nguyen_van": "8"})
check("fab vi last month + invented day 8: adapter keeps ky_lich", _adapter.get("kieu") == "ky_lich", str(_adapter))
check("fab vi last month + invented day 8: kiem keeps ky_lich", _kiem.get("kieu") == "ky_lich", str(_kiem))
check("fab vi last month + invented day 8: plan whole month, no ask-back",
      (_out.get("time_result") or {}).get("hoi_lai") is None
      and (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out))
_adapter, _kiem, _out = _chain("l\u1ed7i ng\u00e0y 18/3 th\u00e1ng tr\u01b0\u1edbc",
                               {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
                                "vi_tri": "truoc", "ngay_nguyen_van": "8"})
check("fab vi 18/3 + day 8 stuck to 1: adapter keeps ky_lich", _adapter.get("kieu") == "ky_lich", str(_adapter))
check("fab vi 18/3 + day 8 stuck to 1: kiem keeps ky_lich", _kiem.get("kieu") == "ky_lich", str(_kiem))
check("fab vi 18/3 + day 8 stuck to 1: plan whole month, no ask-back",
      (_out.get("time_result") or {}).get("hoi_lai") is None
      and (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out))
# GS E819: a one-digit value is NOT its own digit token when a digit
# follows it ('8' in '81'/'82'/'83' is part of a longer number), so it
# is dropped silently like V2 and the frame answers for its own period.
_adapter, _kiem, _out = _chain("l\u1ed7i ng\u00e0y 81 khu A th\u00e1ng tr\u01b0\u1edbc",
                               {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
                                "vi_tri": "truoc", "ngay_nguyen_van": "8"})
check("fab vi 81 + day 8 stuck to 1 on the right: adapter keeps ky_lich", _adapter.get("kieu") == "ky_lich", str(_adapter))
check("fab vi 81 + day 8 stuck to 1 on the right: kiem keeps ky_lich", _kiem.get("kieu") == "ky_lich", str(_kiem))
check("fab vi 81 + day 8 stuck to 1 on the right: plan whole month, no ask-back",
      (_out.get("time_result") or {}).get("hoi_lai") is None
      and (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out))
_adapter, _kiem, _out = _chain("defects in lot 82 last month",
                               {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang",
                                "vi_tri": "truoc", "ngay_nguyen_van": "8"})
check("fab en lot 82 + day 8 stuck to 2 on the right: adapter keeps ky_lich", _adapter.get("kieu") == "ky_lich", str(_adapter))
check("fab en lot 82 + day 8 stuck to 2 on the right: kiem keeps ky_lich", _kiem.get("kieu") == "ky_lich", str(_kiem))
check("fab en lot 82 + day 8 stuck to 2 on the right: plan whole month, no ask-back",
      (_out.get("time_result") or {}).get("hoi_lai") is None
      and (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out))
_adapter, _kiem, _out = _chain("\uc9c0\ub09c\ub2ec \ud638\uae30 83\uc77c \ubd88\ub7c9",
                               {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang",
                                "vi_tri": "truoc", "ngay_nguyen_van": "8"})
check("fab ko 83-il + day 8 stuck to 3 on the right: adapter keeps ky_lich", _adapter.get("kieu") == "ky_lich", str(_adapter))
check("fab ko 83-il + day 8 stuck to 3 on the right: kiem keeps ky_lich", _kiem.get("kieu") == "ky_lich", str(_kiem))
check("fab ko 83-il + day 8 stuck to 3 on the right: plan whole month, no ask-back",
      (_out.get("time_result") or {}).get("hoi_lai") is None
      and (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out))
# Control: a lone '8' anchors, so it asks back.
_ask_back("vi ky_lich + ngay 8 dung rieng", "l\u1ed7i ng\u00e0y 8 th\u00e1ng tr\u01b0\u1edbc",
          {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "8"}, "th\u00e1ng tr\u01b0\u1edbc")
# A Korean case with only the day (no month in the question), so the
# day alone must anchor: a letter-boundary mutation must turn it red.
_ask_back("ko last month + only day 8", "\uc9c0\ub09c\ub2ec 8\uc77c \ubd88\ub7c9",
          {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "8"}, "\uc9c0\ub09c\ub2ec")


# ---------------------------------------------------------------- invented values: dropped, frame answers
# (b) from test_ticket_adapter: tu_nguyen_van '3/11' is not in the question.
_adapter, _kiem, _out = _chain("s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 7 gi\u1edd t\u1edbi gi\u1edd c\u1ee7a line CA01",
                               {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 7 gi\u1edd t\u1edbi gi\u1edd",
                                "vi_tri": "nay", "bat_dau": "gio", "ket_thuc": "bay_gio",
                                "gio_bat_dau_nguyen_van": "7 gi\u1edd", "tu_nguyen_van": "3/11"}, "san_luong")
check("fab vi trong_ngay + invented tu: adapter keeps trong_ngay", _adapter.get("kieu") == "trong_ngay", str(_adapter))
check("fab vi trong_ngay + invented tu: kiem keeps trong_ngay", _kiem.get("kieu") == "trong_ngay", str(_kiem))
check("fab vi trong_ngay + invented tu: plan answers today, no ask-back",
      (_out.get("time_result") or {}).get("hoi_lai") is None
      and (_out.get("args") or {}).get("from") == "2026-11-18"
      and (_out.get("args") or {}).get("to") == "2026-11-18", str(_out))
_adapter, _kiem, _out = _chain("defects last month",
                               {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang",
                                "vi_tri": "truoc", "ngay_nguyen_van": "21"})
check("fab en last month + invented day 21: adapter keeps ky_lich", _adapter.get("kieu") == "ky_lich", str(_adapter))
check("fab en last month + invented day 21: kiem keeps ky_lich", _kiem.get("kieu") == "ky_lich", str(_kiem))
check("fab en last month + invented day 21: plan whole month, no ask-back",
      (_out.get("time_result") or {}).get("hoi_lai") is None
      and (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out))
_adapter, _kiem, _out = _chain("\uc9c0\ub09c\ub2ec",
                               {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang",
                                "vi_tri": "truoc", "ngay_nguyen_van": "21\uc77c"})
check("fab ko last month + invented day: adapter keeps ky_lich", _adapter.get("kieu") == "ky_lich", str(_adapter))
check("fab ko last month + invented day: kiem keeps ky_lich", _kiem.get("kieu") == "ky_lich", str(_kiem))
check("fab ko last month + invented day: plan whole month, no ask-back",
      (_out.get("time_result") or {}).get("hoi_lai") is None
      and (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out))


# ---------------------------------------------------------------- no question: base drop
_adapter, _kiem, _out = _chain("s\u1ea3n l\u01b0\u1ee3ng t\u1eeb \u0111\u1ea7u ca t\u1edbi nay",
                               {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ca t\u1edbi nay",
                                "vi_tri": "nay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio",
                                "tu_nguyen_van": "3/11", "den_nguyen_van": "5/11", "don_vi": "tuan"},
                               "san_luong", question=None)
_want = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ca t\u1edbi nay", "bat_dau": "dau_ca",
         "ket_thuc": "bay_gio", "ngay": {"vi_tri": "nay"}}
check("no question trong_ngay + tu/den: adapter drops stray like base", _adapter == _want, str(_adapter))
check("no question trong_ngay + tu/den: plan today",
      (_out.get("args") or {}).get("from") == "2026-11-18" and (_out.get("args") or {}).get("to") == "2026-11-18", str(_out))
_adapter, _kiem, _out = _chain("l\u1ed7i 3 ng\u00e0y qua",
                               {"kieu": "gan_day", "nguyen_van": "3 ng\u00e0y qua", "don_vi": "ngay",
                                "so_nguyen_van": "3 ng\u00e0y qua", "thang_nguyen_van": "th\u00e1ng 9"},
                               question=None)
check("no question gan_day: adapter keeps so_nguyen_van, drops thang_nguyen_van",
      _adapter.get("so_nguyen_van") == "3 ng\u00e0y qua" and "thang_nguyen_van" not in _adapter, str(_adapter))



# ---------------------------------------------------------------- edges
_adapter, _kiem, _out = _chain("l\u1ed7i ng\u00e0y 21 th\u00e1ng tr\u01b0\u1edbc",
                              {"kieu": "ky_lich", "nguyen_van": "", "don_vi": "thang",
                               "vi_tri": "truoc", "ngay_nguyen_van": "21"})
check("empty phrase: adapter bare khong_ro", _adapter == {"kieu": "khong_ro"}, str(_adapter))
# A bare khong_ro (no phrase) follows the existing drop path in kiem_khung,
# the same as a model bare verdict; this case pins only the adapter shape
# (the key is dropped when the phrase is empty), not the ask-back chain.
check("empty phrase: kiem drops bare verdict as before", _kiem == {}, str(_kiem))
_adapter, _kiem, _out = _chain("l\u1ed7i th\u00e1ng tr\u01b0\u1edbc",
                              {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
                               "vi_tri": "truoc", "ngay_nguyen_van": "   "})
check("whitespace value: adapter keeps ky_lich",
      _adapter == {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang", "vi_tri": "truoc"}, str(_adapter))
check("whitespace value: plan whole month", (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out.get("args")))

# ---------------------------------------------------------------- inverses (unchanged from base)
_adapter, _kiem, _out = _chain("s\u1ea3n l\u01b0\u1ee3ng t\u1eeb \u0111\u1ea7u ca t\u1edbi nay",
                              {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ca t\u1edbi nay",
                               "vi_tri": "nay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}, "san_luong")
_want = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb \u0111\u1ea7u ca t\u1edbi nay", "bat_dau": "dau_ca",
         "ket_thuc": "bay_gio", "ngay": {"vi_tri": "nay"}}
check("inv trong_ngay + vi_tri nay: adapter", _adapter == _want, str(_adapter))
check("inv trong_ngay + vi_tri nay: kiem", _kiem == _want, str(_kiem))
check("inv trong_ngay + vi_tri nay: plan today",
      (_out.get("args") or {}).get("from") == "2026-11-18" and (_out.get("args") or {}).get("to") == "2026-11-18", str(_out.get("args")))
_adapter, _kiem, _out = _chain("l\u1ed7i ca 2 th\u00e1ng tr\u01b0\u1edbc",
                              {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
                               "vi_tri": "truoc", "ca_nguyen_van": "ca 2"})
_want = {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang", "vi_tri": "truoc"}
check("inv ky_lich + ca value: adapter drops ca, keeps ky_lich", _adapter == _want, str(_adapter))
check("inv ky_lich + ca value: kiem", _kiem == _want, str(_kiem))
check("inv ky_lich + ca value: plan whole month", (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-10-31", str(_out.get("args")))
_adapter, _kiem, _out = _chain("s\u1ea3n l\u01b0\u1ee3ng t\u1eeb \u0111\u1ea7u th\u00e1ng 9 \u0111\u1ebfn gi\u1edd",
                              {"kieu": "tu_moc_den_nay", "nguyen_van": "t\u1eeb \u0111\u1ea7u th\u00e1ng 9 \u0111\u1ebfn gi\u1edd",
                               "thang_nguyen_van": "th\u00e1ng 9"}, "san_luong")
check("inv tu_moc_den_nay + month value: adapter moc", _adapter.get("kieu") == "tu_moc_den_nay"
      and (_adapter.get("moc") or {}).get("kieu") == "ngay_ten", str(_adapter))
check("inv tu_moc_den_nay + month value: kiem", _kiem.get("kieu") == "tu_moc_den_nay", str(_kiem))
check("inv tu_moc_den_nay + month value: plan Sep 1 to today",
      (_out.get("args") or {}).get("from") == "2026-09-01" and (_out.get("args") or {}).get("to") == "2026-11-18", str(_out.get("args")))
_adapter, _kiem, _out = _chain("s\u1ea3n l\u01b0\u1ee3ng t\u1eeb th\u00e1ng tr\u01b0\u1edbc \u0111\u1ebfn th\u00e1ng n\u00e0y",
                              {"kieu": "khoang", "nguyen_van": "t\u1eeb th\u00e1ng tr\u01b0\u1edbc \u0111\u1ebfn th\u00e1ng n\u00e0y",
                               "tu_nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "den_nguyen_van": "th\u00e1ng n\u00e0y"}, "san_luong")
check("inv khoang tu/den: adapter", _adapter.get("kieu") == "khoang"
      and (_adapter.get("tu") or {}).get("kieu") == "ky_lich" and (_adapter.get("tu") or {}).get("vi_tri") == "truoc"
      and (_adapter.get("den") or {}).get("kieu") == "ky_lich" and (_adapter.get("den") or {}).get("vi_tri") == "nay", str(_adapter))
check("inv khoang tu/den: plan Oct 1 to today", (_out.get("args") or {}).get("from") == "2026-10-01"
      and (_out.get("args") or {}).get("to") == "2026-11-18", str(_out.get("args")))

# ---------------------------------------------------------------- pin: the real tool_selector path
# goi_tool_select:3456 passes question=user_input to to_legacy_obj. A fake
# LLM returns the ticket; the question is the user's own sentence. Stray
# day/month present in the question -> khung khong_ro; a day the model
# invents (absent from the question) -> dropped silently, ky_lich kept.
import asyncio  # noqa: E402
import json as _json  # noqa: E402

from app.ai import groq_keys as _gk  # noqa: E402


def _fake_llm_ticket(tg, tool="loi"):
    body = _json.dumps(_ticket(tg, tool))

    async def _fake_chat(payload, timeout=None):
        return {"choices": [{"message": {"content": body}, "finish_reason": "stop"}]}

    return _fake_chat


def _via_selector(cau, tg, tool="loi"):
    _orig = (_gk.has_keys, _gk.chat_async)
    _gk.has_keys = lambda: True
    _gk.chat_async = _fake_llm_ticket(tg, tool)
    try:
        return asyncio.run(ts.goi_tool_select(cau, {"factory_code": "FAC01", "history": []}))
    finally:
        _gk.has_keys, _gk.chat_async = _orig


def _selector_kieu(out):
    kh = (out or {}).get("khung") or {}
    return (kh.get("thoi_gian") or {}).get("kieu")


_pin_out = _via_selector("l\u1ed7i ng\u00e0y 21 th\u00e1ng 10 th\u00e1ng tr\u01b0\u1edbc",
                        {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
                         "vi_tri": "truoc", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"})
check("pin selector stray day/month in question -> khung khong_ro",
      _selector_kieu(_pin_out) == "khong_ro" and _pin_out.get("loi") is None, str(_pin_out.get("khung")))
_pin_out = _via_selector("l\u1ed7i th\u00e1ng tr\u01b0\u1edbc",
                        {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
                         "vi_tri": "truoc", "ngay_nguyen_van": "21"})
check("pin selector invented day not in question -> khung ky_lich",
      _selector_kieu(_pin_out) == "ky_lich" and _pin_out.get("loi") is None, str(_pin_out.get("khung")))


# ---------------------------------------------------------------- mutations
_real_stray = ta._stray_value_field
ta._stray_value_field = lambda *a, **k: None
try:
    _m_adapter = (ta.to_legacy_obj(copy.deepcopy(_ticket(
        {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
         "vi_tri": "truoc", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"})), question="l\u1ed7i ng\u00e0y 21 th\u00e1ng tr\u01b0\u1edbc").get("khung") or {}).get("thoi_gian")
    check("M1 no stray check: case goes ky_lich again", (_m_adapter or {}).get("kieu") == "ky_lich", str(_m_adapter))
finally:
    ta._stray_value_field = _real_stray
_real_fields = ta._VALUE_FIELDS
ta._VALUE_FIELDS = _real_fields + ("so_nguyen_van", "ca_nguyen_van")
try:
    _m_adapter = (ta.to_legacy_obj(copy.deepcopy(_ticket(
        {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
         "vi_tri": "truoc", "ca_nguyen_van": "ca 2"})), question="l\u1ed7i ca 2 th\u00e1ng tr\u01b0\u1edbc").get("khung") or {}).get("thoi_gian")
    check("M2 silent fields in value list: inverse goes khong_ro", (_m_adapter or {}).get("kieu") == "khong_ro", str(_m_adapter))
finally:
    ta._VALUE_FIELDS = _real_fields
# M3: drop question at the tool_selector call (goi_tool_select:3456) by
# wrapping to_legacy_obj so question is always None. The pin case must go
# red: exactly 1 SAI (khung stays ky_lich instead of khong_ro).
_pin_tg = {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng tr\u01b0\u1edbc", "don_vi": "thang",
           "vi_tri": "truoc", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}
_pin_cau = "l\u1ed7i ng\u00e0y 21 th\u00e1ng 10 th\u00e1ng tr\u01b0\u1edbc"
_real_legacy = ta.to_legacy_obj


def _no_question(obj, tools_doc=None, ontology_doc=None, question=None, **k):
    return _real_legacy(obj, tools_doc=tools_doc, ontology_doc=ontology_doc, question=None, **k)


ta.to_legacy_obj = _no_question
try:
    _m_out = _via_selector(_pin_cau, _pin_tg)
    _m_sai = 0 if _selector_kieu(_m_out) == "khong_ro" else 1
    check("M3 question dropped at tool_selector: pin case goes red (1 SAI)", _m_sai == 1, str(_m_out.get("khung")))
finally:
    ta.to_legacy_obj = _real_legacy
# M4: drop _la_chuoi_con, scoped to the adapter conversion where it gates
# the E619 stray check (kiem_khung's own anchor uses belong to E721).
# The pin case must go red: exactly 1 SAI.
_real_lcc = hc._la_chuoi_con
hc._la_chuoi_con = lambda *a, **k: None
try:
    _m_leg = ta.to_legacy_obj(copy.deepcopy(_ticket(_pin_tg, "loi")), question=_pin_cau)
    _m_adapter = (_m_leg.get("khung") or {}).get("thoi_gian") or {}
    _m_sai = 0 if _m_adapter.get("kieu") == "khong_ro" else 1
    check("M4 _la_chuoi_con dropped: pin case goes red (1 SAI)", _m_sai == 1, str(_m_adapter))
finally:
    hc._la_chuoi_con = _real_lcc

print("DAT — 0 loi / %d ca" % OK if BAD == 0 else "HONG — %d loi / %d ca" % (BAD, OK + BAD))
sys.exit(1 if BAD else 0)

