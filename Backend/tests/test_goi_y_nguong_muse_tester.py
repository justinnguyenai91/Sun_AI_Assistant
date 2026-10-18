"""MUSE-C2 tester: ca pha goi_y_nguong. Chay: cd Backend && python tests/test_goi_y_nguong_muse_tester.py"""
import logging
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.ai import moc_noi_tai as m

NAN, INF = float("nan"), float("inf")
loi = []
n = 0


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__()
        self.rs = []

    def emit(self, r):
        self.rs.append(r)


cap = _Cap()
logging.getLogger("app.ai.moc_noi_tai").addHandler(cap)
logging.getLogger("app.ai.moc_noi_tai").setLevel(logging.DEBUG)


def nd(entries, dvd="dòng"):
    return {"moc": {"ngang_hang": {"don_vi_dem": dvd, "chi_so": entries}}}


def chay(ten, d, kỳ_vong, log_ok=False):
    global n
    n += 1
    cap.rs.clear()
    try:
        r = m.goi_y_nguong(d)
    except BaseException as e:  # noqa: BLE001
        loi.append("%s: NEM %r" % (ten, e))
        return
    if r != kỳ_vong:
        loi.append("%s: %r != %r" % (ten, r, kỳ_vong))
    if not log_ok and cap.rs:
        loi.append("%s: co log %r" % (ten, [x.getMessage() for x in cap.rs]))


def tn(g, ten="L1", t="yield"):
    return [{"loai": "tot_nhat", "chi_so": t, "gia_tri": g, "ten": ten, "don_vi_dem": "dòng"}]


def e(**k):
    x = {"chi_so": "yield"}
    x.update(k)
    return x


big = 10 ** 400
# gia tri so hop le/khong
chay("int khong lo", nd([e(muc_chung=big)]), [])
chay("int khong lo tot_nhat", nd([e(tot_nhat=[["L1", big]])]), [])
chay("am hop le", nd([e(muc_chung=-5)]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": -5}])
chay("0 muc chung", nd([e(muc_chung=0)]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 0}])
chay("-inf", nd([e(muc_chung=-INF, tot_nhat=[["L1", -INF]])]), [])
chay("Fraction bi bo", nd([e(muc_chung=Fraction(1, 2))]), [])
chay("chuoi so bi bo", nd([e(muc_chung="80", tot_nhat=[["L1", "90"]])]), [])
chay("bool tot_nhat", nd([e(tot_nhat=[["L1", False]])]), [])
# tot_nhat hinh dang
chay("tot_nhat dict", nd([e(tot_nhat={"L1": 90})]), [])
chay("tot_nhat chuoi", nd([e(tot_nhat="L1")]), [])
chay("tot_nhat so", nd([e(tot_nhat=5)]), [])
chay("tot_nhat phan tu dau chuoi", nd([e(tot_nhat=["L1", 90])]), [])
chay("tot_nhat phan tu dau dict", nd([e(tot_nhat=[{"a": 1}])]), [])
chay("tot_nhat ngan", nd([e(tot_nhat=[["L1"]])]), [])
chay("tot_nhat rong list ben trong", nd([e(tot_nhat=[[]])]), [])
chay("ten rong", nd([e(tot_nhat=[["", 90]])]), [])
chay("ten None", nd([e(tot_nhat=[[None, 90]])]), [])
chay("ten so", nd([e(tot_nhat=[[7, 90]])]), [])
chay("tuple ok", nd([e(tot_nhat=(("L1", 90.5, "x"),))]), tn(90.5))
chay("ten khoang trang giu", nd([e(tot_nhat=[[" ", 1]])]), tn(1, " "))
# rac rieng phan tu
chay("rac giua", nd([None, 5, "x", [], e(muc_chung=80), {"chi_so": 3}, e(chi_so="yield", muc_chung=NAN)]),
     [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}])
chay("chi_so la list", nd([{"chi_so": ["yield"], "muc_chung": 1}, e(muc_chung=2)]),
     [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 2}])
chay("rac chi_so nhung ten ok", nd([{"chi_so": "khong_ton_tai_xyz", "muc_chung": 1}]), [])
# nd/chi_so cap tren
chay("nh chi_so khong list", {"moc": {"ngang_hang": {"chi_so": {"a": 1}}}}, [])
chay("nd rong", {}, [])
chay("moc la list", {"moc": []}, [])
# nuot loi lap trinh: phan tu lam _chieu hong -> khong log (ghi nhan)
class Boom(str):
    def __hash__(self):
        raise RuntimeError("boom")
chay("str con hash hong", nd([{"chi_so": Boom("yield"), "muc_chung": 1}, e(muc_chung=2)]),
     [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 2}])
# e.get gay loi
class D(dict):
    def get(self, *a, **k):
        raise ValueError("x")
chay("dict con get hong", nd([D(chi_so="yield"), e(muc_chung=3)]),
     [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 3}])

if loi:
    print("HONG:")
    for x in loi:
        print(" -", x)
    sys.exit(1)
print("DAT - 0 loi / %d ca" % n)
