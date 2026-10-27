# -*- coding: utf-8 -*-
"""B65-7 luot 1 — app/planner/thuc_the.py: bo tra nha may / may mot cua (ham thuan, chua noi vao app.py).

A. May: ten viet lien / tach / gach / hoa thuong / "so" / "machine" -> dung ma; may khong so = so 1 (luat chu SP
   15/10); khong neu so ma co may anh em danh so -> mo_ho; ma go thang; sai so -> khong_thay; chon tu clarify.
B. Cau am: 0 may ("test 1 lan nua", "may tinh", ...), dau vao rac (None, so, surrogate, 20.000 ky tu < 50 ms).
C. Hai nha may: chi khop trong nha may cua cau / ngu canh; may cua nha may khac -> khong_thay + goi_y, khong doi.
D. Nha may: ten tu factory_registry / env, cach / gach giua ky tu, ten la, khong luat lui regex (RA01), bo Cf
   (B11b2v2(1)), "<CHU>-01" la ma khong phai tu (B09c2b5a).
E. nap_danh_muc_may: _ket_noi gia (khong noi DB): dung SQL + tham so, cache, kho loi -> [].
F. Grep gac: thuc_the.py + chuan_hoa_ten.yaml khong co ten / ma may, ten nha may. ReDoS: moi regex 20.000 ky tu.

Danh muc mau chep tu docs/ten-goi/ung-vien-B07.csv dong 6-10 (+ 2 may DJVN gia de thu hai nha may).
Chay: python tests/test_b65_7_thuc_the.py (tu Backend). 0 Groq, 0 MES, 0 DB. Khong ghi / xoa file nao.
"""
import asyncio
import contextlib
import csv
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
os.environ.pop("MES_FACTORY_API_CODES", None)
os.environ.pop("MES_FACTORY_BASE_URLS", None)

from app.planner import scope_filters  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, info)


# Chep tu CSV B07 (dong 6-10), cot ma / ten_danh_muc
DM = [
    {"factory": "FAC01", "equipment_code": "TMS-030-0001", "equipment_name": "CAS01-110 (Air leak test 2)",
     "equipment_class_name": None, "state": "RUNNING"},
    {"factory": "FAC01", "equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
     "equipment_class_name": None, "state": "RUNNING"},
    {"factory": "FAC01", "equipment_code": "TMS-021-0001", "equipment_name": "STA01-040 (ATS test)",
     "equipment_class_name": None, "state": "RUNNING"},
    {"factory": "FAC01", "equipment_code": "TMS-020-0001", "equipment_name": "STA01-040 (Fusing)",
     "equipment_class_name": None, "state": "RUNNING"},
    {"factory": "FAC01", "equipment_code": "TMS-013-0001", "equipment_name": "STA01-010 (Laser marking (Stator))",
     "equipment_class_name": None, "state": "RUNNING"},
    # DJVN gia: trung ten "Fusing" voi TMS de thu loc theo nha may
    {"factory": "DJVN1", "equipment_code": "DJV-020-0001", "equipment_name": "STA01-040 (Fusing)",
     "equipment_class_name": None, "state": "RUNNING"},
    {"factory": "DJVN1", "equipment_code": "DJV-005-0001", "equipment_name": "PRS01-010 (Press)",
     "equipment_class_name": None, "state": "RUNNING"},
]
M29, M30 = "TMS-029-0001", "TMS-030-0001"


def may(text, fac="TMS", dm=DM, chon=None, quyen=None):
    return tt.tim_may(text, fac, dm, chon, quyen)


HAI = ["FAC01", "DJVN1"]   # luot 2b (chu SP 16/10): goi y nha may khac chi khi co quyen o do


def ma_chon(r):
    return (r.get("chon") or {}).get("ma")


def ma_mo_ho(r):
    return sorted(o["ma"] for o in r.get("mo_ho") or [])


def rong(r):
    return r["chon"] is None and r["mo_ho"] == [] and r["nhieu"] == []


