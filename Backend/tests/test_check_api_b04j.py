# -*- coding: utf-8 -*-
"""B04j — check_api khong duoc DAT gia vi so khong doc duoc.

B04m: gop test cua coder (cu: test_check_api_b04j.py) va cua sun-tester (cu: test_tester_b04j.py) vao mot file,
dung chung mot fake_reader / run_k01 / write_po (nhan JSON tho) de hai bo khong troi lech nhau.

(a) _num: None / "" = 0; chuoi hong, bool, dict, list, NaN, inf (so hay chuoi) -> CantCheck kem repr gia tri.
(b) compare: NaN / inf o mot hoac hai ben -> lech (NaN > x luon False nen truoc day lot thanh DAT).
(c) run(): gia tri hong phia API (snapshot) va phia kho (reader_sql gia) -> KHONG KIEM DUOC, ma 2, dong cuoi co repr.
Phan kiem thu doc lap (sun-tester):
(d) psql text phia kho: so am, so mu (1e-05, 1e+301), numeric dai, -0, khoang trang quanh so -> doc dung, khong ma 2.
(e) chi khoang trang / Decimal / so nguyen qua lon -> KHONG duoc lot thanh 0 va KHONG duoc traceback (ma 1 = lech):
    phai CantCheck (ma 2) hoac doc dung gia tri.
(f) -0.0 vs 0.0 -> DAT; hai so huu han cuc lon trai dau -> lech (hieu ra inf).
(g) run() dau-cuoi K01: kho '-0' / ' 10 ' / '1e1' khop API; API so nguyen qua lon -> ma 2.

Python thuan: thu muc mkdtemp (xoa qua dung bien do), thay reader_sql. Khong docker, khong goi Groq / MES.
Chay:  python tests/test_check_api_b04j.py   (tu thu muc Backend).
"""
import gzip
import io
import json
import os
import shutil
import sys
import tempfile
from decimal import Decimal

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import check_api as ca  # noqa: E402

fails = 0
n = 0
NAN, INF = float("nan"), float("inf")


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def outcome(v):
    """('ok', so) | ('cant', msg) | ('exc', ten loi) — ten loi khac CantCheck la traceback, ma 1."""
    try:
        return ("ok", ca._num(v))
    except ca.CantCheck as e:
        return ("cant", str(e))
    except Exception as e:  # noqa: BLE001
        return ("exc", type(e).__name__)


def cant(v):
    """Thong bao CantCheck cua _num(v), hoac None neu _num khong nem CantCheck."""
    o = outcome(v)
    return o[1] if o[0] == "cant" else None


# ---- (a) _num
check("None -> 0", ca._num(None) == 0.0)
check("'' -> 0", ca._num("") == 0.0)
check("so / chuoi so doc binh thuong", ca._num(3) == 3.0 and ca._num(2.5) == 2.5 and ca._num("1528.2") == 1528.2
      and ca._num("-4") == -4.0)
for bad in ("abc", "1,5", True, False, {"a": 1}, [1], NAN, INF, -INF, "nan", "inf", "-Infinity", object()):
    msg = cant(bad)
    check("_num(%r) -> CantCheck kem repr (%s)" % (bad, msg), msg is not None and repr(bad) in msg)

# ---- (b) compare
check("NaN phia API -> lech", ca.compare({"k": {"x": NAN}}, {"k": {"x": 5.0}}) != [])
check("NaN phia kho -> lech", ca.compare({"k": {"x": 5.0}}, {"k": {"x": NAN}}) != [])
check("NaN ca hai ben -> lech", ca.compare({"k": {"x": NAN}}, {"k": {"x": NAN}}) != [])
check("inf phia API -> lech", ca.compare({"k": {"x": INF}}, {"k": {"x": 5.0}}) != [])
check("inf ca hai ben (cung dau) -> lech", ca.compare({"k": {"x": INF}}, {"k": {"x": INF}}) != [])
check("-inf phia kho, khoa chi co o kho -> lech", ca.compare({}, {"k": {"x": -INF}}) != [])
check("NaN phia API, khoa chi co o API -> lech", ca.compare({"k": {"x": NAN}}, {}) != [])
check("so huu han bang nhau van DAT", ca.compare({"k": {"x": 5.0}}, {"k": {"x": 5.0}}) == [])

# ---- (d) psql text phia kho (dang psql -A -t that tren sun_dw 29/09)
for txt, want in (("-1.5", -1.5), ("1e-05", 1e-05), ("0.00001", 1e-05), ("-0", 0.0), ("1e+301", 1e301),
                  ("1.2345678901234568e+16", 1.2345678901234568e16),
                  ("1234567890123456789012345678.123456789", 1.2345678901234568e27), ("  12 ", 12.0), ("\t3\n", 3.0)):
    o = outcome(txt)
    check("_num(%r) = %r (%s)" % (txt, want, o), o[0] == "ok" and o[1] == want)
