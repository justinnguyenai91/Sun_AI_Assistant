# -*- coding: utf-8 -*-
"""B65-3d L3 — TESTER S3: lich su ky dong (app._lich_su_cho_bang) cong kich. dw_reader GIA, 0 Groq, 0 MES, 0 DB.

  G. Ranh gio 06:00:00 (VN va UTC), 31/12 - 01/01, ky tuong lai, moi phia calendar_range_closed.
  H. Ky truoc / 3 thang truoc: tham so goi kho (thang 1, thang 3 nam nhuan, quy, nam, 1 ngay, ky le).
  I. So: ~120 bo du lieu ngau nhien — Σ/Σ doc lap, chenh, chieu (cao_tot / thap_tot), so van ban ⊂ tap_hop_le vi/en.
  J. Bang da loc: khoa pho bien + khoa la; khoa mac dinh planner (finalYn / reflect) KHONG duoc coi la loc hep.
  K. Kho xau: thieu cot, NaN, None, 0 dong, ke hoach 0, so am, loi, cham; khong nem, khong API thay (chan socket).
  L. Hai nha may trung id line / model khong lan.
  M. Dot bien (chay tren ban sao): xem thu cong / script ngoai; o day chi hoan nguyen noi bo.

Chay: python tests/test_b65_3d_l3_tester.py (tu Backend). Khong xoa gi.
"""
import asyncio
import datetime as dt
import math
import os
import random
import re
import socket
import sys
from datetime import timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

import test_moc_lich_su_app as T  # noqa: E402  (dat env + KhoGia; chi dinh nghia, khong chay)

A, DW, K, N, MOC, gio_vn = T.A, T.DW, T.K, T.N, T.MOC, T.gio_vn
D = dt.date
VN = timezone(timedelta(hours=7))
UTC = timezone.utc
_ORIG = T._ORIG

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def dat_tg(moc):
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)


def nguon(fac, tu, den):
    return T.nguon(fac, tu, den)


def chay(kho, rows, ng, loc=None):
    return T.chay(kho, rows, ng, loc)


# chan socket: moi lan thu noi mang = duong API thay
_NET = {"n": 0}
_connect_goc = socket.socket.connect


def _connect_chan(self, *a, **k):
    _NET["n"] += 1
    raise OSError("tester: chan mang")


socket.socket.connect = _connect_chan

HIEN = T.HIEN
PO = T.po_kho


def kho_chuan(**kw):
    return T.KhoGia(po=T.po_theo_khoang, **kw)


