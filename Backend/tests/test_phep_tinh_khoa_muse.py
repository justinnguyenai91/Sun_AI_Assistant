# -*- coding: utf-8 -*-
"""MUSE-C9 - phep_tinh: bo khoa ky thuat tho khoi nhan/cach tinh/ghi chu/ly do."""
import os
import re
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.ai import phep_tinh as P
from app.response_blocks import column_label, _LABELS_VI, _LABELS_EN
fails = 0
total = 0
def check(name, cond):
    global fails, total
    total += 1
    print(("DAT " if cond else "HONG ") + name)
    if not cond:
        fails += 1
def T(spec, rows, lang="vi", **kw):
    return P.tinh(spec, rows, lang=lang, **kw)
def kt(kq):
    return (kq or {}).get("khong_tinh_duoc") or "" if isinstance(kq, dict) else ""
def gc(kq):
    return " ".join((kq or {}).get("ghi_chu") or []) if isinstance(kq, dict) else ""
def nhans(kq):
    return " | ".join(k.get("nhan", "") for k in ((kq or {}).get("ket_qua") or []))
def ct(kq):
    return (kq or {}).get("cong_thuc") or ""
ROWS = [{"totalActualQty": 100, "totalPlanQty": 120, "totalDefectQty": 5, "lineCode": "L1"},
        {"totalActualQty": 200, "totalPlanQty": 180, "totalDefectQty": 7, "lineCode": "L2"}]
KY = [{"month": "2026-07", "totalActualQty": 100}, {"month": "2026-08", "totalActualQty": 150}]
VI = _LABELS_VI
EN = _LABELS_EN
KEYS = ["totalActualQty", "actualQty", "actual_qty", "totalPlanQty", "planQty", "plan_qty",
        "totalDefectQty", "defectQty", "defect_count", "defect_qty", "lineCode", "month",
        "work_minutes", "loss_minutes", "operating_minutes", "ideal_minutes"]
r = T({"loai": "tong", "cot": "totalActualQty"}, ROWS, "vi")
check("01 tong-vi nhan", VI["totalActualQty"] in nhans(r) and "totalActualQty" not in nhans(r))
r = T({"loai": "tong", "cot": "totalActualQty"}, ROWS, "en")
check("02 tong-en nhan", EN["totalActualQty"] in nhans(r) and "totalActualQty" not in nhans(r))
r = T({"loai": "trung_binh", "cot": "totalActualQty"}, ROWS, "vi")
check("03 tb-vi nhan", VI["totalActualQty"] in nhans(r) and "totalActualQty" not in nhans(r))
r = T({"loai": "trung_binh", "cot": "totalActualQty"}, ROWS, "en")
check("04 tb-en nhan", EN["totalActualQty"] in nhans(r) and "totalActualQty" not in nhans(r))
r = T({"loai": "chenh_lech", "cot": "totalActualQty"}, ROWS, "en")
check("05 chenh-en nhan", EN["totalActualQty"] in nhans(r) and "totalActualQty" not in nhans(r))
r = T({"loai": "chenh_ky"}, KY, "vi")
check("06 chenhky-vi nhan", VI["totalActualQty"] in nhans(r) and "totalActualQty" not in nhans(r))
r = T({"loai": "chenh_ky"}, KY, "en")
check("07 chenhky-en nhan", EN["totalActualQty"] in nhans(r) and "totalActualQty" not in nhans(r))
r = T({"loai": "dem", "cot": "lineCode"}, ROWS, "vi")
check("08 dem-vi nhan", VI["lineCode"] in nhans(r) and "lineCode" not in nhans(r))
r = T({"loai": "tong", "cot": "totalActualQty"}, ROWS, "vi")
check("09 tong-vi ct", VI["totalActualQty"] in ct(r) and "totalActualQty" not in ct(r))
r = T({"loai": "trung_binh", "cot": "totalActualQty"}, ROWS, "vi")
check("10 tb-vi ct", VI["totalActualQty"] in ct(r) and "totalActualQty" not in ct(r))
r = T({"loai": "ty_trong", "cot": "totalActualQty"}, ROWS, "vi")
check("11 tytrong-vi ct", VI["totalActualQty"] in ct(r) and "totalActualQty" not in ct(r))
r = T({"loai": "tren_1000"}, ROWS, "vi")
check("12 tren-vi ct", VI["totalDefectQty"] in ct(r) and VI["totalActualQty"] in ct(r)
      and "totalDefectQty" not in ct(r) and "totalActualQty" not in ct(r))
r = T({"loai": "chenh_lech", "cot": "totalActualQty"}, ROWS, "vi")
check("13 chenh-vi ct", VI["totalActualQty"] in ct(r) and "totalActualQty" not in ct(r))
r = T({"loai": "chenh_ky"}, KY, "vi")
check("14 chenhky-vi ct", VI["totalActualQty"] in ct(r) and "totalActualQty" not in ct(r))
r = T({"loai": "dem", "cot": "lineCode"}, ROWS, "vi")
check("15 dem-vi ct", VI["lineCode"] in ct(r) and "lineCode" not in ct(r))
r = T({"loai": "dem", "cot": "lineCode"}, ROWS, "en")
check("16 dem-en distinct", ct(r).startswith("distinct count(") and EN["lineCode"] in ct(r)
      and "lineCode" not in ct(r))
