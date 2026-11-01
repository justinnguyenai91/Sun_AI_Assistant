# -*- coding: utf-8 -*-
"""B65-3b luot 1 — so chi so mot nguon (muc `chi_so` trong config/danh_gia.yaml) + cham theo chieu tot.

  A. So that: chieu tot dung bang chu SP 16/10 (H47), vuot 100 (H48), ton kho khong cham (H49), so tuyet doi chi
     cham khi nguoi dung dat nguong (H50); nguong chinh thuc van rong (H36 c); cot tu / mau khop chi_so; _TEN sinh tu
     so giu dung anh xa cu.
  B. So loi / thieu -> rong, khong cham (khong doan): thieu file, chi_so sai kieu, muc sai chieu, thanh phan
     (BAI58 policy (a): rieng YAML hong -> nem YamlChatLoi, khong con -> rong);
     la, ten goi trung; so rong -> nhan_dinh khong trang thai, gop "khong gop", heatmap khong dao mau.
  C. nhan_dinh: chi so x co / khong nguong x ky mo / dong x vuot 100 x bat thuong / khong san luong; nguong lech chieu,
     khoang, nguong rac; ca 7383 (DJVN: ARMC OEE 26,6%; ARMA OEE null KH 0 TT 0; PR01 OP 2319,91%) voi oee >= 95.
  D. response_blocks heatmap: lower_is_better + cot uu tien lay tu so.
  E. Grep gac: 0 danh sach ten chi so cung ngoai so trong nhan_dinh.py / chi_so.py / heatmap cua response_blocks.

0 luot MES / Groq. Chay: python tests/test_so_chi_so_chung.py (tu Backend).
"""
import ast
import datetime as dt
import inspect
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.planner import chi_so as C  # noqa: E402
from app.yaml_chat import YamlChatLoi  # noqa: E402  # BAI58 policy (a): broken config YAML raises, it does not fall back
from app import response_blocks as RB  # noqa: E402

fails = 0
n_ca = 0
_ORIG = gio_vn.bay_gio


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def dat_gio(y, m, d, hh, mm):
    moc = dt.datetime(y, m, d, hh, mm, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)


def tt(nd, ten, cs):
    return [s["trang_thai"] for s in nd["trang_thai"] if s["ten"] == ten and s["chi_so"] == cs]


def muc(nd, ten, cs):
    return next((s for s in nd["trang_thai"] if s["ten"] == ten and s["chi_so"] == cs), None)


dat_gio(2026, 10, 15, 14, 0)   # hom nay VN = 15/10
KY_DONG = ("2026-09-01", "2026-09-30")
KY_MO = ("2026-10-01", "2026-10-15")
SO = C.SO

# ------------------------------------------------------------------ A. so that
CAO = ("plan_attainment", "yield", "oa", "op", "oq", "oee", "tien_do_po", "pass_rate", "pm_hoan_thanh", "pm_dung_han")
THAP = ("defect", "defect_ppm", "so_loi", "ng_iqc", "phut_dung", "so_lan_dung", "gio_dung", "scrap", "cham_po",
        "thieu_vat_tu")
for k in CAO:
    check("A H47 %s cao_tot" % k, SO.get(k, {}).get("chieu") == "cao_tot", SO.get(k))
for k in THAP:
    check("A H47 %s thap_tot" % k, SO.get(k, {}).get("chieu") == "thap_tot", SO.get(k))
check("A H48 vuot_100_dat: dat KH / tien do PO / fulfillment",
      all(SO[k]["vuot_100_dat"] for k in ("plan_attainment", "tien_do_po", "fulfillment"))
      and not any(SO[k]["vuot_100_dat"] for k in SO if k not in ("plan_attainment", "tien_do_po", "fulfillment")))
check("A H48 dat KH khong tran 100", not SO["plan_attainment"]["tran_100"])
check("A tran 100: OA / OP / OQ / OEE", all(SO[k]["tran_100"] for k in ("oa", "op", "oq", "oee")))
check("A H49 ton kho khong cham, du cot", SO["ton_kho"]["chieu"] == "khong_cham"
      and {"stock_qty", "line_stock_qty", "supplier_stock_qty", "available_qty"} <= set(SO["ton_kho"]["cot"]))
check("A H50 san luong / nang suat cao_tot chi gia dinh", all(SO[k]["chieu"] == "cao_tot" and SO[k]["cham"] == "gia_dinh"
                                                             for k in ("san_luong", "nang_suat")))
check("A H50 cycle thap_tot chi gia dinh, so loi chi gia dinh",
      SO["cycle"]["chieu"] == "thap_tot" and SO["cycle"]["cham"] == "gia_dinh" and SO["so_loi"]["cham"] == "gia_dinh")
