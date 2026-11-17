# -*- coding: utf-8 -*-
"""Test don vi 3.2 G1 cho app.planner.kieu_thoi_gian (tach gio/ngay da ngon ngu, _giai_khung module).
Ky vong lay tu de bai / docstring bo chap nhan, khong sao chep bang cua san pham.
Chay: python tests/test_kieu_thoi_gian.py (tu Backend, python cua .venv)."""
import asyncio
import copy
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import kieu_thoi_gian as KT  # noqa: E402

VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 21)


def bg(gio="10:30"):
    return datetime(2026, 10, 21, int(gio[:2]), int(gio[3:5]), tzinfo=VN)


fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def la_hoi_lai(r, ly_do=None):
    return type(r).__name__ == "HoiLai" and (ly_do is None or getattr(r, "ly_do", None) == ly_do)


# ---- tach gio (chi chu so + don vi, khong mau cau)
check("gio '6 gio'", KT._parse_gio("6 gio") == "06:00", KT._parse_gio("6 gio"))
check("gio '18h30'", KT._parse_gio("18h30") == "18:30")
check("gio '6:30'", KT._parse_gio("6:30") == "06:30")
check("gio '8 AM'", KT._parse_gio("8 AM") == "08:00")
check("gio '9pm'", KT._parse_gio("9pm") == "21:00")
check("gio '12 AM'", KT._parse_gio("12 AM") == "00:00")
check("gio '6' + don vi Han (escape)", KT._parse_gio("6\uc2dc") == "06:00", KT._parse_gio("6\uc2dc"))
check("gio '6' + phut Han (escape)", KT._parse_gio("6\uc2dc30\ubd84") == "06:30")
# ---- dau buoi dung TRUOC so (MUSE-32-G1v2): cung nghia am/pm, khac vi tri; sau so da co o tren
check("gio dau buoi truoc Han pm 2 gio (escape)", KT._parse_gio("\uc624\ud6c4 2\uc2dc") == "14:00")
check("gio dau buoi truoc Han am 8 gio (escape)", KT._parse_gio("\uc624\uc804 8\uc2dc") == "08:00")
check("gio dau buoi truoc Han pm 2 gio 30 phut (escape)", KT._parse_gio("\uc624\ud6c4 2\uc2dc30\ubd84") == "14:30")
check("gio dau buoi truoc Han pm khong khoang (escape)", KT._parse_gio("\uc624\ud6c42\uc2dc") == "14:00")
check("gio dau buoi truoc Han am 12 gio (escape)", KT._parse_gio("\uc624\uc804 12\uc2dc") == "00:00")
check("gio dau buoi truoc Han pm 12 gio (escape)", KT._parse_gio("\uc624\ud6c4 12\uc2dc") == "12:00")
check("gio dau buoi truoc en 'pm 2'", KT._parse_gio("pm 2") == "14:00")
check("gio dau buoi truoc en 'am 8'", KT._parse_gio("am 8") == "08:00")
check("gio dau buoi truoc Han pm 13 gio -> None", KT._parse_gio("\uc624\ud6c4 13\uc2dc") is None)
check("gio khong so -> None", KT._parse_gio("vai gio") is None)
check("gio don vi ngay -> None", KT._parse_gio("3 ngay") is None)
check("gio 25h -> None", KT._parse_gio("25h") is None)