print("A. may")
for q in ["máy airleak test 1", "máy air leak test 1", "may airleak test so 1", "máy AIR-LEAK TEST 1",
          "máy airleaktest1", "machine air leak test 1", "airleak test 1", "air leak test 1",
          "máy airleak test 1 từ 19h04 đến 20h04 có bao nhiêu serial", "Máy Air Leak Test số 1",
          "máy air leak\ttest 1", "máy air​leak test 1", "máy ＡＩＲ ＬＥＡＫ ＴＥＳＴ 1",
          "설비 air leak test 1", "máy air leak test no. 1", "máy air leak test #1"]:
    r = may(q)
    check("29: " + repr(q), ma_chon(r) == M29 and not r["khong_thay"], r)
for q in ["máy air leak test 2", "máy air leak test số 2", "máy airleaktest2", "CAS01-110 air leak test 2",
          "máy CAS01-110 2"]:
    r = may(q)
    check("30: " + repr(q), ma_chon(r) == M30, r)
for q in ["máy air leak test", "máy CAS01-110", "máy airleak test hôm qua", "máy air leak"]:
    r = may(q)
    check("mo_ho 29/30: " + repr(q), r["chon"] is None and ma_mo_ho(r) == [M29, M30], r)
r = may("airleak test hôm qua")
check("ten nhieu tu khong 'may', khong so -> mo_ho", ma_mo_ho(r) == [M29, M30], r)
for q, ky in [("máy air leak test 1 và máy air leak test 2", [M29, M30]),
              ("so sánh máy fusing với máy ATS test", ["TMS-020-0001", "TMS-021-0001"]),
              ("TMS-029-0001, TMS-030-0001", [M29, M30])]:
    r = may(q)
    check("liet ke -> nhieu: " + q, r["chon"] is None and sorted(o["ma"] for o in r["nhieu"]) == ky, r)
for q in ["máy airleak test 1 hôm qua, máy air leak test 1 hôm nay", "máy CAS01-110 TMS-029-0001"]:
    r = may(q)
    check("cung mot may / ten + ma -> chon: " + q, ma_chon(r) == M29 and r["nhieu"] == [] and r["mo_ho"] == [], r)
r = may("máy STA01-040")
check("mo_ho STA01-040", ma_mo_ho(r) == ["TMS-020-0001", "TMS-021-0001"], r)
r = may("máy fusing tuần trước")
check("fusing TMS", ma_chon(r) == "TMS-020-0001", r)
r = may("sản lượng máy laser marking stator")
check("ngoac long nhau", ma_chon(r) == "TMS-013-0001", r)
for q in ["TMS-029-0001", "máy TMS-029-0001 hôm qua", "tms-029-0001", "serial của TMS-029-0001?"]:
    r = may(q)
    check("ma go thang: " + repr(q), ma_chon(r) == M29, r)
for q in ["máy air leak test 3", "máy air leak test số 7"]:
    r = may(q)
    check("sai so -> khong_thay: " + repr(q), rong(r) and r["khong_thay"] and r["goi_y_nha_may"] == [], r)
r = may("máy air leak test", chon=[M30])
check("chon tu clarify", ma_chon(r) == M30, r)
r = may("máy air leak test", chon="TMS-999-0001")
check("chon khong co trong lua chon -> van mo_ho", ma_mo_ho(r) == [M29, M30], r)
o = may("máy airleak test 1")["chon"] or {}
check("lua chon co ten / khoa / nha may", o.get("ten") == "CAS01-110 (Air Leak Test)" and
      o.get("khoa") == "equipmentCode" and o.get("nha_may") == "FAC01", o)
# may duy nhat ten do (khong anh em) + so khac 1 -> khong doan
r = may("máy fusing 2")
check("may khong so + so 2 -> khong_thay", rong(r) and r["khong_thay"], r)

print("B. cau am")
for q in ["test 1 lần nữa", "air leak là gì", "máy chủ Sun lỗi", "máy 1", "máy tính", "máy", "air leak",
          "leak test", "test", "báo cáo tuần", "máy test", "máy air", "fusing là gì",
          "x" * 20000, "𐏿 máy \ud800", "", "   ​ ", "1", "máy 0001", "máy 029"]:
    r = may(q)
    check("0 may: " + repr(q[:40]), rong(r) and not r["khong_thay"], r)
for v in [None, 123, 1.5, [], {}, b"may", object()]:
    try:
        r = may(v)
        check("rac %r" % type(v).__name__, rong(r))
    except Exception as e:  # noqa: BLE001
        check("rac %r khong loi" % type(v).__name__, False, repr(e))
