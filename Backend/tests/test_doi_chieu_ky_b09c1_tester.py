# -*- coding: utf-8 -*-
"""B09c1 — kiem thu doc lap doi_chieu_ky (tester). Phan A: du lieu gia, khong DB. Phan B (--db): sun_dw CHI DOC
(run() tu mo BEGIN READ ONLY), khong MES, khong Groq.

Chay: python tests/test_doi_chieu_ky_b09c1_tester.py [--db]   (tu thu muc Backend)
Thu muc tam: mkdtemp, xoa qua dung bien do.
"""
import gzip
import io
import json
import os
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import doi_chieu_ky as dk  # noqa: E402

fails = 0
n = 0


def check(name, cond, info=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, info)
    else:
        print("dung", name)


def dong(vt, ma, q, deleted=False, so=1):
    return (vt, ma, dk.dau_cua(q), deleted, so, q)


def nhan(vt, label, **cols):
    r = {"labelNo": label, "material": {"code": vt} if vt is not None else None}
    r.update({c: cols.get(c, 0.0) for c in dk.COLS_API})
    return r


def ghi(d, ten, month, data, fac="FAC01", page=0, luc="2026-10-01T10:00:00Z", status=200, size=500):
    os.makedirs(d, exist_ok=True)
    rec = {"status": status, "path": "/api/rest/v1" + dk.STOCK_PATH, "method": "GET",
           "params": [["factoryCode", fac], ["factoryPks", fac + "-6"], ["month", month], ["page", str(page)],
                      ["size", str(size)]],
           "recorded_at": luc, "body": json.dumps({"data": data})}
    with gzip.open(os.path.join(d, ten), "wt", encoding="utf-8") as fh:
        json.dump(rec, fh)


def trang(rows, number, total):
    return {"content": rows, "number": number, "totalPages": total}


# ============================================================================ A1 vat tu chi o mot ben
api = dk.api_theo_vat_tu([nhan("X", "L1", grToWH=5.0)])
kho, _, _ = dk.ap_anh_xa([dong("Y", "D026002", -7.0)])
ss = dk.so_sanh(api, kho)
check("vat tu chi co o API -> lech grToWH", ss["grToWH"][0] == 0 and ss["grToWH"][1] == 1
      and ss["grToWH"][2][0][0] == "X")
check("vat tu chi co o kho -> lech giToLine", ss["giToLine"][2] == [("Y", 7.0, 0.0)])
check("bang trong ca hai ben -> khong o nao", all(v[1] == 0 for v in dk.so_sanh({}, {}).values()))

# ============================================================================ A2 material null trong API
api = dk.api_theo_vat_tu([nhan(None, "L9", grToWH=3.0)])
check("material null -> khoa '-' (khong vo)", list(api) == ["-"])

# ============================================================================ A3 STOCK MOVE khac kho cung vat tu, so am lon
kho, _, _ = dk.ap_anh_xa([dong("S", "D026009", -10.0), dong("S", "D026009", 10.0),
                          dong("S", "D026002", -1e9)])
check("STOCK MOVE cap -/+ cung vat tu -> ca exceptGR va exceptGI 10", kho["S"]["exceptGR"] == 10.0
      and kho["S"]["exceptGI"] == 10.0 and kho["S"]["giToLine"] == 1e9)

# ============================================================================ A4 dung sai 2% che ma nho sai cot
# Mo phong TMS 2024-07: vat tu co grToWH API 3200 (= G/R 3264 + CANCEL G/R -64). Neu BO D026010 khoi ANH_XA (anh
# xa sai), kho = 3264, lech 2% > dung sai 0,2% -> phai bao lech.
sai = dict(dk.ANH_XA)
del sai["D026010"]
rows = [dong("M", "D026001", 3264.0), dong("M", "D026010", -64.0)]
kho_sai, _, cham = dk.ap_anh_xa(rows, anh_xa=sai)
api = {"M": dict({c: 0.0 for c in dk.COLS_API}, grToWH=3200.0)}
tl = dk.ty_le_theo_ma(api, kho_sai, cham, anh_xa=sai)
check("anh xa thieu CANCEL G/R (-64 tren 3200 = 2%) bi bao lech (dung sai 0,2%)",
      dk.so_sanh(api, kho_sai)["grToWH"][2] != [], "so_sanh: %s" % (dk.so_sanh(api, kho_sai)["grToWH"],))

