# -*- coding: utf-8 -*-
"""E624 audit sample: real-path cases for hand-assigned frame keys.

Audit (script /tmp/audit_e624b.py, output /tmp/audit_e624b.out): a test
file matches when it assigns a turn frame by hand (_khung_luot.set( or
khung_luot =); a key is CHI_GAN_TAY when the same file has no real-path
case (to_legacy_obj -> kiem_khung) mentioning that key outside the
hand-assigned windows. 44 files matched, 73 CHI_GAN_TAY file+key pairs.

CHI_GAN_TAY file counts per key: thoi_gian 22, doi_tuong 10, chi_so 8,
chieu 4, pham_vi 4, sap_xep 4, detail 4, cum_ky_nguyen_van 3,
nha_may_nguyen_van 3, chua_hieu 3, hien_thi 3, tham_chieu_cau_truoc 2,
y_dinh 2, lenh_nguong 1. CO_DUONG_THAT (no CHI_GAN_TAY pair in the same
file): test_dem1_generic_object, test_e138_khe19_generic_slot,
test_e312_ts_s1, test_e312_de_xoa, test_plan_carries_frame,
probe_ko_ma_latin_lop_chan, test_1b_open_period_cut.

This file samples the 8 most hand-assigned real frame keys, one
real-path case each: ticket -> to_legacy_obj -> kiem_khung ->
reconcile_with_text. Each case checks the key at all three stages, so
a failure names the stage that dropped it. A failing case is a real
drop, reported as '# ROT (CAN-S2)' in XONG.txt.

Not sampled: dims_mode (no ticket field, no adapter code and no prompt
mention in this base) and detail (an args key, not a frame key; the
ticket has no detail field, so no ticket -> frame path exists for it).

Run: python tests/test_e624_gan_tay_phieu.py (from the Backend directory).
"""
import copy
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