for dm in [None, [], [None, "x", 1, {}], [{"equipment_code": None}], "abc", 5]:
    try:
        r = may("máy airleak test 1", dm=dm)
        check("danh muc rac %r" % (dm,), rong(r))
    except Exception as e:  # noqa: BLE001
        check("danh muc rac %r khong loi" % (dm,), False, repr(e))
r = tt.tim_may("máy airleak test 1", None, [{"equipment_code": "X-1", "equipment_name": "Air Leak Test"}])
check("dong khong factory, ngu canh rong", ma_chon(r) == "X-1", r)
r = may("máy fusing", fac="\ud800")
check("nha may ngu canh surrogate -> nhu rong", ma_mo_ho(r) == ["DJV-020-0001", "TMS-020-0001"], r)
dai = "máy airleak test 1 " + "a" * 20000
t0 = time.process_time()
r = may(dai)
dt = time.process_time() - t0
check("cau 20000 ky tu < 50 ms (%.1f ms)" % (dt * 1000), dt < 0.05 and ma_chon(r) == M29, r)
t0 = time.process_time()
r = may("a " * 300 + "máy airleak test 1")
check("ten sau ky tu 500 khong doc", rong(r))
check("cau 600 ky tu < 50 ms", time.process_time() - t0 < 0.05)
t0 = time.process_time()
for _ in range(20):
    tt.nha_may_trong_cau("nhà máy " * 2500)
    tt.co_tu("nxt " * 5000, "nxt")
check("nha_may_trong_cau / co_tu 20000 ky tu < 50 ms/lan", (time.process_time() - t0) / 20 < 0.05)

print("C. hai nha may")
r = may("máy fusing", fac="DJVN")
check("fusing DJVN", ma_chon(r) == "DJV-020-0001", r)
r = may("máy fusing", fac="FAC01")
check("fusing FAC01", ma_chon(r) == "TMS-020-0001", r)
r = may("máy airleak test 1", fac="DJVN", quyen=HAI)
check("may TMS trong ngu canh DJVN -> khong_thay + goi_y TMS", rong(r) and r["khong_thay"] and
      r["goi_y_nha_may"] == ["TMS"], r)
r = may("TMS-029-0001", fac="DJVN1", quyen=HAI)
check("ma TMS trong ngu canh DJVN1 -> goi_y TMS", rong(r) and r["khong_thay"] and r["goi_y_nha_may"] == ["TMS"], r)
r = may("máy press", fac="TMS", quyen=HAI)
check("press chi co o DJVN -> goi_y DJVN", r["khong_thay"] and r["goi_y_nha_may"] == ["DJVN"], r)
r = may("máy fusing", fac="")
check("khong nha may -> mo_ho 2 nha may", ma_mo_ho(r) == ["DJV-020-0001", "TMS-020-0001"], r)
nd = tt.nhan_dien("máy airleak test 1 hôm qua", "TMS", DM)
check("nhan_dien ngu canh TMS", nd["factory"] == "FAC01" and ma_chon(nd["may"]) == M29, nd)
nd = tt.nhan_dien("thế còn DJVN máy fusing?", "TMS", DM)
check("nhan_dien cau neu DJVN thang ngu canh", nd["factory"] == "DJVN1" and ma_chon(nd["may"]) == "DJV-020-0001", nd)
nd = tt.nhan_dien("so sánh TMS và DJVN máy fusing", "TMS", DM)
check("nhan_dien hai nha may -> factory rong", nd["factory"] == "" and len(nd["may"]["mo_ho"]) == 2, nd)
nd = tt.nhan_dien("sản lượng line rotor a tháng 8/2026", "TMS")
check("nhan_dien goi tim_ten_goi", nd["ten_goi"].get("filters") == {"lineCode": "RA01"} and rong(nd["may"]), nd)
for v in [None, 5, "", "\ud800"]:
    try:
        nd = tt.nhan_dien(v, v, v)
        check("nhan_dien rac %r" % (v,), nd["factory"] == "" and rong(nd["may"]))
    except Exception as e:  # noqa: BLE001
        check("nhan_dien rac %r khong loi" % (v,), False, repr(e))

