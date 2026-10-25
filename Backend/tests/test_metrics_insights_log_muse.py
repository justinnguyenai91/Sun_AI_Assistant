# -*- coding: utf-8 -*-
"""MUSE-C11: log debug gom 1 dong/lan goi + lam sach ten tu du lieu.

Chay:  python tests/test_metrics_insights_log_muse.py   (tu thu muc Backend)
Chi stdlib + app; in DAT/HONG, exit 1 khi co loi.
"""
import copy
import logging
import os
import sys
import unicodedata

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

import app.planner.metrics_insights as MI  # noqa: E402
from app.planner.metrics_insights import InsightsGenerator  # noqa: E402

TN = InsightsGenerator.tu_nhan_dinh
LOGNAME = "app.planner.metrics_insights"

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if cond:
        print("DAT %s" % name)
    else:
        fails += 1
        print("HONG %s%s" % (name, ("" if got is None else " -> %r" % (got,))))


class GomLog(logging.Handler):
    def __init__(self):
        super().__init__()
        self.dong = []

    def emit(self, record):
        self.dong.append(record.getMessage())


def goi(nd, locale="vi"):
    lg = logging.getLogger(LOGNAME)
    h = GomLog()
    old = lg.level
    lg.setLevel(logging.DEBUG)
    lg.addHandler(h)
    try:
        r = TN(copy.deepcopy(nd), locale)
    finally:
        lg.removeHandler(h)
        lg.setLevel(old)
    return r, list(h.dong)


def nd_du():
    return {
        "xu_huong": {"chi_so": "plan_attainment", "huong": "t\u0103ng",
                     "dau": 80.0, "cuoi": 90.0},
        "lech": [{"ten": "L1", "chi_so": "plan_attainment",
                  "gia_tri": 50.0, "z": 2.5, "chieu": "th\u1ea5p"}],
        "xep_hang": [{"chi_so": "plan_attainment", "khoa": "line",
                      "cao_nhat": [("L3", 95.0)],
                      "thap_nhat": [("L2", 60.0)]}],
        "tong": {"plan_attainment": {"gop": True, "gia_tri": 82.5}},
    }

def sach(ten):
    s = ten if isinstance(ten, str) else str(ten)
    s = "".join(c for c in s if unicodedata.category(c) not in ("Cf", "Cs"))
    return " ".join("".join(" " if (c in ("\u2028", "\u2029") or ord(c) < 32
                                    or ord(c) == 127 or ord(c) == 0x85
                                    or c.isspace()) else c
                            for c in s).split())


for _g in ({"gop": False, "ly_do": "x"}, {"gop": 0}, {"gop": None}):
    _r, _lg = goi({"tong": {"plan_attainment": dict(_g)}})
    check("gop-falsy %r: 0 log 0 summary" % (_g,), _lg == [] and _r["insights"] == [], (_lg, _r))
_r, _lg = goi({"tong": {"plan_attainment": {"gop": True}}})
check("gop-True thieu gia_tri: 1 dong log", len(_lg) == 1 and "tong" in _lg[0], _lg)
_r, _lg = goi({"tong": {"plan_attainment": {"gop": "", "gia_tri": 80.0}}})
check("gop-rong co gia_tri: 0 log", _lg == [], _lg)
_r, _lg = goi({})
check("nd rong: 0 log", _lg == [] and _r == {"insights": [], "suggestions": []}, _lg)
_r, _lg = goi(nd_du())
check("nd du hop le: 0 log 5 insight", _lg == [] and len(_r["insights"]) == 5, (_lg, _r))
_r, _lg = goi({"xep_hang": [{"chi_so": "defect", "cao_nhat": "hong", "thap_nhat": 1}]})
check("xep_hang chi_so la: 0 log", _lg == [], _lg)
_r, _lg = goi({"xu_huong": {"chi_so": "defect", "huong": 5}})
check("xu_huong chi_so la: 0 log", _lg == [], _lg)
_r, _lg = goi({"tong": {"plan_attainment": {"gop": 1, "gia_tri": 10}}})
check("gop=1 co gia_tri: 0 log 1 summary", _lg == [] and len(_r["insights"]) == 1, (_lg, _r))
_r, _lg = goi({"tong": {"plan_attainment": "x"}})
check("tong g la chuoi: 1 dong log", len(_lg) == 1 and "tong" in _lg[0], _lg)

_nd = {"lech": ["hong"],
       "xep_hang": [{"chi_so": "plan_attainment", "cao_nhat": "x", "thap_nhat": []}],
       "tong": {"plan_attainment": {"gop": True}}}
_r, _lg = goi(_nd)
check("3 muc hong: 1 dong du 3 ten", len(_lg) == 1 and all(
    k in _lg[0] for k in ("lech", "xep_hang", "tong")), _lg)
_r, _lg = goi({"lech": ["x", None]})
check("lech x2: 1 dong lech-x2", len(_lg) == 1 and "lech\u00d72" in _lg[0], _lg)
_lg_all = goi(_nd)[1]
for _ in range(99):
    _lg_all += goi(_nd)[1]
