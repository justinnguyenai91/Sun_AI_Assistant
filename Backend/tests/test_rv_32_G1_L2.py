# -*- coding: utf-8 -*-
"""REVIEW MUSE-R-32-G1 (M2 cham cheo MUSE-32-G1-L2, khong sua san pham).
Chi test hanh vi doi_moc (khong chep regex/bang cua san pham). Chu tieng Han
trong file nay chi o dang escape uXXXX (ratchet bai59: khong co chu Han tho trong .py).
Chay: cd Backend && python3 tests/test_rv_32_G1_L2.py ; doi 0 khi moi kiem xanh.
Tren ma cua bai (nhanh cham): 3 kiem dau DO, cac kiem doi chung va diem bien xanh."""
import io
import os
import sys
from datetime import date, datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

try:
    from app.planner.kieu_thoi_gian import doi_moc, HoiLai
except Exception as e:  # module chua co (ban goc): DO ro rang nhu test chap nhan
    print("DO  app.planner.kieu_thoi_gian.doi_moc CHUA CO (%s)" % type(e).__name__)
    print("TONG: 0 kiem, 1 sai")
    sys.exit(1)

VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 21)


def bg(hhmm, ngay=HOM_NAY):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(ngay.year, ngay.month, ngay.day, h, m, tzinfo=VN)


fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def trong(ngay_vi_tri, bd, kt, gbd=None, gkt=None):
    t = {"kieu": "trong_ngay", "nguyen_van": "x", "ngay": {"vi_tri": ngay_vi_tri},
         "bat_dau": bd, "ket_thuc": kt}
    if gbd:
        t["gio_bat_dau_nguyen_van"] = gbd
    if gkt:
        t["gio_ket_thuc_nguyen_van"] = gkt
    return t


def is_hoilai(r):
    return isinstance(r, HoiLai)


# --- LOI 1 (THAT): gio tieng Han co danh dau buoi (tuong duong am/pm) bi hoi lai.
# Chuoi gio dung escape: \uC624\uD6C4 = danh dau buoi chieu (pm), \uC624\uC804 = buoi sang (am),
# \uC2DC = don vi gio, \uBD84 = don vi phut. Ky vong tinh tay, giong lop 8am/8pm da co trong bo chap nhan.
PM = "\uC624\uD6C4"
AM = "\uC624\uC804"
SI = "\uC2DC"
PHUT = "\uBD84"
r = doi_moc(trong("truoc", "gio", "gio", PM + " 2" + SI, PM + " 5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko pm 2-5 gio hom qua", isinstance(r, dict) and r.get("from") == "2026-10-20" and r.get("to") == "2026-10-20" and r.get("gio_tu") == "14:00" and r.get("gio_den") == "17:00", r)
r = doi_moc(trong("nay", "gio", "bay_gio", AM + " 8" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko am 8 gio toi bay gio", isinstance(r, dict) and r.get("from") == "2026-10-21" and r.get("gio_tu") == "08:00" and r.get("gio_den") == "10:30", r)
r = doi_moc(trong("truoc", "gio", "gio", PM + " 2" + SI + " 30" + PHUT, PM + " 5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko pm 2 gio 30 - 5 gio hom qua", isinstance(r, dict) and r.get("gio_tu") == "14:30" and r.get("gio_den") == "17:00", r)

# --- Doi chung: cung lop nhung da xanh tren ma cua bai (test nay khong phai luc nao cung do).
r = doi_moc(trong("truoc", "gio", "gio", "2pm", "5pm"), HOM_NAY, bg("10:30"), "san_xuat")
check("doi chung en pm 2-5 gio", isinstance(r, dict) and r.get("gio_tu") == "14:00" and r.get("gio_den") == "17:00", r)
r = doi_moc(trong("truoc", "gio", "gio", "2" + SI, "5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("doi chung ko gio tran 2-5 gio", isinstance(r, dict) and r.get("gio_tu") == "02:00" and r.get("gio_den") == "05:00", r)

# --- Diem bien de-bai review (5): phai HoiLai hoac ket qua dung, khong nem ngoai le khac.
r = doi_moc({"kieu": "ngay_ten", "nguyen_van": "29/2/2023", "ngay_nguyen_van": "29/2", "nam_nguyen_van": "2023"}, HOM_NAY, bg("10:30"), "san_xuat")
check("bien 29/2 nam khong nhuan -> HoiLai", is_hoilai(r), r)
r = doi_moc(trong("nay", "dau_ca", "bay_gio"), HOM_NAY, bg("02:00"), "san_xuat")
check("bien qua nua dem 02:00 dau_ca -> HoiLai", is_hoilai(r), r)
r = doi_moc({"kieu": "trong_ngay", "nguyen_van": "x", "ngay": {"a": {"b": {"c": [1, 2, {"d": None}]}}}, "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "8h", "gio_ket_thuc_nguyen_van": "10h"}, HOM_NAY, bg("10:30"), "san_xuat")
check("bien rac long sau -> HoiLai", is_hoilai(r), r)
r = doi_moc({"kieu": "gan_day", "nguyen_van": "x", "don_vi": "thang", "so_nguyen_van": "1 thang"}, date(2026, 3, 31), bg("10:30", date(2026, 3, 31)), "san_xuat")
# E300 GS E541 Q2: direct gan_day frame is the counted N-units scope, so
# E483 +1 day applies: 31/3 back 1 month clamps to 28/2, +1 day -> 01/3.
check("bien 31/3 lui 1 thang -> 01/3", isinstance(r, dict) and r.get("from") == "2026-03-01" and r.get("to") == "2026-03-31", r)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
