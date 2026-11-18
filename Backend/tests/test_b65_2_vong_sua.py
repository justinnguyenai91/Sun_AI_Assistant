# -*- coding: utf-8 -*-
"""B65-2 vong sua sau tester.

A. Offline "thang nao ... thap nhat": thang 0 THAT khong bi bo khoi xep hang khi khong chac la dong dien
   (bang thang + 1 cot so; chi so loi / dung may). Dong dien chac (>= 2 cot so cung 0/None) van bi bo.
B. kiem_so: so ngay canh ten thang tieng Anh ("Oct 14, 2026", "14 Oct 2026", "September 9") khong bi gan co;
   so bia ngay canh van bi bat; ReDoS / chuoi lon < 1 s; ten thang lay tu time_expressions (khong regex rieng).
C. ban_ghi: bang 2000 dong khong cham (chi tiet MAX_DONG_CHI_TIET dong dau, tong cot tren toan bang); so dung
   o dong > 300 (o so, tong cot) van khop; ban ghi giu nguyen dang.
D. "cost / energy / fuel efficiency": ontology khong co co che loai tru synonym -> chi IN hien trang (KHONG CHAC).

Chay:  python tests/test_b65_2_vong_sua.py   (tu Backend). 0 Groq / MES / Redis / DB.
"""
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b65-2v", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tok-b65-2v",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"})}
for _k, _v in ENV.items():
    os.environ.setdefault(_k, _v)

from app import app as appmod  # noqa: E402
from app.ai import kiem_so as K  # noqa: E402
from app.planner.domain_registry import DomainRegistry  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if cond:
        print("  OK  ", name)
    else:
        fails += 1
        print("  SAI ", name, "->", repr(got)[:300])


f_off = appmod._answer_from_rows_offline

# ------------------------------------------------------------------ A. offline: thang 0 that
print("A. offline giu thang 0 that")
# Ca tai hien cua tester: bang thang + 1 cot loi, thang 6 that co 0 loi
LOI = [{"month": "2026-04", "defectQty": 12}, {"month": "2026-05", "defectQty": 3},
       {"month": "2026-06", "defectQty": 0}, {"month": "2026-07", "defectQty": 8}]
out = f_off("tháng nào lỗi thấp nhất", LOI) or ""
check("A1 loi thap nhat = thang 0 that (2026-06)", out.startswith("**2026-06**") and "Không xếp hạng" not in out, out)
out = f_off("lowest defects month", LOI, "en") or ""
check("A2 en: 2026-06, khong ghi chu", out.startswith("**2026-06**") and "not ranked" not in out, out)
# Bang thang + 1 cot so khong phai loi: van khong chac -> giu
SL = [{"month": "2026-04", "qty": 12}, {"month": "2026-05", "qty": 0}, {"month": "2026-06", "qty": 7}]
out = f_off("tháng nào thấp nhất", SL) or ""
check("A3 1 cot so -> giu thang 0", out.startswith("**2026-05**") and "Không xếp hạng" not in out, out)
check("A4 _dong_dien_thang: 1 cot so 0 -> khong chac", not appmod._dong_dien_thang({"month": "2026-05", "qty": 0}))
check("A5 _dong_dien_thang: 1 cot so 0 + factoryCode/year -> khong chac",
      not appmod._dong_dien_thang({"month": "2026-05", "factoryCode": "FAC01", "year": 2026, "qty": 0}))
check("A6 _dong_dien_thang: 1 cot so 0 + nhan None -> khong chac",
      not appmod._dong_dien_thang({"month": "2026-05", "lineCode": None, "qty": 0}))
# Chi so loi / dung may voi >= 2 cot: 0 la so do that -> giu
LOI2 = [{"month": "2026-04", "prodQty": 900, "defectQty": 12}, {"month": "2026-05", "prodQty": 0, "defectQty": 0},
        {"month": "2026-06", "prodQty": 800, "defectQty": 4}]