# ---- tach ngay / ky_lich
r = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "hom nay", "don_vi": "ngay", "vi_tri": "nay"}, HOM_NAY, bg(), "san_xuat")
check("ky_lich SX ngay nay co 06:00", isinstance(r, dict) and r.get("gio_tu") == "06:00" and (r["from"], r["to"]) == ("2026-10-21", "2026-10-21"), r)
r = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "hom nay", "don_vi": "ngay", "vi_tri": "nay"}, HOM_NAY, bg(), "kho")
check("ky_lich kho khong gio_tu", isinstance(r, dict) and r.get("gio_tu") in (None, ""), r)
r = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "thang nay", "don_vi": "thang", "vi_tri": "nay"}, HOM_NAY, bg(), "san_xuat")
check("ky_lich thang nay cat tai hom nay", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-10-01", "2026-10-21"), r)
r = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "thang nay", "don_vi": "thang", "vi_tri": "nay"}, HOM_NAY, bg(), "ke_hoach")
check("ky_lich ke hoach du thang", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-10-01", "2026-10-31"), r)
r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21/10"}, HOM_NAY, bg(), "san_xuat")
check("ngay_ten slash d/m", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-10-21", "2026-10-21"), r)
r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "Oct 5", "ngay_nguyen_van": "Oct 5", "thang_nguyen_van": "Oct"}, HOM_NAY, bg(), "san_xuat")
check("ngay_ten ten thang EN", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-10-05", "2026-10-05"), r)
r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "thang 12", "thang_nguyen_van": "thang 12"}, date(2027, 1, 10), bg(), "san_xuat")
check("ngay_ten thang 12 hoi o thang 1 -> nam truoc", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-12-01", "2026-12-31"), r)

# ---- thieu nam theo loai so (Q1, chu SP 28/10): 1 cho suy nam, doc nam_thieu tu ontology
r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "15/11", "ngay_nguyen_van": "15/11"}, HOM_NAY, bg(), "ke_hoach")
check("ngay_ten ke_hoach 15/11 -> tuong lai gan 2026", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-11-15", "2026-11-15"), r)
r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "thang 1", "thang_nguyen_van": "thang 1"}, date(2026, 12, 20), bg(), "ke_hoach")
check("ngay_ten ke_hoach thang 1 o 20/12 -> 2027-01", isinstance(r, dict) and (r["from"], r["to"]) == ("2027-01-01", "2027-01-31"), r)
r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "29/2", "ngay_nguyen_van": "29/2"}, HOM_NAY, bg(), "ke_hoach")
check("ngay_ten ke_hoach 29/2 -> nam nhuan gan nhat hai phia 2028", isinstance(r, dict) and (r["from"], r["to"]) == ("2028-02-29", "2028-02-29"), r)
r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "1/6", "ngay_nguyen_van": "1/6"}, date(2027, 12, 1), bg(), "ke_hoach")
check("ngay_ten ke_hoach 1/6 cach deu -> nam_mo_ho", la_hoi_lai(r, "nam_mo_ho"), r)
r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "1/6", "ngay_nguyen_van": "1/6"}, date(2027, 12, 1), bg(), "san_xuat")
check("ngay_ten san_xuat 1/6 cung cau -> qua khu 2027", isinstance(r, dict) and (r["from"], r["to"]) == ("2027-06-01", "2027-06-01"), r)
r = KT.doi_moc({"kieu": "khoang", "nguyen_van": "tu 15/11 den 20/11", "tu": {"kieu": "ngay_ten", "nguyen_van": "15/11", "ngay_nguyen_van": "15/11"}, "den": {"kieu": "ngay_ten", "nguyen_van": "20/11", "ngay_nguyen_van": "20/11"}}, HOM_NAY, bg(), "ke_hoach")
check("khoang ke_hoach khung con ngay_ten thieu nam -> 2026-11", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-11-15", "2026-11-20"), r)

# ---- _giai_khung cap module (thuan, khong MES)
LICH_TRONG = {HOM_NAY: {"doan": [], "dau_ca_ngay_lich": [], "ghi_chu": []}}
d, tu, den, khung = KT.giai_khung("dau_ca", "bay_gio", bg(), lich=LICH_TRONG[HOM_NAY], ngay=HOM_NAY)
check("giai_khung dau_ca lich trong -> 06:00 mac_dinh", (d, tu, den, khung["nguon"]) == (HOM_NAY, "06:00", "10:30", "mac_dinh"), (d, tu, den, khung))
d, tu, den, khung = KT.giai_khung("2026-10-21T08:00", "2026-10-21T10:00", bg())
check("giai_khung ISO -> khong goi lich", (d, tu, den, khung) == (HOM_NAY, "08:00", "10:00", None), (d, tu, den, khung))
try:
    KT.giai_khung("2026-10-21T10:00", "2026-10-21T08:00", bg())
    check("giai_khung dao -> HoiLai", False)
except Exception as e:
    check("giai_khung dao -> HoiLai khung_dao", type(e).__name__ == "HoiLai" and getattr(e, "ly_do", None) == "khung_dao", e)

# ---- trong_ngay / ca / gan_day / khoang qua doi_moc
tg = {"kieu": "trong_ngay", "nguyen_van": "tu 6 gio den 9 gio hom qua", "ngay": {"vi_tri": "truoc"}, "bat_dau": "gio", "ket_thuc": "gio", "gio_bat_dau_nguyen_van": "6 gio", "gio_ket_thuc_nguyen_van": "9 gio"}
r = KT.doi_moc(tg, HOM_NAY, bg(), "san_xuat")
check("trong_ngay gio hom qua", isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den")) == ("2026-10-20", "2026-10-20", "06:00", "09:00"), r)
UTC = timezone.utc
lich_ca = {date(2026, 10, 20): {"doan": [{"bat_dau": datetime(2026, 10, 20, 13, 0, tzinfo=UTC), "ket_thuc": datetime(2026, 10, 20, 22, 0, tzinfo=UTC), "ca": "D001002", "ten_ca": "SHIFT 2"}]}}
r = KT.doi_moc({"kieu": "ca", "nguyen_van": "ca 2 hom qua", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "truoc"}}, HOM_NAY, bg(), "san_xuat", lich=lich_ca)
check("ca 2 hom qua qua nua dem", isinstance(r, dict) and (r["from"], r["to"], r.get("gio_tu"), r.get("gio_den")) == ("2026-10-20", "2026-10-21", "20:00", "05:00"), r)
r = KT.doi_moc({"kieu": "ca", "nguyen_van": "ca 2 hom qua", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "truoc"}}, HOM_NAY, bg(), "san_xuat")
check("ca khong lich -> HoiLai", la_hoi_lai(r), r)
r = KT.doi_moc({"kieu": "gan_day", "nguyen_van": "3 ngay gan day", "don_vi": "ngay", "so_nguyen_van": "3 ngay"}, HOM_NAY, bg(), "san_xuat")
check("gan_day 3 ngay", isinstance(r, dict) and (r["from"], r["to"]) == ("2026-10-19", "2026-10-21"), r)
r = KT.doi_moc({"kieu": "khoang", "nguyen_van": "tu thang nay den thang truoc", "tu": {"kieu": "ky_lich", "nguyen_van": "thang nay", "don_vi": "thang", "vi_tri": "nay"}, "den": {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}}, HOM_NAY, bg(), "san_xuat")
check("khoang dao -> khung_dao", la_hoi_lai(r, "khung_dao"), r)