check("A H50 tact khong cham", SO["tact"]["chieu"] == "khong_cham")
check("A H36 c: nguong chinh thuc van rong", N.nap_nguong() == {})
check("A cot san luong trong so = chi_so._SL", tuple(SO["san_luong"]["cot"]) == C._SL)
check("A cot so loi trong so = chi_so._LOI", tuple(SO["so_loi"]["cot"]) == C._LOI)
check("A mau OQ = chi_so._SL, mau OA = phut lich", tuple(SO["oq"]["mau_cot"]) == C._SL
      and SO["oa"]["mau_cot"] == ["work_minutes"])
TEN_CU = {
    "plan_attainment": "plan_attainment", "plan_attainment_percent": "plan_attainment", "ty_le_dat": "plan_attainment",
    "defect": "defect", "defect_percent": "defect", "defect_rate": "defect", "ty_le_loi": "defect",
    "yield": "yield", "yield_percent": "yield", "yield_rate": "yield",
    "oa": "oa", "oa_pct": "oa", "availability_pct": "oa", "availability_rate": "oa",
    "op": "op", "op_pct": "op", "performance_rate": "op",
    "oq": "oq", "oq_pct": "oq", "quality_rate": "oq",
    "oee": "oee", "oee_pct": "oee",
}
check("A _TEN sinh tu so giu moi anh xa cu", all(C._TEN.get(k) == v for k, v in TEN_CU.items()),
      {k: C._TEN.get(k) for k in TEN_CU if C._TEN.get(k) != TEN_CU[k]})
check("A _TEN_VI / _TEN_EN (app.py doc) sinh tu so", set(N._TEN_VI) == set(SO) and N._TEN_EN["oee"] == "OEE"
      and N._TEN_VI["op"] == "OP (hiệu suất)")
check("A thu tu: 7 chi so san xuat dau so", list(SO)[:7] == ["plan_attainment", "defect", "yield", "oee", "oa", "op",
                                                             "oq"])
check("A cot nao cung chi thuoc mot chi so",
      len([c for m in SO.values() for c in m["cot"]]) == len({c for m in SO.values() for c in m["cot"]}))
check("A chieu_cot: defect_percent thap, oee_pct cao, 'stock_qty' (Ton kho) khong cham, cot la None",
      (C.chieu_cot("defect_percent"), C.chieu_cot("oee_pct"), C.chieu_cot("stock_qty"), C.chieu_cot("abc"),
       C.chieu_cot(None)) == ("thap_tot", "cao_tot", "khong_cham", None, None))
# gop giu so cu (OEE nhan 3 thanh phan tu so)
OEE_PHUT = [{"line": "A", "work_minutes": 480, "loss_minutes": 48, "operating_minutes": 432, "ideal_minutes": 400,
             "actual_qty": 100, "defect_qty": 2},
            {"line": "B", "work_minutes": 480, "loss_minutes": 0, "operating_minutes": 480, "ideal_minutes": 240,
             "actual_qty": 50, "defect_qty": 0}]
g = C.gop(OEE_PHUT, "oee")
oa_, op_, oq_ = (480 + 480 - 48) / 960 * 100, 640 / 912 * 100, 148 / 150 * 100
check("A gop OEE = OA x OP x OQ tu Σ, cach gop ghi ky hieu", g["gop"] and g["gia_tri"] == round(oa_ * op_ * oq_ / 10000, 2)
      and g["cach_gop_ma"] == {"ma": "tich", "ky": ["OA", "OP", "OQ"]}, g)
check("A gop dat KH / loi / yield giu cong thuc", C.gop([{"totalPlanQty": 200, "totalActualQty": 150,
                                                         "totalDefectQty": 3}], "plan_attainment")["gia_tri"] == 75.0
      and C.gop([{"actual_qty": 150, "defect_qty": 3}], "defect")["gia_tri"] == 2.0
      and C.gop([{"actual_qty": 150, "defect_qty": 3}], "yield")["gia_tri"] == 98.0)
check("A gop chi so khong co cong thuc (pass_rate) -> khong gop", C.gop([{"pass_rate_pct": 90}], "pass_rate")["gop"] is False)
check("A can_them_de_dat: 95% x 1000 - 500 = 450; da dat / KH 0 / rac -> None",
      (C.can_them_de_dat(500, 1000, 95), C.can_them_de_dat(960, 1000, 95), C.can_them_de_dat(1, 0, 95),
       C.can_them_de_dat("x", 10, 95), C.can_them_de_dat(0, 1000, 95.0)) == (450, None, None, None, 950))