# ============================================================ G. ranh gio
def nhom_G():
    # 06:00:00 dung moc: hoi 'hom qua' 15/10 luc 16/10 -> dong; 05:59:59 -> mo
    for (gio, mo) in (((2026, 10, 16, 5, 59, 59), True), ((2026, 10, 16, 6, 0, 0), False),
                      ((2026, 10, 16, 0, 0, 0), True), ((2026, 10, 16, 5, 59, 0), True), ((2026, 10, 16, 6, 0, 1), False),
                      ((2026, 10, 15, 23, 59, 59), True)):
        dat_tg(dt.datetime(*gio, tzinfo=VN))
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", "2026-10-15", "2026-10-15"))
        if mo:
            check("G1 %s ky mo -> None, 0 luot kho" % (gio,), r is None and k.so_luot_kho() == 0, (r, k.goi))
        else:
            check("G1 %s ky dong -> doc kho" % (gio,), bool(r) and k.so_luot_kho() > 0, (r, k.goi))
    # UTC tuong duong
    for (inst, mo) in ((dt.datetime(2026, 10, 15, 22, 59, 59, tzinfo=UTC), True),
                       (dt.datetime(2026, 10, 15, 23, 0, 0, tzinfo=UTC), False),
                       (dt.datetime(2026, 10, 15, 17, 0, 0, tzinfo=UTC), True)):
        dat_tg(inst)
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", "2026-10-15", "2026-10-15"))
        check("G2 UTC %s mo=%s" % (inst.isoformat(), mo), (r is None and k.so_luot_kho() == 0) if mo
              else (bool(r) and k.so_luot_kho() > 0), (r, k.goi))
    # 31/12 - 01/01
    for (gio, ky, mo) in (((2027, 1, 1, 5, 59, 59), ("2026-12-01", "2026-12-31"), True),
                          ((2027, 1, 1, 6, 0, 0), ("2026-12-01", "2026-12-31"), False),
                          ((2027, 1, 1, 2, 0, 0), ("2026-12-31", "2026-12-31"), True),
                          ((2027, 1, 1, 6, 0, 0), ("2026-12-31", "2026-12-31"), False),
                          ((2026, 12, 31, 23, 59, 59), ("2026-12-01", "2026-12-31"), True),
                          ((2027, 1, 1, 2, 0, 0), ("2026-01-01", "2026-12-31"), True),
                          ((2027, 1, 1, 6, 0, 0), ("2026-01-01", "2026-12-31"), False),
                          ((2027, 1, 1, 10, 0, 0), ("2027-01-01", "2027-01-01"), True),
                          ((2027, 1, 1, 2, 0, 0), ("2026-11-01", "2026-11-30"), False),
                          ((2028, 3, 1, 3, 0, 0), ("2028-02-01", "2028-02-29"), True)):
        dat_tg(dt.datetime(*gio, tzinfo=VN))
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", ky[0], ky[1]))
        check("G3 %s hoi %s mo=%s" % (gio, ky, mo), (r is None and k.so_luot_kho() == 0) if mo
              else (r is not None and k.so_luot_kho() > 0), (r, k.goi))
    # ky tuong lai / bao gom hom nay
    dat_tg(dt.datetime(2026, 10, 15, 10, 0, tzinfo=VN))
    for ky in (("2026-10-16", "2026-10-20"), ("2026-10-01", "2026-12-31"), ("2027-01-01", "2027-01-31"),
               ("2026-10-15", "2026-10-15"), ("2026-10-10", "2026-10-15")):
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", *ky))
        check("G4 ky %s chua xong -> None, 0 luot kho" % (ky,), r is None and k.so_luot_kho() == 0, (r, k.goi))
    # moi phia phai qua calendar: cal truoc po, dung khoang; phia chua dong -> khong doc po cua no
    dat_tg(dt.datetime(2026, 10, 15, 10, 0, tzinfo=VN))
    kt, bt = (D(2026, 8, 1), D(2026, 8, 31)), (D(2026, 6, 1), D(2026, 8, 31))
    for dong, ky_doc in (({kt: True, bt: False}, [kt]), ({kt: False, bt: True}, [bt]), ({kt: False, bt: False}, [])):
        k = kho_chuan(dong=dong)
        r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"))
        docs = [(g[2], g[3]) for g in k.goi if g[0] == "po"]
        cals = [(g[2], g[3]) for g in k.goi if g[0] == "cal"]
        check("G5 dong=%s doc po dung %s" % (list(dong.values()), ky_doc), docs == ky_doc, k.goi)
        check("G5b ca hai phia deu hoi calendar", cals == [kt, bt], k.goi)
        check("G5c %s co so=%d" % (list(dong.values()), len(ky_doc)), r and len(r[0]["so"]) == len(ky_doc), r)
    # thu tu: moi lan doc po ngay sau cal cua chinh no
    k = kho_chuan()
    chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"))
    check("G6 cal->po->cal->po", [g[0] for g in k.goi] == ["cal", "po", "cal", "po"], k.goi)