def ticket(**over):
    base = {
        "loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "",
                      "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    base.update(over)
    return base


from app.planner import hieu_cau  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.tool_selector import reconcile_with_text  # noqa: E402


def real_path(tk, cau):
    """Ticket -> legacy obj -> checked frame -> reconciled plan."""
    obj = ta.to_legacy_obj(copy.deepcopy(tk))
    kh = hieu_cau.kiem_khung(obj, cau, {})
    plan = None
    if isinstance(kh, dict):
        plan = {"kind": "data", "tool": obj.get("tool"),
                "args": copy.deepcopy(obj.get("args") or {}), "khung": kh}
        plan = reconcile_with_text(plan, cau, {})
    return obj, kh, plan


def frame(obj):
    return (obj.get("khung") or {}) if isinstance(obj, dict) else {}


CAU = "sản lượng tháng 9 của line CA01"
BASE = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
              doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
BASE["thoi_gian"]["kieu"] = "ky_lich"
BASE["thoi_gian"]["nguyen_van"] = "tháng 9"
BASE["thoi_gian"]["thang_nguyen_van"] = "tháng 9"
# 1. thoi_gian (khoang) + 7. cum_ky_nguyen_van ride the same ticket.
_tk = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
             doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk["thoi_gian"].update(kieu="khoang", nguyen_van="từ 3/11 đến 9/11",
                         tu_nguyen_van="3/11", den_nguyen_van="9/11")
_cau = "sản lượng từ 3/11 đến 9/11 của line CA01"
_o, _k, _p = real_path(_tk, _cau)
check("thoi_gian adapter", frame(_o).get("thoi_gian", {}).get("kieu") == "khoang", _o)
check("thoi_gian kiem_khung", isinstance(_k, dict) and _k.get("thoi_gian", {}).get("kieu") == "khoang", _k)
check("thoi_gian reconcile", isinstance(_p, dict) and frame(_p).get("thoi_gian", {}).get("kieu") == "khoang", _p)
check("cum_ky_nguyen_van adapter", frame(_o).get("cum_ky_nguyen_van") == "từ 3/11 đến 9/11", _o)
check("cum_ky_nguyen_van kiem_khung", isinstance(_k, dict) and _k.get("cum_ky_nguyen_van") == "từ 3/11 đến 9/11", _k)
check("cum_ky_nguyen_van reconcile", isinstance(_p, dict) and frame(_p).get("cum_ky_nguyen_van") == "từ 3/11 đến 9/11", _p)

# 2. doi_tuong + 3. chi_so on the base ticket.
_o, _k, _p = real_path(BASE, CAU)
check("doi_tuong adapter", frame(_o).get("doi_tuong") == [{"nguyen_van": "CA01", "loai": "line"}], _o)
check("doi_tuong kiem_khung", isinstance(_k, dict) and any(
    (d or {}).get("nguyen_van") == "CA01" for d in (_k.get("doi_tuong") or [])), _k)
check("doi_tuong reconcile", isinstance(_p, dict) and any(
    (d or {}).get("nguyen_van") == "CA01" for d in (frame(_p).get("doi_tuong") or [])), _p)
check("chi_so adapter", frame(_o).get("chi_so") == ["actual_production_qty"], _o)
check("chi_so kiem_khung", isinstance(_k, dict) and "actual_production_qty" in (_k.get("chi_so") or []), _k)
check("chi_so reconcile", isinstance(_p, dict) and "actual_production_qty" in (frame(_p).get("chi_so") or []), _p)

# 4. chieu from chia_theo.
_tk = copy.deepcopy(BASE)
_tk["chia_theo"] = ["line"]
_o, _k, _p = real_path(_tk, CAU)
check("chieu adapter", frame(_o).get("chieu") == ["line"], _o)
check("chieu kiem_khung", isinstance(_k, dict) and "line" in (_k.get("chieu") or []), _k)
check("chieu reconcile", isinstance(_p, dict) and "line" in (frame(_p).get("chieu") or []), _p)

# 5. pham_vi (tool nhap_kho owns the loai_nhap key).
_tk = ticket(cong_cu="nhap_kho", pham_vi=[{"khoa": "loai_nhap", "gia_tri": "mua", "nguyen_van": "nhập mua"}])
_tk["thoi_gian"]["kieu"] = "ky_lich"
_tk["thoi_gian"]["nguyen_van"] = "tháng 9"
_tk["thoi_gian"]["thang_nguyen_van"] = "tháng 9"
_o, _k, _p = real_path(_tk, "nhập mua tháng 9")
check("pham_vi adapter", frame(_o).get("pham_vi", {}).get("loai_nhap", {}).get("gia_tri") == "mua", _o)
check("pham_vi kiem_khung", isinstance(_k, dict) and _k.get("pham_vi", {}).get("loai_nhap", {}).get("gia_tri") == "mua", _k)
check("pham_vi reconcile", isinstance(_p, dict) and frame(_p).get("pham_vi", {}).get("loai_nhap", {}).get("gia_tri") == "mua", _p)

# 6. sap_xep.
_tk = copy.deepcopy(BASE)
_tk["sap_xep"] = {"chieu": "giam", "so_luong_nguyen_van": "top 5"}
_o, _k, _p = real_path(_tk, CAU + ", top 5")
check("sap_xep adapter", frame(_o).get("sap_xep", {}).get("chieu") == "giam", _o)
check("sap_xep kiem_khung", isinstance(_k, dict) and _k.get("sap_xep", {}).get("chieu") == "giam", _k)
check("sap_xep reconcile", isinstance(_p, dict) and frame(_p).get("sap_xep", {}).get("chieu") == "giam", _p)

# 8. hien_thi.
_tk = copy.deepcopy(BASE)
_tk["hien_thi"] = {"ten_ma": "", "bieu_do": "bar", "an_cot": []}
_o, _k, _p = real_path(_tk, CAU)
check("hien_thi adapter", frame(_o).get("hien_thi", {}).get("bieu_do") == "bar", _o)
check("hien_thi kiem_khung", isinstance(_k, dict) and _k.get("hien_thi", {}).get("bieu_do") == "bar", _k)
check("hien_thi reconcile", isinstance(_p, dict) and frame(_p).get("hien_thi", {}).get("bieu_do") == "bar", _p)

print("Passed: %d/%d" % (cases - fails, cases))
if __name__ == "__main__":
    sys.exit(1 if fails else 0)