# ------------------------------------------------------------------ B. so loi -> rong
t = tempfile.mkdtemp()
try:
    def ghi(ten, noi_dung):
        p = os.path.join(t, ten)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(noi_dung)
        return p
    check("B thieu file -> {}", C.so_chi_so(os.path.join(t, "khong_co.yaml")) == {})
    # BAI58 policy (a): YAML hong khong con "-> {}" ma nem YamlChatLoi kem ten tep + dong.
    try:
        C.so_chi_so(ghi("hong.yaml", "chi_so: [a, b\n  : x"))
        err_hong = None
    except YamlChatLoi as e:
        err_hong = e
    check("B YAML hong -> nem YamlChatLoi kem ten tep + dong", isinstance(err_hong, YamlChatLoi) and "hong.yaml" in str(err_hong) and ("dong" in str(err_hong) or "line" in str(err_hong)), err_hong)
    check("B chi_so la list -> {}", C.so_chi_so(ghi("list.yaml", "chi_so: [a, b]\n")) == {})
    check("B khong co muc chi_so -> {}", C.so_chi_so(ghi("rong.yaml", "nguong: {}\n")) == {})
    p = ghi("le.yaml", "\n".join([
        "chi_so:",
        "  tot: {ten_vi: Tốt, ten_en: Good, chieu: cao_tot, cot: [tot_pct]}",
        "  sai_chieu: {ten_vi: X, ten_en: X, chieu: cao_la_tot, cot: [x]}",
        "  sai_cham: {ten_vi: X, ten_en: X, chieu: cao_tot, cham: doi_khi, cot: [x2]}",
        "  sai_gop: {ten_vi: X, ten_en: X, chieu: cao_tot, gop: trung_binh, cot: [x3]}",
        "  sai_cot: {ten_vi: X, ten_en: X, chieu: cao_tot, cot: x4}",
        "  thieu_ten: {chieu: cao_tot, cot: [x5]}",
        "  cha: {ten_vi: C, ten_en: C, chieu: cao_tot, gop: nhan_thanh_phan, thanh_phan: [tot, khong_co], cot: [c]}",
        "  a1: {ten_vi: A, ten_en: A, chieu: cao_tot, cot: [a1c], ten_goi: [trung]}",
        "  a2: {ten_vi: B, ten_en: B, chieu: thap_tot, cot: [a2c], ten_goi: [trung]}",
        "  'dai': 5",
    ]))
    s_ = C.so_chi_so(p)
    check("B muc sai (chieu / cham / gop / cot / thieu ten / khong dict) bi bo, muc dung giu",
          set(s_) == {"tot", "cha", "a1", "a2"}, list(s_))
    check("B cham mac dinh luon khi khong khai", s_["tot"]["cham"] == "luon")
    check("B thanh phan la -> bo thanh phan", s_["cha"]["thanh_phan"] == [])
    check("B ten goi thuoc 2 chi so -> bo (mo ho)", "trung" not in C._tao_ten(s_))
    # So rong (vd file hong luc nap): khong cham gi, khong doan
    luu = (C.SO, C._TEN, C._COT_SO)
    C.SO, C._TEN, C._COT_SO = {}, {}, {}
    try:
        o = N.nhan_dinh([{"lineCode": "L1", "plan_attainment_percent": 50, "oee_pct": 20}], "production", ky=KY_DONG,
                        nguong_gia_dinh={"oee": {"min": 95}})
        check("B so rong -> khong trang thai, khong tong", not o["trang_thai"] and not o["tong"], o)
        check("B so rong -> van_ban rong", N.van_ban(o, True) == "")
        check("B so rong -> gop khong gop", C.gop([{"totalPlanQty": 1, "totalActualQty": 1}], "plan_attainment")["gop"]
              is False)
        check("B so rong -> chieu_cot None", C.chieu_cot("defect_percent") is None)
    finally:
        C.SO, C._TEN, C._COT_SO = luu
    # So co chi so khoang (chu SP chua duyet chi so nao kieu nay — chi kiem co che)
    p = ghi("khoang.yaml", "chi_so:\n  nhiet: {ten_vi: Nhiệt độ, ten_en: Temp, don_vi: '%', chieu: khoang, "
                           "cot: [nhiet_pct]}\n")
    luu = (C.SO, C._TEN, C._COT_SO)
    C.SO = C.so_chi_so(p)
    C._TEN, C._COT_SO = C._tao_ten(C.SO), C._tao_cot(C.SO)
    try:
        R = [{"lineCode": "A", "nhiet_pct": 50}, {"lineCode": "B", "nhiet_pct": 70}, {"lineCode": "C", "nhiet_pct": 30}]
        o = N.nhan_dinh(R, None, ky=KY_DONG, nguong_gia_dinh={"nhiet": {"min": 40, "max": 60}})
        check("B khoang 40..60: A dat, B / C khong", (tt(o, "A", "nhiet"), tt(o, "B", "nhiet"), tt(o, "C", "nhiet"))
              == ([N.TT_DAT], [N.TT_KHONG_DAT], [N.TT_KHONG_DAT]), o["trang_thai"])
        check("B khoang: khoang cach B -10 (can giam), C +10",
              muc(o, "B", "nhiet")["khoang_cach"] == -10 and muc(o, "C", "nhiet")["khoang_cach"] == 10)
        v = N.van_ban(o, True)
        check("B khoang van ban: 'B cần giảm 10 điểm %', 'C cần thêm 10 điểm %', '40%..60%'",
              "B cần giảm 10 điểm %" in v and "C cần thêm 10 điểm %" in v and "40%..60%" in v, v)
        o = N.nhan_dinh(R, None, ky=KY_DONG, nguong_gia_dinh={"nhiet": {"min": 40}})
        check("B khoang chi min -> nguong chua ro y, khong cham", tt(o, "A", "nhiet") == [N.TT_KHONG_NGUONG])
        o = N.nhan_dinh(R, None, ky=KY_DONG, nguong_gia_dinh={"nhiet": {"min": 60, "max": 40}})
        check("B khoang min > max -> khong cham", tt(o, "A", "nhiet") == [N.TT_KHONG_NGUONG])
    finally:
        C.SO, C._TEN, C._COT_SO = luu