print("D. nha may")


def nm(q):
    return tt.nha_may_trong_cau(q)


for q in ["thế còn TMS ?", "tms", "nhà máy tms", "TMS hôm qua", "ＴＭＳ", " tms ", "FAC01 tuần này",
          "공장 TMS", "TMS공장"]:
    r = nm(q)
    check("TMS: " + repr(q), r["ma"] == ["FAC01"] and r["la"] == [], r)
check("ten go", nm("thế còn TMS ?")["ten"] == ["TMS"])
for q in ["dj vn", "DJVN1", "nhà máy DJVN", "dj-vn 1", "DJ VN tháng 9"]:
    r = nm(q)
    check("DJVN: " + repr(q), r["ma"] == ["DJVN1"] and r["la"] == [], r)
r = nm("nhà máy ABC")
check("la ABC", r["ma"] == [] and r["la"] == ["ABC"], r)
r = nm("factory X2 output")
check("la X2", r["la"] == ["X2"], r)
for q in ["RA01", "line CA01", "sản lượng RA01 hôm qua", "MO01", "BA00", "nhà máy nào", "nhà máy của tôi",
          "nhà máy khác", "nhà máy này", "TMS-029-0001", "máy TMS-029-0001", "nhà máy NXT-01", "", None, 7,
          "\ud800", "x" * 20000, "nhà máy" * 3000]:
    r = nm(q)
    check("0 nha may: " + repr(q)[:40], r["ma"] == [] and r["la"] == [] and not r["tat_ca"], r)
r = nm("so sánh TMS và DJVN")
check("hai nha may theo thu tu", r["ma"] == ["FAC01", "DJVN1"], r)
for q in ["tất cả nhà máy", "cả hai nhà máy", "all factories", "both plants"]:
    check("tat_ca: " + q, nm(q)["tat_ca"] is True, nm(q))
check("nha may DJ VN khong ra ten la DJ", nm("nhà máy DJ VN")["la"] == [], nm("nhà máy DJ VN"))
check("go thieu FAC0 khong la", nm("nhà máy FAC0")["la"] == [], nm("nhà máy FAC0"))
check("la_ma_nha_may TMS", tt.la_ma_nha_may("tms") and tt.la_ma_nha_may("DJVN1") and tt.la_ma_nha_may("FAC01_PROD"))
for v in ["RA01", "CA01", "", None, 5, "TMS-029", "T MS"]:
    check("la_ma_nha_may %r False" % (v,), tt.la_ma_nha_may(v) is False)
check("ten_hien_thi", tt.ten_hien_thi("FAC01") == "TMS" and tt.ten_hien_thi("DJVN1") == "DJVN"
      and tt.ten_hien_thi("XYZ9") == "XYZ9")
# Nha may tu env (B11b2v2(1)): Cf dinh sau ma
os.environ["MES_FACTORY_BASE_URLS"] = json.dumps({"FC01": "http://a", "FC02": "http://b"})
scope_filters._FACTORY_CACHE = None
try:
    r = nm("FC01​ và FC02")
    check("ZWSP sau FC01", r["ma"] == ["FC01", "FC02"], r)
    r = nm("FC0​1 hôm qua")
    check("Cf giua ma -> bo Cf", r["ma"] == ["FC01"], r)
    check("la_ma_nha_may tu env", tt.la_ma_nha_may("fc02") and tt.la_ma_nha_may("FC01​"))
    check("env khong lam RA01 thanh nha may", not tt.la_ma_nha_may("RA01") and nm("RA01")["ma"] == [])
finally:
    os.environ.pop("MES_FACTORY_BASE_URLS", None)
    scope_filters._FACTORY_CACHE = None
check("env rong lai -> FC01 khong con", nm("FC01")["ma"] == [])
# B09c2b5(a): "<CHU>-01" la ma vat tu, khong phai tu
check("NXT-01 khong la tu nxt", not tt.co_tu("tồn kho NXT-01 tháng 9", "nxt"))
check("NXT - 01 khong la tu nxt", not tt.co_tu("NXT - 01", "nxt"))
check("nxt dung rieng la tu", tt.co_tu("báo cáo NXT tháng 9", "nxt") and tt.co_tu("nxt-kho", "nxt"))
check("co_tu ranh tu", not tt.co_tu("anxt", "nxt") and not tt.co_tu(None, "nxt") and not tt.co_tu("nxt", None))
check("chuan", tt.chuan("  Máy​  ĐỘNG\tcơ ") == "may dong co" and tt.chuan(None) == "" and tt.chuan(5) == "")
check("khoa_gon", tt.khoa_gon("Ab-Cd  ef") == tt.khoa_gon("abcd EF") == "abcdef")

