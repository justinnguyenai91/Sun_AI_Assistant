# -*- coding: utf-8 -*-
"""MUSE-C3 - nhan hien thi trong cau ly do phep_tinh + bi_phu_dinh mac dinh True khi loi.

Chay: python3 tests/test_phep_tinh_nhan_muse.py (tu Backend). Chi stdlib, tu in DAT/LOI.
"""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.ai import phep_tinh as P
from app.response_blocks import column_label
from app import columns as _columns
_LABELS_VI = {k: v["vi"] for k, v in _columns.NHAN.items()}  # BAI56 v5: mot bang nhan columns.NHAN (vi/en/ko)
_LABELS_EN = {k: v["en"] for k, v in _columns.NHAN.items()}
fails = 0
total = 0
def check(name, cond):
    global fails, total
    total += 1
    print(("DAT " if cond else "LOI ") + name)
    if not cond:
        fails += 1
def ld(kq):
    return (kq or {}).get("khong_tinh_duoc") or "" if isinstance(kq, dict) else ""
def gc(kq):
    return " ".join((kq or {}).get("ghi_chu") or []) if isinstance(kq, dict) else ""
VI = _LABELS_VI; EN = _LABELS_EN
L_THUCTE = VI["actualQty"]
L_KEHOACH = VI["planQty"]
L_LOI = VI["defectQty"]
L_SOLOI = VI["defect_count"]
L_TYLELOI = VI["defect_percent"]
L_SANLUONG = VI["actualQty"]
E_ACTUAL = EN["actualQty"]
r = P.tinh({"loai": "tong"}, [{"a": 1, "actualQty": 5, "actual_qty": 6}], lang="vi")
check("01 chua-ro-vi nhan+trung: %r" % ld(r), L_THUCTE in ld(r) and ld(r).count(L_THUCTE) == 1 and "actualQty" not in ld(r) and "actual_qty" not in ld(r))
r = P.tinh({"loai": "tong"}, [{"a": 1, "actualQty": 5, "actual_qty": 6}], lang="en")
check("02 chua-ro-en nhan+trung: %r" % ld(r), E_ACTUAL in ld(r) and ld(r).count(E_ACTUAL) == 1 and "actualQty" not in ld(r))
out03 = P._kq("tong", "vi")
P._chon_cot_cong([{"wip_qty": 1}], "wip_qty", "vi")
_r03, _ld03 = P._chon_cot_cong([{"wip_qty": 1}], "wip_qty", "vi")
check("03 khong-nhan giu khoa: %r" % _ld03, "wip_qty" in _ld03)
_r04, _ld04 = P._chon_cot_cong([{"wip_qty": 1}], "wip_qty", "en")
check("04 khong-nhan-en giu khoa: %r" % _ld04, "wip_qty" in _ld04)
_r05, _ld05 = P._chon_cot_cong([{"x": 1}], "actualQty", "vi")
check("05 khong-co-cot-vi: %r" % _ld05, L_THUCTE in _ld05 and "actualQty" not in _ld05)
_r06, _ld06 = P._chon_cot_cong([{"x": 1}], "actualQty", "en")
check("06 khong-co-cot-en: %r" % _ld06, E_ACTUAL in _ld06 and "actualQty" not in _ld06)
r = P.tinh({"loai": "tong", "cot": "defect_percent"}, [{"defect_percent": 1}], lang="vi")
check("07 cot-ty-le-vi: %r" % ld(r), L_TYLELOI in ld(r) and "defect_percent" not in ld(r))
r = P.tinh({"loai": "tong", "cot": "avgTactTime"}, [{"avgTactTime": 1}], lang="en")
check("08 cot-tb-san-en: %r" % ld(r), EN["avgTactTime"] in ld(r) and "avgTactTime" not in ld(r))
r = P.tinh({"loai": "tong", "cot": "lineCode"}, [{"lineCode": "L1"}], lang="vi")
check("09 khong-cong-duoc: %r" % ld(r), VI["lineCode"] in ld(r) and "lineCode" not in ld(r))
r = P.tinh({"loai": "tong", "cot": "actualQty"}, [{"actualQty": 5}, {"lineCode": "L2"}], lang="vi")
check("10 doc-cot-thieu: %r" % ld(r), L_THUCTE in ld(r) and "actualQty" not in ld(r))
r = P.tinh({"loai": "ty_trong", "cot": "actualQty"}, [{"actualQty": -1}, {"actualQty": 5}], lang="vi")
check("11 ty-trong-am: %r" % ld(r), L_THUCTE in ld(r) and "actualQty" not in ld(r))
r = P.tinh({"loai": "tren_1000"}, [{"x": 1}], lang="vi")
check("12 thieu-loi-sl: %r" % ld(r), (VI["totalDefectQty"] in ld(r)) and L_SOLOI in ld(r) and ("defect_qty" not in ld(r)) and L_SANLUONG in ld(r) and ("actualQty" not in ld(r)) and ("totalDefectQty" not in ld(r)) and ("defectCount" not in ld(r)))
r = P.tinh({"loai": "chenh_lech", "cot": "actualQty"}, [{"lineCode": "L1", "actualQty": 5}, {"lineCode": "L2", "actualQty": "x"}], lang="vi")
check("13 chenh-khong-doc: %r" % ld(r), L_THUCTE in ld(r) and "actualQty" not in ld(r))
r = P.tinh({"loai": "chenh_ky"}, [{"month": "2026-07", "loss_count": 5, "orderCount": 2}, {"month": "2026-08", "loss_count": 7, "orderCount": 3}], lang="vi")
check("14 chenh-ky-chua-ro: %r" % ld(r), VI["loss_count"] in ld(r) and VI["orderCount"] in ld(r) and "loss_count" not in ld(r) and "orderCount" not in ld(r))
r = P.tinh({"loai": "chenh_ky"}, [{"month": "2026-07", "actualQty": 5}, {"month": "2026-08", "actualQty": 7}], lang="vi")
check("15 ghi-chu-mac-dinh: %r" % gc(r), L_THUCTE in gc(r) and "actualQty" not in gc(r))
out16 = P._kq("dem", "vi")
from app.ai.phep_tinh import _dem
_dem(out16, [{"x": 1}], {"cot": "planQty"}, "vi", False)
check("16 dem-khong-cot: %r" % ld(out16), L_KEHOACH in ld(out16) and "planQty" not in ld(out16))
r = P.tinh({"loai": "con_thieu_ke_hoach"}, [{"x": 1}], lang="vi")
check("17 thieu-sl-kh: %r" % ld(r), VI["actualQty"] in ld(r) and "actualQty" not in ld(r))
check("18 nhan-co-phan-tram khong vo", (lambda _r: L_TYLELOI in _r and "defect_percent" not in _r)(ld(P.tinh({"loai": "tong", "cot": "defect_percent"}, [{"defect_percent": 1}], lang="vi"))))
check("19 _ten_cot rac khong vang", P._ten_cot(None, "vi") == "None" and P._ten_cot(5, "vi") == "5" and P._ten_cot({"a": 1}, "vi") == str({"a": 1}) and P._ten_cot(["x"], "vi") == str(["x"]) and P._ten_cot("actualQty", None) == column_label("actualQty", None) and P._ten_cot("actualQty", "xx") == column_label("actualQty", "xx") and P._ten_cot("x"*5000, "vi") == "x"*5000)
check("20 unicode giu nguyen", P._ten_cot("abc XYZ", "vi") == column_label("abc XYZ", "vi"))
import app.response_blocks as _rb
_real = _rb.column_label
def _hong(key, locale="vi"): raise RuntimeError("hong")
_rb.column_label = _hong
try:
    check("21 label-hong giu khoa", P._ten_cot("actualQty", "vi") == "actualQty")
    _r = P.tinh({"loai": "tong", "cot": "actualQty"}, [{"x": 1}], lang="vi")
    check("21b label-hong ly-do van ra: %r" % ld(_r), "actualQty" in ld(_r))