finally:
    shutil.rmtree(t)

# ------------------------------------------------------------------ C. nhan_dinh
# Ca 7383 (hoi thoai 1859): du lieu DJVN cua tin 7384 — so phut dung nhu planner ghi (ARMC work 1980, ideal 526,7)
R7384 = [
    {"lineCode": "ARMA", "plan_qty": 0, "actual_qty": 0, "defect_qty": 0, "work_minutes": 0, "loss_minutes": 0,
     "operating_minutes": 0, "ideal_minutes": 0, "oa_pct": None, "op_pct": None, "oq_pct": None, "oee_pct": None},
    {"lineCode": "ARMC", "plan_qty": 1000, "actual_qty": 790, "defect_qty": 0, "work_minutes": 1980,
     "loss_minutes": 0, "operating_minutes": 1980, "ideal_minutes": 526.7, "oa_pct": 100.0, "op_pct": 26.6,
     "oq_pct": 100.0, "oee_pct": 26.6},
    {"lineCode": "PR01", "plan_qty": 500, "actual_qty": 4000, "defect_qty": 0, "work_minutes": 480,
     "loss_minutes": 0, "operating_minutes": 480, "ideal_minutes": 11135.57, "oa_pct": 100.0, "op_pct": 2319.91,
     "oq_pct": 100.0, "oee_pct": 2319.91},
]
GD95 = {"oee": {"min": 95}}
for nm in ("DJVN1", "FAC01", None):
    o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_MO, nha_may=nm, nguong={}, nguong_gia_dinh=GD95)
    k = o["ky_mo_nguong"].get("oee") or {}
    check("C 7383 ky mo nm=%s: 1 line duoi 95 (ARMC), khoang cach 68,4" % nm,
          [x["ten"] for x in k.get("duoi", [])] == ["ARMC"] and k["duoi"][0]["khoang_cach"] == 68.4, k)
    check("C 7383 nm=%s: PR01 bat thuong, ARMA khong san luong, khong dem" % nm,
          [b["ten"] for b in k.get("bat_thuong", [])] == ["PR01"] and k.get("khong_san_luong") == ["ARMA"]
          and k.get("so_dat") == 0, k)
    check("C 7383 nm=%s: nguon gia_dinh, moi trang thai 'ky dang mo'" % nm,
          k.get("nguong", {}).get("nguon") == N.NGUON_GIA_DINH
          and all(s["trang_thai"] in (N.TT_KY_MO, N.TT_BAT_THUONG) for s in o["trang_thai"]))
    v = N.van_ban(o, True)
    check("C 7383 nm=%s van ban vi: 'kỳ đang mở', 'ngưỡng anh đặt ≥ 95%%', 'đến giờ có 1 line dưới 95%%', "
          "'68,4 điểm', PR01 / ARMA neu rieng" % nm,
          all(w in v for w in ("kỳ đang mở", "ngưỡng anh đặt ≥ 95%", "đến giờ có 1 line dưới 95%",
                               "ARMC 26,6%, cần thêm 68,4 điểm %", "Nêu riêng, không đếm",
                               "PR01 (OEE 2.319,91%, OP 2.319,91%)", "không có sản lượng — ARMA")), v)
    check("C 7383 nm=%s: khong 'dòng không đạt' / 'fail'" % nm, "dòng không đạt" not in v and "fail" not in v, v)
    ve = N.van_ban(o, False)
    check("C 7383 nm=%s van ban en: 'so far 1 line below 95%%', '68.4 pct points', 'the threshold you set'" % nm,
          all(w in ve for w in ("so far 1 line below 95%", "68.4 pct points", "the threshold you set",
                                "no output — ARMA")), ve)