# ---- rac vao, khong nem ngoai le, khong sua dau vao
for rac, ten in ((None, "None"), ({}, "dict rong"), ("ky_lich", "chuoi"), ({"kieu": "ky_lich", "nguyen_van": "x", "vi_tri": "nay"}, "thieu don_vi")):
    try:
        rr = KT.doi_moc(rac, HOM_NAY, bg(), "san_xuat")
        check("rac %s -> HoiLai" % ten, la_hoi_lai(rr), rr)
    except Exception as e:
        check("rac %s -> khong nem" % ten, False, e)
rr = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "hom nay", "don_vi": "ngay", "vi_tri": "nay"}, HOM_NAY, bg(), "bia")
check("rac loai_so la -> HoiLai", la_hoi_lai(rr), rr)
tg0 = {"kieu": "ky_lich", "nguyen_van": "hom nay", "don_vi": "ngay", "vi_tri": "nay"}
tg1 = copy.deepcopy(tg0)
KT.doi_moc(tg0, HOM_NAY, bg(), "san_xuat")
check("doi_moc khong sua dau vao", tg0 == tg1, tg0)

# ---- dem_serial_service.giai_khung cap module: ISO thi khong goi lich MES
from app.adapters import dem_serial_service as DS  # noqa: E402


class _SvcGia:
    def __init__(self):
        self.goi = 0

    async def lich_hom_nay(self, *a, **k):
        self.goi += 1
        return {"doan": []}


_svc = _SvcGia()
d, tu, den, khung = asyncio.run(DS.giai_khung("2026-10-21T08:00", "2026-10-21T10:00", _svc, "TMS", "tok"))
check("dem giai_khung ISO khong goi lich", (d, tu, den, khung, _svc.goi) == (HOM_NAY, "08:00", "10:00", None, 0), (d, tu, den, khung, _svc.goi))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)

