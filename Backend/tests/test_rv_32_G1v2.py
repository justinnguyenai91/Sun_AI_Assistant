# -*- coding: utf-8 -*-
"""REVIEW MUSE-R-32-G1v2 (M2 cham cheo MUSE-32-G1v2, khong sua san pham).
Chi test hanh vi doi_moc (khong chep regex/bang cua san pham). Chu tieng Han
chi o dang escape uXXXX (ratchet bai59). Ca bien cua de cham: 12 gio voi dau
buoi truoc/sau, dau buoi + phut, dau buoi khong co so, dau buoi o ca hai dau.
Chay: cd Backend && python3 tests/test_rv_32_G1v2.py ; doi 0 khi moi kiem xanh.
Tren ma cua bai (nhanh cham): moi kiem xanh (khong con loi)."""
import io
import os
import sys
from datetime import date, datetime, timezone, timedelta
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.planner.kieu_thoi_gian import doi_moc, HoiLai
VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 21)
def bg(hhmm, ngay=HOM_NAY):
    return datetime(ngay.year, ngay.month, ngay.day, int(hhmm[:2]), int(hhmm[3:5]), tzinfo=VN)
fails = total = 0
def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))
def trong(vi_tri, bd, kt, gbd=None, gkt=None):
    t = {"kieu": "trong_ngay", "nguyen_van": "x", "ngay": {"vi_tri": vi_tri}, "bat_dau": bd, "ket_thuc": kt}
    if gbd: t["gio_bat_dau_nguyen_van"] = gbd
    if gkt: t["gio_ket_thuc_nguyen_van"] = gkt
    return t
def is_hoilai(r):
    return isinstance(r, HoiLai)
PM = "\uC624\uD6C4"
AM = "\uC624\uC804"
SI = "\uC2DC"
PHUT = "\uBD84"
# 12 gio: dau buoi TRUOC (Han), ca hai dau khoang
r = doi_moc(trong("truoc", "gio", "gio", PM + " 12" + SI, PM + " 5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko pm 12-5 gio hom qua", isinstance(r, dict) and r.get("gio_tu") == "12:00" and r.get("gio_den") == "17:00", r)
r = doi_moc(trong("nay", "gio", "bay_gio", AM + " 12" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko am 12 gio toi bay gio", isinstance(r, dict) and r.get("gio_tu") == "00:00" and r.get("gio_den") == "10:30", r)
# 12 gio + phut, dau buoi truoc
r = doi_moc(trong("truoc", "gio", "gio", PM + " 12" + SI + " 30" + PHUT, PM + " 5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko pm 12 gio 30 - 5 gio", isinstance(r, dict) and r.get("gio_tu") == "12:30" and r.get("gio_den") == "17:00", r)
r = doi_moc(trong("nay", "gio", "bay_gio", AM + " 12" + SI + " 30" + PHUT), HOM_NAY, bg("10:30"), "san_xuat")
check("ko am 12 gio 30 toi bay gio", isinstance(r, dict) and r.get("gio_tu") == "00:30" and r.get("gio_den") == "10:30", r)
# 12 gio: dau buoi SAU (en) va dau truoc (en), ca hai dau
r = doi_moc(trong("truoc", "gio", "gio", "12am", "5am"), HOM_NAY, bg("10:30"), "san_xuat")
check("en 12am-5am", isinstance(r, dict) and r.get("gio_tu") == "00:00" and r.get("gio_den") == "05:00", r)
r = doi_moc(trong("truoc", "gio", "gio", "12pm", "5pm"), HOM_NAY, bg("10:30"), "san_xuat")
check("en 12pm-5pm", isinstance(r, dict) and r.get("gio_tu") == "12:00" and r.get("gio_den") == "17:00", r)
r = doi_moc(trong("truoc", "gio", "gio", "pm 12", "5pm"), HOM_NAY, bg("10:30"), "san_xuat")
check("en pm 12 truoc + 5pm sau", isinstance(r, dict) and r.get("gio_tu") == "12:00" and r.get("gio_den") == "17:00", r)
r = doi_moc(trong("truoc", "gio", "gio", "am 12", "5am"), HOM_NAY, bg("10:30"), "san_xuat")
check("en am 12 truoc + 5am sau", isinstance(r, dict) and r.get("gio_tu") == "00:00" and r.get("gio_den") == "05:00", r)
# Dau buoi + phut dang hai cham, ca hai dau
r = doi_moc(trong("truoc", "gio", "gio", PM + " 2:30", PM + " 5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko pm 2:30 - pm 5 gio", isinstance(r, dict) and r.get("gio_tu") == "14:30" and r.get("gio_den") == "17:00", r)
# Dau buoi o ca hai dau, khac nhau va giong nhau
r = doi_moc(trong("truoc", "gio", "gio", AM + " 11" + SI, PM + " 2" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko am 11 - pm 2", isinstance(r, dict) and r.get("gio_tu") == "11:00" and r.get("gio_den") == "14:00", r)
r = doi_moc(trong("truoc", "gio", "gio", AM + " 8" + SI, AM + " 10" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko am 8 - am 10", isinstance(r, dict) and r.get("gio_tu") == "08:00" and r.get("gio_den") == "10:00", r)
# Dau buoi khong co so -> HoiLai, khong nem ngoai le khac, khong ra gio sai
r = doi_moc(trong("truoc", "gio", "gio", PM, PM + " 5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko dau buoi khong so -> HoiLai", is_hoilai(r), r)
r = doi_moc(trong("truoc", "gio", "gio", "pm", "5pm"), HOM_NAY, bg("10:30"), "san_xuat")
check("en dau buoi khong so -> HoiLai", is_hoilai(r), r)
# Gio sai cung lop phai HoiLai chu khong ra gio sai
r = doi_moc(trong("truoc", "gio", "gio", PM + " 13" + SI, PM + " 5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko pm 13 gio -> HoiLai", is_hoilai(r), r)
r = doi_moc(trong("truoc", "gio", "gio", PM + " 2" + SI + " 70" + PHUT, PM + " 5" + SI), HOM_NAY, bg("10:30"), "san_xuat")
check("ko pm 2 gio 70 phut -> HoiLai", is_hoilai(r), r)
print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
