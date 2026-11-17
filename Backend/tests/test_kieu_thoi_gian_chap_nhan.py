# -*- coding: utf-8 -*-
"""3.2 (ATDD) - TEST CHAP NHAN tang 2 cua "kieu thoi gian": app.planner.kieu_thoi_gian.doi_moc. Viet TRUOC ma.
Tat dinh, 0 LLM / MES / DB / Redis / quota. Muse viet ma de cac ca nay XANH va KHONG duoc sua file nay.
Thiet ke: docs/phien/thiet-ke-3.2-kieu-thoi-gian.md (§3 tap 8 kieu, §5 tang 2). Nghiep vu: kho-du-lieu-MES H59 / H67 / M6.

HOP DONG (cho cac cho thiet ke chua noi ro, test chon nhu sau - xem bao cao ban giao):
  doi_moc(thoi_gian, hom_nay, bay_gio, loai_so, *, lich=None)
    thoi_gian : dict khung §2 (da qua kiem_khung)      hom_nay : datetime.date (ngay lich VN)
    bay_gio   : datetime co mui gio VN, cung ngay hom_nay
    loai_so   : "san_xuat" (truc ngay SX 06:00, H59/M6) | "kho" | "mua_hang" (ngay lich) | "ke_hoach" (ky mo lay DU ky, H67)
    lich      : tuy chon, dict {date: lich_ca.doan_tu_api(items, date)} - cung dang moc_tu_sang nhan. Vang / khong co ngay
                do -> dau_ca mac dinh 06:00 (B99); kieu `ca` thi tra HoiLai (cho 4.3).
  Tra dict {from, to (ngay ISO, gom ca hai dau), gio_tu?, gio_den? ("HH:MM"), do_chi_tiet, nguon}  HOAC mot HoiLai
  (type(r).__name__ == "HoiLai", co .ly_do). KHONG nem ngoai le voi dau vao rac.
  - Ky mo (thang nay, tuan nay, tu dau thang...): loai_so thuc te (san_xuat / kho / mua_hang) -> `to` cat tai hom_nay (H67);
    ke_hoach -> du ky.
  - Truc 06:00 chi cho san_xuat: ky_lich don vi `ngay` tra gio_tu "06:00"; kho / mua_hang KHONG co gio_tu.   # CHO-TRUC
  - Thieu nam (Q1, chu SP 28/10, TUY LOAI SO - khoa ontology khung.truc_ngay_loai_so.<loai>.nam_thieu): so thuc te
    (qua_khu_gan_nhat) -> lan gan nhat KHONG vuot hom_nay; ke_hoach (gan_nhat_hai_phia) -> lan xay ra GAN hom_nay nhat
    xet ca qua khu va tuong lai; hai phia cach deu nhau -> HoiLai(ly_do='nam_mo_ho'). "sang nay" = dau_ca -> bay_gio (CHO-Q2).
  - Tru lui thang: ngay khong co thi lui ve ngay cuoi thang (31/3 - 1 thang = 28/2).
Du lieu cau (vi / en / ko, gom chu Han) doc tu tests/du_lieu/cau_kieu_thoi_gian.yaml vi ratchet bai59 cam chu Han trong .py.

Neu module chua co: in MOT dong DO ro rang + so ca chua chay, thoat 1 (khong traceback).
Chay: python tests/test_kieu_thoi_gian_chap_nhan.py (tu Backend, python cua .venv)."""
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
import yaml  # noqa: E402

VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 21)      # thu Tu
BAY_GIO = "10:30"

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ---------------------------------------------------------------- lich ca gia (tai su dung fixture B99)
def _utc(ngay, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(ngay.year, ngay.month, ngay.day, h, m, tzinfo=VN).astimezone(timezone.utc)


def seg(line, ca_ma, ca_ten, tu, den, ngay, final="Y"):
    """Mot doan lich API gia (gio VN -> UTC nhu MES). den <= tu -> sang ngay hom sau. (Sao nguyen tu test_b99.)"""
    a, b = _utc(ngay, tu), _utc(ngay, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": ngay.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": final, "line": {"code": line}},
            "shift": {"code": ca_ma, "name": ca_ten},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def dung_lich_8h():
    from app.ai import lich_ca
    out = {}
    d = date(2026, 10, 18)
    while d <= date(2026, 10, 22):
        out[d] = lich_ca.doan_tu_api([seg("CA01", "D001001", "SHIFT 1", "08:00", "17:00", d),
                                      seg("CA01", "D001002", "SHIFT 2", "20:00", "05:00", d)], d)
        d += timedelta(days=1)
    return out


LICH = {"LICH_8H": dung_lich_8h(), "LICH_TRONG": {HOM_NAY: {"doan": [], "dau_ca_ngay_lich": [], "ghi_chu": []}},
        "LICH_LOI": {HOM_NAY: {"_loi": "mes"}}}


def hh(d, gio):
    return datetime(d.year, d.month, d.day, int(gio[:2]), int(gio[3:5]), tzinfo=VN)


# ---------------------------------------------------------------- kieu thoi gian ngan gon cho ca viet tay
def kl(nv, don_vi, vi_tri):
    return {"kieu": "ky_lich", "nguyen_van": nv, "don_vi": don_vi, "vi_tri": vi_tri}


def trong(nv, ngay, bd, kt, gbd=None, gkt=None):
    t = {"kieu": "trong_ngay", "nguyen_van": nv, "ngay": {"vi_tri": ngay}, "bat_dau": bd, "ket_thuc": kt}
    if gbd:
        t["gio_bat_dau_nguyen_van"] = gbd
    if gkt:
        t["gio_ket_thuc_nguyen_van"] = gkt
    return t


def gan(nv, don_vi, so):
    return {"kieu": "gan_day", "nguyen_van": nv, "don_vi": don_vi, "so_nguyen_van": so}


def nt(nv, **k):
    return dict({"kieu": "ngay_ten", "nguyen_van": nv}, **k)


# (ten, kieu_chinh, thoi_gian, boi_canh, ky_vong). ky_vong: {"from","to",...} hoac {"hoi_lai": True | ly_do}
VIET_TAY = [
    # ---- ky_lich: truc ngay theo loai so, ky mo cat / khong cat, ranh nam, nam nhuan
    ("ky_lich ngay nay: SX co truc 06:00", "ky_lich", kl("hôm nay", "ngay", "nay"), {},
     {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "06:00"}),
    ("ky_lich ngay nay: kho dung ngay lich, khong gio_tu", "ky_lich", kl("hôm nay", "ngay", "nay"), {"loai_so": "kho"},
     {"from": "2026-10-21", "to": "2026-10-21", "khong_gio_tu": True}),
    ("ky_lich ngay nay: mua hang dung ngay lich", "ky_lich", kl("hôm nay", "ngay", "nay"), {"loai_so": "mua_hang"},
     {"from": "2026-10-21", "to": "2026-10-21", "khong_gio_tu": True}),
    ("ky_lich thang nay: kho cat tai hom nay (H67)", "ky_lich", kl("tháng này", "thang", "nay"), {"loai_so": "kho"},
     {"from": "2026-10-01", "to": "2026-10-21"}),
    ("ky_lich thang nay: ke hoach lay du ky (H67)", "ky_lich", kl("tháng này", "thang", "nay"), {"loai_so": "ke_hoach"},
     {"from": "2026-10-01", "to": "2026-10-31"}),
    ("ky_lich tuan nay: ke hoach T2..CN", "ky_lich", kl("tuần này", "tuan", "nay"), {"loai_so": "ke_hoach"},
     {"from": "2026-10-19", "to": "2026-10-25"}),
    ("ky_lich quy nay: ke hoach", "ky_lich", kl("quý này", "quy", "nay"), {"loai_so": "ke_hoach"},
     {"from": "2026-10-01", "to": "2026-12-31"}),
    ("ky_lich nam nay: SX cat tai hom nay", "ky_lich", kl("năm nay", "nam", "nay"), {},
     {"from": "2026-01-01", "to": "2026-10-21"}),
    ("ky_lich nam nay: ke hoach du nam", "ky_lich", kl("năm nay", "nam", "nay"), {"loai_so": "ke_hoach"},
     {"from": "2026-01-01", "to": "2026-12-31"}),
    ("ky_lich nam truoc_nua", "ky_lich", kl("năm kia", "nam", "truoc_nua"), {},
     {"from": "2024-01-01", "to": "2024-12-31"}),
    ("ky_lich quy truoc_nua", "ky_lich", kl("quý trước nữa", "quy", "truoc_nua"), {},
     {"from": "2026-04-01", "to": "2026-06-30"}),
    ("ky_lich tuan truoc_nua", "ky_lich", kl("tuần trước nữa", "tuan", "truoc_nua"), {},
     {"from": "2026-10-05", "to": "2026-10-11"}),
    ("ky_lich [bien 12->1] thang truoc_nua", "ky_lich", kl("tháng trước nữa", "thang", "truoc_nua"),
     {"hom_nay": "2027-01-10"}, {"from": "2026-11-01", "to": "2026-11-30"}),
    ("ky_lich [bien nam nhuan] thang truoc", "ky_lich", kl("tháng trước", "thang", "truoc"),
     {"hom_nay": "2028-03-05"}, {"from": "2028-02-01", "to": "2028-02-29"}),
    ("ky_lich [bien 12->1] tuan truoc qua tet duong", "ky_lich", kl("tuần trước", "tuan", "truoc"),
     {"hom_nay": "2027-01-01"}, {"from": "2026-12-21", "to": "2026-12-27"}),
    ("ky_lich [bien 12->1] nam nay ngay 1/1 (ky moi mo)", "ky_lich", kl("năm nay", "nam", "nay"),
     {"hom_nay": "2027-01-01"}, {"from": "2027-01-01", "to": "2027-01-01"}),
    ("ky_lich [bien 12->1] hom qua ngay 1/1", "ky_lich", kl("hôm qua", "ngay", "truoc"),
     {"hom_nay": "2027-01-01", "loai_so": "kho"}, {"from": "2026-12-31", "to": "2026-12-31"}),
    # ---- ngay_ten
    ("ngay_ten thang 10 (ky dang mo, cat)", "ngay_ten", nt("tháng 10", thang_nguyen_van="tháng 10"), {},
     {"from": "2026-10-01", "to": "2026-10-21"}),
    ("ngay_ten nam 2025", "ngay_ten", nt("năm 2025", nam_nguyen_van="năm 2025"), {},
     {"from": "2025-01-01", "to": "2025-12-31"}),
    ("ngay_ten ngay thang nam day du", "ngay_ten",
     nt("ngày 5 tháng 9 năm 2025", ngay_nguyen_van="ngày 5", thang_nguyen_van="tháng 9", nam_nguyen_van="năm 2025"), {},
     {"from": "2025-09-05", "to": "2025-09-05"}),
    ("ngay_ten 29/2 nam nhuan co nam", "ngay_ten",
     nt("29/2/2028", ngay_nguyen_van="29/2", nam_nguyen_van="2028"), {"hom_nay": "2028-03-05"},
     {"from": "2028-02-29", "to": "2028-02-29"}),
    ("ngay_ten [Q1-actual] 29/2 thieu nam -> nam nhuan gan nhat", "ngay_ten", nt("29/2", ngay_nguyen_van="29/2"),
     {"hom_nay": "2026-10-21"}, {"from": "2024-02-29", "to": "2024-02-29"}),     # Q1-actual
    ("ngay_ten [Q1-actual] [bien 12->1] thang 12 hoi o thang 1", "ngay_ten", nt("tháng 12", thang_nguyen_van="tháng 12"),
     {"hom_nay": "2027-01-10"}, {"from": "2026-12-01", "to": "2026-12-31"}),     # Q1-actual
    # ---- Q1 ke_hoach (chu SP 28/10): thieu nam -> lan xay ra GAN hom_nay nhat, ca hai phia; cach deu -> HoiLai nam_mo_ho
    ("ngay_ten [Q1-plan] 15/11 thieu nam: tuong lai gan", "ngay_ten", nt("15/11", ngay_nguyen_van="15/11"),
     {"loai_so": "ke_hoach"}, {"from": "2026-11-15", "to": "2026-11-15"}),
    ("ngay_ten [Q1-plan] tháng 12 thieu nam: tuong lai gan", "ngay_ten", nt("tháng 12", thang_nguyen_van="tháng 12"),
     {"loai_so": "ke_hoach"}, {"from": "2026-12-01", "to": "2026-12-31"}),
    ("ngay_ten [Q1-plan] 15/9 thieu nam: qua khu gan", "ngay_ten", nt("15/9", ngay_nguyen_van="15/9"),
     {"loai_so": "ke_hoach"}, {"from": "2026-09-15", "to": "2026-09-15"}),
    ("ngay_ten [Q1-plan] 21/10 thieu nam: chinh hom nay", "ngay_ten", nt("21/10", ngay_nguyen_van="21/10"),
     {"loai_so": "ke_hoach"}, {"from": "2026-10-21", "to": "2026-10-21"}),
    ("ngay_ten [Q1-plan] [bien 12->1] hom nay 2027-01-10, tháng 12 -> 12/2026", "ngay_ten",
     nt("tháng 12", thang_nguyen_van="tháng 12"), {"loai_so": "ke_hoach", "hom_nay": "2027-01-10"},
     {"from": "2026-12-01", "to": "2026-12-31"}),
    ("ngay_ten [Q1-plan] [bien 12->1] hom nay 2026-12-20, tháng 1 -> 01/2027", "ngay_ten",
     nt("tháng 1", thang_nguyen_van="tháng 1"), {"loai_so": "ke_hoach", "hom_nay": "2026-12-20"},
     {"from": "2027-01-01", "to": "2027-01-31"}),
    ("ngay_ten [Q1-plan] 29/2 thieu nam: nam nhuan gan nhat hai phia (2028, cach 496 ngay < 2024 cach 965)", "ngay_ten",
     nt("29/2", ngay_nguyen_van="29/2"), {"loai_so": "ke_hoach"}, {"from": "2028-02-29", "to": "2028-02-29"}),
    ("ngay_ten [Q1-plan] 1/6 cach deu 183 ngay hai phia -> nam_mo_ho", "ngay_ten", nt("1/6", ngay_nguyen_van="1/6"),
     {"loai_so": "ke_hoach", "hom_nay": "2027-12-01"}, {"hoi_lai": "nam_mo_ho"}),
    ("ngay_ten [Q1-plan doi chung] 1/6 cung cau, so thuc te -> qua khu (2027-06-01)", "ngay_ten",
     nt("1/6", ngay_nguyen_van="1/6"), {"loai_so": "san_xuat", "hom_nay": "2027-12-01"},
     {"from": "2027-06-01", "to": "2027-06-01"}),
    ("ngay_ten [Q1-plan doi chung] 15/11 cung cau, so thuc te -> qua khu 2025-11-15", "ngay_ten",
     nt("15/11", ngay_nguyen_van="15/11"), {"loai_so": "san_xuat"}, {"from": "2025-11-15", "to": "2025-11-15"}),
    # ---- trong_ngay: cach doc chuoi gio (khong mau theo cau)
    ("trong_ngay gio '6 giờ'..'9 giờ' hom qua", "trong_ngay",
     trong("từ 6 giờ đến 9 giờ hôm qua", "truoc", "gio", "gio", "6 giờ", "9 giờ"), {},
     {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "06:00", "gio_den": "09:00"}),
    ("trong_ngay gio khong dau '6 gio'..'9 gio'", "trong_ngay",
     trong("tu 6 gio den 9 gio hom qua", "truoc", "gio", "gio", "6 gio", "9 gio"), {},
     {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "06:00", "gio_den": "09:00"}),
    ("trong_ngay gio '6:30'..'9:15'", "trong_ngay",
     trong("6:30 - 9:15 hôm qua", "truoc", "gio", "gio", "6:30", "9:15"), {},
     {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "06:30", "gio_den": "09:15"}),
    ("trong_ngay gio '18h30'..'20h'", "trong_ngay",
     trong("từ 18h30 đến 20h hôm qua", "truoc", "gio", "gio", "18h30", "20h"), {},
     {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "18:30", "gio_den": "20:00"}),
    ("trong_ngay gio '8 AM'..'11 AM'", "trong_ngay",
     trong("from 8 AM to 11 AM yesterday", "truoc", "gio", "gio", "8 AM", "11 AM"), {},
     {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "08:00", "gio_den": "11:00"}),
    ("trong_ngay gio '9pm'..'11pm'", "trong_ngay",
     trong("from 9pm to 11pm yesterday", "truoc", "gio", "gio", "9pm", "11pm"), {},
     {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "21:00", "gio_den": "23:00"}),
    ("trong_ngay gio '08:00'..'10:00' hom nay (cuoi truoc bay gio)", "trong_ngay",
     trong("08:00 - 10:00 hôm nay", "nay", "gio", "gio", "08:00", "10:00"), {},
     {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "08:00", "gio_den": "10:00"}),
    ("trong_ngay dau_ngay_lam_viec = 06:00 du lich ca vao luc 08:00 (H59)", "trong_ngay",
     trong("từ đầu ngày làm việc tới giờ", "nay", "dau_ngay_lam_viec", "bay_gio"), {"lich": "LICH_8H"},
     {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "06:00", "gio_den": "10:30"}),
    ("trong_ngay dau_ca lich trong -> 06:00 mac dinh", "trong_ngay",
     trong("từ đầu ca tới giờ", "nay", "dau_ca", "bay_gio"), {"lich": "LICH_TRONG"},
     {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "06:00", "gio_den": "10:30", "nguon": "mac_dinh"}),
    ("trong_ngay dau_ca lich loi -> 06:00 kem nguon loi_lich", "trong_ngay",
     trong("từ đầu ca tới giờ", "nay", "dau_ca", "bay_gio"), {"lich": "LICH_LOI"},
     {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "06:00", "gio_den": "10:30", "nguon": "loi_lich"}),
    ("trong_ngay [bien chua vao ca] dau_ca lich 08:00 ma bay gio 07:00", "trong_ngay",
     trong("từ đầu ca tới giờ", "nay", "dau_ca", "bay_gio"), {"lich": "LICH_8H", "bay_gio": "07:00"},
     {"hoi_lai": "chua_vao_ca"}),
    ("trong_ngay [bien dao khung] ket thuc = dung gio bat dau", "trong_ngay",
     trong("từ 9h đến 9h hôm qua", "truoc", "gio", "gio", "9h", "9h"), {}, {"hoi_lai": "khung_dao"}),
    ("trong_ngay [bien qua nua dem] 23h..1h hom qua phai hoi lai", "trong_ngay",
     trong("từ 23h đến 1h hôm qua", "truoc", "gio", "gio", "23h", "1h"), {}, {"hoi_lai": True}),
    ("trong_ngay gio khong doc duoc -> hoi lai", "trong_ngay",
     trong("từ vài giờ hôm qua", "truoc", "gio", "gio", "vài giờ", "9h"), {}, {"hoi_lai": True}),
    ("trong_ngay bat_dau=gio ma vang chuoi gio -> hoi lai", "trong_ngay",
     trong("từ giờ nào đó tới giờ", "nay", "gio", "bay_gio"), {}, {"hoi_lai": True}),
    # ---- ca
    ("ca [chua co lich] -> hoi lai", "ca", {"kieu": "ca", "nguyen_van": "ca 2", "ca_nguyen_van": "ca 2",
                                            "ngay": {"vi_tri": "truoc"}}, {}, {"hoi_lai": True}),
    ("ca lich co nhung khong co ca 3 -> hoi lai", "ca", {"kieu": "ca", "nguyen_van": "ca 3", "ca_nguyen_van": "ca 3",
                                                         "ngay": {"vi_tri": "truoc"}}, {"lich": "LICH_8H"},
     {"hoi_lai": True}),
    ("ca lich co nhung khong co ngay do -> hoi lai", "ca", {"kieu": "ca", "nguyen_van": "ca 1", "ca_nguyen_van": "ca 1",
                                                            "ngay": {"vi_tri": "truoc"}}, {"lich": "LICH_TRONG"},
     {"hoi_lai": True}),
    ("ca 'shift 2' khong dau cach / hoa thuong", "ca", {"kieu": "ca", "nguyen_van": "SHIFT 2", "ca_nguyen_van": "SHIFT 2",
                                                        "ngay": {"vi_tri": "truoc"}}, {"lich": "LICH_8H"},
     {"from": "2026-10-20", "to": "2026-10-21", "gio_tu": "20:00", "gio_den": "05:00"}),
    # ---- gan_day: tru lui theo lich
    ("gan_day 1 tuan", "gan_day", gan("1 tuần gần đây", "tuan", "1 tuần"), {}, {"from": "2026-10-14", "to": "2026-10-21"}),
    ("gan_day 30 ngay qua thang", "gan_day", gan("30 ngày qua", "ngay", "30 ngày"), {}, {"from": "2026-09-22", "to": "2026-10-21"}),
    ("gan_day [bien 12->1] 3 ngay", "gan_day", gan("3 ngày gần đây", "ngay", "3 ngày"), {"hom_nay": "2027-01-02"},
     {"from": "2026-12-31", "to": "2027-01-02"}),
    ("gan_day [bien qua nua dem] 2 gio luc 01:00", "gan_day", gan("2 giờ qua", "gio", "2 giờ"), {"bay_gio": "01:00"},
     {"from": "2026-10-20", "to": "2026-10-21", "gio_tu": "23:00", "gio_den": "01:00"}),
    ("gan_day chua so -> hoi lai", "gan_day", gan("vài ngày gần đây", "ngay", "vài ngày"), {}, {"hoi_lai": True}),
    # ---- tu_moc_den_nay
    ("tu_moc dau thang, kho (cat tai hom nay)", "tu_moc_den_nay",
     {"kieu": "tu_moc_den_nay", "nguyen_van": "từ đầu tháng", "moc": kl("đầu tháng", "thang", "nay")},
     {"loai_so": "kho"}, {"from": "2026-10-01", "to": "2026-10-21"}),
    ("tu_moc [bien 12->1] dau nam vao ngay 2/1", "tu_moc_den_nay",
     {"kieu": "tu_moc_den_nay", "nguyen_van": "từ đầu năm", "moc": kl("đầu năm", "nam", "nay")},
     {"hom_nay": "2027-01-02"}, {"from": "2027-01-01", "to": "2027-01-02"}),
    ("tu_moc moc khong hop le (khoang long khoang) -> hoi lai", "tu_moc_den_nay",
     {"kieu": "tu_moc_den_nay", "nguyen_van": "từ 1/10 đến 5/10",
      "moc": {"kieu": "khoang", "nguyen_van": "từ 1/10 đến 5/10"}}, {}, {"hoi_lai": True}),
    # ---- khoang
    ("khoang tuan truoc -> hom nay", "khoang",
     {"kieu": "khoang", "nguyen_van": "từ tuần trước đến hôm nay", "tu": kl("tuần trước", "tuan", "truoc"),
      "den": kl("hôm nay", "ngay", "nay")}, {}, {"from": "2026-10-12", "to": "2026-10-21"}),
    ("khoang thieu 'den' -> hoi lai", "khoang",
     {"kieu": "khoang", "nguyen_van": "từ 1/10", "tu": nt("1/10", ngay_nguyen_van="1/10")}, {}, {"hoi_lai": True}),
    ("khoang [bien dao khung] thang nay -> thang truoc", "khoang",
     {"kieu": "khoang", "nguyen_van": "từ tháng này đến tháng trước", "tu": kl("tháng này", "thang", "nay"),
      "den": kl("tháng trước", "thang", "truoc")}, {}, {"hoi_lai": "khung_dao"}),
    # ---- khong_co / khong_ro / rac: luon HoiLai, khong nem ngoai le
    ("khong_co -> hoi lai", "khong", {"kieu": "khong_co"}, {}, {"hoi_lai": True}),
    ("khong_ro -> hoi lai", "khong", {"kieu": "khong_ro", "nguyen_van": "dịp lạ"}, {}, {"hoi_lai": True}),
    ("rac: kieu la", "khong", {"kieu": "tuan_sau", "nguyen_van": "tuần sau"}, {}, {"hoi_lai": True}),
    ("rac: dict rong", "khong", {}, {}, {"hoi_lai": True}),
    ("rac: None", "khong", None, {}, {"hoi_lai": True}),
    ("rac: chuoi", "khong", "ky_lich", {}, {"hoi_lai": True}),
    ("rac: ky_lich thieu don_vi", "khong", {"kieu": "ky_lich", "nguyen_van": "x", "vi_tri": "nay"}, {}, {"hoi_lai": True}),
    ("rac: ky_lich don_vi la", "khong", {"kieu": "ky_lich", "nguyen_van": "x", "don_vi": "thap_ky", "vi_tri": "nay"}, {},
     {"hoi_lai": True}),
    ("rac: loai_so la", "khong", kl("hôm nay", "ngay", "nay"), {"loai_so": "bia"}, {"hoi_lai": True}),
]

# ---------------------------------------------------------------- nap du lieu
with open(os.path.join(HERE, "du_lieu", "cau_kieu_thoi_gian.yaml"), encoding="utf-8") as f:
    YAML = yaml.safe_load(f)

CA_TEST = []
for t, kieu, tg, bc, kv in VIET_TAY:
    CA_TEST.append(("tay: " + t, kieu, tg, bc, kv))
for i, c in enumerate(YAML):
    kv = dict(c["ket_qua"]) if c.get("ket_qua") else {"hoi_lai": c["hoi_lai"]}
    CA_TEST.append(("yaml#%d %s: %s" % (i, c["ngon_ngu"], c["cau"][:36]), c["kieu"], c["thoi_gian"], c.get("boi_canh") or {}, kv))
    CA_TEST[-1] += (c.get("bien"), c.get("cho"))
CA_TEST = [x if len(x) == 7 else x + (None, None) for x in CA_TEST]

# ---------------------------------------------------------------- cau truc bo test (>= 6 khung / kieu, du vi en ko, >= 2 bien)
KIEU8 = ["ky_lich", "ngay_ten", "trong_ngay", "ca", "gan_day", "tu_moc_den_nay", "khoang", "khong"]
for k in KIEU8:
    n_all = sum(1 for x in CA_TEST if x[1] == k)
    check("bo test: kieu %s >= 6 khung" % k, n_all >= 6, n_all)
    for lg in ("vi", "en", "ko"):
        check("bo test: kieu %s co khung %s" % (k, lg),
              any(x[1] == k and x[0].startswith("yaml#") and (" %s:" % lg) in x[0] for x in CA_TEST))
    if k != "khong":
        n_bien = sum(1 for x in CA_TEST if x[1] == k and (x[5] or "[bien" in x[0]))
        check("bo test: kieu %s >= 2 ca bien" % k, n_bien >= 2, n_bien)

# ---------------------------------------------------------------- nap module
try:
    from app.planner import kieu_thoi_gian as KT
    LOI_NAP = None
except Exception as e:  # noqa: BLE001 - bao do ro rang thay vi traceback
    KT, LOI_NAP = None, "%s: %s" % (type(e).__name__, e)

if KT is None or not callable(getattr(KT, "doi_moc", None)):
    print("DO  app.planner.kieu_thoi_gian.doi_moc CHUA CO (%s). ATDD: ma Muse G1 phai lam %d ca ben duoi XANH."
          % (LOI_NAP or "module co nhung khong co ham doi_moc", len(CA_TEST)))
    fails += len(CA_TEST)
    total += len(CA_TEST)
    print("TONG: %d kiem (%d ca tang 2), %d sai" % (total, len(CA_TEST), fails))
    sys.exit(1)


# ---------------------------------------------------------------- chay
def la_hoi_lai(r, ly_do=None):
    ten = type(r).__name__
    if ly_do == "chua_vao_ca":
        ok = ten in ("HoiLai", "KhongThay")   # dem_serial hien dung KhongThay cho chua vao ca
    else:
        ok = ten == "HoiLai"
    return ok and (ly_do in (None, True) or getattr(r, "ly_do", None) == ly_do)


def ngay(x):
    return str(x)[:10]


def gio(x):
    s = str(x)
    return s[11:16] if len(s) > 8 and s[10] in "T " else s[:5]


for ten, kieu, tg, bc, kv, bien, cho in CA_TEST:
    hn = date.fromisoformat(bc["hom_nay"]) if bc.get("hom_nay") else HOM_NAY
    bg = hh(hn, bc.get("bay_gio") or BAY_GIO)
    loai = bc.get("loai_so", "san_xuat")
    kw = {"lich": LICH[bc["lich"]]} if bc.get("lich") else {}
    tg_goc = copy.deepcopy(tg)
    ten2 = ten + (" [%s]" % cho if cho else "")
    try:
        r = KT.doi_moc(tg, hn, bg, loai, **kw)
        r2 = KT.doi_moc(copy.deepcopy(tg), hn, bg, loai, **kw)
    except Exception as e:  # noqa: BLE001
        check(ten2 + ": khong duoc nem ngoai le", False, "%s: %s" % (type(e).__name__, e))
        continue
    check(ten2 + ": khong sua dau vao", tg == tg_goc)
    if "hoi_lai" in kv:
        check(ten2 + ": phai la HoiLai(%s)" % kv["hoi_lai"], la_hoi_lai(r, kv["hoi_lai"]),
              (type(r).__name__, getattr(r, "ly_do", r)))
        check(ten2 + ": HoiLai co ly_do", isinstance(getattr(r, "ly_do", None), str) and getattr(r, "ly_do", ""))
        continue
    if not isinstance(r, dict):
        check(ten2 + ": phai la dict ket qua", False, (type(r).__name__, getattr(r, "ly_do", r)))
        continue
    check(ten2 + ": from", ngay(r.get("from")) == kv["from"], r.get("from"))
    check(ten2 + ": to", ngay(r.get("to")) == kv["to"], r.get("to"))
    if "gio_tu" in kv:
        check(ten2 + ": gio_tu", r.get("gio_tu") is not None and gio(r["gio_tu"]) == kv["gio_tu"], r.get("gio_tu"))
    if "gio_den" in kv:
        check(ten2 + ": gio_den", r.get("gio_den") is not None and gio(r["gio_den"]) == kv["gio_den"], r.get("gio_den"))
    if kv.get("khong_gio_tu"):
        check(ten2 + ": kho / mua hang khong co gio_tu (truc ngay lich)", r.get("gio_tu") in (None, ""), r.get("gio_tu"))
    if kv.get("nguon"):
        check(ten2 + ": nguon", r.get("nguon") == kv["nguon"], r.get("nguon"))
    elif tg.get("kieu") == "trong_ngay" and tg.get("bat_dau") == "dau_ca" and bc.get("lich") == "LICH_8H":
        check(ten2 + ": nguon = lich", r.get("nguon") == "lich", r.get("nguon"))
    check(ten2 + ": co do_chi_tiet", isinstance(r.get("do_chi_tiet"), str) and r.get("do_chi_tiet"), r.get("do_chi_tiet"))
    check(ten2 + ": co nguon", isinstance(r.get("nguon"), str) and r.get("nguon"), r.get("nguon"))
    check(ten2 + ": from <= to", ngay(r.get("from")) <= ngay(r.get("to")), (r.get("from"), r.get("to")))
    check(ten2 + ": tat dinh (goi hai lan nhu nhau)", r == r2)

# ---------------------------------------------------------------- bat bien chung
# (a) ky_lich/ngay: tu gio_tu 06:00 chi co o san_xuat (H59 / M6) - cung mot khung, ba loai so
k = kl("hôm qua", "ngay", "truoc")
bg = hh(HOM_NAY, BAY_GIO)
try:
    a = KT.doi_moc(k, HOM_NAY, bg, "san_xuat")
    b = KT.doi_moc(k, HOM_NAY, bg, "kho")
    c = KT.doi_moc(k, HOM_NAY, bg, "mua_hang")
    check("truc: SX co gio_tu 06:00", isinstance(a, dict) and gio(a.get("gio_tu") or "") == "06:00", a)
    check("truc: kho va mua hang cung ngay lich, khong gio_tu",
          isinstance(b, dict) and isinstance(c, dict) and b.get("gio_tu") in (None, "") and c.get("gio_tu") in (None, "")
          and ngay(b.get("from")) == ngay(c.get("from")) == ngay(a.get("from")) == "2026-10-20", (a, b, c))
except Exception as e:  # noqa: BLE001
    check("truc: khong nem ngoai le", False, "%s: %s" % (type(e).__name__, e))
# (b) ket qua ke hoach >= ket qua thuc te (to) cho moi ky mo
for dv in ("tuan", "thang", "quy", "nam"):
    try:
        tt = KT.doi_moc(kl("x", dv, "nay"), HOM_NAY, bg, "san_xuat")
        kh = KT.doi_moc(kl("x", dv, "nay"), HOM_NAY, bg, "ke_hoach")
        check("H67: ky %s mo: thuc te cat tai hom nay, ke hoach du ky" % dv,
              isinstance(tt, dict) and isinstance(kh, dict) and ngay(tt["from"]) == ngay(kh["from"]) == ngay(kh["from"])
              and ngay(tt["to"]) == "2026-10-21" and ngay(kh["to"]) > "2026-10-21", (tt, kh))
    except Exception as e:  # noqa: BLE001
        check("H67 %s: khong nem ngoai le" % dv, False, "%s: %s" % (type(e).__name__, e))
# (c) ky dong (da qua) khong bi cat, bat ke loai so
for lo in ("san_xuat", "kho", "mua_hang", "ke_hoach"):
    try:
        r = KT.doi_moc(kl("tháng trước", "thang", "truoc"), HOM_NAY, bg, lo)
        check("ky da dong khong cat (%s)" % lo, isinstance(r, dict) and (ngay(r["from"]), ngay(r["to"])) == ("2026-09-01", "2026-09-30"), r)
    except Exception as e:  # noqa: BLE001
        check("ky da dong %s: khong nem ngoai le" % lo, False, "%s: %s" % (type(e).__name__, e))
# (d) tang 2 khong doc dong ho: cung dau vao o hom_nay khac cho ket qua khac, khong dung datetime.now()
try:
    r1 = KT.doi_moc(kl("hôm nay", "ngay", "nay"), date(2030, 5, 5), hh(date(2030, 5, 5), "10:30"), "kho")
    check("khong doc dong ho that (hom_nay 2030-05-05)", isinstance(r1, dict) and ngay(r1["from"]) == "2030-05-05", r1)
except Exception as e:  # noqa: BLE001
    check("khong doc dong ho that", False, "%s: %s" % (type(e).__name__, e))

# (e) ontology: moi loai so co nam_thieu, gia tri thuoc tap 2 gia tri (Q1, chu SP 28/10)
try:
    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        truc = yaml.safe_load(f)["khung"]["truc_ngay_loai_so"]
    check("ontology: truc_ngay_loai_so co 4 loai so", set(truc) >= {"san_xuat", "kho", "mua_hang", "ke_hoach"}, sorted(truc))
    for lo, cfg in truc.items():
        check("ontology: %s.nam_thieu thuoc {qua_khu_gan_nhat, gan_nhat_hai_phia, ke_tiep}" % lo,
              isinstance(cfg, dict) and cfg.get("nam_thieu") in ("qua_khu_gan_nhat", "gan_nhat_hai_phia", "ke_tiep"), cfg)
    check("ontology: thuc te = qua_khu_gan_nhat, ke_hoach = gan_nhat_hai_phia",
          all(truc[k].get("nam_thieu") == "qua_khu_gan_nhat" for k in ("san_xuat", "kho", "mua_hang"))
          and truc["ke_hoach"].get("nam_thieu") == "gan_nhat_hai_phia", truc)
    # H60 (owner 08/11, GS E100): the maintenance axis alone takes the next occurrence.
    check("ontology: bao_tri = ke_tiep",
          isinstance(truc.get("bao_tri"), dict) and truc["bao_tri"].get("nam_thieu") == "ke_tiep", truc.get("bao_tri"))
except Exception as e:  # noqa: BLE001
    check("ontology: doc duoc khung.truc_ngay_loai_so", False, "%s: %s" % (type(e).__name__, e))

print("TONG: %d kiem (%d ca tang 2: %d viet tay + %d tu YAML), %d sai"
      % (total, len(CA_TEST), len(VIET_TAY), len(YAML), fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
