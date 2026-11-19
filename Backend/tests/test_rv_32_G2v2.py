# -*- coding: utf-8 -*-
"""MUSE-R-32-G2v2 (nguoi cham M1) - test tham do vong 2 cho bai MUSE-32-G2v2.
Chi kiem HANH VI cua hieu_cau.kiem_khung / tool_selector.reconcile_with_text, khong kiem chuoi ma nguon,
khong chep bang/regex cua san pham. Chay: python tests/test_rv_32_G2v2.py (tu Backend).
Moi truong dung: goc + patch cua bai (v1 + v2). Tren ma v2: xanh het (23/23). Tren ma v1 (truoc v2):
9/23 sai (7 ca T3 bo + 2 ca bat); T3-6 va T3-8 von da bi bo tu v1 nho kiem truong liet ke /
kiem tap hop ngay, nen o day chi la luoi bao ve hoi quy, khong phai bang chung rieng cua v2.
Cac ca T3 deu la cau tieng Viet / tieng Anh nguoi dung nha may co the go, dung tu/cum co trong
fixture va bo chap nhan cua repo; khong trung 10 ca moi cua bai v2.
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


def kk(cau, tg):
    k = {"loai_cau": "data", "chi_so": ["oee"]}
    k["thoi_gian"] = tg
    return hc.kiem_khung(copy.deepcopy({"kind": "data", "khung": k}), cau)


def phai_bo(ten, cau, tg):
    r = kk(cau, tg)
    check(ten + ": khung van con", r is not None, r)
    if r is not None:
        check(ten + ": BO thoi_gian", "thoi_gian" not in r, r.get("thoi_gian"))


def phai_khong_ro(ten, cau, tg, mong=None):
    # E721 (a): a bad span asks back as khong_ro (mong holds the exact frame).
    r = kk(cau, tg)
    check(ten + ": khung van con", r is not None, r)
    if r is not None:
        check(ten + ": khong_ro (E721 a)", r.get("thoi_gian") == mong, r.get("thoi_gian"))


def phai_giu_khung(ten, cau, tg, mong=None):
    # E721 (b): the foreign verbatim field is dropped and the remaining frame
    # is kept at the same detail (mong holds the exact remaining frame).
    r = kk(cau, tg)
    check(ten + ": khung van con", r is not None, r)
    if r is not None:
        check(ten + ": GIU khung con lai (E721 b)", r.get("thoi_gian") == mong, r.get("thoi_gian"))


def phai_giu(ten, cau, tg):
    r = kk(cau, tg)
    check(ten, r is not None and r.get("thoi_gian", {}).get("kieu") == tg["kieu"], r.get("thoi_gian") if r else None)


# T3: truong ngoai tap truong cua kieu (cung lop voi RV1-RV3, chua duoc bai liet ke).
# E721 (GS E721, Q19): T3-6 asks back (khong_ro); the other T3 cases keep the
# remaining frame at the same detail. The drop-the-whole-frame rule is superseded.
# E721 (b): drop the foreign verbatim field, keep the remaining month frame.
phai_giu_khung("T3-1 ky_lich + gio_bat_dau_nguyen_van", "lỗi tháng trước từ 8 giờ",
               {"kieu": "ky_lich", "nguyen_van": "tháng trước", "don_vi": "thang", "vi_tri": "truoc",
                "gio_bat_dau_nguyen_van": "8 giờ"},
               {"kieu": "ky_lich", "nguyen_van": "tháng trước", "don_vi": "thang", "vi_tri": "truoc"})
# E721 (b): drop the foreign verbatim field, keep the remaining ca frame.
phai_giu_khung("T3-2 ca + so_nguyen_van", "sản lượng ca 2 3 ngày gần đây",
               {"kieu": "ca", "nguyen_van": "ca 2", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "nay"},
                "so_nguyen_van": "3 ngày"},
               {"kieu": "ca", "nguyen_van": "ca 2", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "nay"}})
# E721 (b): drop the foreign verbatim field, keep the remaining day-range frame.
phai_giu_khung("T3-3 gan_day + thang_nguyen_van", "lỗi 3 ngày gần đây tháng 10",
               {"kieu": "gan_day", "nguyen_van": "3 ngày gần đây", "don_vi": "ngay", "so_nguyen_van": "3 ngày",
                "thang_nguyen_van": "10"},
               {"kieu": "gan_day", "nguyen_van": "3 ngày gần đây", "don_vi": "ngay", "so_nguyen_van": "3 ngày"})
# E721 (b): drop the foreign verbatim field, keep the remaining named-date frame.
phai_giu_khung("T3-4 ngay_ten + so_nguyen_van", "lỗi ngày 21/10 trong 3 ngày",
               {"kieu": "ngay_ten", "nguyen_van": "ngày 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10",
                "so_nguyen_van": "3 ngày"},
               {"kieu": "ngay_ten", "nguyen_van": "ngày 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"})
# E721 (b): drop the foreign verbatim field, keep the remaining range frame.
phai_giu_khung("T3-5 khoang + ca_nguyen_van", "sản lượng từ 1/10 đến 15/10 ca 2",
               {"kieu": "khoang", "nguyen_van": "từ 1/10 đến 15/10",
                "tu": {"kieu": "ngay_ten", "nguyen_van": "1/10", "ngay_nguyen_van": "1/10"},
                "den": {"kieu": "ngay_ten", "nguyen_van": "15/10", "ngay_nguyen_van": "15/10"},
                "ca_nguyen_van": "ca 2"},
               {"kieu": "khoang", "nguyen_van": "từ 1/10 đến 15/10",
                "tu": {"kieu": "ngay_ten", "nguyen_van": "1/10", "ngay_nguyen_van": "1/10"},
                "den": {"kieu": "ngay_ten", "nguyen_van": "15/10", "ngay_nguyen_van": "15/10"}})
# E721 (a): the frame carries a named-date anchor (moc 1/10) and the foreign
# field is a time-value field, so the decision asks back rather than risking
# a wider period (rule (4) of _e721_decide_frame).
phai_khong_ro("T3-6 tu_moc_den_nay + don_vi", "sản lượng từ 1/10 tới giờ",
              {"kieu": "tu_moc_den_nay", "nguyen_van": "từ 1/10 tới giờ",
               "moc": {"kieu": "ngay_ten", "nguyen_van": "1/10", "ngay_nguyen_van": "1/10"}, "don_vi": "thang"},
              {"kieu": "khong_ro", "nguyen_van": "từ 1/10 tới giờ"})
# E721 (b): drop the foreign verbatim field, keep the remaining month frame.
phai_giu_khung("T3-7 en ky_lich + ca_nguyen_van", "shift 2 defects last month",
               {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang", "vi_tri": "truoc",
                "ca_nguyen_van": "shift 2"},
               {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang", "vi_tri": "truoc"})
# E721 (b): drop the foreign verbatim field inside the day dict, keep the ca frame.
phai_giu_khung("T3-8 ca ngay them ca_nguyen_van", "sản lượng ca 2 hôm qua",
               {"kieu": "ca", "nguyen_van": "ca 2 hôm qua", "ca_nguyen_van": "ca 2",
                "ngay": {"vi_tri": "truoc", "ca_nguyen_van": "ca 2"}},
               {"kieu": "ca", "nguyen_van": "ca 2 hôm qua", "ca_nguyen_van": "ca 2",
                "ngay": {"vi_tri": "truoc"}})
# E721 (b): drop the foreign verbatim field at the top level and inside den,
# keep the remaining range frame at the same detail.
phai_giu_khung("T3-9 khoang den=ngay_ten + ca_nguyen_van", "sản lượng từ 1/10 đến ngày 21/10 ca 2",
               {"kieu": "khoang", "nguyen_van": "từ 1/10 đến ngày 21/10",
                "tu": {"kieu": "ngay_ten", "nguyen_van": "1/10", "ngay_nguyen_van": "1/10"},
                "den": {"kieu": "ngay_ten", "nguyen_van": "ngày 21/10", "ngay_nguyen_van": "21",
                       "thang_nguyen_van": "10", "ca_nguyen_van": "ca 2"}},
               {"kieu": "khoang", "nguyen_van": "từ 1/10 đến ngày 21/10",
                "tu": {"kieu": "ngay_ten", "nguyen_van": "1/10", "ngay_nguyen_van": "1/10"},
                "den": {"kieu": "ngay_ten", "nguyen_van": "ngày 21/10", "ngay_nguyen_van": "21",
                       "thang_nguyen_van": "10"}})

# Doi chung GIU (de ban sua khong chua bang cach bo het): truong dung kieu, va dang ngay=ngay_ten
# cua ca/trong_ngay (khung con ngay co chu y theo thiet ke, khong phai truong ngoai tap).
phai_giu("GIU trong_ngay + gio_bat_dau_nguyen_van", "sản lượng từ 8 giờ đến giờ",
         {"kieu": "trong_ngay", "nguyen_van": "từ 8 giờ đến giờ", "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
          "ket_thuc": "bay_gio", "gio_bat_dau_nguyen_van": "8 giờ"})
phai_giu("GIU ca + ngay=ngay_ten", "sản lượng ca 2 ngày 21/10",
         {"kieu": "ca", "nguyen_van": "ca 2 ngày 21/10", "ca_nguyen_van": "ca 2",
          "ngay": {"kieu": "ngay_ten", "nguyen_van": "ngày 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}})
phai_giu("GIU trong_ngay + ngay=ngay_ten", "sản lượng sáng giờ ngày 21/10",
         {"kieu": "trong_ngay", "nguyen_van": "sáng giờ ngày 21/10",
          "ngay": {"kieu": "ngay_ten", "nguyen_van": "ngày 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"},
          "bat_dau": "dau_ca", "ket_thuc": "bay_gio"})

# Bat: loai_so kho (nhap_kho -> kho) qua stub dung hop dong doi_moc, nhu RV4 nhung khac cong cu.
if hasattr(ts, "_khung_luot") and hasattr(ts, "reconcile_with_text"):
    class _HoiLai(Exception):
        pass

    def _doi_moc_stub(tg, hom_nay, bay_gio, loai_so, lich=None):
        import datetime
        if not isinstance(bay_gio, datetime.datetime) or loai_so not in ("san_xuat", "kho", "mua_hang", "ke_hoach"):
            return _HoiLai("tham_so_khong_hop_le")
        ngay = hom_nay.isoformat() if hasattr(hom_nay, "isoformat") else str(hom_nay)
        return {"from": ngay, "to": ngay}

    sys.modules["app.planner.kieu_thoi_gian"] = types.ModuleType("app.planner.kieu_thoi_gian")
    sys.modules["app.planner.kieu_thoi_gian"].doi_moc = _doi_moc_stub
    os.environ["HIEU_CAU_KHUNG"] = "bong"
    os.environ["HIEU_CAU_THOI_GIAN"] = "bat"
    ts._khung_luot.set({"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"},
                                      "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}})
    _t = ts.tool_by_name("nhap_kho")
    _plan = {"kind": "data", "tool": "nhap_kho", "entity": _t["entity"], "args": {}}
    _ra = ts.reconcile_with_text(_plan, "nhập kho sáng giờ", {})["args"]
    _hn = gio_vn.hom_nay().isoformat()
    check("BAT kho + tang 2: moc ngay hom nay cho 'sang gio'", (_ra.get("from"), _ra.get("to")) == (_hn, _hn), _ra)
    _dem = getattr(ts, "DEM_THOI_GIAN_BAT", {}) or {}
    _truoc = _dem.get("thieu_loai_so", 0)
    # maintenance gained a figure type with H67 (3eab2eaf); root_cause still has none
    _plan2 = {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {}}
    ts._khung_luot.set({"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"},
                                      "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}})
    ts.reconcile_with_text(_plan2, "nguyên nhân sáng giờ", {})
    _dem2 = getattr(ts, "DEM_THOI_GIAN_BAT", {}) or {}
    check("BAT thieu loai_so -> ghi dem", _dem2.get("thieu_loai_so", 0) > _truoc, _dem2)
else:
    check("BAT: can khung_luot + reconcile_with_text (ma truoc v1)", False, None)
    check("BAT: can DEM_THOI_GIAN_BAT (ma truoc v2)", False, None)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)

