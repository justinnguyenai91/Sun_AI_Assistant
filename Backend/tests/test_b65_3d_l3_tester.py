# -*- coding: utf-8 -*-
"""B65-3d L3 — tester S1t (doc lap voi test_moc_lich_su_app cua coder). dw_reader GIA, 0 Groq, 0 MES, 0 DB.

  A. Σ/Σ tinh tay cho ca bang + tung line; line chi co o ky nay; ky truoc mau 0 -> bo (khong 0, khong chia 0);
     so am / rac khong nem.
  B. ky_truoc / ba_thang_truoc: ngay, tuan, thang 31/30/28/29 ngay, vat nam, quy, khoang tu do 10 ngay.
  C. Ranh ngay SX: 31/12-01/01 05:59 (mo, 0 luot kho) / 06:00 (dong, doc kho); doc kho dung ky (01/01 06:00).
  D. Bo loc he thong (finalYn / reflect do query_builder tu them) KHONG duoc coi la loc hep.
  E. Phia thieu rieng le (0 dong, thieu 1 phia), nha may FAC01/DJVN1/TMS.
  F. Van ban: so ⊂ tap_hop_le, <= VAN_BAN_TOI_DA, vi / en, bang 300 line.
  G. Dot bien: TB %, ky truoc lech 1 ngay, bo kiem snapshot (calendar_range_closed) -> phai DO.

Chay: python tests/test_b65_3d_l3_tester.py (tu Backend).
"""
import datetime as dt
import io
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_argv = sys.argv
sys.argv = ["x"]
import test_moc_lich_su_app as T  # noqa: E402  (moi truong gia + helper; main khong chay)
sys.argv = _argv
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, io.TextIOWrapper) \
    or sys.stdout.encoding.lower() != "utf-8" else sys.stdout

A, MOC, N, K, DW, gio_vn = T.A, T.MOC, T.N, T.K, T.DW, T.gio_vn
D = dt.date
fails = 0
n_ca = 0
_ghi_sai = None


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


def tim(ds, ten):
    return next((x for x in ds if x["ten"] == ten), None)


