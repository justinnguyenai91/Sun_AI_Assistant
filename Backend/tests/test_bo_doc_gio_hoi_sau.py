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

print("%s — %d loi / %d ca" % ("DAT" if not fails else "CO LOI", fails, total))
sys.exit(1 if fails else 0)
