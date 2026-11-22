# -*- coding: utf-8 -*-
"""B08e1 — ca pha cua tester (0 luot MES / Groq). Chay: python tests/test_oee_b08e1_pha.py (tu Backend)."""
import contextlib
import asyncio
import io
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows  # noqa: E402

fails = 0


# BAI 54 v3 — ly do khai o file nay: goi thang OeeService.execute / _fetch_all / Planner._attach_real_oee, plan khong token
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def cal(line, proc, day, shift, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": shift}, "workTime": minutes}]}


def scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


def make(data, scan_cut=0):
    svc = OeeService()

    async def fake(factory, path, params, token=None):
        rows = _Rows(data.get(path, []))
        if path == SCAN_PATH:
            rows.truncated = scan_cut
        return rows

    svc._fetch_all = fake
    return svc


def run(svc, group_by, f="2026-12-31", t="2027-01-01", times=1):
    async def go():
        data_notes.begin()
        out = None
        for _ in range(times):
            out = await svc.execute({"filters": {"factoryCode": "FAC01", "from": f, "to": t},
                                     "group_by": list(group_by), "fixed_params": {"view": "oee"}})
        return out, data_notes.snapshot()
    return _chay_dich_vu(go())


def loss(line, proc, day, shift, minutes):
    return {"workStation": {"process": {"code": proc, "line": {"code": line}}}, "lossDate": day,
            "shift": {"name": shift}, "lossTime": minutes * 60, "lossCause": {}}


# Ranh gioi nam 31/12 - 01/01
CAL = [cal("L1", "P1", "2026-12-31", "SHIFT 1", 600), cal("L1", "P1", "2026-12-31", "SHIFT 2", 480),
       cal("L1", "P1", "2027-01-01", "SHIFT 1", 600)]
DATA = {
    "/work-calendar/search": CAL,
    "/production/search-v2": [loss("L1", "P1", "2026-12-31", "SHIFT 1", 600)],  # ca 1 ngay 31: OA = 0
    "/productionOrder/search": [{"prodOrderNo": "PO1", "line": {"code": "L1"}, "planDate": "2026-12-31",
                                 "planQty": 100, "tactTime": 60}],
    "/process-defect/search-v2": [{"processDefect": {"workStation": {"process": {"line": {"code": "L1"}}},
                                                     "defectDate": "2027-01-01", "defectQty": 3}}],
    SCAN_PATH: [scan("PO1", "L1", "2026-12-31", 50, 60), scan("PO1", "L1", "2027-01-01", 10, 60)],
}
QTY = ("actual_qty", "plan_qty", "defect_count", "ideal_minutes", "op_pct", "oq_pct", "oee_pct")

# P1. ca + model: model khong phai chieu OEE -> van ra dong ca, khong lo san luong
rows, snap = run(make(DATA), ("model", "shift"))
check("ca+model: co dong", bool(rows), rows)
check("ca+model: moi dong co shift", rows and all(r.get("shift") for r in rows), rows)
for r in rows or []:
    for f in QTY:
        check("ca+model %s: %s None" % (r.get("shift"), f), r.get(f) is None, r.get(f))

# P2. ca + ngay qua ranh gioi nam
rows, snap = run(make(DATA), ("shift", "date"))
check("ca+ngay: 3 dong (31/12 ca1, ca2; 01/01 ca1)", len(rows) == 3, rows)
for r in rows:
    for f in QTY:
        check("ca+ngay %s %s: %s None" % (r.get("date"), r.get("shift"), f), r.get(f) is None, r.get(f))
    check("ca+ngay: OA co", r.get("oa_pct") is not None, r)
check("ca+ngay: khong dong thieu ca", all(r.get("shift") for r in rows), rows)
# P3. ca co OA = 0
z = [r for r in rows if r.get("date") == "2026-12-31" and r.get("shift") == "SHIFT 1"]
check("OA = 0 la so that (khong None)", z and z[0]["oa_pct"] == 0.0, z)
check("OA = 0: OEE None, khong loi", z and z[0]["oee_pct"] is None, z)
# ghi chu ca chi 1 lan du chay 2 lan trong cung cau hoi
rows, snap = run(make(DATA), ("line", "shift"), times=2)
nv = [vi for vi, _ in snap["notes"]]
check("ghi chu ca khong lap", sum("không tách theo ca" in n for n in nv) == 1, nv)

# P4. luot quet bi cat ma rong -> chi ghi chu cat, khong ghi chu quyen; OP None
d4 = {k: v for k, v in DATA.items() if k != SCAN_PATH}
rows, snap = run(make(d4, scan_cut=1), ("line",))
nv = [vi for vi, _ in snap["notes"]]
check("cat+rong: OP None", rows and all(r["op_pct"] is None for r in rows), rows)
check("cat+rong: ghi chu cat", any("bị cắt" in n for n in nv), nv)
check("cat+rong: khong ghi chu quyen", not any("PP01010101" in n for n in nv), nv)
# khong quet chay 2 lan -> ghi chu quyen 1 lan
rows, snap = run(make(d4), ("line",), times=2)
nv = [vi for vi, _ in snap["notes"]]
check("khong quet x2: ghi chu 1 lan", sum("PP01010101" in n for n in nv) == 1, nv)
# khong quet + theo ca: OA van co
rows, snap = run(make(d4), ("line", "shift"))
check("khong quet+ca: OA co", rows and all(r["oa_pct"] is not None for r in rows), rows)

# P5. work = 0: khong ghi chu quyen, OA None, khong chia 0
d5 = {"/work-calendar/search": [cal("L1", "P1", "2026-12-31", "SHIFT 1", 0)]}
try:
    rows, snap = run(make(d5), ("line",))
    check("work 0: khong ghi chu quyen", not any("PP01010101" in vi for vi, _ in snap["notes"]), snap["notes"])
    check("work 0: OA None", all(r["oa_pct"] is None for r in rows), rows)
    rows, snap = run(make(d5), ("line", "shift"))
    check("work 0 + ca: khong loi", isinstance(rows, list), rows)
except Exception as e:  # noqa: BLE001
    check("work 0: khong vang", False, repr(e))
# Am: lich am -> khong ghi chu quyen
d5b = {"/work-calendar/search": [cal("L1", "P1", "2026-12-31", "SHIFT 1", -60)]}
rows, snap = run(make(d5b), ("line",))
check("work am: khong ghi chu quyen", not any("PP01010101" in vi for vi, _ in snap["notes"]), snap["notes"])


# P6. _fetch_all body la
class Resp:
    def __init__(self, body):
        self.status_code, self._b, self.text = 200, body, ""

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


def fetch(body, tag):
    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        return Resp(body)

    old = mes_gateway.request
    mes_gateway.request = req
    try:
        async def go():
            data_notes.begin()
            return await OeeService()._fetch_all("FAC01", "/production/search-v2", {"t": tag})
        try:
            return _chay_dich_vu(go()), None
        except Exception as e:  # noqa: BLE001
            return None, e
    finally:
        mes_gateway.request = old


for i, body in enumerate([[None, None], [], None, {"data": "abc"}, {"data": 5}, {"data": []},
                          {"data": [None, "x", 1, []]}, {"content": [None, {"a": 1}], "totalPages": 1},
                          {"data": {"content": None, "totalPages": 0}}, {"data": {"content": []}}, "chuoi"]):
    items, err = fetch(body, "p6-%d" % i)
    want = [{"a": 1}] if i == 7 else []
    check("body la #%d %r -> %r" % (i, body, want), err is None and list(items or []) == want, (items, err))


# P6b. MES tra {"data": {"content": null}} cho luot quet -> qua _fetch_all THAT, khong duoc thanh
# "co 1 luot quet" roi OP 0% gia (ghi chu quyen PP01010101 phai hien)
def run_scan_body(body):
    svc = OeeService()
    real = svc._fetch_all

    async def mixed(factory, path, params, token=None):
        if path == SCAN_PATH:
            async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
                return Resp(body)
            old = mes_gateway.request
            mes_gateway.request = req
            try:
                return await real(factory, path, dict(params or {}, t="p6b"), token)
            finally:
                mes_gateway.request = old
        return _Rows({"/work-calendar/search": [cal("L1", "P1", "2026-12-31", "SHIFT 1", 600)]}.get(path, []))

    svc._fetch_all = mixed
    return run(svc, ("line",), t="2026-12-31")


rows, snap = run_scan_body({"data": {"content": None, "totalPages": 0}})
check("vo trang content null: OP khong 0% gia", rows and rows[0]["op_pct"] is None, rows)
check("vo trang content null: ghi chu quyen", any("PP01010101" in vi for vi, _ in snap["notes"]), snap["notes"])
rows, snap = run_scan_body({"data": None})
check("data null: OP None + ghi chu quyen", rows and rows[0]["op_pct"] is None
      and any("PP01010101" in vi for vi, _ in snap["notes"]), (rows, snap["notes"]))


# P7/P8/P9. Planner ghep OEE
def attach(svc_execute, raw="san luong theo line", data=None, times=1, frm="2026-12-31", to="2027-01-01"):
    from app.planner import planner as pl
    import app.adapters.oee_service as osv

    class Svc:
        execute = staticmethod(svc_execute)

    old_get = osv.get_oee_service
    osv.get_oee_service = lambda: Svc()
    pl._OEE_SLOW_UNTIL.clear()
    try:
        async def go():
            data_notes.begin()
            resp = {"data": data or [{"lineCode": "L1", "actual": 5}, {"lineCode": "L2", "actual": 7}]}
            plan = {"entity": "production", "filters": {"factoryCode": "FAC01", "from": frm, "to": to},
                    "raw_query": raw}
            out = None
            for _ in range(times):
                pl._OEE_SLOW_UNTIL.clear()
                out = await pl.Planner._attach_real_oee(None, resp, plan)
            return out, data_notes.snapshot()
        return _chay_dich_vu(go())
    finally:
        osv.get_oee_service = old_get
        pl._OEE_SLOW_UNTIL.clear()


async def partial(plan):
    return [{"line": "L1", "oa_pct": 90.0, "op_pct": None, "oq_pct": None, "oee_pct": None},
            None, "x", {"line": "L3", "oa_pct": None, "op_pct": None, "oq_pct": None, "oee_pct": None}]

out, snap = attach(partial)
r1 = out["data"][0]
check("mot phan: L1 co OA", r1.get("OA %") == 90.0, r1)
check("mot phan: L1 OP None", "OP %" in r1 and r1["OP %"] is None, r1)
check("mot phan: L2 khong co cot", "OA %" not in out["data"][1], out["data"][1])
check("mot phan: khong ghi chu loi", not any("Không ghép" in vi for vi, _ in snap["notes"]), snap["notes"])


async def boom(plan):
    raise ValueError("token=BIMAT")

out, snap = attach(boom, times=2)
nv = [vi for vi, _ in snap["notes"]]
check("loi x2: ghi chu 1 lan", sum("Không ghép được OEE" in n for n in nv) == 1, nv)
check("loi: khong lo token", not any("BIMAT" in vi or "BIMAT" in en for vi, en in snap["notes"]), snap["notes"])

os.environ["PROD_TABLE_REAL_OEE_TIMEOUT"] = "0.05"


async def slow(plan):
    await asyncio.sleep(0.5)
    return []

try:
    out, snap = attach(slow)
    check("timeout: bang giu", out["data"][0] == {"lineCode": "L1", "actual": 5}, out)
    check("timeout: khong ghi chu loi", not any("Không ghép" in vi for vi, _ in snap["notes"]), snap["notes"])
finally:
    os.environ.pop("PROD_TABLE_REAL_OEE_TIMEOUT", None)


# P10. Dong ca (nhieu None) qua cac lop dung du lieu: khong vang format
rows, _ = run(make(DATA), ("line", "shift"))
try:
    from app.ai import synthesis as syn
    syn._column_notes(rows, True)
    syn._column_notes(rows, False)
    syn._rows_for_prompt(rows, 4000, True)
    syn._summarize_by_line(rows)
    syn._compact_rows(rows)
    syn._build_user_message("OEE theo ca", rows, "oee", "vi", None)
    syn._build_user_message("OEE by shift", rows, "oee", "en", None)
except Exception as e:  # noqa: BLE001
    check("synthesis voi None: khong vang", False, repr(e))
try:
    for _k, _v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "60"), ("ALLOW_ORIGINS", "*"),
                   ("PORT", "8000")):
        os.environ.setdefault(_k, _v)
    from app import app as appmod
    for q in ("ca nào tệ nhất", "best shift", "OEE cao nhất", "op thấp nhất"):
        appmod._answer_from_rows_offline(q, rows, "vi")
        appmod._answer_from_rows_offline(q, rows, "en")
except Exception as e:  # noqa: BLE001
    check("offline answer voi None: khong vang", False, repr(e))
try:
    from app import response_blocks as rb
    for loc in ("vi", "en", "ko"):
        rb.build_blocks({"data": rows, "entity": "oee", "factoryCode": "FAC01"}, loc)
except Exception as e:  # noqa: BLE001
    check("build_blocks voi None: khong vang", False, repr(e))
try:
    for loc in ("vi", "en"):
        data_notes.begin()
        data_notes.mark_note("OP %s" % "x", "OP x")
        data_notes.warnings(loc == "vi", True)
except Exception as e:  # noqa: BLE001
    check("warnings: khong vang", False, repr(e))

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
