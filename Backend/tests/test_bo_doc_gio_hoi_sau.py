# -*- coding: utf-8 -*-
"""KHOAN-BO-DOC-GIO-HOI-SAU-SUA-V2 — bo doc cau tho lay ky/gio hoi sau (GS E458/E459).

(a) #7 reconcile_with_text: ky trong-ky cua "gan nhat" chi tu time_result["latest_within"]
    do doi_moc dat; khong co latest_within -> latest thuong, khong doc cau.
(b) #8 hoi_sau_plan + #9 _llm_hoi_sau_plan: ky tu khung.thoi_gian cua luot qua doi_moc;
    khung khong ky -> ky ngu canh; khong co ca hai -> khong tu bia ky.
(c) #4 _names_data / _khac_ngu_canh da xoa: import khong co ten, grep san pham 0 tham chieu.

Chay:  python tests/test_bo_doc_gio_hoi_sau.py   (tu thu muc Backend). Khong goi LLM / MES.
"""
import io
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

_PINNED_NOW = datetime(2026, 10, 21, 10, 0, tzinfo=gio_vn.VN)
_real_bay_gio = gio_vn.bay_gio
_real_hom_nay = gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: _PINNED_NOW if now is None else _real_bay_gio(now)
gio_vn.hom_nay = lambda now=None: _PINNED_NOW.date() if now is None else _real_hom_nay(now)

WINDOW = ("2026-07-23", "2026-10-21")

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _rec_latest(nguyen_van, text):
    ts._thoi_gian_luot.set({"kieu": "latest_day_with_data", "nguyen_van": nguyen_van})
    ts._khung_luot.set(None)
    try:
        return ts.reconcile_with_text({"kind": "data", "tool": "san_luong", "args": {}}, text, {})
    finally:
        ts._thoi_gian_luot.set(None)
        ts._khung_luot.set(None)


# ==================================================================== (a) #7
_out = _rec_latest("kết quả kiểm tra gần nhất trong tháng 10",
                   "kết quả kiểm tra gần nhất trong tháng 10")
_a = _out.get("args") or {}
check("a1 phieu du ky -> cua so thang cat toi hom nay, latest",
      (_a.get("from"), _a.get("to")) == ("2026-10-01", "2026-10-21")
      and (_out.get("time_result") or {}).get("do_chi_tiet") == "latest_day_with_data"
      and (_out.get("time_result") or {}).get("latest_within") == "month", _out)

_out = _rec_latest("gần nhất", "kết quả kiểm tra gần nhất trong tháng 10")
_a = _out.get("args") or {}
check("a2 phieu sot ky + cau 'thang 10 gan nhat' -> latest thuong, khong doc cau",
      (_a.get("from"), _a.get("to")) == WINDOW
      and (_out.get("time_result") or {}).get("do_chi_tiet") == "latest_day_with_data"
      and (_out.get("time_result") or {}).get("latest_within") is None, _out)

# ==================================================================== (b) #8/#9
_KY_9_2026 = {"kieu": "ky_lich", "nguyen_van": "tháng 9/2026", "don_vi": "thang"}
_KY_9_2026_EN = {"kieu": "ky_lich", "nguyen_van": "September 2026", "don_vi": "thang"}
_KY_9_2026_KO = {"kieu": "ky_lich", "nguyen_van": "2026\u5e74 9\uc6d4", "don_vi": "thang"}
_KY_KHONG = {"kieu": "khong_co"}
_CTX_10 = {"last_time_from": "2026-10-01", "last_time_to": "2026-10-31"}

# #8 hoi_sau_plan: ky tu khung luot
_p = ts.hoi_sau_plan("vì sao lỗi tháng 9/2026 tăng?", {}, {"thoi_gian": _KY_9_2026})
_a = (_p or {}).get("args") or {}
check("b1 hoi_sau_plan vi khung 9/2026 -> 01..30/09/2026",
      _p is not None and (_a.get("from"), _a.get("to")) == ("2026-09-01", "2026-09-30")
      and _a.get("chi_so") == "loi", _p)
_p = ts.hoi_sau_plan("why did defects rise in September 2026?", {}, {"thoi_gian": _KY_9_2026_EN})
_a = (_p or {}).get("args") or {}
check("b2 hoi_sau_plan en khung Sep 2026 -> 01..30/09/2026",
      _p is not None and (_a.get("from"), _a.get("to")) == ("2026-09-01", "2026-09-30")
      and _a.get("chi_so") == "loi", _p)
_p = ts.hoi_sau_plan("vì sao lỗi line FC01 tăng?", _CTX_10, {"thoi_gian": _KY_KHONG})
_a = (_p or {}).get("args") or {}
check("b3 hoi_sau_plan khung khong ky + ctx -> ky ctx",
      _p is not None and (_a.get("from"), _a.get("to")) == ("2026-10-01", "2026-10-31"), _p)