# CAN-S2 (E300, brief item 3): A7 needs a checked frame whose chi_so names
# the defectQty column, but kiem_khung keeps only ontology metric keys and
# none of defect_qty / defectQty / defects / loi survives it (probe: frame
# chi_so comes back empty for every candidate), so no lawful ticket input
# can mark the defect column as the bad metric. The case stays red until GS
# adds a defect metric key the frame can carry.
out = f_off("tháng nào lỗi thấp nhất", LOI2) or ""
check("A7 cot defect -> khong bo dong 0 (2026-05)", out.startswith("**2026-05**") and "Không xếp hạng" not in out, out)
DUNG = [{"month": "2026-04", "stopMinutes": 30, "stopCount": 2}, {"month": "2026-05", "stopMinutes": 0, "stopCount": 0},
        {"month": "2026-06", "stopMinutes": 10, "stopCount": 1}]
out = f_off("tháng nào dừng máy thấp nhất", DUNG) or ""
check("A8 dung may -> giu thang 0", out.startswith("**2026-05**"), out)
for c in ("defectQty", "ng_qty", "NG", "downtimeMin", "errorCount", "rejectQty", "số lỗi"):
    check("A9 chi so khong la tot: %s" % c, appmod._chi_so_khong_la_tot(c, ""))
for c in ("totalPlanQty", "planning_qty", "qty", "Tỷ lệ đạt", "oee", "outputQty", "longQty"):
    check("A10 chi so thuong: %s" % c, not appmod._chi_so_khong_la_tot(c, "tháng nào thấp nhất"))
# Dong dien chac (2 cot cung 0 / None, chi so thuong) van bi bo — luat B65-1 giu nguyen
DIEN = [{"month": "2026-07", "totalPlanQty": 100, "totalActualQty": 90},
        {"month": "2026-08", "totalPlanQty": 0, "totalActualQty": 0},
        {"month": "2026-09", "totalPlanQty": 200, "totalActualQty": 150}]
out = f_off("tháng nào thấp nhất", DIEN) or ""
check("A11 dong dien chac van bi bo", out.startswith("**2026-07**") and "Không xếp hạng 1 dòng" in out, out)
TL = [{"month": "2026-07", "Tỷ lệ đạt": "95%", "qty": 10}, {"month": "2026-08", "Tỷ lệ đạt": None, "qty": 0},
      {"month": "2026-09", "Tỷ lệ đạt": "99%", "qty": 20}]
out = f_off("tháng nào thấp nhất", TL) or ""
# cot ty le la chi so xep hang: dong dien co ty le None -> khong vao xep hang tu truoc (v None), van chon 07
check("A12 dong dien kem ty le None khong duoc chon", out.startswith("**2026-07**") and "2026-08:" not in out, out)
check("A13 dong co nhan that (lineCode='L9') khong la dong dien",
      not appmod._dong_dien_thang({"month": "2026-08", "lineCode": "L9", "a": 0, "b": 0}))

# ------------------------------------------------------------------ B. kiem_so ngay ten thang
print("B. kiem_so ngay ten thang tieng Anh")
for s in ("Oct 14, 2026", "14 Oct 2026", "September 9", "Sept. 9th", "14 October", "on Dec 1 2026",
          "10월 14일", "Oct 14", "OCTOBER 3, 2026", "ngày 9 tháng 9"):
    r = K.kiem("Report for %s." % s, "", {})
    check("B1 khong gan co: %r" % s, r["so_la"] == [], r)
for s, bia in (("On Oct 14, 2026 line L1 made 777 units.", "777"), ("14 Oct 2026: 35 lỗi", "35"),
               ("Oct 45 units", "45"), ("October 2026 made 14", "14"), ("Oct 14.5 hours", "14.5"),
               ("oct 32", "32"), ("5 may", "5")):
    r = K.kiem(s, "", {})
    check("B2 so bia canh thang van bi bat: %r -> %s" % (s, bia), bia in [x["gia_tri"] for x in r["so_la"]], r)