# ============================================================================ A5 SPLIT/MERGE: ty le theo vat tu la hien nhien
split_vao_grtowh = dict(dk.ANH_XA, D026003=(("grToWH", "*", 1),))
rows = [dong("P", "D026001", 50.0), dong("P", "D026003", -20.0), dong("P", "D026003", 20.0)]
k1, _, _ = dk.ap_anh_xa(rows, anh_xa=split_vao_grtowh)
k2, _, _ = dk.ap_anh_xa(rows)
check("SPLIT cap -/+ cung vat tu: dua vao cot nao cung ra cung so (bang chung 'khong vao cot' la hien nhien)",
      k1["P"]["grToWH"] == k2["P"]["grToWH"] == 50.0)

t = tempfile.mkdtemp(prefix="test_b09c1_tester.")
try:
    # ======================================================================== A6 nhieu trang (dict) day du
    d = os.path.join(t, "nhieu")
    ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1", grToWH=1.0)], 0, 2))
    ghi(d, "p1.json.gz", "2026-08", trang([nhan("B", "L2", grToWH=2.0)], 1, 2), page=1)
    rows, _ = dk.doc_api([d], "2026-08")
    check("2 trang day du -> gop 2 dong", [r["labelNo"] for r in rows] == ["L1", "L2"])

    # A7 thieu trang 1
    d = os.path.join(t, "thieu")
    ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 3))
    ghi(d, "p2.json.gz", "2026-08", trang([nhan("A", "L3")], 2, 3), page=2)
    try:
        dk.doc_api([d], "2026-08")
        ok = False
    except dk.KhongDoiChieu:
        ok = True
    check("thieu trang giua -> KhongDoiChieu", ok)

    # A8 trang number None (snapshot ngoai chup_api) -> phai la KhongDoiChieu, khong traceback
    d = os.path.join(t, "none")
    ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 2))
    ghi(d, "p1.json.gz", "2026-08", trang([nhan("A", "L2")], None, 2), page=1)
    try:
        dk.doc_api([d], "2026-08")
        kq = "khong bao"
    except dk.KhongDoiChieu:
        kq = "KhongDoiChieu"
    except Exception as e:  # noqa: BLE001
        kq = "%s: %s" % (type(e).__name__, e)
    check("trang number=None -> KhongDoiChieu", kq == "KhongDoiChieu", kq)

    # A9 ky rong hop le: totalPages 0, content []
    d = os.path.join(t, "rong")
    ghi(d, "p0.json.gz", "2026-08", trang([], 0, 0))
    try:
        rows, _ = dk.doc_api([d], "2026-08")
        kq = "rows=%d" % len(rows)
    except dk.KhongDoiChieu as e:
        kq = "KhongDoiChieu: %s" % e
    check("[nhe] ky rong totalPages=0 -> 0 dong (khong phai 'thieu trang')", kq == "rows=0", kq)

    # A10 tron nha may: thu muc moi hon la DJVN1 cung thang -> khong duoc dung cho TMS
    d = os.path.join(t, "tron")
    ghi(os.path.join(d, "tms"), "a.json.gz", "2026-08", [nhan("T", "LT", grToWH=1.0)], fac="FAC01",
        luc="2026-10-01T10:00:00Z")
    ghi(os.path.join(d, "djvn"), "b.json.gz", "2026-08", [nhan("D", "LD", grToWH=9.0)], fac="DJVN1",
        luc="2026-10-01T11:00:00Z")
    try:
        rows, nguon = dk.doc_api([d], "2026-08")
        kq = [r["labelNo"] for r in rows]
    except dk.KhongDoiChieu as e:
        kq = "KhongDoiChieu: %s" % e
    check("snapshot DJVN1 moi hon KHONG duoc dung khi doi chieu TMS", kq == ["LT"] or str(kq).startswith("Khong"),
          "doc_api tra %s" % kq)

    # A11 hai lan chup tron trong mot thu muc (trang 0 ngay 1, trang 1 ngay 2)
    d = os.path.join(t, "hai_lan")
    ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 2), luc="2026-09-01T10:00:00Z")
    ghi(d, "p1.json.gz", "2026-08", trang([nhan("A", "L2")], 1, 2), page=1, luc="2026-09-02T10:00:00Z")
    try:
        dk.doc_api([d], "2026-08")
        kq = "chap nhan"
    except dk.KhongDoiChieu:
        kq = "KhongDoiChieu"
    check("[nhe] trang cua hai lan chup cach 24h trong cung thu muc -> khong tron", kq == "KhongDoiChieu", kq)

    # A12 status != 200 / thang khac bi bo qua
    d = os.path.join(t, "loi")
    ghi(d, "p0.json.gz", "2026-08", [nhan("A", "L1")], status=500)
    try:
        dk.doc_api([d], "2026-08")
        ok = False
    except dk.KhongDoiChieu:
        ok = True
    check("chi co snapshot loi 500 -> KhongDoiChieu", ok)

    # ======================================================================== B: DB that, CHI DOC
    if "--db" in sys.argv:
        out = []
        d = os.path.join(t, "db")
        ghi(d, "x.json.gz", "2099-01", [nhan("A", "L1")])
        rc = dk.run("2099-01", [d], out=out.append)
        check("ky khong co trong dim_period -> ma 2", rc == dk.EXIT_CANT and "dim_period" in out[-1], out[-1:])

        out = []
        ghi(d, "y.json.gz", "2026-13", [nhan("A", "L1")])
        rc = dk.run("2026-13", [d], out=out.append)
        check("thang 13 -> ma 2, khong traceback", rc == dk.EXIT_CANT, out[-1:])

        # Ky dau tien 2022-10 (khong co ton 2022-09): ton dau = 0 am tham — chi ghi nhan
        # DJVN qua run(folder=) voi API gia rong -> phai chay het, khong traceback, ra LECH (1)
        out = []
        ghi(d, "z.json.gz", "2026-08", [], fac="DJVN1")
        try:
            rc = dk.run("2026-08", [d], folder="DJVN", out=out.append, chi_tiet=False)
            kq = rc
        except Exception as e:  # noqa: BLE001
            kq = "%s: %s" % (type(e).__name__, e)
        check("DJVN 2026-08 voi API rong -> chay het, ma 1", kq == dk.EXIT_DIFF,
              "%s %s" % (kq, [x for x in out if x.startswith(("kho:", "KET"))]))
        print("   ", [x for x in out if x.startswith(("kho:", "== ", "KET"))])

        # Bien ky: dong dung moc end cua 2026-07 phai thuoc 2026-08, khong thuoc ca hai
        s7 = dk.sql_dong("FAC01", "2026-06-30 09:11:01.144806", "2026-07-31 09:03:54.194406")
        s8 = dk.sql_dong("FAC01", "2026-07-31 09:03:54.194406", "2026-08-30 07:44:39.183638")
        check("ky [start, end): 07 dung '<' end, 08 dung '>=' start cung moc",
              "process_time < '2026-07-31 09:03:54.194406'" in s7
              and "process_time >= '2026-07-31 09:03:54.194406'" in s8)
        # Tong so dong raw 07 + 08 = so dong trong [start07, end08) (khong roi, khong trung)
        r = dk._sql("raw_tms_20260930", "SELECT count(*) FILTER (WHERE process_time >= '2026-06-30 09:11:01.144806' "
                    "AND process_time < '2026-08-30 07:44:39.183638') FROM t_stock_movement_adjustment_history "
                    "WHERE i_factory_code = 'FAC01'")
        n78 = int(r[0])
        c7 = sum(int(x.split("|")[4]) for x in dk._sql("raw_tms_20260930", s7))
        c8 = sum(int(x.split("|")[4]) for x in dk._sql("raw_tms_20260930", s8))
        check("dong 07 + dong 08 = dong ca hai ky (khong roi/trung o moc)", c7 + c8 == n78, (c7, c8, n78))
finally:
    shutil.rmtree(t, ignore_errors=True)

# Dong ket theo mau run_all doc duoc ("DAT|HONG — n loi"); "a/b dung" khong khop regex nao
print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
