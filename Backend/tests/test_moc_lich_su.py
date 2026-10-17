# -*- coding: utf-8 -*-
"""B65-3c luot 3a — lich su ky dong trong moc noi tai (app/ai/moc_noi_tai.py), phan thuan, khong goi kho.

  A. ky_truoc / ba_thang_truoc / nhan_ky: bang ngay bien — thang / quy / nam / ngay / nhieu ngay le, nam nhuan,
     29/02, 31/x, thang 1 lui sang nam truoc, dau vao rac (None, dd/mm, to < from, nam 1) -> None.
  B. lich_su ky mo (True / chuoi / NaN) -> khong so, chi ghi chu "ky dang mo"; tinh_moc ky mo + lich_su truyen vao ->
     khong in so ky dong.
  C. ky dong thang / ngay / quy: chenh = hien − cu (diem %), huong theo chieu (cao_tot / thap_tot); Σ/Σ ≠ TB cong.
  D. phia None (kho chua co) / [] (0 dong) / khong gop duoc (NaN, inf, chuoi rac) -> bo phia + ghi chu co nhan ky,
     KHONG lap 0; ca hai phia thieu -> co False.
  E. khoa line: lineCode bang MES khop line_code kho (chu hoa / thuong / ZWSP) -> theo line; khong khop -> ca bang +
     ghi chu; FAC01 / DJVN1 (lineName) deu chay.
  F. van_ban_moc vi / en / ko: moi so in ra nam trong kiem_so (so_la rong), khong chu "dat"; ban en khong con chu
     Viet trong ghi chu lich su; <= VAN_BAN_MOC_TOI_DA voi 500 line.
  G. chieu chua ro -> chi cao / thap, khong tot / kem.
  H. NEN SUA SAU L1: ngang_hang dung nd["xep_hang"] (khong tinh lai), "muc chung gom moi dong", khong in "0 tren".
  I. Dot bien (ban sao trong mkdtemp): TB cong % / dao chieu thap_tot / bo chan ky mo / lap 0 phia hong /
     bo nhanh thang lich cua ky_truoc -> bo kiem phai HONG.

0 Groq, 0 MES, 0 kho. Chay: python tests/test_moc_lich_su.py (tu Backend).
"""
import importlib.util
import io
import logging
import os
import re
import shutil
import sys
import tempfile
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import kiem_so as K  # noqa: E402
from app.ai import moc_noi_tai as MOC  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402

fails = 0
n_ca = 0
_ghi_sai = None  # khi chay dot bien: gom ten ca sai thay vi in


def check(name, cond, got=None):
    global fails, n_ca
    if _ghi_sai is not None:
        if not cond:
            _ghi_sai.append(name)
        return
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D = date
NAN, INF = float("nan"), float("inf")


def po(line, kh, tt, loi=None, k_line="line_code"):
    r = {k_line: line, "plan_qty": kh, "actual_qty": tt}
    if loi is not None:
        r["defect_qty"] = loi
    return r


def mes(line, kh, tt, loi=None, k_line="lineCode"):
    r = {k_line: line, "totalPlanQty": kh, "totalActualQty": tt}
    if loi is not None:
        r["totalDefectQty"] = loi
    return r


def so_la(M, moc, vi):
    t = M.van_ban_moc(moc, vi)
    return t, K.kiem(t, nguon={"nhan_dinh": [moc]})["so_la"]


