# -*- coding: utf-8 -*-
"""B04j — check_api khong duoc DAT gia vi so khong doc duoc.

(a) _num: None / "" = 0; chuoi hong, bool, dict, list, NaN, inf (so hay chuoi) -> CantCheck kem repr gia tri.
(b) compare: NaN / inf o mot hoac hai ben -> lech (NaN > x luon False nen truoc day lot thanh DAT).
(c) run(): gia tri hong phia API (snapshot) va phia kho (reader_sql gia) -> KHONG KIEM DUOC, ma 2, dong cuoi co repr.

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


def cant(v):
    """Thong bao CantCheck cua _num(v), hoac None neu _num khong nem."""
    try:
        ca._num(v)
    except ca.CantCheck as e:
        return str(e)
    return None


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


# ---- (c) run() dau-cuoi: K01 (TMS 08) voi snapshot gia + reader_sql gia
def write_rec(root, folder, name, path, params, data, recorded="2026-09-18T02:00:00Z"):
    d = os.path.join(root, folder)
    os.makedirs(d, exist_ok=True)
    rec = {"status": 200, "path": path, "method": "GET", "params": params, "recorded_at": recorded,
           "body": json.dumps({"statusCode": "success", "data": data})}
    with gzip.open(os.path.join(d, name + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump(rec, f)


def po_snap(root, plan_qty):
    row = {"pk": {"id": 1}, "planDate": "2026-08-05", "planQty": plan_qty, "actualQty": 1, "defectQty": 0,
           "line": {"code": "L01"}}
    write_rec(root, "TMS", "po", "/api/rest/v1/productionOrder/search",
              [["factoryCode", "FAC01"], ["from", "2026-08-01"], ["to", "2026-08-31"], ["page", "0"], ["size", "500"]],
              {"content": [row], "number": 0, "totalPages": 1, "totalElements": 1})


def fake_reader(kho_row):
    names = ["raw_djvn_20260920", "raw_tms_20260920", "sun_core"]
    com = {"core_tms": "raw_tms_20260920", "core_djvn": "raw_djvn_20260920"}

    def f(sql):
        if "pg_database" in sql:
            return names
        if "obj_description" in sql:
            return ["%s|%s" % kv for kv in com.items()]
        if "information_schema" in sql and "input_type" in sql:
            return ["1"]
        if sql.startswith("SELECT coalesce(sum(late.l_n)"):
            return ["0|0|0"]
        if "FROM core.fact_production_order o LEFT JOIN" in sql:
            return [kho_row]
        return []
    return f


def run_k01(root, kho_row):
    lines = []
    ca.reader_sql = fake_reader(kho_row)
    rc = ca.run(root, only={"K01"}, out=lines.append)
    return rc, lines


real_reader = ca.reader_sql
t = tempfile.mkdtemp(prefix="sun_test_b04j_")
try:
    po_snap(t, 10)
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
            po_snap(t2, bad)
            rc, lines = run_k01(t2, "L01|10|1|1|0")
            check("API planQty %r -> ma 2, dong cuoi co repr (%s)" % (bad, lines[-1:]),
                  rc == 2 and lines[-1].startswith("KET QUA: KHONG KIEM DUOC") and repr(bad) in lines[-1])
        finally:
            shutil.rmtree(t2, ignore_errors=True)
    po_snap(t, None)
    rc, lines = run_k01(t, "L01||1|1|0")
    check("None phia API + '' phia kho van la 0 -> DAT (%s)" % lines[-1:], rc == 0)
finally:
    ca.reader_sql = real_reader
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