# OEE "oee_pct" lam khoa nguong cung duoc (ten cot -> ten chi so)
o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_MO, nguong={}, nguong_gia_dinh={"oee_pct": {"min": 95}})
check("C nguong theo ten cot oee_pct", len((o["ky_mo_nguong"].get("oee") or {}).get("duoi", [])) == 1)
# Ky dong cung bang: cham dat / khong dat, PR01 bat thuong, ARMA khong gia tri
o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_DONG, nguong={}, nguong_gia_dinh=GD95)
check("C 7383 ky dong: ARMC khong dat, PR01 bat thuong, ARMA khong trang thai OEE",
      (tt(o, "ARMC", "oee"), tt(o, "PR01", "oee"), tt(o, "ARMA", "oee")) == ([N.TT_KHONG_DAT], [N.TT_BAT_THUONG], []))
v = N.van_ban(o, True)
check("C 7383 ky dong van ban: 'OEE theo ngưỡng anh đặt (≥ 95%): 0 dòng đạt, 1 dòng không đạt', khoang cach",
      "OEE theo ngưỡng anh đặt (≥ 95%): 0 dòng đạt, 1 dòng không đạt" in v
      and "ARMC cần thêm 68,4 điểm %" in v and not o["ky_mo_nguong"], v)
# Ky mo khong nguong: giu nhu cu (khong dem)
o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_MO, nguong={})
check("C ky mo khong nguong: ky_mo_nguong rong, van ban khong 'đến giờ có'",
      o["ky_mo_nguong"] == {} and "đến giờ có" not in N.van_ban(o, True))
# Nguong chinh thuc (tiem) trong ky mo: cung dem, ghi 'ngưỡng đã duyệt'
o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_MO, nha_may="DJVN1", nguong={"*": {"oee": {"min": 75}}})
v = N.van_ban(o, True)
check("C nguong chinh thuc ky mo: 'ngưỡng đã duyệt ≥ 75%', 'đến giờ có 1 line dưới 75%'",
      "ngưỡng đã duyệt ≥ 75%" in v and "đến giờ có 1 line dưới 75%" in v, v)
# H53: nguong anh dat thang nguong chinh thuc, ap moi nha may
o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_DONG, nha_may="FAC01",
                nguong={"FAC01": {"oee": {"min": 20}}}, nguong_gia_dinh=GD95)
check("C H53 gia dinh 95 thang chinh thuc 20", tt(o, "ARMC", "oee") == [N.TT_KHONG_DAT]
      and muc(o, "ARMC", "oee")["nguong"]["nguon"] == N.NGUON_GIA_DINH)

# Bang san xuat theo line: dat KH, loi, vuot 100, can them pcs
LINE = [{"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 190, "totalDefectQty": 1},
        {"lineCode": "L2", "totalPlanQty": 1000, "totalActualQty": 500, "totalDefectQty": 15},
        {"lineCode": "L3", "totalPlanQty": 300, "totalActualQty": 330, "totalDefectQty": 0}]
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nguong={})
check("C khong nguong: dat KH / loi / yield 'khong co nguong', san luong / so loi khong vao (H50)",
      {s["chi_so"] for s in o["trang_thai"]} == {"plan_attainment", "defect", "yield"}
      and all(s["trang_thai"] == N.TT_KHONG_NGUONG for s in o["trang_thai"]), o["trang_thai"])
check("C H48 L3 110% -> vuot 10, ghi chu 'vượt kế hoạch 10%'",
      [(x["ten"], x["vuot"]) for x in o["vuot_ke_hoach"]] == [("L3", 10.0)]
      and "L3 Tỷ lệ đạt kế hoạch 110% — vượt kế hoạch 10%" in N.van_ban(o, True), o["vuot_ke_hoach"])
check("C H48 en: '10% above plan'", "10% above plan" in N.van_ban(o, False))
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nguong={},
                nguong_gia_dinh={"plan_attainment": {"min": 95}, "defect": {"max": 1.5}})
check("C dat KH >= 95: L1 95 dat, L2 50 khong dat, L3 110 dat (vuot)",
      (tt(o, "L1", "plan_attainment"), tt(o, "L2", "plan_attainment"), tt(o, "L3", "plan_attainment"))
      == ([N.TT_DAT], [N.TT_KHONG_DAT], [N.TT_DAT]))
check("C H52 L2: 45 diem %, them 450 pcs", muc(o, "L2", "plan_attainment")["khoang_cach"] == 45.0
      and muc(o, "L2", "plan_attainment")["them_pcs"] == 450)
check("C loi <= 1,5 (thap_tot): L1 0,53 dat, L2 3 khong dat, khoang cach -1,5",
      tt(o, "L1", "defect") == [N.TT_DAT] and tt(o, "L2", "defect") == [N.TT_KHONG_DAT]
      and muc(o, "L2", "defect")["khoang_cach"] == -1.5)
v = N.van_ban(o, True)
check("C van ban: 'L2 cần thêm 45 điểm % (thêm 450 pcs)', 'L2 cần giảm 1,5 điểm %'",
      "L2 cần thêm 45 điểm % (thêm 450 pcs)" in v and "L2 cần giảm 1,5 điểm %" in v, v)