# ============================================================== A. ky so
def phan_a(M):
    bang = [
        # (from, to, ky_truoc mong doi)
        ("2026-09-01", "2026-09-30", (D(2026, 8, 1), D(2026, 8, 31))),       # thang
        ("2026-10-01", "2026-10-31", (D(2026, 9, 1), D(2026, 9, 30))),       # 31/x -> thang 30 ngay
        ("2026-07-01", "2026-09-30", (D(2026, 4, 1), D(2026, 6, 30))),       # quy
        ("2026-01-01", "2026-03-31", (D(2025, 10, 1), D(2025, 12, 31))),     # quy 1 -> nam truoc
        ("2026-01-01", "2026-12-31", (D(2025, 1, 1), D(2025, 12, 31))),      # nam
        ("2028-03-01", "2028-03-31", (D(2028, 2, 1), D(2028, 2, 29))),       # nam nhuan
        ("2027-03-01", "2027-03-31", (D(2027, 2, 1), D(2027, 2, 28))),       # khong nhuan
        ("2028-02-01", "2028-02-29", (D(2028, 1, 1), D(2028, 1, 31))),       # thang 2 nhuan tron
        ("2026-09-15", "2026-09-15", (D(2026, 9, 14), D(2026, 9, 14))),      # ngay
        ("2028-03-01", "2028-03-01", (D(2028, 2, 29), D(2028, 2, 29))),      # ngay sau 29/02
        ("2028-02-29", "2028-02-29", (D(2028, 2, 28), D(2028, 2, 28))),      # 29/02
        ("2026-01-01", "2026-01-01", (D(2025, 12, 31), D(2025, 12, 31))),    # qua nam
        ("2026-10-31", "2026-10-31", (D(2026, 10, 30), D(2026, 10, 30))),    # 31/x mot ngay (khong phai tron thang)
        ("2026-09-08", "2026-09-14", (D(2026, 9, 1), D(2026, 9, 7))),        # tuan
        ("2026-09-10", "2026-09-30", (D(2026, 8, 20), D(2026, 9, 9))),       # le, to cuoi thang nhung from != 1
        ("2026-09-01", "2026-09-29", (D(2026, 8, 3), D(2026, 8, 31))),       # from ngay 1, to khong cuoi thang
        ("2026-10-31", "2026-11-30", (D(2026, 9, 30), D(2026, 10, 30))),     # 31 ngay le
        (D(2026, 9, 1), D(2026, 9, 30), (D(2026, 8, 1), D(2026, 8, 31))),   # kieu date
        (datetime(2026, 9, 1, 7), "2026-09-30T23:59:00", (D(2026, 8, 1), D(2026, 8, 31))),
    ]
    for a, b, mong in bang:
        check("A ky_truoc %s..%s" % (a, b), M.ky_truoc(a, b) == mong, M.ky_truoc(a, b))
    for a, b in ((None, "2026-09-30"), ("01/09/2026", "30/09/2026"), ("2026-09-30", "2026-09-01"),
                 ("2026-02-30", "2026-03-01"), ("0001-01-01", "0001-01-31"), ("0001-01-01", "0001-01-01"), (1, 2),
                 ("", ""), ("2026-09", "2026-09"), (NAN, NAN),
                 ("9999-12-01", "9999-12-31")):
        try:
            v = M.ky_truoc(a, b)
            check("A ky_truoc rac %r..%r -> None" % (a, b), v is None, v)
        except Exception as e:  # noqa: BLE001
            check("A ky_truoc rac %r..%r khong nem" % (a, b), False, repr(e))
    bang3 = [
        ("2026-09-15", (D(2026, 6, 1), D(2026, 8, 31))),
        ("2026-09-01", (D(2026, 6, 1), D(2026, 8, 31))),
        ("2026-01-31", (D(2025, 10, 1), D(2025, 12, 31))),
        ("2026-03-31", (D(2025, 12, 1), D(2026, 2, 28))),
        ("2028-05-31", (D(2028, 2, 1), D(2028, 4, 30))),     # chua 29/02
        ("2028-02-29", (D(2027, 11, 1), D(2028, 1, 31))),
        ("2026-12-31", (D(2026, 9, 1), D(2026, 11, 30))),
    ]
    for a, mong in bang3:
        check("A ba_thang_truoc %s" % a, M.ba_thang_truoc(a) == mong, M.ba_thang_truoc(a))
    for a in (None, "", "15/09/2026", "0001-02-01", 5, NAN):
        check("A ba_thang_truoc rac %r -> None" % (a,), M.ba_thang_truoc(a) is None, M.ba_thang_truoc(a))
    check("A nhan_ky", M.nhan_ky((D(2026, 8, 1), D(2026, 8, 31))) == "01/08/2026–31/08/2026",
          M.nhan_ky((D(2026, 8, 1), D(2026, 8, 31))))
    for x in (None, (), ("x", "y"), "2026-08-01"):
        check("A nhan_ky rac %r -> None" % (x,), M.nhan_ky(x) is None)


