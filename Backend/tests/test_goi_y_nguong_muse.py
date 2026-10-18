"""MUSE-C2: test goi_y_nguong chiu rac tung phan tu. Chi stdlib. Chay: cd Backend && python3 tests/test_goi_y_nguong_muse.py"""
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import yaml  # noqa: F401
except Exception:
    import types

    _yaml = types.ModuleType("yaml")

    def _safe_load(stream):
        return {"chi_so": {}}

    _yaml.safe_load = _safe_load
    sys.modules["yaml"] = _yaml

from app.ai import moc_noi_tai as m

NAN = float("nan")
INF = float("inf")

GOOD = {"moc": {"ngang_hang": {"don_vi_dem": "dòng", "chi_so": [
    {"chi_so": "yield", "muc_chung": 80, "tot_nhat": [["L1", 90]]},
]}}}
GOOD_EXP = [
    {"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80},
    {"loai": "tot_nhat", "chi_so": "yield", "gia_tri": 90, "ten": "L1", "don_vi_dem": "dòng"},
]

CASES = []


def nd_tot(tn, mc=80):
    e = {"chi_so": "yield", "tot_nhat": tn}
    if mc != "ABSENT":
        e["muc_chung"] = mc
    return {"moc": {"ngang_hang": {"don_vi_dem": "dòng", "chi_so": [e]}}}


# 1-2: hop le
CASES.append(("hop_le_tron", GOOD, GOOD_EXP))
CASES.append(("hop_le_tong", {"tong": {"yield": {"gop": True, "gia_tri": 70}}, "so_dong": 2},
              [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 70.0}]))
# 3-11: tot_nhat rac -> chi giu muc_chung
CASES.append(("tot_chuoi", nd_tot("abc"), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
CASES.append(("tot_dict", nd_tot({}), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
CASES.append(("tot_rong", nd_tot([]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
CASES.append(("tot_trong_rong", nd_tot([[]]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
CASES.append(("tot_thieu", nd_tot([["A"]]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
CASES.append(("tot_ten_so", nd_tot([[1, 2]]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
CASES.append(("tot_gia_tri_chuoi", nd_tot([["A", "x"]]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
CASES.append(("tot_nan", nd_tot([["A", NAN]]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
CASES.append(("tot_bool", nd_tot([["A", True]]), [{"loai": "muc_chung", "chi_so": "yield", "gia_tri": 80}]))
# 12-15: muc_chung rac -> chi giu tot_nhat
TN = [{"loai": "tot_nhat", "chi_so": "yield", "gia_tri": 90, "ten": "L1", "don_vi_dem": "dòng"}]
CASES.append(("mc_none_tot_ok", nd_tot([["L1", 90]], mc=None), TN))
CASES.append(("mc_chuoi", nd_tot([["L1", 90]], mc="80"), TN))
CASES.append(("mc_bool", nd_tot([["L1", 90]], mc=True), TN))
CASES.append(("mc_inf", nd_tot([["L1", 90]], mc=INF), TN))
# 16: mot rac + mot tot
CASES.append(("rac_va_tot", {"moc": {"ngang_hang": {"don_vi_dem": "dòng", "chi_so": [
    {"chi_so": "yield", "muc_chung": "x", "tot_nhat": "abc"},
    {"chi_so": "yield", "muc_chung": 80, "tot_nhat": [["L1", 90]]},
]}}}, GOOD_EXP))
# 17: nd khong phai dict
CASES.append(("nd_khong_dict", [1, 2], []))


def main():
    fails = 0
    recs = []
    h = logging.Handler()
    h.emit = lambda r: recs.append(r.getMessage())
    lg = logging.getLogger("app.ai.moc_noi_tai")
    lg.addHandler(h)
    lg.setLevel(logging.DEBUG)
    try:
        for name, nd, exp in CASES:
            recs.clear()
            try:
                got = m.goi_y_nguong(nd)
            except Exception as ex:  # noqa: BLE001
                print("LOI %s: nem %r" % (name, ex))
                fails += 1
                continue
            if got != exp:
                print("LOI %s: got=%r exp=%r" % (name, got, exp))
                fails += 1
            elif any("goi_y_nguong loi" in x for x in recs):
                print("LOI %s: co log goi_y_nguong loi %r" % (name, recs))
                fails += 1
    finally:
        lg.removeHandler(h)
    # mau "DAT|HONG — n loi" de run_all._score doc duoc so loi (ca 17 test_run_all)
    print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, len(CASES)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