check("C van ban: '1 dòng không đạt (L2 50%)' giu nguyen", "1 dòng không đạt (L2 50%)" in v, v)
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_MO, nguong={},
                nguong_gia_dinh={"defect": {"max": 1.5}})
v = N.van_ban(o, True)
check("C ky mo thap_tot: 'đến giờ có 1 line trên 1,5%', 'L2 3%, cần giảm 1,5 điểm %'",
      "đến giờ có 1 line trên 1,5%" in v and "L2 3%, cần giảm 1,5 điểm %" in v, v)

# Chieu lech / nguong rac -> khong cham
for gd, ten in (({"oee": {"max": 95}}, "OEE max (lech chieu)"), ({"defect": {"min": 1}}, "loi min (lech chieu)"),
                ({"oee": {"min": "abc"}}, "min chuoi rac"), ({"oee": "95"}, "khong dict"), ("rac", "chuoi"),
                ({"khong_co": {"min": 1}}, "chi so la"), ({"oee": {"min": float("nan")}}, "NaN"),
                ({"oee": {"min": 1, "max": 2}}, "ca min lan max cho cao_tot"), (None, "None"), ([1, 2], "list")):
    try:
        o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_DONG, nguong={}, nguong_gia_dinh=gd)
        ok = tt(o, "ARMC", "oee") == [N.TT_KHONG_NGUONG] and not o["co_nguong"]
    except Exception as e:  # noqa: BLE001
        ok = "LOI %r" % e
    check("C nguong %s -> khong cham" % ten, ok is True, ok)
for gd, ten in (({"oee": {"min": float("inf")}}, "inf"), ({"oee": {"min": 10 ** 400}}, "10**400"),
                ({"oee": {"min": True}}, "bool")):
    o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_DONG, nguong={}, nguong_gia_dinh=gd)
    check("C nguong %s -> khong cham" % ten, tt(o, "ARMC", "oee") == [N.TT_KHONG_NGUONG])
# Chuoi so VN / khoa co khoang trang / Decimal: doc dung, khong doan
import decimal  # noqa: E402
o = N.nhan_dinh([{"lineCode": "A", "oee_pct": decimal.Decimal("95.4")}, {"lineCode": "B", "oee_pct": "95,6"}], "oee",
                ky=KY_DONG, nguong={}, nguong_gia_dinh={" oee ": {"min": "95,5"}})
check("C nguong '95,5' khoa ' oee ': A Decimal 95.4 khong dat, B '95,6' dat",
      (tt(o, "A", "oee"), tt(o, "B", "oee")) == ([N.TT_KHONG_DAT], [N.TT_DAT]), o["trang_thai"])
check("C khoang cach A 0,1 diem (tron 2)", muc(o, "A", "oee")["khoang_cach"] == 0.1)
o = N.nhan_dinh([{"lineCode": "A", "oee_pct": float("nan")}, {"lineCode": "B", "oee_pct": "rac"}], "oee",
                ky=KY_MO, nguong={}, nguong_gia_dinh=GD95)
k = o["ky_mo_nguong"].get("oee") or {}
check("C gia tri NaN / rac: khong dem duoi, khong dat", k.get("duoi") == [] and k.get("so_dat") == 0, k)
o = N.nhan_dinh([dict(r) for r in R7384], "oee", ky=KY_DONG, nha_may="DJVN1",
                nguong={"DJVN1": {"oee": {"max": 50}}, "*": {"oee": {"min": 75}}})
check("C nguong rieng nha may lech chieu -> lui '*' hop le", muc(o, "ARMC", "oee")["nguong"] == {"min": 75.0, "nguon":
                                                                                              N.NGUON_CHINH_THUC})

# H50: so tuyet doi chi khi nguoi dung dat
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nguong={"*": {"san_luong": {"min": 300}}})
check("C H50 san luong: nguong chinh thuc bi bo qua", not tt(o, "L1", "san_luong"))
o = N.nhan_dinh([dict(r) for r in LINE], "production", ky=KY_DONG, nguong={},
                nguong_gia_dinh={"san_luong": {"min": 300}, "so_loi": {"max": 5}})
check("C H50 san luong >= 300 anh dat: L1 190 khong dat (can them 110 pcs), L2 / L3 dat",
      (tt(o, "L1", "san_luong"), tt(o, "L2", "san_luong"), tt(o, "L3", "san_luong"))
      == ([N.TT_KHONG_DAT], [N.TT_DAT], [N.TT_DAT]) and muc(o, "L1", "san_luong")["khoang_cach"] == 110)
check("C H50 so loi <= 5: L2 15 khong dat", tt(o, "L2", "so_loi") == [N.TT_KHONG_DAT])
v = N.van_ban(o, True)
check("C H50 van ban don vi pcs: 'L1 190 pcs', 'L1 cần thêm 110 pcs', khong '190%'",
      "L1 190 pcs" in v and "L1 cần thêm 110 pcs" in v and "190%" not in v, v)