# ============================================================== B. ky mo
def phan_b(M):
    h = [mes("A", 100, 90), mes("B", 100, 80)]
    for km in (True, "co", NAN, 1):
        ls = M.lich_su(h, [po("A", 100, 50)], [po("A", 100, 50)], "plan_attainment", ky_mo=km)
        check("B ky_mo=%r -> khong so" % (km,), not ls.get("co") and not ls.get("so") and not ls.get("line"), ls)
        check("B ky_mo=%r -> ghi chu ky mo" % (km,), M.GHI_CHU_KY_MO in (ls.get("ghi_chu") or []), ls)
    ls = M.lich_su(h, [po("A", 100, 50)], None, "plan_attainment", ky_mo=False)
    nd_mo = {"so_dong": 2, "ky_mo": True, "nha_may": "FAC01"}
    m = M.tinh_moc(h, nd_mo, None, ls)
    t = M.van_ban_moc(m, "vi")
    check("B tinh_moc ky mo: khong dong 'Lịch sử kỳ đóng'", "Lịch sử" not in t, t)
    check("B tinh_moc ky mo: ghi chu 'không so lịch sử'", M.GHI_CHU_KY_MO in t, t)
    check("B tinh_moc ky mo: khong so 50 cua ky dong", "50%" not in t, t)
    check("B tinh_moc khong truyen lich_su -> lich_su None", M.tinh_moc(h, {"so_dong": 2})["lich_su"] is None)


# ============================================================== C. ky dong
def phan_c(M):
    # Σ/Σ: hien A 950/1000, B 50/100 -> 1000/1100 = 90,91 (TB cong (95+50)/2 = 72,5)
    h = [mes("STATOR", 1000, 950), mes("ROTOR", 100, 50)]
    kt = [po("STATOR", 900, 800), po("ROTOR", 100, 90)]       # 890/1000 = 89
    b3 = [po("STATOR", 3000, 2900), po("STATOR", 10, 1)]      # 2901/3010 = 96,38 (TB cong 53,33)
    nk, n3 = M.nhan_ky(M.ky_truoc("2026-09-01", "2026-09-30")), M.nhan_ky(M.ba_thang_truoc("2026-09-01"))
    ls = M.lich_su(h, kt, b3, "plan_attainment", nhan_ky_truoc=nk, nhan_3thang=n3)
    check("C1 hien Σ/Σ 90.91 (khong TB cong 72.5)", ls["hien"]["gia_tri"] == 90.91, ls.get("hien"))
    so = {x["phia"]: x for x in ls["so"]}
    check("C1 ky truoc 89", so["ky_truoc"]["gia_tri"] == 89.0, so.get("ky_truoc"))
    check("C1 3 thang Σ/Σ 96.38 (khong TB cong)", so["ba_thang"]["gia_tri"] == 96.38, so.get("ba_thang"))
    check("C2 chenh ky truoc +1.91 cao hon tot hon", so["ky_truoc"]["chenh"] == 1.91
          and so["ky_truoc"]["huong"] == M.LS_CAO and so["ky_truoc"]["danh_gia"] == M.LS_TOT, so["ky_truoc"])
    check("C2 chenh 3 thang -5.47 thap hon kem hon", so["ba_thang"]["chenh"] == -5.47
          and so["ba_thang"]["huong"] == M.LS_THAP and so["ba_thang"]["danh_gia"] == M.LS_KEM, so["ba_thang"])
    check("C3 nhan ky dd/mm/yyyy", so["ky_truoc"]["nhan"] == "01/08/2026–31/08/2026"
          and so["ba_thang"]["nhan"] == "01/06/2026–31/08/2026", ls["so"])
    check("C4 theo line, khop lineCode ~ line_code", ls["theo"] == "line" and len(ls["line"]) == 2, ls.get("line"))
    ln = {e["ten"]: e for e in ls["line"]}
    st = {x["phia"]: x for x in ln["STATOR"]["so"]}
    check("C4 STATOR 95 vs 88.89 / 96.38", ln["STATOR"]["gia_tri"] == 95.0 and st["ky_truoc"]["gia_tri"] == 88.89
          and st["ba_thang"]["gia_tri"] == 96.38, ln["STATOR"])
    check("C4 ROTOR chi co ky truoc (3 thang khong co ROTOR, khong lap 0)",
          [x["phia"] for x in ln["ROTOR"]["so"]] == ["ky_truoc"], ln["ROTOR"])
    # thap_tot: defect giam -> tot hon
    hd = [mes("A", 100, 1000, 10), mes("B", 100, 1000, 30)]          # 40/2000 = 2%
    kd = [po("A", 100, 1000, 30), po("B", 100, 1000, 30)]            # 60/2000 = 3%
    ld = M.lich_su(hd, kd, None, "defect")
    x = ld["so"][0]
    check("C5 defect thap hon 1 diem -> tot hon (thap_tot)", x["chenh"] == -1.0 and x["huong"] == M.LS_THAP
          and x["danh_gia"] == M.LS_TOT, x)
    lb = M.lich_su(hd, [po("A", 100, 1000, 20), po("B", 100, 1000, 20)], None, "defect")
    check("C5 defect bang nhau -> 'bằng', khong tot/kem", lb["so"][0]["huong"] == M.LS_BANG
          and lb["so"][0]["danh_gia"] is None, lb["so"])
    # ky dong ngay / quy: chi khac nhan ky (ben goi tinh), cung ham
    for a, b in (("2026-09-15", "2026-09-15"), ("2026-07-01", "2026-09-30")):
        nk = M.nhan_ky(M.ky_truoc(a, b))
        l2 = M.lich_su(h, kt, None, "plan_attainment", nhan_ky_truoc=nk)
        check("C6 ky %s..%s co so + nhan" % (a, b), l2["co"] and l2["so"][0]["nhan"] == nk, l2)
    # ten chi so dang alias / la
    check("C7 chi so la -> co False + ghi chu", not M.lich_su(h, kt, b3, "xyz")["co"])
    for t in (None, 123, ["plan_attainment"], ""):
        try:
            check("C7 chi so rac %r -> co False" % (t,), not M.lich_su(h, kt, b3, t).get("co"))
        except Exception as e:  # noqa: BLE001
            check("C7 chi so rac %r khong nem" % (t,), False, repr(e))
    # mot line duy nhat: chi ca bang, khong lap dong line
    l1 = M.lich_su([mes("A", 100, 90)], [po("A", 100, 80)], None, "plan_attainment")
    check("C8 mot line -> khong theo line", l1["co"] and l1["theo"] is None and not l1["line"], l1)