r = T({"loai": "dem"}, ROWS, "en")
check("17 dem-en rowcount", ct(r) == "row count")
r = T({"loai": "dem"}, ROWS, "vi")
check("18 dem-vi demdong", ct(r) == "\u0111\u1ebfm d\u00f2ng")
r = T({"loai": "trung_binh", "cot": "plan_attainment_percent"},
      [{"plan_attainment_percent": 80}, {"plan_attainment_percent": 90}], "en")
check("19 tbgop-en cachgop", "\u03a3t\u1eed" not in ct(r) and "m\u1ed7i ph\u1ea7n" not in ct(r))
rows_x = [{"totalActualQty": "x", "totalDefectQty": 5, "lineCode": "L1"},
          {"totalActualQty": 10, "totalDefectQty": 1, "lineCode": "L2"}]
r = T({"loai": "tren_1000"}, rows_x, "vi")
check("20 tren-vi ghichu", VI["totalActualQty"] in gc(r) and "totalActualQty" not in gc(r)
      and "'x'" in gc(r))
r = T({"loai": "tren_1000"}, rows_x, "en")
check("21 tren-en ghichu", EN["totalActualQty"] in gc(r) and "totalActualQty" not in gc(r))
r = T({"loai": "trung_binh", "cot": "plan_attainment_percent"},
      [{"plan_attainment_percent": 80}, {"plan_attainment_percent": 90}], "vi")
check("22 gop-vi cot-nhan giu so", VI["totalActualQty"] in kt(r) and "totalActualQty" not in kt(r)
      and "d\u00f2ng 1" in kt(r))
check("23 lydo-gop rac", P._ly_do_gop(None, "vi") is None and P._ly_do_gop(5, "vi") == 5
      and P._ly_do_gop("", "vi") == "")
check("24 lydo-gop giu so", "2" in P._ly_do_gop("d\u00f2ng 2 thi\u1ebfu c\u1ed9t totalActualQty/actualQty", "vi"))
check("24b lydo-gop doi khoa", "totalActualQty" not in P._ly_do_gop("d\u00f2ng 2 thi\u1ebfu c\u1ed9t totalActualQty", "vi")
      and VI["totalActualQty"] in P._ly_do_gop("d\u00f2ng 2 thi\u1ebfu c\u1ed9t totalActualQty", "vi"))
check("24c doc-cot giu so dong", "1" in T({"loai": "tong", "cot": "totalActualQty"},
      [{"totalActualQty": None, "lineCode": "L1"}], "vi")["khong_tinh_duoc"])
r = T({"loai": "tong", "cot": "totalActualQty"}, [{"x": 1}], "vi")
check("25 spec-vi nhan", VI["totalActualQty"] in kt(r) and "totalActualQty" not in kt(r))
r = T({"loai": "tong", "cot": "totalActualQty"}, [{"x": 1}], "en")
check("26 spec-en nhan", EN["totalActualQty"] in kt(r) and "totalActualQty" not in kt(r))
_soc, _ly = P.kiem_spec({"loai": "tong", "cot": "totalActualQty"}, {"x"})
check("27 kiem_spec giu khoa", _soc is None and "totalActualQty" in _ly)
check("27b kiem_spec khong nhan moi", VI["totalActualQty"] not in _ly)
check("28 lydospec-rac", P._ly_do_spec(None, "vi") is None and P._ly_do_spec(7, "en") == 7)
for _loai, _spec in [("tong", {"loai": "tong", "cot": "totalActualQty"}),
                     ("trung_binh", {"loai": "trung_binh", "cot": "totalActualQty"}),
                     ("ty_trong", {"loai": "ty_trong", "cot": "totalActualQty"}),
                     ("tren_1000", {"loai": "tren_1000"}),
                     ("ppm", {"loai": "ppm"}),
                     ("chenh_lech", {"loai": "chenh_lech", "cot": "totalActualQty"}),
                     ("chenh_ky", {"loai": "chenh_ky"}),
                     ("dem", {"loai": "dem", "cot": "lineCode"})]:
    _rows = KY if _loai == "chenh_ky" else ROWS
    for _lg in ("vi", "en"):
        _kq = T(_spec, _rows, _lg)
        _khoi = P.khoi_van_ban(_kq, _lg)
        _con = [k for k in KEYS + [_spec.get("cot") or ""]
                if k and re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(k), _khoi)]
        check("29 khoi-%s-%s sach" % (_loai, _lg), not _con)
check("30 ds_nhan trung", P._ds_nhan(["totalActualQty", "actualQty", "month"], "vi") == VI["totalActualQty"] + ", " + VI["month"])
check("31 vanban-rac", P._van_ban_nhan(None, "vi") is None and P._van_ban_nhan(3, "en") == 3)
check("32 tong-en total", T({"loai": "tong", "cot": "totalActualQty"}, ROWS, "en")["ket_qua"][0]["nhan"].startswith("total"))
print("TONG %d ca" % total)
sys.exit(1 if fails else 0)
