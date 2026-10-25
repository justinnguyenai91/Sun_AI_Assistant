"""MUSE-C34: tong planner thieu du lieu thi khong thanh 0, va dem phan thieu.
Chay: cd Backend && python tests/test_muse_c34.py
Goi _response_phase that voi du lieu gia, theo cach test_b09d2g.py dung.
In DAT/SAI; co SAI thi exit != 0. Khong mang/DB/Docker/Groq."""
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.adapters import mes_api_adapter as maa
from app.planner.planner import Planner

NAN = float("nan")
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _pl():
    return Planner(None, None, maa.ApiDataAdapter())


def _row(plan, actual=10.0, defect=1.0, line="L1", model="M1", **kw):
    r = {"lineCode": line, "modelCode": model, "planQty": plan, "actualQty": actual,
         "defectQty": defect, "tactTime": 10.0}
    r.update(kw)
    return r


def _one(rows, group_by="line"):
    out = _pl()._response_phase([dict(r) for r in rows], {"group_by": group_by})
    return out


# Bang de-bai, ap cho planQty, nhanh line (1 nhom L1) va nhanh generic [line, model].
TABLE = [
    ("du", [100, "200", 50.5], 350.5, None),
    ("thieu None/''", [100, None, ""], 100.0, (2, 3)),
    ("toan thieu", [None, None], None, (2, 2)),
    ("rac/bool", [100, "abc", True], 100.0, (2, 3)),
    ("chi_so", [100, "1,234", "95%"], 1429.0, None),
    ("nan/huge", [NAN, 10 ** 400], None, (2, 2)),
    ("0 that", [0, "0"], 0.0, None),
]
for nhan, vals, exp, thieu in TABLE:
    for gb, ten in (("line", "line"), (["line", "model"], "generic")):
        out = _one([_row(v) for v in vals], gb)
        rows = out["data"]
        check("bang %s %s: 1 nhom" % (nhan, ten), len(rows) == 1)
        if rows:
            check("bang %s %s: totalPlanQty=%r" % (nhan, ten, exp), rows[0].get("totalPlanQty") == exp)
            check("bang %s %s: khong khoa __" % (nhan, ten), not any(k.startswith("__") for k in rows[0]))
        td = out.get("thieu_du_lieu")
        if thieu is None:
            check("bang %s %s: khong khoa thieu_du_lieu" % (nhan, ten), "thieu_du_lieu" not in out)
        else:
            check("bang %s %s: thieu=%s" % (nhan, ten, thieu),
                  td and td.get("totalPlanQty") == {"thieu": thieu[0], "tong_dong": thieu[1]})

# Ca 3 truong cung luc, moi truong thieu khac nhau.
rows3 = [_row(100, None, "abc"), _row(None, 50, 2), _row(10, 20, None)]
out = _one(rows3)
r = out["data"][0]
check("3 truong: plan", r.get("totalPlanQty") == 110.0)
check("3 truong: actual", r.get("totalActualQty") == 70.0)
check("3 truong: defect", r.get("totalDefectQty") == 2.0)
td = out.get("thieu_du_lieu") or {}
check("3 truong: dem plan", td.get("totalPlanQty") == {"thieu": 1, "tong_dong": 3})
check("3 truong: dem actual", td.get("totalActualQty") == {"thieu": 1, "tong_dong": 3})
check("3 truong: dem defect", td.get("totalDefectQty") == {"thieu": 2, "tong_dong": 3})

# Khu trung theo lenh: 2 dong cung lenh, dong dau thieu -> chi tinh 1 lan.
out = _one([_row(None, productionOrderId="PO1"), _row(999, productionOrderId="PO1")])
r = out["data"][0]
check("khu trung: total None", r.get("totalPlanQty") is None)
check("khu trung: orderCount 1", r.get("orderCount") == 1)
check("khu trung: dem", out.get("thieu_du_lieu", {}).get("totalPlanQty") == {"thieu": 1, "tong_dong": 1})

# Dong kho (poCount khac None): tinh 1 dong, khong khu trung theo lenh.
out = _one([_row(None, poCount=3)])
r = out["data"][0]
check("kho: total None", r.get("totalPlanQty") is None)
check("kho: orderCount 3", r.get("orderCount") == 3)
check("kho: dem", out.get("thieu_du_lieu", {}).get("totalPlanQty") == {"thieu": 1, "tong_dong": 1})

# Nhanh generic theo thang: cung khoi cong 2575-2583.
out = _one([_row(100, planDate="2026-09-15"), _row(None, planDate="2026-09-20")], ["month"])
rows = out["data"]
check("thang: 1 nhom", len(rows) == 1 and rows[0].get("month") == "2026-09")
if rows:
    check("thang: total", rows[0].get("totalPlanQty") == 100.0)
    check("thang: khong khoa __", not any(k.startswith("__") for k in rows[0]))
