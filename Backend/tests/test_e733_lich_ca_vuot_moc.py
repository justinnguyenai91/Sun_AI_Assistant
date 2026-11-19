# -*- coding: utf-8 -*-
"""E733 (GS E733; nguon CAN-S2 M4 E730 V1) — tai hien, CHI DOC: hai doan lich
bi `lich_ca.doan_tu_api` BO khoi `doan` cua ngay SX D = 2026-10-21 vi cua so
[0, 1440] phut tinh tu moc 06:00 D.

Ky vong viet TAY tu de bai E733 (khong sao luat san pham):
  (A) Ca K2 (SHIFT 2) 20:00 D -> 08:00 D+1, dang ky workDate = D, hai doan
      20:00 -> 00:30 D+1 va 00:30 -> 08:00 D+1. Doan 2 co den that =
      1560 phut tu moc (> 1440) nen bi bo (bo_vuot); doan 1 giu 840 -> 1110
      = 270 phut. Tong phut `doan` cua ca = 270 thay vi 720 that.
  (B) Ca K1 (SHIFT 1) 05:00 -> 13:00 workDate = D: _vi_tri dat 05:00 thanh
      1380 phut (05:00 D+1 trong cua so) nen den 13:00 khong dat duoc sau
      tu -> ca doan bi bo, `doan` rong. Gio that phai la tu = -60, den = 420,
      480 phut (ca bat dau trong [00:00 D, 06:00 D) hop le tu gio that).

Test nay in HANH VI HIEN TAI va danh dau 'E733 hien tai': no DAT tren goc
8cb5918d4405 va se DO o bat ky ban nao giu doan that — khi do S2 cap nhat
test theo quyet dinh sua. KHONG viet ky vong sua o day.

Khoa rieng `dau_ca_ngay_lich` / `ket_ca_ngay_lich` van mang gio that cua ca
ca hai ca (da kiem o cac bo E711/B99) — ghi lai o day de thay ro loi chi o
khoa `doan` / `phut`, khong phai o gio dau/ket ca.

Chay: python3 tests/test_e733_lich_ca_vuot_moc.py (tu Backend).
Khong mang, khong DB, 0$.
"""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
FAILS = []
COUNT = [0]


