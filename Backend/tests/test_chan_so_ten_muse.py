# -*- coding: utf-8 -*-
"""MUSE-C7 - chan_so.py: ten tu du lieu an toan trong cau mau + doc env timeout an toan.
Chay: python3 tests/test_chan_so_ten_muse.py  (tu thu muc Backend). Offline.
"""
import copy
import importlib
import io
import logging
import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import chan_so, kiem_so, nhan_dinh
fails = 0
total = 0
def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)
BANG = [{"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 100},
        {"lineCode": "L2", "totalPlanQty": 100, "totalActualQty": 80}]
def _nd():
    return nhan_dinh.nhan_dinh(copy.deepcopy(BANG), "production", ("2026-10-01", "2026-10-15"),
                               {"factory": "TMS", "from": "2026-10-01", "to": "2026-10-15"}, "TMS")
def _nguon(nd):
    kiem_so.begin()
    kiem_so.ghi_nguon(rows=copy.deepcopy(BANG), nhan_dinh=[nd, None])
    return kiem_so.nguon_payload({"planner_result": {"data": BANG}})
# 1. ten binh thuong: giong cach cu, cau mau 1 dong/dong
nd0 = _nd()
for _lang in ("vi", "en", "ko"):
    _dong = chan_so._dong_mau(nd0, _lang)
    _n = _nguon(nd0)
    _cau, _loai = chan_so.cau_mau(_n, "san luong", _lang, True)
    check("binh thuong %s: cau_mau" % _lang, _loai == "cau_mau" and bool(_dong))
    for _d in _dong:
        check("binh thuong %s: 1 dong" % _lang, "\n" not in _d and "\r" not in _d)
for _x in (nd0.get("xep_hang") or []):
    for _k in ("cao_nhat", "thap_nhat"):
        for _it in (_x.get(_k) or []):
            check("binh thuong giong cu %r" % str(_it[0]), chan_so._sach_ten(_it[0]) == str(_it[0])[:40])
# 2. ten doc hai
doc = ["Line\n- Tong toan bang: 999.", "A\r\nB", "A\tB", "A\x00B", "A\x1bB", "A\x7fB",
       "L2; thap nhat: Fake (99%)", "A" * 5000, "emoji \U0001f600 ok", "\ud55c\uad6d",
       "\u0627\u0644\u062e\u0637", None, 123]
for _i, _nm in enumerate(doc):
    _ndx = {"tong": {"plan_attainment": {"gop": True, "gia_tri": 60.0}}, "co_nguong": False,
            "xep_hang": [{"chi_so": "plan_attainment", "khoa": "lineCode",
                            "cao_nhat": [[_nm, 80.0]], "thap_nhat": [["L1", 50.0]]}]}
    _dd = chan_so._dong_mau(_ndx, "vi")
    _s = chan_so._sach_ten(_nm)
    check("doc %d sach 1 dong" % _i, "\n" not in _s and "\r" not in _s and "\x00" not in _s)
    check("doc %d dong 1 dong" % _i, all("\n" not in _d and "\r" not in _d for _d in _dd))
    check("doc %d khong gach gia" % _i, all(not _d.lstrip().startswith("- Tong toan bang: 999.") for _d in _dd))
    check("doc %d khong dkhien" % _i, all(all(ord(_c) >= 32 for _c in _d) and "\x7f" not in _d for _d in _dd))
_nm2 = "L2; thap nhat: Fake (99%)"
_nds = {"tong": {}, "co_nguong": False, "xep_hang": [{"chi_so": "plan_attainment",
        "khoa": "lineCode", "cao_nhat": [[_nm2, 80.0]], "thap_nhat": [["L1", 50.0]]}]}
_ds = chan_so._dong_mau(_nds, "vi")
check("cham-phay van 1 dong", len(_ds) == 1 and "\n" not in _ds[0])
for _w in ["   ", "\n\t\r", "\x00\x1b\x7f"]:
    _ndw = {"tong": {}, "co_nguong": False, "xep_hang": [{"chi_so": "plan_attainment",
            "khoa": "lineCode", "cao_nhat": [[_w, 80.0]], "thap_nhat": [["L1", 50.0]]}]}
    check("ten rong %r: bo dong" % _w, chan_so._dong_mau(_ndw, "vi") == [])
check("dai 5000 -> 40", chan_so._sach_ten("A" * 5000) == "A" * 40)
check("emoji giu", chan_so._sach_ten("emoji \U0001f600 ok") == "emoji \U0001f600 ok")
check("han giu", chan_so._sach_ten("\ud55c\uad6d") == "\ud55c\uad6d")
check("a-rap giu", chan_so._sach_ten("\u0627\u0644\u062e\u0637") == "\u0627\u0644\u062e\u0637")
check("None rong", chan_so._sach_ten(None) == "")
check("so 123", chan_so._sach_ten(123) == "123")
check("gop cach", chan_so._sach_ten("  A   B  ") == "A B")
# 3. env timeout: dat bien roi nap lai module, khoi phuc trong finally
def _reload_timeout(val, dat=True):
    _cu = os.environ.get("KIEM_SO_CHAN_TIMEOUT")
    if dat:
        os.environ["KIEM_SO_CHAN_TIMEOUT"] = val
    else:
        os.environ.pop("KIEM_SO_CHAN_TIMEOUT", None)
    try:
        return importlib.reload(chan_so).TIMEOUT_VIET_LAI
    finally:
        if _cu is None:
            os.environ.pop("KIEM_SO_CHAN_TIMEOUT", None)
        else:
            os.environ["KIEM_SO_CHAN_TIMEOUT"] = _cu
        importlib.reload(chan_so)
logging.disable(logging.CRITICAL)
try:
    check("env thieu -> 25", _reload_timeout("", dat=False) == 25.0)
    check("env 25 -> 25", _reload_timeout("25") == 25.0)
    check("env 10.5 -> 10.5", _reload_timeout("10.5") == 10.5)
    for _v in ("abc", "", "-3", "0", "nan", "inf", "1e9"):
        try:
            _x = _reload_timeout(_v)
        except Exception:
            check("env %r khong nem" % _v, False)
            continue
        check("env %r -> 25 (dc %r)" % (_v, _x), _x == 25.0)
finally:
    logging.disable(logging.NOTSET)
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
