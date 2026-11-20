# -*- coding: utf-8 -*-
"""E799 — frame-line labels (vi/en/ko) come from one triplet table.

Every entity that reaches _khung_tu_ke_hoach must open its frame line with
the bare label: no "du lieu" / "data" word, and the Korean label must hold
no Latin letters except OEE. Vietnamese / English labels are pinned
byte-identical to the base frame output (measured on base 7ec34bdc9ca9).
Korean labels are the labels the product already served for the same
entity (ontology labels.metric / labels.special .ko, verified on base).

Run: python tests/test_e799_ko_frame_labels.py (from Backend). No live
Groq / MES / Redis / DB call.
"""
import os
import re
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
appmod = NS["appmod"]

from app.planner import time_expressions as te  # noqa: E402

T = te.today_vn()
Y = (T - timedelta(days=1)).isoformat()

# Rendered label (after dong_khung capitalises the first character), per
# entity and locale (vi, en, ko). Korean written with \u escapes.
EXPECTED = {
    "production": ("Sản lượng", "Production", "\uc0dd\uc0b0\ub7c9"),
    "oee": ("OEE", "OEE", "OEE"),
    "serial_count": ("Số serial", "Serial count", "\uc2dc\ub9ac\uc5bc \uc218"),
    "trace": ("Truy vết", "Trace", "\ucd94\uc801"),
    "loss_time": ("Loss time (thời gian dừng máy)", "Downtime (loss time)",
                  "\uc124\ube44 \uc815\uc9c0 \uc2dc\uac04"),
    "defect": ("Lỗi", "Defects", "\ud488\uc9c8 \ubd88\ub7c9"),
    "maintenance": ("Lượt bảo trì", "Maintenance records", "\ubcf4\uc804"),
    "inspection": ("Phiếu kiểm tra chất lượng", "Inspection records",
                   "\ud488\uc9c8 \uac80\uc0ac"),
    "goods_receipt": ("Phiếu nhập kho", "Goods receipts", "\uc785\uace0"),
    "goods_issue": ("Phiếu xuất kho", "Goods issues", "\ucd9c\uace0"),
}
LOCALES = ("vi", "en", "ko")
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


for _ent, _labels in EXPECTED.items():
    for _i, _loc in enumerate(LOCALES):
        _kh = appmod._khung_tu_ke_hoach(
            {"entity": _ent, "filters": {"factoryCode": "TMS", "from": Y, "to": Y}}, _loc)
        _head = _kh.split(" · ")[0] if isinstance(_kh, str) else ""
        check("E799 %s %s mo bang nhan tran" % (_ent, _loc),
              _head == "**%s**" % _labels[_i], _kh)
        check("E799 %s %s nhan khong co 'du lieu'/'data'" % (_ent, _loc),
              "dữ liệu" not in _head.lower() and "data" not in _head.lower(), _kh)
        if _loc == "ko":
            _plain = _head.strip("*")
            check("E799 %s ko khong co chu Latin ngoai OEE" % _ent,
                  _plain == "OEE" or not re.search(r"[A-Za-z]", _plain), _kh)

_kh = appmod._khung_tu_ke_hoach(
    {"entity": "khong_co", "filters": {"factoryCode": "TMS", "from": Y, "to": Y}}, "ko")
check("E799 thuc the la -> khung khong nhan, khong vo",
      isinstance(_kh, str) and _kh.startswith("TMS · "), _kh)
check("E799 ke hoach rac khong vo", isinstance(appmod._khung_tu_ke_hoach("x", "vi"), str))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