# ============================================================== D. phia thieu
def phan_d(M):
    h = [mes("A", 100, 90), mes("B", 100, 80)]
    ok = [po("A", 100, 50), po("B", 100, 50)]
    l = M.lich_su(h, None, ok, "plan_attainment", nhan_ky_truoc="01/08/2026–31/08/2026", nhan_3thang="X")
    check("D1 ky truoc None -> bo phia, con 3 thang", [x["phia"] for x in l["so"]] == ["ba_thang"], l["so"])
    check("D1 ghi chu kho chua co + nhan ky", any("kỳ trước (01/08/2026–31/08/2026)" in g and "chưa có" in g
                                                 for g in l["ghi_chu"]), l["ghi_chu"])
    l = M.lich_su(h, ok, [], "plan_attainment")
    check("D2 3 thang [] -> bo + ghi chu 0 dong", [x["phia"] for x in l["so"]] == ["ky_truoc"]
          and any("0 dòng" in g for g in l["ghi_chu"]), l)
    l = M.lich_su(h, None, None, "plan_attainment")
    check("D3 ca hai None -> co False", not l["co"] and not l["so"] and len(l["ghi_chu"]) == 2, l)
    check("D3 ca hai None -> van_ban khong co dong lich su",
          "Lịch sử kỳ đóng" not in M.van_ban_moc(M.tinh_moc(h, {"so_dong": 2}, None, l)))
    for rac_ten, rac in (("NaN", [po("A", NAN, 50)]), ("inf", [po("A", 100, INF)]), ("chuoi", [po("A", "abc", 50)]),
                         ("am", [po("A", 100, -5)]), ("KH 0", [po("A", 0, 0)]), ("khong dict", [1, "x", None]),
                         ("thieu cot", [{"line_code": "A"}]),
                         ("tong tran float", [po("A", 1.7e308, 1e308), po("B", 1.7e308, 1e308)])):
        try:
            l = M.lich_su(h, rac, None, "plan_attainment")
            check("D4 ky truoc %s -> bo, KHONG lap 0" % rac_ten, not l["so"] and not l["co"]
                  and all(x.get("gia_tri") != 0 for x in l["so"]) and l["ghi_chu"], l)
        except Exception as e:  # noqa: BLE001
            check("D4 ky truoc %s khong nem" % rac_ten, False, repr(e))
    for rac in (None, [], "abc", {"a": 1}, [mes("A", NAN, 1)], [mes("A", 100, "x")]):
        try:
            l = M.lich_su(rac, ok, ok, "plan_attainment")
            check("D5 hien rac %r -> co False" % (str(rac)[:30],), not l["co"] and l["ghi_chu"], l)
        except Exception as e:  # noqa: BLE001
            check("D5 hien rac khong nem", False, repr(e))
    l = M.lich_su(h, ok, None, "plan_attainment", nhan_ky_truoc="x" * 5000, nhan_3thang=123)
    check("D7 nhan qua dai cat 40, nhan khong phai chuoi bo", len(l["so"][0]["nhan"]) == 40
          and all(len(g) < 200 for g in l["ghi_chu"]) and "123" not in " ".join(l["ghi_chu"]), l)
    check("D6 phia la tuple/str/dict -> coi la thieu", all(
        not M.lich_su(h, x, None, "plan_attainment")["co"] for x in ((po("A", 1, 1),), "x", {"a": 1})))


