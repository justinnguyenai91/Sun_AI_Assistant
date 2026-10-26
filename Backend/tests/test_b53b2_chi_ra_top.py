# -*- coding: utf-8 -*-
"""B53b2 — chi ra top-1 tat dinh cho "line nao ... nhat?" (H03.3, H05.4, H06.3):

A. chi_ra_top.nhan_dien: chi bat khi chac (metric + chieu ro), ca am: tai sao / may / top 3 / mo ho / NBSP / 2000 ky tu.
B. chi_ra_top.tra_loi tren so that cua snapshot (chep cung vao day, khong doc snapshot):
   H03 BA00 giam 20.758 > SA01 8.406; H05 CA01 82,24%; H06 PR01 28,42%. Loi van khong nhac line khac.
C. Ca bien: hoa, plan = 0, NaN / inf / None, "1,234", rows rong, thieu thang, ky 1 thang, en, ko, khong line nao giam.
D. Dot bien: dao chieu sap xep trong _chon -> bo test phai do.
E. Moc thoi gian "T8", "T08/2026", "T8/2026", "T7 va T8"; khong bat "LT8A" / "T7 tuan nay".
F. Khoa Redis cau cho = cho_ky:<user_id>:<session>; thieu user_id -> khoa cu.
G. Qua /analyze (MES / Groq / Redis gia): cau top-1 -> chat_text tat dinh, khong goi LLM nhan xet;
   cau thuong -> van LLM; hoi tren bang cu (about_result) -> tat dinh.

Chay:  python tests/test_b53b2_chi_ra_top.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import logging
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b53b2"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53b2-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53b2:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import chi_ra_top as crt  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ============================================================================ du lieu (so that tu snapshot 06/10)
TMS_TEN = {"CA01": "CASE ASS'Y - A", "MO01": "MOTOR ASS'Y - A", "RA01": "ROTOR ASS'Y - A",
           "SA01": "STATOR ASS'Y - A", "BA00": "BASE"}
# H03: thuc te T7 / T8 theo line (prod_drop_by_line TMS 2026-07-01..08-31)
H03_T7T8 = {"CA01": (15893, 10160), "MO01": (12960, 10897), "RA01": (18557, 11684),
            "SA01": (19042, 10636), "BA00": (27534, 6776)}
# H05: ke hoach / thuc te T8 theo line (prod_by_line TMS 2026-08)
H05_T8 = {"CA01": (12354, 10160), "MO01": (13064, 10897), "RA01": (12552, 11684),
          "SA01": (10636, 10636), "BA00": (6800, 6776)}
# H06: DJVN T7 theo line
H06_T7 = {"PR01": (10766298, 3060300), "ASSB": (107353, 100341), "MAG1": (372752, 119216),
          "BA01": (137880, 133103), "ASSD": (81399, 76510), "ARME": (15279, 14865), "GL01": (34660, 17970),
          "ARMB": (30203, 29843), "FC01": (367401, 318725), "BA02": (99205, 92821), "ARMC": (79554, 78846),
          "ARMD": (56597, 56262), "SH01": (244964, 189078), "ASSC": (8212, 7348), "ASSA": (5839, 5479),
          "ARMA": (5514, 5433)}
DJVN_TEN = {"PR01": "PRESS-Line A", "ASSB": "ASS-Line B", "MAG1": "MAGNET-Line A", "BA01": "BASE-ECM",
            "ASSD": "ASS-Line D", "ARME": "ARM-Line E", "GL01": "GLINE-Line A", "ARMB": "ARM-Line B",
            "FC01": "FC-Line A", "BA02": "BASE-BL", "ARMC": "ARM-Line C", "ARMD": "ARM-Line D",
            "SH01": "SHAFT-Line A", "ASSC": "ASS-Line C", "ASSA": "ASS-Line A", "ARMA": "ARM-Line A"}
KY_H03 = ("2026-07-01", "2026-08-31")


def rows_h03(bo=()):
    out = []
    for ma, (a7, a8) in H03_T7T8.items():
        if ma in bo:
            continue
        out.append({"month": "2026-07", "lineCode": ma, "lineName": TMS_TEN[ma], "totalPlanQty": a7,
                    "totalActualQty": a7})
        out.append({"month": "2026-08", "lineCode": ma, "lineName": TMS_TEN[ma], "totalPlanQty": a8,
                    "totalActualQty": a8})
    return out


def rows_line(data, ten):
    return [{"lineCode": k, "lineName": ten.get(k), "totalPlanQty": p, "totalActualQty": a,
             "totalDefectQty": 0} for k, (p, a) in data.items()]


def chi_mot(text, top, ten):
    """Loi van nhac `top` (ma hoac ten) va KHONG nhac ma / ten (>= 4 ky tu) line nao khac."""
    t = str(text or "")
    if top not in t:
        return False
    for k, nm in ten.items():
        if k == top:
            continue
        if k in t:
            return False
        if nm and len(nm) >= 4 and nm != ten.get(top) and nm in t.replace(ten.get(top) or "\x00", ""):
            return False
    return True


# ============================================================================ A. nhan dien
def phan_a():
    nd = crt.nhan_dien
    check("A1 H03.3 -> giam desc", nd("line nào giảm nhiều nhất?") == {"kind": "line", "order": "desc", "metric": "giam"})
    check("A2 H05.4 -> dat asc", nd("line nào thấp nhất so với kế hoạch?") ==
          {"kind": "line", "order": "asc", "metric": "dat_ke_hoach"})
    check("A3 H06.3 -> dat asc", nd("line nào đạt kế hoạch thấp nhất?") ==
          {"kind": "line", "order": "asc", "metric": "dat_ke_hoach"})
    check("A4 san luong cao nhat", nd("Line nào có sản lượng cao nhất tháng 8/2026?") ==
          {"kind": "line", "order": "desc", "metric": "san_luong"})
    check("A5 giam it nhat -> asc", (nd("line nào giảm ít nhất") or {}).get("order") == "asc")
    check("A6 en lowest achievement", nd("Which line had the lowest plan achievement?") ==
          {"kind": "line", "order": "asc", "metric": "dat_ke_hoach"})
    check("A7 en biggest drop", nd("which line dropped the most?") ==
          {"kind": "line", "order": "desc", "metric": "giam"})
    check("A8 NBSP + zero-width", nd("line\xa0nào​ giảm nhiều﻿ nhất?") ==
          {"kind": "line", "order": "desc", "metric": "giam"})
    check("A9 khong dau", nd("line nao dat ke hoach thap nhat") is not None)
    check("A11 'T7-T8' trong cau van bat (ky, khong phai ma line)",
          nd("line nào giảm nhiều nhất T7-T8/2026?") is not None and nd("LINE NÀO GIẢM NHIỀU NHẤT Q3") is not None)
    check("A12 surrogate le / Cc khong lam vo", nd("line nào\ud800 giảm\x07 nhiều nhất") is not None)
    for q in ("tại sao line nào giảm nhiều nhất?", "line nào giảm nhiều nhất trong CA01 và MO01?",
              "line nào đạt kế hoạch thấp nhất, trừ PR01", "어느 라인이 가장 낮아요?", "online nào giảm nhiều nhất",
              "chuyền nào đạt kế hoạch thấp nhất?","máy nào dừng nhiều nhất?", "line nào cao nhất?",
              "line nào đạt kế hoạch thấp nhất và cao nhất?", "top 3 line nào sản lượng cao nhất",
              "những line nào đạt kế hoạch thấp nhất", "line nào tăng nhiều nhất?", "sản lượng theo line",
              "line nào lỗi nhiều nhất?", "line nào giảm so với kế hoạch nhiều nhất?", "line nào",
              "line nào đạt kế hoạch?", "", None, 123, "a" * 2000 + " line nào giảm nhiều nhất",
              "dòng nào giảm nhiều nhất", "line nào có model sản lượng cao nhất"):
        check("A10 khong bat %r" % (str(q)[:50],), nd(q) is None)


# ============================================================================ B. so dap an H03 / H05 / H06
def phan_b():
    t = crt.tra_loi(crt.nhan_dien("line nào giảm nhiều nhất?"), rows_h03(), "vi", ky=KY_H03)
    check("B1 H03 chi ra BA00 giam 20.758 (%s)" % t, t and "BA00" in t and "20.758" in t)
    check("B1 H03 khong nhac line khac (%s)" % t, chi_mot(t, "BA00", TMS_TEN))
    check("B1 H03 kem 27.534 -> 6.776, ky 07/2026 -> 08/2026", t and "27.534" in t and "6.776" in t
          and "07/2026" in t and "08/2026" in t)
    t2 = crt.tra_loi({"kind": "line", "order": "desc", "metric": "giam"}, rows_h03(bo=("BA00",)), "vi", ky=KY_H03)
    check("B2 H03 bo BA00 -> SA01 8.406 (%s)" % t2, t2 and "SA01" in t2 and "8.406" in t2
          and chi_mot(t2, "SA01", TMS_TEN))
    t3 = crt.tra_loi(crt.nhan_dien("line nào thấp nhất so với kế hoạch?"), rows_line(H05_T8, TMS_TEN), "vi")
    check("B3 H05 CA01 82,24%% (%s)" % t3, t3 and "CA01" in t3 and "82,24%" in t3 and chi_mot(t3, "CA01", TMS_TEN))
    t4 = crt.tra_loi(crt.nhan_dien("line nào đạt kế hoạch thấp nhất?"), rows_line(H06_T7, DJVN_TEN), "vi")
    check("B4 H06 PR01 28,42%% (%s)" % t4, t4 and "PR01" in t4 and "28,42%" in t4 and "PRESS-Line A" in t4
          and chi_mot(t4, "PR01", DJVN_TEN))
    check("B5 1-2 cau (%s)" % [t, t3, t4], all(x and x.count(". ") <= 1 for x in (t, t3, t4)))
    t5 = crt.tra_loi({"kind": "line", "order": "desc", "metric": "san_luong"}, rows_line(H05_T8, TMS_TEN), "vi")
    check("B6 san luong T8 cao nhat RA01 11.684 (%s)" % t5, t5 and "11.684" in t5 and chi_mot(t5, "RA01", TMS_TEN))
    # Bang thang x line cho cau dat ke hoach: cong ca hai thang roi moi chia
    t6 = crt.tra_loi({"kind": "line", "order": "asc", "metric": "dat_ke_hoach"},
                     [{"month": "2026-07", "lineCode": "L1", "totalPlanQty": 100, "totalActualQty": 90},
                      {"month": "2026-08", "lineCode": "L1", "totalPlanQty": 100, "totalActualQty": 50},
                      {"month": "2026-07", "lineCode": "L2", "totalPlanQty": 10, "totalActualQty": 1},
                      {"month": "2026-08", "lineCode": "L2", "totalPlanQty": 1000, "totalActualQty": 900}], "vi")
    check("B7 ty le tu tong (L1 70%%, L2 ~89,99%%) (%s)" % t6, t6 and "L1" in t6 and "70,00%" in t6 and "L2" not in t6)


# ============================================================================ C. ca bien
def phan_c():
    D = {"kind": "line", "order": "asc", "metric": "dat_ke_hoach"}
    G = {"kind": "line", "order": "desc", "metric": "giam"}
    hoa = [{"lineCode": "A1", "totalPlanQty": 100, "totalActualQty": 50},
           {"lineCode": "B1", "totalPlanQty": 200, "totalActualQty": 100},
           {"lineCode": "C1", "totalPlanQty": 100, "totalActualQty": 90}]
    t = crt.tra_loi(D, hoa, "vi")
    check("C1 hoa -> neu du A1, B1, khong C1 (%s)" % t, t and "A1" in t and "B1" in t and "C1" not in t
          and "Có 2 line" in t)
    p0 = [{"lineCode": "A1", "totalPlanQty": 0, "totalActualQty": 5},
          {"lineCode": "B1", "totalPlanQty": -3, "totalActualQty": 5},
          {"lineCode": "C1", "totalPlanQty": 100, "totalActualQty": 90}]
    t = crt.tra_loi(D, p0, "vi")
    check("C2 plan <= 0 bi bo, noi ro 2 dong (%s)" % t, t and "C1" in t and "A1" not in t and "B1" not in t
          and "Bỏ qua 2 dòng" in t)
    bad = [{"lineCode": "A1", "totalPlanQty": float("nan"), "totalActualQty": 1},
           {"lineCode": "B1", "totalPlanQty": 100, "totalActualQty": float("inf")},
           {"lineCode": "D1", "totalPlanQty": None, "totalActualQty": 1},
           {"lineCode": "E1", "totalPlanQty": "abc", "totalActualQty": 1},
           {"lineCode": "C1", "totalPlanQty": 100, "totalActualQty": 90}, None, "rac"]
    t = crt.tra_loi(D, bad, "vi")
    check("C3 NaN / inf / None / chuoi rac bo, noi 4 dong (%s)" % t, t and "C1" in t and "Bỏ qua 4 dòng" in t
          and not any(x in t for x in ("A1", "B1", "D1", "E1")))
    t = crt.tra_loi({"kind": "line", "order": "desc", "metric": "san_luong"},
                    [{"lineCode": "A1", "totalActualQty": "1,234"}, {"lineCode": "B1", "totalActualQty": 999}], "vi")
    check("C4 '1,234' doc thanh 1234 -> A1 1.234 (%s)" % t, t and "A1" in t and "1.234" in t and "B1" not in t)
    check("C5 rows rong -> None", crt.tra_loi(D, [], "vi") is None)
    check("C5 rows None / dict -> None", crt.tra_loi(D, None, "vi") is None and crt.tra_loi(D, {"a": 1}, "vi") is None)
    check("C5 khong cot line -> None", crt.tra_loi(D, [{"model": "X", "totalPlanQty": 1, "totalActualQty": 1}]) is None)
    check("C5 thieu cot ke hoach -> None", crt.tra_loi(D, [{"lineCode": "A1", "totalActualQty": 1}]) is None)
    check("C5 moi line plan 0 -> None", crt.tra_loi(D, [{"lineCode": "A1", "totalPlanQty": 0, "totalActualQty": 1}])
          is None)
    check("C5 spec la -> None", crt.tra_loi(None, hoa) is None and crt.tra_loi({"kind": "line", "order": "x",
                                                                                  "metric": "giam"}, hoa) is None)
    # Thieu thang
    check("C6 giam tren bang khong co cot month -> None (de LLM)",
          crt.tra_loi(G, rows_line(H05_T8, TMS_TEN), "vi", ky=KY_H03) is None)
    chi_t8 = [r for r in rows_h03() if r["month"] == "2026-08"]
    t = crt.tra_loi(G, chi_t8, "vi", ky=KY_H03)
    check("C7 ky T7-T8 ma chi co T8 -> noi ro thieu 07/2026, khong doan (%s)" % t,
          t and "07/2026" in t and "không có số" in t and not any(k in t for k in H03_T7T8))
    t = crt.tra_loi(G, chi_t8, "vi", ky=("2026-08-01", "2026-08-31"))
    check("C8 ky 1 thang -> noi can 2 thang (%s)" % t, t and "chỉ có tháng 08/2026" in t)
    t = crt.tra_loi(G, chi_t8, "vi")
    check("C8b khong ky, bang 1 thang -> noi can 2 thang (%s)" % t, t and "08/2026" in t and "BA00" not in t)
    t = crt.tra_loi(G, rows_h03(), "vi")
    check("C9 khong ky -> lay thang dau / cuoi trong bang (%s)" % t, t and chi_mot(t, "BA00", TMS_TEN))
    tang = [{"month": "2026-07", "lineCode": "A1", "totalActualQty": 1},
            {"month": "2026-08", "lineCode": "A1", "totalActualQty": 5}]
    t = crt.tra_loi(G, tang, "vi", ky=KY_H03)
    check("C10 khong line nao giam (%s)" % t, t and t.startswith("Không có line nào giảm"))
    vang = rows_h03() + [{"month": "2026-07", "lineCode": "ZZ09", "totalActualQty": 30000}]
    t = crt.tra_loi(G, vang, "vi", ky=KY_H03)
    check("C11 line vang thang cuoi = giam het 30.000 (%s)" % t, t and "ZZ09" in t and "30.000" in t)
    t = crt.tra_loi(G, rows_h03() + [{"month": "2026-07", "lineCode": "X1", "totalActualQty": float("nan")}],
                    "vi", ky=KY_H03)
    check("C12 giam: NaN bo + noi 1 dong (%s)" % t, t and "BA00" in t and "Bỏ qua 1 dòng" in t)
    # Ngon ngu
    t = crt.tra_loi(G, rows_h03(), "en", ky=KY_H03)
    check("C13 en (%s)" % t, t and t.startswith("The line with the largest drop") and "20,758" in t
          and chi_mot(t, "BA00", TMS_TEN))
    t = crt.tra_loi(D, rows_line(H05_T8, TMS_TEN), "en-US")
    check("C14 en ty le 82.24%% (%s)" % t, t and "82.24%" in t and "CA01" in t)
    # BAI56 vong 2: moi cau o khung_tra_loi, day du vi/en/ko -> ko ra cau tieng Han (khong con None)
    _k = crt.tra_loi(D, rows_line(H05_T8, TMS_TEN), "ko") or ""
    check("C15 ko -> cau tieng Han, giu so", any("\uac00" <= c <= "\ud7a3" for c in _k) and "82.24%" in _k)
    # Bang lon: 2000 line khong treo, tra dung line thap nhat
    big = [{"lineCode": "L%04d" % i, "totalPlanQty": 100, "totalActualQty": 50 + (i % 50)} for i in range(2000)]
    big.append({"lineCode": "LMIN", "totalPlanQty": 100, "totalActualQty": 1})
    t = crt.tra_loi(D, big, "vi")
    check("C16 2001 dong -> LMIN (%s)" % (t or "")[:80], t and "LMIN" in t and "L0000" not in t)
    # So khong huu han dang chuoi + tong vuot float + thuc te am
    t = crt.tra_loi({"kind": "line", "order": "desc", "metric": "san_luong"},
                    [{"lineCode": "A1", "totalActualQty": "1e400"}, {"lineCode": "B1", "totalActualQty": "-Infinity"},
                     {"lineCode": "C1", "totalActualQty": "Infinity"}, {"lineCode": "D1", "totalActualQty": "NaN"},
                     {"lineCode": "E1", "totalActualQty": 7}], "vi")
    check("C18 '1e400' / '±Infinity' / 'NaN' chuoi bi bo, noi 4 dong (%s)" % t, t and "E1" in t and "Bỏ qua 4 dòng" in t
          and not any(x in t for x in ("A1", "B1", "C1", "D1")))
    t = crt.tra_loi({"kind": "line", "order": "desc", "metric": "san_luong"},
                    [{"lineCode": "A1", "totalActualQty": 1e308}, {"lineCode": "A1", "totalActualQty": 1e308},
                     {"lineCode": "B1", "totalActualQty": 5}], "vi")
    check("C19 tong vuot float -> bo line A1, noi 2 dong (%s)" % t, t and "B1" in t and "A1" not in t
          and "Bỏ qua 2 dòng" in t and "inf" not in t)
    t = crt.tra_loi(D, [{"lineCode": "A1", "totalPlanQty": 100, "totalActualQty": -50},
                        {"lineCode": "B1", "totalPlanQty": 100, "totalActualQty": 60}], "vi")
    check("C20 thuc te am bi bo (khong ra ty le am) (%s)" % t, t and "B1" in t and "A1" not in t and "Bỏ qua 1 dòng" in t)
    # Thang toan 0 (dong dien ky thieu) -> khong tuyen bo moi line giam het
    zero_t8 = [dict(r, totalActualQty=0, totalPlanQty=0) if r["month"] == "2026-08" else r for r in rows_h03()]
    t = crt.tra_loi(G, zero_t8, "vi", ky=KY_H03)
    check("C21 thang cuoi toan 0 -> noi ro, khong chi line (%s)" % t, t and "08/2026" in t and "toàn 0" in t
          and not any(k in t for k in H03_T7T8))
    t = crt.tra_loi(G, [dict(r, month=8) for r in rows_h03()], "vi", ky=KY_H03)
    check("C22 month dang so nguyen (khong ro nam) -> None", t is None)
    t = crt.tra_loi(G, [dict(r, month=r["month"] + "-01") for r in rows_h03()], "vi", ky=KY_H03)
    check("C23 month dang ngay '2026-07-01' van doc (%s)" % t, t and chi_mot(t, "BA00", TMS_TEN))
    t = crt.tra_loi({"kind": "line", "order": "asc", "metric": "giam"}, rows_h03(), "vi", ky=KY_H03)
    check("C24 giam it nhat -> MO01 2.063 (%s)" % t, t and "2.063" in t and chi_mot(t, "MO01", TMS_TEN))
    # line la dict {code, name} (dong tho tu MES)
    t = crt.tra_loi(D, [{"line": {"code": "Q1"}, "totalPlanQty": 10, "totalActualQty": 1},
                        {"line": {"code": "Q2"}, "totalPlanQty": 10, "totalActualQty": 9}], "vi")
    check("C17 line dang dict (%s)" % t, t and "Q1" in t and "Q2" not in t)


# ============================================================================ D. dot bien
def _bo_b_dem_loi():
    """Chay lai cac kiem chinh, tra so loi (khong cong vao tong)."""
    n = 0
    t = crt.tra_loi(crt.nhan_dien("line nào giảm nhiều nhất?"), rows_h03(), "vi", ky=KY_H03)
    n += 0 if (t and chi_mot(t, "BA00", TMS_TEN)) else 1
    t = crt.tra_loi(crt.nhan_dien("line nào thấp nhất so với kế hoạch?"), rows_line(H05_T8, TMS_TEN), "vi")
    n += 0 if (t and chi_mot(t, "CA01", TMS_TEN)) else 1
    t = crt.tra_loi(crt.nhan_dien("line nào đạt kế hoạch thấp nhất?"), rows_line(H06_T7, DJVN_TEN), "vi")
    n += 0 if (t and chi_mot(t, "PR01", DJVN_TEN)) else 1
    return n


def phan_d():
    check("D0 ban goc: 0 loi", _bo_b_dem_loi() == 0)
    real = crt._chon

    def dao(gia_tri, order, le):
        return real(gia_tri, "desc" if order == "asc" else "asc", le)
    crt._chon = dao
    try:
        n = _bo_b_dem_loi()
    finally:
        crt._chon = real
    check("D1 dot bien dao order -> bo test do (%d/3 loi)" % n, n == 3)
    real_nd = crt.nhan_dien

    def dao_nd(cau):
        s = real_nd(cau)
        if s:
            s = dict(s, order="desc" if s["order"] == "asc" else "asc")
        return s
    crt.nhan_dien = dao_nd
    try:
        n = _bo_b_dem_loi()
    finally:
        crt.nhan_dien = real_nd
    check("D2 dot bien nhan_dien dao chieu -> do (%d/3)" % n, n == 3)


# ============================================================================ E. moc thoi gian T8
def phan_e():
    hn = date(2026, 10, 6)

    def ky(s):
        r = te.find(s, hn)
        return (r["from"], r["to"]) if r else None
    check("E1 'T8' -> 08/2026", ky("sản lượng T8") == ("2026-08-01", "2026-08-31"))
    check("E2 'T08/2026'", ky("T08/2026") == ("2026-08-01", "2026-08-31"))
    check("E3 'T8/2026'", ky("sản lượng T8/2026 theo line") == ("2026-08-01", "2026-08-31"))
    check("E4 'T8 năm 2025'", ky("T8 năm 2025") == ("2025-08-01", "2025-08-31"))
    check("E5 'T7 và T8' -> ca hai thang", ky("so sánh T7 và T8") == ("2026-07-01", "2026-08-31"))
    check("E6 'T7-T8/2026'", ky("T7-T8/2026") == ("2026-07-01", "2026-08-31"))
    check("E7 't8' thuong", ky("t8") == ("2026-08-01", "2026-08-31"))
    check("E8 'T12' chua toi -> nam truoc", ky("T12") == ("2025-12-01", "2025-12-31"))
    for s in ("line LT8A", "line LT8/2026", "ma T8A", "T13", "T0", "AT8", "T88"):
        check("E9 khong bat %r (%s)" % (s, ky(s)), ky(s) is None)
    r = te.find("T7 tuần này", hn)
    check("E10 'T7 tuần này' khong thanh thang 7 (%s)" % r, not r or r["key"] != "month")
    r = te.find("T2 rồi", hn)
    check("E11 'T2 rồi' khong thanh thang 2 (%s)" % r, not r or r["key"] != "month")
    check("E12 cau chi co ky 'T8/2026' (ghep cau cho)", appmod._chi_co_moc_thoi_gian("T8/2026") is not None)
    import time as _time
    t0 = _time.process_time()
    for s in ("T" * 2000, "T7 " * 700, "t1/" * 700, "T7 và " * 400 + "x", "line nào " * 300):
        te.find(s, hn)
        crt.nhan_dien(s)
    check("E13 chuoi 2000 ky tu khong treo regex (%.2f s)" % (_time.process_time() - t0), _time.process_time() - t0 < 3)


# ============================================================================ F. khoa Redis cau cho
class FakeCache:
    def __init__(self):
        self.store, self.ttl = {}, {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))
        self.ttl[key] = ttl

    async def delete(self, key):
        self.store.pop(key, None)


def phan_f():
    k = appmod._cho_ky_key
    check("F1 co user_id", k("s1", "a@x.vn") == "cho_ky:a%40x.vn:s1")
    check("F2 thieu user_id -> khoa cu", k("s1") == "cho_ky:s1" and k("s1", None) == "cho_ky:s1"
          and k("s1", "  ") == "cho_ky:s1")
    check("F3 user_id la (xuong dong / qua dai) -> khoa cu", k("s1", "a\nb") == "cho_ky:s1"
          and k("s1", "u" * 300) == "cho_ky:s1")
    check("F4 session la -> None ke ca co user", k("a\nb", "u") is None and k("", "u") is None)
    check("F5 user_id so", k("s1", 42) == "cho_ky:42:s1")
    fc = FakeCache()
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(appmod._cho_ky_luu("chung", "sản lượng theo line", fc, "an@x"))
        r_khac = loop.run_until_complete(appmod._cho_ky_ghep("chung", "tháng 8/2026", fc, "binh@x"))
        check("F6 user khac cung session -> khong ghep", r_khac is None and "cho_ky:an%40x:chung" in fc.store)
        r = loop.run_until_complete(appmod._cho_ky_ghep("chung", "T8/2026", fc, "an@x"))
        check("F7 dung user -> ghep 'T8/2026' (%s)" % r, r == "sản lượng theo line T8/2026" and not fc.store)
    finally:
        loop.close()


# ============================================================================ G. qua /analyze
def _po(ma, ten, ngay, plan, act):
    return {"planDate": ngay, "line": {"code": ma, "name": ten}, "planQty": plan, "actualQty": act,
            "defectQty": 0, "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1}


PO_T8 = [_po(k, TMS_TEN[k], "2026-08-10", p, a) for k, (p, a) in H05_T8.items()]


async def fake_request(method, url, **kw):
    if "productionOrder" in str(url):
        return mes_gateway.CachedResponse(200, json.dumps({"data": PO_T8, "totalElements": len(PO_T8)}))
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Groq:
    plan = None

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b53b2: khong goi LLM ngoai chon cong cu")


async def fake_intent(query):
    return {"intent": "statistic", "source": "b53b2"}


async def fake_none(*a, **kw):
    return None


LLM_GOI = []


async def fake_analysis(**kw):
    LLM_GOI.append("analysis")
    return "nhan xet gia CA01 MO01 RA01 SA01 BA00"


async def fake_about(*a, **kw):
    LLM_GOI.append("about")
    return "tra loi bang cu gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


GFC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "about": synthesis.answer_about_result,
        "request": mes_gateway.request}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    mes_gateway.request = fake_request
    RC.get, RC.set, RC.delete = GFC.get, GFC.set, GFC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    synthesis.answer_about_result = REAL["about"]
    mes_gateway.request = REAL["request"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def ask(client, text, plan, sid, saved=None):
    Groq.plan = plan
    for k in [k for k in GFC.store if k.startswith("toolsel:")]:
        GFC.store.pop(k, None)
    Ctx.saved = dict(saved or {})
    LLM_GOI.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                   "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


P_SL_LINE = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"]}}


def phan_g():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    code, body = ask(client, "line nào thấp nhất so với kế hoạch tháng 8/2026?", P_SL_LINE, "b53b2-g1")
    txt = str(body.get("chat_text") or "")
    check("G1 /analyze top-1 -> 200, co bang (%s, %d dong)" % (code, len((body.get("planner_result") or {})
                                                                         .get("data") or [])),
          code == 200 and (body.get("planner_result") or {}).get("data"))
    check("G1 chat_text tat dinh CA01 82,24%% (%s)" % txt[:200], "CA01" in txt and "82,24%" in txt
          and chi_mot(txt, "CA01", TMS_TEN))
    check("G1 khong goi LLM nhan xet (%s)" % LLM_GOI, "analysis" not in LLM_GOI)
    code, body = ask(client, "sản lượng tháng 8/2026 theo line", P_SL_LINE, "b53b2-g2")
    check("G2 cau thuong -> van LLM nhan xet (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI
          and "nhan xet gia" in str(body.get("chat_text") or ""))
    # G3. hoi tren bang vua xem (about_result) -> tat dinh tu bang cache
    sid = "b53b2-g3"
    GFC.store["session:%s:last_result" % sid] = rows_line(H05_T8, TMS_TEN)
    GFC.store["session:%s:last_result_cat" % sid] = False
    code, body = ask(client, "line nào thấp nhất so với kế hoạch?", {"kind": "about_result"}, sid,
                     saved={"factory_code": "TMS", "last_time_from": "2026-08-01", "last_time_to": "2026-08-31",
                            "last_entity": "production"})
    txt = str(body.get("chat_text") or "")
    check("G3 bang cu -> CA01 tat dinh, khong goi LLM (%s | %s)" % (txt[:160], LLM_GOI),
          code == 200 and chi_mot(txt, "CA01", TMS_TEN) and "82,24%" in txt and "about" not in LLM_GOI)
    # G4. bang cu thieu cot san luong thuc te (khong tinh duoc % dat) -> roi ve LLM nhu cu.
    # B65-4c: bang co cot ke hoach (chi so cau neu CO trong bang) -> dinh tuyen giu about_result; bang khong co cot
    # ke hoach thi B65-4c truy van lai (test_b65_4c), khong con toi buoc chi_ra_top.
    sid = "b53b2-g4"
    GFC.store["session:%s:last_result" % sid] = [{"lineCode": "CA01", "loss_minutes": 5, "totalPlanQty": 10}]
    code, body = ask(client, "line nào thấp nhất so với kế hoạch?", {"kind": "about_result"}, sid,
                     saved={"factory_code": "TMS", "last_entity": "production"})
    check("G4 khong tinh duoc -> LLM bang cu (%s)" % LLM_GOI, code == 200 and "about" in LLM_GOI)
    # G5. MES tra thieu trang (data_notes.truncated) -> khong tra top-1 tren bang thieu, de LLM kem ghi chu
    from app.adapters import data_notes as dn
    real_snap = dn.snapshot

    def snap_cat():
        s = real_snap()
        s["truncated"] = [{"path": "/productionOrder/search", "pages": 2, "total_pages": 5, "reason": "max_pages"}]
        return s
    dn.snapshot = snap_cat
    try:
        code, body = ask(client, "line nào thấp nhất so với kế hoạch tháng 8/2026?", P_SL_LINE, "b53b2-g5")
    finally:
        dn.snapshot = real_snap
    check("G5 bang bi cat -> roi ve LLM (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI)
    check("G5 co bang cat luu = True", GFC.store.get("session:b53b2-g5:last_result_cat") is True)


# ============================================================================ H. sua vong 1 (tester B53b2)
def phan_h():
    hn = date(2026, 10, 6)

    def ky(s):
        r = te.find(s, hn)
        return (r["key"], r["from"], r["to"]) if r else None
    # T2..T7 tran = thu trong tuan -> mo ho -> khong la moc
    for s in ("sản lượng T2", "T7", "T6 hôm qua", "T7 qua", "san luong t5", "T4."):
        r = ky(s)
        check("H1 %r khong thanh thang (%s)" % (s, r), not r or r[0] != "month")
    check("H2 cau chi 'T7' khong ghep cau cho", appmod._chi_co_moc_thoi_gian("T7") is None)
    # Van la thang: T1, T8..T12, co so 0, kem nam, trong cap thang
    check("H3 'T1' -> 01/2026", ky("sản lượng T1") == ("month", "2026-01-01", "2026-01-31"))
    check("H3 'T9' -> 09/2026", ky("T9") == ("month", "2026-09-01", "2026-09-30"))
    check("H3 'T07' co so 0 -> 07/2026", ky("sản lượng T07") == ("month", "2026-07-01", "2026-07-31"))
    check("H4 'T7/2026'", (ky("T7/2026") or ("",))[1:] == ("2026-07-01", "2026-07-31"))
    check("H4 'T07/2026'", (ky("T07/2026") or ("",))[1:] == ("2026-07-01", "2026-07-31"))
    check("H4 'T7 năm 2025'", (ky("T7 năm 2025") or ("",))[1:] == ("2025-07-01", "2025-07-31"))
    for s in ("T7-T8", "T7 và T8", "T7 T8", "sản lượng T7  T8 theo line"):
        r = ky(s)
        check("H5 cap thang %r lay ca hai (%s)" % (s, r), r is not None and r[1:] == ("2026-07-01", "2026-08-31"))
    check("H5 'T7 T8' ghep cau cho", appmod._chi_co_moc_thoi_gian("T7 T8") is not None)
    # Vong 2: cap ma ca hai dau T2..T7, khong nam = co the la thu -> hoi lai (None)
    for s in ("T3 đến T5", "T2-T6", "từ T2 đến T6", "T2 và T3", "T6 T7", "T2,T3", "T9-T7", "sản lượng T8 T3"):
        r = ky(s)
        check("H5b %r mo ho -> None (%s)" % (s, r), r is None)
    # Kem "tuan" -> la thu, ra tuan (khong phai khoang thang)
    for s in ("T2 đến T6 tuần trước", "T2-T6 tuần này", "T5 T6 tuần này", "T8 T9 tuần này"):
        r = ky(s)
        check("H5b %r khong la month_span (%s)" % (s, r), not r or r[0] != "month_span")
    # Vong 2: van la thang khi co dau hieu thang
    for s, mong in (("T2/2026 và T3/2026", ("2026-02-01", "2026-03-31")),
                    ("từ tháng 2 đến tháng 6", ("2026-02-01", "2026-06-30")),
                    ("T02-T06", ("2026-02-01", "2026-06-30")),
                    ("T1 và T2", ("2026-01-01", "2026-02-28")),
                    ("T8 T9 T10", ("2026-08-01", "2026-10-31")),
                    ("T8, T9 và T10", ("2026-08-01", "2026-10-31")),
                    ("T7, T8, T9 và T10 theo line", ("2026-07-01", "2026-10-31")),
                    ("T12 và T1", ("2025-12-01", "2026-01-31")),
                    ("T11-T2", ("2025-11-01", "2026-02-28"))):
        r = ky(s)
        check("H5c %r -> %s (%s)" % (s, mong, r), r is not None and r[1:] == mong)
    # B65-8 (H34 chu SP 14/10): "T6 T8" liet ke hai thang KHONG lien -> hai ky rieng (truoc gop 6..8, lay ca T7)
    r = ky("T6 T8")
    hs = te.hieu_thoi_gian("T6 T8", hn)
    check("H5c 'T6 T8' -> 2 ky roi, find None (%s, %s)" % (r, hs),
          r is None and [x.get("nhom") for x in hs] == ["roi", "roi"])
    # Dot bien: neu bo luat T2..T7 (chap nhan moi cap) thi 'T2-T6' phai ra thang -> test bat duoc
    goc = te._compute
    def _bo_luat(rule, params, g, today):
        return goc(rule, {k: v for k, v in params.items() if k != "abbr"}, g, today)
    te._compute = _bo_luat
    try:
        check("H5d dot bien: bo luat T2..T7 thi 'T2-T6' thanh thang (luat co tac dung)", ky("T2-T6") is not None)
    finally:
        te._compute = goc
    check("H5d sau khi tra lai, 'T2-T6' -> None", ky("T2-T6") is None)
    # Phu dinh / so ke hoach -> None (khong tra nguoc y)
    nd = crt.nhan_dien
    for q in ("line nào không đạt kế hoạch nhiều nhất?", "line nao chua dat ke hoach nhieu nhat",
              "line nào ko đạt kế hoạch thấp nhất", "which line missed the plan the most?",
              "which line did not achieve the plan the most?", "which line fell short of plan the most",
              "which line is furthest behind plan", "line nào có kế hoạch cao nhất?",
              "which line has the highest plan?", "line nào có target lớn nhất",
              "line nào đạt kế hoạch thấp nhất, kèm lý do", "line nào đạt kế hoạch thấp nhất ca đêm",
              "which line has the lowest plan achievement on night shift", "line nao san luong cao nhat ca 2",
              "line nào sản lượng cao nhất, giải thích"):
        check("H6 None %r (%s)" % (q, nd(q)), nd(q) is None)
    want = {"kind": "line", "order": "asc", "metric": "dat_ke_hoach"}
    for q in ("line nào đạt kế hoạch thấp nhất?", "line nào thấp nhất so với kế hoạch?",
              "which line has the lowest plan attainment?", "which line is lowest against plan?"):
        check("H7 duong van bat %r (%s)" % (q, nd(q)), nd(q) == want)
    # "1.234" kieu VN mo ho -> bo dong, dem vao so bo qua; "1,234" van doc
    rows = [{"lineCode": "AA01", "totalPlanQty": "1.234", "totalActualQty": 10},
            {"lineCode": "BB01", "totalPlanQty": 100, "totalActualQty": 50},
            {"lineCode": "CC01", "totalPlanQty": "1,000", "totalActualQty": 900}]
    t = crt.tra_loi(want, rows, "vi") or ""
    check("H8 '1.234' bo dong, dem bo qua (%s)" % t, "BB01" in t and "AA01" not in t and "Bỏ qua 1 dòng" in t)
    check("H8 '1.5' van la so le", crt._so("1.5") == 1.5 and crt._so("1.234") is None
          and crt._so("12.345.678") is None and crt._so("1,234") == 1234.0)
    # Khoa cau cho ma hoa ':' -> khong trung khoa
    k = appmod._cho_ky_key
    check("H9 user 'a'+session 'b:c' != user 'a:b'+session 'c'", k("b:c", "a") != k("c", "a:b"))
    check("H9 khong user 'a:b' != user 'a' session 'b'", k("a:b") != k("b", "a"))
    check("H9 khoa cu khong doi khi khong co ky tu dac biet", k("s1") == "cho_ky:s1")


def phan_i():
    """Co bang cat luu qua luot: bang cat -> luot sau khong tra top-1 tat dinh; bang du -> co."""
    client = TestClient(appmod.app, raise_server_exceptions=False)
    saved = {"factory_code": "TMS", "last_time_from": "2026-08-01", "last_time_to": "2026-08-31",
             "last_entity": "production"}
    # I1. bang day du qua /analyze that -> co = False -> luot about_result tat dinh
    sid = "b53b2-i1"
    ask(client, "sản lượng tháng 8/2026 theo line", P_SL_LINE, sid)
    check("I1 co bang du = False (%s)" % GFC.store.get("session:%s:last_result_cat" % sid),
          GFC.store.get("session:%s:last_result_cat" % sid) is False)
    code, body = ask(client, "line nào thấp nhất so với kế hoạch?", {"kind": "about_result"}, sid, saved=saved)
    txt = str(body.get("chat_text") or "")
    check("I1 luot 2 tat dinh CA01 (%s | %s)" % (txt[:120], LLM_GOI), "CA01" in txt and "about" not in LLM_GOI)
    # I2. top 2 (limit) -> co = True -> luot 2 di LLM
    sid = "b53b2-i2"
    ask(client, "top 2 line sản lượng cao nhất tháng 8/2026",
        {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"], "top": 2}}, sid)
    check("I2 top 2 -> co = True (%s)" % GFC.store.get("session:%s:last_result_cat" % sid),
          GFC.store.get("session:%s:last_result_cat" % sid) is True)
    code, body = ask(client, "line nào đạt kế hoạch cao nhất?", {"kind": "about_result"}, sid, saved=saved)
    check("I2 luot 2 bang cat -> LLM (%s)" % LLM_GOI, code == 200 and "about" in LLM_GOI)
    # I3. cache tu cat (LAST_RESULT_CACHE_ROWS nho hon so dong) cung la bang cat
    sid = "b53b2-i3"
    cu = os.environ.get("LAST_RESULT_CACHE_ROWS")
    os.environ["LAST_RESULT_CACHE_ROWS"] = "2"
    try:
        ask(client, "sản lượng tháng 8/2026 theo line", P_SL_LINE, sid)
    finally:
        if cu is None:
            os.environ.pop("LAST_RESULT_CACHE_ROWS", None)
        else:
            os.environ["LAST_RESULT_CACHE_ROWS"] = cu
    check("I3 cache cat 2 dong -> co = True (%s, %d dong)" % (
        GFC.store.get("session:%s:last_result_cat" % sid), len(GFC.store.get("session:%s:last_result" % sid) or [])),
          GFC.store.get("session:%s:last_result_cat" % sid) is True)
    code, body = ask(client, "line nào thấp nhất so với kế hoạch?", {"kind": "about_result"}, sid, saved=saved)
    check("I3 luot 2 -> LLM (%s)" % LLM_GOI, "about" in LLM_GOI)
    # I4. cache cu khong co co (truoc ban nay) -> khong chac -> LLM
    sid = "b53b2-i4"
    GFC.store["session:%s:last_result" % sid] = rows_line(H05_T8, TMS_TEN)
    code, body = ask(client, "line nào thấp nhất so với kế hoạch?", {"kind": "about_result"}, sid, saved=saved)
    check("I4 thieu co -> LLM (%s)" % LLM_GOI, "about" in LLM_GOI)


try:
    logging.getLogger().setLevel(logging.WARNING)
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
    phan_f()
    phan_h()
    install()
    phan_g()
    phan_i()
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