def gia_tri_het(o, acc):
    """Gom moi so trong cau truc lich_su (de kiem khong co 0 gia / NaN / None-lam-0)."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("gia_tri", "chenh"):
                acc.append(v)
            gia_tri_het(v, acc)
    elif isinstance(o, list):
        for v in o:
            gia_tri_het(v, acc)
    return acc


def bo_kiem(api):
    # ---------------- A. Σ/Σ
    T.dat_ngay(2026, 10, 15)
    hien = T.HIEN + [{"lineCode": "XX99", "totalPlanQty": 400, "totalActualQty": 100, "totalDefectQty": 1}]
    k = T.KhoGia(po=T.po_theo_khoang)
    r = T.chay(k, hien, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
    ls = r[0]
    # hien: (800+600+100)/(1000+1000+400)=62.5 ; ky truoc: (900+10+500)/(1000+100+1000)=67.14
    check("A1 hien Σ/Σ 62.5", abs(ls["hien"]["gia_tri"] - 62.5) < 0.01, ls.get("hien"))
    kt = next(x for x in ls["so"] if x["phia"] == "ky_truoc")
    check("A2 chenh = 62.5 - 67.14 = -4.64", abs(kt["chenh"] - (-4.64)) < 0.011, kt)
    sa = tim(ls["line"], "SA01")
    check("A3 SA01 80 vs ky truoc 910/1100=82.73 (khong TB % 55)", sa and abs(sa["so"][0]["gia_tri"] - 82.73) < 0.01, sa)
    xx = tim(ls["line"], "XX99")
    check("A4 line chi co o ky nay (XX99): khong bia so ky truoc",
          xx is None or all(s.get("gia_tri") is not None and s["gia_tri"] != 0 for s in xx["so"]) and not xx["so"], xx)
    allv = gia_tri_het(ls, [])
    check("A5 moi gia tri huu han, khong None", all(isinstance(v, (int, float)) and math.isfinite(v) for v in allv), allv)

    # ky truoc mau 0 (ke hoach 0 het) -> bo phia do
    def po0(code, frm, to):
        if frm == D(2026, 8, 1):
            return T.po_kho([("SA01", 0, 50, 1), ("RA01", 0, 20, 0)])
        return T.po_kho(T.BA_THANG)
    k = T.KhoGia(po=po0)
    try:
        r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
        nem = None
    except BaseException as e:  # noqa: BLE001
        r, nem = None, e
    check("A6 ky truoc mau 0 -> khong nem", nem is None, nem)
    check("A7 ky truoc mau 0 -> chi con 3 thang, ghi chu, khong so 0%",
          r and r[0]["co"] and [x["phia"] for x in r[0]["so"]] == ["ba_thang"] and r[0]["ghi_chu"], r)
    # mot line mau 0 o ky truoc, line kia binh thuong
    def po_mot0(code, frm, to):
        if frm == D(2026, 8, 1):
            return T.po_kho([("SA01", 1000, 900, 9), ("RA01", 0, 5, 0)])
        return T.po_kho(T.BA_THANG)
    k = T.KhoGia(po=po_mot0)
    r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
    ra = tim(r[0]["line"], "RA01") if r else None
    kt_ra = [s for s in (ra or {}).get("so", []) if s["phia"] == "ky_truoc"]
    check("A8 RA01 mau 0 o ky truoc -> khong co so ky truoc (None, khong 0)", not kt_ra, ra)
    allv = gia_tri_het(r[0], []) if r else [None]
    check("A9 khong NaN/inf", all(v is not None and math.isfinite(v) for v in allv), allv)
    # so am, rac, NaN, chuoi
    for ten, rows in (("am", [("SA01", 1000, -900, -9), ("RA01", 1000, 500, 5)]),
                      ("rac", [("SA01", 1000, 900, 9)])):
        k = T.KhoGia(po=lambda c, f, t, rows=rows: T.po_kho(rows))
        try:
            r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
            nem = None
        except BaseException as e:  # noqa: BLE001
            r, nem = None, e
        check("A10 %s -> khong nem" % ten, nem is None, nem)
        allv = gia_tri_het(r[0], []) if r else []
        check("A10b %s -> khong NaN/inf" % ten, all(v is not None and math.isfinite(v) for v in allv), allv)
    k = T.KhoGia(po=lambda c, f, t: [{"plan_date": "2026-08-05", "line_code": "SA01", "plan_qty": "abc",
                                      "actual_qty": float("nan"), "defect_qty": None}, {}, None, 5])
    try:
        r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
        nem = None
    except BaseException as e:  # noqa: BLE001
        r, nem = None, e
    check("A11 dong kho rac (chuoi / NaN / None / so tran) -> khong nem, khong 'co'", nem is None and not (r and r[0]["co"]),
          (nem, r))
    # bang hien 1 line / bang trong ky tu
    k = T.KhoGia(po=T.po_theo_khoang)
    r = T.chay(k, [T.HIEN[0]], T.nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("A12 1 line: co so ca bang, khong theo line sai", r and r[0]["co"], r)

    # ---------------- B. ky truoc / 3 thang
    cases = [
        (("2026-10-15", "2026-10-15"), (D(2026, 10, 14), D(2026, 10, 14)), (D(2026, 7, 1), D(2026, 9, 30)), "ngay"),
        (("2026-03-01", "2026-03-01"), (D(2026, 2, 28), D(2026, 2, 28)), (D(2025, 12, 1), D(2026, 2, 28)), "ngay dau thang 3"),
        (("2028-03-01", "2028-03-01"), (D(2028, 2, 29), D(2028, 2, 29)), (D(2027, 12, 1), D(2028, 2, 29)), "ngay sau 29/2"),
        (("2027-01-01", "2027-01-01"), (D(2026, 12, 31), D(2026, 12, 31)), (D(2026, 10, 1), D(2026, 12, 31)), "01/01 vat nam"),
        (("2026-10-05", "2026-10-11"), (D(2026, 9, 28), D(2026, 10, 4)), (D(2026, 7, 1), D(2026, 9, 30)), "tuan T2-CN"),
        (("2026-10-10", "2026-10-19"), (D(2026, 9, 30), D(2026, 10, 9)), (D(2026, 7, 1), D(2026, 9, 30)), "tu do 10 ngay"),
        (("2026-12-28", "2027-01-03"), (D(2026, 12, 21), D(2026, 12, 27)), (D(2026, 9, 1), D(2026, 11, 30)), "khoang vat nam"),
        (("2026-10-01", "2026-10-31"), (D(2026, 9, 1), D(2026, 9, 30)), (D(2026, 7, 1), D(2026, 9, 30)), "thang 31 -> thang 30"),
        (("2026-09-01", "2026-09-30"), (D(2026, 8, 1), D(2026, 8, 31)), (D(2026, 6, 1), D(2026, 8, 31)), "thang 30 -> thang 31"),
        (("2026-03-01", "2026-03-31"), (D(2026, 2, 1), D(2026, 2, 28)), (D(2025, 12, 1), D(2026, 2, 28)), "thang 3 -> thang 2"),
        (("2028-03-01", "2028-03-31"), (D(2028, 2, 1), D(2028, 2, 29)), (D(2027, 12, 1), D(2028, 2, 29)), "thang 3/2028 -> 29/2"),
        (("2027-01-01", "2027-01-31"), (D(2026, 12, 1), D(2026, 12, 31)), (D(2026, 10, 1), D(2026, 12, 31)), "thang 1 vat nam"),
        (("2027-01-01", "2027-03-31"), (D(2026, 10, 1), D(2026, 12, 31)), (D(2026, 10, 1), D(2026, 12, 31)), "quy 1 -> quy 4"),
    ]
    for (f, t), kt_e, ba_e, ten in cases:
        kt_g = MOC.ky_truoc(f, t)
        ba_g = MOC.ba_thang_truoc(f)
        check("B1 ky_truoc %s %s..%s" % (ten, f, t), kt_g == kt_e, (kt_g, kt_e))
        check("B2 ba_thang %s from %s" % (ten, f), ba_g == ba_e, (ba_g, ba_e))
    # moi khoang ky truoc khong chong len ky nay, ket thuc ngay truoc from (ky tu do)
    for f, t in (("2026-10-10", "2026-10-19"), ("2026-12-28", "2027-01-03"), ("2026-05-05", "2026-05-05")):
        kt_g = MOC.ky_truoc(f, t)
        a = D.fromisoformat(f)
        b = D.fromisoformat(t)
        check("B3 ky truoc %s..%s lien ke, cung do dai" % (f, t),
              kt_g[1] == a - dt.timedelta(days=1) and (kt_g[1] - kt_g[0]) == (b - a), kt_g)
    for rac in ((None, None), ("", ""), ("xx", "2026-01-01"), ("2026-02-30", "2026-03-01"), ("2026-10-02", "2026-10-01"),
                ("0001-01-01", "0001-01-05"), ("9999-12-01", "9999-12-31")):
        try:
            MOC.ky_truoc(*rac)
            MOC.ba_thang_truoc(rac[0])
            ok = True
        except BaseException:  # noqa: BLE001
            ok = False
        check("B4 rac %r -> khong nem" % (rac,), ok)

    # ---------------- C. ranh ngay SX 31/12 -> 01/01
    T.dat_gio(2027, 1, 1, 5, 59)
    k = T.KhoGia(po=T.po_theo_khoang)
    r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-12-31", "2026-12-31"))
    check("C1 01/01 05:59 hoi 31/12 -> mo, None, 0 luot kho", r is None and k.so_luot_kho() == 0, (r, k.goi))
    T.dat_gio(2027, 1, 1, 6, 0)
    k = T.KhoGia(po=T.po_theo_khoang)
    r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-12-31", "2026-12-31"))
    check("C2 01/01 06:00 hoi 31/12 -> dong, doc kho", k.so_luot_kho() > 0, k.goi)
    check("C3 doc dung ky truoc 30/12 + 3 thang 01/09-30/11",
          [(g[2], g[3]) for g in k.goi if g[0] == "po"] == [(D(2026, 12, 30), D(2026, 12, 30)), (D(2026, 9, 1), D(2026, 11, 30))],
          k.goi)
    T.dat_gio(2027, 1, 1, 2)
    k = T.KhoGia(po=T.po_theo_khoang)
    r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-12-28", "2027-01-03"))
    check("C4 ky chua toi to (03/01 > hom nay) -> None, 0 luot kho", r is None and k.so_luot_kho() == 0, (r, k.goi))
    T.dat_gio(2027, 1, 3, 6)
    k = T.KhoGia(po=T.po_theo_khoang)
    r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-12-28", "2027-01-02"))
    check("C5 ky ket 02/01, hom nay 03/01 06:00 -> dong, ky truoc 22-27/12",
          (D(2026, 12, 22), D(2026, 12, 27)) in [(g[2], g[3]) for g in k.goi if g[0] == "po"], k.goi)
    T.dat_ngay(2026, 10, 15)

    # ---------------- D. bo loc he thong khong phai loc hep
    for ten, loc in (("finalYn+reflect (query_builder tu them cho prod.result.actual.daily)",
                      {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-30", "finalYn": "Y", "reflect": "Y"}),
                     ("chi finalYn", {"factoryCode": "FAC01", "finalYn": "Y"}),
                     ("lineCode loc that", None)):
        k = T.KhoGia(po=T.po_theo_khoang)
        r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-09-01", "2026-09-30"),
                   loc=loc if loc is not None else {"factoryCode": "FAC01", "lineCode": "SA01"})
        if loc is None:
            check("D3 loc line that -> bo, 0 luot kho", r and not r[0]["co"] and k.so_luot_kho() == 0, r)
        else:
            check("D1 %s -> van co lich su (khong phai loc nguoi dung)" % ten, r and r[0]["co"], (r and r[0]["ghi_chu"]))

    # ---------------- E. phia thieu / nha may
    def po_ky_truoc_rong(code, frm, to):
        return [] if frm == D(2026, 8, 1) and to == D(2026, 8, 31) else T.po_kho(T.BA_THANG)
    k = T.KhoGia(po=po_ky_truoc_rong)
    r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("E1 ky truoc 0 dong -> bo phia + ghi chu, con 3 thang",
          r and r[0]["co"] and [x["phia"] for x in r[0]["so"]] == ["ba_thang"] and r[0]["ghi_chu"], r)
    k = T.KhoGia(dong={(D(2026, 6, 1), D(2026, 8, 31)): False}, po=T.po_theo_khoang)
    r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("E2 thieu 3 thang (snapshot thieu 1 ngay) -> chi ky truoc, khong doc po 3 thang",
          r and [x["phia"] for x in r[0]["so"]] == ["ky_truoc"]
          and (D(2026, 6, 1), D(2026, 8, 31)) not in [(g[2], g[3]) for g in k.goi if g[0] == "po"], (r, k.goi))
    for fac, ma in (("TMS", "FAC01"), ("FAC01", "FAC01"), ("DJVN1", "DJVN1"), ("djvn1", "DJVN1")):
        k = T.KhoGia(po=T.po_theo_khoang)
        T.chay(k, T.HIEN, T.nguon(fac, "2026-09-01", "2026-09-30"))
        check("E3 nha may %r -> kho nhan %s, moi luot" % (fac, ma), k.goi and all(g[1] == ma for g in k.goi), k.goi)
    # FAC01 va DJVN1 lien tiep: du lieu khong lan (kho tra khac nhau theo ma)
    def po_theo_ma(code, frm, to):
        return T.po_kho([("SA01", 1000, 900, 0)]) if code == "FAC01" else T.po_kho([("SA01", 1000, 500, 0)])
    vals = {}
    for fac in ("FAC01", "DJVN1"):
        k = T.KhoGia(po=po_theo_ma)
        r = T.chay(k, T.HIEN, T.nguon(fac, "2026-09-01", "2026-09-30"))
        vals[fac] = r[0]["so"][0]["gia_tri"] if r and r[0]["so"] else None
    check("E4 FAC01=90 / DJVN1=50 khong lan", vals == {"FAC01": 90.0, "DJVN1": 50.0}, vals)

    # ---------------- F. van ban
    k = T.KhoGia(po=T.po_theo_khoang)
    r = T.chay(k, T.HIEN, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
    nd = N.nhan_dinh(T.HIEN, "production", ky=("2026-09-01", "2026-09-30"),
                     nguon=T.nguon("FAC01", "2026-09-01", "2026-09-30"), lich_su=r)
    for vi in (True, False):
        vb = N.van_ban(nd, vi)
        la = [x["gia_tri"] for x in K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]]
        check("F1 %s so lich su ⊂ tap_hop_le" % vi, not la, la)
        check("F2 %s <= %d ky tu" % (vi, N.VAN_BAN_TOI_DA), len(vb) <= N.VAN_BAN_TOI_DA, len(vb))
        check("F3 %s co 67,14 / 67.14" % vi, ("67,14" in vb) or ("67.14" in vb), vb[-400:])
    # van ban co so bia -> kiem_so phai bat (kiem tra chinh cong cu kiem)
    la = K.kiem(N.van_ban(nd, True) + " Ky truoc la 73,21%.", None, {"nhan_dinh": [nd]})["so_la"]
    check("F4 so bia 73,21 bi bat", any("73" in str(x["gia_tri"]) and "21" in str(x["gia_tri"]) for x in la), la)
    big = [{"lineCode": "L%03d" % i, "totalPlanQty": 1000 + i, "totalActualQty": 700 + i, "totalDefectQty": i % 7}
           for i in range(300)]
    kho_big = T.po_kho([("L%03d" % i, 1000, 650 + i, i % 5) for i in range(300)])
    k = T.KhoGia(po=lambda c, f, t: kho_big)
    r = T.chay(k, big, T.nguon("FAC01", "2026-09-01", "2026-09-30"))
    nd = N.nhan_dinh(big, "production", ky=("2026-09-01", "2026-09-30"),
                     nguon=T.nguon("FAC01", "2026-09-01", "2026-09-30"), lich_su=r)
    for vi in (True, False):
        vb = N.van_ban(nd, vi)
        la = [x["gia_tri"] for x in K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]]
        check("F5 300 line %s: <= tran, so ⊂ tap_hop_le" % vi, len(vb) <= N.VAN_BAN_TOI_DA and not la, (len(vb), la[:5]))


def dot_bien(api):
    global _ghi_sai
    import inspect
    src = inspect.getsource(A._lich_su_cho_bang)
    goc = A._lich_su_cho_bang
    goc_gop, goc_kt = MOC._gop_ls, MOC.ky_truoc
    out = []

    def chay_dot(ten, ap, hoan):
        global _ghi_sai
        _ghi_sai = []
        try:
            ap()
            bo_kiem(api)
        finally:
            hoan()
            gio_vn.bay_gio = T._ORIG
        out.append((ten, _ghi_sai))
        _ghi_sai = None

    def tb_pct(rows, t):
        v = []
        for r in rows:
            p = r.get("plan_qty", r.get("totalPlanQty"))
            a = r.get("actual_qty", r.get("totalActualQty"))
            if p:
                v.append(a / p * 100)
        return (round(sum(v) / len(v), 2), "") if v else (None, "khong")

    def lech(a, b):
        r = goc_kt(a, b)
        return None if r is None else (r[0] - dt.timedelta(days=1), r[1] - dt.timedelta(days=1))

    def sua(cu, moi):
        assert cu in src, cu
        ns = {}
        exec(compile(src.replace(cu, moi), "<dot_bien>", "exec"), A.__dict__, ns)
        return ns["_lich_su_cho_bang"]

    chay_dot("trung binh % thay Σ/Σ", lambda: setattr(MOC, "_gop_ls", tb_pct), lambda: setattr(MOC, "_gop_ls", goc_gop))
    chay_dot("ky truoc lech 1 ngay", lambda: setattr(MOC, "ky_truoc", lech), lambda: setattr(MOC, "ky_truoc", goc_kt))
    chay_dot("bo kiem snapshot (calendar_range_closed)",
             lambda: setattr(A, "_lich_su_cho_bang", sua("if not await _dw.calendar_range_closed(code, ky[0], ky[1]):",
                                                          "if False:")),
             lambda: setattr(A, "_lich_su_cho_bang", goc))
    return out


if __name__ == "__main__":
    api = T.API_GIA()
    bo_kiem(api)
    for ten, sai in dot_bien(api):
        check("G dot bien '%s' bi bat (%d ca do)" % (ten, len(sai)), len(sai) > 0)
    gio_vn.bay_gio = T._ORIG
    print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
    sys.exit(1 if fails else 0)