real_reader = ca.reader_sql
try:
    ca.reader_sql = lambda sql: ["L01|-1.5|1e-05||-0"]
    k = ca.kho("x", ["a", "b", "c", "d"])
    check("kho(): so am / so mu / NULL / -0 (%s)" % k, k == {"L01": {"a": -1.5, "b": 1e-05, "c": 0.0, "d": 0.0}})
finally:
    ca.reader_sql = real_reader

# ---- (e) khong duoc lot thanh 0, khong duoc traceback
for v in (" ", "\t", Decimal("1.5"), Decimal("NaN"), 10 ** 400, -(10 ** 400), "0x10"):
    o = outcome(v)
    if isinstance(v, Decimal) and v.is_finite():
        good = o == ("ok", 1.5) or o[0] == "cant"
    else:
        good = o[0] == "cant"
    check("_num(%s) -> CantCheck hoac dung gia tri, khong 0 / traceback (%s)" % (repr(v)[:30], str(o)[:80]), good)

# ---- (e2) vong 2: quanh cho bat OverflowError
for v in (Decimal("1e400"), Decimal("-1e400"), Decimal("Infinity"), Decimal("sNaN"), -(10 ** 309), 2 ** 1024,
          "1e400", "-1e400", "1E400", " -1e309 "):
    o = outcome(v)
    check("vong 2: _num(%s) -> CantCheck (%s)" % (repr(v)[:30], str(o)[:80]), o[0] == "cant")
for v, want in ((2 ** 1023, float(2 ** 1023)), ("-1.7976931348623157e308", -1.7976931348623157e308),
                (-(10 ** 308), -1e308)):
    o = outcome(v)
    check("vong 2: _num(%s) huu han sat bien doc dung (%s)" % (repr(v)[:30], str(o)[:60]), o == ("ok", want))
# tong nhieu so huu han sat bien vuot float -> inf: compare phai ra lech, khong DAT gia
_g = ca.group([{"q": 1.7e308}, {"q": 1.7e308}], lambda r: "L01", {"q": lambda r: ca._num(r["q"])})
check("vong 2: tong tran thanh inf -> compare lech (%s)" % _g, ca.compare(_g, {"L01": {"q": 1.0}}) != [])

# ---- (f) compare
check("-0.0 kho vs 0.0 API -> DAT", ca.compare({"k": {"x": 0.0}}, {"k": {"x": -0.0}}) == [])
check("0.0 kho vs -0.0 API -> DAT", ca.compare({"k": {"x": -0.0}}, {"k": {"x": 0.0}}) == [])
check("1e308 vs -1e308 -> lech", ca.compare({"k": {"x": 1e308}}, {"k": {"x": -1e308}}) != [])
check("-1.5 vs -1.5 -> DAT; -1.5 vs 1.5 -> lech", ca.compare({"k": {"x": -1.5}}, {"k": {"x": -1.5}}) == []
      and ca.compare({"k": {"x": 1.5}}, {"k": {"x": -1.5}}) != [])