def check(name, cond, detail=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


D = date(2026, 10, 21)
D1 = D + timedelta(days=1)


def seg(line, code, name, start_day, start_hhmm, end_day, end_hhmm, work_day):
    """Mot doan lich API gia nhu MES that: startDateTime/endDateTime la UTC
    day du, startTime/endTime la gio trong ngay UTC, workDate rieng."""
    a = datetime(start_day.year, start_day.month, start_day.day,
                 int(start_hhmm[:2]), int(start_hhmm[3:5]), tzinfo=VN)
    b = datetime(end_day.year, end_day.month, end_day.day,
               int(end_hhmm[:2]), int(end_hhmm[3:5]), tzinfo=VN)
    return {"workDate": work_day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.astimezone(UTC).strftime("%H:%M:%S"),
            "endTime": b.astimezone(UTC).strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def at(day, hh, mm=0):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN)


# --------------------------------------------------------------- chung:
# doan nam gon trong cua so ngay SX van giu nguyen (chung bo dung lich gia).
CHUNG = [seg("CA01", "D001001", "SHIFT 1", D, "08:00", D, "17:00", D)]
r = lich_ca.doan_tu_api(CHUNG, D)
check("chung E733: doan 08:00-17:00 giu nguyen tu/den/phut = 120/660/540",
      [(x["tu"], x["den"], x["phut"]) for x in r["doan"]] == [(120.0, 660.0, 540.0)],
      [(x["tu"], x["den"], x["phut"]) for x in r["doan"]])

# --------------------------------------------------------------- (A) ca dem
# vuot moc 06:00 D+1: doan 2 bi bo.
A = [seg("CA01", "D001002", "SHIFT 2", D, "20:00", D1, "00:30", D),
     seg("CA01", "D001002", "SHIFT 2", D1, "00:30", D1, "08:00", D)]
rA = lich_ca.doan_tu_api(A, D)
check("(A) E733 hien tai: chi doan 1 con trong 'doan' (840->1110, 270 phut)",
      [(x["ten_ca"], x["tu"], x["den"], x["phut"]) for x in rA["doan"]]
      == [("SHIFT 2", 840.0, 1110.0, 270.0)], rA["doan"])
check("(A) E733 hien tai: doan 2 (00:30->08:00 D+1, den that 1560) bi bo",
      all(x["den"] <= 1440 for x in rA["doan"]) and len(rA["doan"]) == 1, rA["doan"])
check("(A) E733 hien tai: ghi_chu bao 1 doan khong dat duoc trong ngay SX",
      any("1 đoạn lịch không đặt được" in g for g in rA["ghi_chu"]), rA["ghi_chu"])
check("(A) E733 hien tai: tong phut doan cua ca = 270 (that: 720)",
      sum(x["phut"] for x in rA["doan"]) == 270.0, rA["doan"])
check("(A) khoa rieng van dung: dau ca 20:00 D, ket ca that 08:00 D+1",
      [(x["ten_ca"], x["bat_dau"]) for x in rA["dau_ca_ngay_lich"]]
      == [("SHIFT 2", at(D, 20).astimezone(UTC))]
      and [(x["ten_ca"], x["ket_thuc"]) for x in rA["ket_ca_ngay_lich"]]
      == [("SHIFT 2", at(D1, 8).astimezone(UTC))],
      (rA["dau_ca_ngay_lich"], rA["ket_ca_ngay_lich"]))
pl = lich_ca.phut_lam(rA, at(D, 21))
check("(A) E733 hien tai: phut_lam 21:00 D -> da_qua/tong = 60/270 (tong that 720)",
      (pl["da_qua"], pl["tong"], pl["ca_hien_tai"]) == (60.0, 270.0, "SHIFT 2"), pl)
pl = lich_ca.phut_lam(rA, at(D1, 7))
check("(A) E733 hien tai: phut_lam 07:00 D+1 (trong doan 2 that) -> ngoai ca, 0 phut",
      (pl["da_qua"], pl["tong"], pl["ca_hien_tai"]) == (0.0, 0.0, None), pl)

# --------------------------------------------------------------- (B) ca som
# 05:00 truoc moc 06:00: ca doan bi bo het.
B = [seg("CA01", "D001001", "SHIFT 1", D, "05:00", D, "13:00", D)]
rB = lich_ca.doan_tu_api(B, D)
check("(B) E733 hien tai: 'doan' rong — ca 05:00-13:00 bi bo het",
      rB["doan"] == [], rB["doan"])
check("(B) E733 hien tai: ghi_chu bao 1 doan khong dat duoc trong ngay SX",
      any("1 đoạn lịch không đặt được" in g for g in rB["ghi_chu"]), rB["ghi_chu"])
check("(B) khoa rieng van dung: dau ca 05:00 D, ket ca 13:00 D",
      [(x["ten_ca"], x["bat_dau"]) for x in rB["dau_ca_ngay_lich"]]
      == [("SHIFT 1", at(D, 5).astimezone(UTC))]
      and [(x["ten_ca"], x["ket_thuc"]) for x in rB["ket_ca_ngay_lich"]]
      == [("SHIFT 1", at(D, 13).astimezone(UTC))],
      (rB["dau_ca_ngay_lich"], rB["ket_ca_ngay_lich"]))
pl = lich_ca.phut_lam(rB, at(D, 9))
check("(B) E733 hien tai: phut_lam 09:00 D -> 0 phut, ngoai ca (that: trong ca 05:00-13:00)",
      (pl["da_qua"], pl["tong"], pl["ca_hien_tai"]) == (0.0, 0.0, None), pl)
nh = lich_ca.nhip_ngay(rB, at(D, 9))
check("(B) E733 hien tai: nhip_ngay 09:00 D -> {} (khong co phut ke hoach)",
      nh == {}, nh)

print(("CO LOI - %d loi / %d ca" % (len(FAILS), COUNT[0])) if FAILS else ("DAT - 0 loi / %d ca" % COUNT[0]))
sys.exit(1 if FAILS else 0)