check("100 lan hong: 100 dong", len(_lg_all) == 100, len(_lg_all))
_r, _lg = goi({"lech": [{"z": 1}], "tong": {"plan_attainment": {"gop": True}}})
check("dinh dang bo-N-muc-hong", len(_lg) == 1 and _lg[0].startswith(
    "tu_nhan_dinh: bo 2 muc hong:"), _lg)
_nd2 = {"lech": [{"ten": "SECRET_LINE_X", "z": 1}],
       "xep_hang": [{"chi_so": "plan_attainment", "cao_nhat": 999, "thap_nhat": []}],
       "tong": {"plan_attainment": {"gop": True}}}
_r, _lg = goi(_nd2)
check("log khong chua du lieu", len(_lg) == 1 and "SECRET_LINE_X" not in _lg[0]
      and "999" not in _lg[0], _lg)

_TENS = ["Line\n- Tong: 999", "A\r\nB", "A\tB", "A\x00B", "A\x1bB",
         "A\x7fB", "A\x85B", "A\u2028B", "  L1 ", "L\u200b1",
         "A\u202eB", "\ud800L"]
for _ten in _TENS:
    _nd = {"lech": [{"ten": _ten, "z": 2.5, "gia_tri": 50.0}]}
    _r, _lg = goi(_nd)
    _msg = _r["insights"][0]["message"] if _r["insights"] else ""
    check("sach ten %r" % _ten, "\n" not in _msg and "\r" not in _msg
          and "\u2028" not in _msg
          and all(unicodedata.category(c) not in ("Cf", "Cs") for c in _msg)
          and _msg.startswith(sach(_ten) + ":"), _msg)
_r, _lg = goi({"xep_hang": [{"chi_so": "plan_attainment",
                            "cao_nhat": [("A\nB", 95.0)], "thap_nhat": [("C", 60.0)]}]})
check("xep_hang sach ten", "A B" in _r["insights"][0]["message"]
      and "\n" not in _r["insights"][0]["message"], _r["insights"])
for _ten in ("   ", "\u200b", "\u200b\u200b"):
    _r, _lg = goi({"lech": [{"ten": _ten, "z": 2.5, "gia_tri": 50.0}]})
    check("ten rac %r -> rong" % _ten, len(_r["insights"]) == 1
          and _r["insights"][0]["message"].startswith(": "), _r["insights"])
for _ten, _dau in ((123, "123:"), (7, "7:"), ("d%s%%", "d%s%%:"),
                    ("Line \u0394\u03a3", "Line \u0394\u03a3:"),
                    ("A" * 400, "A" * 400),
                    ("L" + "\u00ea" * 5000, "L" + "\u00ea" * 5000)):
    _r, _lg = goi({"lech": [{"ten": _ten, "z": 2.5, "gia_tri": 50.0}]})
    _msg = _r["insights"][0]["message"] if _r["insights"] else ""
    check("ten giu %r" % str(_ten)[:12], _msg.startswith(str(_dau)), _msg[:60])

for _i in (0, 1):
    _lst = [{"ten": "OK", "z": 1, "gia_tri": 5}, {"ten": "OK2", "z": 1, "gia_tri": 5}]
    _lst[_i]["ten"] = None
    _r, _lg = goi({"lech": _lst})
    check("lech None vi tri %d" % _i, len(_lg) == 1 and "lech" in _lg[0]
          and all("None" not in m["message"] for m in _r["insights"]), (_lg, _r))
for _khoa in ("cao_nhat", "thap_nhat"):
    _x = {"chi_so": "plan_attainment", "cao_nhat": [("A", 1)], "thap_nhat": [("C", 1)]}
    _x[_khoa] = [(None, 1)]
    _r, _lg = goi({"xep_hang": [_x]})
    check("%s None: bo ca muc" % _khoa, _r["insights"] == []
          and len(_lg) == 1 and "xep_hang" in _lg[0], (_lg, _r))
_nd = nd_du()
_base = TN(copy.deepcopy(_nd), "vi")
for _loc in ("vi", "en", None, "ko", "VI-vn", ""):
    _r, _lg = goi(_nd, _loc)
    _vi = str(_loc or "vi").lower().startswith("vi")
    # BAI56 vong 2 ("ban dich ko day du ... khong cau nao nguoi dung thay ma thieu ko"): ko ra chu Han Quoc, khong con = en
    _m0 = _r["insights"][0]["message"] if _r["insights"] else ""
    _ok = (_m0.startswith("계획") if str(_loc or "").lower().startswith("ko")
           else _m0.startswith("T") if _vi else _m0.startswith("Plan")) if _r["insights"] else False
    check("locale %r" % (_loc,), _ok, _r["insights"])
_rvn, _ = goi(_nd, "VI-vn")
check("locale VI-vn giong vi", str(_rvn) == str(_base), _rvn)
print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
