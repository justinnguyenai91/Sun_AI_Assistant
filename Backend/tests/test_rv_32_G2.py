# -*- coding: utf-8 -*-
"""MUSE-R-32-G2 (nguoi cham M1) - test do cho bai MUSE-32-G2.
Chi kiem HANH VI cua hieu_cau.kiem_khung / tool_selector.reconcile_with_text, khong kiem chuoi ma nguon,
khong chep bang/regex cua san pham. Chay: python tests/test_rv_32_G2.py (tu Backend).
Cac kiem RV1-RV3: khung thoi_gian mang truong NGOAI tap truong cua kieu do (thiet ke 3.2 §3, §4.1)
thi phai BO ca thoi_gian, phan con lai giu nguyen. RV4: che do bat + module tang 2 co (stub theo dung hop
dong doi_moc(thoi_gian, hom_nay, bay_gio, loai_so) trong test_kieu_thoi_gian_chap_nhan.py cua repo:
loai_so thuoc {san_xuat, kho, mua_hang, ke_hoach}, tra dict {from, to} hoac HoiLai khi tham so khong hop le)
thi cau 'sang gio' phai co moc ngay hom nay, khong duoc roi ve duong cu (duong cu khong doc duoc cum nay).
E721 (GS E721, Q19) supersedes the drop-the-whole-frame rule for RV1-RV3: RV1 asks back
(khong_ro), RV2/RV3 keep the remaining frame at the same detail.
"""
import copy
import io
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})
import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:400])


from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.dw import gio_vn  # noqa: E402


def kk(cau, tg, cum=None):
    k = {"loai_cau": "data", "chi_so": ["oee"]}
    if cum is not None:
        k["cum_ky_nguyen_van"] = cum
    k["thoi_gian"] = tg
    return hc.kiem_khung(copy.deepcopy({"kind": "data", "khung": k}), cau)


def phai_bo(ten, cau, tg, cum=None):
    r = kk(cau, tg, cum)
    check(ten + ": khung van con", r is not None, r)
    if r is not None:
        check(ten + ": BO thoi_gian", "thoi_gian" not in r, r.get("thoi_gian"))


def phai_khong_ro(ten, cau, tg, cum=None, mong=None):
    # E721 (a): a bad span asks back as khong_ro (mong holds the exact frame).
    r = kk(cau, tg, cum)
    check(ten + ": khung van con", r is not None, r)
    if r is not None:
        check(ten + ": khong_ro (E721 a)", r.get("thoi_gian") == mong, r.get("thoi_gian"))


def phai_giu_khung(ten, cau, tg, cum=None, mong=None):
    # E721 (b): the foreign verbatim field is dropped and the remaining frame
    # is kept at the same detail (mong holds the exact remaining frame).
    r = kk(cau, tg, cum)
    check(ten + ": khung van con", r is not None, r)
    if r is not None:
        check(ten + ": GIU khung con lai (E721 b)", r.get("thoi_gian") == mong, r.get("thoi_gian"))


def ky(nv):
    return {"kieu": "ky_lich", "nguyen_van": nv, "don_vi": "thang", "vi_tri": "truoc"}


# RV1: ky_lich khong co truong 'ngay'; khung con ngay_ten gan vao day la truong ngoai tap.
# E721 (a): Q19 forbids answering the whole month for 'loi ngay 21/10 thang truoc';
# dropping the day sub-frame would widen the period, so the frame asks back.
phai_khong_ro("RV1 ky_lich + ngay=ngay_ten", "loi ngay 21/10 thang truoc",
              dict(ky("thang truoc"), ngay={"kieu": "ngay_ten", "nguyen_van": "ngay 21/10",
                                            "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}),
              "thang truoc", {"kieu": "khong_ro", "nguyen_van": "thang truoc"})
# RV2: ky_lich khong co truong 'ca_nguyen_van' (truong cua kieu ca).
# E721 (b): the foreign verbatim field is dropped and the remaining month frame
# is kept at the same detail (no kind reads such a span as a period value).
phai_giu_khung("RV2 ky_lich + ca_nguyen_van", "loi ca 2 thang truoc",
               dict(ky("thang truoc"), ca_nguyen_van="ca 2"), "thang truoc", ky("thang truoc"))
# RV3: gan_day khong co truong 'ca_nguyen_van'.
# E721 (b): drop the foreign verbatim field, keep the remaining day-range frame.
phai_giu_khung("RV3 gan_day + ca_nguyen_van", "loi ca 2 3 ngay gan day",
               {"kieu": "gan_day", "nguyen_van": "3 ngay gan day", "don_vi": "ngay",
                "so_nguyen_van": "3 ngay", "ca_nguyen_van": "ca 2"}, "3 ngay gan day",
               {"kieu": "gan_day", "nguyen_van": "3 ngay gan day", "don_vi": "ngay",
                "so_nguyen_van": "3 ngay"})

# Cac khung hop le van phai giu (de ban sua khong chua bang cach bo het).
for ten, cau, tg, cum in [
    ("GIU ky_lich", "loi thang truoc", ky("thang truoc"), "thang truoc"),
    ("GIU ky_lich en", "defects last month",
     {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang", "vi_tri": "truoc"}, "last month"),
    ("GIU ca", "san luong ca 2 hom qua",
     {"kieu": "ca", "nguyen_van": "ca 2 hom qua", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "truoc"}},
     "ca 2 hom qua"),
]:
    r = kk(cau, tg, cum)
    check(ten, r is not None and r.get("thoi_gian", {}).get("kieu") == tg["kieu"], r.get("thoi_gian") if r else None)


# RV4: bat + tang 2. Stub mo phong dung hop dong doi_moc: chi tra dict khi bay_gio la datetime
# that va loai_so thuoc tap hop dong; neu khong thi tra doi tuong HoiLai (khong phai dict), giong tang 2 that.
class _HoiLai(Exception):
    pass


def _doi_moc_stub(tg, hom_nay, bay_gio, loai_so, lich=None):
    import datetime
    if not isinstance(bay_gio, datetime.datetime) or loai_so not in ("san_xuat", "kho", "mua_hang", "ke_hoach"):
        return _HoiLai("tham_so_khong_hop_le")
    ngay = hom_nay.isoformat() if hasattr(hom_nay, "isoformat") else str(hom_nay)
    return {"from": ngay, "to": ngay, "do_chi_tiet": "stub", "nguon": "khung"}


stub = types.ModuleType("app.planner.kieu_thoi_gian")
stub.doi_moc = _doi_moc_stub
sys.modules["app.planner.kieu_thoi_gian"] = stub
os.environ["HIEU_CAU_KHUNG"] = "bong"
os.environ["HIEU_CAU_THOI_GIAN"] = "bat"
ts._khung_luot.set({"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"},
                                     "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}})
t = ts.tool_by_name("san_luong")
plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {}}
ra = ts.reconcile_with_text(plan, "san luong sang gio", {})["args"]
hom_nay = gio_vn.hom_nay().isoformat()
check("RV4 bat + tang 2: moc ngay hom nay cho 'sang gio'",
      (ra.get("from"), ra.get("to")) == (hom_nay, hom_nay), ra)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