# ============================================================== E. khoa line
def phan_e(M):
    kt = [po("STATOR", 100, 80), po("ROTOR", 100, 60)]
    h = [mes("stator​", 100, 90), mes("\xa0ROTOR﻿ ", 100, 70)]
    l = M.lich_su(h, kt, None, "plan_attainment")
    check("E1 khoa chu thuong / ZWSP / khoang trang khop", l["theo"] == "line" and len(l["line"]) == 2, l["line"])
    h2 = [mes("Line 1", 100, 90), mes("Line 2", 100, 70)]
    l = M.lich_su(h2, kt, None, "plan_attainment")
    check("E2 khoa khong khop -> chi ca bang", l["co"] and l["theo"] is None and not l["line"], l)
    check("E2 ghi chu khong khop", any("không khớp" in g for g in l["ghi_chu"]), l["ghi_chu"])
    t = M.van_ban_moc(M.tinh_moc(h2, {"so_dong": 2}, None, l), "en")
    check("E2 en ghi chu khong khop bang tieng Anh", "do not match" in t and "không" not in t, t)
    # mot phan khop -> theo line + ghi chu line thieu
    h3 = [mes("STATOR", 100, 90), mes("NEW", 100, 70)]
    l = M.lich_su(h3, kt, None, "plan_attainment")
    check("E3 khop mot phan -> 1 line + ghi chu 1 line thieu", len(l["line"]) == 1
          and any(g.startswith("1 line") for g in l["ghi_chu"]), l)
    # DJVN1: lineName, kho line_code
    hj = [mes("SMT-1", 200, 190, k_line="lineName"), mes("SMT-2", 200, 150, k_line="lineName")]
    kj = [po("SMT-1", 200, 200), po("SMT-2", 200, 100)]
    for nm, hh in (("FAC01", h), ("DJVN1", hj)):
        l = M.lich_su(hh, kt if nm == "FAC01" else kj, None, "plan_attainment")
        m = M.tinh_moc(hh, {"so_dong": 2, "nha_may": nm, "ky_mo": False}, None, l)
        t = M.van_ban_moc(m, "vi")
        check("E4 %s ky dong co dong lich su + theo line" % nm, "Lịch sử kỳ đóng" in t
              and "Lịch sử theo line" in t, t)
    # bang theo model (khong co cot line)
    hm = [{"model": "M1", "totalPlanQty": 100, "totalActualQty": 90},
          {"model": "M2", "totalPlanQty": 100, "totalActualQty": 50}]
    km = [{"model_code": "M1", "plan_qty": 100, "actual_qty": 70}, {"model_code": "M2", "plan_qty": 100,
                                                                     "actual_qty": 70}]
    l = M.lich_su(hm, km, None, "plan_attainment")
    check("E5 theo model khi khong co line", l["theo"] == "model" and len(l["line"]) == 2, l)