print("E. nap_danh_muc_may (ket noi gia)")
from app.adapters import dw_reader  # noqa: E402

goi = []


class Conn:
    async def fetch(self, sql, *args):
        goi.append((sql, args))
        return [{"equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
                 "equipment_class_name": None, "line_id": 3, "state": "RUNNING"}]


@contextlib.asynccontextmanager
async def ket_noi_gia():
    yield Conn()


@contextlib.asynccontextmanager
async def ket_noi_hong():
    raise dw_reader.DwUnavailable("DW_READ_DSN rong")
    yield  # pragma: no cover


goc = dw_reader._ket_noi
try:
    tt._DM_CACHE.clear()
    dw_reader._ket_noi = ket_noi_gia
    rows = asyncio.run(tt.nap_danh_muc_may("TMS"))
    check("nap: dong + factory", len(rows) == 1 and rows[0]["factory"] == "FAC01", rows)
    check("nap: SQL + tham so ma API", goi and goi[0][1] == ("FAC01",) and "core.dim_equipment" in goi[0][0]
          and "DISTINCT ON (equipment_code)" in goi[0][0] and "'RUNNING'" in goi[0][0], goi)
    asyncio.run(tt.nap_danh_muc_may("FAC01"))
    check("nap: cache theo nha may (khong goi lai)", len(goi) == 1, goi)
    check("nap -> tim_may", ma_chon(tt.tim_may("máy airleak test 1", "TMS", rows)) == M29)
    dw_reader._ket_noi = ket_noi_hong
    check("nap: kho loi -> []", asyncio.run(tt.nap_danh_muc_may("DJVN")) == [])
    for v in [None, "", 5]:
        check("nap: nha may rac %r -> []" % (v,), asyncio.run(tt.nap_danh_muc_may(v)) == [])
    check("nap: danh muc rong -> nhan_dien nhu cu", rong(tt.nhan_dien("máy airleak test 1", "DJVN", [])["may"]))
finally:
    dw_reader._ket_noi = goc
    tt._DM_CACHE.clear()

print("G. vong sua tester: so luong / thoi gian, liet ke so, so am, DELETED")
# so truoc tu don vi = so luong, khong phai so may: may anh em -> mo_ho, may khong so -> chinh no
for q in ["máy air leak test 2 ngày", "máy air leak test 2 tuần qua", "máy air leak test 2 giờ qua",
          "máy air leak test 2 ca gần nhất", "máy air leak test 2 lần", "máy air leak test 2 tháng",
          "máy air leak test 3 ca gần nhất", "máy air leak test 30 ngày", "máy air leak test 12 giờ",
          "máy air leak test 2 days", "machine air leak test 3 shifts", "máy airleaktest2 ngày",
          "máy air leak test 2 개월", "máy air leak test -1", "máy air leak test - 1", "máy air leak test 2h",
          "máy air leak test số 2 ngày"]:
    r = may(q)
    check("so luong -> mo_ho: " + q, r["chon"] is None and ma_mo_ho(r) == [M29, M30] and not r["khong_thay"], r)
for q, ky in [("máy fusing 7 ngày", "TMS-020-0001"), ("máy ats test 3 ca", "TMS-021-0001"),
              ("máy laser marking stator 2 tuần", "TMS-013-0001"), ("máy fusing 2 lần gần nhất", "TMS-020-0001"),
              ("máy air leak test 1 trong 2 ngày", M29), ("máy air leak test 2 trong 3 ca", M30),
              ("máy airleak test 1 từ 19h04 đến 20h04", M29), ("máy air leak test-1", M29),
              ("máy air leak test 1 2 ngày", M29)]:
    r = may(q)
    check("so luong khong lam khong_thay: " + q, ma_chon(r) == ky and not r["khong_thay"], r)
