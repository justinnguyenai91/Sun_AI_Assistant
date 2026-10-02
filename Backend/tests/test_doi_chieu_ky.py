# -*- coding: utf-8 -*-
"""B09c1 — doi_chieu_ky: anh xa ma D026 -> cot /stock-closing-report theo vat tu. Du lieu GIA, khong DB, khong MES.

(1) Dau: xuat raw am -> cot xuat API duong; CANCEL G/I (+) giam giToLine, CANCEL RETURN (-) giam exceptGR, CANCEL
    G/R (-) giam grToWH; CANCEL RETURN duong (TMS 2024-07) van cong vao exceptGR.
(2) STOCK MOVE: dong + vao exceptGR, dong - vao exceptGI (ca hai duong), dong 0 khong doi gi.
(3) ADJUST tach theo dau; DELETED bi bo (mac dinh) — tinh ca DELETED thi lech; SPLIT/MERGE/BLOCK khong vao cot nao;
    B09c2a: D026014 PM ALLOCATION (chu SP 02/10: bo) khong vao cot nao, khong la ma la; ma la that (D026099) vao
    danh sach `ngoai`, khong doan cot.
(4) Ton: monthStartQty = chot ky truoc, currentQty = cong thuc, closingQty = chot ky nay, gap = chot - tinh.
(5) Gop vat tu tu nhieu nhan API; dung sai max(0,2%|API|, 1e-6) dung bien; vat tu 0/0 khong dem; ty le theo ma.
(6) doc_api: chon lan chup moi nhat, thieu trang -> KhongDoiChieu, danh sach = size -> canh bao cat.
(7) SQL: ky BAT BUOC loc closing_type = 'INVENTORY', cat [start, end), giao dich READ ONLY.
(8) chup: tran cung 4 luot (httpx.MockTransport), ghi vao mkdtemp duoi `goc`, token khong ra output.

Thu muc tam mkdtemp (xoa qua dung bien do). Chay: python tests/test_doi_chieu_ky.py (tu thu muc Backend).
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

import httpx  # noqa: E402

from app.dw import doi_chieu_ky as dk  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def dong(vt, ma, q, deleted=False, so=1):
    return (vt, ma, dk.dau_cua(q), deleted, so, q)


# ============================================================================ (1) dau + CANCEL
kho, ngoai, cham = dk.ap_anh_xa([
    dong("A", "D026001", 100.0), dong("A", "D026010", -10.0),     # G/R 100, huy 10 -> grToWH 90
    dong("A", "D026002", -60.0), dong("A", "D026011", 5.0),       # G/I 60, huy 5 -> giToLine 55
    dong("A", "D026012", 8.0), dong("A", "D026013", -3.0),        # RETURN 8, huy 3 -> exceptGR 5
    dong("A", "D026008", 2.0),                                    # GR w/t PO -> exceptGR (khong vao grToWH)
    dong("A", "D026007", -4.0),                                   # GI w/t PO -> exceptGI 4
])
a = kho["A"]
check("grToWH = G/R + CANCEL G/R am", a["grToWH"] == 90.0)
check("giToLine duong = -(G/I + CANCEL G/I)", a["giToLine"] == 55.0)
check("exceptGR = RETURN + CANCEL RETURN + GR w/t PO", a["exceptGR"] == 7.0)
check("exceptGI duong", a["exceptGI"] == 4.0)
check("khong ma nao ngoai anh xa", not ngoai)
kho, _, _ = dk.ap_anh_xa([dong("B", "D026012", 10.0), dong("B", "D026013", 6.0)])
check("CANCEL RETURN duong (TMS 2024-07) van cong exceptGR", kho["B"]["exceptGR"] == 16.0)

# ============================================================================ (2) STOCK MOVE +/-
kho, _, cham = dk.ap_anh_xa([dong("S", "D026009", 7.0), dong("S", "D026009", -7.0),
                             dong("S", "D026009", 0.0, so=40)])
s = kho["S"]
check("STOCK MOVE + -> exceptGR", s["exceptGR"] == 7.0)
check("STOCK MOVE - -> exceptGI (duong)", s["exceptGI"] == 7.0)
check("STOCK MOVE khong cham cot khac", s["grToWH"] == 0 and s["giToLine"] == 0 and s["adjustDecrease"] == 0)
kho0, _, cham0 = dk.ap_anh_xa([dong("Z", "D026009", 0.0, so=439)])
check("STOCK MOVE cung kho (0) khong tinh la vat tu cham, khong tao so", "D026009" not in cham0
      and "Z" not in kho0)

# ============================================================================ (3) ADJUST, DELETED, ma bo qua / la
rows = [dong("J", "D026006", 3.0), dong("J", "D026006", -2.0), dong("J", "D026006", -500.0, deleted=True),
        dong("J", "D026006", 900.0, deleted=True)]
kho, _, _ = dk.ap_anh_xa(rows)
check("ADJUST + -> adjustIncrease, - -> adjustDecrease duong", kho["J"]["adjustIncrease"] == 3.0
      and kho["J"]["adjustDecrease"] == 2.0)
kho_d, _, _ = dk.ap_anh_xa(rows, bo_deleted=False)
check("tinh ca DELETED thi ra so khac (TMS 05: lech 238 o)", kho_d["J"]["adjustDecrease"] == 502.0
      and kho_d["J"]["adjustIncrease"] == 903.0)
kho, ngoai, cham = dk.ap_anh_xa([dong("K", "D026003", 10.0), dong("K2", "D026003", -10.0),
                                 dong("K", "D026004", 3.0), dong("K", "D026004", -3.0),
                                 dong("K", "D026005", 0.0, so=99), dong("K", "D026014", -5.0, so=2),
                                 dong("K", "D026099", 7.0, so=3)])
check("SPLIT / MERGE / BLOCK khong tao vat tu nao", not kho)
check("SPLIT / MERGE van ghi vat tu cham (de chung minh bang cot nhap/xuat)", cham.get("D026003") == {"K", "K2"}
      and cham.get("D026004") == {"K"} and "D026005" not in cham)
check("ma la D026099 vao ngoai voi so dong / tong; D026014 khong (BO_QUA)", ngoai == {"D026099": [3, 7.0]})
check("B09c2a: D026014 trong BO_QUA (chu SP 02/10 bo), khong cot nao, khong tao vat tu",
      dk.BO_QUA.get("D026014") == "PM ALLOCATION" and "D026014" not in dk.ANH_XA and not kho)
check("ANH_XA va BO_QUA khong chung ma", not set(dk.ANH_XA) & set(dk.BO_QUA))
check("moi ma D026001..D026014 deu duoc xep (B09c2a: ca D026014)", set(dk.ANH_XA) | set(dk.BO_QUA)
      == {"D0260%02d" % i for i in range(1, 15)})

# ============================================================================ (4) ton
kho, _, _ = dk.ap_anh_xa([dong("A", "D026001", 50.0), dong("A", "D026002", -20.0)])
dk.them_ton(kho, {"A": 100.0, "C": 7.0}, {"A": 130.0, "C": 0.0, "D": 42.0})
check("monthStartQty tu chot ky truoc", kho["A"]["monthStartQty"] == 100.0 and kho["C"]["monthStartQty"] == 7.0)
check("currentQty = dau + nhap - xuat", kho["A"]["currentQty"] == 130.0 and kho["C"]["currentQty"] == 7.0)
check("closingQty = ton chot ky nay, gap = chot - tinh", kho["C"]["closingQty"] == 0.0 and kho["C"]["gap"] == -7.0
      and kho["D"]["closingQty"] == 42.0 and kho["D"]["gap"] == 42.0)
kho2, _, _ = dk.ap_anh_xa([dong("A", "D026001", 5.0)])
dk.them_ton(kho2, {"A": 1.0})
check("khong co ton chot -> closingQty = cong thuc", kho2["A"]["closingQty"] == 6.0 and kho2["A"]["gap"] == 0.0)


# ============================================================================ (5) gop vat tu, dung sai, ty le
def nhan(vt, label, **cols):
    r = {"labelNo": label, "material": {"code": vt}}
    r.update({c: cols.get(c, 0.0) for c in dk.COLS_API})
    return r


api = dk.api_theo_vat_tu([nhan("A", "L1", grToWH=40.0), nhan("A", "L2", grToWH=50.0, giToLine=None),
                          nhan("B", "L3", giToLine=1000.0)])
check("gop 2 nhan cung vat tu", api["A"]["grToWH"] == 90.0 and len(api) == 2)
check("None = 0", api["A"]["giToLine"] == 0.0)
try:
    dk.api_theo_vat_tu([nhan("A", "L1", grToWH="abc")])
    hong = False
except dk.KhongDoiChieu as e:
    hong = "L1" in str(e) and "grToWH" in str(e)
check("so API hong -> KhongDoiChieu kem nhan + cot", hong)
check("dung sai bien 0,2%", dk.khop(1002.0, 1000.0) and not dk.khop(1002.01, 1000.0))
check("dung sai tuyet doi 1e-6 khi API = 0", dk.khop(5e-7, 0.0) and not dk.khop(2e-6, 0.0))
check("NaN khong bao gio khop", not dk.khop(float("nan"), 1.0))
kho = {"A": dict({c: 0.0 for c in dk.COLS_API}, grToWH=90.0), "B": dict({c: 0.0 for c in dk.COLS_API},
                                                                       giToLine=1001.5),
       "C": dict({c: 0.0 for c in dk.COLS_API}, grToWH=3.0, gap=1e-10)}
ss = dk.so_sanh(api, kho)
check("grToWH: A khop, C chi o kho -> lech", ss["grToWH"][:2] == (1, 2) and ss["grToWH"][2] == [("C", 3.0, 0.0)])
check("giToLine 1001,5 / 1000 trong dung sai", ss["giToLine"][:2] == (1, 1))
check("vat tu 0/0 va du so float khong dem", ss["adjustIncrease"][1] == 0 and ss["gap"][1] == 0)
tl = dk.ty_le_theo_ma(api, kho, {"D026001": {"A", "C"}, "D026002": {"B"}, "D026003": {"A"}})
check("ty le theo ma: D026001 1/2, D026002 1/1", tl["D026001"] == (1, 2) and tl["D026002"] == (1, 1))
check("ma BO_QUA chung minh qua moi cot nhap/xuat", tl["D026003"] == (1, 1) and tl["D026004"] == (0, 0))
check("pct", dk.pct(1, 2) == "50.0%" and dk.pct(0, 0) == "-")

t = tempfile.mkdtemp(prefix="test_doi_chieu_ky.")
try:
    # ======================================================================== (6) doc_api
    def ghi(d, ten, month, data, luc, page=0, size=500, path="/api/rest/v1/stock-closing-report/search", fac="FAC01"):
        os.makedirs(d, exist_ok=True)
        rec = {"status": 200, "path": path, "method": "GET", "recorded_at": luc,
               "params": [["factoryCode", fac], ["factoryPks", {"FAC01": "FAC01-6", "DJVN1": "DJVN1-13"}.get(fac, fac)],
                          ["month", month], ["page", str(page)], ["size", str(size)]],
               "body": json.dumps({"data": data})}
        with gzip.open(os.path.join(d, ten + ".json.gz"), "wt", encoding="utf-8") as f:
            json.dump(rec, f)

    cu, moi = os.path.join(t, "cu"), os.path.join(t, "moi")
    ghi(cu, "a", "2026-08", [nhan("A", "L1", grToWH=1.0)], "2026-09-18T02:00:00Z")
    ghi(moi, "a", "2026-08", [nhan("A", "L1", grToWH=2.0), nhan("B", "L2")], "2026-09-28T02:00:00Z")
    ghi(moi, "b", "2026-07", [nhan("X", "L9")], "2026-09-28T02:00:00Z")
    ghi(moi, "c", "2026-08", [nhan("Q", "L0")], "2026-09-28T02:00:00Z", path="/api/rest/v1/line-stock-report/search")
    rows, nguon = dk.doc_api([t], "2026-08")
    check("lay lan chup moi nhat, dung thang, dung duong dan", len(rows) == 2 and rows[0]["grToWH"] == 2.0
          and "moi" in nguon and "CANH BAO" not in nguon)
    tr = os.path.join(t, "trang")
    ghi(tr, "p1", "2026-05", {"content": [nhan("A", "L1")], "number": 1, "totalPages": 2}, "2026-10-01T00:00:00Z",
        page=1)
    try:
        dk.doc_api([tr], "2026-05")
        thieu = False
    except dk.KhongDoiChieu as e:
        thieu = "thieu trang" in str(e)
    check("thieu trang 0 -> KhongDoiChieu", thieu)
    ghi(tr, "p0", "2026-05", {"content": [nhan("B", "L2")], "number": 0, "totalPages": 2}, "2026-10-01T00:00:00Z")
    rows, _ = dk.doc_api([tr], "2026-05")
    check("du 2 trang -> gop theo thu tu trang", [r["labelNo"] for r in rows] == ["L2", "L1"])
    cat = os.path.join(t, "cat")
    ghi(cat, "a", "2026-06", [nhan("A", "L%d" % i) for i in range(3)], "2026-10-01T00:00:00Z", size=3)
    _, nguon = dk.doc_api([cat], "2026-06")
    check("danh sach tran dai = size -> canh bao co the bi cat", "CANH BAO" in nguon)
    try:
        dk.doc_api([t], "2025-01")
        khong = False
    except dk.KhongDoiChieu:
        khong = True
    check("khong co thang -> KhongDoiChieu", khong)

    def loi_doc(paths, thang, *a):
        try:
            dk.doc_api(paths, thang, *a)
            return ""
        except dk.KhongDoiChieu as e:
            return str(e) or "?"

    # Vong 2 (tester B09c1): nha may, number la, ky rong, hai lan chup trong mot thu muc
    nm = os.path.join(t, "nha_may")
    ghi(os.path.join(nm, "tms"), "a", "2026-08", [nhan("T", "LT")], "2026-10-01T10:00:00Z")
    ghi(os.path.join(nm, "dj"), "a", "2026-08", [nhan("D", "LD")], "2026-10-01T11:00:00Z", fac="DJVN1")
    rows, _ = dk.doc_api([nm], "2026-08")
    check("TMS (mac dinh FAC01) bo ban DJVN1 moi hon", [r["labelNo"] for r in rows] == ["LT"])
    rows, _ = dk.doc_api([nm], "2026-08", "DJVN1")
    check("DJVN1 chi lay ban DJVN1", [r["labelNo"] for r in rows] == ["LD"])
    check("nha may khong co ban nao -> KhongDoiChieu", "factoryCode=XX" in loi_doc([nm], "2026-08", "XX"))
    la = os.path.join(t, "la")
    ghi(la, "a", "2026-08", {"content": [], "number": None, "totalPages": 1}, "2026-10-01T00:00:00Z")
    check("number None -> KhongDoiChieu, khong TypeError", "number / totalPages" in loi_doc([la], "2026-08"))
    la2 = os.path.join(t, "la2")
    ghi(la2, "a", "2026-08", {"content": [], "number": 0, "totalPages": True}, "2026-10-01T00:00:00Z")
    check("totalPages bool -> KhongDoiChieu", "number / totalPages" in loi_doc([la2], "2026-08"))
    rong = os.path.join(t, "rong")
    ghi(rong, "a", "2026-08", {"content": [], "number": 0, "totalPages": 0}, "2026-10-01T00:00:00Z")
    rows, _ = dk.doc_api([rong], "2026-08")
    check("ky rong hop le (totalPages 0) -> 0 dong, khong 'thieu trang'", rows == [])
    hai = os.path.join(t, "hai_lan")
    ghi(hai, "p0", "2026-08", {"content": [nhan("A", "L1")], "number": 0, "totalPages": 2}, "2026-09-01T10:00:00Z")
    ghi(hai, "p1", "2026-08", {"content": [nhan("A", "L2")], "number": 1, "totalPages": 2}, "2026-09-02T10:00:00Z",
        page=1)
    check("hai trang cach 24 gio = hai lan chup, khong tron", "thieu trang" in loi_doc([hai], "2026-08"))
    ghi(hai, "q0", "2026-08", {"content": [nhan("A", "M1")], "number": 0, "totalPages": 1}, "2026-09-03T10:00:00Z")
    rows, _ = dk.doc_api([hai], "2026-08")
    check("lan chup du moi nhat duoc chon", [r["labelNo"] for r in rows] == ["M1"])
    du = os.path.join(t, "du_roi_thieu")
    ghi(du, "p0", "2026-08", {"content": [nhan("A", "L1")], "number": 0, "totalPages": 2}, "2026-09-01T10:00:00Z")
    ghi(du, "p1", "2026-08", {"content": [nhan("A", "L2")], "number": 1, "totalPages": 2}, "2026-09-01T10:00:05Z",
        page=1)
    ghi(du, "r1", "2026-08", {"content": [nhan("A", "N2")], "number": 1, "totalPages": 2}, "2026-09-05T10:00:00Z",
        page=1)
    rows, nguon = dk.doc_api([du], "2026-08")
    check("lan moi hon thieu trang bi bo, ghi ro; lay lan cu du trang", [r["labelNo"] for r in rows] == ["L1", "L2"]
          and "thieu trang" in nguon)
    gan = os.path.join(t, "gan")
    ghi(gan, "p0", "2026-08", {"content": [nhan("A", "L1")], "number": 0, "totalPages": 2}, "2026-09-01T10:00:00Z")
    ghi(gan, "p1", "2026-08", {"content": [nhan("A", "L2")], "number": 1, "totalPages": 2}, "2026-09-01T10:00:05Z",
        page=1)
    rows, _ = dk.doc_api([gan], "2026-08")
    check("hai trang cach 5 giay = mot lan chup", [r["labelNo"] for r in rows] == ["L1", "L2"])

    # Vong 3: chi nhan bo tham so day du {factoryCode, factoryPks = DEFAULT_PKS, month}
    def sua_params(f, fn):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            rec = json.load(fh)
        rec["params"] = fn(rec["params"])
        with gzip.open(f, "wt", encoding="utf-8") as fh:
            json.dump(rec, fh)

    for ten, fn in (("loc", lambda ps: ps + [["materialCode", "V1"]]),
                    ("pks", lambda ps: [["factoryPks", "FAC01-7"] if k == "factoryPks" else [k, v] for k, v in ps]),
                    ("lap", lambda ps: ps + [["factoryCode", "FAC01"]]),
                    ("thieu_pks", lambda ps: [[k, v] for k, v in ps if k != "factoryPks"])):
        tp = os.path.join(t, "tham_so_" + ten)
        ghi(os.path.join(tp, "du"), "a", "2026-08", [nhan("V%d" % i, "L%d" % i) for i in range(3)],
            "2026-09-18T02:00:00Z")
        ghi(os.path.join(tp, "moi"), "b", "2026-08", [nhan("V1", "X1")], "2026-09-28T02:00:00Z")
        sua_params(os.path.join(tp, "moi", "b.json.gz"), fn)
        rows, nguon = dk.doc_api([tp], "2026-08")
        check("ban moi hon co tham so %s bi bo, dung ban day du" % ten,
              [r["labelNo"] for r in rows] == ["L0", "L1", "L2"] and "bo 1 ban ghi" in nguon)
        check("chi co ban %s -> KhongDoiChieu" % ten, "factoryPks=FAC01-6" in loi_doc([os.path.join(tp, "moi")],
                                                                                     "2026-08"))

    # Ky dau khong co ton thang truoc -> CANH BAO (DB gia qua thay ham)
    goc_kho, goc_raw = dk.doc_kho, dk.raw_db
    dk.raw_db = lambda folder, ten=None: "raw_gia"
    dk.doc_kho = lambda folder, thang, raw: ([], {}, {"T": 1.0}, ("a", "b"))
    try:
        out = []
        dk.run("2026-08", [nm], out=out.append, chi_tiet=False)
        check("ky dau khong co ton thang truoc -> CANH BAO", any(x.startswith("CANH BAO") and "2026-07" in x
                                                              for x in out))
        out = []
        dk.run("2026-08", [nm], folder="DJVN", out=out.append, chi_tiet=False)
        check("run(folder=DJVN) doc snapshot DJVN1", any("1 dong" in x for x in out if x.startswith("API:"))
              and any("== thang 2026-08: 1 vat tu API" in x for x in out))
    finally:
        dk.doc_kho, dk.raw_db = goc_kho, goc_raw

    # ======================================================================== (7) SQL
    sk = dk.sql_ky("core_tms", "2026-08")
    check("ky loc closing_type = 'INVENTORY'", "closing_type = 'INVENTORY'" in sk and "month = '2026-08'" in sk)
    sd = dk.sql_dong("FAC01", "2026-07-31 09:03:54.194406", "2026-08-30 07:44:39.183638")
    check("cat [start, end) tren process_time", "h.process_time >= '2026-07-31 09:03:54.194406'" in sd
          and "h.process_time < '2026-08-30 07:44:39.183638'" in sd and "<=" not in sd)
    check("loc nha may + gom theo vat tu/ma/dau/DELETED", "h.i_factory_code = 'FAC01'" in sd and "GROUP BY 1, 2, 3, 4" in sd)
    check("ton dau = thang truoc", dk.thang_truoc("2026-01") == "2025-12" and dk.thang_truoc("2026-08") == "2026-07"
          and "month = '2026-07'" in dk.sql_ton("core_tms", "2026-07"))
    st = dk.sql_chi_tiet("FAC01", "a", "b", ["D026014"], ["X'Y"])
    check("chi tiet: escape vat tu, gioi han dong", "'X''Y'" in st and "LIMIT 40" in st)
    seen = {}

    class FakeRun:
        returncode, stdout, stderr = 0, "1|2\n", ""

    def fake_run(args, input=None, **kw):
        seen["input"] = input
        return FakeRun()

    goc_run = dk.subprocess.run
    dk.subprocess.run = fake_run
    try:
        dk._sql("raw_x", "SELECT 1;")
    finally:
        dk.subprocess.run = goc_run
    check("giao dich READ ONLY roi ROLLBACK", seen["input"].startswith("BEGIN READ ONLY;")
          and seen["input"].rstrip().endswith("ROLLBACK;") and "SELECT 1;\nROLLBACK" in seen["input"])

    # ======================================================================== (8) chup: tran 4 luot
    TOKEN = "tok-BI-MAT-doi-chieu-987"
    ENV = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-tms.gia:9082", "DJVN": "http://mes-dj.gia:9083"}),
           "EXTERNAL_API_TOKEN": TOKEN}
    goi = []

    def handler(req):
        goi.append(req)
        m = req.url.params.get("month")
        page = int(req.url.params.get("page"))
        if m == "2026-04":  # 3 trang: chi du luot cho trang dau
            data = {"content": [nhan("A", "P%d" % page)], "number": page, "totalPages": 3}
        else:
            data = [nhan("A", "L-" + m)]
        return httpx.Response(200, json={"data": data})

    out = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as cl:
        d, used, loi = dk.chup(["2026-07", "2026-06", "2026-05", "2026-04", "2026-03"], out=out.append, client=cl,
                               env=ENV, tran=99, goc=t)
    check("tran cung 4 luot du xin 99", used == 4 and len(goi) == 4)
    check("vuot tran -> dung, bao loi thang 2026-04", "2026-04" in loi and "vuot tran" in loi
          and not any(r.url.params.get("month") == "2026-03" for r in goi))
    check("chi GET, dung duong dan", all(r.method == "GET" and r.url.path == "/api/rest/v1/stock-closing-report/search"
                                         for r in goi))
    check("ghi vao mkdtemp duoi goc", os.path.dirname(d) == t and os.path.basename(d).startswith("doi_chieu_ky."))
    rows, _ = dk.doc_api([d], "2026-06")
    check("ban chup doc lai duoc", rows[0]["labelNo"] == "L-2026-06")
    check("token khong ra output", not any(TOKEN in s for s in out + [loi]))
    check("in moi luot goi", sum(1 for s in out if s.startswith("luot MES")) == 4)
    d2, used2, loi2 = dk.chup(["2026-07"], out=out.append, env={}, goc=t)
    check("thieu cau hinh -> 0 luot, khong tao thu muc", d2 is None and used2 == 0 and "thieu cau hinh" in loi2)

    # Thang sai dang: kiem truoc config / Budget -> 0 luot MES, ma 2
    check("thang_sai", dk.thang_sai(["2026-08", "2026-8", "08/2026", "2026-13", "2026-00", "2026-08 ", "2026-08\n", None])
          == ["2026-8", "08/2026", "2026-13", "2026-00", "2026-08 ", "2026-08\n", None])
    check("chu so Unicode bi chan", dk.thang_sai(["２０２６-08", "٢٠٢٦-08", "2026-０８"]) == ["２０２６-08", "٢٠٢٦-08",
                                                                                         "2026-０８"])
    check("nam ngoai 2000-2099 bi chan, bien 2000/2099 nhan", dk.thang_sai(
        ["0000-01", "1999-12", "2100-01", "9999-12", "2000-01", "2099-12", "2024-07"]) == ["0000-01", "1999-12",
                                                                                         "2100-01", "9999-12"])
    goi[:] = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as cl:
        d4, used4, _ = dk.chup(["0000-01"], out=out.append, client=cl, env=ENV, goc=t)
    check("chup nam 0000 -> 0 luot MES", not goi and used4 == 0 and d4 is None)
    goi[:] = []
    out = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as cl:
        d3, used3, loi3 = dk.chup(["2026-07", "2026-8"], out=out.append, client=cl, env=ENV, goc=t)
    check("chup co thang sai -> 0 luot, khong mkdtemp", not goi and used3 == 0 and d3 is None and "'2026-8'" in loi3)
    out = []
    check("run thang sai -> ma 2", dk.run("08/2026", [t], out=out.append) == dk.EXIT_CANT
          and "08/2026" in out[-1])
    buf = io.StringIO()
    goc_out, sys.stdout = sys.stdout, buf
    try:
        rc_main = dk.main(["--chup", "2026-8", "--env-mes", os.path.join(t, "khong_co.env")])
    finally:
        sys.stdout = goc_out
    check("main --chup thang sai -> ma 2, in thang sai", rc_main == dk.EXIT_CANT and "'2026-8'" in buf.getvalue())
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