check("C H50 san luong khong vao tong (khong gop)", "san_luong" not in o["tong"])
TACT = [{"lineCode": "A", "avgTactTime": 40.83}, {"lineCode": "B", "avgTactTime": 50}]
o = N.nhan_dinh(TACT, None, ky=KY_DONG, nguong={"*": {"tact": {"max": 45}}}, nguong_gia_dinh={"tact": {"max": 45}})
check("C tact khong cham ke ca khi dat nguong", not o["trang_thai"] and N.van_ban(o, True) == "", o["trang_thai"])
CYC = [{"lineCode": "A", "avg_cycle_time": 40}, {"lineCode": "B", "avg_cycle_time": 50}]
o = N.nhan_dinh(CYC, None, ky=KY_DONG, nguong={}, nguong_gia_dinh={"cycle": {"max": 45}})
check("C H50 cycle <= 45: A dat, B khong dat", (tt(o, "A", "cycle"), tt(o, "B", "cycle")) == ([N.TT_DAT], [N.TT_KHONG_DAT]))
o = N.nhan_dinh(CYC, None, ky=KY_DONG, nguong={}, nguong_gia_dinh={"cycle": {"min": 45}})
check("C cycle min (lech chieu thap_tot) -> khong cham", not o["trang_thai"])
# H49: ton kho khong cham
TON = [{"material_code": "A1", "stock_qty": 10, "line_stock_qty": 3, "available_qty": 4}]
o = N.nhan_dinh(TON, "inventory", ky=KY_DONG, nguong={"*": {"ton_kho": {"min": 1}}}, nguong_gia_dinh={"ton_kho": {"min": 1}})
check("C H49 ton kho khong cham", not o["trang_thai"] and not o["tong"])
# khi_co_nguong: phut dung chi cham khi co nguong
LOSS = [{"lineCode": "A", "loss_minutes": 30}, {"lineCode": "B", "loss_minutes": 120}]
o = N.nhan_dinh(LOSS, "loss_time", ky=KY_DONG, nguong={})
check("C phut dung khong nguong -> khong trang thai (nhu cu)", not o["trang_thai"])
o = N.nhan_dinh(LOSS, "loss_time", ky=KY_DONG, nguong={"*": {"phut_dung": {"max": 60}}})
check("C phut dung nguong chinh thuc <= 60: A dat, B khong dat, B can giam 60 phut",
      (tt(o, "A", "phut_dung"), tt(o, "B", "phut_dung")) == ([N.TT_DAT], [N.TT_KHONG_DAT])
      and "B cần giảm 60 phút" in N.van_ban(o, True), N.van_ban(o, True))
# Tien do PO vuot 100 voi nguong (H48)
PO = [{"po_no": "PO1", "lineCode": "CA01", "po_progress_percent": 614.5},
      {"po_no": "PO2", "lineCode": "CA02", "po_progress_percent": 40}]
o = N.nhan_dinh(PO, "production_schedule", ky=KY_DONG, nguong={}, nguong_gia_dinh={"tien_do_po": {"min": 100}})
check("C H48 tien do PO 614,5% >= 100 dat + vuot 514,5", tt(o, "CA01", "tien_do_po") == [N.TT_DAT]
      and muc(o, "CA01", "tien_do_po")["vuot"] == 514.5 and "vượt kế hoạch 514,5%" in N.van_ban(o, True))
# Bat thuong / khong san luong trong ky mo voi nguong dat KH
SX = [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 0}, {"lineCode": "B", "totalPlanQty": 100,
                                                                     "totalActualQty": 80},
      {"lineCode": "C", "totalPlanQty": 100, "totalActualQty": -5}, {"lineCode": "D", "totalPlanQty": 100,
                                                                      "totalActualQty": 99}]
o = N.nhan_dinh(SX, "production", ky=KY_MO, nguong={}, nguong_gia_dinh={"plan_attainment": {"min": 95}})
k = o["ky_mo_nguong"]["plan_attainment"]
check("C ky mo dat KH: B duoi (them 15 pcs), D dat, A khong san luong, C am bat thuong",
      [x["ten"] for x in k["duoi"]] == ["B"] and k["duoi"][0]["them_pcs"] == 15 and k["so_dat"] == 1
      and k["khong_san_luong"] == ["A"] and [b["ten"] for b in k["bat_thuong"]] == ["C"], k)
check("C ky mo dat KH van ban: 'B 80%, cần thêm 15 điểm % (thêm 15 pcs)'",
      "B 80%, cần thêm 15 điểm % (thêm 15 pcs)" in N.van_ban(o, True), N.van_ban(o, True))
# Bang khong co cot line -> dem 'dòng'
o = N.nhan_dinh([{"model": "M1", "oee_pct": 50}, {"model": "M2", "oee_pct": 99}], "oee", ky=KY_MO, nguong={},
                nguong_gia_dinh=GD95)