# ============================================================== F. van ban
def phan_f(M):
    h = [mes("STATOR", 1000, 950, 12), mes("ROTOR", 100, 50, 3)]
    kt = [po("STATOR", 900, 800, 9), po("ROTOR", 100, 90, 1)]
    b3 = [po("STATOR", 3000, 2900, 40)]
    nk, n3 = M.nhan_ky(M.ky_truoc("2026-09-01", "2026-09-30")), M.nhan_ky(M.ba_thang_truoc("2026-09-01"))
    ls = [M.lich_su(h, kt, b3, t, nhan_ky_truoc=nk, nhan_3thang=n3) for t in ("plan_attainment", "defect", "yield")]
    for nm in ("FAC01", "DJVN1"):
        nd = N.nhan_dinh(h, nha_may=nm, ky=("2026-09-01", "2026-09-30")) if hasattr(N, "nhan_dinh") else {}
        m = M.tinh_moc(h, nd, None, ls)
        for vi in ("vi", "en", "ko", True, False):
            t, la = so_la(M, m, vi)
            check("F1 %s %r: so trong loi ⊂ kiem_so" % (nm, vi), not la, (la, t))
            check("F1 %s %r: <= tran ky tu" % (nm, vi), len(t) <= M.VAN_BAN_MOC_TOI_DA, len(t))
            check("F1 %s %r: khong chu 'đạt'/'pass'" % (nm, vi),
                  not re.search(r"(?<!lệ )\b(đạt|không đạt|pass|fail)\b(?! kế hoạch)", t, re.I), t)
        t = M.van_ban_moc(m, "en")
        check("F2 en co history + previous period", "Closed-period history" in t and "previous period" in t, t)
        dong_ls = [d for d in t.split("\n") if "istory" in d]
        check("F2 en dong lich su khong chu Viet", dong_ls and not any(re.search("[ạảãàáâấầẩẫậăắằẳẵặđơớờởỡợưứừửữự"
                                                                                 "ỳýỷỹỵ]", d) for d in dong_ls),
              dong_ls)
        t = M.van_ban_moc(m, "vi")
        check("F3 vi co 'kỳ trước 01/08/2026–31/08/2026' + '3 tháng trước'", "kỳ trước 01/08/2026–31/08/2026" in t
              and "3 tháng trước 01/06/2026–31/08/2026" in t, t)
    # ghi chu en khong con tieng Viet
    l = M.lich_su(h, None, [], "plan_attainment", nhan_ky_truoc=nk)
    t = M.van_ban_moc(M.tinh_moc(h, {"so_dong": 2}, None, l), "en")
    check("F4 en ghi chu phia thieu bang tieng Anh", "no closed-period data" in t and "0 rows" in t
          and "kho" not in t, t)
    # 500 line: <= tran, con_lai, so ⊂ kiem_so
    hh = [mes("L%03d" % i, 100, 50 + i % 50) for i in range(500)]
    kk = [po("L%03d" % i, 100, 60 + i % 30) for i in range(500)]
    l = M.lich_su(hh, kk, kk, "plan_attainment", nhan_ky_truoc=nk, nhan_3thang=n3)
    check("F5 500 line con_lai 496", l["con_lai"] == 496, l["con_lai"])
    m = M.tinh_moc(hh, {"so_dong": 500}, None, l)
    for vi in ("vi", "en"):
        t, la = so_la(M, m, vi)
        check("F5 500 line %s <= tran + so ⊂ kiem_so" % vi, len(t) <= M.VAN_BAN_MOC_TOI_DA and not la, (len(t), la))
        check("F5 500 line %s co dong lich su" % vi, "istory" in t or "Lịch sử" in t, t)
    # moc rac khong nem
    for rac in ({"lich_su": "x"}, {"lich_su": [1, None]}, {"lich_su": {"co": True, "chi_so": "plan_attainment",
                                                                         "hien": {"gia_tri": "abc"}, "so": [5]}},
                {"lich_su": {"co": True, "chi_so": "plan_attainment", "hien": {"gia_tri": 5},
                             "so": [{"phia": "ky_truoc", "gia_tri": NAN, "chenh": INF}], "line": [None, 3]}}):
        try:
            M.van_ban_moc(rac, "vi")
            M.van_ban_moc(rac, "en")
            check("F6 moc rac khong nem", True)
        except Exception as e:  # noqa: BLE001
            check("F6 moc rac khong nem", False, repr(e))