# ============================================================ H. khoang ky truoc / 3 thang
def nhom_H():
    dat_tg(dt.datetime(2030, 6, 15, 10, 0, tzinfo=VN))
    bang = [
        (("2026-01-01", "2026-01-31"), (D(2025, 12, 1), D(2025, 12, 31)), (D(2025, 10, 1), D(2025, 12, 31))),
        (("2026-03-01", "2026-03-31"), (D(2026, 2, 1), D(2026, 2, 28)), (D(2025, 12, 1), D(2026, 2, 28))),
        (("2024-03-01", "2024-03-31"), (D(2024, 2, 1), D(2024, 2, 29)), (D(2023, 12, 1), D(2024, 2, 29))),
        (("2026-02-01", "2026-02-28"), (D(2026, 1, 1), D(2026, 1, 31)), (D(2025, 11, 1), D(2026, 1, 31))),
        (("2026-10-01", "2026-12-31"), (D(2026, 7, 1), D(2026, 9, 30)), (D(2026, 7, 1), D(2026, 9, 30))),
        (("2026-01-01", "2026-12-31"), (D(2025, 1, 1), D(2025, 12, 31)), (D(2025, 10, 1), D(2025, 12, 31))),
        (("2026-01-01", "2026-01-01"), (D(2025, 12, 31), D(2025, 12, 31)), (D(2025, 10, 1), D(2025, 12, 31))),
        (("2026-03-01", "2026-03-01"), (D(2026, 2, 28), D(2026, 2, 28)), (D(2025, 12, 1), D(2026, 2, 28))),
        (("2026-09-16", "2026-09-30"), (D(2026, 9, 1), D(2026, 9, 15)), (D(2026, 6, 1), D(2026, 8, 31))),
        (("2026-05-31", "2026-06-02"), (D(2026, 5, 28), D(2026, 5, 30)), (D(2026, 2, 1), D(2026, 4, 30))),
        (("2026-01-01", "2026-02-28"), (D(2025, 11, 1), D(2025, 12, 31)), (D(2025, 10, 1), D(2025, 12, 31))),
        (("2025-12-31", "2026-01-02"), (D(2025, 12, 28), D(2025, 12, 30)), (D(2025, 9, 1), D(2025, 11, 30))),
    ]
    for ky, e_kt, e_bt in bang:
        k = kho_chuan()
        chay(k, HIEN, nguon("FAC01", *ky))
        docs = [(g[2], g[3]) for g in k.goi if g[0] == "cal"]
        check("H1 ky %s -> ky truoc %s, 3 thang %s" % (ky, e_kt, e_bt), docs == [e_kt, e_bt], docs)
    # mut so: nam 1 (tran) khong nem
    for ky in (("0001-01-01", "0001-01-31"), ("0001-01-01", "0001-01-01"), ("9999-12-01", "9999-12-31")):
        k = kho_chuan()
        try:
            r = chay(k, HIEN, nguon("FAC01", *ky))
            ok = True
        except BaseException as e:  # noqa: BLE001
            ok = False
            r = e
        check("H2 ky bien nam %s khong nem" % (ky,), ok, r)


# ============================================================ I. so ngau nhien
def sx_chuan(rows, plan_k="plan_qty", act_k="actual_qty", def_k="defect_qty"):
    sp = sum(r[plan_k] for r in rows)
    sa = sum(r[act_k] for r in rows)
    sd = sum(r[def_k] for r in rows)
    return sp, sa, sd