# ---- (c) + (g) run() dau-cuoi: K01 (TMS 08) voi snapshot gia + reader_sql gia
def write_po(root, plan_raw):
    """Snapshot PO mot dong; plan_raw la JSON THO cua planQty (vd '10', '"abc"', 'NaN', '1e400') de thu ca literal
    JSON ma json.dumps khong sinh ra (NaN / -Infinity / so 5001 chu so)."""
    d = os.path.join(root, "TMS")
    os.makedirs(d, exist_ok=True)
    body = ('{"statusCode": "success", "data": {"content": [{"pk": {"id": 1}, "planDate": "2026-08-05", '
            '"planQty": %s, "actualQty": 1, "defectQty": 0, "line": {"code": "L01"}}], "number": 0, '
            '"totalPages": 1, "totalElements": 1}}' % plan_raw)
    rec = {"status": 200, "path": "/api/rest/v1/productionOrder/search", "method": "GET",
           "params": [["factoryCode", "FAC01"], ["from", "2026-08-01"], ["to", "2026-08-31"], ["page", "0"],
                      ["size", "500"]], "recorded_at": "2026-09-18T02:00:00Z", "body": body}
    with gzip.open(os.path.join(d, "po.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(rec, f)


def fake_reader(kho_row):
    def f(sql):
        if "pg_database" in sql:
            return ["raw_djvn_20260920", "raw_tms_20260920", "sun_core"]
        if "obj_description" in sql:
            return ["core_tms|raw_tms_20260920", "core_djvn|raw_djvn_20260920"]
        if "information_schema" in sql and "input_type" in sql:
            return ["1"]
        if sql.startswith("SELECT coalesce(sum(late.l_n)"):
            return ["0|0|0"]
        if "FROM core.fact_production_order o LEFT JOIN" in sql:
            return [kho_row]
        return []
    return f


def run_k01(root, kho_row):
    # traceback thanh rc chuoi (khong phai 0/1/2) de ca kiem ma thoat SAI thay vi lam sap ca bo test
    lines = []
    ca.reader_sql = fake_reader(kho_row)
    try:
        rc = ca.run(root, only={"K01"}, out=lines.append)
    except Exception as e:  # noqa: BLE001
        rc = "traceback %s" % type(e).__name__
    return rc, lines


t = tempfile.mkdtemp(prefix="sun_test_b04j_")
try:
    # (c)
    write_po(t, "10")
    rc, lines = run_k01(t, "L01|10|1|1|0")
    check("moc: snapshot + kho khop -> K01 DAT, ma 0 (%s)" % lines[-1:], rc == 0 and "K01 DAT" in "\n".join(lines))
    rc, lines = run_k01(t, "L01|NaN|1|1|0")
    check("kho tra NaN -> ma 2, dong cuoi co 'NaN' (%s)" % lines[-1:],
          rc == 2 and lines[-1].startswith("KET QUA: KHONG KIEM DUOC") and "'NaN'" in lines[-1])
    rc, lines = run_k01(t, "L01|abc|1|1|0")
    check("kho tra chuoi hong -> ma 2 (%s)" % lines[-1:], rc == 2 and "'abc'" in lines[-1])
    for bad in ("abc", True, {"v": 1}, [10], "NaN", "Infinity"):
        t2 = tempfile.mkdtemp(prefix="sun_test_b04j_")
        try:
            write_po(t2, json.dumps(bad))
            rc, lines = run_k01(t2, "L01|10|1|1|0")
            check("API planQty %r -> ma 2, dong cuoi co repr (%s)" % (bad, lines[-1:]),
                  rc == 2 and lines[-1].startswith("KET QUA: KHONG KIEM DUOC") and repr(bad) in lines[-1])
        finally:
            shutil.rmtree(t2, ignore_errors=True)
    write_po(t, "null")
    rc, lines = run_k01(t, "L01||1|1|0")
    check("None phia API + '' phia kho van la 0 -> DAT (%s)" % lines[-1:], rc == 0)

    # (g)
    write_po(t, "0")
    rc, lines = run_k01(t, "L01|-0|1|1|0")
    check("K01: API 0, kho '-0' -> DAT ma 0 (%s %s)" % (rc, lines[-1:]), rc == 0)
    write_po(t, "10")
    rc, lines = run_k01(t, "L01| 10 |1|1|0")
    check("K01: kho ' 10 ' -> DAT ma 0 (%s %s)" % (rc, lines[-1:]), rc == 0)
    rc, lines = run_k01(t, "L01|1e1|1|1|0")
    check("K01: kho '1e1' -> DAT ma 0 (%s %s)" % (rc, lines[-1:]), rc == 0)
    rc, lines = run_k01(t, "L01|-10|1|1|0")
    check("K01: kho -10 vs API 10 -> SAI ma 1 (%s %s)" % (rc, lines[-1:]), rc == 1)
    write_po(t, "1" + "0" * 400)
    rc, lines = run_k01(t, "L01|10|1|1|0")
    check("K01: API planQty so nguyen 401 chu so -> ma 2, khong traceback (%s %s)" % (rc, lines[-1:]), rc == 2)
    write_po(t, "NaN")
    rc, lines = run_k01(t, "L01|10|1|1|0")
    check("K01: API planQty literal JSON NaN -> ma 2 (%s %s)" % (rc, lines[-1:]), rc == 2)
    write_po(t, "-Infinity")
    rc, lines = run_k01(t, "L01|10|1|1|0")
    check("K01: API planQty literal JSON -Infinity -> ma 2 (%s %s)" % (rc, lines[-1:]), rc == 2)
    write_po(t, "1e400")
    rc, lines = run_k01(t, "L01|10|1|1|0")
    check("K01: API planQty 1e400 (json -> inf) -> ma 2 (%s %s)" % (rc, lines[-1:]), rc == 2)
    # vong 2 (sau khi bat OverflowError)
    write_po(t, "-1" + "0" * 400)
    rc, lines = run_k01(t, "L01|10|1|1|0")
    check("K01: API planQty so nguyen AM 401 chu so -> ma 2 (%s %s)" % (rc, lines[-1:]), rc == 2)
    write_po(t, "1" + "0" * 5000)
    rc, lines = run_k01(t, "L01|10|1|1|0")
    check("K01: API planQty 5001 chu so (vuot gioi han int->str 4300) -> ma 2, khong traceback (%s %s)"
          % (rc, lines[-1:]), rc == 2)
    write_po(t, "10")
    for kho_v in ("1e400", "-1e400", "1E400", " 1e400 ", "-1e309"):
        rc, lines = run_k01(t, "L01|%s|1|1|0" % kho_v)
        check("K01: kho %r -> ma 2 (%s %s)" % (kho_v, rc, lines[-1:]), rc == 2)
finally:
    ca.reader_sql = real_reader
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