# ============================================================== G. chieu chua ro
def phan_g(M):
    for c in (1.5, -1.5):
        h, dg = M._huong_ls(c, None)
        check("G1 chieu None %s -> chi cao/thap" % c, dg is None and h in (M.LS_CAO, M.LS_THAP), (h, dg))
        h, dg = M._huong_ls(c, "khong_cham")
        check("G1 khong_cham %s -> khong tot/kem" % c, dg is None, dg)
    moc = {"lich_su": {"co": True, "chi_so": "plan_attainment", "hien": {"gia_tri": 90},
                       "so": [{"phia": "ky_truoc", "nhan": None, "gia_tri": 88, "chenh": 2, "huong": M.LS_CAO,
                               "danh_gia": None}]}}
    t = M.van_ban_moc(moc, "vi")
    check("G2 danh_gia None -> khong 'tốt hơn'/'kém hơn'", "cao hơn 2 điểm" in t and "tốt" not in t
          and "kém" not in t, t)


# ============================================================== H. ngang hang tu xep_hang
def phan_h(M):
    rows = [mes("A", 100, 90), mes("B", 100, 80), mes("C", 100, 70)]
    nd = N.nhan_dinh(rows, nha_may="FAC01", ky=("2026-09-01", "2026-09-30"))
    nh = M.ngang_hang(rows, nd)
    xh = {x["chi_so"]: x for x in nd.get("xep_hang") or []}
    e = {x["chi_so"]: x for x in nh["chi_so"]}.get("plan_attainment")
    check("H1 ngang hang khop xep_hang nhan_dinh", e and [c[:2] for c in e["cao_nhat"]]
          == [tuple(x) for x in xh["plan_attainment"]["cao_nhat"]], (e, xh.get("plan_attainment")))
    # xep_hang khac trang_thai -> lay xep_hang (khong tinh lai)
    nd2 = dict(nd)
    nd2["xep_hang"] = [{"chi_so": "plan_attainment", "khoa": "lineCode", "cao_nhat": [("ZZ", 99.0)],
                        "thap_nhat": [("YY", 1.0)]}]
    e2 = M.ngang_hang(rows, nd2)["chi_so"]
    check("H2 dung xep_hang khi co", e2 and e2[0]["cao_nhat"][0][0] == "ZZ" and e2[0]["thap_nhat"][0][0] == "YY", e2)
    t = M.van_ban_moc(M.tinh_moc(rows, nd), "vi")
    check("H3 'gồm mọi dòng'", "gồm mọi dòng" in t, t)
    check("H3 en 'all rows included'", "all rows included" in M.van_ban_moc(M.tinh_moc(rows, nd), "en"))
    nd3 = dict(nd2)
    nd3["trang_thai"] = []
    t = M.van_ban_moc(M.tinh_moc(rows, nd3), "vi")
    check("H4 khong trang_thai -> khong in '0 line trên'", "0 line trên" not in t and "ZZ" in t, t)
    for rac in ([1, None], [{"chi_so": "plan_attainment", "cao_nhat": "x", "thap_nhat": [(1,)]}],
                [{"chi_so": "plan_attainment", "cao_nhat": [("A", NAN)], "thap_nhat": [("B", "abc")]}]):
        nd4 = dict(nd)
        nd4["xep_hang"] = rac
        try:
            M.ngang_hang(rows, nd4)
            check("H5 xep_hang rac khong nem", True)
        except Exception as e:  # noqa: BLE001
            check("H5 xep_hang rac khong nem", False, repr(e))


