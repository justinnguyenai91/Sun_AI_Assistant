# -*- coding: utf-8 -*-
"""3.2 (ATDD) - kiem CAU TRUC bo cau tests/du_lieu/cau_kieu_thoi_gian.yaml. Khong goi LLM / MES / Redis.

Bo cau la dau vao cho (a) test tang 2 (test_kieu_thoi_gian_chap_nhan.py), (b) test luat kiem tang 1
(test_kiem_khung_thoi_gian_chap_nhan.py), (c) eval LLM khi duoc phep, (d) do chay bong 3.3. Bo nay phai XANH ngay khi viet.

Kiem: du 120 cau (vi 50 / en 35 / ko 35), du 8 kieu moi kieu >= 10 cau, cau tung hong co mat, moi *_nguyen_van la
chuoi con cua cau THEO DUNG LUAT hieu_cau._la_chuoi_con (luat dang ap cho cum_ky_nguyen_van), khong co chu so nao
ngoai chuoi *_nguyen_van, khong co from/to, truong liet ke nam trong tap kieu, ket_qua / hoi_lai hop le.

Chay: python tests/test_cau_kieu_thoi_gian_hop_le.py (tu Backend, python cua .venv)."""
import io
import json
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
import yaml  # noqa: E402

from app.planner import hieu_cau as hc  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


with open(os.path.join(HERE, "du_lieu", "cau_kieu_thoi_gian.yaml"), encoding="utf-8") as f:
    CAU = yaml.safe_load(f)

KIEU_CHINH = {"ky_lich", "ngay_ten", "trong_ngay", "ca", "gan_day", "tu_moc_den_nay", "khoang", "khong"}
KIEU_KHUNG = {"ky_lich", "ngay_ten", "trong_ngay", "ca", "gan_day", "tu_moc_den_nay", "khoang", "khong_co", "khong_ro"}
DON_VI_LICH = {"ngay", "tuan", "thang", "quy", "nam"}
VI_TRI = {"nay", "truoc", "truoc_nua"}
BAT_DAU = {"dau_ca", "dau_ngay_lam_viec", "gio"}
KET_THUC = {"bay_gio", "het_ca", "gio"}
DON_VI_GAN = {"gio", "ngay", "tuan", "thang"}
LOAI_SO = {"san_xuat", "kho", "mua_hang", "ke_hoach"}
HANGUL = re.compile("[" + chr(0x1100) + "-" + chr(0x11ff) + chr(0x3130) + "-" + chr(0x318f) + chr(0xac00) + "-" + chr(0xd7af) + "]")
PHAI_CO = ["sáng giờ", "sáng sớm tới giờ", "Từ 6h sáng tới giờ", "since morning", "so far this morning",
           "".join(map(chr, [50724, 45720, 32, 50724, 51204, 48512, 53552, 32, 51648, 44552, 44620, 51648])),  # chu Han: ratchet bai59
           "từ đầu ca tới giờ"]


def duyet_nv(tg, goc=""):
    """Moi (duong_dan, chuoi) *_nguyen_van, de quy qua khung con."""
    out = []
    if isinstance(tg, dict):
        for k, v in tg.items():
            if k.endswith("nguyen_van") and isinstance(v, str):
                out.append((goc + k, v))
            elif isinstance(v, dict):
                out += duyet_nv(v, goc + k + ".")
    return out


def bo_nv(tg):
    if isinstance(tg, dict):
        return {k: bo_nv(v) for k, v in tg.items() if not k.endswith("nguyen_van")}
    return tg


def khoa_khung(tg, goc=""):
    out = []
    if isinstance(tg, dict):
        for k, v in tg.items():
            out.append(k)
            out += khoa_khung(v, goc)
    return out


