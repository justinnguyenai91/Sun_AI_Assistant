"""MUSE-C34 tester: nap _response_phase THAT cua goc 1777b95c (git show) va so voi ban moi.
Chay: cd Backend && python tests/test_muse_c34_tester.py. Khong mang/DB/Docker/Groq."""
import importlib.util
import os
import subprocess
import sys

BE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BE)
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

GOC = "1777b95c"
fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _nap_cu():
    repo = subprocess.check_output(["git", "-C", BE, "rev-parse", "--show-toplevel"], text=True).strip()
    src = subprocess.check_output(["git", "-C", repo, "show", GOC + ":Backend/app/planner/planner.py"], text=True)
    spec = importlib.util.spec_from_loader("app.planner._planner_cu", loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "app.planner"
    exec(compile(src, "planner_cu_%s.py" % GOC, "exec"), mod.__dict__)
    return mod.Planner


PCu = _nap_cu()
mo = Planner(None, None, maa.ApiDataAdapter())
cu = PCu(None, None, maa.ApiDataAdapter())
check("cu va moi la hai lop khac nhau", PCu is not Planner)


def R(plan=100, act=50, dfc=2, line="L1", model="M1", day="2026-09-15", **kw):
    r = {"lineCode": line, "modelCode": model, "planQty": plan, "actualQty": act, "defectQty": dfc,
         "tactTime": 12.5, "planDate": day}
    r.update(kw)
    return r


def bo(i):
    """Bo du lieu day du thu i (so huu han kieu EN)."""
    d = []
    for j in range(3):
        ln = "L%d" % (j % 2 + 1)
        d.append(R(100 + i * 7 + j, 40 + i, 1 + j % 3, line=ln, model="M%d" % (j % 3), day="2026-0%d-1%d" % (1 + i % 9, j)))
        d.append(R("250", "30.5", "2", line=ln, productionOrderId="PO-%d-%d" % (i, j)))
        d.append(R(10 ** 6 + i, 123456789 + j, 0, line=ln, productionOrderId="PO-%d-%d" % (i, j)))  # trung lenh
        d.append(R(5.25, 2.5, 0.5, line=ln, poCount=2 + j))
        d.append(R(0, 0, 0, line=ln))
    return d


GBS = ["line", ["line", "model"], ["model"], ["month"], ["line", "month"], ["line", "day"]]
n = 0
for i in range(18):
    ds = bo(i)
    for gb in GBS:
        for extra in ({}, {"order_by": {"field": "totalPlanQty", "direction": "desc"}, "limit": 2}):
            plan = dict(extra, group_by=gb)
            try:
                a = cu._response_phase([dict(r) for r in ds], dict(plan))
            except Exception as e:  # noqa: BLE001
                a = ("EXC", type(e).__name__)
            try:
                b = mo._response_phase([dict(r) for r in ds], dict(plan))
            except Exception as e:  # noqa: BLE001
                b = ("EXC", type(e).__name__)
            n += 1
            check("giong cu bo%d gb=%r %r" % (i, gb, extra), repr(a) == repr(b))
            if isinstance(b, dict):
                check("khong khoa moi bo%d gb=%r" % (i, gb), "thieu_du_lieu" not in b and set(b) == set(a))
check("so cap so sanh >= 15 bo x nhieu nhom", n >= 15 * len(GBS))

# Rieng 'khong khoa lenh' / 'co khoa lenh' / 'kho' tren nhanh line, thu tu dong
for nhan, ds in (("khoa lenh", [R(productionOrderId="A"), R(7, 8, 9, productionOrderId="B", line="L0")]),
                 ("khong khoa", [R(), R(5, 6, 7, line="L0")]),
                 ("kho", [R(poCount=4), R(5, 6, 7, poCount=1, line="L0")])):
    a = cu._response_phase([dict(r) for r in ds], {"group_by": "line"})
    b = mo._response_phase([dict(r) for r in ds], {"group_by": "line"})
    check("line %s giong cu" % nhan, repr(a) == repr(b))

# ---- Ca thieu/rac theo bang de, ca 6 kieu nhom, ca 3 truong ----
NAN = float("nan")
BANG = [
    ([100, "200", 50.5], 350.5, None), ([100, None, ""], 100.0, (2, 3)), ([None, None], None, (2, 2)),
    ([100, "abc", True], 100.0, (2, 3)), ([100, "1,234", "95%"], 1429.0, None),
    ([NAN, 10 ** 400], None, (2, 2)), ([0, "0"], 0.0, None),
]
CAC = {"totalPlanQty": "planQty", "totalActualQty": "actualQty", "totalDefectQty": "defectQty"}
for gb in ("line", ["line", "model"], ["month"], ["line", "day"]):
    for truong, col in CAC.items():
        for vals, tong, th in BANG:
            rows = []
            for v in vals:
                r = R(1, 1, 1)
                r[col] = v
                rows.append(r)
            out = mo._response_phase(rows, {"group_by": gb})
            d = out["data"]
            tag = "%r %s %r" % (gb, truong, vals)
            check("tong " + tag, len(d) == 1 and d[0].get(truong) == tong and (tong is None or isinstance(d[0][truong], float)))
            td = out.get("thieu_du_lieu", {})
            if th is None:
                check("khong khoa " + tag, truong not in td)
            else:
                check("dem " + tag, td.get(truong) == {"thieu": th[0], "tong_dong": th[1]})
            check("khong __ trong dong " + tag, not any(k.startswith("__") for k in d[0]))

# ---- Khu trung theo lenh, dem N/M ----
def td_of(ds, gb="line"):
    return mo._response_phase([dict(r) for r in ds], {"group_by": gb}).get("thieu_du_lieu", {})

# dong dau co so, dong sau thieu cung lenh -> khong thieu, 1/1 (khong khoa)
o = mo._response_phase([R(10, productionOrderId="X"), R(None, productionOrderId="X")], {"group_by": "line"})
check("dedup dau co so", o["data"][0]["totalPlanQty"] == 10.0 and "totalPlanQty" not in o.get("thieu_du_lieu", {}))
# 3 lenh, 2 trung: 1 lenh thieu
ds = [R(None, productionOrderId="A"), R(5, productionOrderId="A"), R(7, productionOrderId="B"), R(None, productionOrderId="C"),
      R(None, productionOrderId="C")]
t = td_of(ds)
check("dedup 3 lenh thieu 2/3", t.get("totalPlanQty") == {"thieu": 2, "tong_dong": 3})
check("dedup tong 7", mo._response_phase([dict(r) for r in ds], {"group_by": "line"})["data"][0]["totalPlanQty"] == 7.0)
# dem gop tren nhieu nhom
t = td_of([R(None, line="L1", productionOrderId="A"), R(None, line="L2", productionOrderId="A"), R(3, line="L2", productionOrderId="B")])
check("dem nhieu nhom 2/3", t.get("totalPlanQty") == {"thieu": 2, "tong_dong": 3})
# dong kho
t = td_of([R(None, poCount=0), R(None, poCount=9), R(4, poCount=2)])
check("kho dem 2/3", t.get("totalPlanQty") == {"thieu": 2, "tong_dong": 3})
# generic khong khu trung
t = td_of([R(None, productionOrderId="A"), R(None, productionOrderId="A")], ["line", "model"])
check("generic khong khu trung 2/2", t.get("totalPlanQty") == {"thieu": 2, "tong_dong": 2})
# Decimal / so am van la so
o = mo._response_phase([R(-5), R(3)], {"group_by": "line"})
check("so am van cong", o["data"][0]["totalPlanQty"] == -2.0 and "thieu_du_lieu" not in o)

print("DAT=%d SAI=%d TONG=%d (cap so sanh cu/moi=%d)" % (total - fails, fails, total, n))
print("DAT — 0 loi (%d ca)" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))  # gop-2610-fix: mau run_all
if __name__ == "__main__":
    sys.exit(1 if fails else 0)