class _DemCanhBao(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.dem = []

    def emit(self, record):
        self.dem.append(record.getMessage())


def phan_j(M):
    """goi_y_nguong voi nd hong: tra [] ma KHONG di qua nhanh bat loi (truoc day {"tong": 5} nem TypeError)."""
    h = _DemCanhBao()
    lg = logging.getLogger(M.__name__)
    lg.addHandler(h)
    try:
        for x in ({"tong": 5}, {"tong": "abc"}, {"tong": {"oee": {"gop": True, "gia_tri": 90}}, "so_dong": "3"},
                  {"moc": {"ngang_hang": {"chi_so": [1, None, {"chi_so": ["x"]}]}}},
                  {"moc": {"ngang_hang": {"chi_so": 5}}}):
            r = M.goi_y_nguong(x)
            check("J1 goi_y_nguong %r -> []" % (x,), r == [], r)
        check("J1 khong log 'goi_y_nguong loi'", not any("goi_y_nguong loi" in s for s in h.dem), h.dem)
        r = M.goi_y_nguong({"tong": {"oee": {"gop": True, "gia_tri": 90}}, "so_dong": 3})
        check("J2 nd hop le van co muc chung", r == [{"loai": "muc_chung", "chi_so": "oee", "gia_tri": 90.0}], r)
    finally:
        lg.removeHandler(h)


def _chay(M):
    phan_a(M)
    phan_b(M)
    phan_c(M)
    phan_d(M)
    phan_e(M)
    phan_f(M)
    phan_g(M)
    phan_h(M)
    phan_j(M)


def _chay_sai(M):
    global _ghi_sai
    _ghi_sai = []
    try:
        _chay(M)
    except Exception as e:  # noqa: BLE001
        _ghi_sai.append("NEM %r" % e)
    sai, _ghi_sai = _ghi_sai, None
    return sai


# ============================================================== I. dot bien
DOT_BIEN = [
    ("TB cong % thay Σ/Σ",
     "    g = chi_so.gop(rows, t)\n",
     "    g = chi_so.gop(rows, t)\n    _v = [chi_so.gop([r], t) for r in rows]\n"
     "    if g.get(\"gop\") and all(x.get(\"gop\") for x in _v):\n"
     "        g = dict(g, gia_tri=round(sum(x[\"gia_tri\"] for x in _v) / len(_v), 2))\n",
     ("C1",)),
    ("dao chieu thap_tot", "return huong, LS_TOT if chenh < 0 else LS_KEM",
     "return huong, LS_TOT if chenh > 0 else LS_KEM", ("C5",)),
    ("bo chan ky mo", "    if ky_mo:\n        out[\"ky_mo\"] = True", "    if False:\n        out[\"ky_mo\"] = True",
     ("B ky_mo",)),
    ("lap 0 phia hong", "        v_cu, ly_do = _gop_ls(cu, ten_t)\n",
     "        v_cu, ly_do = _gop_ls(cu, ten_t)\n        v_cu = 0.0 if v_cu is None else v_cu\n", ("D4",)),
    ("bo nhanh thang lich ky_truoc", "if a.day == 1 and b.day == _cuoi_thang(b.year, b.month):",
     "if False:", ("A ky_truoc",)),
    ("ba thang lui 2", "y, m = _lui_thang(a.year, a.month, 3)", "y, m = _lui_thang(a.year, a.month, 2)",
     ("A ba_thang_truoc",)),
]


def phan_i():
    with open(MOC.__file__, encoding="utf-8") as fh:
        goc = fh.read()
    t = tempfile.mkdtemp(prefix="b65_3c_ls_")
    try:
        for i, (ten, cu, moi, phai) in enumerate(DOT_BIEN):
            check("I0 %s: mau co trong nguon" % ten, cu in goc)
            p = os.path.join(t, "moc_ls_dot_bien_%d.py" % i)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(goc.replace(cu, moi, 1))
            spec = importlib.util.spec_from_file_location("moc_ls_dot_bien_%d" % i, p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            sai = _chay_sai(m)
            check("I %s -> bo kiem HONG (%s)" % (ten, "/".join(phai)),
                  all(any(s.startswith(x) for s in sai) for x in phai), sai[:6])
    finally:
        shutil.rmtree(t)
    check("I9 ban goc sach", not _chay_sai(MOC), _chay_sai(MOC)[:5])


_chay(MOC)
phan_i()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