check("C khong cot line -> 'đến giờ có 1 dòng dưới 95%'", "đến giờ có 1 dòng dưới 95%" in N.van_ban(o, True))
# 500 dong + nguong: van <= 1500 ky tu
LON = [{"lineCode": "L%03d" % i, "oee_pct": i % 120, "op_pct": 50, "totalPlanQty": 100, "totalActualQty": i % 130}
       for i in range(500)]
for ky_ in (KY_DONG, KY_MO):
    for vi in (True, False):
        v = N.van_ban(N.nhan_dinh(LON, "oee", ky=ky_, nguong={}, nguong_gia_dinh={"oee": {"min": 95},
                                                                                  "plan_attainment": {"min": 95}}), vi)
        check("C 500 dong + nguong ky=%s vi=%s <= 1500 (%d)" % (ky_[1], vi, len(v)), 0 < len(v) <= 1500)

# ------------------------------------------------------------------ D. heatmap
def bang_hm(key, typ="percent", them=None):
    rows = [{"lineCode": l, "date": d, key: v} for l in ("A", "B") for d, v in (("2026-09-01", 1), ("2026-09-02", 2))]
    cols = [{"key": "lineCode", "type": "text"}, {"key": "date", "type": "date"}, {"key": key, "type": typ}]
    if them:
        for r in rows:
            r[them] = 5
        cols.append({"key": them, "type": "percent"})
    return {"rows": rows, "columns": cols}


for key, typ, mong in (("defect_percent", "percent", True), ("oee_pct", "percent", False),
                       ("loss_minutes", "number", True), ("line_loss_minutes", "number", True),
                       ("totalDefectQty", "number", True), ("plan_attainment_percent", "percent", False),
                       ("abc_loss_x", "number", False), ("ng_percent", "percent", True)):
    h = RB._heatmap_block(bang_hm(key, typ))
    check("D heatmap %s lower_is_better=%s" % (key, mong), h and h["value"] == key and h["lower_is_better"] is mong, h)
h = RB._heatmap_block(bang_hm("plan_attainment_percent", "percent", them="oee_pct"))
check("D heatmap uu tien oee_pct (so) hon cot % dau", h and h["value"] == "oee_pct", h)

# ------------------------------------------------------------------ E. grep gac
TEN_CS = set(SO)
COT_CS = {c for m in SO.values() for c in m["cot"] + m["ten_goi"]}


def gac(src, ten_file, ca_cot):
    """Literal tuple / list / set / dict hoac phep so sanh chua ten chi so (va ten cot neu ca_cot) -> danh sach cung."""
    la = []
    cam = TEN_CS | (COT_CS if ca_cot else set())
    for n in ast.walk(ast.parse(src)):
        phan = []
        if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
            phan = n.elts
        elif isinstance(n, ast.Dict):
            phan = [k for k in n.keys if k is not None]
        elif isinstance(n, ast.Compare):
            phan = [n.left] + list(n.comparators)
        hit = [p.value for p in phan if isinstance(p, ast.Constant) and isinstance(p.value, str) and p.value in cam]
        if hit:
            la.append("%s:%d %s" % (ten_file, n.lineno, hit))
    return la


with open(N.__file__, encoding="utf-8") as fh:
    src_nd = fh.read()
with open(C.__file__, encoding="utf-8") as fh:
    src_cs = fh.read()
src_hm = inspect.getsource(RB._heatmap_block)
la = gac(src_nd, "nhan_dinh.py", True) + gac(src_cs, "chi_so.py", False) + gac(src_hm, "_heatmap_block", True)
check("E 0 danh sach / so sanh ten chi so cung ngoai so", not la, la)
check("E nhan_dinh khong con bien cung _COT / _THU_TU / _TRAN_100 / _TU_MAU / _MAU",
      not any(("\n%s = " % b) in src_nd for b in ("_COT", "_THU_TU", "_TRAN_100", "_TU_MAU_VI", "_TU_MAU_EN", "_MAU")))
check("E chi_so: _TEN sinh tu so, khong literal", "_TEN = _tao_ten(SO)" in src_cs and "_TEN = {" not in src_cs)
check("E heatmap: khong regex defect|loss", "defect|loss" not in src_hm and "re.search" not in src_hm, src_hm[-400:])
# Chi so dung ten chuan o dung 2 cho cua nhan_dinh: xu huong / lech z (chon MOT chi so de mo ta, khong phai danh sach)
dem = sum(1 for n in ast.walk(ast.parse(src_nd)) if isinstance(n, ast.Constant) and n.value in TEN_CS)
check("E nhan_dinh: ten chi so chuan chi con 2 lan (xu huong / lech z dat KH)", dem == 2, dem)

gio_vn.bay_gio = _ORIG
print("%d/%d ca dung" % (n_ca - fails, n_ca))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
