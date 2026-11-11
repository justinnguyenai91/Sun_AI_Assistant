# -*- coding: utf-8 -*-
"""E138 H-2 — day_so_far_args: khung chi dung hom nay, khong gio -> args dem tu dau ca.
Ky vong viet tay tu de-bai: hom nay khong gio -> dict; hom qua -> None; hom nay 8h-10h -> None;
tuan nay -> None; ba ngon ngu (vi/en/ko) theo dang khung LLM, khong theo cau.
Chay:  python tests/test_e138h2_day_so_far.py   (tu thu muc Backend).
"""
import copy
import io
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402

VN = gio_vn.VN
HOM_NAY = date(2026, 11, 11)
DICT = {"bat_dau": "dau_ca", "ket_thuc": "bay_gio"}

total = 0
fails = 0


def check(name, cond, detail=None):
    global total, fails
    total += 1
    if not cond:
        fails += 1
        print("  SAI: %s%s" % (name, "" if detail is None else " -> %r" % (detail,)))


def kl(nv, don_vi, vi_tri):
    return {"kieu": "ky_lich", "nguyen_van": nv, "don_vi": don_vi, "vi_tri": vi_tri}


def trong(nv, ngay, bd, kt, gbd=None, gkt=None):
    t = {"kieu": "trong_ngay", "nguyen_van": nv, "ngay": {"vi_tri": ngay}, "bat_dau": bd, "ket_thuc": kt}
    if gbd:
        t["gio_bat_dau_nguyen_van"] = gbd
    if gkt:
        t["gio_ket_thuc_nguyen_van"] = gkt
    return t


def nt(nv, **k):
    return dict({"kieu": "ngay_ten", "nguyen_van": nv}, **k)


CHO_DICT = [
    ("hom nay vi (ky_lich)", kl("hôm nay", "ngay", "nay")),
    ("hom nay en (ky_lich)", kl("today", "ngay", "nay")),
    ("hom nay ko (ky_lich)", kl("오늘", "ngay", "nay")),
    ("tu sang vi", trong("từ sáng tới giờ", "nay", "dau_ca", "bay_gio")),
    ("tu sang en", trong("from this morning", "nay", "dau_ca", "bay_gio")),
    ("tu sang ko", trong("오늘 아침부터 지금까지", "nay", "dau_ca", "bay_gio")),
    ("sang nay dau_ngay_lam_viec", trong("sáng nay", "nay", "dau_ngay_lam_viec", "bay_gio")),
    ("ket_thuc trong (= bay_gio)", trong("hôm nay", "nay", "dau_ca", "")),
    ("ngay_ten dung hom nay", nt("11/11/2026", ngay_nguyen_van="11", thang_nguyen_van="11", nam_nguyen_van="2026")),
    ("ngay_ten hom nay thieu nam", nt("11/11", ngay_nguyen_van="11", thang_nguyen_van="11")),
]
for ten, khung in CHO_DICT:
    check(ten, KT.day_so_far_args(khung, HOM_NAY) == DICT, KT.day_so_far_args(khung, HOM_NAY))

check("hom_nay dang datetime van nhan", KT.day_so_far_args(kl("hôm nay", "ngay", "nay"), datetime(2026, 11, 11, 10, 30, tzinfo=VN)) == DICT)

CHO_NONE = [
    ("hom qua (ky_lich)", kl("hôm qua", "ngay", "truoc")),
    ("hom qua (trong_ngay)", trong("hôm qua", "truoc", "dau_ca", "bay_gio")),
    ("hom kia", kl("hôm kia", "ngay", "truoc_nua")),
    ("hom nay 8h-10h", trong("08:00 - 10:00 hôm nay", "nay", "gio", "gio", "08:00", "10:00")),
    ("hom nay tu dau_ca den 10 gio", trong("từ sáng đến 10 giờ hôm nay", "nay", "dau_ca", "gio", None, "10 giờ")),
    ("dau_ca nhung gio_bat_dau co gio", trong("từ 8 giờ sáng tới giờ", "nay", "dau_ca", "bay_gio", "8 giờ")),
    ("tuan nay", kl("tuần này", "tuan", "nay")),
    ("thang nay", kl("tháng này", "thang", "nay")),
    ("nam nay", kl("năm nay", "nam", "nay")),
    ("gan 3 ngay", {"kieu": "gan_day", "nguyen_van": "3 ngày qua", "don_vi": "ngay", "so_nguyen_van": "3 ngày"}),
    ("khoang tuan truoc den hom nay", {"kieu": "khoang", "nguyen_van": "từ tuần trước đến hôm nay",
                                       "tu": kl("tuần trước", "tuan", "truoc"), "den": kl("hôm nay", "ngay", "nay")}),
    ("tu dau thang den nay", {"kieu": "tu_moc_den_nay", "nguyen_van": "từ đầu tháng đến nay", "moc": kl("đầu tháng", "thang", "nay")}),
    ("ngay_ten hom qua", nt("10/11/2026", ngay_nguyen_van="10", thang_nguyen_van="11", nam_nguyen_van="2026")),
    ("ngay_ten thang nay", nt("11/2026", thang_nguyen_van="11", nam_nguyen_van="2026")),
    ("ca cu the hom nay", {"kieu": "ca", "nguyen_van": "ca 1 hôm nay", "ngay": {"vi_tri": "nay"}, "ca_nguyen_van": "ca 1"}),
    ("current_shift (co the bat dau tu hom qua)", trong("ca hiện tại", "nay", "current_shift", "bay_gio")),
    ("het_ca (ket_thuc khong phai bay_gio)", trong("từ sáng đến hết ca", "nay", "dau_ca", "het_ca")),
    ("trong_ngay thieu bat_dau", {"kieu": "trong_ngay", "nguyen_van": "hôm nay", "ngay": {"vi_tri": "nay"}, "ket_thuc": "bay_gio"}),
    ("trong_ngay ngay la ngay_ten hom qua", {"kieu": "trong_ngay", "nguyen_van": "hôm qua từ sáng",
                                              "ngay": {"kieu": "ngay_ten", "ngay_nguyen_van": "10", "thang_nguyen_van": "11", "nam_nguyen_van": "2026"},
                                              "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}),
    ("ky_lich don_vi la", kl("hôm nay", "khong", "nay")),
    ("kieu la", {"kieu": "la", "nguyen_van": "hôm nay"}),
    ("khung khong phai dict (chuoi)", "hôm nay"),
    ("khung None", None),
    ("khung dict rong", {}),
]
for ten, khung in CHO_NONE:
    check(ten, KT.day_so_far_args(khung, HOM_NAY) is None, KT.day_so_far_args(khung, HOM_NAY))

check("hom_nay None -> None", KT.day_so_far_args(kl("hôm nay", "ngay", "nay"), None) is None)
check("hom_nay chuoi -> None", KT.day_so_far_args(kl("hôm nay", "ngay", "nay"), "2026-11-11") is None)

_khung = trong("từ sáng tới giờ", "nay", "dau_ca", "bay_gio")
_ban = copy.deepcopy(_khung)
KT.day_so_far_args(_khung, HOM_NAY)
check("khong doi dau vao", _khung == _ban, _khung)

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)