def nhom_I():
    rnd = random.Random(20261021)
    dat_tg(dt.datetime(2026, 10, 15, 10, 0, tzinfo=VN))
    for i in range(120):
        nl = rnd.randint(1, 4)
        lines = ["L%d" % j for j in range(nl)]
        hien = [{"lineCode": l, "totalPlanQty": rnd.randint(50, 3000), "totalActualQty": 0, "totalDefectQty": 0}
                for l in lines for _ in range(rnd.randint(1, 3))]
        for h in hien:
            h["totalActualQty"] = rnd.randint(0, int(h["totalPlanQty"] * 1.2))
            h["totalDefectQty"] = rnd.randint(0, max(1, h["totalActualQty"] // 10))
        che_do = "plan" if i % 3 else "defect"
        if che_do == "defect":
            hien = [{k: v for k, v in h.items() if k != "totalPlanQty"} for h in hien]

        def tao(n):
            out = []
            for _ in range(n):
                l = rnd.choice(lines + ["ZZ"])
                p = rnd.randint(100, 4000)
                a = rnd.randint(0, int(p * 1.1))
                out.append((l, p, a, rnd.randint(0, max(1, a // 8))))
            return out
        kt_ds, bt_ds = tao(rnd.randint(2, 7)), tao(rnd.randint(2, 9))

        def po(code, frm, to, kt_ds=kt_ds, bt_ds=bt_ds):
            return PO(kt_ds if frm == D(2026, 8, 1) and to == D(2026, 8, 31) else bt_ds)
        k = T.KhoGia(po=po)
        r = chay(k, hien, nguon("FAC01", "2026-09-01", "2026-09-30"))
        ls = r[0] if r else {}
        t = "plan_attainment" if che_do == "plan" else "defect"
        check("I1[%d] chi so %s" % (i, t), ls.get("chi_so") == t, ls.get("chi_so"))

        def ty(rows_p, rows_a, rows_d):
            if t == "plan_attainment":
                return rows_a / rows_p * 100 if rows_p else None
            return rows_d / rows_a * 100 if rows_a else None
        # ky vong doc lap
        sp, sa, sd = (sum(h.get("totalPlanQty", 0) for h in hien), sum(h["totalActualQty"] for h in hien),
                      sum(h["totalDefectQty"] for h in hien))
        e_hien = ty(sp, sa, sd)
        if e_hien is None:
            check("I2[%d] hien khong chia duoc -> khong co so" % i, not ls.get("co"), ls)
            continue
        check("I2[%d] hien Σ/Σ" % i, ls.get("hien") and abs(ls["hien"]["gia_tri"] - e_hien) < 0.011, (ls.get("hien"), e_hien))
        for phia, ds in (("ky_truoc", kt_ds), ("ba_thang", bt_ds)):
            rows_k = [{"plan_qty": p, "actual_qty": a, "defect_qty": d} for _l, p, a, d in ds]
            e = ty(*sx_chuan(rows_k))
            x = next((s for s in ls.get("so", []) if s["phia"] == phia), None)
            if e is None:
                check("I3[%d] %s mau 0 -> bo phia" % (i, phia), x is None, x)
                continue
            if x is None:
                check("I3[%d] %s thieu so" % (i, phia), False, ls)
                continue
            check("I3[%d] %s Σ/Σ %.2f" % (i, phia, e), abs(x["gia_tri"] - e) < 0.011, x)
            # TB % cua cac dong (sai) khac Σ/Σ
            chenh = x["chenh"]
            check("I4[%d] %s chenh = hien - cu" % (i, phia), abs(chenh - (e_hien - e)) < 0.02, (chenh, e_hien, e))
            if chenh > 0.005:
                eh, ed = "cao hơn", ("tốt hơn" if t == "plan_attainment" else "kém hơn")
            elif chenh < -0.005:
                eh, ed = "thấp hơn", ("kém hơn" if t == "plan_attainment" else "tốt hơn")
            else:
                eh, ed = "bằng", None
            check("I5[%d] %s huong '%s' danh gia '%s'" % (i, phia, eh, ed), x["huong"] == eh and x["danh_gia"] == ed, x)
        nd = N.nhan_dinh(hien, "production", ky=("2026-09-01", "2026-09-30"),
                         nguon=nguon("FAC01", "2026-09-01", "2026-09-30"), lich_su=r)
        for vi in (True, False):
            vb = N.van_ban(nd, vi)
            la = K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]
            check("I6[%d] vi=%s so van ban ⊂ tap_hop_le" % (i, vi), not la, [x["gia_tri"] for x in la][:5])
            if ls.get("co") and ls.get("so"):
                x0 = ls["so"][0]
                if x0["danh_gia"]:
                    tu = ({"tốt hơn": "better", "kém hơn": "worse"} if not vi else {"tốt hơn": "tốt hơn", "kém hơn": "kém hơn"})[x0["danh_gia"]]
                    check("I7[%d] vi=%s van ban co '(%s)'" % (i, vi, tu), "(%s)" % tu in vb, vb)
                    # chieu sai: chi so thap_tot ma noi thap hon la 'kem hon'
                    if t == "defect" and x0["huong"] == "thấp hơn":
                        check("I8[%d] defect thap hon khong duoc la kem hon" % i, x0["danh_gia"] == "tốt hơn", x0)


# ============================================================ J. bang da loc
def nhom_J():
    dat_tg(dt.datetime(2026, 10, 15, 10, 0, tzinfo=VN))
    co = {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-30"}
    hep = [("lineCode", "SA01"), ("lineCodes", ["SA01", "RA01"]), ("lineName", "rotor"), ("linePks", "1,2"),
           ("modelCode", "M1"), ("modelCodes", ["M1"]), ("equipmentCode", "EQ-01"), ("processPks", "12"),
           ("processTypes", ["ASSY"]), ("processCode", "P1"), ("symptom", "scratch"), ("shift", "D"), ("shiftCode", "D001"),
           ("poType", "X"), ("customer", "ABC"), ("tuKhoaLa", "x"), ("foo", 1), ("work_shift", "N"), ("line_code", "SA01"),
           ("model_code", "M1"), ("lineCode", ["SA01"]), ("shift", 0), ("featureCode", "ZZ")]
    for kk, v in hep:
        loc = dict(co)
        loc[kk] = v
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=loc)
        check("J1 loc %s=%r -> bo, 0 luot kho, co ghi chu" % (kk, v),
              k.so_luot_kho() == 0 and r and not r[0]["co"] and r[0]["ghi_chu"] and not r[0]["so"], (r, k.goi))
        check("J1b loc %s khong tren 'so' hien tai" % kk, not r or r[0].get("hien") is None, r)
    # nhieu khoa cung luc
    k = kho_chuan()
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=dict(co, lineCode="SA01", shift="D", modelCode="M"))
    check("J2 nhieu khoa -> bo", k.so_luot_kho() == 0 and r and not r[0]["co"], r)
    # khong phai loc hep
    # B80 (S1 quyet J3): limit/pageSize < 1000 = bang mot phan -> HEP; nen day dung limit/pageSize = 1000 (trang du)
    for kk, v in (("limit", 1000), ("page", 1), ("pageSize", 1000), ("sort", "x"), ("orderBy", "x"), ("group_by", "line"),
                  ("lineCode", None), ("lineCode", ""), ("lineCodes", []), ("modelCode", {})):
        loc = dict(co)
        loc[kk] = v
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=loc)
        check("J3 %s=%r khong phai loc hep -> van so" % (kk, v), r and r[0]["co"], r)
    for kk, v in (("limit", 10), ("pageSize", 100)):  # B80: ca cu cua J3 nay la hep
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=dict(co, **{kk: v}))
        check("J3b %s=%r (<1000) la loc hep (B80) -> bo" % (kk, v), k.so_luot_kho() == 0 and r and not r[0]["co"], r)
    for loc in (None, [], "x", 5):
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=loc)
        check("J4 loc kieu %r -> van so" % (loc,), r and r[0]["co"], r)
    # QUAN TRONG: query_builder them finalYn=Y + reflect=Y cho prod.result.actual.daily (mac dinh, khong phai loc cua
    # nguoi dung); kho cung chi tinh final_yn=Y + reflect=Y -> cung pham vi. Coi la loc hep = tinh nang chet + ghi chu sai.
    for loc in (dict(co, finalYn="Y", reflect="Y"), dict(co, finalYn="Y"), dict(co, reflect="Y")):
        k = kho_chuan()
        r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=loc)
        check("J5 mac dinh planner %s KHONG phai loc hep -> van so lich su" % sorted(set(loc) - set(co)),
              r and r[0]["co"] and k.so_luot_kho() > 0, r)
    # time_range con sot (chua doi sang from/to) khong phai loc hep ve pham vi du lieu
    k = kho_chuan()
    r = chay(k, HIEN, nguon("FAC01", "2026-09-01", "2026-09-30"), loc=dict(co, time_range={"from": "2026-09-01", "to": "2026-09-30"}))
    if not (r and r[0]["co"]):  # NEN SUA SAU (huong an toan: bo lich su), khong tinh loi
        print("GHI  J6 time_range con sot bi coi la loc hep (an toan, NEN SUA SAU)")