for q in ["máy air leak test 1 và 2", "máy air leak test 1, 2", "máy air leak test 2 hoặc 1",
          "máy air leak test 1 & 2 trong 3 ngày"]:
    r = may(q)
    check("liet ke so -> nhieu: " + q, r["chon"] is None and sorted(o["ma"] for o in r["nhieu"]) == [M29, M30], r)
for q in ["máy air leak test 1 và 7", "máy air leak test 7 và 1"]:
    r = may(q)
    check("mot so khong ton tai -> khong_thay (khong lang le bo): " + q, rong(r) and r["khong_thay"], r)
dl = DM + [dict(DM[1], equipment_code="TMS-099-0001", state="DELETED")]
r = may("máy air leak test 1", dm=dl)
check("ban DELETED cung ten khong lam mo ho", ma_chon(r) == M29, r)
r = may("máy air leak test", dm=dl)
check("ban DELETED khong vao lua chon mo_ho", ma_mo_ho(r) == [M29, M30], r)
r = may("máy air leak test 1", dm=[dict(DM[1], state="DELETED")])
check("chi co ban DELETED -> van tim thay", ma_chon(r) == M29, r)
r = may("TMS-099-0001", dm=dl)
check("ma DELETED go thang -> van chon", ma_chon(r) == "TMS-099-0001", r)

print("F. grep gac + ReDoS")
src = open(os.path.join(BACKEND, "app", "planner", "thuc_the.py"), encoding="utf-8").read()
yml = open(os.path.join(BACKEND, "app", "config", "chuan_hoa_ten.yaml"), encoding="utf-8").read()
cam = {"leak", "cas", "tms-0", "airleak"}
ten_may = set()
with open(os.path.join(BACKEND, "..", "docs", "ten-goi", "ung-vien-B07.csv"), encoding="utf-8-sig") as f:
    for row in csv.DictReader(f):
        if row.get("loai") == "máy":
            ten_may |= {row["ma"], row["ten_danh_muc"], row["ten_goi"].replace("máy ", "")}
for d in DM:
    ten_may |= {d["equipment_code"], d["equipment_name"]}
from app.planner import factory_registry as fr  # noqa: E402

ten_nm = set(fr._DEFAULT_API_CODES) | set(fr._DEFAULT_API_CODES.values())
for ten, noi in (("thuc_the.py", src), ("chuan_hoa_ten.yaml", yml)):
    thap = noi.lower()
    for w in sorted(cam | {x.lower() for x in ten_may if x}):
        check("%s khong co %r" % (ten, w), w not in thap)
    for w in sorted(ten_nm):
        check("%s khong co ten nha may %r" % (ten, w), re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(w),
                                                                  noi) is None)
    raw = noi.encode("utf-8")
    check("%s 0 byte dieu khien" % ten, all(raw.count(bytes([b])) == 0 for b in range(32) if b not in (9, 10, 13)))
check("khong luat lui regex nha may", "[A-Z]{2,6}" not in src and "is_factory_code" not in src)
# moi regex bien dich trong module + regex tao luc chay: 20000 ky tu doc hai
mau = [v for v in vars(tt).values() if isinstance(v, re.Pattern)]
tt.nha_may_trong_cau("TMS")
if tt._NM_CACHE.get("re") is not None:
    mau.append(tt._NM_CACHE["re"])
doc = ["a" * 20000, "-" * 20000, " -" * 10000, "a-" * 10000, "D" + " -" * 10000, "T" + " " * 19999,
       "1" * 20000, "a1" * 10000, "á" * 20000, " " * 20000]
for p in mau:
    for d in doc:
        t0 = time.process_time()
        list(p.finditer(d))
        p.match(d)
        dt = time.process_time() - t0
        check("ReDoS %s / %r < 0.5 s (%.3f)" % (p.pattern[:30], d[:6], dt), dt < 0.5)
check("co regex de do", len(mau) >= 3, len(mau))
for d in doc:
    t0 = time.process_time()
    tt.tim_may(d, "TMS", DM)
    tt.nha_may_trong_cau(d)
    tt.co_tu(d, "a")
    check("ham 20000 ky tu doc hai < 0.5 s (%r)" % d[:6], time.process_time() - t0 < 0.5)

print()
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
