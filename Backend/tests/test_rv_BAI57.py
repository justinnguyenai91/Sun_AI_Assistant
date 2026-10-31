# -*- coding: utf-8 -*-
"""MUSE-R-BAI57 — cham cheo bai MUSE-BAI57 (M2).

Kiem hanh vi, khong kiem chuoi ma nguon, khong chep bang/regex cua san pham.
Tieu chi lay tu de BAI57 (b): them nha may thu ba vao nguon chung (monkeypatch
LIVE_MAP, dung cach mo phong cua chinh test_bai57: HAI/FAC99) thi moi cho
"danh sach nha may" chay luc goi phai thay 3 nha may, hoac anh xa thieu khoa
phai loi ro rang — khong duoc im lang bo sot nha may moi.

Hai cho duoi la ham chay luc goi (khong phai hang tinh luc import), nam trong
file bai da sua, nhung ratchet AST cua bai khong bat duoc:
  (1) danh_muc_man_hinh.raw_mac_dinh: vong lap long tuple (FAC01, tms),
      (DJVN1, djvn) — AST chi xet con truc tiep cua tuple ngoai nen khong thay
      ca hai ma trong tuple con.
  (2) bat_thuong.sql_ngay / sql_ngay_moi_nhat: bo loc SQL la mot chuoi don
      "IN ('FAC01', 'DJVN1')", khong phai tuple AST, nen ratchet khong thay.

Chay: python tests/test_rv_BAI57.py (tu thu muc Backend; khong MES / DB)
"""
import datetime
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


try:
    from app.planner import factory_registry as fr
    from app.dw import load_raw as lr
    from app.dw import danh_muc_man_hinh as dm
    from app.dw import bat_thuong as bt
    CO_NGUON = hasattr(fr, "LIVE_MAP")
except Exception as e:  # tren ban truoc BAI57: khong co LIVE_MAP -> do, khong traceback
    print("SAI  import nguon chung:", e)
    CO_NGUON = False

if not CO_NGUON:
    check("co LIVE_MAP (nguon duy nhat)", False)
else:
    # --- sanity 2 nha may: hanh vi cu van dung (de test khong do oan) ---
    goc_list = lr.list_dbs
    goc_newest = lr.newest_db
    try:
        lr.list_dbs = lambda: ["raw_tms_20260101", "raw_djvn_20260101"]
        lr.newest_db = lambda names, src: ("raw_%s_20260101" % src) if src in ("tms", "djvn") else None
        check("sanity 2 nha may: raw_mac_dinh du 2", dm.raw_mac_dinh() == {
            "FAC01": "raw_tms_20260101", "DJVN1": "raw_djvn_20260101"})
    finally:
        lr.list_dbs, lr.newest_db = goc_list, goc_newest
    sql2 = bt.sql_ngay(datetime.date(2026, 10, 20), datetime.date(2026, 10, 20))
    check("sanity 2 nha may: sql_ngay loc 2 nha may cu", "FAC01" in sql2 and "DJVN1" in sql2)

    # --- (1) raw_mac_dinh voi nha may thu ba ---
    # Stub tang DB (list_dbs/newest_db) de co lap vong lap nha may; mot ban sua
    # dung hoac suy src tu ten hien thi (HAI -> hai) tra du 3, hoac anh xa thieu
    # khoa phai loi ro rang co ten nha may moi — im lang tra 2 la SAI.
    try:
        fr.LIVE_MAP["HAI"] = "FAC99"
        lr.list_dbs = lambda: ["raw_tms_20260101", "raw_djvn_20260101", "raw_hai_20260101"]
        lr.newest_db = lambda names, src: ("raw_%s_20260101" % src) if src in ("tms", "djvn", "hai") else None
        try:
            out = dm.raw_mac_dinh()
            check("3 nha may: raw_mac_dinh thay FAC99 (hoac loi ro rang)", "FAC99" in out)
        except ValueError as e:
            check("3 nha may: raw_mac_dinh loi ro rang co FAC99", "FAC99" in str(e))
    finally:
        fr.LIVE_MAP.pop("HAI", None)
        lr.list_dbs, lr.newest_db = goc_list, goc_newest

    # --- (2) SQL bat_thuong voi nha may thu ba ---
    # Bo loc la danh sach nha may thuan tuy (khong phai du lieu rieng tung nha
    # may): them nha may vao nguon chung thi SQL phai loc ca nha may moi.
    try:
        fr.LIVE_MAP["HAI"] = "FAC99"
        sql3 = bt.sql_ngay(datetime.date(2026, 10, 20), datetime.date(2026, 10, 20))
        check("3 nha may: sql_ngay loc ca FAC99", "FAC99" in sql3)
        sql4 = bt.sql_ngay_moi_nhat(datetime.date(2026, 10, 21))
        check("3 nha may: sql_ngay_moi_nhat loc ca FAC99", "FAC99" in sql4)
    finally:
        fr.LIVE_MAP.pop("HAI", None)

print("DAT — 0 loi" if fails == 0 else "CO LOI — %d loi" % fails, "(%d ca)" % total)
sys.exit(1 if fails else 0)