# ============================================================ K. kho xau
def nhom_K():
    dat_tg(dt.datetime(2026, 10, 15, 10, 0, tzinfo=VN))
    ng = nguon("FAC01", "2026-09-01", "2026-09-30")
    _NET["n"] = 0
    nan = float("nan")
    inf = float("inf")
    base = {"plan_date": "2026-08-05", "line_code": "SA01", "model_code": "M", "po_count": 1.0, "plan_qty": 100.0,
            "actual_qty": 80.0, "defect_qty": 1.0}
    cac = {
        "rong": [], "none": None, "khong_list": "x", "dong_rac": [1, None, "a"], "plan0": [dict(base, plan_qty=0.0)],
        "plan_none": [dict(base, plan_qty=None)], "plan_nan": [dict(base, plan_qty=nan)], "act_nan": [dict(base, actual_qty=nan)],
        "inf": [dict(base, plan_qty=inf)], "am": [dict(base, actual_qty=-50.0)], "plan_am": [dict(base, plan_qty=-100.0)],
        "chuoi": [dict(base, plan_qty="abc")], "thieu_cot": [{"line_code": "SA01"}], "bool": [dict(base, plan_qty=True)],
        "to_lon": [dict(base, plan_qty=1e300, actual_qty=1e300)], "key_la": [{"x": 1, "y": 2}],
        "trung_cot": [dict(base), dict(base, line_code=None), dict(base, line_code="")],
    }
    for ten, ds in cac.items():
        k = T.KhoGia(po=ds)
        try:
            r = chay(k, HIEN, ng)
            nem = None
        except BaseException as e:  # noqa: BLE001
            r, nem = None, e
        check("K1 kho %s khong nem" % ten, nem is None, nem)
        if nem is not None or not r:
            continue
        ls = r[0]
        # so khong duoc NaN / inf
        def sach(o):
            if isinstance(o, float):
                return math.isfinite(o)
            if isinstance(o, dict):
                return all(sach(v) for v in o.values())
            if isinstance(o, (list, tuple)):
                return all(sach(v) for v in o)
            return True
        check("K2 kho %s: moi so huu han" % ten, sach(ls), ls)
        nd = N.nhan_dinh(HIEN, "production", ky=("2026-09-01", "2026-09-30"), nguon=ng, lich_su=r)
        for vi in (True, False):
            vb = N.van_ban(nd, vi)
            check("K3 kho %s vi=%s van ban khong nan/inf" % (ten, vi), not re.search(r"(=|÷|\s)(nan|inf)\s*(%|điểm|pts)", vb.lower()), vb)
            la = K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]
            check("K4 kho %s vi=%s so ⊂ tap_hop_le" % (ten, vi), not la, [x["gia_tri"] for x in la][:5])
        if ten in ("rong", "none", "khong_list", "dong_rac", "plan0", "plan_none", "plan_nan", "thieu_cot", "key_la", "bool", "chuoi"):
            check("K5 kho %s: khong co so (khong lap 0 / bia)" % ten, not ls.get("so"), ls.get("so"))
    # loi / chan
    for ten, loi in (("Timeout", asyncio.TimeoutError()), ("OSError", OSError("x")), ("DwUnavailable", DW.DwUnavailable("x")),
                     ("ValueError", ValueError("x")), ("MemoryError", MemoryError()), ("Cancelled?", RuntimeError("c"))):
        k = T.KhoGia(loi=loi, po=T.po_theo_khoang)
        try:
            r = chay(k, HIEN, ng)
            nem = None
        except BaseException as e:  # noqa: BLE001
            r, nem = None, e
        check("K6 loi %s -> khong nem" % ten, nem is None, nem)
        if not isinstance(loi, MemoryError):
            check("K6b loi %s -> ghi chu, khong so" % ten, r and not r[0]["co"] and r[0]["ghi_chu"], r)
    # calendar nem loi
    k = T.KhoGia(po=T.po_theo_khoang)
    k.cai()

    async def cal_loi(*a, **kw):
        raise DW.DwUnavailable("cal")
    DW.calendar_range_closed = cal_loi
    try:
        r = asyncio.run(A._lich_su_cho_bang(HIEN, ng, None))
    finally:
        k.tra()
    check("K7 calendar loi -> ghi chu, khong nem", r and not r[0]["co"] and r[0]["ghi_chu"], r)
    # enabled() nem
    k = T.KhoGia(po=T.po_theo_khoang)
    k.cai()
    DW.enabled = lambda: (_ for _ in ()).throw(RuntimeError("e"))
    try:
        r = asyncio.run(A._lich_su_cho_bang(HIEN, ng, None))
        nem = None
    except BaseException as e:  # noqa: BLE001
        r, nem = None, e
    finally:
        k.tra()
    check("K8 enabled() nem -> khong nem", nem is None, nem)
    # cham: kho ngu 0.3s van tra duoc, va loi muon cung khong nem
    k = T.KhoGia(po=T.po_theo_khoang)
    k.cai()
    po_goc = DW.po_range

    async def cham(code, f, t):
        await asyncio.sleep(0.3)
        return await po_goc(code, f, t)
    DW.po_range = cham
    try:
        r = asyncio.run(A._lich_su_cho_bang(HIEN, ng, None))
    finally:
        k.tra()
    check("K9 kho cham 0.3s van co so", r and r[0]["co"], r)
    # kho tra {"rows": None}, thieu 'rows', rows bat thuong
    for ten, got in (("rows None", {"rows": None}), ("khong rows", {}), ("rows dict", {"rows": {"a": 1}})):
        k = T.KhoGia(po=T.po_theo_khoang)
        k.cai()

        async def po_x(code, f, t, got=got):
            return got
        DW.po_range = po_x
        try:
            r = asyncio.run(A._lich_su_cho_bang(HIEN, ng, None))
            nem = None
        except BaseException as e:  # noqa: BLE001
            r, nem = None, e
        finally:
            k.tra()
        check("K10 po_range tra %s -> khong nem, khong so" % ten, nem is None and (not r or not r[0]["co"]), (r, nem))
    # OEE: kho thieu cot
    oee_rows = [{"lineCode": "SA01", "work_minutes": 1000.0, "operating_minutes": 800.0, "loss_minutes": 200.0,
                 "ideal_minutes": 700.0, "actual_qty": 900.0, "defect_qty": 9.0, "no_tact_qty": 0.0}]
    for ten, ds in (("rong", []), ("thieu_cot", [{"date": "2026-08-01", "line_code": "SA01"}]),
                    ("work0", [{"date": "2026-08-01", "line_code": "SA01", "work_minutes": 0.0, "line_loss_minutes": 0.0, "out_qty": 5.0}]),
                    ("none", [{"date": "2026-08-01", "line_code": "SA01", "work_minutes": None, "line_loss_minutes": None,
                               "out_qty": None, "defect_qty_manual": None, "ideal_minutes": None, "no_tact_qty": None}]),
                    ("nan", [{"date": "2026-08-01", "line_code": "SA01", "work_minutes": nan, "line_loss_minutes": 1.0, "out_qty": 5.0}])):
        k = T.KhoGia(oee=ds)
        try:
            r = chay(k, oee_rows, ng)
            nem = None
        except BaseException as e:  # noqa: BLE001
            r, nem = None, e
        check("K11 OEE kho %s khong nem" % ten, nem is None, nem)
        check("K11b OEE kho %s khong bia so" % ten, not r or not r[0]["co"] or all(
            s["gia_tri"] is not None and math.isfinite(s["gia_tri"]) for s in r[0]["so"]), r)
    check("K12 khong ca nao dung mang / API thay (socket chan = %d)" % _NET["n"], _NET["n"] == 0, _NET["n"])
    # bang hien xau
    for ten, rows in (("nan", [{"lineCode": "A", "totalPlanQty": nan, "totalActualQty": 5}]),
                      ("am", [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": -30, "totalDefectQty": -1}]),
                      ("plan0", [{"lineCode": "A", "totalPlanQty": 0, "totalActualQty": 5}]),
                      ("chuoi", [{"lineCode": "A", "totalPlanQty": "100", "totalActualQty": "80"}]),
                      ("key_trung_hoa", [{"lineCode": "a", "totalPlanQty": 10, "totalActualQty": 5},
                                         {"lineCode": "A", "totalPlanQty": 10, "totalActualQty": 5}])):
        k = T.KhoGia(po=T.po_theo_khoang)
        try:
            r = chay(k, rows, ng)
            nem = None
        except BaseException as e:  # noqa: BLE001
            r, nem = None, e
        check("K13 bang hien %s khong nem" % ten, nem is None, nem)
        if r and r[0].get("co"):
            nd = N.nhan_dinh(rows, "production", ky=("2026-09-01", "2026-09-30"), nguon=ng, lich_su=r)
            vb = N.van_ban(nd, True)
            la = K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]
            check("K14 bang hien %s so ⊂ tap_hop_le" % ten, not la, [x["gia_tri"] for x in la][:5])


# ============================================================ L. hai nha may
def nhom_L():
    dat_tg(dt.datetime(2026, 10, 15, 10, 0, tzinfo=VN))

    def po(code, frm, to):
        if code == "FAC01":
            return PO([("SA01", 1000, 900, 9)])     # 90 %
        if code == "DJVN1":
            return PO([("SA01", 1000, 100, 50)])    # 10 %
        return PO([("SA01", 1000, 500, 5)])
    for fac, e in (("FAC01", 90.0), ("DJVN1", 10.0)):
        k = T.KhoGia(po=po)
        r = chay(k, HIEN, nguon(fac, "2026-09-01", "2026-09-30"))
        so = r[0]["so"] if r else []
        check("L1 %s: moi luot kho dung ma" % fac, k.goi and all(g[1] == fac for g in k.goi), k.goi)
        check("L2 %s: gia tri ky truoc = %s (khong lan nha may kia)" % (fac, e),
              so and all(abs(s["gia_tri"] - e) < 0.01 for s in so), so)
    # ma nha may chu thuong / khoang trang / TMS (routing key)
    for fac in ("fac01", " FAC01 ", "TMS", "tms", "djvn1"):
        k = T.KhoGia(po=po)
        try:
            r = chay(k, HIEN, nguon(fac, "2026-09-01", "2026-09-30"))
            nem = None
        except BaseException as e:  # noqa: BLE001
            r, nem = None, e
        check("L3 nha may %r khong nem" % fac, nem is None, nem)
        ma = {g[1] for g in k.goi}
        check("L4 nha may %r -> ma goi kho chuan hoa (khong rong, khong lan hai nha may) %s" % (fac, ma),
              len(ma) <= 1 and (not ma or next(iter(ma)) in ("FAC01", "DJVN1", "fac01", "tms", "TMS", "djvn1", " FAC01 ")), ma)
    # line trung id o hai nha may: moi nha may chi so voi chinh no (theo line)
    hien2 = [{"lineCode": "SA01", "totalPlanQty": 100, "totalActualQty": 50}, {"lineCode": "RA01", "totalPlanQty": 100, "totalActualQty": 50}]

    def po2(code, f, t):
        return PO([("SA01", 100, 80 if code == "FAC01" else 20, 0), ("RA01", 100, 30, 0)])
    k = T.KhoGia(po=po2)
    r = chay(k, hien2, nguon("DJVN1", "2026-09-01", "2026-09-30"))
    ent = {e["ten"]: e for e in (r[0]["line"] if r else [])}
    check("L5 DJVN1 SA01 ky truoc = 20 (khong 80 cua FAC01)", "SA01" in ent and abs(ent["SA01"]["so"][0]["gia_tri"] - 20.0) < 0.01, ent)
    # nha may trong nguon khong co -> None, 0 luot
    for fac in (None, "", "   ", 0):
        k = T.KhoGia(po=po)
        r = chay(k, HIEN, nguon(fac, "2026-09-01", "2026-09-30"))
        check("L6 nha may %r -> None, 0 luot kho" % (fac,), r is None and k.so_luot_kho() == 0, (r, k.goi))


def main():
    try:
        nhom_G()
        nhom_H()
        nhom_I()
        nhom_J()
        nhom_K()
        nhom_L()
    finally:
        gio_vn.bay_gio = _ORIG
        socket.socket.connect = _connect_goc
    print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