def ktra_khung(ten, tg, la_con=False):
    k = tg.get("kieu")
    check(ten + ": kieu thuoc tap 9 kieu", k in KIEU_KHUNG, k)
    if la_con:
        check(ten + ": khung con chi ky_lich / ngay_ten", k in ("ky_lich", "ngay_ten"), k)
    if k == "ky_lich":
        check(ten + ": don_vi", tg.get("don_vi") in DON_VI_LICH, tg.get("don_vi"))
        check(ten + ": vi_tri", tg.get("vi_tri") in VI_TRI, tg.get("vi_tri"))
        check(ten + ": co nguyen_van", isinstance(tg.get("nguyen_van"), str))
    elif k == "ngay_ten":
        check(ten + ": co it nhat mot *_nguyen_van ngay / thang / nam",
              any(isinstance(tg.get(x), str) for x in ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van")), tg)
    elif k == "trong_ngay":
        check(ten + ": ngay.vi_tri", isinstance(tg.get("ngay"), dict) and tg["ngay"].get("vi_tri") in ("nay", "truoc"),
              tg.get("ngay"))
        check(ten + ": bat_dau", tg.get("bat_dau") in BAT_DAU, tg.get("bat_dau"))
        check(ten + ": ket_thuc", tg.get("ket_thuc") in KET_THUC, tg.get("ket_thuc"))
        if tg.get("bat_dau") == "gio":
            check(ten + ": bat_dau=gio can gio_bat_dau_nguyen_van", isinstance(tg.get("gio_bat_dau_nguyen_van"), str))
        if tg.get("ket_thuc") == "gio":
            check(ten + ": ket_thuc=gio can gio_ket_thuc_nguyen_van", isinstance(tg.get("gio_ket_thuc_nguyen_van"), str))
    elif k == "ca":
        check(ten + ": ca_nguyen_van", isinstance(tg.get("ca_nguyen_van"), str))
        check(ten + ": ngay.vi_tri", isinstance(tg.get("ngay"), dict) and tg["ngay"].get("vi_tri") in ("nay", "truoc"),
              tg.get("ngay"))
    elif k == "gan_day":
        check(ten + ": don_vi", tg.get("don_vi") in DON_VI_GAN, tg.get("don_vi"))
        check(ten + ": so_nguyen_van", isinstance(tg.get("so_nguyen_van"), str))
    elif k == "tu_moc_den_nay":
        check(ten + ": co moc", isinstance(tg.get("moc"), dict))
        if isinstance(tg.get("moc"), dict):
            ktra_khung(ten + ".moc", tg["moc"], True)
    elif k == "khoang":
        for x in ("tu", "den"):
            check(ten + ": co " + x, isinstance(tg.get(x), dict))
            if isinstance(tg.get(x), dict):
                ktra_khung(ten + "." + x, tg[x], True)


# ---------------------------------------------------------------- tong the
check("la danh sach", isinstance(CAU, list), type(CAU))
check("du 120 cau", len(CAU) >= 120, len(CAU))
dem_ngon = {x: sum(1 for c in CAU if c.get("ngon_ngu") == x) for x in ("vi", "en", "ko")}
check("vi 50 / en 35 / ko 35", dem_ngon == {"vi": 50, "en": 35, "ko": 35}, dem_ngon)
dem_kieu = {k: sum(1 for c in CAU if c.get("kieu") == k) for k in KIEU_CHINH}
check("moi kieu >= 10 cau", all(v >= 10 for v in dem_kieu.values()), dem_kieu)
check("khong co kieu ngoai 8 kieu", {c.get("kieu") for c in CAU} <= KIEU_CHINH, {c.get("kieu") for c in CAU} - KIEU_CHINH)
for k in KIEU_CHINH:
    for lg in ("vi", "en", "ko"):
        check("kieu %s co cau %s" % (k, lg), any(c.get("kieu") == k and c.get("ngon_ngu") == lg for c in CAU))
cau_all = [c.get("cau") for c in CAU]
check("cau khong trung", len(set(x.lower() for x in cau_all if isinstance(x, str))) == len(cau_all))
for p in PHAI_CO:
    check("co cau da tung hong %r" % p, any(isinstance(x, str) and p in x for x in cau_all))
vi_khong_dau = [c for c in CAU if c.get("ngon_ngu") == "vi" and c["cau"].isascii()]
check("vi khong dau >= 8 cau", len(vi_khong_dau) >= 8, len(vi_khong_dau))
check("co cau CHO-Q1 va CHO-Q2", {c.get("cho") for c in CAU if c.get("cho")} == {"CHO-Q1", "CHO-Q2"})
for k in KIEU_CHINH - {"khong"}:
    n_bien = sum(1 for c in CAU if c.get("kieu") == k and c.get("bien"))
    check("kieu %s co >= 2 ca bien" % k, n_bien >= 2, n_bien)
check("co hoi_lai khung_dao va chua_vao_ca",
      {"khung_dao", "chua_vao_ca"} <= {c.get("hoi_lai") for c in CAU})

# ---------------------------------------------------------------- tung cau
for i, c in enumerate(CAU):
    ten = "#%d %r" % (i, str(c.get("cau"))[:40])
    check(ten + ": du truong", {"cau", "ngon_ngu", "kieu", "thoi_gian"} <= set(c), sorted(c))
    check(ten + ": truong la", set(c) <= {"cau", "ngon_ngu", "kieu", "thoi_gian", "ket_qua", "hoi_lai", "boi_canh", "bien",
                                          "cho"}, sorted(set(c)))
    cau, lg, tg = c.get("cau"), c.get("ngon_ngu"), c.get("thoi_gian")
    if not isinstance(cau, str) or not isinstance(tg, dict):
        check(ten + ": cau la chuoi, thoi_gian la dict", False)
        continue
    check(ten + ": ngon ngu khop chu viet", (lg == "ko") == bool(HANGUL.search(cau)))
    if lg == "en":
        check(ten + ": cau en la ASCII", cau.isascii())
    # kieu chinh khop kieu khung
    kk = tg.get("kieu")
    check(ten + ": kieu chinh khop khung", (c.get("kieu") == "khong" and kk in ("khong_co", "khong_ro"))
          or c.get("kieu") == kk, (c.get("kieu"), kk))
    ktra_khung(ten, tg)
    # chuoi con theo DUNG luat cum_ky_nguyen_van (hieu_cau._la_chuoi_con) + khong doi chuoi
    hc._dat_cau_hoa(cau)
    chuan = hc._chuan(cau)
    bd = hc._bo_dau(chuan)
    nvs = duyet_nv(tg)
    if kk != "khong_co":
        check(ten + ": co nguyen_van o goc", isinstance(tg.get("nguyen_van"), str) and tg["nguyen_van"].strip())
    for duong, nv in nvs:
        got = hc._la_chuoi_con(nv, chuan, bd)
        check(ten + ": %s=%r la chuoi con (luat hieu_cau)" % (duong, nv), got is not None, got)
        check(ten + ": %s giu nguyen van (khong doi hoa / thuong)" % duong, got == nv, got)
    # cac moc con nam trong cum goc
    if isinstance(tg.get("nguyen_van"), str):
        for duong, nv in nvs:
            if duong != "nguyen_van":
                check(ten + ": %s nam trong nguyen_van goc" % duong, nv.lower() in tg["nguyen_van"].lower(), nv)
    # khong so nao ngoai chuoi *_nguyen_van, khong from/to
    con_lai = json.dumps(bo_nv(tg), ensure_ascii=False)
    check(ten + ": khong chu so ngoai *_nguyen_van", not re.search(r"\d", con_lai), con_lai)
    check(ten + ": khong from / to", not ({"from", "to", "tu_ngay", "den_ngay"} & set(khoa_khung(tg)) - {"tu", "den"}))
    # ket qua / hoi lai
    kq, hl = c.get("ket_qua"), c.get("hoi_lai")
    check(ten + ": co ket_qua HOAC hoi_lai", (kq is None) != (hl is None), (kq, hl))
    if kk in ("khong_co", "khong_ro"):
        check(ten + ": khong_* -> hoi_lai", hl is True, hl)
    if hl is not None:
        check(ten + ": hoi_lai true / khung_dao / chua_vao_ca", hl in (True, "khung_dao", "chua_vao_ca"), hl)
    if kq is not None:
        check(ten + ": ket_qua la dict", isinstance(kq, dict) and {"from", "to"} <= set(kq), kq)
        try:
            d0, d1 = date.fromisoformat(kq["from"]), date.fromisoformat(kq["to"])
            check(ten + ": from <= to", d0 <= d1, (d0, d1))
        except Exception:
            check(ten + ": from / to la ngay ISO", False, kq)
        for g in ("gio_tu", "gio_den"):
            if g in kq:
                check(ten + ": %s HH:MM" % g, bool(re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(kq[g]))), kq[g])
        check(ten + ": truong ket_qua la", set(kq) <= {"from", "to", "gio_tu", "gio_den", "khong_gio_tu"}, sorted(kq))
    bc = c.get("boi_canh") or {}
    check(ten + ": truong boi_canh la", set(bc) <= {"hom_nay", "bay_gio", "loai_so", "lich"}, sorted(bc))
    if "hom_nay" in bc:
        try:
            date.fromisoformat(bc["hom_nay"])
        except Exception:
            check(ten + ": hom_nay ISO", False, bc["hom_nay"])
    if "bay_gio" in bc:
        check(ten + ": bay_gio HH:MM", bool(re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(bc["bay_gio"]))), bc["bay_gio"])
    if "loai_so" in bc:
        check(ten + ": loai_so", bc["loai_so"] in LOAI_SO, bc["loai_so"])
    if "lich" in bc:
        check(ten + ": lich", bc["lich"] == "LICH_8H", bc["lich"])
    if kk == "ca" and "lich" not in bc:
        check(ten + ": ca khong lich -> hoi_lai", hl is True, hl)

print("TONG: %d kiem, %d sai; %d cau (vi %d / en %d / ko %d); kieu %s"
      % (total, fails, len(CAU), dem_ngon["vi"], dem_ngon["en"], dem_ngon["ko"], dem_kieu))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
