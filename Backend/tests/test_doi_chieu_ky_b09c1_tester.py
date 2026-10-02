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
           # factoryPks that cua tung nha may (snapshot 18/09-28/09: FAC01-6, DJVN1-13) — doc_api chi nhan bo day du
           "params": [["factoryCode", fac], ["factoryPks", {"FAC01": "FAC01-6", "DJVN1": "DJVN1-13"}.get(fac, fac + "-6")],
                      ["month", month], ["page", str(page)],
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


# ============================================================================ C (vong 2): pha cac cho vua sua
def thu(fn):
    """('ok', ket qua) | ('KhongDoiChieu', loi) | ('EXC', loi khac)."""
    try:
        return "ok", fn()
    except dk.KhongDoiChieu as e:
        return "KhongDoiChieu", str(e)
    except Exception as e:  # noqa: BLE001
        return "EXC", "%s: %s" % (type(e).__name__, e)


def nhans(kq):
    return [r["labelNo"] for r in kq[1][0]] if kq[0] == "ok" else kq


t2 = tempfile.mkdtemp(prefix="test_b09c1_tester_v2.")
try:
    # C1 factoryCode viet thuong / co hau to: khong duoc coi la FAC01 (ke ca moi hon)
    for ten, fac in (("thuong", "fac01"), ("prod", "FAC01_PROD"), ("cach", " FAC01")):
        d = os.path.join(t2, "c1_" + ten)
        ghi(os.path.join(d, "cu"), "a.json.gz", "2026-08", [nhan("T", "L_DUNG")], luc="2026-09-01T10:00:00Z")
        ghi(os.path.join(d, "moi"), "b.json.gz", "2026-08", [nhan("T", "L_LA")], fac=fac, luc="2026-09-05T10:00:00Z")
        kq = thu(lambda: dk.doc_api([d], "2026-08"))
        check("C1 factoryCode %r moi hon bi bo, dung ban FAC01" % fac, nhans(kq) == ["L_DUNG"], kq)
        kq = thu(lambda: dk.doc_api([os.path.join(d, "moi")], "2026-08"))
        check("C1 chi co factoryCode %r -> KhongDoiChieu" % fac, kq[0] == "KhongDoiChieu", kq)

    # C2 nha_may DJVN1: thu muc chung -> chi lay DJVN1, ke ca khi FAC01 moi hon
    d = os.path.join(t2, "c2")
    ghi(os.path.join(d, "dj"), "a.json.gz", "2026-08", [nhan("D", "L_DJ")], fac="DJVN1", luc="2026-09-01T10:00:00Z")
    ghi(os.path.join(d, "tms"), "b.json.gz", "2026-08", [nhan("T", "L_TMS")], luc="2026-09-05T10:00:00Z")
    check("C2 nha_may=DJVN1 bo FAC01 moi hon", nhans(thu(lambda: dk.doc_api([d], "2026-08", "DJVN1"))) == ["L_DJ"])
    check("C2 nha_may=FAC01 bo DJVN1", nhans(thu(lambda: dk.doc_api([d], "2026-08", "FAC01"))) == ["L_TMS"])

    # C3 hai trang cach dung CAPTURE_GAP (60 phut) -> cung lan chup (nhu check_api: '>'); +1 giay -> tach
    d = os.path.join(t2, "c3_dung")
    ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 2), luc="2026-09-01T10:00:00Z")
    ghi(d, "p1.json.gz", "2026-08", trang([nhan("A", "L2")], 1, 2), page=1, luc="2026-09-01T11:00:00Z")
    check("C3 cach dung 60 phut -> mot lan chup, 2 dong", nhans(thu(lambda: dk.doc_api([d], "2026-08")))
          == ["L1", "L2"])
    d = os.path.join(t2, "c3_qua")
    ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 2), luc="2026-09-01T10:00:00Z")
    ghi(d, "p1.json.gz", "2026-08", trang([nhan("A", "L2")], 1, 2), page=1, luc="2026-09-01T11:00:01Z")
    kq = thu(lambda: dk.doc_api([d], "2026-08"))
    check("C3 cach 60 phut 1 giay -> hai lan chup thieu trang -> KhongDoiChieu", kq[0] == "KhongDoiChieu", kq)
    # Lan chup vat qua 0 gio UTC khong bi xe doi
    d = os.path.join(t2, "c3_nua_dem")
    ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 2), luc="2026-08-31T23:59:50Z")
    ghi(d, "p1.json.gz", "2026-08", trang([nhan("A", "L2")], 1, 2), page=1, luc="2026-09-01T00:00:05Z")
    check("C3 lan chup vat qua 0 gio UTC 31/08->01/09 -> mot lan", nhans(thu(lambda: dk.doc_api([d], "2026-08")))
          == ["L1", "L2"])

    # C4 lan cu du trang + lan moi du trang, CUNG thu muc -> phai chon lan moi
    d = os.path.join(t2, "c4")
    ghi(d, "a0.json.gz", "2026-08", trang([nhan("A", "CU0")], 0, 2), luc="2026-09-01T10:00:00Z")
    ghi(d, "a1.json.gz", "2026-08", trang([nhan("A", "CU1")], 1, 2), page=1, luc="2026-09-01T10:00:05Z")
    ghi(d, "b0.json.gz", "2026-08", trang([nhan("A", "MOI0")], 0, 2), luc="2026-09-02T10:00:00Z")
    ghi(d, "b1.json.gz", "2026-08", trang([nhan("A", "MOI1")], 1, 2), page=1, luc="2026-09-02T10:00:05Z")
    check("C4 hai lan du trang cung thu muc -> lan moi", nhans(thu(lambda: dk.doc_api([d], "2026-08")))
          == ["MOI0", "MOI1"])
    # Thu tu ten file nguoc thoi gian (ten file la hash) khong duoc anh huong
    d = os.path.join(t2, "c4_nguoc")
    ghi(d, "z0.json.gz", "2026-08", trang([nhan("A", "CU0")], 0, 1), luc="2026-09-01T10:00:00Z")
    ghi(d, "a0.json.gz", "2026-08", trang([nhan("A", "MOI0")], 0, 1), luc="2026-09-02T10:00:00Z")
    check("C4 ten file nguoc thoi gian -> van lan moi", nhans(thu(lambda: dk.doc_api([d], "2026-08"))) == ["MOI0"])
    # Hai thu muc, thu muc ten sau chua lan cu hon
    d = os.path.join(t2, "c4_hai_tm")
    ghi(os.path.join(d, "a_moi"), "x.json.gz", "2026-08", [nhan("A", "MOI")], luc="2026-09-02T10:00:00Z")
    ghi(os.path.join(d, "z_cu"), "x.json.gz", "2026-08", [nhan("A", "CU")], luc="2026-09-01T10:00:00Z")
    check("C4 hai thu muc -> lan moi theo recorded_at, khong theo ten", nhans(thu(lambda: dk.doc_api([d], "2026-08")))
          == ["MOI"])

    # C5 lan moi THIEU trang, lan cu du -> lay lan cu va noi ro da bo lan moi
    d = os.path.join(t2, "c5")
    ghi(d, "a0.json.gz", "2026-08", trang([nhan("A", "CU0")], 0, 1), luc="2026-09-01T10:00:00Z")
    ghi(d, "b0.json.gz", "2026-08", trang([nhan("A", "MOI0")], 0, 3), luc="2026-09-02T10:00:00Z")
    kq = thu(lambda: dk.doc_api([d], "2026-08"))
    check("C5 lan moi thieu trang -> lan cu, nguon ghi 'bo lan chup moi hon'", kq[0] == "ok"
          and nhans(kq) == ["CU0"] and "bo lan chup moi hon" in kq[1][1], kq)

    # C6 cung trang chup hai lan trong mot lan (chay lai trang 0): KHONG duoc dem dong hai lan
    d = os.path.join(t2, "c6")
    ghi(d, "p0a.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 2), luc="2026-09-01T10:00:00Z")
    ghi(d, "p0b.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 2), luc="2026-09-01T10:00:10Z")
    ghi(d, "p1.json.gz", "2026-08", trang([nhan("A", "L2")], 1, 2), page=1, luc="2026-09-01T10:00:20Z")
    kq = thu(lambda: dk.doc_api([d], "2026-08"))
    check("C6 trang 0 chup lai trong mot lan -> khong nhan doi dong (ok 2 dong hoac KhongDoiChieu)",
          kq[0] == "KhongDoiChieu" or nhans(kq) == ["L1", "L2"], kq)

    # C7 number / totalPages la: bool, am, float, chuoi -> KhongDoiChieu, khong traceback
    for ten, so, tong in (("bool", 0, True), ("am", -1, 1), ("float", 0, 1.0), ("chuoi", "0", 1),
                          ("tong_am", 0, -1)):
        d = os.path.join(t2, "c7_" + ten)
        ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1")], so, tong))
        kq = thu(lambda: dk.doc_api([d], "2026-08"))
        check("C7 number=%r totalPages=%r -> KhongDoiChieu" % (so, tong), kq[0] == "KhongDoiChieu", kq)
    # page la / size la voi data danh sach
    d = os.path.join(t2, "c7_page")
    ghi(d, "p0.json.gz", "2026-08", [nhan("A", "L1")], page="abc")
    kq = thu(lambda: dk.doc_api([d], "2026-08"))
    check("C7 page='abc' (data danh sach) -> KhongDoiChieu", kq[0] == "KhongDoiChieu", kq)
    d = os.path.join(t2, "c7_size")
    ghi(d, "p0.json.gz", "2026-08", [nhan("A", "L1")], size="tat-ca")
    check("C7 size khong phai so -> van doc, khong traceback", nhans(thu(lambda: dk.doc_api([d], "2026-08")))
          == ["L1"])
    # recorded_at thieu o mot trang -> lan chup rieng -> KhongDoiChieu, khong tron
    d = os.path.join(t2, "c7_luc")
    ghi(d, "p0.json.gz", "2026-08", trang([nhan("A", "L1")], 0, 2), luc="")
    ghi(d, "p1.json.gz", "2026-08", trang([nhan("A", "L2")], 1, 2), page=1, luc="2026-09-01T10:00:00Z")
    kq = thu(lambda: dk.doc_api([d], "2026-08"))
    check("C7 recorded_at rong o trang 0 -> KhongDoiChieu (khong tron)", kq[0] == "KhongDoiChieu", kq)
    # danh sach duong dan rong
    kq = thu(lambda: dk.doc_api([], "2026-08"))
    check("C7 khong co duong dan snapshot -> KhongDoiChieu", kq[0] == "KhongDoiChieu", kq)

    # C9 snapshot cung thang + factoryCode nhung co THAM SO LOC THEM (materialCode) hoac factoryPks khac, moi hon:
    # la tap con / pham vi khac cua bao cao -> khong duoc dung am tham thay ban day du (cung loai loi tron nha may)
    for ten, them in (("loc_vat_tu", [["materialCode", "V1"]]), ("pks_khac", None)):
        d = os.path.join(t2, "c9_" + ten)
        ghi(os.path.join(d, "du"), "a.json.gz", "2026-08", [nhan("V%d" % i, "L%d" % i) for i in range(5)],
            luc="2026-09-18T02:00:00Z")
        ghi(os.path.join(d, "loc"), "b.json.gz", "2026-08", [nhan("V1", "L1")], luc="2026-09-28T02:00:00Z")
        f = os.path.join(d, "loc", "b.json.gz")
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            rec = json.load(fh)
        if them:
            rec["params"] = rec["params"][:3] + them + rec["params"][3:]
        else:
            rec["params"][1] = ["factoryPks", "FAC01-7"]
        with gzip.open(f, "wt", encoding="utf-8") as fh:
            json.dump(rec, fh)
        kq = thu(lambda: dk.doc_api([d], "2026-08"))
        check("C9 snapshot %s moi hon -> khong dung am tham (5 dong ban day du hoac KhongDoiChieu)" % ten,
              kq[0] == "KhongDoiChieu" or nhans(kq) == ["L%d" % i for i in range(5)],
              kq if kq[0] != "ok" else (nhans(kq), kq[1][1]))

    # C8 CLI --chup --env-mes --nha-may DJVN qua MES gia: token lay tu file env, khong lo ra stdout / file chup
    import contextlib
    import httpx
    from app.dw import job_dem
    TOK = "tokBiMat_9f8e7d6c5b4a3"
    envf = os.path.join(t2, "mes.env")
    with open(envf, "w", encoding="utf-8") as fh:
        fh.write("MES_FACTORY_BASE_URLS='" + json.dumps({"TMS": "http://mes-gia-tms:9", "DJVN": "http://mes-gia-dj:9"})
                 + "'\n")
        fh.write("EXTERNAL_API_TOKEN=%s\n" % TOK)
    nhan_duoc = []

    def mes_gia(req):
        nhan_duoc.append((str(req.url), req.headers.get("authorization")))
        if "2026-07" in str(req.url):  # thang thu hai: 401 doi lai token trong than loi
            return httpx.Response(401, text="Unauthorized: token %s het han" % TOK)
        return httpx.Response(200, json={"data": [nhan("D", "LD", grToWH=1.0)]})

    chay = []
    goc_client, goc_mkdtemp, goc_run = httpx.Client, dk.tempfile.mkdtemp, dk.run
    # Chan an toan: neu --env-mes bi bo qua (hoi quy), KHONG duoc doc .env.docker that cua checkout chinh
    goc_env_md = job_dem.DEFAULT_MES_ENV
    job_dem.DEFAULT_MES_ENV = os.path.join(t2, "mac_dinh_khong_co.env")
    giu_env = {k: os.environ.pop(k) for k in list(os.environ) if k in job_dem.MES_KEYS or k == "MES_API_TOKEN"}
    try:
        httpx.Client = lambda *a, **k: goc_client(transport=httpx.MockTransport(mes_gia))
        dk.tempfile.mkdtemp = lambda prefix="tmp", dir=None, **k: goc_mkdtemp(prefix=prefix, dir=t2)
        dk.run = lambda thang, snaps, raw=None, folder="TMS", **k: (chay.append((thang, folder, list(snaps))), 0)[1]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = thu(lambda: dk.main(["--chup", "2026-08", "2026-07", "--env-mes", envf, "--nha-may", "DJVN"]))
        log = buf.getvalue()
    finally:
        httpx.Client, dk.tempfile.mkdtemp, dk.run = goc_client, goc_mkdtemp, goc_run
        os.environ.update(giu_env)
    check("C8 --env-mes duoc dung: MES nhan Authorization = Bearer <token file>",
          bool(nhan_duoc) and nhan_duoc[0][1] == "Bearer " + TOK, nhan_duoc[:1])
    check("C8 --nha-may DJVN -> goi base DJVN, factoryCode=DJVN1", bool(nhan_duoc)
          and all(u.startswith("http://mes-gia-dj:9") and "factoryCode=DJVN1" in u for u, _ in nhan_duoc), nhan_duoc)
    check("C8 token KHONG lo ra stdout (ke ca than loi 401 doi lai token)", TOK not in log and rc[0] == "ok",
          (rc, log))
    lo = []
    for dd, _, ns in os.walk(t2):
        for nn in ns:
            if nn.endswith(".json.gz") and os.path.basename(dd).startswith("doi_chieu_ky."):
                with gzip.open(os.path.join(dd, nn), "rt", encoding="utf-8") as fh:
                    if TOK in fh.read():
                        lo.append(nn)
    check("C8 token KHONG nam trong file snapshot vua chup", not lo, lo)
    check("C8 run nhan folder DJVN cho thang da chup", [(a, b) for a, b, _ in chay][:1] == [("2026-08", "DJVN")],
          chay)
    # --env-mes tro file khong ton tai -> ma 2, khong traceback, khong goi MES
    nhan_duoc[:] = []
    giu_env = {k: os.environ.pop(k) for k in list(os.environ) if k in job_dem.MES_KEYS or k == "MES_API_TOKEN"}
    try:
        httpx.Client = lambda *a, **k: goc_client(transport=httpx.MockTransport(mes_gia))
        dk.tempfile.mkdtemp = lambda prefix="tmp", dir=None, **k: goc_mkdtemp(prefix=prefix, dir=t2)
        dk.run = lambda thang, snaps, raw=None, folder="TMS", **k: (chay.append((thang, folder, list(snaps))), 0)[1]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = thu(lambda: dk.main(["--chup", "2026-08", "--env-mes", os.path.join(t2, "khong_co.env")]))
    finally:
        httpx.Client, dk.tempfile.mkdtemp, dk.run = goc_client, goc_mkdtemp, goc_run
        job_dem.DEFAULT_MES_ENV = goc_env_md
        os.environ.update(giu_env)
    check("C8 --env-mes file khong co -> ma 2, khong goi MES", rc == ("ok", dk.EXIT_CANT) and not nhan_duoc,
          (rc, buf.getvalue()[-200:]))
finally:
    shutil.rmtree(t2, ignore_errors=True)

# ============================================================================ D (vong 3): pha bo loc tham so day du
def ghi_p(d, ten, params, data, luc="2026-09-20T02:00:00Z"):
    """Ghi snapshot voi danh sach params TU CHON (khong qua ghi())."""
    os.makedirs(d, exist_ok=True)
    rec = {"status": 200, "path": "/api/rest/v1" + dk.STOCK_PATH, "method": "GET", "params": params,
           "recorded_at": luc, "body": json.dumps({"data": data})}
    with gzip.open(os.path.join(d, ten), "wt", encoding="utf-8") as fh:
        json.dump(rec, fh)


def du(fac="FAC01", month="2026-08", pks=None):
    return [["factoryCode", fac], ["factoryPks", pks or {"FAC01": "FAC01-6", "DJVN1": "DJVN1-13"}[fac]],
            ["month", month], ["page", "0"], ["size", "500"]]


t3 = tempfile.mkdtemp(prefix="test_b09c1_tester_v3.")
try:
    # D1 factoryPks dang list / co khoang trang / nhieu gia tri: moi hon nhung KHONG duoc dung; ban day du cu duoc chon
    for ten, pks in (("list", ["FAC01-6"]), ("cach_truoc", " FAC01-6"), ("cach_sau", "FAC01-6 "),
                     ("hai_gia_tri", "FAC01-6,FAC01-7"), ("thuong", "fac01-6"), ("rong", "")):
        d = os.path.join(t3, "d1_" + ten)
        ghi_p(os.path.join(d, "du"), "a.json.gz", du(), [nhan("V1", "L_DU")], luc="2026-09-18T02:00:00Z")
        p = du()
        p[1] = ["factoryPks", pks]
        ghi_p(os.path.join(d, "la"), "b.json.gz", p, [nhan("V1", "L_LA")], luc="2026-09-28T02:00:00Z")
        kq = thu(lambda: dk.doc_api([d], "2026-08"))
        check("D1 factoryPks=%r moi hon -> bo, dung ban day du, nguon ghi 'bo 1'" % (pks,),
              kq[0] == "ok" and nhans(kq) == ["L_DU"] and "bo 1 ban ghi" in kq[1][1], kq)
        kq = thu(lambda: dk.doc_api([os.path.join(d, "la")], "2026-08"))
        check("D1 chi co factoryPks=%r -> KhongDoiChieu co dem 'bo 1'" % (pks,),
              kq[0] == "KhongDoiChieu" and "bo 1 ban ghi" in kq[1], kq)

    # D2 khoa lap: factoryPks hai lan (cung gia tri) / factoryCode hai lan (FAC01 roi DJVN1, dict giu cuoi)
    d = os.path.join(t3, "d2_pks_lap")
    p = du()
    p.insert(2, ["factoryPks", "FAC01-6"])
    ghi_p(d, "a.json.gz", p, [nhan("V1", "L1")])
    kq = thu(lambda: dk.doc_api([d], "2026-08"))
    check("D2 factoryPks lap hai lan -> KhongDoiChieu (khong nhan)", kq[0] == "KhongDoiChieu", kq)
    d = os.path.join(t3, "d2_fac_lap")
    p = du("DJVN1")
    p.insert(0, ["factoryCode", "FAC01"])
    ghi_p(d, "a.json.gz", p, [nhan("V1", "L1")])
    for nm in ("FAC01", "DJVN1"):
        kq = thu(lambda: dk.doc_api([d], "2026-08", nm))
        check("D2 factoryCode lap (FAC01, DJVN1) -> %s KhongDoiChieu" % nm, kq[0] == "KhongDoiChieu", kq)

    # D3 month '2026-8' (khong 0 dem): khong lan vao ky 2026-08; goi thang '2026-8' khong traceback
    d = os.path.join(t3, "d3")
    ghi_p(os.path.join(d, "dung"), "a.json.gz", du(), [nhan("V1", "L_0808")], luc="2026-09-18T02:00:00Z")
    ghi_p(os.path.join(d, "le"), "b.json.gz", du(month="2026-8"), [nhan("V1", "L_8")], luc="2026-09-28T02:00:00Z")
    check("D3 snapshot month='2026-8' moi hon khong lot vao 2026-08",
          nhans(thu(lambda: dk.doc_api([d], "2026-08"))) == ["L_0808"])
    kq = thu(lambda: dk.doc_api([os.path.join(d, "dung")], "2026-8"))
    check("D3 doc_api thang='2026-8' voi snapshot 2026-08 -> KhongDoiChieu", kq[0] == "KhongDoiChieu", kq)
    kq = thu(lambda: dk.doc_api([d], "2026-8"))
    check("D3 doc_api thang='2026-8' -> khong traceback", kq[0] in ("ok", "KhongDoiChieu"), kq)

    # D4 bo tham so dung nhung THU TU khac / page,size kieu so / pageNumber,pageSize -> van nhan
    d = os.path.join(t3, "d4_thu_tu")
    ghi_p(d, "a.json.gz", [["size", 500], ["month", "2026-08"], ["page", 0], ["factoryPks", "FAC01-6"],
                           ["factoryCode", "FAC01"]], [nhan("V1", "L1")])
    check("D4 tham so dao thu tu, page/size la so -> van nhan",
          nhans(thu(lambda: dk.doc_api([d], "2026-08"))) == ["L1"])
    d = os.path.join(t3, "d4_ten_trang")
    ghi_p(d, "a.json.gz", du()[:3] + [["pageNumber", "0"], ["pageSize", "500"]], [nhan("V1", "L1")])
    check("D4 pageNumber/pageSize thay page/size -> van nhan",
          nhans(thu(lambda: dk.doc_api([d], "2026-08"))) == ["L1"])
    d = os.path.join(t3, "d4_khong_trang")
    ghi_p(d, "a.json.gz", du()[:3], [nhan("V1", "L1")])
    check("D4 khong co page/size (recorder eval cu) -> van nhan",
          nhans(thu(lambda: dk.doc_api([d], "2026-08"))) == ["L1"])

    # D5 DJVN: ban 'DJVN1-6' cu (fixture vong 2, khong co that) moi hon ban DJVN1-13 -> chon DJVN1-13
    d = os.path.join(t3, "d5")
    ghi_p(os.path.join(d, "a"), "a.json.gz", du("DJVN1"), [nhan("D", "L_13")], luc="2026-09-18T02:00:00Z")
    ghi_p(os.path.join(d, "b"), "b.json.gz", du("DJVN1", pks="DJVN1-6"), [nhan("D", "L_6")],
          luc="2026-09-28T02:00:00Z")
    kq = thu(lambda: dk.doc_api([d], "2026-08", "DJVN1"))
    check("D5 DJVN: bo factoryPks DJVN1-6, chon DJVN1-13", kq[0] == "ok" and nhans(kq) == ["L_13"]
          and "bo 1 ban ghi" in kq[1][1], kq)
    # nha may khong co trong DEFAULT_PKS -> KhongDoiChieu, khong traceback
    kq = thu(lambda: dk.doc_api([d], "2026-08", "XYZ01"))
    check("D5 nha may la XYZ01 -> KhongDoiChieu", kq[0] == "KhongDoiChieu", kq)

    # D6 ban loc (materialCode) cung lan chup voi ban day du (cung thu muc, cach 1 phut): khong tron dong
    d = os.path.join(t3, "d6")
    ghi_p(d, "a.json.gz", du(), [nhan("V%d" % i, "L%d" % i) for i in range(3)], luc="2026-09-18T02:00:00Z")
    ghi_p(d, "b.json.gz", du()[:3] + [["materialCode", "V9"]] + du()[3:], [nhan("V9", "L9")],
          luc="2026-09-18T02:01:00Z")
    kq = thu(lambda: dk.doc_api([d], "2026-08"))
    check("D6 ban loc cung lan chup -> chi 3 dong ban day du", nhans(kq) == ["L0", "L1", "L2"], kq)

    # D7 --chup thang sai dang ('2026-8', '08/2026'): khong duoc ton luot MES (MES gia, dem so lan goi)
    import httpx
    goi = []

    def mes_gia(req):
        goi.append(str(req.url))
        return httpx.Response(200, json={"data": []})

    env = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-gia:9", "DJVN": "http://mes-gia-dj:9"}),
           "EXTERNAL_API_TOKEN": "tok"}
    with httpx.Client(transport=httpx.MockTransport(mes_gia)) as cl:
        buf = io.StringIO()
        kq = thu(lambda: dk.chup(["2026-8", "08/2026"], client=cl, env=env, goc=t3, out=buf.write))
    check("D7 --chup thang sai dang khong goi MES (khong ton quota)", not goi, (goi, kq))
    goi[:] = []
    with httpx.Client(transport=httpx.MockTransport(mes_gia)) as cl:
        kq = thu(lambda: dk.chup(["2026-08"], client=cl, env=env, goc=t3, out=buf.write))
    check("D7 doi chung: thang dung dang 2026-08 goi MES dung 1 lan (ca tren khong rong)", len(goi) == 1,
          (goi, kq))
finally:
    shutil.rmtree(t3, ignore_errors=True)



# ============================================================================ D (B09c1b): pha kiem dang thang
t4 = tempfile.mkdtemp(prefix="test_b09c1_tester_v4.")
try:
    import httpx
    from app.dw import chup_api
    goi4 = []

    def mes_gia4(req):
        goi4.append(str(req.url))
        return httpx.Response(200, json={"data": []})

    env4 = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-gia:9", "DJVN": "http://mes-gia-dj:9"}),
            "EXTERNAL_API_TOKEN": "tok"}

    def chup_dem(thangs):
        goi4[:] = []
        with httpx.Client(transport=httpx.MockTransport(mes_gia4)) as cl:
            kq = thu(lambda: dk.chup(thangs, client=cl, env=env4, goc=t4, out=lambda s: None))
        return len(goi4), kq

    # D1 cac dang sai: khoang trang, full-width, ngay day du, gach ngang khac, chu so Unicode khac ASCII
    for ten, th in [("khoang trang cuoi", "2026-08 "), ("khoang trang dau", " 2026-08"), ("\\r cuoi", "2026-08\r"),
                    ("full-width ca chuoi", "２０２６-０８"),
                    ("full-width nam, thang ASCII", "２０２６-08"),
                    ("chu so A-rap nam", "٢٠٢٦-08"),
                    ("chu so Devanagari nam", "२०२६-08"),
                    ("ngay day du", "2026-08-01"), ("en dash", "2026–08"), ("chuoi rong", "")]:
        so, kq = chup_dem([th])
        check("D1 chup %s %r -> 0 luot MES, d None" % (ten, th), so == 0 and kq[0] == "ok" and kq[1][0] is None,
              (so, kq))

    # D2 chuoi thay vi list: lap theo ky tu -> phai bi chan, khong goi MES
    so, kq = chup_dem("2026-08")
    check("D2 chup('2026-08') (chuoi, khong phai list) -> 0 luot", so == 0, (so, kq))

    # D3 nam 0000 / thang ranh gioi: ghi nhan hanh vi (0000-01 khong co ky that; 2026-12/2027-01 phai qua)
    so, kq = chup_dem(["2026-12", "2027-01"])
    check("D3 ranh gioi 2026-12 + 2027-01 dung dang -> 2 luot", so == 2, (so, kq))
    so, kq = chup_dem(["2026-08", "2026-8"])
    check("D3b mot thang sai trong danh sach -> 0 luot (khong goi thang dung truoc)", so == 0, (so, kq))

    # D4 main: thang sai + --env-mes khong ton tai -> ma 2, chup/httpx khong duoc goi
    goc_chup, goc_client, goc_raw, goc_doc = dk.chup, httpx.Client, dk.raw_db, dk.doc_api
    bi_goi = []

    def ghi_goi(ten):
        def f(*a, **k):
            bi_goi.append(ten)
            raise RuntimeError("khong duoc goi " + ten)
        return f

    dk.chup, httpx.Client, dk.raw_db, dk.doc_api = ghi_goi("chup"), ghi_goi("httpx"), ghi_goi("raw_db"), ghi_goi("doc_api")
    try:
        def main_kq(argv):
            bi_goi[:] = []
            buf = io.StringIO()
            goc_out, sys.stdout = sys.stdout, buf
            try:
                rc = thu(lambda: dk.main(argv))
            finally:
                sys.stdout = goc_out
            return rc, list(bi_goi), buf.getvalue()

        khong_env = os.path.join(t4, "khong_co.env")
        for argv in (["--chup", "2026-08 ", "--env-mes", khong_env],
                     ["--env-mes", khong_env, "--chup", "2026-08-01"],
                     ["--chup", "0000-1", "--env-mes", khong_env, "--nha-may", "DJVN"],
                     ["--chup", "2026-08", "--thang", "2026-8", "--env-mes", khong_env],
                     ["--thang", "２０２６-08", "--snap", t4],
                     ["--thang", "٢٠٢٦-08", "--chup", "2026-08", "--env-mes", khong_env]):
            rc, g, txt = main_kq(argv)
            check("D4 main %r -> ma 2, khong goi chup/MES/DB" % (argv,), rc == ("ok", dk.EXIT_CANT) and not g,
                  (rc, g, txt[-200:]))

        # D5 run() truc tiep: khong duoc cham doc_api / raw_db khi thang sai
        for th in ("2026-08 ", "2026-08-01", None, 202608, "２０２６-08", "٢٠٢٦-08"):
            bi_goi[:] = []
            o = []
            rc = thu(lambda: dk.run(th, [t4], out=o.append))
            check("D5 run(%r) -> ma 2, khong doc snapshot/DB" % (th,), rc == ("ok", dk.EXIT_CANT) and not bi_goi,
                  (rc, bi_goi, o[-1:]))
    finally:
        dk.chup, httpx.Client, dk.raw_db, dk.doc_api = goc_chup, goc_client, goc_raw, goc_doc
finally:
    shutil.rmtree(t4, ignore_errors=True)

# Dong ket theo mau run_all doc duoc ("DAT|HONG — n loi"); "a/b dung" khong khop regex nao
print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