_p = ts.hoi_sau_plan("vì sao lỗi line FC01 tăng?", {}, {"thoi_gian": _KY_KHONG})
_a = (_p or {}).get("args") or {}
check("b4 hoi_sau_plan khung khong ky + khong ctx -> khong tu bia ky",
      _p is not None and "from" not in _a and "to" not in _a and _a.get("line") == "FC01", _p)
check("b5 hoi_sau_plan khong khung, cau co ky -> None (khong doc cau)",
      ts.hoi_sau_plan("vì sao lỗi tháng 9/2026 tăng?", {}) is None)

# #9 _llm_hoi_sau_plan: ky tu plan.khung.thoi_gian
def _llm_plan(tg):
    return {"kind": "data", "tool": "hoi_sau", "args": {"chi_so": "loi"},
            "khung": {"thoi_gian": tg}} if tg is not None else \
        {"kind": "data", "tool": "hoi_sau", "args": {"chi_so": "loi"}}

_out = ts._llm_hoi_sau_plan(_llm_plan(_KY_9_2026), "vì sao lỗi tháng 9 năm 2026 cao", {})
_a = _out.get("args") or {}
check("b6 llm hoi_sau vi khung 9/2026 -> 01..30/09/2026",
      (_a.get("from"), _a.get("to")) == ("2026-09-01", "2026-09-30"), _a)
_out = ts._llm_hoi_sau_plan(_llm_plan(_KY_9_2026_EN), "why did defects rise in September 2026", {})
_a = _out.get("args") or {}
check("b7 llm hoi_sau en khung Sep 2026 -> 01..30/09/2026",
      (_a.get("from"), _a.get("to")) == ("2026-09-01", "2026-09-30"), _a)
_out = ts._llm_hoi_sau_plan(_llm_plan(_KY_9_2026_KO),
                            "2026\u5e74 9\uc6d4 \ubd88\ub7c9\uc774 \uc65c \ub298\uc5c8\ub098\uc694", {})
_a = _out.get("args") or {}
check("b8 llm hoi_sau ko khung 2026-09 -> 01..30/09/2026",
      (_a.get("from"), _a.get("to")) == ("2026-09-01", "2026-09-30"), _a)
try:
    ts._khung_luot.set({"thoi_gian": _KY_9_2026})
    _out = ts._llm_hoi_sau_plan(_llm_plan(None), "vì sao lỗi tháng 9 năm 2026 cao", {})
    _a = _out.get("args") or {}
    check("b9 llm hoi_sau plan khong khung, khung_luot co ky -> 01..30/09/2026",
          (_a.get("from"), _a.get("to")) == ("2026-09-01", "2026-09-30"), _a)
finally:
    ts._khung_luot.set(None)
_out = ts._llm_hoi_sau_plan(_llm_plan(_KY_KHONG), "vì sao lỗi cao vậy", _CTX_10)
_a = _out.get("args") or {}
check("b10 llm hoi_sau khung khong ky + ctx -> ky ctx",
      (_a.get("from"), _a.get("to")) == ("2026-10-01", "2026-10-31"), _a)
try:
    ts._khung_luot.set(None)
    _out = ts._llm_hoi_sau_plan(_llm_plan(None), "vì sao lỗi tháng 9 năm 2026 cao", {})
    _a = _out.get("args") or {}
    check("b11 llm hoi_sau khong khung + khong ctx, cau co ky -> khong tu bia ky",
          "from" not in _a and "to" not in _a, _a)
finally:
    ts._khung_luot.set(None)

# ==================================================================== (c) #4
check("c1 import khong co _names_data", not hasattr(ts, "_names_data"))
check("c2 import khong co _khac_ngu_canh", not hasattr(ts, "_khac_ngu_canh"))


def _grep_app(needle):
    hits = []
    _app = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    for _dp, _dn, _fn in os.walk(_app):
        for _f in _fn:
            if not _f.endswith(".py"):
                continue
            _p = os.path.join(_dp, _f)
            with open(_p, encoding="utf-8") as _fh:
                for _i, _ln in enumerate(_fh, 1):
                    if needle in _ln:
                        hits.append("%s:%d" % (_p, _i))
    return hits


# dinh_tuyen.py:45 giu chuoi ten "_names_data ha about_result" (bang E2, ngoai pham vi M1)
# nen chi dem dang goi/dinh nghia: "_names_data(" va "def _names_data".
check("c3 grep san pham 0 _names_data(", not _grep_app("_names_data("))
check("c4 grep san pham 0 def _names_data", not _grep_app("def _names_data"))
check("c5 grep san pham 0 _khac_ngu_canh", not _grep_app("_khac_ngu_canh"))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "CO LOI", fails, total))
sys.exit(1 if fails else 0)