check("thang: dem", out.get("thieu_du_lieu", {}).get("totalPlanQty") == {"thieu": 1, "tong_dong": 2})
# Phan tram khi tong None (mau so None -> khong co khoa, khong no, khong ra 0).
out = _one([_row(None, 50.0, 1.0)])
r = out["data"][0]
check("phan tram: attainment vang khi plan None", r.get("plan_attainment_percent") in (None,))
check("phan tram: attainment khong co khoa hoac None",
      "plan_attainment_percent" not in r or r.get("plan_attainment_percent") is None)
out = _one([_row(100.0, None, None)])
r = out["data"][0]
check("phan tram: defect vang khi actual None",
      "defect_percent" not in r or r.get("defect_percent") is None)
check("phan tram: yield vang khi actual None",
      "yield_percent" not in r or r.get("yield_percent") is None)
print("QUAN SAT defect/yield khi defect None ma actual co (de ghi XONG):",
      _one([_row(None, 50.0, None)])["data"][0].get("defect_percent"),
      _one([_row(None, 50.0, None)])["data"][0].get("yield_percent"))

# Sap theo cot tong co None: khong no, None xuong cuoi (theo _sap_theo).
out = _pl()._response_phase([_row(None, 10.0, 1.0, line="L1"), _row(100.0, 10.0, 1.0, line="L2")],
                             {"group_by": "line", "order_by": {"field": "totalPlanQty", "direction": "desc"}})
check("sap None: thu tu", [r.get("lineCode") for r in out["data"]] == ["L2", "L1"])


# Ban sao ham cu (ghi ro): tong khoi tao 0.0, float(x or 0), nuot loi — chi dung cho du lieu EN day du.
def _cu_line(rows):
    agg = {}
    seen = {}
    for row in rows:
        key = row["lineCode"]
        it = agg.setdefault(key, {"totalPlanQty": 0.0, "totalActualQty": 0.0, "totalDefectQty": 0.0,
                                  "orderCount": 0, "tact": 0.0, "tc": 0})
        pc = row.get("poCount")
        if pc is not None:
            it["orderCount"] += pc
            for fld, col in (("totalPlanQty", "planQty"), ("totalDefectQty", "defectQty"),
                             ("totalActualQty", "actualQty")):
                try:
                    it[fld] += float(row.get(col) or 0)
                except Exception:
                    pass
        elif row.get("productionOrderId") is not None:
            if row["productionOrderId"] not in seen.setdefault(key, set()):
                seen[key].add(row["productionOrderId"])
                it["orderCount"] += 1
                for fld, col in (("totalPlanQty", "planQty"), ("totalDefectQty", "defectQty"),
                                 ("totalActualQty", "actualQty")):
                    try:
                        it[fld] += float(row.get(col) or 0)
                    except Exception:
                        pass
                t = row.get("tactTime")
                if isinstance(t, (int, float)) and t > 0:
                    it["tact"] += t
                    it["tc"] += 1
        else:
            it["orderCount"] += 1
            for fld, col in (("totalPlanQty", "planQty"), ("totalDefectQty", "defectQty"),
                             ("totalActualQty", "actualQty")):
                try:
                    it[fld] += float(row.get(col) or 0)
                except Exception:
                    pass
            t = row.get("tactTime")
            if isinstance(t, (int, float)) and t > 0:
                it["tact"] += t
                it["tc"] += 1
    return agg


for i in range(16):
    ds = []
    for j, ln in enumerate(("L1", "L2")):
        ds.append(_row(100 + i * 10 + j, 50 + j, 1 + j, line=ln))
        ds.append(_row("200", "30", "2", line=ln, productionOrderId="PO-%d-%d" % (i, j)))
        ds.append(_row(5.5, 2.5, 0.5, line=ln, poCount=2))
    out = _one(ds)
    cu = _cu_line(ds)
    check("cu %d: khong khoa thieu" % i, "thieu_du_lieu" not in out)
    for r in out["data"]:
        e = cu[r["lineCode"]]
        check("cu %d %s: tong" % (i, r["lineCode"]),
              r["totalPlanQty"] == e["totalPlanQty"] and r["totalActualQty"] == e["totalActualQty"]
              and r["totalDefectQty"] == e["totalDefectQty"] and r["orderCount"] == e["orderCount"])
        check("cu %d %s: khong khoa __" % (i, r["lineCode"]), not any(k.startswith("__") for k in r))

print("DAT=%d SAI=%d TONG=%d" % (total - fails, fails, total))
print("DAT — 0 loi (%d ca)" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))  # gop-2610-fix: mau run_all
sys.exit(1 if fails else 0)