finally:
    _rb.column_label = _real
_mod = sys.modules.get("app.response_blocks")
class _Vo:
    def __getattr__(self, name): raise ImportError("hong")
sys.modules["app.response_blocks"] = _Vo()
try:
    check("22 import-hong giu khoa", P._ten_cot("actualQty", "vi") == "actualQty")
finally:
    sys.modules["app.response_blocks"] = _mod
_ok = P._cac_khop
def _vo(cau, mau): raise RuntimeError("yaml hong")
P._cac_khop = _vo
import logging as _lg
_lg.disable(_lg.CRITICAL)
try: _v = P.bi_phu_dinh("dung du bao", "tong")
finally: _lg.disable(_lg.NOTSET)
P._cac_khop = _ok
check("23 bi_phu_dinh ngoai-le True", _v is True)
check("24 bi_phu_dinh rac False", P.bi_phu_dinh(None, None) is False and P.bi_phu_dinh(123, "x") is False and P.bi_phu_dinh("", "tong") is False)
check("25 loai la False", P.bi_phu_dinh("tong san luong", "khong_co_loai") is False)
check("26 ds-rong giu cu: %r" % P._nhieu_cot([], "vi"), P._nhieu_cot([], "vi") == "")
import re as _re
_r = P.tinh({"loai": "tong"}, [{"a": 1, "actualQty": 5, "actual_qty": 6}], lang="vi")
_khoi = P.khoi_van_ban(_r, "vi")
_lab = sorted({k for k in list(_LABELS_VI) + list(_LABELS_EN) if _re.search(r"_|(?<=[a-z])[A-Z]", k)}, key=len, reverse=True)
_mau = _re.compile(r"(?<![A-Za-z0-9_])(%s)(?![A-Za-z0-9_])" % "|".join(_re.escape(k) for k in _lab))
_k = _mau.sub(lambda m: P._ten_cot(m.group(1), "vi"), _khoi)
check("27 noi-dau-cuoi: %r" % _k[:200], "actualQty" not in _k and "actual_qty" not in _k)
_KHONG = _re.compile(r"[a-z][a-z0-9]*(?:_[A-Za-z0-9]+)+")
_k2 = _KHONG.sub("cot-nay", _k)
check("27b khong cot-nay-doi", "cot-nay, cot-nay" not in _k2)
_r = P.tinh({"loai": "tong", "cot": "actualQty"}, [{"actualQty": 5}, {"lineCode": "L2"}], lang="en")
check("29 doc-cot-thieu-en: %r" % ld(_r), E_ACTUAL in ld(_r) and "actualQty" not in ld(_r))
_r = P.tinh({"loai": "ty_trong", "cot": "actualQty"}, [{"actualQty": -1}, {"actualQty": 5}], lang="en")
check("30 ty-trong-am-en: %r" % ld(_r), E_ACTUAL in ld(_r) and "actualQty" not in ld(_r))
_r = P.tinh({"loai": "chenh_lech", "cot": "actualQty"}, [{"lineCode": "L1", "actualQty": 5}, {"lineCode": "L2", "actualQty": "x"}], lang="en")
check("31 chenh-khong-doc-en: %r" % ld(_r), E_ACTUAL in ld(_r) and "actualQty" not in ld(_r))
_r = P.tinh({"loai": "chenh_ky"}, [{"month": "2026-07", "loss_count": 5, "orderCount": 2}, {"month": "2026-08", "loss_count": 7, "orderCount": 3}], lang="en")
check("32 chenh-ky-chua-ro-en: %r" % ld(_r), EN["loss_count"] in ld(_r) and "loss_count" not in ld(_r))
_r = P.tinh({"loai": "chenh_ky"}, [{"month": "2026-07", "actualQty": 5}, {"month": "2026-08", "actualQty": 7}], lang="en")
check("33 ghi-chu-mac-dinh-en: %r" % gc(_r), E_ACTUAL in gc(_r) and "actualQty" not in gc(_r))
_r = P.tinh({"loai": "tren_1000"}, [{"x": 1}], lang="en")
check("34 thieu-loi-sl-en: %r" % ld(_r), EN["defect_count"] in ld(_r) and "defect_count" not in ld(_r))
_r = P.tinh({"loai": "con_thieu_ke_hoach"}, [{"actualQty": 5}], lang="vi")
check("28 giu tu khoa cu: %r" % ld(_r), "kế hoạch" in ld(_r))
print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