r = K.kiem("Oct 14, 2026 L1 làm 500", "", {"rows": [[{"q": 500}]]})
# GS E308: since B58 (6df1724c) the time reader parses 'Oct 14, 2026' as one date, so the
# whole span is excluded as 'moc_ky'; exactly that label, so a B58 regression turns this red.
check("B3 so dung khong co, ngay khong co", r["so_la"] == [] and any(x["gia_tri"] == "Oct 14, 2026" and x["ly_do"] == "moc_ky" for x in r["loai_tru"]), r)
# Chu cai ben trong tu khac khong bi coi la ten thang ("doctor 14", "decimal 9")
r = K.kiem("doctor 14, decimal 9, mars 3", "", {})
check("B4 tu chua 'oct'/'dec'/'mar' khong la ten thang", sorted(x["gia_tri"] for x in r["so_la"]) == ["14", "3", "9"], r)
# ReDoS / chuoi lon
t0 = time.process_time()
for x in ("Oct " * 20000, "1 Oct " * 10000, "oct" + " ," * 20000 + "1", "Oct" + " " * 20000 + "14",
          "september" * 5000, "1" * 20000 + " Oct", "Oct " + "1" * 20000):
    K.kiem(x, "", {})
dt = time.process_time() - t0
check("B5 ReDoS: 7 chuoi lon < 6 s tong (%.2f)" % dt, dt < 6.0, dt)
# Khong them regex thoi gian vao kiem_so.py: ten thang lay tu bang cua trung tam thoi gian
src = open(os.path.join(os.path.dirname(__file__), "..", "app", "ai", "kiem_so.py"), encoding="utf-8").read()
check("B6 dung _MONTH_NAMES cua time_expressions", "from app.planner.time_expressions import _MONTH_NAMES" in src)
_dong_rx = [ln.lower() for ln in src.splitlines() if "re.compile" in ln or "re.search" in ln or "re.match" in ln]
check("B7 khong viet ten thang trong regex kiem_so",
      not [ln for ln in _dong_rx if any(t in ln for t in ("oct", "sept", "january", "dec"))], _dong_rx)

# ------------------------------------------------------------------ C. ban_ghi nhanh, so dung o dong cuoi
print("C. ban_ghi bang lon")
rows = [{"month": "2026-%02d" % (i % 12 + 1), "lineCode": "L%d" % (i % 30), "modelCode": "M%04d" % i,
         "totalPlanQty": 1000 + i, "totalActualQty": 900 + i, "Tỷ lệ đạt": "%.1f%%" % (50 + (i % 50)),
         "oee": round(40 + (i % 50) * 1.1, 2)} for i in range(2000)]
K.begin()
K.ban_ghi({"chat_text": "x 1", "planner_result": {"data": rows[:10]}}, "q", "r")  # am may (import)
tong_plan = sum(r["totalPlanQty"] for r in rows)
p = {"chat_text": "Dòng cuối kế hoạch 2.999, tổng kế hoạch %s, có 2.000 dòng." % format(tong_plan, ",").replace(",", "."),
     "planner_result": {"data": rows}}
K.begin()
t0 = time.process_time()
rec = K.ban_ghi(p, "q", "r")
dt = time.process_time() - t0
print("  ban_ghi 2000 dong: %.3f s" % dt)
check("C1 ban_ghi 2000 dong < 1,2 s (%.3f)" % dt, dt < 1.2, dt)
check("C2 o so dong 2000 (2.999), tong cot, so dong deu co nguon", rec and rec["so_la_tong"] == 0, rec)
check("C3 ban ghi giu dang", rec and set(rec) == {"request_id", "answer_kind", "nguon", "cau_hoi", "so_cau",
                                                  "so_la_tong", "so_la", "loai_tru",
                                                  "ky_thuat"}, rec)  # B65-4d them ky_thuat
p2 = {"chat_text": "Kế hoạch 123.457 là bịa.", "planner_result": {"data": rows}}
K.begin()
rec = K.ban_ghi(p2, "q", "r")
check("C4 so bia van bi bat tren bang lon", rec and rec["so_la_tong"] == 1, rec)
check("C5 MAX_DONG_CHI_TIET = 300, MAX_DONG giu 2000", K.MAX_DONG_CHI_TIET == 300 and K.MAX_DONG == 2000)

# ------------------------------------------------------------------ D. efficiency (KHONG CHAC — chi in)
print("D. efficiency (hien trang, khong kiem)")
reg = DomainRegistry()
for q in ("cost efficiency tháng 9", "energy efficiency tháng 9", "fuel efficiency of line 1"):
    print("  KHONG CHAC: %r -> entity %s, metrics %s (ontology khong co loai tru synonym)"
          % (q, reg.canonical_entity(q), reg.parse_metrics(q)))

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
